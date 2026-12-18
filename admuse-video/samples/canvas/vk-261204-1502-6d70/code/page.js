/* 文字动画幻灯片页面的共用引擎：所有图层都是 t（秒）的纯函数，逐帧可重放。 */
window.VKPage = (() => {
  const clamp = (x, a = 0, b = 1) => Math.min(b, Math.max(a, x));
  const seg = (t, a, b) => clamp((t - a) / ((b - a) || 1e-6));
  const lerp = (a, b, p) => a + (b - a) * p;
  const EASE = {
    linear: p => p, in: p => p * p * p, out: p => 1 - Math.pow(1 - p, 3),
    inOut: p => (p < 0.5 ? 4 * p * p * p : 1 - Math.pow(-2 * p + 2, 3) / 2),
    smooth: p => p * p * (3 - 2 * p),
    outBack: p => { const c = 1.70158; return 1 + (c + 1) * Math.pow(p - 1, 3) + c * Math.pow(p - 1, 2); },
    outElastic: p => (p === 0 || p === 1 ? p
      : Math.pow(2, -10 * p) * Math.sin((p * 10 - 0.75) * (2 * Math.PI / 3)) + 1),
  };
  const easeOf = e => (typeof e === 'function' ? e : EASE[e || 'inOut'] || EASE.inOut);

  // 关键帧：[[t, v], [t, v, ease], ...]；v 是数字或数组
  function keys(list) {
    const k = [...list].sort((a, b) => a[0] - b[0]);
    return t => {
      if (t <= k[0][0]) return k[0][1];
      if (t >= k[k.length - 1][0]) return k[k.length - 1][1];
      let i = 0;
      while (t > k[i + 1][0]) i++;
      const [t0, v0] = k[i], [t1, v1, e] = k[i + 1];
      const p = easeOf(e)((t - t0) / ((t1 - t0) || 1e-6));
      return Array.isArray(v0) ? v0.map((x, j) => lerp(x, v1[j], p)) : lerp(v0, v1, p);
    };
  }
  // 离散状态：[[t, 'solid'], ...] 取最后一个已到点的值
  function steps(list) {
    const k = [...list].sort((a, b) => a[0] - b[0]);
    return t => { let v = null; for (const [at, s] of k) { if (t + 1e-9 >= at) v = s; } return v; };
  }

  const stage = (w, h) => {
    const root = document.createElement('div');
    root.style.cssText = `position:absolute;inset:0;width:${w}px;height:${h}px;overflow:hidden;background:#000`;
    document.body.appendChild(root);
    return root;
  };

  function box(parent, css) {
    const d = document.createElement('div');
    Object.assign(d.style, { position: 'absolute', willChange: 'transform,opacity' });
    Object.assign(d.style, css || {});
    parent.appendChild(d);
    return d;
  }

  function paintText(node, cfg, style) {
    const hatch = 'repeating-linear-gradient(45deg, %C% 0 6px, transparent 6px 15px)';
    if (style === 'outline') {
      node.style.color = 'transparent';
      node.style.background = 'none';
      node.style.webkitTextFillColor = 'transparent';
      node.style.webkitTextStroke = `${cfg.strokeW || 7}px ${cfg.stroke || cfg.color}`;
    } else if (style === 'hatch') {
      const c = cfg.hatch || '#ffffff';
      node.style.webkitTextStroke = '0px transparent';
      node.style.webkitTextFillColor = 'transparent';
      node.style.color = 'transparent';
      node.style.backgroundImage = hatch.split('%C%').join(c);
      node.style.backgroundClip = 'text';
      node.style.webkitBackgroundClip = 'text';
    } else {
      node.style.webkitTextStroke = '0px transparent';
      node.style.backgroundImage = 'none';
      node.style.webkitTextFillColor = cfg.color || '#ffffff';
      node.style.color = cfg.color || '#ffffff';
    }
  }

  function textNode(parent, cfg) {
    const d = box(parent, {
      left: '0px', top: '0px', whiteSpace: 'nowrap', fontFamily: cfg.font || 'Heavy',
      fontSize: `${cfg.size || 300}px`, lineHeight: '1', letterSpacing: '0px',
      fontWeight: 900, color: '#fff',
    });
    if (cfg.center) { d.style.left = `${cfg.x || 0}px`; d.style.top = `${cfg.y || 0}px`; }
    d.textContent = cfg.text;
    return d;
  }

  // 巨型横穿文字：重复若干份，靠 translateX 推进
  function marquee(parent, cfg) {
    const d = box(parent, { left: '0px', top: `${cfg.y}px`, whiteSpace: 'nowrap', fontFamily: cfg.font || 'Heavy' });
    d.style.fontSize = `${cfg.size}px`;
    d.style.fontWeight = '900';
    d.style.letterSpacing = `${cfg.tracking || 0}px`;
    d.style.color = cfg.color;
    const count = cfg.repeat || 3;
    const pieces = [];
    for (let i = 0; i < count; i++) {
      const s = document.createElement('span');
      s.textContent = cfg.text;
      if (cfg.gap) s.style.paddingRight = `${cfg.gap}px`;
      d.appendChild(s); pieces.push(s);
    }
    const width = () => d.getBoundingClientRect().width / count;
    return t => {
      const x = cfg.x === undefined ? cfg.x0 + (cfg.speed || 0) * (t - (cfg.from || 0))
        : (Array.isArray(cfg.x) ? keys(cfg.x)(t) : cfg.x);
      d.style.transform = `translate(${x}px, ${-(cfg.size * 0.5)}px)`;
      d.style.opacity = cfg.opacity === undefined ? 1 : String(cfg.opacity);
      return width();
    };
  }

  function stripesNode(parent, cfg) {
    const d = box(parent, {
      left: `${(cfg.rect && cfg.rect[0]) || 0}px`, top: `${(cfg.rect && cfg.rect[1]) || 0}px`,
      width: `${(cfg.rect && cfg.rect[2]) || 1920}px`, height: `${(cfg.rect && cfg.rect[3]) || 1080}px`,
      backgroundImage: `repeating-linear-gradient(${cfg.angle || 45}deg, ${cfg.colors[0]} 0 ${(cfg.w || 60) / 2}px, `
        + `${cfg.colors[1]} ${(cfg.w || 60) / 2}px ${cfg.w || 60}px)`,
      opacity: cfg.opacity === undefined ? 1 : cfg.opacity,
    });
    d.style.backgroundSize = '200% 200%';
    return d;
  }

  function build(root, layer, W, H) {
    const node = { cfg: layer };
    if (layer.type === 'solid') {
      node.el = box(root, { inset: '0px', background: layer.color, opacity: layer.opacity === undefined ? 1 : layer.opacity });
      node.render = (t) => {
        node.el.style.opacity = String(opt(layer.opacityKeys, t, layer.opacity === undefined ? 1 : layer.opacity));
        if (layer.colorKeys) node.el.style.background = pick(layer.colorKeys, t);
      };
    } else if (layer.type === 'grade' || layer.type === 'video') {
      const wrap = box(root, { inset: '0px', overflow: 'hidden' });
      const v = document.createElement('video');
      v.muted = true; v.playsInline = true; v.preload = 'auto'; v.loop = true;
      v.src = layer.video || 'bg.mp4';
      Object.assign(v.style, { position: 'absolute', inset: '0', width: '100%', height: '100%', objectFit: 'cover' });
      v.style.filter = `grayscale(${layer.gray === undefined ? 1 : layer.gray}) contrast(${layer.contrast || 1.45}) brightness(${layer.brightness || 1.1})`;
      if (layer.blend) v.style.mixBlendMode = layer.blend;
      if (layer.flip) v.style.transform = 'scaleX(-1)';
      if (layer.blend) wrap.style.mixBlendMode = layer.blend;
      wrap.appendChild(v);
      const layers = [];
      (layer.tones || []).forEach((tone) => {
        const d = box(wrap, { inset: '0px', mixBlendMode: tone.mode, opacity: tone.opacity === undefined ? 1 : tone.opacity });
        layers.push({ d, tone });
      });
      const offset = layer.offset || 0;
      node.video = v;
      node.render = (t) => {
        layers.forEach(({ d, tone }) => { d.style.background = pick(tone.keys, t); });
      };
      node.seek = async (t) => {
        const target = Math.min(Math.max(t + offset, 0), Math.max(0, (v.duration || 1) - 1 / 24));
        await VKMedia.seekVideo(v, target, { fps: 24, loop: false });
      };
      node.ready = () => VKMedia.readyVideo(v);
    } else if (layer.type === 'text') {
      const d = textNode(root, layer);
      const style = steps(layer.states || [[0, layer.style || 'solid']]);
      node.el = d;
      node.render = (t) => {
        paintText(d, layer, style(t));
        const x = pick(layer.xKeys, t, layer.x === undefined ? 0 : layer.x);
        const y = pick(layer.yKeys, t, layer.y === undefined ? 540 : layer.y);
        const sc = pick(layer.scaleKeys, t, 1);
        const rot = pick(layer.rotKeys, t, 0);
        const tr = pick(layer.trackKeys, t, layer.tracking === undefined ? 0 : layer.tracking);
        d.style.letterSpacing = `${tr}px`;
        if (layer.center) {
          d.style.left = `${x}px`;
          d.style.top = `${y}px`;
          d.style.transform = `translate(-50%,-50%) scale(${sc}) rotate(${rot}deg)`;
        } else {
          d.style.transform = `translate(${x}px, ${y}px) scale(${sc}) rotate(${rot}deg)`;
        }
        d.style.opacity = String(opt(layer.opacityKeys, t, 1));
      };
    } else if (layer.type === 'marquee') {
      const d = box(root, { left: '0px', top: '0px', whiteSpace: 'nowrap', fontFamily: layer.font || 'Heavy', fontWeight: 900 });
      d.style.fontSize = `${layer.size}px`;
      d.style.letterSpacing = `${layer.tracking || 0}px`;
      d.style.color = layer.color;
      const rows = layer.rows || 1;
      const unit = document.createElement('span');
      unit.style.display = 'inline-block';
      unit.textContent = layer.text;
      unit.style.paddingRight = `${layer.gap === undefined ? 0 : layer.gap}px`;
      for (let i = 0; i < (layer.repeat || 3); i++) d.appendChild(unit.cloneNode(true));
      node.el = d;
      node.render = (t) => {
        const x = layer.x !== undefined ? layer.x : (layer.x0 || 0) + (layer.speed || 0) * (t - (layer.from || 0));
        d.style.transform = `translate(${x}px, ${(layer.y || 540) - layer.size * 0.5}px)`;
        d.style.opacity = String(opt(layer.opacityKeys, t, layer.opacity === undefined ? 1 : layer.opacity));
      };
    } else if (layer.type === 'stripes') {
      node.el = stripesNode(root, layer);
      node.render = (t) => {
        const p = (layer.speed === undefined ? 1 : layer.speed) * t;
        node.el.style.backgroundPosition = `${p}px ${p}px`;
        node.el.style.opacity = String(opt(layer.opacityKeys, t, layer.opacity === undefined ? 1 : layer.opacity));
        if (layer.xKeys) node.el.style.transform = `translateX(${pick(layer.xKeys, t, 0)}px)`;
      };
    } else if (layer.type === 'rect') {
      node.el = box(root, {
        left: `${layer.x || 0}px`, top: `${layer.y || 0}px`,
        width: `${layer.w || 200}px`, height: `${layer.h || 1080}px`,
        background: layer.color,
      });
      node.render = (t) => {
        node.el.style.transform = `translate(${pick(layer.xKeys, t, 0)}px, 0px)`;
        node.el.style.opacity = String(opt(layer.opacityKeys, t, 1));
      };
    } else if (layer.type === 'ring') {
      node.el = box(root, {
        left: `${layer.x}px`, top: `${layer.y}px`, width: `${layer.r * 2}px`, height: `${layer.r * 2}px`,
        border: `${layer.thickness || 40}px solid ${layer.color}`, borderRadius: '50%',
        transform: 'translate(-50%,-50%)',
      });
      node.render = (t) => {
        const sc = pick(layer.scaleKeys, t, 1);
        node.el.style.transform = `translate(-50%,-50%) scale(${sc})`;
        node.el.style.opacity = String(opt(layer.opacityKeys, t, 1));
      };
    } else if (layer.type === 'badge') {
      const wrap = box(root, { left: `${layer.x}px`, top: `${layer.y}px`, width: '0px', height: '0px' });
      const disc = box(wrap, {
        left: `${-layer.r}px`, top: `${-layer.r}px`, width: `${layer.r * 2}px`, height: `${layer.r * 2}px`,
        borderRadius: '50%', background: layer.color || '#fff', overflow: 'hidden',
        display: 'flex', flexDirection: 'column', alignItems: 'center', justifyContent: 'center',
      });
      const band = box(disc, {
        left: `${-layer.r}px`, top: `${layer.bandTop || layer.r * 0.9}px`,
        width: `${layer.r * 2}px`, height: `${layer.bandH || layer.r * 0.34}px`,
        background: layer.band || '#16205e', transform: `rotate(${layer.bandRot || -12}deg)`,
      });
      (layer.lines || []).forEach((line, i) => {
        const d = box(disc, {
          left: '0px', top: `${line.top === undefined ? layer.r * (i ? 0.5 : 0.2) : line.top}px`,
          width: `${layer.r * 2}px`, textAlign: 'center', fontFamily: line.font || 'Heavy',
          fontSize: `${line.size}px`, color: line.color || '#16205e', lineHeight: '1',
        });
        d.textContent = line.text;
      });
      node.el = wrap;
      node.render = (t) => {
        const sc = pick(layer.scaleKeys, t, 1);
        const rot = pick(layer.rotKeys, t, 0);
        const x = pick(layer.xKeys, t, 0);
        const y = pick(layer.yKeys, t, 0);
        wrap.style.transform = `translate(${x}px, ${y}px) scale(${sc}) rotate(${rot}deg)`;
        wrap.style.opacity = String(opt(layer.opacityKeys, t, 1));
      };
    } else if (layer.type === 'stack') {
      const lines = (layer.lines || []).map((line, i) => {
        const d = box(root, {
          left: `${layer.x}px`, top: `${(layer.y0 || 300) + i * (layer.gap || 200)}px`,
          fontFamily: 'Heavy', fontSize: `${layer.size}px`, fontWeight: 900, color: '#fff',
          whiteSpace: 'nowrap',
        });
        d.textContent = line.text;
        return { d, cfg: { color: line.color || '#fff', stroke: line.stroke || '#fff', strokeW: line.strokeW || 6, hatch: line.hatch || '#fff', center: false }, line: { ...layer, ...line, size: layer.size } };
      });
      node.render = (t) => {
        lines.forEach(({ d, cfg, line }) => {
          const on = t + 1e-9 >= (line.at || 0);
          d.style.display = on ? 'block' : 'none';
          if (!on) return;
          const st = steps(line.states || [[0, 'solid']])(t);
          paintText(d, cfg, st);
          const slide = pick(line.slideKeys, t, 0);
          d.style.transform = `translate(${slide}px, 0px)`;
          d.style.opacity = String(opt(line.opacityKeys, t, 1));
        });
      };
    }
    return node;
  }

  const opt = (k, t, dflt) => (k ? keys(k)(t) : dflt);
  const pick = (k, t, dflt) => (k ? keys(k)(t) : dflt);

  async function boot(cfg) {
    const W = cfg.width || 1920, H = cfg.height || 1080;
    document.documentElement.style.cssText = `width:${W}px;height:${H}px;margin:0`;
    document.body.style.cssText = `margin:0;width:${W}px;height:${H}px;overflow:hidden;background:#000`;
    if (cfg.css) { const st = document.createElement('style'); st.textContent = cfg.css; document.head.appendChild(st); }
    const root = stage(W, H);
    const nodes = cfg.layers.map(l => build(root, l, W, H));
    const vis = cfg.layers.map(l => l.from === undefined ? [-1e9, 1e9] : [l.from, l.to === undefined ? 1e9 : l.to]);
    window.DEMO = { width: W, height: H, fps: cfg.fps || 24, duration: cfg.duration };
    window.renderAt = async (t) => {
      nodes.forEach((n, i) => {
        const on = t >= vis[i][0] - 1e-6 && t <= vis[i][1] + 1e-6;
        try {
          if (n.el) n.el.style.visibility = on ? 'visible' : 'hidden';
          if (!on) return;
          if (n.render) n.render(t);
        } catch (e) { throw new Error(`layer#${i}(${n.cfg && n.cfg.type}): ${e.message}`); }
      });
      for (const n of nodes) { if (n.seek) await n.seek(t); }
    };
    await document.fonts.ready;
    for (const n of nodes) { if (n.ready) await n.ready(); }
    await window.renderAt(0);
  }
  return { boot, keys, steps, seg, clamp, lerp };
})();
