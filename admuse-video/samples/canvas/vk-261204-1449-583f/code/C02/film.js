/* c225 照片动效幻灯片复刻 · 版式渲染器
 * 整片一条时间轴：renderAt(t) 里的 t 是成片绝对秒数。
 * 每个页面只渲自己的窗口（window.FILM.start / dur），画面完全由 t 算出。
 */
(() => {
  const {seg, ease, clamp} = VKAnim;
  const F = window.FILM;
  const FPS = 24;
  const W = 1920, H = 1080;
  const NAVY = '#000031';
  const CARD = {x: 0, y: 75, w: 1920, h: 930};     // 上下各留 6.94% 深蓝卡边
  const CARD_CY = CARD.y + CARD.h / 2;

  // ---------- 时间表（成片绝对秒数） ----------
  // 9 张照片卡：第 1 张是生成底片（视频），其余是静态人像
  const CARDS_ALL = [
    {id: 'P1', kind: 'video', src: 'bg.mp4', vt: 0.333, a: 0.560, b: 3.294,
     zoom: [1.000, 1.045], tx: [0, -6]},
    {id: 'P2', kind: 'img', src: '../plates/P2.png', a: 3.294, b: 6.627,
     zoom: [1.035, 1.090], tx: [0, 0]},
    {id: 'P3', kind: 'img', src: '../plates/P3.png', a: 7.420, b: 10.382,
     zoom: [1.075, 1.005], tx: [10, -4]},
    {id: 'P4', kind: 'img', src: '../plates/P4.png', a: 10.382, b: 13.628,
     zoom: [1.030, 1.100], tx: [0, 6]},
    {id: 'P5', kind: 'img', src: '../plates/P5.png', a: 14.463, b: 17.220,
     zoom: [1.000, 1.070], tx: [-8, 0]},
    // 第 6 张：窄边卡边（左侧留深蓝窄边 + 细橙竖条），跨 S08 后段与 S09 连续推近
    {id: 'P6', kind: 'img', src: '../plates/P6.png', a: 17.220, b: 20.713, inset: 52,
     zoom: [1.000, 1.105], tx: [0, 0]},
    {id: 'P7', kind: 'img', src: '../plates/P7.png', a: 21.592, b: 24.555,
     zoom: [1.060, 1.120], tx: [0, 0]},
    {id: 'P8', kind: 'img', src: '../plates/P8.png', a: 24.555, b: 27.882,
     zoom: [1.020, 1.085], tx: [0, 0]},
  ];

  // 每页只建自己窗口里的照片卡（跨页的卡各自实例化，画面由同一份时间表算出）
  const CARDS = CARDS_ALL.filter(c => c.b > F.start + 1e-6 && c.a < F.start + F.dur - 1e-6
                                   && (c.kind !== 'video' || F.video));

  // 闪白转场：cover=白块从画面中部展开铺满；reveal=白场退去露出下一张；band=白场收成细白线落到深蓝
  const FLASHES = [
    {t0: 0.268, t1: 0.556, kind: 'cover'},
    {t0: 0.560, t1: 0.960, kind: 'reveal'},
    {t0: 6.250, t1: 6.627, kind: 'cover', dir: 'right'},
    {t0: 6.627, t1: 6.860, kind: 'band'},
    {t0: 7.240, t1: 7.416, kind: 'cover'},
    {t0: 7.420, t1: 7.960, kind: 'reveal'},
    {t0: 13.440, t1: 13.628, kind: 'cover', dir: 'right'},
    {t0: 13.628, t1: 13.960, kind: 'band'},
    {t0: 14.300, t1: 14.458, kind: 'cover'},
    {t0: 14.463, t1: 14.720, kind: 'reveal'},
    {t0: 20.400, t1: 20.713, kind: 'cover', xglyph: 1.35},
    {t0: 20.713, t1: 21.050, kind: 'band'},
    {t0: 21.440, t1: 21.588, kind: 'cover'},
    {t0: 21.592, t1: 22.220, kind: 'reveal'},
    {t0: 27.400, t1: 27.878, kind: 'cover', xglyph: 1.35},
    {t0: 27.882, t1: 28.020, kind: 'reveal'},
  ];

  // 中部细白线：片头长出来，三段气口里停住，片尾收位
  function lineState(t) {
    if (t < 0.100) return {w: 0, op: 0};
    if (t < 0.340) return {w: ease.out(seg(t, 0.100, 0.300)), op: 1};
    if (t >= 6.860 && t < 7.250) return {w: 1, op: 1};
    if (t >= 13.960 && t < 14.310) return {w: 1, op: 1};
    if (t >= 21.050 && t < 21.450) return {w: 1, op: 1};
    if (t >= 28.020) return {w: 1, op: 1};
    return {w: 0, op: 0};
  }

  // 粗体大字：第 1、2 张照片上出现（同一行）
  const TYPE = {a: 0.980, b: 6.310, word: 'MOMENTS',
                in0: 0.980, in1: 1.120, sweep0: 1.020, sweep1: 1.360,
                out0: 6.150, out1: 6.310};

  // 圆形徽标：结尾两张照片上居中
  const BADGE = {a: 22.220, b: 27.400, in0: 22.260, in1: 22.760,
                 zoom: [0.72, 1.06]};
  const BADGE_LINES = ['影像', '集', '01'];
  const BADGE_SMALL = 'MOMENTS 2026';
  const MARK = 'MUSE · 影像集 01';

  // ---------- 装饰小图（点阵 / 细斜线 / 三角 / 加号 / 星形 / 圆点 / 弧线） ----------
  const DECO = {
    S02: [
      {k: 'dots', x: 52, y: 108, s: 118, a: 1.02, b: 3.288},
      {k: 'line', x: 1602, y: 148, s: 168, r: -28, a: 1.10, b: 3.288},
      {k: 'tri', x: 528, y: 196, s: 30, r: 8, a: 1.18, b: 3.288},
      {k: 'plus', x: 1476, y: 322, s: 34, a: 1.30, b: 3.288},
      {k: 'dots', x: 56, y: 872, s: 96, a: 1.42, b: 3.288},
      {k: 'star', x: 1628, y: 862, s: 34, a: 1.55, b: 3.288},
    ],
    S03: [
      {k: 'plus', x: 108, y: 520, s: 40, a: 3.36, b: 6.310},
      {k: 'plus', x: 296, y: 604, s: 30, a: 3.52, b: 6.310},
      {k: 'plus', x: 612, y: 566, s: 24, a: 3.70, b: 6.310},
      {k: 'dots', x: 1774, y: 176, s: 104, a: 3.46, b: 6.310},
      {k: 'line', x: 1700, y: 316, s: 150, r: -32, a: 3.60, b: 6.310},
      {k: 'star', x: 1826, y: 300, s: 30, a: 3.80, b: 6.310},
      {k: 'tri', x: 704, y: 726, s: 26, r: -12, a: 3.95, b: 6.310},
    ],
    S05: [
      {k: 'disc', x: 1712, y: 556, s: 152, a: 8.02, b: 10.260},
      {k: 'plus', x: 140, y: 640, s: 38, a: 8.14, b: 10.260},
      {k: 'plus', x: 356, y: 566, s: 26, a: 8.30, b: 10.260},
      {k: 'star', x: 1660, y: 258, s: 30, a: 8.20, b: 10.260},
      {k: 'dots', x: 40, y: 812, s: 92, a: 8.44, b: 10.260},
      {k: 'line', x: 1300, y: 900, s: 160, r: -26, a: 8.58, b: 10.260},
    ],
    S06: [
      {k: 'dots', x: 1768, y: 148, s: 110, a: 10.46, b: 13.440},
      {k: 'line', x: 1640, y: 300, s: 148, r: -30, a: 10.58, b: 13.440},
      {k: 'disc', x: 74, y: 934, s: 44, a: 10.72, b: 13.440},
      {k: 'dots', x: 44, y: 770, s: 86, a: 10.86, b: 13.440},
      {k: 'plus', x: 330, y: 300, s: 32, a: 12.94, b: 13.440},
      {k: 'star', x: 1560, y: 600, s: 26, a: 13.06, b: 13.440},
    ],
    S08: [
      {k: 'plus', x: 96, y: 240, s: 36, a: 14.80, b: 17.220},
      {k: 'dots', x: 1766, y: 320, s: 96, a: 14.90, b: 17.220},
      {k: 'line', x: 1520, y: 200, s: 140, r: -34, a: 15.02, b: 17.220},
      {k: 'star', x: 300, y: 828, s: 30, a: 15.14, b: 17.220},
      {k: 'tri', x: 1330, y: 860, s: 28, r: 180, a: 15.26, b: 17.220},
    ],
    S09: [
      {k: 'disc', x: 70, y: 930, s: 46, a: 17.30, b: 20.400},
      {k: 'dots', x: 42, y: 764, s: 88, a: 17.42, b: 20.400},
      {k: 'dots', x: 1762, y: 168, s: 104, a: 17.56, b: 20.400},
      {k: 'line', x: 1640, y: 316, s: 150, r: -30, a: 17.70, b: 20.400},
      {k: 'star', x: 1800, y: 346, s: 28, a: 17.84, b: 20.400},
    ],
    S11: [
      {k: 'tri', x: 70, y: 826, s: 34, r: 0, color: '#2A2ABE', a: 22.30, b: 24.547},
      {k: 'star', x: 44, y: 104, s: 30, a: 22.44, b: 24.547},
      {k: 'dots', x: 1760, y: 148, s: 100, a: 22.58, b: 24.547},
      {k: 'line', x: 1636, y: 306, s: 146, r: -30, a: 22.72, b: 24.547},
    ],
    S12: [
      {k: 'tri', x: 64, y: 838, s: 34, r: 0, color: '#2A2ABE', a: 24.62, b: 27.400},
      {k: 'star', x: 40, y: 112, s: 30, a: 24.76, b: 27.400},
      {k: 'dots', x: 1758, y: 154, s: 100, a: 24.90, b: 27.400},
      {k: 'line', x: 1630, y: 312, s: 146, r: -30, a: 25.04, b: 27.400},
    ],
  };
  const DECO_IN = 0.22;

  // ---------- DOM ----------
  const stage = document.getElementById('stage');
  const el = (tag, cls, parent) => {
    const n = document.createElement(tag);
    if (cls) n.className = cls;
    (parent || stage).appendChild(n);
    return n;
  };

  const cardLayer = el('div', 'layer');
  const lineBox = el('div', 'layer');
  const typeLayer = el('div', 'layer');
  const decoLayer = el('div', 'layer');
  const badgeLayer = el('div', 'layer');
  const flashLayer = el('div', 'layer');
  const markNode = el('div', 'mark');
  markNode.textContent = MARK;

  // 照片卡
  const cards = CARDS.map(spec => {
    const box = el('div', 'card', cardLayer);
    box.style.left = (CARD.x + (spec.inset || 0)) + 'px';
    box.style.top = CARD.y + 'px';
    box.style.width = (CARD.w - (spec.inset || 0)) + 'px';
    box.style.height = CARD.h + 'px';
    let media;
    if (spec.kind === 'video') {
      media = document.createElement('video');
      media.muted = true;
      media.playsInline = true;
      media.preload = 'auto';
      media.src = spec.src;
    } else {
      media = new Image();
      media.src = spec.src;
    }
    media.className = 'media';
    box.appendChild(media);
    const duoA = document.createElement('div');
    duoA.className = 'duoA';
    const duoB = document.createElement('div');
    duoB.className = 'duoB';
    box.appendChild(duoA);
    box.appendChild(duoB);
    const duoShade = document.createElement('div');
    duoShade.className = 'duoShade';
    box.appendChild(duoShade);
    const edge = document.createElement('div');
    edge.className = 'edge';
    box.appendChild(edge);
    return {spec, box, media, edge};
  });

  // 细白线
  const lineBar = el('div', 'linebar', lineBox);
  lineBar.style.top = CARD_CY + 'px';

  // 大字
  const typeWrap = el('div', 'typewrap', typeLayer);
  const echoTop = el('div', 'echo', typeWrap);
  const headline = el('div', 'headline', typeWrap);
  const echoBot = el('div', 'echo', typeWrap);
  echoTop.textContent = TYPE.word;
  headline.textContent = TYPE.word;
  echoBot.textContent = TYPE.word;
  echoTop.style.top = (CARD.y - 352) + 'px';
  echoBot.style.top = (CARD.y + CARD.h - 232) + 'px';
  headline.style.top = (CARD.y + CARD.h * 0.355) + 'px';

  // 装饰
  const decos = [];
  Object.keys(DECO).forEach(shot => {
    DECO[shot].forEach(spec => {
      const n = el('div', 'deco ' + spec.k, decoLayer);
      n.style.left = spec.x + 'px';
      n.style.top = spec.y + 'px';
      if (spec.k === 'line') {
        n.style.width = spec.s + 'px';
        n.style.height = '3px';
      } else if (spec.k === 'tri') {
        n.style.fontSize = spec.s + 'px';
      } else {
        n.style.width = spec.s + 'px';
        n.style.height = spec.s + 'px';
      }
      if (spec.r) n.style.transform = `rotate(${spec.r}deg)`;
      if (spec.color) n.style.setProperty('--c', spec.color);
      decos.push({spec, node: n});
    });
  });

  // 圆形徽标
  const badge = el('div', 'badge', badgeLayer);
  const badgeInner = el('div', 'badgeinner', badge);
  BADGE_LINES.forEach((text, i) => {
    const l = el('div', 'bl' + (i + 1), badgeInner);
    l.textContent = text;
  });
  const badgeSmall = el('div', 'bsmall', badgeInner);
  badgeSmall.textContent = BADGE_SMALL;

  // 闪白层
  const flashClip = el('div', 'flashclip', flashLayer);
  const flashBlock = el('div', 'flashblock', flashClip);
  const flashX = el('div', 'flashx', flashClip);
  flashX.innerHTML = '<span class="xb1"></span><span class="xb2"></span>';

  // ---------- 每帧 ----------

  function cardAt(t) {
    let hit = null;
    for (const c of cards) {
      const s = c.spec;
      if (t + 1e-6 >= s.a && t - 1e-6 < s.b) { hit = c; break; }
    }
    return hit;
  }

  function flashAt(t) {
    for (const f of FLASHES) if (t + 1e-6 >= f.t0 && t - 1e-6 < f.t1) return f;
    return null;
  }

  function drawCard(t) {
    const hit = cardAt(t);
    for (const c of cards) {
      const on = c === hit;
      c.box.style.display = on ? 'block' : 'none';
      if (!on) continue;
      const s = c.spec;
      const p = seg(t, s.a, s.b);
      const zoom = s.zoom[0] + (s.zoom[1] - s.zoom[0]) * ease.smooth(p);
      const tx = s.tx[0] + (s.tx[1] - s.tx[0]) * p;
      c.media.style.transform = `translateX(${tx}px) scale(${zoom})`;
      c.edge.style.opacity = s.inset ? 1 : 0;
    }
    return hit;
  }

  function drawLine(t) {
    const s = lineState(t);
    lineBar.style.width = (W * s.w) + 'px';
    lineBar.style.left = ((W - W * s.w) / 2) + 'px';
    lineBar.style.opacity = s.op;
  }

  function drawType(t) {
    const on = t + 1e-6 >= TYPE.in0 && t - 1e-6 < TYPE.out1;
    typeWrap.style.display = on ? 'block' : 'none';
    if (!on) return;
    const appear = ease.out(seg(t, TYPE.in0, TYPE.in1));
    const sweep = ease.inOut(seg(t, TYPE.sweep0, TYPE.sweep1));
    const fade = 1 - ease.in(seg(t, TYPE.out0, TYPE.out1));
    headline.style.clipPath = `inset(0 ${(1 - sweep) * 100}% 0 0)`;
    headline.style.opacity = fade;
    headline.style.transform = `translateY(${(1 - appear) * 26}px)`;
    const echoOp = 0.34 * appear * fade;
    echoTop.style.opacity = echoOp;
    echoBot.style.opacity = echoOp;
    echoTop.style.transform = `scale(${0.985 + 0.015 * appear})`;
    echoBot.style.transform = `scale(${0.985 + 0.015 * appear})`;
  }

  function drawDeco(t) {
    for (const {spec, node} of decos) {
      const on = t + 1e-6 >= spec.a && t - 1e-6 < spec.b;
      if (!on) { node.style.opacity = 0; continue; }
      const p = ease.outBack(seg(t, spec.a, spec.a + DECO_IN));
      node.style.opacity = clamp(p, 0, 1);
      const r = spec.r || 0;
      node.style.transform = `rotate(${r}deg) scale(${0.55 + 0.45 * p})`;
    }
  }

  function drawBadge(t) {
    const on = t + 1e-6 >= BADGE.in0 && t - 1e-6 < BADGE.b;
    badgeLayer.style.display = on ? 'block' : 'none';
    if (!on) {
      const pre = t + 1e-6 >= BADGE.a && t < BADGE.in0;
      if (pre) {
        const p = ease.outBack(seg(t, BADGE.a, BADGE.in0));
        badgeLayer.style.display = 'block';
        badge.style.opacity = clamp(p, 0, 1);
        badge.style.transform = `translate(-50%,-50%) rotate(${(1 - p) * -14}deg) scale(${0.55 + 0.45 * p})`;
        return;
      }
      return;
    }
    const p = ease.smooth(seg(t, BADGE.in0, BADGE.b));
    const z = BADGE.zoom[0] + (BADGE.zoom[1] - BADGE.zoom[0]) * p;
    badge.style.opacity = 1;
    badge.style.transform = `translate(-50%,-50%) scale(${z})`;
  }

  function drawFlash(t) {
    const f = flashAt(t);
    if (!f) {
      flashLayer.style.opacity = 0;
      flashLayer.style.display = 'none';
      return;
    }
    flashLayer.style.display = 'block';
    flashLayer.style.opacity = 1;
    const p = seg(t, f.t0, f.t1);
    if (f.kind === 'cover') {
      const s = 0.30 + 1.02 * ease.out(p);
      flashBlock.style.opacity = 1;
      flashBlock.style.transform = `translate(-50%,-50%) rotate(${(1 - ease.out(p)) * (f.dir === 'right' ? 4 : -3)}deg) scale(${s}, ${s})`;
      const x = (f.xglyph || 1.0);
      flashX.style.opacity = clamp(p * 2.2, 0, 1);
      flashX.style.transform = `translate(-50%,-50%) rotate(${(0.5 - p) * 45}deg) scale(${(0.25 + 1.1 * ease.out(p)) * x})`;
    } else if (f.kind === 'reveal') {
      const s = 1.24 + 0.22 * ease.in(p);
      flashBlock.style.opacity = 1 - ease.in(seg(t, f.t0 + (f.t1 - f.t0) * 0.15, f.t1));
      flashBlock.style.transform = `translate(-50%,-50%) scale(${s}, ${s})`;
      flashBlock.style.top = (CARD.h / 2) + 'px';
      flashX.style.opacity = 1 - ease.in(seg(t, f.t0, f.t0 + (f.t1 - f.t0) * 0.75));
      flashX.style.transform = `translate(-50%,-50%) rotate(${-p * 30}deg) scale(${1.3 - 1.05 * ease.out(p)})`;
    } else { // band：白场收成一条细白带落到中线
      const squash = ease.inOut(seg(t, f.t0, f.t0 + (f.t1 - f.t0) * 0.42));
      const hh = 1 - 0.986 * squash;
      flashBlock.style.transform = `translate(-50%,-50%) scale(1.24, ${1.24 * hh})`;
      flashBlock.style.top = `${CARD.h / 2}px`;
      const fade = ease.in(seg(t, f.t0 + (f.t1 - f.t0) * 0.34, f.t1));
      flashBlock.style.opacity = 1 - fade;
      flashX.style.opacity = 0;
    }
    if (f.kind !== 'band') flashBlock.style.top = (CARD.h / 2) + 'px';
  }

  async function renderAt(local) {
    const t = F.start + local;          // 页面局部秒 → 成片绝对秒
    const hit = drawCard(t);
    if (hit && hit.spec.kind === 'video') {
      await VKMedia.seekVideo(hit.media, Math.max(0, t - hit.spec.vt), {fps: FPS});
    }
    drawLine(t);
    drawType(t);
    drawDeco(t);
    drawBadge(t);
    drawFlash(t);
  }

  window.DEMO = {width: W, height: H, fps: FPS, duration: F.dur};
  window.renderAt = renderAt;

  (async () => {
    await document.fonts.ready;
    for (const c of cards) {
      if (c.spec.kind === 'video') await VKMedia.readyVideo(c.media);
      else await c.media.decode().catch(() => new Promise(res => {
        if (c.media.complete) res(); else c.media.onload = () => res();
      }));
    }
    await renderAt(0);
    window.__ready = true;
  })().catch(error => { window.__error = String(error); });
})();
