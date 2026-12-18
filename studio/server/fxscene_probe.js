/* 工单成片图形层的元素定位探针（注入 scene.html，由服务端 headless Chrome 驱动）。
 *
 * 页面 = videokit 渲染成片时用的同一份场景页（同一 bundle、同一 VK_TL、同一字体），
 * 所以这里量到的 DOM 盒就是成片里特效/字幕的位置（图形层按 0:0 合成到主画面）。
 *
 * 对外只有一个入口：window.__fxSceneBoxes(frame) → 该帧的墨块矩阵（按文档序带 z）。
 * 命中判定在宿主做，所以纯悬停不需要第二次往返。
 */
(function () {
  'use strict';
  var LIMIT = 240;

  function spec() {
    var tl = window.VK_TL || {};
    return {
      width: Math.round(window.innerWidth) || 0,
      height: Math.round(window.innerHeight) || 0,
      fps: Number(tl.fps) || 24,
      total: Number(window.TOTAL_FRAMES) || 0
    };
  }

  /* 可见性：display/visibility/opacity 链 + 显式背景层标记（与 videokit 版式检查同一口径） */
  function visible(el) {
    var opacity = 1;
    for (var p = el; p && p !== document.documentElement; p = p.parentElement) {
      var st = getComputedStyle(p);
      if (st.display === 'none' || st.visibility === 'hidden' || st.visibility === 'collapse') return false;
      if (p.dataset && p.dataset.vkCollision === 'background') return false;
      opacity *= Number(st.opacity);
      if (!(opacity > 0.06)) return false;
    }
    return true;
  }

  function ownerOf(el) {
    for (var p = el; p; p = p.parentElement) {
      var id = p.dataset && p.dataset.fxId;
      if (id) return id;
    }
    return '';
  }

  /* 被 overflow 裁掉的部分不算可点区域：与 guard 的可见区域口径一致 */
  function clipRect(el, r) {
    var l = r.left, t = r.top, rr = r.right, b = r.bottom;
    for (var p = el.parentElement; p && p !== document.body && p.id !== 'vkfx'; p = p.parentElement) {
      var st = getComputedStyle(p);
      if (['hidden', 'clip', 'scroll', 'auto'].indexOf(st.overflowX) >= 0) {
        var bx = p.getBoundingClientRect();
        l = Math.max(l, bx.left); rr = Math.min(rr, bx.right);
      }
      if (['hidden', 'clip', 'scroll', 'auto'].indexOf(st.overflowY) >= 0) {
        var by = p.getBoundingClientRect();
        t = Math.max(t, by.top); b = Math.min(b, by.bottom);
      }
    }
    l = Math.max(l, 0); t = Math.max(t, 0);
    rr = Math.min(rr, window.innerWidth); b = Math.min(b, window.innerHeight);
    if (rr - l < 2 || b - t < 2) return null;
    return { x: l, y: t, w: rr - l, h: b - t };
  }

  function textRects(el) {
    var out = [];
    for (var i = 0; i < el.childNodes.length; i++) {
      var n = el.childNodes[i];
      if (n.nodeType !== 3 || !n.textContent || !n.textContent.trim()) continue;
      var rg = document.createRange();
      rg.selectNodeContents(n);
      var rects = rg.getClientRects();
      for (var j = 0; j < rects.length; j++) {
        if (rects[j].width > 1.5 && rects[j].height > 1.5) out.push(rects[j]);
      }
    }
    return out;
  }

  function union(rects) {
    var l = Infinity, t = Infinity, rr = -Infinity, b = -Infinity;
    for (var i = 0; i < rects.length; i++) {
      l = Math.min(l, rects[i].left); t = Math.min(t, rects[i].top);
      rr = Math.max(rr, rects[i].right); b = Math.max(b, rects[i].bottom);
    }
    return { left: l, top: t, right: rr, bottom: b };
  }

  function textOf(el) {
    var parts = [];
    for (var i = 0; i < el.childNodes.length; i++) {
      var n = el.childNodes[i];
      if (n.nodeType === 3 && n.textContent && n.textContent.trim()) parts.push(n.textContent.trim());
    }
    if (!parts.length) parts.push(String(el.textContent || '').trim());
    return parts.join(' ').replace(/\s+/g, ' ').slice(0, 60);
  }

  function collect() {
    var W = window.innerWidth, H = window.innerHeight;
    var boxes = [], seen = {};
    var z = 0;
    var roots = document.querySelectorAll('[data-fx-id]');
    for (var ri = 0; ri < roots.length; ri++) {
      var root = roots[ri];
      if (!visible(root)) continue;
      var eid = root.dataset.fxId || ownerOf(root);
      var own = [];
      var push = function (el, rect, type, text) {
        if (!rect) return;
        var r = clipRect(el, rect);
        if (!r) return;
        var full = r.w >= W * 0.985 && r.h >= H * 0.9;
        var b = {
          e: eid, t: type, x: Math.round(r.x * 10) / 10, y: Math.round(r.y * 10) / 10,
          w: Math.round(r.w * 10) / 10, h: Math.round(r.h * 10) / 10,
          s: String(text || '').replace(/\s+/g, ' ').trim().slice(0, 60),
          z: z++, full: full
        };
        var key = eid + '|' + type + '|' + b.x + ',' + b.y + ',' + b.w + ',' + b.h;
        if (seen[key]) return;
        seen[key] = 1;
        own.push(b);
      };
      var nodes = root.querySelectorAll('*');
      for (var ni = 0; ni < nodes.length; ni++) {
        var el = nodes[ni];
        var tag = el.tagName;
        if (tag === 'STYLE' || tag === 'SCRIPT' || tag === 'BR' || tag === 'HEAD') continue;
        if (!visible(el)) continue;
        if (el.ownerSVGElement) {
          if (tag.toLowerCase() === 'text') push(el, el.getBoundingClientRect(), 'text', el.textContent);
          continue;
        }
        if (tag === 'svg' || tag === 'SVG') { push(el, el.getBoundingClientRect(), 'media', ''); continue; }
        var tr = textRects(el);
        if (tr.length) push(el, union(tr), 'text', textOf(el));
        if (tag === 'IMG' || tag === 'VIDEO' || tag === 'CANVAS') {
          var mr = el.getBoundingClientRect();
          // 全画布 canvas 不单独作为可点元素
          if (!(mr.width >= W * 0.92 && mr.height >= H * 0.92)) push(el, mr, 'media', el.getAttribute('alt') || '');
          continue;
        }
        var st = getComputedStyle(el);
        var bg = st.backgroundColor || '';
        var hasBg = bg && bg !== 'transparent' && !/rgba\(0,\s*0,\s*0,\s*0\)$/.test(bg) && !/^rgba?\(0 0 0 \/ 0\)$/.test(bg);
        var hasBorder = (parseFloat(st.borderTopWidth) || 0) + (parseFloat(st.borderLeftWidth) || 0)
          + (parseFloat(st.borderRightWidth) || 0) + (parseFloat(st.borderBottomWidth) || 0) > 0;
        if (hasBg || hasBorder) push(el, el.getBoundingClientRect(), 'panel', '');
      }
      var ink = [];
      for (var oi = 0; oi < own.length; oi++) if (!own[oi].full) ink.push(own[oi]);
      var source = ink.length ? ink : own;
      if (!source.length) continue;
      for (var pi = 0; pi < own.length; pi++) boxes.push(own[pi]);
      if (ink.length > 1) {
        var x1 = Infinity, y1 = Infinity, x2 = -Infinity, y2 = -Infinity;
        for (var gi = 0; gi < ink.length; gi++) {
          x1 = Math.min(x1, ink[gi].x); y1 = Math.min(y1, ink[gi].y);
          x2 = Math.max(x2, ink[gi].x + ink[gi].w); y2 = Math.max(y2, ink[gi].y + ink[gi].h);
        }
        boxes.push({ e: eid, t: 'group', x: x1, y: y1, w: x2 - x1, h: y2 - y1, s: '', z: z++, full: false });
      }
      if (boxes.length > LIMIT) break;
    }
    return boxes.slice(0, LIMIT);
  }

  /* seek 之后等两帧再量，确保 canvas/媒体层已画到当前帧。 */
  function afterPaint() {
    if (typeof requestAnimationFrame !== 'function') return Promise.resolve();
    return new Promise(function (resolve) {
      requestAnimationFrame(function () { requestAnimationFrame(function () { resolve(); }); });
    });
  }

  function boxesAt(frame) {
    var total = Number(window.TOTAL_FRAMES) || 0;
    var f = Math.max(0, Math.min(Math.max(0, total - 1), Math.round(Number(frame) || 0)));
    if (typeof window.seek !== 'function') throw new Error('页面没有暴露 seek，无法定位到该帧');
    window.seek(f);
    return afterPaint().then(function () {
      return {
        frame: f,
        boxes: collect(),
        spec: spec(),
        // 某层特效挂了不废掉整次点选：其余元素照常量，原因带回宿主
        warning: window.__error ? String(window.__error) : ''
      };
    });
  }
  window.__fxSceneBoxes = boxesAt;

  /* 就绪 = seek 可用 + 字体落位。
     服务端等到这个标记才开始量，避免量到半截字重的画面。 */
  (function boot() {
    var started = Date.now();
    (function poll() {
      if (window.__vkSceneReady) return;
      var fontsOk = true;
      try { fontsOk = !document.fonts || document.fonts.status === 'loaded'; } catch (e) { fontsOk = true; }
      if (typeof window.seek === 'function' && fontsOk) {
        try { window.seek(0); } catch (e) { window.__error = window.__error || String(e); }
        window.__vkSceneReady = true;
        return;
      }
      if (Date.now() - started > 60000) { window.__vkSceneError = '图形层 60 秒内没有就绪'; window.__vkSceneReady = true; return; }
      setTimeout(poll, 50);
    })();
  })();
})();
