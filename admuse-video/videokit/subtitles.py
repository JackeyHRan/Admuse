"""公共烧录字幕处理：下方 OCR 定位、局部边界填充、字幕轨原位布局。

只处理调用方显式提供的本地素材，不推断其业务角色、不调用擦除模型。
检测计划绑定素材 SHA256；不确定文字保留。回贴使用现有 CaptionTrack。
"""
from __future__ import annotations

import difflib
import hashlib
import json
import math
import os
import re
import subprocess
import tempfile
from pathlib import Path
from typing import Sequence

from . import media
from .model import DataError
from .process import child_env

VERSION = 1
PROTECTED = ('使用效果', '因人而异', '仅供参考', '免责声明', '风险提示', '广告',
             '剧情演绎', '虚构', '请勿模仿', '未成年人', 'AI生成', 'AI标识', '妙思')


def _norm(text):
    return re.sub(r'[^\w\u4e00-\u9fff]', '', str(text)).lower()


def validate_region(region: Sequence[float]) -> tuple[float, float, float, float]:
    """归一化的 [left, top, right, bottom]，与原片画幅同一比例。"""
    try:
        box = tuple(float(x) for x in region)
    except (TypeError, ValueError):
        raise DataError('字幕区域应为四个 0–1 数字 [left, top, right, bottom]') from None
    if len(box) != 4 or not all(math.isfinite(x) for x in box) or not (
            0 <= box[0] < box[2] <= 1 and 0 <= box[1] < box[3] <= 1):
        raise DataError('字幕区域应满足 0≤left<right≤1、0≤top<bottom≤1；不能用像素坐标')
    return box


def safe_region(region, width: int, height: int):
    """保持检测中心；只有侵入安全区才平移或收窄，返回归一化区域。"""
    l, t, r, b = validate_region(region)
    margin = 31 / 720 if height > width else 32 / 1280
    bottom = 1 - 196 / 1280 if height > width else 1 - 26.7 / 720
    top = 0 if height > width else 26.7 / 720
    w, h = min(r - l, 1 - 2 * margin), min(b - t, bottom - top)
    x = min(max((l + r - w) / 2, margin), 1 - margin - w)
    y = min(max((t + b - h) / 2, top), bottom - h)
    return (x, y, x + w, y + h)


def map_region(region, source_width: int, source_height: int, width: int, height: int):
    """复用画面归一化的 cover/居中裁切几何，把源片字幕坐标映射到成片。"""
    l, t, r, b = validate_region(region)
    scale = max(width / source_width, height / source_height)
    dx, dy = (source_width * scale - width) / 2, (source_height * scale - height) / 2
    box = (max(0, (l * source_width * scale - dx) / width),
           max(0, (t * source_height * scale - dy) / height),
           min(1, (r * source_width * scale - dx) / width),
           min(1, (b * source_height * scale - dy) / height))
    try:
        return validate_region(box)
    except DataError:
        raise DataError('原字幕位置被画幅居中裁切完全裁掉；请保留原画幅或重新指定字幕区域') from None


def apply_region(line, region, width: int, height: int):
    """现有字幕分块/ASR 时序不变；只设置单行位置并按可读字宽收字号。"""
    from .timeline.subtitle import _eff_len
    region = safe_region(region, width, height)
    available_w = (region[2] - region[0]) * width
    available_h = (region[3] - region[1]) * height
    fs = min(line.font_size, math.floor((available_w - 8) / max(1, _eff_len(line.text))),
             math.floor((available_h - 6) / 1.4))
    if fs < 12 * height / 1280:
        raise DataError('原位字幕区域太窄或太矮，新字幕字号会不可读；请缩短每行字数或扩大 subtitle_region')
    line.region, line.font_size = region, fs
    return line


def _digest(source):
    h = hashlib.sha256()
    with Path(source).open('rb') as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b''):
            h.update(chunk)
    return h.hexdigest()


def _source(source):
    source = Path(source)
    if not source.is_file():
        raise DataError('字幕处理需要已有的本地视频；请先下载到本单 assets 后再传路径')
    info = media.probe(source)
    if not info.has_video or info.width < 8 or info.height < 8 or info.video_duration <= 0 or info.fps <= 0:
        raise DataError('素材没有有效的视频画面或时长；请换用正常本地视频')
    return source, info


def _json_output(path, value):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, name = tempfile.mkstemp(prefix='.subtitle-plan-', suffix='.json', dir=path.parent)
    try:
        with os.fdopen(fd, 'w', encoding='utf-8') as f:
            json.dump(value, f, ensure_ascii=False, indent=2, allow_nan=False)
        os.link(name, path)  # 独占原子提交，写失败/并行竞争都不会留下半截输出
    except FileExistsError:
        raise DataError(f'输出已存在：{path}；请读取复用或改用新的输出文件名') from None
    finally:
        Path(name).unlink(missing_ok=True)


def validate_ranges(ranges, duration):
    """调用方显式选出的半开时间区间（秒）；空/越界/重叠一律拒绝。"""
    try:
        out = sorted((float(a), float(b)) for a, b in ranges)
        if not out or any(not math.isfinite(x) for row in out for x in row):
            raise ValueError
        if any(not 0 <= a < b <= duration + .001 for a, b in out):
            raise ValueError
        if any(b > c for (a, b), (c, d) in zip(out, out[1:])):
            raise ValueError
    except (TypeError, ValueError):
        raise DataError('处理区间应为非空 [[start,end],…]（秒），必须在当前素材内且互不重叠') from None
    return out


def sampling_schedule(ranges, *, sample_fps=1.0, max_samples=120):
    """低配预算：串行 OCR，总帧数封顶；各处理区间至少一帧，不扫区间外。"""
    if not math.isfinite(sample_fps) or not .2 <= sample_fps <= 10:
        raise DataError('sample_fps 应在 0.2–10')
    if type(max_samples) is not int or not 1 <= max_samples <= 2000 or len(ranges) > max_samples:
        raise DataError('max_samples 应在 1–2000，且不少于处理区间数；低配默认 120')
    counts = [max(1, math.ceil((b - a) * sample_fps)) for a, b in ranges]
    budget = max_samples
    if sum(counts) > budget:
        counts = [1] * len(ranges)
        remaining = budget - len(ranges)
        weights = [b - a for a, b in ranges]
        total = sum(weights)
        shares = [remaining * w / total for w in weights]
        counts = [n + int(q) for n, q in zip(counts, shares)]
        left = budget - sum(counts)
        for i in sorted(range(len(ranges)), key=lambda i: shares[i] % 1, reverse=True)[:left]:
            counts[i] += 1
    return [{'start': a, 'end': b, 'count': n, 'sample_fps': n / (b - a),
             'times': [a + (i + .5) * (b - a) / n for i in range(n)]}
            for (a, b), n in zip(ranges, counts)]


def load_plan(path_or_dict):
    try:
        plan = path_or_dict if isinstance(path_or_dict, dict) else json.loads(Path(path_or_dict).read_text())
    except (OSError, ValueError):
        raise DataError('字幕检测计划文件不存在或不是有效 JSON；请重新运行 vk subtitle detect') from None
    if not isinstance(plan, dict) or plan.get('version') != VERSION:
        raise DataError('字幕检测计划版本不支持；请重新运行 vk subtitle detect')
    try:
        w, h, duration = int(plan['width']), int(plan['height']), float(plan['duration'])
        fps = float(plan['fps'])
        if min(w, h) < 8 or not math.isfinite(duration) or duration <= 0 or not math.isfinite(fps) or fps <= 0:
            raise ValueError
        if not re.fullmatch('[a-f0-9]{64}', plan['source_sha256']):
            raise ValueError
        ranges = validate_ranges(plan['ranges'], duration)
        regions = plan['regions']
        if not isinstance(regions, list):
            raise ValueError
        for row in regions:
            a, b = float(row['start']), float(row['end'])
            box = row['box']
            if not all(math.isfinite(x) for x in (a, b)) or not any(x <= a < b <= y + .000001 for x, y in ranges):
                raise ValueError
            if len(box) != 4 or any(type(x) is not int for x in box) or not (
                    1 <= box[0] < box[2] < w - 1 and 1 <= box[1] < box[3] < h - 1):
                raise ValueError
        for i, row in enumerate(regions):
            for other in regions[i + 1:]:
                if max(row['start'], other['start']) >= min(row['end'], other['end']):
                    continue
                x, y = row['box'], other['box']
                if max(x[0], y[0]) < min(x[2], y[2]) and max(x[1], y[1]) < min(x[3], y[3]):
                    raise ValueError
        if plan.get('placement') is not None:
            validate_region(plan['placement'])
        for row in plan.get('placements', []):
            if (row['start'], row['end']) not in ranges:
                raise ValueError
            if row['region'] is not None:
                validate_region(row['region'])
    except (KeyError, ValueError, TypeError):
        raise DataError('字幕检测计划的画幅、时间或框坐标无效；请重新检测，不要手改擦除框') from None
    return plan


def region_from_plan(path_or_dict, *, span=None):
    """任意画布单镜原位区域；混合整片可传 span=(start,end) 取该段区域。"""
    plan = load_plan(path_or_dict)
    placement = plan.get('placement')
    if span is not None:
        a, b = validate_ranges([span], plan['duration'])[0]
        rows = [r for r in plan.get('placements', []) if r['start'] == a and r['end'] == b]
        placement = rows[0]['region'] if len(rows) == 1 else None
    if not plan['regions'] or placement is None:
        raise DataError('没有该段可信的单一原字幕区域，不能声称原位回贴；请拆分位置稳定的片段或提供人工确认的位置')
    return validate_region(placement)


def _asr_rows(asr):
    if asr is None:
        return []
    d = asr if isinstance(asr, (dict, list)) else json.loads(Path(asr).read_text())
    rows = d.get('sentences', []) if isinstance(d, dict) else d
    out = []
    try:
        for row in rows:
            a, b = float(row['start']), float(row['end'])
            if not all(math.isfinite(x) for x in (a, b)) or not 0 <= a < b:
                raise ValueError
            out.append((a, b, _norm(row['text'])))
    except (KeyError, ValueError, TypeError):
        raise DataError('ASR 应为 sentences 列表，每句含 start/end（秒）和 text；时间必须相对当前片段') from None
    if not out:
        raise DataError('ASR 文件没有句子时间；请提供 vk asr 的 sentences，或省略 --asr 使用保守位置判定')
    return out


def classify_samples(samples, *, width, height, duration, sample_fps, asr=None):
    """纯逻辑：稳定下方行带 + 文本变化，或同时段 ASR 匹配；静态/风险文字保留。"""
    asr_rows = _asr_rows(asr) if asr is not None else []
    groups, kept = [], []
    for row in samples:
        row = dict(row)
        l, t, r, b = row['box']
        text, tm = _norm(row['text']), row['time']
        reason = ''
        if any(_norm(x) in text for x in PROTECTED):
            reason = 'protected_text'
        elif row['confidence'] < .65:
            reason = 'low_confidence'
        elif not text or (b - t) > .09 * height or (r - l) < .025 * width or abs((l + r) / 2 - width / 2) > .20 * width:
            reason = 'not_centered_subtitle'
        if reason:
            kept.append(dict(row, reason=reason))
            continue
        match = any(a - .8 <= tm <= z + .8 and len(text) >= 2 and
                    (text in spoken or difflib.SequenceMatcher(None, text, spoken).ratio() >= .78)
                    for a, z, spoken in asr_rows)
        row['asr_match'] = match
        cy = (t + b) / 2
        group = next((g for g in groups if abs(g['cy'] - cy) <= max(.012 * height, b - t)), None)
        if group is None:
            group = {'cy': cy, 'rows': []}
            groups.append(group)
        group['rows'].append(row)
    regions, boxes, bands = [], [], []
    for g in groups:
        rows = g['rows']
        unique = []
        for row in rows:
            text = _norm(row['text'])
            if not any(difflib.SequenceMatcher(None, text, s).ratio() >= .75 for s in unique):
                unique.append(text)
        dynamic = len(unique) >= 2 and len({r['time'] for r in rows}) >= 3
        accepted = [r for r in rows if r['asr_match'] or (not asr_rows and dynamic)]
        if not accepted:
            kept.extend(dict(r, reason='static_or_uncertain') for r in rows)
            continue
        pad = max(4, round(height / 240))
        box = [max(1, min(r['box'][0] for r in accepted) - pad),
               max(1, min(r['box'][1] for r in accepted) - pad),
               min(width - 2, max(r['box'][2] for r in accepted) + pad),
               min(height - 2, max(r['box'][3] for r in accepted) + pad)]
        # 不以字幕之名顺手抹掉同带的风险/静态文字，冲突时整个行带保留。
        uncertain = kept + [dict(r, reason='asr_mismatch') for r in rows if r not in accepted]
        overlaps = lambda q: max(box[0], q[0]) < min(box[2], q[2]) and max(box[1], q[1]) < min(box[3], q[3])
        if any(overlaps(k['box']) for k in uncertain):
            kept.extend(dict(r, reason='retained_text_overlap') for r in rows)
            continue
        kept.extend(r for r in uncertain if r not in kept)
        boxes.append(box)
        bands.append({'box': box, 'anchors': accepted})
        # OCR 是定位锚点。检测随后在可信行带内逐帧匹配字形，不能把采样周期当字幕时长。
        half = .5 / sample_fps
        for row in sorted(accepted, key=lambda r: r['time']):
            a, b = max(0, row['time'] - half), min(duration, row['time'] + half)
            if regions and regions[-1]['box'] == box and a <= regions[-1]['end'] + .001:
                regions[-1]['end'] = b
            else:
                regions.append({'start': a, 'end': b, 'box': box})
    # 多个垂直行带无法用单行原位布局表达：擦除仍有分时框，回贴需人工确认。
    placement = None
    if len(boxes) == 1:
        l, t, r, b = boxes[0]
        placement = [l / width, t / height, r / width, b / height]
    return {'regions': sorted(regions, key=lambda r: r['start']), 'placement': placement,
            'bands': bands, 'retained': kept, 'status': 'detected' if regions else 'uncertain'}


def ink_signature(frame):
    """轻量描边字前景：亮色低饱和字芯 + 邻近暗描边，不识别文字、不调用模型。"""
    import cv2
    import numpy as np
    cv2.setNumThreads(1)
    grey = cv2.cvtColor(frame, cv2.COLOR_RGB2GRAY)
    dark = cv2.erode(grey, np.ones((7, 7), np.uint8))
    return ((grey >= 190) & (frame.max(2).astype(np.int16) - frame.min(2) <= 80) &
            (dark <= 110) & (grey.astype(np.int16) - dark >= 90)).astype(np.uint8)


def ink_matches(template, current):
    """双向覆盖，容忍1像素压缩/缩放抖动；不同文字/空画面不能只凭局部相似通过。"""
    import cv2
    if template.shape != current.shape or min(template.sum(), current.sum()) < 16:
        return False
    kernel = cv2.getStructuringElement(cv2.MORPH_RECT, (3, 3))
    a = (template & cv2.dilate(current, kernel)).sum() / template.sum()
    b = (current & cv2.dilate(template, kernel)).sum() / current.sum()
    return min(a, b) >= .80


def tracked_regions(matches, *, fps, box):
    """流式帧匹配转半开区间；只补同一字形两侧证实的单帧漏匹配，不跨句/跨范围。"""
    regions, start, end, previous = [], None, None, set()
    for index, keys in matches:
        if not keys:
            continue
        if start is not None and (index == end or (index == end + 1 and previous & keys)):
            end = index + 1
        else:
            if start is not None:
                regions.append({'start': start / fps, 'end': end / fps, 'box': box})
            start, end = index, index + 1
        previous = keys
    if start is not None:
        regions.append({'start': start / fps, 'end': end / fps, 'box': box})
    return regions


def _lane_frames(source, mi, box, sampling, *, sampled):
    """每次一个串行解码器，只传可信局部行带小图；不缓存全片、不OCR每一帧。"""
    import numpy as np
    l, t, r, b = box
    width = min(r - l, 512)
    height = max(2, round((b - t) * width / (r - l)))
    if sampled:
        start, count = sampling['times'][0], len(sampling['times'])
        select = f"select='gte(t,selected_n/{sampling['sample_fps']:.9f})',"
        indices = sampling['times']
    else:
        first = math.ceil(sampling['start'] * mi.fps - 1e-7)
        count = math.ceil(sampling['end'] * mi.fps - 1e-7) - first
        start, select = first / mi.fps, ''
        indices = range(first, first + count)
    cmd = [media.FFMPEG, '-v', 'error', '-threads', '1', '-filter_threads', '1',
           '-ss', f'{start:.9f}', '-i', str(source), '-map', '0:v:0', '-an', '-vf',
           f'{select}crop={r-l}:{b-t}:{l}:{t}:exact=1,scale={width}:{height}',
           '-vsync', '0', '-frames:v', str(count), '-pix_fmt', 'rgb24', '-threads', '1', '-f', 'rawvideo', '-']
    with tempfile.TemporaryFile() as errors:
        p = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=errors, env=child_env())
        try:
            for index in indices:
                data = p.stdout.read(width * height * 3)
                if len(data) != width * height * 3:
                    raise RuntimeError('字幕字形跟踪抽帧不完整，本次没有提交检测计划')
                yield index, np.frombuffer(data, np.uint8).reshape(height, width, 3)
            if p.wait(timeout=120):
                errors.seek(0)
                raise RuntimeError('字幕字形跟踪失败：' + errors.read().decode(errors='replace')[-600:])
        finally:
            if p.poll() is None:
                p.kill(); p.wait()
            p.stdout.close()


def refine_temporal(source, result, sampling, mi):
    """OCR可信锚点 -> 同位置字芯匹配 -> 实际帧边界。无可靠字芯时保留粗计划并标明。"""
    regions, reports = [], []
    for band in result['bands']:
        box, anchors = band['box'], band['anchors']
        by_time, templates = {}, []
        for anchor in anchors:
            by_time.setdefault(anchor['time'], []).append(anchor)
        for time, frame in _lane_frames(source, mi, box, sampling, sampled=True):
            ink = ink_signature(frame)
            sx, sy = ink.shape[1] / (box[2]-box[0]), ink.shape[0] / (box[3]-box[1])
            for anchor in by_time.get(time, []):
                a = anchor['box']
                rect = [max(0, math.floor((a[0]-box[0]) * sx)-2),
                        max(0, math.floor((a[1]-box[1]) * sy)-2),
                        min(ink.shape[1], math.ceil((a[2]-box[0]) * sx)+2),
                        min(ink.shape[0], math.ceil((a[3]-box[1]) * sy)+2)]
                l, t, r, b = rect
                template = ink[t:b, l:r].copy()
                if template.size and 16 <= template.sum() <= .50 * template.size:
                    templates.append((time, _norm(anchor['text']), rect, template))
        report = {'start': sampling['start'], 'end': sampling['end'], 'box': box,
                  'anchors': len(anchors), 'usable_anchors': len(templates)}
        # 非亮色描边字体、缩放太小等不能凭像素假称逐帧跟踪成功。
        if len(templates) != len(anchors):
            regions.extend(r for r in result['regions'] if r['box'] == box)
            reports.append(dict(report, status='sampling_only'))
            continue
        radius = 1.5 / sampling['sample_fps']
        def matches():
            for index, frame in _lane_frames(source, mi, box, sampling, sampled=False):
                ink = ink_signature(frame)
                keys = set()
                for time, text, (l, t, r, b), template in templates:
                    if abs(index / mi.fps - time) <= radius and ink_matches(template, ink[t:b, l:r]):
                        keys.add(text)
                yield index, keys
        refined = tracked_regions(matches(), fps=mi.fps, box=box)
        # 模板可用但未跟踪到任何字时，不用扩大擦除窗口掩盖失败。
        if not refined:
            regions.extend(r for r in result['regions'] if r['box'] == box)
            reports.append(dict(report, status='sampling_only'))
            continue
        regions.extend(refined)
        reports.append(dict(report, status='tracked', frames=sum(round((r['end']-r['start'])*mi.fps) for r in refined)))
    return regions, reports


def detect(source, *, ranges=None, whole_clip=False, output=None, sample_fps=1.0,
           max_samples=120, ocr_width=512, roi_top=.45, asr=None):
    """低配串行 OCR；必须显式给处理范围，或确认输入整个片段均需处理。"""
    source, mi = _source(source)
    if (ranges is None) == (not whole_clip):
        raise DataError('必须给 ranges（只含需擦除的解说时间段），或 whole_clip=True 确认整个输入片段；不能同时给')
    selected = validate_ranges([[0, mi.video_duration]] if whole_clip else ranges, mi.video_duration)
    if not math.isfinite(roi_top) or not .3 <= roi_top <= .8 or type(ocr_width) is not int or not 256 <= ocr_width <= 1024:
        raise DataError('roi_top 应在 0.3–0.8，ocr_width 应在 256–1024（低配默认 512）')
    if output is not None and Path(output).exists():
        raise DataError('检测计划输出已存在；请读取复用或使用新的文件名')
    schedule = sampling_schedule(selected, sample_fps=sample_fps, max_samples=max_samples)
    if asr is not None:
        _asr_rows(asr)  # 识别前验证，避免低配机器白跑
    from .render.ocr import scan_boxes
    samples, regions, retained, placements, temporal = [], [], [], [], []
    for sampling in schedule:
        rows = scan_boxes(source, sampling, roi_top=roi_top, max_width=ocr_width, info=mi)
        samples.extend(rows)
        result = classify_samples(rows, width=mi.width, height=mi.height,
                                  duration=mi.video_duration, sample_fps=sampling['sample_fps'], asr=asr)
        result['regions'], reports = refine_temporal(source, result, sampling, mi)
        temporal.extend(reports)
        # 粗计划/帧对齐的窗均不得越过调用方给出的解说段边界。
        for row in result['regions']:
            row['start'] = max(sampling['start'], row['start'])
            row['end'] = min(sampling['end'], row['end'])
        regions.extend(result['regions'])
        retained.extend(result['retained'])
        placements.append({'start': sampling['start'], 'end': sampling['end'], 'region': result['placement']})
    placement = placements[0]['region'] if len(placements) == 1 else None
    plan = dict(version=VERSION, source_sha256=_digest(source), source_name=source.name,
                width=mi.width, height=mi.height, duration=mi.video_duration, fps=mi.fps,
                ranges=[list(r) for r in selected], sampling=schedule,
                sample_fps=sample_fps, max_samples=max_samples, ocr_width=ocr_width, roi_top=roi_top,
                samples=samples, regions=regions, retained=retained, placements=placements,
                temporal_refinement=temporal, placement=placement, status='detected' if regions else 'uncertain')
    load_plan(plan)
    if output is not None:
        _json_output(output, plan)
    return plan


def _fill_weights(box):
    import numpy as np
    l, t, r, b = box
    h, w = b - t, r - l
    yy = np.arange(1, h + 1, dtype=np.float32)[:, None, None]
    xx = np.arange(1, w + 1, dtype=np.float32)[None, :, None]
    raw = [1 / yy ** 2, 1 / (h + 1 - yy) ** 2, 1 / xx ** 2, 1 / (w + 1 - xx) ** 2]
    total = sum(raw)
    return [q / total for q in raw]


def edge_fill(frame, box, *, weights=None):
    """只改矩形内部。四条外边缘向中心插值；没有模型/裁切/放大。"""
    import numpy as np
    l, t, r, b = box
    weights = _fill_weights(box) if weights is None else weights
    edges = [frame[t - 1, l:r][None, :, :], frame[b, l:r][None, :, :],
             frame[t:b, l - 1][:, None, :], frame[t:b, r][:, None, :]]
    pixels = sum(e.astype(np.float32) * q for e, q in zip(edges, weights))
    frame[t:b, l:r] = np.clip(np.rint(pixels), 0, 255).astype(np.uint8)
    return frame


def process_frame(frame, time, regions, *, weights=None):
    """时间门：原声区间完全不改像素；重叠框由计划检查拒绝。"""
    for row in regions:
        if row['start'] <= time < row['end']:
            edge_fill(frame, row['box'], weights=(weights or {}).get(tuple(row['box'])))
    return frame


def erase(source, plan, *, output):
    """只处理检测计划的时段/框；音轨原样复制。CFR 视频，输出不覆盖已有文件。"""
    import numpy as np
    source, mi = _source(source)
    plan = load_plan(plan)
    output = Path(output)
    if output.suffix.lower() != '.mp4':
        raise DataError('擦除输出请使用新的 .mp4 文件')
    if output.exists() or output.resolve() == source.resolve():
        raise DataError('不能覆盖原片或已有输出；请使用新的输出文件名')
    if plan['source_sha256'] != _digest(source) or (mi.width, mi.height) != (plan['width'], plan['height']):
        raise DataError('检测计划与当前素材不一致；切段、换床垫或转码后都必须对该文件重新检测')
    if not plan['regions']:
        raise DataError('没有可信字幕框，本次未擦除；不要用全底部框替代不确定结果')
    if abs(mi.video_duration - plan['duration']) > .001 or abs(mi.fps - plan['fps']) > .001:
        raise DataError('检测计划的时长或帧率与素材不一致；请重新检测')
    if mi.width % 2 or mi.height % 2:
        raise DataError('奇数画幅请先归一化为偶数宽高后重新检测，本次未擦除')
    # rawvideo 按帧号保持时序，VFR/旋转素材应先归一化再检测，不能静默改时长或位置。
    streams = json.loads(media.run([media.FFPROBE, '-v', 'error', '-show_streams', '-of', 'json', str(source)]).stdout)['streams']
    v = next(s for s in streams if s['codec_type'] == 'video')
    def rate(x):
        a, b = x.split('/')
        return float(a) / float(b) if float(b) else 0
    if abs(rate(v.get('r_frame_rate', '0/1')) - rate(v.get('avg_frame_rate', '0/1'))) > .01 or any(
            abs(float(s.get('rotation', 0))) > .01 for s in v.get('side_data_list', [])):
        raise DataError('变帧率或旋转视频请先归一化再重新检测；本次未改动素材')
    output.parent.mkdir(parents=True, exist_ok=True)
    fd, name = tempfile.mkstemp(prefix='.subtitle-', suffix='.mp4', dir=output.parent)
    os.close(fd)
    tmp = Path(name)
    decoder = encoder = None
    try:
        with tempfile.TemporaryFile() as dec_log, tempfile.TemporaryFile() as enc_log:
            decoder = subprocess.Popen([media.FFMPEG, '-v', 'error', '-threads', '1', '-filter_threads', '1', '-noautorotate', '-i', str(source),
                '-map', '0:v:0', '-an', '-pix_fmt', 'rgb24', '-threads', '1', '-f', 'rawvideo', '-'],
                stdout=subprocess.PIPE, stderr=dec_log, env=child_env())
            encoder = subprocess.Popen([media.FFMPEG, '-v', 'error', '-y', '-threads', '1', '-filter_threads', '1', '-f', 'rawvideo',
                '-pix_fmt', 'rgb24', '-s', f'{mi.width}x{mi.height}', '-r', v['r_frame_rate'], '-i', '-',
                '-i', str(source), '-map', '0:v:0', '-map', '1:a?', '-c:v', 'libx264', '-preset', 'veryfast',
                '-crf', '18', '-pix_fmt', 'yuv420p', '-threads', '1', '-c:a', 'copy', '-movflags', '+faststart', str(tmp)],
                stdin=subprocess.PIPE, stderr=enc_log, env=child_env())
            size, count = mi.width * mi.height * 3, 0
            regions = plan['regions']
            weights = {tuple(r['box']): _fill_weights(r['box']) for r in regions}
            while True:
                data = decoder.stdout.read(size)
                if not data:
                    break
                if len(data) != size:
                    raise RuntimeError('解码返回了不完整的画面帧')
                frame = np.frombuffer(data, dtype=np.uint8).reshape(mi.height, mi.width, 3).copy()
                tm = count / mi.fps
                process_frame(frame, tm, regions, weights=weights)
                encoder.stdin.write(frame.tobytes())
                count += 1
            encoder.stdin.close()
            dcode, ecode = decoder.wait(timeout=120), encoder.wait(timeout=120)
            if dcode or ecode:
                dec_log.seek(0); enc_log.seek(0)
                raise RuntimeError((dec_log.read() + enc_log.read()).decode(errors='replace')[-1500:])
        result = media.probe(tmp)
        if result.video_frames != count or (result.width, result.height) != (mi.width, mi.height) or abs(result.video_duration - mi.video_duration) > 1 / mi.fps + .01:
            raise RuntimeError('擦除输出的帧数、尺寸或时长与原片不一致，未提交输出')
        os.link(tmp, output)  # 原子、独占；并行创建的既有输出也不会覆盖
        return output
    finally:
        for process in (decoder, encoder):
            if process and process.poll() is None:
                process.kill(); process.wait()
        tmp.unlink(missing_ok=True)
