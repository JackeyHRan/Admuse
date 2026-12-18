"""Rendered source windows; only request-bound URLs can qualify as customer originals."""
from __future__ import annotations

import hashlib
from pathlib import Path
from urllib.parse import unquote, urlsplit

VERSION = 1
MAX_LAYERS = 4096

# Observe actual DOM/Canvas/WebGL media use, not declarations supplied by the page author.
NATIVE_MEDIA_SHIM = r'''(() => {
  const used = new Set();
  const add = v => { if (v instanceof HTMLVideoElement && v.readyState >= 2) used.add(v); };
  for (const [proto, names] of [
    [CanvasRenderingContext2D.prototype, ['drawImage']],
    [WebGLRenderingContext.prototype, ['texImage2D', 'texSubImage2D']],
    [WebGL2RenderingContext.prototype, ['texImage2D', 'texSubImage2D']]
  ]) for (const name of names) {
    const original = proto[name];
    proto[name] = function(...args) {
      const result = Reflect.apply(original, this, args);
      args.forEach(add);
      return result;
    };
  }
  Object.defineProperty(window, '__vkMediaUse', {value: Object.freeze({
    reset: () => used.clear(),
    read: () => {
      for (const v of document.querySelectorAll('video')) {
        const r = v.getBoundingClientRect();
        if (v.checkVisibility({checkOpacity:true, checkVisibilityCSS:true}) &&
            r.width > 0 && r.height > 0 && r.right > 0 && r.bottom > 0 &&
            r.left < innerWidth && r.top < innerHeight) add(v);
      }
      return [...new Set([...used].map(v => v.currentSrc || v.src).filter(Boolean))];
    }
  })});
})();'''


def media_identity(source: str, path: str | Path | None = None) -> dict:
    if source.startswith(('http://', 'https://')):
        return {'url': source}
    p = Path(path or source)
    if 'vault' in p.parts and 'shots' in p.parts:
        return {'kind': 'generated'}
    h = hashlib.md5()
    with p.open('rb') as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b''):
            h.update(block)
    return {'md5': h.hexdigest()}


def canvas_layers(tl) -> list[dict]:
    layers = []
    by_src = {c.src: tl.media_sources.get(c.shot.id, {}) for c in tl.shots}
    spoken = {v.shot for v in tl.voice if not v.mute} | {v.shot for v in tl.sync}
    narrated = {b.shot for b in tl.beats}
    for c in tl.shots:
        if c.start < 0 or c.end <= c.start:
            continue
        base = {'id': c.shot.id, 'start': c.start, 'end': c.end, 'z': 0,
                'full': True, 'media': tl.media_sources.get(c.shot.id, {})}
        layers.append(base)
        if c.shot.id in spoken:
            layers.append({**base, 'full': False, 'role': 'audio'})
        if c.shot.id in narrated:
            layers.append({**base, 'full': False, 'role': 'audio', 'media': {'kind': 'generated'}})
    for i in tl.inserts:
        media = by_src.get(i.src)
        layers.append({'id': i.id, 'start': i.start, 'end': i.end,
                       'z': {'bgvideo': 10, 'broll': 20, 'pip': 40}.get(i.kind, 20),
                       'full': i.kind == 'broll', 'media': media if media is not None else media_identity(i.src)})
    for e in tl.events:
        if e.kind not in ('broll', 'pip', 'subtitle'):
            layers.append({'id': e.id, 'start': e.start, 'end': e.end, 'z': 30,
                           'full': False, 'media': {'kind': 'code'}})
    subtitle = next((e for e in tl.events if e.kind == 'subtitle'), None)
    suppress = (subtitle.data.get('suppress') or []) if subtitle else []
    for s in tl.subs if subtitle else []:
        windows = [(s.start, s.end)]
        for a, b in suppress:
            windows = [(lo, hi) for x, y in windows for lo, hi in ((x, min(y, a)), (max(x, b), y)) if lo < hi]
        for a, b in windows:
            layers.append({'id': f'sub.{s.shot}', 'start': a, 'end': b, 'z': 30,
                           'full': False, 'media': {'kind': 'code'}})
    for cut, c in zip(tl.cuts, [s for s in tl.shots if s.start >= 0]):
        if cut.trans_out and cut.trans_frames:
            half = cut.trans_frames // 2
            layers.append({'id': f'transition.{c.shot.id}', 'start': c.end-half, 'end': c.end+half,
                           'z': 50, 'full': False, 'media': {'kind': 'code'}})
    return layers


def resolve(layers: list[dict], fps: int, frames: int, sources: list[dict]) -> dict:
    if type(fps) is not int or fps <= 0 or type(frames) is not int or frames <= 0:
        raise ValueError('视频来源时间轴的帧率与总帧数无效。')
    if not isinstance(layers, list) or len(layers) > MAX_LAYERS:
        raise ValueError('视频来源图层清单无效或过大。')
    signatures = {s['resource_signature'].lower() for s in sources if s.get('file_url') and s.get('resource_signature')}
    urls = {s['file_url']: s.get('resource_signature') or f'request-video-{n+1}'
            for n, s in enumerate(sources) if s.get('file_url')}
    normalized, bounds = [], {0, frames}
    for item in layers:
        if not isinstance(item, dict) or any(type(item.get(k)) is not int for k in ('start', 'end', 'z')):
            raise ValueError('视频来源图层必须使用整数输出帧与层级。')
        a, b = max(0, item['start']), min(frames, item['end'])
        if a >= b:
            continue
        media = item.get('media') or {}
        md5 = str(media.get('md5') or '').lower()
        original = md5 if md5 in signatures else urls.get(media['url']) if media.get('url') else None
        origin = 'original' if original else media.get('kind') if media.get('kind') in ('generated', 'code') else 'unknown'
        row = {k: v for k, v in item.items() if k != 'media'}
        row.update(start=a, end=b, origin=origin)
        if original:
            row['resource_signature'] = original
        normalized.append(row)
        bounds.update((a, b))
    segments = []
    points = sorted(bounds)
    for a, b in zip(points, points[1:]):
        active = [r for r in normalized if r['start'] <= a and b <= r['end']]
        visual = [r for r in active if r.get('role') != 'audio']
        audio = [r for r in active if r.get('role') == 'audio']
        cover = max((r['z'] for r in visual if r.get('full') is True), default=-1)
        visible = [r for r in visual if r['z'] >= cover]
        visual_origins = {r['origin'] for r in visible}
        origins = visual_origins | {r['origin'] for r in audio}
        original = 'original' in origins
        added = bool(origins - {'original'}) or not visible
        origin = 'mixed' if original and added else 'original' if original else 'generated' if origins <= {'generated', 'code'} and visible else 'unknown'
        row = {'start_frame': a, 'end_frame': b, 'origin': origin,
               'original_sources': sorted({r['resource_signature'] for r in visible+audio if r.get('resource_signature')}),
               'review_required': origin != 'original', 'review_frames': visual_origins != {'original'},
               'video_source': 'user_material' if origin == 'original' else 'aigc_material_ec'}
        if segments and all(segments[-1][k] == row[k] for k in row if k not in ('start_frame', 'end_frame')):
            segments[-1]['end_frame'] = b
        else:
            segments.append(row)
    return {'version': VERSION, 'fps': fps, 'total_frames': frames, 'segments': segments}


def original_ranges(timeline: dict, *, frames_only: bool = True) -> list[list[float]]:
    fps = timeline['fps']
    key = 'review_frames' if frames_only else 'review_required'
    return [[s['start_frame']/fps, s['end_frame']/fps] for s in timeline['segments'] if not s[key]]


def native_layers(usage: dict[int, list[str]], frames: int) -> list[dict]:
    # Arbitrary code cannot safely be exempted as a whole, even when it uses original video.
    layers = [{'id': 'native-code', 'start': 0, 'end': frames, 'z': 30,
               'full': False, 'media': {'kind': 'code'}}]
    spans, last = {}, {}
    for frame, sources in sorted(usage.items()):
        for source in sources:
            windows = spans.setdefault(source, [])
            if last.get(source) == frame-1:
                windows[-1][1] = frame+1
            else:
                windows.append([frame, frame+1])
            last[source] = frame
    for source, windows in spans.items():
        path = Path(unquote(urlsplit(source).path)) if source.startswith('file:') else None
        try:
            media = media_identity(source, path)
        except OSError:
            media = {}
        for a, b in windows:
            layers.append({'id': f'native-media-{len(layers)}', 'start': a, 'end': b,
                           'z': 20, 'full': False, 'media': media})
            if len(layers) > MAX_LAYERS:
                return layers[:1]
    return layers
