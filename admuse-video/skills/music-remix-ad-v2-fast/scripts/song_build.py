#!/usr/bin/env python3
"""先出歌 → 量实际间奏 → 按能装下的长度挑原片完整口播 → 裁前奏让 0 秒起唱 → 混成一条 mp3。

  python3 song_build.py <工单目录> [--prepare]
  --prepare 导出歌词与曲风；不带该参数时，用本单 native/*.mp3 对齐并选版。

出歌前先跑 recipe 校验（事实、批准镜头、口播边界、画面容量），不通过不花钱。

产物（全部在 <工单>/assets/music/）：
  native/v1.mp3…    模型原文件，逐字节保留
  lyrics.txt       实际提交的歌词（含各处间奏段落标签）
  style.txt        实际提交的 style / negative
  lines.json       裁前奏后、按成片时间轴的逐行演唱时间
  song.mp3         裁掉前奏的正片音乐（0 秒起唱，60–90 秒）
  mix.mp3          交付物：正片音乐 + 排进间奏的原片完整口播
  build-report.json 裁了多少、各处间奏实际多长、各放了哪几句、为什么这么选

边界：只做「裁前奏、按间奏塞完整口播、混轨」三种操作；不分离伴奏、不补长、不循环、不伸缩、
不插删间奏、不重排间奏长度。口播一律整句、原速。
"""
import argparse, hashlib, json, math, re, shutil, subprocess, sys
from pathlib import Path

sys.path.insert(0,str(Path(__file__).resolve().parent))  # 生产宿主开了 PYTHONSAFEPATH，脚本目录不进 sys.path
import audio as AU
from clock import run, stage
from build import loudness
from recipe import MUSIC_DEFAULT, load, save, validate
from style import BY_ID, negative_for

TEMPO_MULT = 1.2          # 节奏：BPM 提到 1.2 倍
DENSITY_MULT = 1.2        # 歌词密度：行数与整首字数按 1.2 倍
INTRO_KEEP = .08          # 起唱前留的气口，避免削掉首字辅音
VOICE_TAIL = .06          # 口播说完到下一句起唱之间留的空
MIN_VOICE = 1.2           # 太短的半句不进正片
TRIM_MAX = 8.0            # 前奏最多裁这么多，超了说明歌本身不对，报出来
MAX_VOICES = 5            # 60–90 秒里最多塞 5 句完整原片口播
MIN_FINAL, MAX_FINAL = 60.0, 90.0   # 成片时长：1 分钟到 1 分半


def final_ok(seconds):
    return MIN_FINAL <= seconds <= MAX_FINAL


def video_until(last_line_end, song_end):
    """成片收尾：最后一句唱完再留 2.4s 器乐；与 finish.py 的 until 口径一致。"""
    return round(min(last_line_end + 2.4, song_end - .02), 3)


# ── 口播开关：50% 概率全片纯音乐 ─────────────────────────────────────
def voice_mode(recipe, job, override=''):
    """这次用不用原片口播。auto = 按工单+歌词定种子的 50/50 随机，重跑同一单结果不变；
    on 一定插口播，off 全片纯音乐（歌里不留间奏）。"""
    mode = (override or recipe.get('voice_mode') or 'auto').strip()
    assert mode in ('auto', 'on', 'off'), 'voice_mode 只能是 auto / on / off'
    if mode != 'auto':
        return mode
    seed = hashlib.sha1((str(job) + '|' + str(recipe.get('product', '')) + '|' +
                         '|'.join(x['text'] for x in recipe['lyrics'])).encode()).hexdigest()
    return 'on' if int(seed[:8], 16) % 100 < 50 else 'off'


# ── 歌词与曲风 ────────────────────────────────────────────────────────
def break_slots(lyrics, count=3):
    """间奏只能落在换段处：女声→男声、男声→合唱，再补男声段中和合唱段中。
    count 处（2–4），返回插入位置（在 lyrics[i] 之前插间奏），按时间先后排。"""
    def part(x):
        s = x['section'].lower()
        f, m = 'female' in s, 'male' in s.replace('female', '')
        return 'both' if f and m else 'male' if m else 'female'
    parts = [part(x) for x in lyrics]
    male = next((i for i, x in enumerate(parts) if x == 'male'), None)
    hook = next((i for i, x in enumerate(parts) if x == 'both'), None)
    assert male is not None and hook is not None and 0 < male < hook, '歌词要有女声→男声→合唱三层结构'
    candidates = [male, hook, male + (hook - male) // 2, hook + (len(lyrics) - hook) // 2]
    chosen = []
    for i in candidates:
        if 0 < i < len(lyrics) and i not in chosen and len(chosen) < count:
            chosen.append(i)
    assert len(chosen) >= count, f'歌词只能排 {len(chosen)} 处间奏（要 {count} 处）：多写几行再分段'
    return sorted(chosen[:count])


def lyrics_text(recipe, targets):
    marks = {} if not targets else {i: t for i, t in zip(break_slots(recipe['lyrics'], len(targets)), targets)}
    out, last = [], None
    for i, x in enumerate(recipe['lyrics']):
        if i in marks:
            out.extend(['', f'[Instrumental Break {list(marks).index(i) + 1} - {marks[i]:.2f} seconds - instruments only, no vocals]'])
            last = None
        if x['section'] != last:
            out.extend(['', f'[{x["section"]}]']); last = x['section']
        out.append(x['text'])
    out.extend(['', '[Outro - 2.40 seconds instrumental]'])
    return '\n'.join(out).strip() + '\n'


def fast_style(style_id, breaks=3):
    """曲风文本按 1.2 倍速改写：BPM 数字换掉，演唱要求改成更密更快，间奏处数跟着歌词走。"""
    rec = BY_ID[style_id]
    bpm = round((rec.get('bpm') or 118) * rec.get('tempo_mult', TEMPO_MULT))
    base = re.sub(r'(?:Very short\s+)?2-second intro[^.]*\.|2s\s+[^.]*intro[^.]*\.', '', rec['style'], flags=re.I)
    base = re.sub(r'\b\d{2,3}\s*BPM\b', f'{bpm} BPM', base)
    words = {2: 'Two', 3: 'Three', 4: 'Four'}.get(breaks, f'{breaks}')
    if breaks <= 0:
        breaks_txt = ('No instrumental breaks at all: sing continuously from the first syllable to the very end, '
                      'with only short breaths of silence under 3 seconds between phrases.')
    else:
        breaks_txt = (f'{words} instrumental breaks, instruments only, no singing, humming, adlibs or speech.')
    extra = (f' Tempo {bpm} BPM, steady dance pulse, busier than a normal ad jingle. Sing from the very first beat: '
             'no intro, no count-in, no pickup bar, first syllable at 0.00s, then keep the syllable rate high and '
             'the phrases short and tight; no long held notes, no empty bars inside a verse. '
             f'{breaks_txt} End with 2.40s of instruments.')
    text = (base.strip() + ' ' + extra)
    assert len(text) <= 1000, f'style 超 1000 字符（{len(text)}），先精简曲风文本'
    return text


# ── 时间轴：裁前奏、找真实间奏 ────────────────────────────────────────
def songplan(job, m, v, lyrics=None):
    source = m / f'native/{v}.mp3'
    plan = source.with_suffix('.plan.json')
    if not plan.exists():
        asr = source.with_suffix('.asr.json')
        if not asr.exists():
            run(job, f'歌曲ASR-{v}', ['vk', 'asr', str(source), '-o', str(asr)])
        data = load(asr)
        if data.get('timing_granularity') == 'estimated_character' or not data.get('segments'):
            raise ValueError(f'{v} 没有实际词级时间：请提供人工校准的 {plan.name}，不能用估算时间找间奏')
        plan = m / f'{v}.plan.json'
        save(plan, dict(duration=duration(source), lines=[dict(words=data['segments'])]))
    lines = m / f'{v}.lines.json'
    lines.unlink(missing_ok=True)
    run(job, f'歌词对齐-{v}', [sys.executable, str(Path(__file__).with_name('align_lyrics.py')),
                              str(lyrics or (m / 'lyrics.txt')), str(plan), '-o', str(lines)], allow=(1,))
    if not lines.is_file():
        raise ValueError(f'{v} 未对齐到歌词：确认歌曲与歌词一致或提供人工校准时间')
    rows = load(lines)
    if not rows or any(not all(math.isfinite(row[k]) for k in ('t0', 't1')) or
                       row['t0'] > row['t1'] or row['match'] < .5 for row in rows) or any(
                           b['t0'] < a['t0'] for a, b in zip(rows, rows[1:])):
        raise ValueError(f'{v} 对齐不可靠：复核 {lines.name} 并修正词级时间后重跑')
    return rows


def duration(path):
    return float(subprocess.check_output(['ffprobe', '-v', 'error', '-show_entries', 'format=duration',
                                          '-of', 'csv=p=0', str(path)], text=True))


def trim_intro(job, m, v, lines):
    """把第一句起唱之前的部分裁掉；返回裁掉的秒数和整体平移后的时间轴。"""
    cut = max(0.0, float(lines[0]['t0']) - INTRO_KEEP)
    if cut < .2:
        cut = 0.0
    if cut > TRIM_MAX:
        raise ValueError(f'{v} 前奏 {cut:.2f}s 超过 {TRIM_MAX}s，歌本身不对，换一版或重出，不硬裁')
    src = m / f'native/{v}.mp3'
    out = m / f'trim_{v}.mp3'
    if cut:
        run(job, f'裁前奏-{v}', ['ffmpeg', '-nostdin', '-v', 'error', '-y', '-ss', f'{cut:.3f}', '-i', str(src),
                                 '-af', 'afade=t=in:st=0:d=0.03', '-c:a', 'libmp3lame', '-b:a', '320k', str(out)])
    else:
        shutil.copy2(src, out)
    got, want = duration(out), duration(src) - cut
    if abs(got - want) > .5:
        raise ValueError(f'{v} 裁前奏后长度 {got:.2f}s 与预期 {want:.2f}s 不符，重做这一版')
    shifted = [dict(x, t0=round(x['t0'] - cut, 3), t1=round(x['t1'] - cut, 3)) for x in lines]
    # 唱得快时逐行时间轴会互相压到今天之前（识别噪声）：压平成背靠背，不据此换歌，也不改演唱。
    for a, b in zip(shifted, shifted[1:]):
        if b['t0'] < a['t1']:
            a['t1'] = round(max(a['t0'], b['t0']), 3)
    return round(cut, 3), shifted


def gaps(lines):
    """成片里真实的演唱空档（两句之间没人唱的地方），这是口播唯一能放的位置。"""
    out = []
    for i in range(len(lines) - 1):
        a, b = lines[i]['t1'], lines[i + 1]['t0']
        if b - a >= MIN_VOICE + VOICE_TAIL + .25:
            out.append(dict(index=i, after_line=i, start=a, end=b, seconds=round(b - a, 3)))
    return out


def pick_slots(found, want=3):
    """先挑 20 秒之前、够长的空档（开头留住人），再挑全片最长的；want 处，按时间先后排。"""
    ranked = sorted(found, key=lambda g: (g['start'] > 20, -g['seconds'], g['start']))
    return sorted(ranked[:want], key=lambda g: g['start'])


# ── 口播：先量间奏，再挑能装下的完整句 ────────────────────────────────
def pool(recipe, candidates):
    out = []
    for v in recipe['voice_pool']:
        c = candidates.get(v['id'])
        assert c and c.get('boundary_verified'), f'口播候选 {v["id"]} 不存在或边界未验证'
        assert v.get('reason') and v.get('claims_verified'), f'口播 {v["id"]} 缺语义确认'
        out.append(dict(id=v['id'], src=c['src'], a=list(c['a']), dur=round(c['a'][1] - c['a'][0], 3), text=c['text'],
                        reason=v['reason'], used=False))
    return out


def fit(slots, cands):
    """每处间奏先各挑一句最能用的：优先池子靠前、整句装得下；装完一轮再往还有富余的间奏里补，
    最多 MAX_VOICES 句。绝不截断、不变速、不把一句摊到两处。"""
    chosen = [dict(slot, voices=[], voice_seconds=0.0) for slot in slots]
    for slot in chosen:                                   # 第一轮：每处一句，短的间奏先挑，避免大间奏把好句子吃掉
        room = slot['seconds'] - VOICE_TAIL
        for c in cands:
            if c['used'] or c['dur'] < MIN_VOICE:
                continue
            if c['dur'] <= room + 1e-6:
                c['used'] = True; slot['voices'].append(dict(c, at=0.0))
                slot['voice_seconds'] = c['dur']; break
    total = sum(len(s['voices']) for s in chosen)
    while total < MAX_VOICES:                             # 还有额度：轮流加到富余最大、还装得下整句的那处
        progress = False
        for slot in sorted(chosen, key=lambda s: -(s['seconds'] - s['voice_seconds'])):
            room = slot['seconds'] - slot['voice_seconds'] - VOICE_TAIL
            if room < MIN_VOICE + .5:
                continue
            for c in cands:
                if c['used'] or c['dur'] < MIN_VOICE:
                    continue
                if c['dur'] <= room + 1e-6:
                    c['used'] = True; slot['voices'].append(dict(c, at=0.0))
                    slot['voice_seconds'] = round(slot['voice_seconds'] + c['dur'], 3)
                    total += 1; progress = True; break
            if total >= MAX_VOICES:
                break
        if not progress:
            break
    for slot in chosen:                                   # 每处从间奏尾部往前排，说完留 0.06s 进下一段演唱
        at = round(slot['end'] - VOICE_TAIL - slot['voice_seconds'], 3)
        for v in slot['voices']:
            v['at'] = at; at = round(at + v['dur'], 3)
        slot['voice_seconds'] = round(slot['voice_seconds'], 3)
    return chosen


def score(cut, slots, found):
    """先要该放的空档都放进了口播，再要句子用得足，最后才比前奏裁得少。"""
    want = min(3, len(found))
    filled = sum(1 for s in slots if s['voices'])
    n = sum(len(s['voices']) for s in slots)
    return (0 if filled >= want and n >= 2 else 1, -n, -len(found), cut)


# ── 混音 ─────────────────────────────────────────────────────────────
def mix(job, m, slots):
    song = m / 'song.mp3'
    ins, chains, labels = ['-i', str(song)], [], []
    spans = [(v['at'], v['at'] + v['dur']) for s in slots for v in s['voices']]
    duck = AU.duck_chain(spans)
    if duck:
        chains.append(f'[0:a]{duck}[bed]')
        labels.append('[bed]')
        print(f'口播时音乐压低 {AU.DUCK_DB:.0f} dB（{len(spans)} 处），人声抬高让人声更清楚')
    else:
        labels.append('[0:a]')
    k = 0
    for s in slots:
        for v in s['voices']:
            k += 1
            stem = Path(job) / 'assets/src/stems/htdemucs' / v['src'] / 'vocals.wav'
            ins += ['-ss', f'{v["a"][0]:.3f}', '-to', f'{v["a"][1]:.3f}', '-i', str(stem)]
            base = loudness(str(song), v['at'], v['dur'])
            gain = min(max(10 ** (((base + AU.VOICE_OVER_MUSIC_LU) - loudness(str(stem), v['a'][0], v['dur'])) / 20), .5), 4.0)
            ms = int(round(v['at'] * 1000))
            chains.append(f'[{k}:a]volume={gain:.2f},adelay={ms}|{ms}[v{k}]')
            labels.append(f'[v{k}]')
            v['gain'] = round(gain, 2)
    graph = ';'.join(chains + [f'{"".join(labels)}amix=inputs={len(labels)}:normalize=0,alimiter=limit=0.95[a]'])
    run(job, '混入原片口播', ['ffmpeg', '-nostdin', '-v', 'error', '-y', *ins, '-filter_complex', graph,
                              '-map', '[a]', '-c:a', 'libmp3lame', '-b:a', '320k', str(m / 'mix.mp3')])


# ── 主流程 ───────────────────────────────────────────────────────────
def evaluate(job, m, v, lyrics, recipe, cands, want=3):
    """量一版：对齐 → 裁前奏 → 检查成片时长 → 找空档 → 挑口播。不可用返回 None 并说明原因。"""
    dur = duration(m / f'native/{v}.mp3')
    try:
        lines = songplan(job, m, v, lyrics)
        cut, shifted = trim_intro(job, m, v, lines)
    except ValueError as e:
        print(f'{v}: {e}'); return None
    if not final_ok(dur - cut):
        print(f'{v}: 成片 {dur - cut:.2f}s，不在 {MIN_FINAL:.0f}–{MAX_FINAL:.0f}s（模型出了 {dur:.2f}s），跳过'); return None
    if lines[-1]['t1'] > dur - .2:
        print(f'{v}: 最后一句唱到 {lines[-1]["t1"]:.2f}s，歌只有 {dur:.2f}s（结尾被截），跳过'); return None
    if dur - cut - shifted[-1]['t1'] < 1.0:
        print(f'{v}: 结尾器乐不足 1 秒，跳过'); return None
    until = video_until(shifted[-1]['t1'], dur - cut)
    if not final_ok(until):
        print(f'{v}: 成片按最后一句 +2.4s 收尾是 {until:.2f}s，不在 {MIN_FINAL:.0f}–{MAX_FINAL:.0f}s（歌词与歌长没配上），跳过')
        return None
    if want <= 0:                                  # 纯音乐版：不找空档、不塞口播
        print(f'{v}: 成片 {dur - cut:.2f}s，裁前奏 {cut:.2f}s；纯音乐，不插口播')
        return (0, 0, 0, cut), cut, shifted, []
    found = gaps(shifted)
    if not found:
        print(f'{v}: 全片没有可用空档，此版不插播')
        return (1, 0, 0, cut), cut, shifted, []
    filled = fit(pick_slots(found, want), pool(recipe, cands))
    print(f'{v}: 成片 {dur - cut:.2f}s，裁前奏 {cut:.2f}s；空档 ' + ' / '.join(f'{g["seconds"]:.2f}s' for g in filled)
          + f'；口播 {sum(len(s["voices"]) for s in filled)} 句')
    return score(cut, filled, found), cut, shifted, filled


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('job', type=Path)
    ap.add_argument('--prepare', action='store_true', help='校验本单后导出歌词与曲风，不生成歌曲')
    args = ap.parse_args()
    job = args.job.resolve()
    with stage(job, '歌词与事实校验'):
        r = validate(job)
    m = job / 'assets/music'; (m / 'native').mkdir(parents=True, exist_ok=True)
    cands = {c['id']: c for c in load(job / 'assets/inv/voice-candidates.json')}
    mode = voice_mode(r, job)
    print(f'口播模式 {mode}：' + ('中间插原片口播，歌里留间奏' if mode == 'on'
                                  else '纯音乐，全片不放口播，歌里不留间奏（句间停顿尽量短于 3 秒）'))
    targets = list(r.get('break_targets') or [5.0, 5.5, 5.0])
    if mode == 'off':
        targets = []
    else:
        assert 2 <= len(targets) <= 4 and all(2.0 <= t <= 12.0 for t in targets), '间奏给 2–4 处，每处 2–12 秒'

    with stage(job, '曲风'):
        style = fast_style(r['style_id'], len(targets))
        neg = negative_for(r['style_id'])
        (m / 'style.txt').write_text(style + '\n\n--- negative ---\n' + neg + '\n')

    lyr = m / 'lyrics.txt'
    expected = lyrics_text(r, targets)
    if args.prepare:
        lyr.write_text(expected, encoding='utf-8')
        print(f'歌词与曲风 → {m}；用宿主出歌或授权歌曲，将原始 MP3 放入 {m / "native"}')
        return
    if not lyr.is_file() or lyr.read_text(encoding='utf-8') != expected:
        ap.error('请先用 --prepare 导出当前 recipe 的歌词，歌曲必须使用这份歌词')
    sources = sorted((m / 'native').glob('*.mp3'))
    if not sources:
        ap.error(f'缺歌曲：请将授权或宿主生成的 MP3 放入 {m / "native"}')
    best = None
    for source in sources:
        with stage(job, f'时间轴与口播匹配-{source.stem}'):
            got = evaluate(job, m, source.stem, lyr, r, cands, len(targets))
        if got and (best is None or got[0] < best[0]):
            best = (got[0], source.stem, *got[1:])
    if best is None:
        ap.error('没有可用的歌曲版本：核对歌词对齐和时长，更换输入，不裁尾或拉伸凑时长')
    _, v, cut, lines, filled = best
    shutil.copy2(m / f'trim_{v}.mp3', m / 'song.mp3')
    save(m / 'lines.json', lines)
    save(m / 'break-plan.json', dict(mode='music-first-fit-voices', selected=v, intro_trim=cut, slots=filled))
    if any(s['voices'] for s in filled):
        mix(job, m, filled)
    else:
        shutil.copy2(m / 'song.mp3', m / 'mix.mp3')
    report = dict(selected=v, intro_trim=cut, voice_mode=mode, duration=round(duration(m / 'mix.mp3'), 3),
                  voices=[dict(id=x['id'], dur=x['dur'], at=x['at'], text=x['text']) for s in filled for x in s['voices']],
                  slots=[dict(number=i + 1, after_line=s['after_line'], seconds=s['seconds'],
                              voice_seconds=s['voice_seconds'], voices=[x['id'] for x in s['voices']]) for i, s in enumerate(filled)],
                  style=style, targets=targets, tempo_mult=TEMPO_MULT, density_mult=DENSITY_MULT,
                  music_ops=['trim intro', 'mix original-clip voices into breaks'])
    save(m / 'build-report.json', report)
    print(json.dumps(dict(selected=v, intro_trim=cut, voices=len(report['voices']), out=str(m / 'mix.mp3')), ensure_ascii=False))


if __name__ == '__main__':
    sys.exit(main())
