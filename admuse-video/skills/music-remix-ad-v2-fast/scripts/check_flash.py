#!/usr/bin/env python3
"""混剪闪帧工具：按截取清单剪片段 + 在原片上下文里查闪帧 + 成片复核。所有混剪通用。

用法（路径都相对仓库根）：
  build  <清单.json>              按清单剪出全部片段（直接切，不定格），剪完自动跑 check
  check  <清单.json>              回到原片，带前后各 CONTEXT 秒查每段的首尾：
                                  ① 硬切：相邻两帧突然大变（上一镜残帧 / 下一镜的帧）
                                  ② 溶解/叠化：中间帧 = 前后两个画面按比例叠加（片段只截到过渡的头几帧时，
                                     只看片段本身查不出来，必须回原片看）
                                  ③ 截断口播：声音起止落在一个分句中间（按 <名>.asr.json 的标点分句；
                                     逗号/句号处才能切，切半句即报错）
                                  有问题给出建议的新起止秒数；改清单后重新 build。
  final  <成片.mp4> [--clips 片段...]   成片复核：只闪一两帧、和前后都不像的画面。
                                  --clips 给本单片段，用来排除原素材自带的快速转场。

清单格式（<工单>/assets/clips.json，路径相对工单目录）：
{
  "variants": {                      # 一份清单可以出多套片段，画面相同、声音来源不同
    "clips": {},                     #   目录名: {原片: 替换声音的文件}；{} = 用原片原声
    "clips_vox": {"assets/src2.mp4": "assets/stems/out/htdemucs/src2/vocals.wav"}
  },
  "clips": [
    {"id": "C1", "src": "assets/src2.mp4", "v": [36.30, 39.05]},
    {"id": "C2", "src": "assets/src3.mp4", "v": [37.88, 41.78], "a": [37.88, 42.06], "voiceover": true},
    {"id": "C3", "src": "assets/src4.mp4", "v": [10.0, 13.0], "audio_replaced": true}
  ]
}
"audio_replaced": true = 这一段的原片声音整段不要（画面配新配音），只查画面首尾，不查原声分句。
v = 画面窗口；a = 声音窗口（不写 = 同 v，画面声音一起直接切）。
声音必须是完整分句（逗号/句号处起止）；画面必须避开切点和转场。两者对不上时：
  · 画外配音（画面里的人不开口：产品特写、上脸演示、眼部特写）："a" 取完整分句、"v" 取干净画面、
    写 "voiceover": true —— 画面按 a/v 时长比匀速放慢或加快补齐（≤ MAX_RETIME），不定格、不错帧；
  · 出镜口播（看得到嘴）：不能变速（口型对不上），起止挪到别的分句边界或换一段。

退出码 0=通过；1=有问题。
"""
import json
import math
import os
import subprocess
import sys

import numpy as np

W, H = 144, 256
CUT = 0.10         # 相邻帧差超过它算硬切（同镜头内正常运动一般 <0.05）
EDGE = 0.30        # 片段首尾检查窗口（秒）
CONTEXT = 0.5      # check 时向画面窗口外多看的原片秒数
BLEND_SPAN = 0.2   # 溶解检测：拿前后各这么多秒的帧做两端
BLEND_D = 0.10     # 两端差异至少这么大才算可能是过渡
BLEND_RES = 0.25   # 中间帧与「两端按比例叠加」的残差 / 两端差异 < 它 → 判为溶解帧
WORD_TOL = 0.08    # 起止落进一个分句里超过这么多秒算截断口播（逐字时间本身有误差）
MAX_RETIME = 0.08  # 画外配音片段画面变速上限（±8%，成片 24fps、原片 25–30fps 时放慢不会出现重复帧）
PUNCT = '，。！？、；,.!?;'
MAX_FLASH = 0.25   # 成片里持续不超过这个时长的独立画面视为闪帧（秒）
DISTINCT = 0.7
SHARP = 0.9
SKIP_END = 2
MATCH = 0.04

_cache = {}


def fps_of(path):
    s = subprocess.run(['ffprobe', '-v', 'error', '-select_streams', 'v', '-show_entries',
                        'stream=avg_frame_rate', '-of', 'csv=p=0', path],
                       capture_output=True, text=True).stdout.strip()
    n, d = s.split('/')
    return float(n) / float(d)


def has_audio(path):
    return bool(subprocess.check_output(['ffprobe', '-v', 'error', '-select_streams', 'a:0',
                                         '-show_entries', 'stream=index', '-of', 'csv=p=0', str(path)]).strip())


def frames(path):
    """整条视频按平均帧率等间隔解码成 144×256 灰度帧（0–1），按路径缓存。
    变帧率视频不加 fps 滤镜时，ffmpeg 会按标称帧率补帧，帧号换成秒数就越往后偏得越多。"""
    if path not in _cache:
        fps = fps_of(path)
        raw = subprocess.run(['ffmpeg', '-nostdin', '-v', 'error', '-i', path, '-vf',
                              f'fps={fps:.6f},scale={W}:{H},format=gray', '-f', 'rawvideo', '-'],
                             capture_output=True).stdout
        f = np.frombuffer(raw, np.uint8).reshape(-1, H, W).astype(np.float32) / 255
        _cache[path] = (f, fps)
    return _cache[path]


def diff(a, b):
    return float(np.abs(a - b).mean())


def hard_cuts(f, lo, hi):
    """帧号 i ∈ [lo, hi)：第 i 帧与第 i-1 帧不是同一画面。"""
    lo = max(lo, 1)
    hi = min(hi, len(f))
    if hi <= lo:
        return []
    d = np.abs(f[lo:hi] - f[lo - 1:hi - 1]).mean(axis=(1, 2))
    return [lo + int(i) for i in np.where(d > CUT)[0]]


def blend_ranges(f, fps, lo, hi):
    """溶解/叠化帧区间（帧号，含两端）：中间帧 ≈ 前后各 BLEND_SPAN 秒两帧按比例叠加。
    人物动作、推拉运镜做不出这种线性叠加，所以不会误报。"""
    k = max(2, int(round(BLEND_SPAN * fps)))
    hits = []
    for i in range(max(lo, k), min(hi, len(f) - k)):
        a, b, x = f[i - k], f[i + k], f[i]
        d = b - a
        dd = float(np.abs(d).mean())
        if dd < BLEND_D:
            continue
        al = float(np.clip(((x - a) * d).sum() / max(float((d * d).sum()), 1e-9), 0, 1))
        if 0.15 < al < 0.85 and float(np.abs(x - (a + al * d)).mean()) / dd < BLEND_RES:
            hits.append(i)
    out = []
    for i in hits:
        if out and i - out[-1][1] <= 3:
            out[-1][1] = i
        else:
            out.append([i, i])
    # 检测到的是过渡中段，两端各向外扩 k/2 帧，覆盖刚开始/快结束、叠加比例很小的帧
    return [(max(0, a - k // 2), min(len(f) - 1, b + k // 2)) for a, b in out]


# ── 清单 ──────────────────────────────────────────────────────────────

def load_manifest(path):
    m = json.load(open(path))
    job = os.path.dirname(os.path.dirname(os.path.abspath(path)))  # <工单>/assets/clips.json → <工单>
    return m, job


def _norm(t):
    return ''.join(ch.lower() for ch in t if not ch.isspace() and ch not in PUNCT)


def clauses_of(src):
    """原片旁 <名>.asr.json → 分句列表 [(起, 止, 文本)]：按 sentences 的标点切分，
    逐字时间取自 segments（两者去标点后逐字对齐）。没有 asr 就返回 []。"""
    p = os.path.splitext(src)[0] + '.asr.json'
    if not os.path.exists(p):
        return []
    d = json.load(open(p))
    chars = []                                     # 每个字的 (起, 止)
    for g in d.get('segments', []):
        t = _norm(g.get('text', ''))
        for _ in t:
            chars.append((float(g['start']), float(g['end'])))
    out, k = [], 0
    for sen in d.get('sentences', []):
        buf = ''
        for ch in sen['text'] + '。':
            if ch in PUNCT:
                n = len(_norm(buf))
                if n and k + n <= len(chars):
                    out.append((chars[k][0], chars[k + n - 1][1], buf.strip()))
                    k += n
                buf = ''
            else:
                buf += ch
    return out


def check_manifest(path):
    m, job = load_manifest(path)
    bad = 0
    for c in m['clips']:
        src = os.path.join(job, c['src'])
        f, fps = frames(src)
        v0, v1 = c['v']
        a0, a1 = c.get('a', c['v'])
        # ffmpeg -ss/-to 取的是时间戳落在 [v0, v1) 内的帧：第一帧 = 起点之后的第一帧
        i0, i1 = math.ceil(v0 * fps - 1e-6), math.ceil(v1 * fps - 1e-6)   # 片段画面帧 = [i0, i1)
        e = int(round(EDGE * fps))
        ctx = int(round(CONTEXT * fps))
        cuts = hard_cuts(f, i0 - ctx, i1 + ctx)
        blends = blend_ranges(f, fps, i0 - ctx, i1 + ctx)
        problems = []
        replaced = c.get('audio_replaced') is True      # 原片声音整段不要：只查画面，原声分句无从谈起
        if 'a' in c and not replaced:
            if not c.get('voiceover'):
                problems.append('写了单独的声音窗口 a 但没标 "voiceover": true —— 只有画外配音能变速对齐，'
                                '出镜口播变速会口型不同步：删掉 a，或确认画面里的人不开口后加 voiceover')
            r = (a1 - a0) / max(v1 - v0, 1e-6) - 1
            if abs(r) > MAX_RETIME:
                problems.append(f'画面需变速 {r:+.1%}，超过 ±{MAX_RETIME:.0%}（看得出快慢）→ 换分句或换段')
        for ws, we, wt in ([] if replaced else clauses_of(src)):
            if ws + WORD_TOL < a0 < we - WORD_TOL:
                problems.append(f'声音起点截断分句「{wt}」({ws:.2f}–{we:.2f}) → 起点改到 {ws - 0.02:.2f}（分句开头）')
            if ws + WORD_TOL < a1 < we - WORD_TOL:
                problems.append(f'声音终点截断分句「{wt}」({ws:.2f}–{we:.2f}) → 终点改到 {we + 0.02:.2f}（分句说完）；'
                                f'画面到不了就把这一句留给画外配音变速补齐，或整句舍掉收到 ≤{ws:.2f}')
        # 硬切：落在首 EDGE 内 → 开头带上一镜；落在尾 EDGE 内 → 结尾带下一镜
        for i in cuts:
            if i0 < i <= i0 + e:
                problems.append(f'开头 {i / fps:.3f}s 硬切，前 {i - i0} 帧是上一镜 → 画面起点改为 ≥{(i + 1) / fps:.2f}')
            elif i1 - e <= i < i1:
                problems.append(f'结尾 {i / fps:.3f}s 硬切，最后 {i1 - i} 帧是下一镜 → 画面终点改为 ≤{(i - 1) / fps:.2f}')
        # 溶解：与首/尾 EDGE 窗口有重叠
        for a, b in blends:
            if a <= i0 + e and b >= i0:
                problems.append(f'开头碰到溶解过渡 {a / fps:.2f}–{b / fps:.2f}s → 画面起点改为 ≥{(b + 1) / fps:.2f}')
            elif a < i1 and b >= i1 - e:
                problems.append(f'结尾碰到溶解过渡 {a / fps:.2f}–{b / fps:.2f}s → 画面终点改为 ≤{(a - 1) / fps:.2f}')
        if problems:
            bad += 1
            print(f'✗ {c["id"]}  {c["src"]} 画面 {v0}–{v1}')
            for p in problems:
                print('    ' + p)
        else:
            sp = f'，画面变速 {(a1 - a0) / (v1 - v0) - 1:+.1%}' if 'a' in c and not replaced else ''
            print(f'✓ {c["id"]}  {c["src"]} 画面 {v0}–{v1} 声音 {a0}–{a1}：无硬切、无溶解'
                  + ('（原声被替换，不查分句）' if replaced else '、分句完整') + sp)
    n = len(m['clips'])
    print(f'\n{n - bad}/{n} 通过')
    return 1 if bad else 0


def build(path):
    m, job = load_manifest(path)
    for vdir, audio_map in m['variants'].items():
        out_dir = os.path.join(job, 'assets', vdir)
        os.makedirs(out_dir, exist_ok=True)
        for c in m['clips']:
            src = os.path.join(job, c['src'])
            asrc = os.path.join(job, audio_map[c['src']]) if c['src'] in audio_map else src
            v0, v1 = c['v']
            a0, a1 = c.get('a', c['v'])
            # 画外配音：画面匀速变速到声音长度（不定格）；其余 factor=1
            factor = (a1 - a0) / (v1 - v0)
            cmd = ['ffmpeg', '-nostdin', '-v', 'error', '-y',
                   '-ss', f'{v0}', '-to', f'{v1}', '-i', src,
                   '-ss', f'{a0}', '-to', f'{a1}', '-i', asrc,
                   '-map', '0:v', '-map', '1:a',
                   '-vf', f'setpts=PTS*{factor:.6f}', '-r', f'{fps_of(src):.3f}',
                   '-af', 'apad', '-t', f'{a1 - a0:.3f}',
                    '-c:v', 'libx264', '-crf', '16', '-preset', 'fast',
                    '-c:a', 'aac', '-b:a', '192k', '-ar', '48000',
                    os.path.join(out_dir, f'{c["id"]}.mp4')]
            subprocess.run(cmd, check=True)
        print(f'已剪 {len(m["clips"])} 段 → {os.path.relpath(out_dir)}')
    return check_manifest(path)


# ── 成片复核 ───────────────────────────────────────────────────────────

def sharpness(x):
    return float(np.abs(np.diff(x, axis=0)).mean() + np.abs(np.diff(x, axis=1)).mean())


def in_source(prev, seg, nxt, clips):
    """前一帧-闪帧-后一帧 是否在某个片段里按顺序就近连续出现（帧率换算会丢帧，允许间隔几帧）。"""
    for cf in clips:
        def hits(x):
            return set(np.where(np.abs(cf - x).mean(axis=(1, 2)) < MATCH)[0].tolist())
        hp, hs, hn = hits(prev), hits(seg[len(seg) // 2]), hits(nxt)
        for j in hp:
            for k in hs:
                if j < k <= j + 4 and any(k < l <= k + 4 for l in hn):
                    return True
    return False


def check_final(path, clip_paths=()):
    clips = [frames(c)[0] for c in clip_paths]
    f, fps = frames(path)
    cuts = hard_cuts(f, 1, len(f))
    max_len = max(1, int(round(MAX_FLASH * fps)))
    flashes = []
    for a, b in zip(cuts, cuts[1:]):
        if b - a > max_len or a < SKIP_END or b > len(f) - SKIP_END:
            continue
        prev, nxt, seg = f[a - 1], f[b], f[a:b]
        d_pn = diff(prev, nxt)
        d_sp = min(diff(x, prev) for x in seg)
        d_sn = min(diff(x, nxt) for x in seg)
        sharp_ratio = max(sharpness(x) for x in seg) / max(1e-6, (sharpness(prev) + sharpness(nxt)) / 2)
        if (d_sp >= CUT and d_sn >= CUT and d_sp >= DISTINCT * d_pn and d_sn >= DISTINCT * d_pn
                and sharp_ratio >= SHARP and not (clips and in_source(prev, seg, nxt, clips))):
            flashes.append((a / fps, b / fps, b - a))
    print(f'{os.path.basename(path)}：{len(f) / fps:.2f}s，切镜 {len(cuts)} 个')
    for s, e, n in flashes:
        print(f'✗ {s:.3f}s–{e:.3f}s 闪了 {n} 帧别的画面')
    print('✓ 无单帧闪帧' if not flashes else f'\n{len(flashes)} 处闪帧')
    print('（拼接处带进溶解过渡的头几帧，只能在原片上下文里查：以 check <清单> 结果为准）')
    return 1 if flashes else 0


if __name__ == '__main__':
    args = sys.argv[1:]
    if not args or args[0] not in ('build', 'check', 'final'):
        print(__doc__)
        sys.exit(2)
    cmd, rest = args[0], args[1:]
    if cmd == 'build':
        sys.exit(build(rest[0]))
    if cmd == 'check':
        sys.exit(check_manifest(rest[0]))
    clip_paths = rest[rest.index('--clips') + 1:] if '--clips' in rest else []
    finals = rest[:rest.index('--clips')] if '--clips' in rest else rest
    sys.exit(max(check_final(p, clip_paths) for p in finals))
