"""videokit.render.ocr —— 生成 take 的内嵌字幕扫描（用户口径）"""
from __future__ import annotations

import difflib
import json
import math
import os
import re
import subprocess
import tempfile
import threading
from collections.abc import Sequence
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from ..process import child_env

SCAN_WORKERS = 4

# 取样点（占时长比例）：字幕若烧入，通常全程都在，3 点采样足够稳
SAMPLES = (0.12, 0.3, 0.5, 0.7, 0.88)
# 识别图长边（像素）。内嵌字幕扫描把下半屏压到这个长边再识别：
# 原分辨率下 RapidOCR 的 limit_type='min' 会把 720x640 上采样到 828x736，
# 白算一大半像素；压到 384 并只降不升（limit_type='max'）后实测单帧 3x 提速，
# 100 镜头验证命中集合与 ratio 均不变。判定口径（line_containment / HIT_RATIO）不动。
OCR_LONG_SIDE = 384
#：OCR 行覆盖「一整行字幕」≥85% 判内嵌字幕。全库实测：真烧入字幕=1.00（重跑两次仍 1.000），
#：包装/试卷印刷体最高 0.86（盒子印的字正好等于台词）；0.89–1.00 之间没有样本。
#：判低了会误关后期字幕（字幕时有时无），判高了会把后期字幕叠在已有的烧字上，取偏保守的一侧。
HIT_RATIO = 0.85

_PUNCT = re.compile(r'[\s，。！？、；：""\'\'《》\[\]【】{}\-.!?,:;"\'()…·—～~]')


def _norm(s: str) -> str:
    return _PUNCT.sub('', (s or '')).lower()


def _load_cache(work: Path) -> dict:
    p = Path(work) / 'ocr_cache.json'
    if p.exists():
        try:
            return json.loads(p.read_text())
        except Exception:
            return {}
    return {}


def _save_cache(work: Path, cache: dict) -> None:
    try:
        (Path(work) / 'ocr_cache.json').write_text(
            json.dumps(cache, ensure_ascii=False, indent=0))
    except Exception:
        pass  # 缓存写失败不影响扫描


def _cpu_threads() -> int:
    try:
        available = len(os.sched_getaffinity(0))
    except (AttributeError, OSError):
        available = os.cpu_count() or 1
    return max(1, min(SCAN_WORKERS, available))


def _ocr_stream(video: str | Path, times: Sequence[float], out_w: int, out_h: int,
                fps: float) -> list[list[str]]:
    """从第 0 帧顺流解码一次，用 select 按绝对帧号取全部取样点。

    只用于 H3 生成的 take：这类素材实测只有 1-2 个关键帧，逐点 seek 会让每次
    ``-ss`` 都从 0 重新解码，5 个取样点累计解码远超顺流一次。取样点按
    ``ceil(t*fps)`` 对齐，与 ffmpeg 的 ``-ss`` 选帧口径一致（个别点会差 1 帧，
    检查口径允许）。

    裁剪取下半屏后直接缩放到 ``out_w x out_h``（见 ``OCR_LONG_SIDE``），
    避免把原分辨率画面交给识别器再让它自己缩。
    """
    if fps <= 0:
        raise RuntimeError(f'画面文字检查读不到帧率：{video}')
    indices = [max(0, math.ceil(t * fps - 1e-9)) for t in times]
    selector = '+'.join(f'eq(n\\,{i})' for i in indices)
    frame_bytes = out_w * out_h * 3
    # 落临时文件：整段 rawvideo 攒在管道里会撑爆沙箱内存（容器限额下实测被 OOM 杀掉）
    with tempfile.TemporaryFile() as errors, tempfile.TemporaryFile() as out:
        p = subprocess.Popen(
            ['ffmpeg', '-v', 'error', '-threads', str(_cpu_threads()),
             '-filter_threads', '1', '-filter_complex_threads', '1',
             '-i', str(video),
             '-vf', (f'select={selector},crop=iw:ih*0.5:0:ih*0.5,'
                     f'scale={out_w}:{out_h}:flags=area'),
             '-vsync', '0', '-frames:v', str(len(indices)),
             '-threads', '1', '-f', 'rawvideo', '-pix_fmt', 'bgr24', '-'],
            stdout=out, stderr=errors, env=child_env())
        try:
            code = p.wait(timeout=120)
        finally:
            if p.poll() is None:
                p.kill(); p.wait()
        if code:
            errors.seek(0)
            raise RuntimeError(f'画面文字检查抽帧失败：{video}，'
                               + errors.read().decode(errors='replace')[:200])
        out.seek(0, 2)
        total = out.tell()
        if total != frame_bytes * len(indices):
            raise RuntimeError(f'画面文字检查抽帧数量不符：期望 {len(indices)} 帧，'
                               f'实得 {total // max(1, frame_bytes)} 帧')
        out.seek(0)
        return _ocr_frames(out, out_w, out_h, len(indices), frame_bytes)


def _ocr_frames(fp, out_w: int, out_h: int, frames: int, frame_bytes: int) -> list[list[str]]:
    """从 rawvideo 缓冲（下半屏 bgr24）逐帧读、逐帧过 OCR，不整段进内存。"""
    import numpy as np
    if out_w <= 0 or out_h <= 0:
        raise RuntimeError('画面文字检查得到无效画面尺寸')
    engine = _engine(limit_type='max')               # 只降不升：识别图已压到 OCR_LONG_SIDE
    texts = []
    for _ in range(frames):
        raw = fp.read(frame_bytes)
        if len(raw) != frame_bytes:
            raise RuntimeError('画面文字检查抽帧不完整')
        frame = np.frombuffer(raw, dtype=np.uint8).reshape(out_h, out_w, 3)
        res, _ = engine(frame)
        texts.append([x[1] for x in (res or []) if x and len(x) > 1 and x[1]])
    return texts


def _ocr_extent(video: str | Path) -> tuple[int, int, float]:
    """取 (下半屏识别宽, 高, 帧率)。按 ``OCR_LONG_SIDE`` 等比缩放，宽高取偶数。

    下半屏高度按 ``crop=iw:ih*0.5`` 的四舍五入口径与 crop 自身对齐，避免缩放后
    行数差一行导致 reshape 失败。规格读不出来就报错，不能当成"画面无字"。
    """
    from .. import media
    info = media.probe(video)
    width = int(info.width or 0)
    height = int(info.height or 0)
    fps = float(info.fps or 0.0)
    if width <= 0 or height <= 0 or fps <= 0:
        raise RuntimeError(f'镜头素材 {video} 的规格读不出来，画面文字检查未完成')
    crop_h = height - int(height * 0.5) // 2 * 2          # crop=ih*0.5 的实际行数
    if crop_h <= 0:
        raise RuntimeError(f'镜头素材 {video} 的画面高度异常，画面文字检查未完成')
    scale = min(1.0, OCR_LONG_SIDE / max(width, crop_h))  # 只缩不放
    out_w = max(2, round(width * scale) // 2 * 2)
    out_h = max(2, round(crop_h * scale) // 2 * 2)
    return out_w, out_h, fps


def _ocr_samples(video: str | Path, times: Sequence[float]) -> list[list[str]]:
    """一次取齐同一 take 的全部取样点：一个 ffmpeg 顺流趟完，不逐点 seek。"""
    times = list(times)
    if not times:
        return []
    out_w, out_h, fps = _ocr_extent(video)
    got = _ocr_stream(video, times, out_w, out_h, fps)
    if len(got) != len(times):
        raise RuntimeError(f'画面文字检查抽帧数量不符：期望 {len(times)} 帧，实得 {len(got)} 帧')
    return got


_CACHE_LOCK = threading.Lock()
_ENGINE_LOCK = threading.Lock()
_ENGINES = {}


def _engine(*, threads=1, limit_type='min'):
    """热引擎。limit_type='max' = 只降不升，供内嵌字幕扫描用（字幕图远大于检测阈值）。

    字幕定位/擦除（_frame_boxes / scan_boxes）继续用默认 'min'，两种配置各自缓存。
    """
    # 扫描并行度由外层线程池控制，模型不另开三个常驻计算线程池。
    threads = max(1, min(threads or 1, _cpu_threads()))
    key = (threads, limit_type)
    if key not in _ENGINES:
        with _ENGINE_LOCK:
            if key not in _ENGINES:
                from rapidocr_onnxruntime import RapidOCR
                import cv2
                cv2.setNumThreads(1)
                ocr = RapidOCR(intra_op_num_threads=threads, inter_op_num_threads=1)
                ocr.text_det.limit_type = limit_type
                _ENGINES[key] = ocr
    return _ENGINES[key]


def _frame_boxes(frame, *, width, height, top):
    """ROI 识别结果还原到原片像素；低配识别串行、单线程。"""
    sx, sy = width / frame.shape[1], (height - top) / frame.shape[0]
    result, _ = _engine(threads=1)(frame)
    rows = []
    for points, text, confidence in result or []:
        xs, ys = [v[0] * sx for v in points], [v[1] * sy + top for v in points]
        fx, fy = [int(v[0]) for v in points], [int(v[1]) for v in points]
        crop = frame[max(0, min(fy)):max(fy) + 1, max(0, min(fx)):max(fx) + 1]
        rows.append({'text': str(text), 'confidence': float(confidence),
                     'white': _white_ratio(crop),
                     'box': [max(0, int(min(xs))), max(0, int(min(ys))),
                             min(width, int(max(xs) + 1)), min(height, int(max(ys) + 1))]})
    return rows


def _white_ratio(crop) -> float:
    """文字框里近白像素占比：模型自己写的字幕是白字（多带黑边），包装上印的字基本不是。"""
    if crop.size == 0:
        return 0.0
    hi, lo = crop.max(axis=2).astype(int), crop.min(axis=2).astype(int)
    return float(((lo > 215) & (hi - lo < 30)).mean())


def ocr_boxes(video: str | Path, t: float, *, roi_top: float = .45, max_width: int = 512) -> list[dict]:
    """公开单帧框导出；实际分段检测用 scan_boxes，避免每帧启动 ffmpeg。"""
    from .. import media
    mi = media.probe(video)
    sampling = {'start': t, 'end': min(mi.video_duration, t + .1), 'count': 1,
                'sample_fps': 10, 'times': [t]}
    return [{k: v for k, v in r.items() if k != 'time'} for r in
            scan_boxes(video, sampling, roi_top=roi_top, max_width=max_width, info=mi)]


def scan_boxes(video: str | Path, sampling: dict, *, roi_top: float = .45,
               max_width: int = 512, info=None) -> list[dict]:
    """每个选定区间一个 ffmpeg 解码器；逐帧 OCR 后立即释放画面，不囤全片。"""
    import tempfile
    import numpy as np
    from .. import media
    from ..model import DataError
    mi = info or media.probe(video)
    if not 0 <= sampling['start'] < sampling['end'] <= mi.video_duration + .001 or not (
            (roi_top == 0 or .3 <= roi_top <= .8) and 256 <= max_width <= 1024):
        raise DataError('OCR 区间/ROI/缩放宽度无效，请提供当前本地视频范围内的参数')
    top = int(mi.height * roi_top) // 2 * 2
    width = min(mi.width, max_width) // 2 * 2
    height = max(2, round((mi.height - top) * width / mi.width / 2) * 2)
    times = sampling['times']
    first = times[0]
    cmd = [media.FFMPEG, '-v', 'error', '-threads', '1', '-filter_threads', '1',
           '-ss', f'{first:.9f}', '-i', str(video), '-t', f'{sampling["end"] - first:.9f}',
           '-map', '0:v:0', '-an', '-vf',
           f"select='gte(t,selected_n/{sampling['sample_fps']:.9f})',crop={mi.width}:{mi.height-top}:0:{top},scale={width}:{height}",
           '-vsync', '0', '-frames:v', str(len(times)), '-pix_fmt', 'bgr24', '-threads', '1', '-f', 'rawvideo', '-']
    rows = []
    with tempfile.TemporaryFile() as errors:
        p = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=errors, env=child_env())
        try:
            for tm in times:
                data = p.stdout.read(width * height * 3)
                if not data:
                    break
                if len(data) != width * height * 3:
                    raise RuntimeError('字幕定位抽帧不完整，本次没有产出检测计划')
                frame = np.frombuffer(data, dtype=np.uint8).reshape(height, width, 3)
                rows.extend(dict(row, time=tm) for row in _frame_boxes(frame, width=mi.width, height=mi.height, top=top))
            code = p.wait(timeout=120)
            if code:
                errors.seek(0)
                raise RuntimeError('字幕定位抽帧失败：' + errors.read().decode(errors='replace')[-600:])
        finally:
            if p.poll() is None:
                p.kill(); p.wait()
            p.stdout.close()
    return rows


def _ocr_sample_texts(video: Path, dur: float, samples: Sequence[float],
                     work: Path | None) -> list[list[str]]:
    """按取样点取 OCR 文本；缓存命中的取样点完全不碰解码。

    缓存粒度仍是单取样点（key 含取样点与识别几何），未命中的点一次交给
    ``_ocr_samples`` 批量取，不再逐点起 ffmpeg。
    """
    times = [dur * k for k in samples]
    out_w, out_h, _fps = _ocr_extent(video)          # 一次 probe 供全部取样点复用
    keys = [_cache_key(video, t, out_w, out_h) for t in times]
    if work is None:
        return _ocr_samples(video, times)
    with _CACHE_LOCK:
        cache = _load_cache(Path(work))
        hits = {i: cache[k] for i, k in enumerate(keys) if k in cache}
    miss = [i for i in range(len(times)) if i not in hits]
    out: list[list[str]] = [[] for _ in times]
    for i, texts in hits.items():
        out[i] = texts
    if miss:
        fetched = _ocr_samples(video, [times[i] for i in miss])
        for i, texts in zip(miss, fetched):
            out[i] = texts
        with _CACHE_LOCK:
            cache = _load_cache(Path(work))           # 重读：别覆盖并行线程刚写入的条目
            for i, texts in zip(miss, fetched):
                cache[keys[i]] = texts
            _save_cache(Path(work), cache)
    return out


def _cache_key(video: Path, t: float, out_w: int, out_h: int) -> str:
    """缓存 key：文件名+mtime+尺寸+取样点+识别几何。

    识别几何（长边/输出宽高）必须进 key：换几何后识别文本会变，否则旧分辨率的
    结果会被直接命中，既看不出提速也失去对比意义。几何由调用方算好传进来，
    避免每个取样点重复 probe 一次视频头。
    """
    st = video.stat()
    return (f'{video.resolve()}@{st.st_mtime_ns}@{st.st_size}@{float(t):.3f}'
            f'@long{OCR_LONG_SIDE}@{out_w}x{out_h}')


def ocr_texts(video: str | Path, t: float, width: int | None = None,
              *, work: Path | None = None) -> list[str]:
    """单取样点 OCR（对外入口）。

    ``width`` 仅为兼容旧调用保留：识别几何改由视频自身规格与 ``OCR_LONG_SIDE``
    决定，传进来的值不再参与缩放，也不再参与缓存 key。
    """
    video = Path(video)
    out_w, out_h, _fps = _ocr_extent(video)
    key = _cache_key(video, t, out_w, out_h)
    if work is not None:
        with _CACHE_LOCK:                          # 并行扫描下缓存读写全部持锁（防丢条目）
            cache = _load_cache(Path(work))
            if key in cache:
                return cache[key]
    texts = _ocr_samples(video, [t])[0]
    if work is not None:
        with _CACHE_LOCK:
            cache = _load_cache(Path(work))        # 重读：别覆盖并行线程刚写入的条目
            cache[key] = texts
            _save_cache(Path(work), cache)
    return texts


def _cut_ends(shot) -> tuple[int, ...]:
    """各 Cut.text 在 Project.text_of(shot) 里的累计字符偏移（= build_lines 的 cut_ends）。"""
    ends: list[int] = []
    acc = 0
    for cut in (getattr(shot, 'cuts', ()) or ()) if shot is not None else ():
        acc += len(cut.text)
        ends.append(acc)
    return tuple(ends)


def script_lines(script: str, *, max_chars: int = 12, shot=None) -> tuple[str, ...]:
    """口播文案 → 成片实际会切成的那几行（**与 build_lines 同源**）。

    给了 ``shot`` 且它有机内切时按逐 cut 分块，与 build_lines(cut_ends=...) 完全一致；
    ``max_chars`` 用片子实际的 SubtitlePolicy.max_chars（可配 4-20，默认 12）。
    为什么必须同源：``Project.text_of`` 把各 cut 的台词直接拼起来（跨 cut 边界既不插标点
    也不插空格），整段再跑 split_text 会把「客人都到了」和「我守着火呢」粘成一行；
    而画面里烧录的字、成片的字幕都是一 cut 一行，OCR 识别的单行永远盖不住跨 cut 的那一行
    → 整镜被判成没有自带字幕（会话 911529701758337024 的 S01 双层字幕事故）。
    """
    from ..timeline.subtitle import chunk_script
    return tuple(seg for seg in
                 (_norm(c) for c in chunk_script(script or '', max_chars=max_chars,
                                                 cut_ends=_cut_ends(shot)))
                 if seg)


def line_containment(line: str, script: str, *, shot=None,
                     max_chars: int | None = None) -> float:
    """**包含关系**：OCR 识别出的字行盖住了「一整行字幕」多少

    分母是一整行字幕，不是 OCR 行：OCR 行的长短由画面噪声决定（瓶标、贴纸、
    包装上的字都会拼进来），拿它做分母时随便几个字就够 50%。
    「一整行」的口径必须和成片实际分块一致，所以有 shot 就按逐 cut 分（见 script_lines）。
    """
    a = _norm(line)
    if len(a) < 4:
        return 0.0
    best = 0.0
    for seg in script_lines(script, shot=shot,
                            **({} if max_chars is None else {'max_chars': max_chars})):
        matched = sum(bl.size for bl in
                      difflib.SequenceMatcher(None, a, seg).get_matching_blocks())
        best = max(best, matched / len(seg))
    return best


def similarity(ocr_join: str, expect: str) -> float:
    """兼容保留：整串相似度（序列比 + 覆盖率取 max）。命中判定已改走 line_containment。"""
    a, b = _norm(ocr_join), _norm(expect)
    if not a or not b:
        return 0.0
    sm = difflib.SequenceMatcher(None, a, b)
    seq = sm.ratio()
    cov = sum(bl.size for bl in sm.get_matching_blocks()) / len(b)
    return max(seq, cov)


def scan_shot(video: str | Path, expect_text: str, work: Path, *,
              samples: tuple[float, ...] = SAMPLES, shot=None,
              max_chars: int | None = None, log=print) -> dict:
    """扫一个 take：返回 {'available','ratio','ocr','hit'}

    ``shot`` 用于把命中分母对齐到该段真实字幕分块（有机内切时逐 cut，见 script_lines）；
    ``max_chars`` 传本片字幕策略的单行字数（默认走 12 字）。
    """
    video = Path(video)
    try:
        import rapidocr_onnxruntime  # noqa: F401
    except Exception:
        return {'available': False, 'ratio': 0.0, 'ocr': [], 'hit': False}
    d = subprocess.run(
        ['ffprobe', '-v', 'error', '-select_streams', 'v:0',
         '-show_entries', 'stream=width:format=duration', '-of', 'json', str(video)],
        capture_output=True, text=True, errors='replace', timeout=60, env=child_env()).stdout
    try:
        _j = json.loads(d or '{}')
        dur = float((_j.get('format') or {}).get('duration') or 0)
    except Exception:
        dur = 0.0
    if dur <= 0:
        raise RuntimeError(f'镜头素材 {video} 的视频时长读不出来，画面文字检查未完成')
    texts: list[str] = []
    for per_point in _ocr_sample_texts(video, dur, samples, work):
        texts += per_point
    ratio = max((line_containment(x, expect_text, shot=shot, max_chars=max_chars)
                 for x in texts), default=0.0)
    hit = ratio >= HIT_RATIO
    return {'available': True, 'ratio': round(ratio, 3), 'ocr': texts, 'hit': hit}


STRAY_SAMPLES = (0.2, 0.45, 0.7, 0.9)
STRAY_MIN_WHITE = .03      # 白字占比低于此视为包装/招牌上的印刷字，不算模型写的字幕


def stray_captions(video: str | Path, script: str = '', *,
                   keep: Sequence[str] = (), log=print) -> list[str]:
    """扫全画幅。字幕带内的乱字返回给重试链，画面其他位置的台词片段仅提示。"""
    from .. import media
    mi = media.probe(video)
    dur = mi.video_duration
    if dur <= 0:
        return []
    rows = []
    for t in (dur * k for k in STRAY_SAMPLES):
        rows += scan_boxes(video, {'start': t, 'end': min(dur, t + .1), 'count': 1,
                                   'sample_fps': 10, 'times': [t]}, roi_top=0, info=mi)
    keepn = [_norm(k) for k in keep if _norm(k)]
    script_norm = _norm(script)
    candidates: dict[str, set[float]] = {}
    out = []
    for r in rows:
        x0, y0, x1, y1 = r['box']
        txt = _norm(r['text'])
        if not txt or any(k in txt or txt in k for k in keepn):
            continue
        in_band = (.58 * mi.height < (y0 + y1) / 2 < .9 * mi.height
                   and abs((x0 + x1) / 2 - mi.width / 2) <= .12 * mi.width)
        if not in_band:
            if r['confidence'] >= .8 and re.fullmatch(r'[\u3400-\u9fff]{2,}', txt) and txt in script_norm:
                candidates.setdefault(txt, set()).add(r['time'])
            continue
        if (r['confidence'] >= .5 and len(txt) >= 5 and r.get('white', 1) >= STRAY_MIN_WHITE
                and x1 - x0 >= .3 * mi.width and not (script and line_containment(txt, script) >= .5)):
            out.append(r['text'])
    misplaced = [txt for txt, times in candidates.items() if len(times) >= 2]
    if misplaced:
        log(f'字幕带外识别到与台词一致的文字「{"」「".join(misplaced[:3])}」')
    return list(dict.fromkeys(out))


def _is_generated_take(src: Path, work: Path) -> bool:
    """素材是不是 H3 生成的 take（vault 产物）。

    只有生成的 take 需要判断要不要关后期字幕：它可能被模型烧了字，也可能没有。
    原片是用户带来的成片，默认就当它自带字幕，不必花 OCR 去验证。
    """
    try:
        Path(src).resolve().relative_to((Path(work) / 'vault').resolve())
        return True
    except (ValueError, OSError):
        return False


def scan_project(project, repo_root: Path, work: Path, *, log=print) -> dict:
    """扫全片 talk take（只扫 H3 生成的 take；原片默认自带字幕，跳过）"""
    from ..pipeline.compile import _resolve_source  # 局部导入避免环
    from ..model import is_url_source
    from .. import media
    jobs = []                                        # (shot, src) 先串行解析 source（可能读文件）
    skipped = []                                     # 原片：默认带字幕，直接按命中计
    for sh in project.shots:
        if sh.kind != 'talk' or not project.text_of(sh):
            continue
        if not sh.source:
            raise RuntimeError(f'镜头 {sh.id} 还没有素材，画面自带字幕检查未完成；请先取回生成结果')
        if is_url_source(sh.source):
            src = media.fetch_url_source(sh.source, Path(work) / 'cache' / 'render' / 'sources',
                                         start=sh.start, end=sh.end, log=log)
        else:
            src = _resolve_source(sh.source, project, Path(repo_root))
        if src is None:
            raise RuntimeError(f'镜头 {sh.id} 的素材不存在，画面自带字幕检查未完成')
        if media.is_still(src):
            continue
        if _is_generated_take(src, Path(work)):
            jobs.append((sh, src))
        else:
            skipped.append((sh, src))
    if skipped:
        log(f'[ocrscan] 镜头 {", ".join(sh.id for sh, _ in skipped)} 用原片，按默认自带字幕处理，'
            '不抽帧识别。')
    if not jobs:
        rows = [{'shot': sh.id, 'ratio': 1.0, 'hit': True, 'ocr': [],
                 'src': str(src), 'subs': sh.subs is not False}
                for sh, src in skipped]
        return {'available': True, 'rows': rows, 'hits': [r['shot'] for r in rows]}
    with ThreadPoolExecutor(max_workers=min(_cpu_threads(), len(jobs))) as ex:
        results = list(ex.map(
            lambda js: scan_shot(js[1], project.text_of(js[0]), Path(work), shot=js[0],
                                 max_chars=project.subtitle.resolved(project.render).max_chars), jobs))
    rows = [{'shot': sh.id, 'ratio': 1.0, 'hit': True, 'ocr': [],
             'src': str(src), 'subs': sh.subs is not False}
            for sh, src in skipped]
    for (sh, _src), r in zip(jobs, results):
        if not r.get('available'):
            return {'available': False, 'rows': [], 'hits': []}
        rows.append({'shot': sh.id, 'ratio': r['ratio'], 'hit': r['hit'],
                     'ocr': r['ocr'][:4], 'src': str(_src), 'subs': sh.subs is not False})
    hits = [r['shot'] for r in rows if r['hit']]
    return {'available': True, 'rows': rows, 'hits': hits}


def check_project(project, repo_root: Path, work: Path, *, log=print) -> dict:
    """必须完成扫描才写通过记录；识别失败不能当成画面无字。"""
    from ..asr.tencent import write_json_atomic
    work = Path(work)
    work.mkdir(parents=True, exist_ok=True)
    log('[ocrscan] 检查口播画面是否自带字幕，每镜抽取 5 帧识别文字。')
    try:
        rep = scan_project(project, repo_root, work, log=log)
    except Exception:
        write_json_atomic(work / 'embedded_subs.json', {'available': False, 'rows': [], 'hits': []})
        raise
    write_json_atomic(work / 'embedded_subs.json', rep)
    if not rep['available']:
        raise RuntimeError('画面自带字幕检查未完成：文字识别组件 RapidOCR 不可用；请修复组件后重新检查，不能直接渲染')
    for row in rep['rows']:
        sid = row['shot']
        if row['hit'] and project.shot_map[sid].subs is not True:
            log(f'[ocrscan] 镜头 {sid} 自带字幕（识别到的这行字盖住了一整行字幕的 {row["ratio"]:.0%}）；'
                '渲染时自动关闭主画面露出时段的后期字幕，被插入画面覆盖时照常显示。')
        elif row['hit']:
            log(f'[ocrscan] 镜头 {sid} 自带字幕，但画布显式设置 subs=True，仍会叠加后期字幕；'
                '不需要双层字幕请移除 subs=True。')
    log(f'[ocrscan] 画面自带字幕检查完成，共检查 {len(rep["rows"])} 个镜头，'
        f'{len(rep["hits"])} 个镜头命中。')
    return rep
