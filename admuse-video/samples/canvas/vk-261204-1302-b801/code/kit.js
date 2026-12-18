/* 公共绘制工具：散景、逐字文字、拉伸拖影。所有函数都是 t 的纯函数。 */
(function () {
  const K = {};

  K.clamp = (v, a, b) => Math.min(b, Math.max(a, v));
  K.lerp = (a, b, p) => a + (b - a) * p;
  K.seg = (t, a, b) => (b <= a ? (t >= b ? 1 : 0) : K.clamp((t - a) / (b - a), 0, 1));
  K.ease = {
    inOut: p => (p < 0.5 ? 2 * p * p : 1 - Math.pow(-2 * p + 2, 2) / 2),
    out: p => 1 - Math.pow(1 - p, 3),
    out2: p => 1 - Math.pow(1 - p, 2),
    in: p => p * p * p,
    smooth: p => p * p * (3 - 2 * p),
    outBack: p => {
      const c1 = 1.70158, c3 = c1 + 1;
      return 1 + c3 * Math.pow(p - 1, 3) + c1 * Math.pow(p - 1, 2);
    },
    outBackSoft: p => {
      const c1 = 0.9, c3 = c1 + 1;
      return 1 + c3 * Math.pow(p - 1, 3) + c1 * Math.pow(p - 1, 2);
    }
  };

  K.rgb = c => `rgb(${c[0]},${c[1]},${c[2]})`;
  K.rgba = (c, a) => `rgba(${c[0]},${c[1]},${c[2]},${a})`;
  K.mixW = (c, k) => [
    Math.round(K.lerp(c[0], 255, k)),
    Math.round(K.lerp(c[1], 255, k)),
    Math.round(K.lerp(c[2], 255, k))
  ];

  /* 失焦光斑：内部基本平坦、边缘略亮再软掉，接近真实散景 */
  K.disc = function (ctx, d) {
    const r = d.r, a = d.alpha;
    if (r <= 0.5 || a <= 0.002) return;
    const g = ctx.createRadialGradient(d.x, d.y, r * 0.02, d.x, d.y, r);
    const c = d.color;
    g.addColorStop(0.00, K.rgba(c, 0.46 * a));
    g.addColorStop(0.45, K.rgba(c, 0.44 * a));
    g.addColorStop(0.78, K.rgba(c, 0.48 * a));
    g.addColorStop(0.90, K.rgba(c, 0.54 * a));
    g.addColorStop(0.958, K.rgba(K.mixW(c, 0.30), 0.20 * a));
    g.addColorStop(1.00, K.rgba(c, 0));
    ctx.fillStyle = g;
    ctx.beginPath();
    ctx.arc(d.x, d.y, r, 0, Math.PI * 2);
    ctx.fill();
  };

  /* 一层散景：叠加混合；discs 由页面给出基础位置与漂移 */
  K.bokehLayer = function (ctx, W, H, discs, t, opt) {
    const o = opt || {};
    const scale = o.scale || 1;
    const bright = o.bright == null ? 1 : o.bright;
    ctx.save();
    ctx.globalCompositeOperation = 'lighter';
    ctx.translate(W / 2, H / 2);
    ctx.scale(scale, scale);
    ctx.translate(-W / 2, -H / 2);
    for (const d of discs) {
      const w = Math.sin(t * (d.wf || 0.5) + (d.ph || 0)) ;
      const x = (d.x + d.dx * t + (d.wob || 0) * w * 0.01) * W;
      const y = (d.y + d.dy * t + (d.wobY || 0) * Math.cos(t * (d.wf || 0.5) + (d.ph || 0)) * 0.01) * H;
      const r = d.r * H * (1 + (d.rg || 0) * t);
      const tw = 0.86 + 0.14 * Math.sin(t * (d.tw || 0.7) + (d.ph || 0) * 1.7);
      K.disc(ctx, {x, y, r, color: d.color, alpha: (d.a == null ? 1 : d.a) * tw * bright});
    }
    ctx.restore();
  };

  /* 柔光：把已经画好的层缩小做模糊再叠回去，模拟散景溢出 */
  K.bloom = function (ctx, layer, W, H, amount, blurPx) {
    if (amount <= 0.001) return;
    ctx.save();
    ctx.globalCompositeOperation = 'lighter';
    ctx.globalAlpha = amount;
    ctx.filter = `blur(${blurPx}px)`;
    ctx.drawImage(layer, 0, 0, W, H);
    ctx.restore();
  };

  /* 逐字绘制：字距 tracking、每字 alpha 由回调给出 */
  K.line = function (ctx, o) {
    const chars = Array.from(o.text);
    ctx.font = `${o.weight || 900} ${o.size}px ${o.family}`;
    ctx.textBaseline = 'alphabetic';
    const ws = chars.map(ch => ctx.measureText(ch).width);
    const total = ws.reduce((a, b) => a + b, 0) + o.tracking * (chars.length - 1);
    let pen = (o.align === 'center') ? (o.x - total / 2) : o.x;
    pen += o.offsetX || 0;
    const y = o.baselineY + (o.offsetY || 0);
    ctx.fillStyle = o.color;
    for (let i = 0; i < chars.length; i++) {
      const a = (o.charAlpha ? o.charAlpha(i) : 1) * (o.alpha == null ? 1 : o.alpha);
      if (a > 0.002) {
        ctx.globalAlpha = a;
        ctx.fillText(chars[i], pen, y);
      }
      pen += ws[i] + o.tracking;
    }
    ctx.globalAlpha = 1;
    return total;
  };

  /* 一段文字块的入场：返回逐字 alpha 回调与当前字距 */
  K.reveal = function (t, start, count, stagger, fade, trackingFrom, trackingTo, easeFn) {
    const e = easeFn || K.ease.out2;
    const p = K.clamp((t - start) / Math.max(0.001, (count - 1) * stagger + fade), 0, 1);
    const tracking = K.lerp(trackingFrom, trackingTo, e(p));
    return {
      tracking: tracking,
      charAlpha: i => K.clamp((t - (start + i * stagger)) / fade, 0, 1)
    };
  };

  /* 拉伸拖影：把已画好的整帧沿方向重复叠加，做出转场时的拉丝 */
  K.smear = function (ctx, layer, W, H, o) {
    const amt = o.amount;
    const copies = o.copies || 14;
    const dx = o.dx || 0, dy = o.dy || 0;
    const dist = (o.dist || 700) * amt;
    const scale = 1 + (o.zoom == null ? 0.3 : o.zoom) * amt;
    const blur = (o.blur == null ? 14 : o.blur) * amt;
    ctx.save();
    ctx.fillStyle = o.background || '#000';
    ctx.fillRect(0, 0, W, H);
    /* 底：整幅放大 + 方向模糊，让画面整体糊掉 */
    ctx.globalCompositeOperation = 'source-over';
    ctx.globalAlpha = 1;
    ctx.filter = `blur(${(blur * 1.6).toFixed(2)}px)`;
    ctx.setTransform(1, 0, 0, 1, 0, 0);
    ctx.translate(W / 2, H / 2);
    ctx.scale(scale, scale);
    ctx.translate(-W / 2, -H / 2);
    ctx.drawImage(layer, 0, 0, W, H);
    /* 拉丝：沿方向错位叠加，保留原来的颜色 */
    ctx.globalCompositeOperation = 'lighter';
    ctx.filter = `blur(${blur.toFixed(2)}px)`;
    for (let i = 0; i < copies; i++) {
      const q = i / (copies - 1);
      const off = (q - 0.5) * dist;
      const s = K.lerp(scale, 1, q * 0.55);
      const a = (0.02 + 0.09 * (1 - q)) * (o.gain || 1);
      ctx.globalAlpha = Math.min(1, a);
      ctx.setTransform(1, 0, 0, 1, 0, 0);
      ctx.translate(W / 2 + dx * off, H / 2 + dy * off);
      ctx.scale(s, s);
      ctx.translate(-W / 2, -H / 2);
      ctx.drawImage(layer, 0, 0, W, H);
    }
    ctx.restore();
    if (o.flash > 0.001) {
      ctx.save();
      ctx.globalCompositeOperation = 'lighter';
      ctx.fillStyle = `rgba(255,255,255,${(o.flash * amt).toFixed(3)})`;
      ctx.fillRect(0, 0, W, H);
      ctx.restore();
    }
  };

  /* 底部/四周压暗，避免画面发灰 */
  K.vignette = function (ctx, W, H, strength) {
    if (!strength) return;
    const g = ctx.createRadialGradient(W / 2, H * 0.48, H * 0.28, W / 2, H * 0.5, H * 0.95);
    g.addColorStop(0, 'rgba(0,0,0,0)');
    g.addColorStop(1, `rgba(0,0,0,${strength})`);
    ctx.fillStyle = g;
    ctx.fillRect(0, 0, W, H);
  };

  K.base = function (ctx, W, H, color) {
    ctx.fillStyle = color;
    ctx.fillRect(0, 0, W, H);
  };

  window.KIT = K;
})();
