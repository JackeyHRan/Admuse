"""Measure visible foreground regions, including job-local components."""
from __future__ import annotations

from itertools import chain
from pathlib import Path

from .base import err, warn


_AUDIT_JS = r"""
((frame) => {
  window.seek(frame);
  const regions = [], roots = [...document.querySelectorAll('[data-fx-id]')];
  const seen = new Set();
  const owner = el => {
    for (let p=el; p; p=p.parentElement) {
      if (p.dataset.fxId) return p.dataset.fxId;
    }
    return null;
  };
  const visible = el => {
    let opacity = 1;
    for (let p=el; p; p=p.parentElement) {
      const st = getComputedStyle(p);
      if (st.display==='none' || st.visibility==='hidden' || st.visibility==='collapse'
          || p.dataset.vkCollision==='background') return false;
      opacity *= Number(st.opacity);
    }
    return opacity > 0.05;
  };
  const add = (el, r, text, type) => {
    let l=Math.max(0,r.left), t=Math.max(0,r.top);
    let rr=Math.min(innerWidth,r.right), b=Math.min(innerHeight,r.bottom);
    for (let p=el.parentElement; p; p=p.parentElement) {
      const st=getComputedStyle(p), box=p.getBoundingClientRect();
      if (['hidden','clip','scroll','auto'].includes(st.overflowX)) {
        l=Math.max(l,box.left); rr=Math.min(rr,box.right);
      }
      if (['hidden','clip','scroll','auto'].includes(st.overflowY)) {
        t=Math.max(t,box.top); b=Math.min(b,box.bottom);
      }
    }
    if (rr-l<2 || b-t<2) return;
    const group=el.closest('[data-vk-overlap-group]')?.dataset.vkOverlapGroup || '';
    regions.push({id:owner(el), box:[l,t,rr,b], text:text.slice(0,32), type, group,
                  element:el,index:regions.length,occludes:[]});
  };
  for (const root of roots) {
    for (const el of [root,...root.querySelectorAll('*')]) {
      if (seen.has(el)) continue;
      seen.add(el);
      if (!visible(el) || ['STYLE','SCRIPT'].includes(el.tagName)) continue;
      const explicit=el.closest('[data-vk-collision="foreground"]');
      if (explicit && explicit!==el) continue;
      if (explicit===el) {
        add(el,el.getBoundingClientRect(),(el.textContent||el.tagName).trim(),'foreground');
        continue;
      }
      // Text nodes include mixed inline spans; block padding is not foreground ink.
      if (el.tagName.toLowerCase()==='text' && el.ownerSVGElement) {
        add(el,el.getBoundingClientRect(),(el.textContent||'').trim(),'text');
        continue;
      }
      if (el.closest('svg')) continue;
      for (const n of el.childNodes) {
        if (n.nodeType!==Node.TEXT_NODE || !n.textContent.trim()) continue;
        const range=document.createRange(); range.selectNodeContents(n);
        for (const r of range.getClientRects()) add(el,r,n.textContent.trim(),'text');
      }
      if (['IMG','VIDEO','CANVAS'].includes(el.tagName)) {
        const r=el.getBoundingClientRect();
        if (r.width>=innerWidth*0.9 && r.height>=innerHeight*0.9) continue;
        add(el,r,el.alt||el.tagName,'media');
      }
    }
  }
  // Text placed above an ordinary image is compositing, not a collision.
  // Hit testing normally excludes pointer-events:none production layers.
  const media=regions.filter(r=>r.type==='media');
  if(media.length) {
    const styles=new Map();
    for(const r of regions) {
      const el=r.element;
      if(styles.has(el)) continue;
      styles.set(el,[el.style.getPropertyValue('pointer-events'),el.style.getPropertyPriority('pointer-events')]);
      el.style.setProperty('pointer-events','auto','important');
    }
    try {
      for(const m of media) for(const t of regions.filter(r=>r.type==='text')) {
        if(m.id===t.id) continue;
        const [a,b]=[m.box,t.box];
        const l=Math.max(a[0],b[0]),top=Math.max(a[1],b[1]),rr=Math.min(a[2],b[2]),bot=Math.min(a[3],b[3]);
        if(rr<=l||bot<=top) continue;
        const stack=document.elementsFromPoint((l+rr)/2,(top+bot)/2);
        const mi=stack.indexOf(m.element),ti=stack.indexOf(t.element);
        if(mi>=0&&ti>=0&&mi<ti) m.occludes.push(t.index);
      }
    } finally {
      for(const [el,[value,priority]] of styles) {
        if(value) el.style.setProperty('pointer-events',value,priority);
        else el.style.removeProperty('pointer-events');
      }
    }
  }
  return {regions:regions.map(({element,...r})=>r), roots:roots.map(r=>r.dataset.fxId).filter(Boolean)};
})
"""


def _collision(a, b):
    if a['id'] == b['id'] or (a['group'] and a['group'] == b['group']):
        return None
    if a['type'] == b['type'] == 'media':
        return None  # Ordinary media layers may intentionally composite/crossfade.
    if {a['type'], b['type']} == {'text', 'media'}:
        media, text = (a, b) if a['type'] == 'media' else (b, a)
        if text['index'] not in media['occludes']:
            return None
    aa, bb = a['box'], b['box']
    w = min(aa[2], bb[2]) - max(aa[0], bb[0])
    h = min(aa[3], bb[3]) - max(aa[1], bb[1])
    area = min((aa[2]-aa[0])*(aa[3]-aa[1]), (bb[2]-bb[0])*(bb[3]-bb[1]))
    # Ignore subpixel contact and line-box leading, but never exempt identical slots.
    if w < 3 or h < 3 or h < 0.35 * min(aa[3]-aa[1], bb[3]-bb[1]):
        return None
    ratio = w*h/area
    return ratio if ratio >= 0.15 else None


def _frames(tl):
    """Inspect every frame where two event windows can meet."""
    windows = [(e.start, e.end) for e in tl.events if e.kind != 'broll' and e.layer != 'bg']
    windows += [(s.start, s.end) for s in (getattr(tl, 'subs', None) or [])]
    boundaries = sorted({max(0, min(tl.total_frames, int(x))) for w in windows for x in w})
    for start, end in zip(boundaries, boundaries[1:]):
        if sum(a <= start < b for a, b in windows) >= 2:
            yield from range(start, end)


def check_dom_overlap(project, tl):
    """逐帧 DOM 前景重叠。"""
    from .timeline import _fx_bundle, _guard_vkfx
    from ..render.chrome import ChromeTab
    from ..render.scene import build_scene

    work = Path(tl.work)
    frames = iter(_frames(tl))
    first = next(frames, None)
    if first is None:
        return []
    try:
        vkfx, job_fx = _guard_vkfx(work, tl)
        vkfx.update({k: v for k, v in (getattr(tl, 'vkfx', None) or {}).items()
                     if k in ('subs', 'hideIn', 'highlight', 'brand', 'aiBanner')})
        bundle = _fx_bundle(Path(tl.repo_root), work, job_fx)
        fonts = getattr(getattr(project, 'render', None), 'fonts', None)
        scene = build_scene(work / 'scene_overlap.html',
                            timeline={'job': tl.job, 'fps': tl.fps, 'width': tl.width,
                                      'height': tl.height, 'total_frames': tl.total_frames,
                                      'events': [e.to_json() for e in tl.events], 'vkfx': vkfx},
                            fonts=fonts, repo_root=Path(tl.repo_root), bundle_js=bundle)
        events = {e.id: e for e in tl.events}
        collisions, inspected, observed = {}, set(), set()
        with ChromeTab(tl.width, tl.height) as chrome:
            chrome.open(scene)
            for frame in chain((first,), frames):
                data = chrome.eval(_AUDIT_JS + f'({frame})')
                chrome.assert_healthy()
                if not isinstance(data, dict):
                    raise ValueError('页面没有返回特效位置数据')
                observed.update(data['roots'])
                active = {e.id for e in tl.events if e.start <= frame < e.end
                          and e.layer != 'bg' and e.kind != 'broll'}
                inspected.update(active)
                regions = [r for r in data['regions'] if r['id'] in active or r['id'] == 'subtitle']
                for i, a in enumerate(regions):
                    for b in regions[i+1:]:
                        ratio = _collision(a, b)
                        if ratio is None:
                            continue
                        key = tuple(sorted((a['id'], b['id'])))
                        if key not in collisions:
                            collisions[key] = dict(first=frame, last=frame, ratio=ratio, a=a, b=b)
                        else:
                            rec = collisions[key]
                            rec['last'] = frame
                            if ratio > rec['ratio']:
                                rec.update(ratio=ratio, a=a, b=b)
    except Exception as ex:
        from ..render.chrome import ChromeUnavailable
        from .timeline import _CHROME_RETRY_FIX, _chrome_skipped, _measure_failed
        if isinstance(ex, ChromeUnavailable):
            return [warn('FX.overlap', _chrome_skipped('特效重叠的实际测量', ex), fix=_CHROME_RETRY_FIX)]
        return [err('FX.overlap', _measure_failed('特效重叠检查', ex),
                    fix='先修复报错里提到的特效组件代码、字体或 Chrome 环境问题，再重新 vk render submit；'
                        '没检查成功不能当作通过')]

    out = []
    for key, rec in sorted(collisions.items()):
        def describe(r):
            e = events.get(r['id'])
            if r['id'] == 'subtitle':
                name = '字幕'
            else:
                name = f'特效 {r["id"]}（{e.kind}）' if e else f'特效 {r["id"]}'
            l, t, rr, b = (round(v) for v in r['box'])
            return f'{name}的「{r["text"]}」（横向 {l}–{rr}px、纵向 {t}–{b}px）'

        # Brand marks are advisory; ordinary foreground collisions block rendering.
        brand = any(events.get(k) and events[k].kind in ('watermark', 'ai_banner_muse') for k in key)
        level = warn if brand else err
        out.append(level('FX.overlap',
                         f'{describe(rec["a"])}和{describe(rec["b"])}'
                         f'在 {rec["first"] / tl.fps:.2f}–{(rec["last"] + 1) / tl.fps:.2f} 秒互相遮挡，'
                         f'重叠部分占较小一方的 {rec["ratio"]:.0%}',
                         fix='调整特效组件（JSX）里的位置/字号，或调整特效的出现时间；'
                             '纯背景底板加 data-vk-collision="background"；有意叠放的元素给它们设相同的 '
                             'data-vk-overlap-group，说明见 vk doc custom-fx'))
    for eid in sorted(inspected - observed):
        out.append(err('FX.overlap',
                       f'特效 {eid} 在页面里未找到对应的组件元素（data-fx-id），没法检查它会不会和其他内容重叠',
                       fix='确认该组件确实会渲染出来（用带 name 的 Sequence 包裹），并打开该组件的预览看看'))
    return out
