#!/usr/bin/env python3
"""页面生成（由 finish.py 调用）：画面轨 + 歌词卡 + 声音 → <工单号>.html。另提供响度测量和痛点词表。

读 assets/plan.json（band 横带）、assets/compiled.json（刀与口播）、assets/music/lines.json、assets/beats.js。
band = 歌词所在横带，写 [上沿, 下沿] 占画面高比例，下沿不超过 0.846（往下是警示语区）。
歌词直接压在原画面上：原片烧录的字幕已在 desub 里擦掉，画面不做任何遮挡层。
"""
import json
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import audio as AU  # noqa: E402

SKILL = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
W, H, FPS = 1080, 1920, 30
SAFE_BOTTOM = 1920 - 294       # 往下是后期警示语区，歌词条不能压进去
PAIN_TAGS = ('pain', 'neutral')  # 负面歌词能用的镜头类型


def die(msg):
    sys.exit('✗ ' + msg)


def target_size(plan):
    """成片目标尺寸：plan.size=[宽,高]（例如 720×1280）；版式仍按 1080×1920 排版，整屏缩放输出。"""
    size = plan.get('size') or [W, H]
    try:
        tw, th = int(size[0]), int(size[1])
    except (TypeError, ValueError, IndexError):
        die(f'size 写成 [宽, 高] 两个正整数，现在是 {size!r}')
    if tw <= 0 or th <= 0:
        die(f'size 写成 [宽, 高] 两个正整数，现在是 {size!r}')
    return tw, th


def load(job):
    a = os.path.join(job, 'assets')
    plan = json.loads(Path(a, 'plan.json').read_text(encoding='utf-8'))
    lines = json.loads(Path(a, 'music/lines.json').read_text(encoding='utf-8'))
    shots = {s['id']: s for s in json.loads(Path(a, 'inv/shots.json').read_text(encoding='utf-8'))}
    tf = Path(a, 'inv/tags.json')
    tags = json.loads(tf.read_text(encoding='utf-8')) if tf.exists() else {}
    tags = {k: v for k, v in tags.items() if v}
    bj = os.path.join(a, 'beats.js')
    if not os.path.exists(bj):
        die('缺 assets/beats.js：先跑 vk beats <工单>/assets/music/song.mp3 --fps 30 --js <工单>/assets/beats.js')
    txt = Path(bj).read_text(encoding='utf-8')
    beats = json.loads(txt[txt.index('{'):txt.rindex('}') + 1])
    return plan, lines, shots, tags, beats


# 正面/中性钩子段（[Verse 1 - Female Vocal - Ask]）里的负面字眼拦截；Ask 是兼容标签，不要求问句
NEG_WORDS = ('坏', '烂', '差', '难', '腥', '膻', '贵', '胖', '肿', '卡裆', '勒', '痒', '扎', '冻手', '麻烦', '脏', '假',
             '坑', '烦', '苦', '硬', '腻', '噎', '粗', '丑', '累', '疼', '痛', '不好', '不行', '不够', '没味', '寡淡', '臭')
# 中性复合词先摘掉再判负面字，避免「出差」「时差」被单字误拦。
NEUTRAL_IN_NEG = ('出差', '差旅', '时差', '差不多', '难得', '麻烦您', '顺便')


def neg_hits(text):
    t = text
    for w in NEUTRAL_IN_NEG:
        t = t.replace(w, '')
    return [w for w in NEG_WORDS if w in t]


def is_ask(ln):
    """正面/中性钩子段：[Verse 1 … - Ask]。可写场景、比喻或反差，不要求问句；不带负面形容。"""
    return re.match(r'verse\s*1\b', ln.get('section', ''), re.I) is not None and re.search(r'\bask\b', ln['section'], re.I)


def is_pain(ln):
    """负面痛点句 = 第一段主歌 [Verse 1 …] 里的每一句；正面/中性钩子段（- Ask）不算。"""
    return re.match(r'verse\s*1\b', ln.get('section', ''), re.I) is not None and not is_ask(ln)


def timeline(job):
    plan, lines, shots, tags, beats = load(job)
    c = json.load(open(os.path.join(job, 'assets/compiled.json')))
    return plan, lines, beats, c['pieces'], c['voices'], c['until']


def loudness(path, ss=None, t=None):
    cmd = ['ffmpeg', '-nostdin']
    if ss is not None:
        cmd += ['-ss', f'{ss}', '-t', f'{t}']
    cmd += ['-i', path, '-af', 'ebur128', '-f', 'null', '-']
    err = subprocess.run(cmd, capture_output=True, text=True).stderr
    m = re.findall(r'I:\s+(-?[\d.]+) LUFS', err)
    return float(m[-1]) if m else -70.0


def wrap(text, n=10):
    parts = text.split()
    rows, cur = [], ''
    for p in parts:
        if cur and len(cur) + len(p) > n:
            rows.append(cur)
            cur = p
        else:
            cur = (cur + ' ' + p).strip() if cur else p
    if cur:
        rows.append(cur)
    out = []
    for r in rows:   # 单块超长时硬折
        while len(r.replace(' ', '')) > n + 2:
            out.append(r[:n])
            r = r[n:].strip()
        out.append(r)
    return out


def wrap_said(text, n=12):
    """原声字卡按分句折行：标点留在句尾，行首不出现标点；太长的分句再硬折。"""
    clauses = [c for c in re.findall(r'[^，。！？、,.!?]+[，。！？、,.!?]*', text.strip('，。,. '))]
    rows, cur = [], ''
    for c in clauses:
        if cur and len(cur) + len(c) > n:
            rows.append(cur)
            cur = ''
        while len(c) > n + 2:
            rows.append(c[:n])
            c = c[n:]
        cur += c
    if cur:
        rows.append(cur)
    return rows


def desub_bands(job):
    """每条原片被擦掉字幕的位置（相对画面高的 [上沿, 下沿]），来自擦字幕时记下的检测结果。"""
    p = os.path.join(job, 'assets/src/desub/index.json')
    if not os.path.exists(p):
        return {}
    try:
        idx = json.loads(Path(p).read_text(encoding='utf-8'))
    except ValueError:
        return {}
    return {k: v['sub_band'] for k, v in idx.items() if v.get('sub_band')}


def band_for(t0, t1, pieces, bands, fallback):
    """这张字卡该写在哪：取这段时间在播的原片的擦除带的并集，没信息时用设计带。"""
    hit = [bands[p['src']] for p in pieces
           if bands.get(p.get('src')) and p['t1'] > t0 and p['t0'] < t1]
    if not hit:
        return fallback
    return min(h[0] for h in hit), max(h[1] for h in hit)


def place_caps(job, caps, pieces, b0, b1):
    """逐张字卡算位置与字号：中心对原字幕中心，覆盖擦出来的那条淡痕；不越警示语区。

    原字幕每条原片一个位置（有的偏上有的偏下），字卡跟着它自己那段时间在播的原片走。
    """
    bands = desub_bands(job)
    band_h = int((b1 - b0) * H)
    for c in caps:
        lo, hi = band_for(c['t0'], c['t1'], pieces, bands, (b0, b1))
        center = (lo + hi) / 2 * H
        n = max(len(r.replace(' ', '')) for r in c['rows'])
        if c['part'] == 'voice':
            c['size'] = 64
        else:
            c['size'] = min((band_h - 40) // max(len(c['rows']), 1), 100, 960 // max(n, 1))
        block = len(c['rows']) * c['size'] * 1.12 + c['size'] * 0.30   # 行高 + 描边外扩
        c['height'] = round(block)
        c['top'] = round(min(max(center - block / 2, 8), SAFE_BOTTOM - block))
    return caps


def duck_bed(job, song, voices, until):
    """把歌做成一条「口播时自动让路」的伴奏，口播窗口内压低 DUCK_DB，成片音轨直接用它。"""
    out = os.path.join(job, 'assets/music/bed.mp3')
    chain = AU.duck_chain([(v['at'], v['at'] + v['dur']) for v in voices])
    subprocess.run(['ffmpeg', '-nostdin', '-v', 'error', '-y', '-i', song,
                    '-af', f'{chain},atrim=0:{until:.3f}', '-c:a', 'libmp3lame', '-b:a', '192k', out],
                   check=True)
    return 'assets/music/bed.mp3'


def cmd_page(job):
    plan, lines, beats, pieces, voices, until = timeline(job)
    jid = os.path.basename(job.rstrip('/'))
    track = os.path.join(job, 'assets/track/video.mp4')
    if not os.path.exists(track):
        die(f'缺 {track}：画面轨由 finish.py 生成')
    b0, b1 = plan.get("band", [0.68, 0.84])
    if b1 * H > SAFE_BOTTOM:
        die(f'band 下沿 {b1} 压进了警示语区：最多写到 {SAFE_BOTTOM / H:.3f}')
    caps = []
    hl = {}
    for c in plan['cover']:
        if 'line' in c and c.get('hl'):
            hl[c['line']] = c['hl']
    for k, ln in enumerate(lines):
        if ln['t0'] >= until:
            break
        nxt = lines[k + 1]['t0'] if k + 1 < len(lines) else until
        last = k + 1 >= len(lines) or nxt >= until
        caps.append({'t0': round(ln['t0'] - 0.08, 3),
                     't1': round(until if last else min(nxt - 0.04, ln['t1'] + 0.8, until), 3),
                     'rows': wrap(ln['text']), 'hl': hl.get(ln['i'], []), 'part': ln['part']})
    song = os.path.join(job, 'assets/music/song.mp3')
    bed = duck_bed(job, song, voices, until) if voices else 'assets/music/song.mp3'
    audio = [{'src': bed, 'at': 0, 'dur': round(until, 3), 'fadeOut': 1.5, 'volume': 1}]
    for v in voices:
        f = os.path.join(job, 'assets/mr_vox', v['id'] + '.wav')
        gain_db = (loudness(song, v['at'], v['dur']) + AU.VOICE_OVER_MUSIC_LU) - loudness(f)
        g = round(min(max(10 ** (gain_db / 20), 0.5), 4.0), 2)
        audio.append({'src': f'assets/mr_vox/{v["id"]}.wav', 'at': v['at'], 'volume': g})
        caps.append({'t0': v['at'], 't1': round(v['at'] + v['dur'] + 0.3, 3), 'rows': wrap_said(v['text']),
                     'hl': [], 'part': 'voice'})
        print(f'原声 {v["id"]} 音量 ×{g}（口播段音乐压低 {AU.DUCK_DB:.0f} dB，人声比原音乐高约 '
              f'{AU.VOICE_OVER_MUSIC_LU:.0f} LU）')
    caps.sort(key=lambda c: c['t0'])
    for a, b in zip(caps, caps[1:]):   # 下一张字卡出现就收起上一张
        a['t1'] = round(min(a['t1'], b['t0'] - 0.02), 3)    # 负面歌词卡唱完后会多停一会儿：一旦切到不是 pain / neutral 的镜头就立刻收起，负面字不压在商品画面上
    tags = load(job)[3]
    pain_t0 = {round(ln['t0'] - 0.08, 3) for ln in lines if is_pain(ln)}
    for c in caps:
        if c['part'] == 'voice' or c['t0'] not in pain_t0:
            continue
        for p in pieces:
            if p['t0'] > c['t0'] and p['t0'] < c['t1'] and tags.get(p.get('shot', ''), '') not in PAIN_TAGS:
                c['t1'] = round(p['t0'] - 0.02, 3)
                break
    place_caps(job, caps, pieces, b0, b1)
    data = {'W': W, 'H': H, 'FPS': FPS, 'SAFE': SAFE_BOTTOM,
            'duration': round(until, 3), 'track': 'assets/track/video.mp4', 'caps': caps}
    fonts = os.path.join(job, 'assets/fonts')
    os.makedirs(fonts, exist_ok=True)
    from videokit.fonts import font_file
    from videokit.host import resource_root, workspace_root

    if not os.path.exists(os.path.join(fonts, 'SourceHanSansSC-Heavy.otf')):
        shutil.copy(font_file('SourceHanSansSC-Heavy.otf', workspace_root() or Path.cwd()), fonts)
    for f in ('anim.js', 'media.js'):
        shutil.copy(resource_root() / 'examples/native-code' / f, job)
    tpl = Path(SKILL, 'templates/page.html').read_text(encoding='utf-8')
    tw, th = target_size(plan)
    html = tpl.replace('/*__CSSW__*/', f'{tw}px').replace('/*__CSSH__*/', f'{th}px') \
              .replace('/*__SX__*/', f'{tw / W:.6f}').replace('/*__SY__*/', f'{th / H:.6f}') \
              .replace('/*__W__*/', str(tw)).replace('/*__H__*/', str(th)) \
              .replace('/*__AUDIO__*/[]', json.dumps(audio, ensure_ascii=False)) \
              .replace('/*__DATA__*/{}', json.dumps(data, ensure_ascii=False))
    out = os.path.join(job, jid + '.html')
    Path(out).write_text(html, encoding='utf-8')
    print(f'页面 → {out}（{tw}×{th}，{until:.1f}s，{len(pieces)} 刀合成一条画面轨，歌词卡 {len(caps)} 张）')


if __name__ == '__main__':
    if len(sys.argv) != 3 or sys.argv[1] != 'page':
        sys.exit(__doc__)
    cmd_page(sys.argv[2].rstrip('/'))
