"""Sample montage slots against the edited background, inside the render worker."""
from __future__ import annotations

import json
import math
import subprocess
from pathlib import Path

from ..process import child_env
from .video import FFMPEG, _overlay_chain

KINDS = frozenset({'pmbanner', 'pmgrab', 'pmlabel', 'pmstack', 'pmendtitle',
                   'pmname', 'pmtext', 'pmbar', 'pmcard'})

_SLOTS_JS = r"""
(() => [...document.querySelectorAll('[data-vk-bg-probe]')].map(el => {
  const root=el.closest('[data-fx-id]'), r=el.getBoundingClientRect();
  return {id:root?.dataset.fxId, slot:el.dataset.vkBgProbe,
          box:[r.left,r.top,r.right,r.bottom]};
}))()
"""


def sample_frames(start: int, end: int) -> list[int]:
    """Three distinct frame-zero based samples; do not sample outside a short event."""
    return sorted({min(end-1, start + int((end-start)*q)) for q in (1/6, 1/2, 5/6)})


def crop_box(box, width, height, thumb_width, thumb_height):
    l, t, r, b = box
    return (max(0, min(thumb_width, math.floor(l*thumb_width/width))),
            max(0, min(thumb_height, math.floor(t*thumb_height/height))),
            max(0, min(thumb_width, math.ceil(r*thumb_width/width))),
            max(0, min(thumb_height, math.ceil(b*thumb_height/height))))


def summarize(images, box, width, height):
    """RGB relative luminance, not gamma grayscale treated as WCAG luminance."""
    l, t, r, b = box
    if r <= l or b <= t:
        raise ValueError('花字位置没有落在画面内')
    linear, gamma = [], []
    lut = [(v/255/12.92 if v/255 <= 0.04045 else ((v/255+0.055)/1.055)**2.4)
           for v in range(256)]
    for image in images:
        if len(image) != width*height*3:
            raise ValueError('背景抽帧结果不完整')
        for y in range(t,b):
            for x in range(l,r):
                i = (y*width+x)*3
                rr, gg, bb = image[i:i+3]
                linear.append(0.2126*lut[rr]+0.7152*lut[gg]+0.0722*lut[bb])
                gamma.append((0.2126*rr+0.7152*gg+0.0722*bb)/255)
    avg = sum(linear)/len(linear)
    gavg = sum(gamma)/len(gamma)
    std = math.sqrt(sum((x-gavg)**2 for x in gamma)/len(gamma))
    return {'linear':round(avg,6), 'lum':round(gavg,6), 'busy':std >= 0.18}


def _read_background(base, rendered, frames, fps, width, height):
    """One ffmpeg decode uses the same insert/PTS chain as final compositing."""
    pre, current, _, _, _ = _overlay_chain(rendered, fps)
    # PiP is composited after graphics; its obstruction cannot be fixed by text color.
    select = '+'.join(f'eq(n\\,{f})' for f in frames)
    filters = ';'.join(pre) + f';{current}select={select},scale={width}:{height},format=rgb24[probe]'
    cmd = [FFMPEG, '-v', 'error', '-i', str(base)]
    for ins, path in rendered:
        if ins.kind == 'pip':
            cmd += ['-stream_loop', '-1']
        cmd += ['-i', str(path)]
    cmd += ['-filter_complex', filters, '-map', '[probe]', '-an', '-vsync', '0',
            '-frames:v', str(len(frames)), '-f', 'rawvideo', '-pix_fmt', 'rgb24', '-']
    result = subprocess.run(cmd, capture_output=True, env=child_env(), timeout=90)
    size = width*height*3
    if result.returncode or len(result.stdout) != size*len(frames):
        raise ValueError('背景抽帧失败或帧数不足')
    return {f:result.stdout[i*size:(i+1)*size] for i,f in enumerate(frames)}


def prepare_background(tl, *, scene, base, rendered, work, log=print):
    from .chrome import ChromeTab

    events = [e for e in tl.events if e.kind in KINDS and e.data.get('adaptive', True)]
    if not events:
        return False
    slots = {}
    with ChromeTab(tl.width, tl.height) as chrome:
        chrome.open(scene)
        for event in events:
            # Measure settled geometry; coordinates include the real stage transform.
            chrome.eval(f'window.seek({min(event.end-1,event.start+max(12,(event.end-event.start)//2))})')
            chrome.assert_healthy()
            measured = chrome.eval(_SLOTS_JS)
            found = {r['slot']:r['box'] for r in measured if r['id'] == event.id}
            if not found:
                raise ValueError(f'特效 {event.id} 没有可采样的文字位置')
            slots[event.id] = found
    positions = sorted({f for e in events for f in sample_frames(e.start,e.end)})
    w = min(320,tl.width)
    h = max(1,round(tl.height*w/tl.width))
    images = _read_background(base, rendered, positions, tl.fps, w, h)
    for event in events:
        samples = [images[f] for f in sample_frames(event.start,event.end)]
        event.data['_bgSamples'] = {slot:summarize(samples, crop_box(box,tl.width,tl.height,w,h),w,h)
                                    for slot,box in slots[event.id].items()}
        if any(ins.kind == 'pip' and ins.start < event.end and ins.end > event.start for ins,_ in rendered):
            log(f'[render] 特效 {event.id} 与画中画同时出现，背景颜色适配不能解决遮挡 → 请检查文字是否盖住商品或人物，必要时手动调整位置。')
    (Path(work)/'timeline.json').write_text(json.dumps(tl.to_json(),ensure_ascii=False,indent=2),encoding='utf-8')
    log(f'[render] 已为 {len(events)} 个商品蒙太奇花字采样实际背景，保留原片版式，仅在撞色或杂背景时增强柔光与字色变体。')
    return True
