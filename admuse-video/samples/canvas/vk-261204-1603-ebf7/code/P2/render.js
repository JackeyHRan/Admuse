// P2 · 5.875–11.4167s（原片 S03+S04）
// 黑字卡拉远成横向内容条：两段循环编号 + 圆人像 + 名字卡，整体向左匀速滚动；
// 条带尾部离场后只剩两点短记号（原片 10.5 后的空场）。
window.VKStage = (() => {
  const {seg, ease} = VKAnim;

  const W = 1920, H = 1080, FPS = 24;
  const INK = '#060606';

  const MODULES = [
    {x: -760, who: 'b'}, {x: -210, who: 'b'}, {x: 340, who: 'c'},
    {x: 890, who: 'b'}, {x: 1440, who: 'c'}
  ];
  const TAIL = {x: 1950, w: 110};

  const CAM = [
    {t: 0.00, s: 8.70, cx: 105, cy: 545, e: ease.inOut},
    {t: 0.22, s: 8.00, cx: 160, cy: 545, e: ease.inOut},
    {t: 0.575, s: 1.0, cx: 877, cy: 540, e: ease.inOut},
    {t: 4.90, s: 1.0, cx: 3191, cy: 540, e: ease.linear}
  ];

  const COPY = {
    b: {num: 'N°02', cap: ['SIX CUTS,', 'ONE SILHOUETTE'], card: ['LOOK', '02']},
    c: {num: 'N°03', cap: ['EVERY PIECE,', 'THREE FITS'], card: ['LOOK', '03']}
  };

  let ctx, imgs = {}, layer, lctx;

  function camera(t) {
    if (t <= CAM[0].t) return CAM[0];
    for (let i = 1; i < CAM.length; i++) {
      if (t <= CAM[i].t) {
        const a = CAM[i - 1], b = CAM[i], p = b.e(seg(t, a.t, b.t));
        return {s: a.s + (b.s - a.s) * p, cx: a.cx + (b.cx - a.cx) * p, cy: a.cy + (b.cy - a.cy) * p};
      }
    }
    return CAM[CAM.length - 1];
  }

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

  function circlePortrait(c, who, cx, cy, r) {
    const im = imgs[who];
    if (!im) return;
    const side = im.width * 0.62, sx = im.width * 0.5 - side / 2, sy = im.height * 0.38 - side * 0.52;
    c.save();
    c.beginPath(); c.arc(cx, cy, r, 0, Math.PI * 2); c.clip();
    c.drawImage(im, sx, Math.max(0, sy), side, side, cx - r, cy - r, r * 2, r * 2);
    c.restore();
  }

  function nameCard(c, cp, x, y, alpha) {
    c.globalAlpha = alpha;
    c.fillStyle = INK; c.fillRect(x, y, 240, 150);
    text(c, cp[0], x + 18, y + 64, 40, {color: '#ffffff', track: 2});
    text(c, cp[1], x + 18, y + 122, 40, {color: '#ffffff', track: 2});
    c.globalAlpha = 1;
  }

  function drawWorld(t) {
    const cam = camera(t);
    lctx.save();
    lctx.translate(960, 540); lctx.scale(cam.s, cam.s); lctx.translate(-cam.cx, -cam.cy);
    for (const m of MODULES) {
      const cp = COPY[m.who];
      circlePortrait(lctx, m.who, m.x + 85, 245, 85);
      text(lctx, cp.num, m.x, 520, 110, {track: 2});
      text(lctx, cp.cap[0], m.x, 572, 22, {track: 1.6});
      text(lctx, cp.cap[1], m.x, 602, 22, {track: 1.6});
      lctx.fillStyle = INK; lctx.fillRect(m.x, 645, 120, 6);
      for (let i = 0; i < 3; i++) {
        lctx.beginPath(); lctx.arc(m.x + 480, 190 + i * 32, 7, 0, Math.PI * 2); lctx.fill();
      }
      nameCard(lctx, cp.card, m.x + 230, 470, 1);
    }
    lctx.fillStyle = INK; lctx.fillRect(TAIL.x, 640, TAIL.w, 6);
    // 起手字卡残影
    if (t < 0.42) {
      const a = 1 - seg(t, 0.10, 0.42);
      const g = camera(Math.max(0, t - 0.06));
      lctx.save();
      lctx.translate(960, 540); lctx.scale(g.s, g.s); lctx.translate(-g.cx, -g.cy);
      nameCard(lctx, COPY.b.card, -210 + 230 + 26, 470, 0.28 * a);
      lctx.restore();
    }
    lctx.restore();
  }

  function drawMarks(t) {
    if (t < 4.55) return;
    const p = seg(t, 4.55, 4.90);
    const w = 44 * (1 - p) + 20 * p;              // 短横线收成点
    ctx.fillStyle = INK;
    ctx.fillRect(W * 0.925 - w / 2, H * 0.152, w, 20 - 8 * p);
    ctx.beginPath(); ctx.arc(W * 0.07, H * 0.762, 12 * (0.6 + 0.4 * p), 0, Math.PI * 2); ctx.fill();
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
    await document.fonts.load('110px TKAnton', 'N°02 N°03 LOOK SIX CUTS ONE SILHOUETTE');
    for (const who of ['b', 'c']) {
      const im = new Image(); im.src = `${who}.png`; await im.decode(); imgs[who] = im;
    }
  }

  async function render(t) {
    gradient();
    lctx.clearRect(0, 0, W, H);
    if (t < 4.92) drawWorld(t);
    ctx.drawImage(layer, 0, 0);
    drawMarks(t);
    ctx.globalAlpha = 0.15;
    text(ctx, 'AURA STUDIO', 1848, 1032, 116, {align: 'right', color: '#ffffff'});
    ctx.globalAlpha = 1;
  }

  return {init, render, W, H};
})();
