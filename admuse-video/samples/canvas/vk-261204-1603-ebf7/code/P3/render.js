// P3 · 11.4167–16.125s（原片 S05）
// 生成好的户外人像作底片，横条切片从右滑入成型；黑圆环徽章 + 版式小件入场，最后缓慢推近收尾。
window.VKStage = (() => {
  const {seg, ease} = VKAnim;

  const W = 1920, H = 1080;
  const INK = '#060606';
  const BADGE = {x: 960, y: 500, r: 244, ring: 42};
  const BANDS = 15;

  let ctx, layer, lctx, video;

  const bands = [...Array(BANDS).keys()].map(i => ({i, t0: 0.012 * i, t1: 0.30 + 0.036 * i}));

  function text(c, str, x, y, size, {color = INK, align = 'left', track = 0} = {}) {
    c.font = `${size}px TKAnton, system-ui`;
    c.fillStyle = color; c.textBaseline = 'alphabetic'; c.textAlign = 'left';
    if (!track) { c.textAlign = align; c.fillText(str, x, y); return; }
    const chars = [...str];
    const widths = chars.map(ch => c.measureText(ch).width + track);
    const total = widths.reduce((a, b) => a + b, 0) - track;
    let cx = align === 'center' ? x - total / 2 : align === 'right' ? x - total : x;
    chars.forEach((ch, i) => { c.fillText(ch, cx, y); cx += widths[i]; });
  }

  const rule = (c, x, y, w, h = 12) => { c.fillStyle = INK; c.fillRect(x, y, w, h); };

  function drawPhoto(t) {
    const push = 1 + 0.075 * ease.inOut(seg(t, 2.43, 4.708));
    lctx.save();
    lctx.translate(W / 2, H / 2); lctx.scale(push, push); lctx.translate(-W / 2, -H / 2);
    const bh = H / BANDS, S = 1.08, OFFX = -120, ty = -(H * S - H) / 2;
    for (const b of bands) {
      const p = ease.out(seg(t, b.t0, b.t1));
      if (p <= 0) continue;
      const dx = (1 - p) * W * 0.62;
      const sy = (b.i * bh - ty) / S, sh = bh / S;
      lctx.save();
      lctx.beginPath(); lctx.rect(0, b.i * bh, W, bh + 1); lctx.clip();
      lctx.drawImage(video, 0, sy, W, sh, OFFX + dx, b.i * bh, W * S, bh + 1);
      lctx.restore();
    }
    lctx.restore();
  }

  function drawBadge(t) {
    const p = ease.out(seg(t, 0.20, 0.62));
    const q = ease.out(seg(t, 0.32, 0.98));
    if (p <= 0) return;
    const cx = BADGE.x, cy = BADGE.y + 26 * (1 - p);
    ctx.save();
    ctx.translate(cx, cy);
    ctx.rotate(-0.06 * (1 - p));
    ctx.scale(0.62 + 0.38 * ease.outBack(p), 0.62 + 0.38 * ease.outBack(p));
    ctx.translate(-cx, -cy);
    ctx.strokeStyle = INK; ctx.lineWidth = BADGE.ring;
    ctx.beginPath(); ctx.arc(cx, cy, BADGE.r - BADGE.ring / 2, 0, Math.PI * 2); ctx.stroke();
    const lines = [['AURA', 372], ['STUDIO', 464], ['SS26', 556]];
    lines.forEach(([s, y], i) => {
      const a = ease.out(seg(q * 1.0, i * 0.22, i * 0.22 + 0.55));
      if (a <= 0) return;
      ctx.globalAlpha = a;
      text(ctx, s, cx, y + 24 * (1 - a), 84, {align: 'center', track: 1});
      ctx.globalAlpha = 1;
    });
    const a2 = ease.out(seg(q, 0.62, 1.0));
    if (a2 > 0) {
      ctx.globalAlpha = a2;
      text(ctx, '1920x1080', cx, 618 + 16 * (1 - a2), 34, {align: 'center', track: 3});
      ctx.globalAlpha = 1;
    }
    ctx.restore();
  }

  function drawDecor(t) {
    let p = ease.out(seg(t, 0.73, 1.12));
    if (p > 0) { ctx.globalAlpha = p; rule(ctx, 214 - 150 * (1 - p), 300, 236, 12); ctx.globalAlpha = 1; }
    p = ease.out(seg(t, 0.95, 1.34));
    if (p > 0) { ctx.globalAlpha = p; rule(ctx, 1382 + 170 * (1 - p), 672, 250, 12); ctx.globalAlpha = 1; }
    p = ease.out(seg(t, 1.18, 1.56));
    if (p > 0) {
      ctx.globalAlpha = p;
      const w = 30 + 6 * p;
      ctx.fillStyle = INK; ctx.fillRect(300, 946, 120, 12);
      ctx.beginPath(); ctx.arc(492, 952, w / 2, 0, Math.PI * 2); ctx.fill();
      ctx.globalAlpha = 1;
    }
    for (let i = 0; i < 4; i++) {
      const a = Math.max(0, Math.min(1, (seg(t, 1.05, 1.45) - i * 0.18) / 0.5));
      if (a <= 0) continue;
      ctx.globalAlpha = a; ctx.fillStyle = INK;
      ctx.beginPath(); ctx.arc(1858, 120 + i * 62 - (1 - a) * 20, 10, 0, Math.PI * 2); ctx.fill();
      ctx.globalAlpha = 1;
    }
    p = ease.out(seg(t, 0.78, 1.48));
    if (p > 0) {
      ctx.globalAlpha = p;
      text(ctx, 'STUDIO-AURA.COM', 960, 856 + 26 * (1 - p), 42, {align: 'center', track: 4});
      ctx.globalAlpha = 1;
    }
  }

  function gradient() {
    const g = ctx.createLinearGradient(0, 0, W * 0.1, H);
    g.addColorStop(0, '#f1f1fd'); g.addColorStop(0.5, '#f8f1f9'); g.addColorStop(1, '#fcf0f0');
    ctx.fillStyle = g; ctx.fillRect(0, 0, W, H);
  }

  async function init() {
    ctx = document.querySelector('#stage').getContext('2d');
    layer = document.createElement('canvas'); layer.width = W; layer.height = H;
    lctx = layer.getContext('2d');
    await document.fonts.load('88px TKAnton', 'AURA STUDIO SS26 1920x1080 STUDIO-AURA.COM');
    video = document.querySelector('#clip');
    await VKMedia.readyVideo(video);
  }

  async function render(t) {
    gradient();
    await VKMedia.seekVideo(video, Math.min(t, video.duration - 0.06), {fps: 24});
    lctx.clearRect(0, 0, W, H);
    drawPhoto(t);
    ctx.drawImage(layer, 0, 0);
    drawBadge(t);
    drawDecor(t);
    ctx.globalAlpha = 0.16;
    text(ctx, 'AURA STUDIO', 1848, 1032, 116, {align: 'right', color: '#ffffff'});
    ctx.globalAlpha = 1;
  }

  return {init, render, W, H};
})();
