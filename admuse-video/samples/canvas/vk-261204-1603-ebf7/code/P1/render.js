// P1 · 0.000–5.875s（原片 S01+S02）
// 浅蓝到浅粉渐变底 + 黑色版式件 + 条带错位人像：元素错峰入场，最后被小方块逐块擦掉。
window.VKStage = (() => {
  const {seg, ease, rand} = VKAnim;

  const W = 1920, H = 1080;
  const PANEL = {x: 614, w: 856, strips: 12, off: 100};
  const TITLE = {x: 152, capTop: 77, size: 82, track: 7};
  const PRICE = {x: 1400, capBottom: 804, size: 142};
  const INK = '#060606';

  // 入场：小方块在面板区逐块亮起
  const blocks = (() => {
    const cols = 6, rows = 12, cw = PANEL.w / cols, ch = H / rows, out = [];
    for (let r = 0; r < rows; r++) for (let c = 0; c < cols; c++)
      out.push({x: PANEL.x + c * cw, y: r * ch, w: cw + 1, h: ch + 1, k: rand(r * 31 + c * 7 + 5)});
    out.sort((a, b) => a.k - b.k);
    return out.map((b, i) => ({...b, on: 0.31 + 0.60 * (i / (out.length - 1 || 1))}));
  })();

  // 退场：整页被 120px 小方块逐块吃掉
  const wipe = (() => {
    const cols = 16, rows = 9, cw = W / cols, ch = H / rows, out = [];
    for (let r = 0; r < rows; r++) for (let c = 0; c < cols; c++)
      out.push({x: c * cw, y: r * ch, w: cw + 1, h: ch + 1, k: rand(r * 19 + c * 53 + 11)});
    out.sort((a, b) => a.k - b.k);
    return out.map((b, i) => ({...b, off: 4.12 + 0.74 * (i / (out.length - 1 || 1))}));
  })();

  const strips = [...Array(PANEL.strips).keys()].map(i => ({
    i, off: (i % 2 ? -1 : 1) * PANEL.off * (0.22 + 0.78 * rand(i * 13 + 7))
  }));

  let main, ctx, layer, lctx, video, hasVideo = false, mask, mctx;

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

  const rule = (c, x, y, w, h = 14) => { c.fillStyle = INK; c.fillRect(x, y, w, h); };

  function dotCol(c, x, y, r, gap, n, p) {
    c.fillStyle = INK;
    for (let i = 0; i < n; i++) {
      const a = Math.max(0, Math.min(1, (p - i * 0.2) / 0.5));
      if (a <= 0) continue;
      c.globalAlpha = a;
      c.beginPath(); c.arc(x, y + i * gap - (1 - a) * 26, r * (0.55 + 0.45 * a), 0, Math.PI * 2); c.fill();
      c.globalAlpha = 1;
    }
  }

  function drawPanel(t) {
    if (!hasVideo) return;
    const sw = video.videoWidth, sh = video.videoHeight;
    const destW = PANEL.w + PANEL.off * 2;      // 两侧留出血，条带错位后仍不露底
    const k = destW / sw, destH = sh * k;
    const ty0 = -(destH - H) / 2;
    const ph = H / PANEL.strips;
    for (const s of strips) {
      const sy = (s.i * ph - ty0) / k, syh = ph / k;
      const dx = PANEL.x - (destW - PANEL.w) / 2 + s.off;
      lctx.drawImage(video, 0, sy, sw, syh, dx, s.i * ph, destW, ph + 1);
    }
    mctx.clearRect(0, 0, W, H); mctx.fillStyle = '#000';
    for (const b of blocks) if (t >= b.on) mctx.fillRect(b.x, b.y, b.w, b.h);
    lctx.globalCompositeOperation = 'destination-in';
    lctx.drawImage(mask, 0, 0);
    lctx.globalCompositeOperation = 'source-over';
  }

  function drawLayout(t) {
    // 标题：从左侧滑入，带两层残影
    const pin = ease.out(seg(t, 0.46, 0.92));
    const tx = TITLE.x - 300 * (1 - pin);
    const ty = TITLE.capTop + TITLE.size * 0.73;
    for (const [o, a] of [[64, 0.14], [32, 0.3], [0, 1]]) {
      lctx.globalAlpha = a * (o === 0 ? 1 : 1 - seg(t, 0.80, 1.10));
      text(lctx, '_LOOK 01_', tx + o, ty, TITLE.size, {track: TITLE.track});
    }
    lctx.globalAlpha = 1;

    // 左侧短横线
    let p = ease.out(seg(t, 1.00, 1.32));
    if (p > 0) { lctx.globalAlpha = p; rule(lctx, 189 - 180 * (1 - p), 414, 234, 12); lctx.globalAlpha = 1; }
    // 右上长横线
    p = ease.out(seg(t, 1.34, 1.66));
    if (p > 0) { lctx.globalAlpha = p; rule(lctx, 1491 + 180 * (1 - p), 650, 240, 14); lctx.globalAlpha = 1; }
    // 点列
    dotCol(lctx, 1878, 176, 11, 104, 3, seg(t, 1.08, 1.58));
    dotCol(lctx, 88, 700, 12, 90, 4, seg(t, 1.38, 1.94));
    // 季节号
    p = ease.out(seg(t, 1.24, 1.60));
    if (p > 0) {
      lctx.globalAlpha = p;
      text(lctx, 'SS26', PRICE.x, PRICE.capBottom + 80 * (1 - p), PRICE.size, {track: 2});
      lctx.globalAlpha = 1;
    }
    // 左下图形簇
    p = ease.out(seg(t, 1.52, 1.88));
    if (p > 0) {
      lctx.globalAlpha = p;
      const oy = 60 * (1 - p);
      lctx.fillStyle = INK;
      lctx.beginPath(); lctx.moveTo(96, 966 + oy); lctx.lineTo(127, 900 + oy); lctx.lineTo(158, 966 + oy);
      lctx.closePath(); lctx.fill();
      lctx.beginPath(); lctx.arc(224, 930 + oy, 32, 0, Math.PI * 2); lctx.fill();
      lctx.fillRect(196, 968 + oy, 58, 58);
      lctx.beginPath(); lctx.arc(330, 962 + oy, 30, 0, Math.PI * 2); lctx.fill();
      lctx.globalAlpha = 1;
    }
    // 右下两行小字
    p = ease.out(seg(t, 1.70, 2.02));
    if (p > 0) {
      lctx.globalAlpha = p;
      const oy = 44 * (1 - p);
      text(lctx, 'EVERY LOOK,', 1836, 900 + oy, 30, {align: 'right', track: 2});
      text(lctx, 'ONE STUDIO', 1836, 938 + oy, 30, {align: 'right', track: 2});
      lctx.globalAlpha = 1;
    }
    dotCol(lctx, 1500, 986, 10, 38, 3, seg(t, 2.62, 2.96));
    // 角框（左竖 + 上横 + 下横，右侧开口）
    p = ease.out(seg(t, 1.92, 2.30));
    if (p > 0) {
      lctx.globalAlpha = p;
      const oy = 40 * (1 - p);
      rule(lctx, 1362 - 60 * (1 - p), 675 + oy, 14, 180);
      rule(lctx, 1362 - 60 * (1 - p), 675 + oy, 333, 14);
      rule(lctx, 1362 - 60 * (1 - p), 841 + oy, 498, 14);
      lctx.globalAlpha = 1;
    }
  }

  function gradient() {
    const g = ctx.createLinearGradient(0, 0, W * 0.1, H);
    g.addColorStop(0, '#f1f1fd'); g.addColorStop(0.5, '#f8f1f9'); g.addColorStop(1, '#fcf0f0');
    ctx.fillStyle = g; ctx.fillRect(0, 0, W, H);
  }

  function wordmark() {
    ctx.globalAlpha = 0.15;
    text(ctx, 'AURA STUDIO', 1848, 1032, 116, {align: 'right', color: '#ffffff'});
    ctx.globalAlpha = 1;
  }

  async function init(media) {
    main = document.querySelector('#stage');
    ctx = main.getContext('2d');
    layer = document.createElement('canvas'); layer.width = W; layer.height = H;
    lctx = layer.getContext('2d');
    mask = document.createElement('canvas'); mask.width = W; mask.height = H;
    mctx = mask.getContext('2d');
    await document.fonts.load('82px TKAnton', '_LOOK 01_ SS26 EVERY LOOK, ONE STUDIO AURA');
    await document.fonts.load('142px TKAnton', 'SS26');
    if (media.video) {
      video = document.querySelector('#clip');
      await VKMedia.readyVideo(video);
      hasVideo = true;
    }
  }

  async function render(t) {
    gradient();
    if (hasVideo && t >= 0.30 && t < 4.95) {
      await VKMedia.seekVideo(video, Math.min(t, video.duration - 0.06), {fps: 24});
    }
    lctx.clearRect(0, 0, W, H);
    if (hasVideo && t >= 0.30) drawPanel(t);
    drawLayout(t);
    lctx.globalCompositeOperation = 'destination-out';
    for (const b of wipe) if (t >= b.off) { lctx.fillStyle = '#000'; lctx.fillRect(b.x, b.y, b.w, b.h); }
    lctx.globalCompositeOperation = 'source-over';
    ctx.drawImage(layer, 0, 0);
    wordmark();
  }

  return {init, render, W, H};
})();
