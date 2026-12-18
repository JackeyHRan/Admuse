// c210 旅行字效片 · 五页共用渲染器（每页各自一份副本，源码随页登记）
// 所有画面都是 t 的纯函数：不使用墙钟、rAF，也不在帧间累加状态。
(() => {
  const VK = window.VKAnim;
  const {seg, ease, lerp, clamp, keys} = VK;
  const G = '#E9A81C', G2 = '#C98B12', CREAM = '#F6EFDB', INK = '#17100A';
  const W = 1920, H = 1080;
  const IMG = {
    COAST: '../../assets/img/PLATE_COAST.png',
    LAGOON: '../../assets/img/PLATE_LAGOON.png',
    DUNES: '../../assets/img/PLATE_DUNES.png',
    TRAVELER: '../../assets/img/PLATE_TRAVELER.png',
  };
  const TINT = 'sepia(.60) saturate(2.5) hue-rotate(-10deg) brightness(.80) contrast(1.06)';
  const TINT_SOFT = 'sepia(.28) saturate(1.7) brightness(.92) contrast(1.04)';

  const stage = document.createElement('div');
  stage.className = 'stage';
  document.body.appendChild(stage);
  const mk = (cls) => { const d = document.createElement('div'); d.className = cls; stage.appendChild(d); return d; };
  const set = (el, o) => { for (const k in o) el.style[k] = o[k]; };
  const photo = (src, filter) => {
    const d = mk('photo');
    d.style.backgroundImage = `url(${src})`;
    if (filter) d.style.filter = filter;
    return d;
  };
  const field = (color) => { const d = mk('field'); d.style.background = color; d.style.opacity = '0'; return d; };
  // 巨字走 SVG text + pattern 填充（background-clip:text 在无头浏览器里不生效）
  const NS = 'http://www.w3.org/2000/svg';
  let svgRoot = null, patPhoto = null, patPhotoImg = null, patStripe = null;
  function svgReady() {
    if (svgRoot) return;
    svgRoot = document.createElementNS(NS, 'svg');
    svgRoot.setAttribute('viewBox', `0 0 ${W} ${H}`);
    svgRoot.setAttribute('width', W);
    svgRoot.setAttribute('height', H);
    svgRoot.style.cssText = 'position:absolute;inset:0;overflow:visible;pointer-events:none';
    const defs = document.createElementNS(NS, 'defs');
    patPhoto = document.createElementNS(NS, 'pattern');
    patPhoto.setAttribute('id', 'pat-photo');
    patPhoto.setAttribute('patternUnits', 'userSpaceOnUse');
    patPhoto.setAttribute('x', 0);
    patPhoto.setAttribute('y', 0);
    patPhoto.setAttribute('width', W);
    patPhoto.setAttribute('height', H);
    patPhotoImg = document.createElementNS(NS, 'image');
    patPhotoImg.setAttribute('x', 0);
    patPhotoImg.setAttribute('y', 0);
    patPhotoImg.setAttribute('width', W);
    patPhotoImg.setAttribute('height', H);
    patPhotoImg.setAttribute('preserveAspectRatio', 'xMidYMid slice');
    patPhoto.appendChild(patPhotoImg);
    patStripe = document.createElementNS(NS, 'pattern');
    patStripe.setAttribute('id', 'pat-stripe');
    patStripe.setAttribute('patternUnits', 'userSpaceOnUse');
    patStripe.setAttribute('patternTransform', 'rotate(45)');
    patStripe.setAttribute('width', 62);
    patStripe.setAttribute('height', 62);
    const sr = document.createElementNS(NS, 'rect');
    sr.setAttribute('x', 0);
    sr.setAttribute('y', 0);
    sr.setAttribute('width', 2000);
    sr.setAttribute('height', 30);
    sr.setAttribute('fill', G);
    patStripe.appendChild(sr);
    defs.appendChild(patPhoto);
    defs.appendChild(patStripe);
    svgRoot.appendChild(defs);
    stage.appendChild(svgRoot);
  }
  const slab = (text) => {
    svgReady();
    const el = document.createElementNS(NS, 'text');
    el.setAttribute('font-family', 'SerifSC');
    el.setAttribute('font-weight', '700');
    el.setAttribute('xml:space', 'preserve');
    el.textContent = text;
    el.style.opacity = '0';
    svgRoot.appendChild(el);
    return el;
  };
  const stand = (text) => { const d = mk('stand'); d.textContent = text; d.style.opacity = '0'; return d; };
  const stripes = () => {
    const d = mk('stripes');
    d.style.backgroundImage = `repeating-linear-gradient(45deg, ${G} 0 30px, transparent 30px 46px)`;
    d.style.opacity = '0';
    return d;
  };
  const vignette = () => {
    const d = mk('vin');
    d.style.background = 'radial-gradient(ellipse at 50% 46%, transparent 42%, rgba(10,6,2,.55) 100%)';
    return d;
  };

  // 巨字：位置 + 字号 + 填充态。x/y 为画面像素，scale 围绕左下角中心缩放。
  function place(el, o) {
    const size = o.size, x = o.x || 0, y = o.y || 0;
    const mode0 = o.mode || 'solid', sc0 = o.scale == null ? 1 : o.scale;
    if (el.tagName === 'text') {
      el.setAttribute('font-size', size);
      el.setAttribute('letter-spacing', '0.01em');
      el.setAttribute('transform', `translate(${x},${y + size * 0.90}) scale(${sc0})`);
      el.style.opacity = o.opacity == null ? 1 : o.opacity;
      el.setAttribute('stroke', 'none');
      el.setAttribute('stroke-width', 0);
      if (mode0 === 'solid') el.setAttribute('fill', G);
      if (mode0 === 'cream') el.setAttribute('fill', CREAM);
      if (mode0 === 'outline') {
        el.setAttribute('fill', 'none');
        el.setAttribute('stroke', G);
        el.setAttribute('stroke-width', 15);
      }
      if (mode0 === 'stripe') {
        el.setAttribute('fill', 'url(#pat-stripe)');
        patStripe.setAttribute('patternTransform', 'rotate(45)');
      }
      if (mode0 === 'photo') {
        patPhotoImg.setAttribute('href', o.plate);
        el.setAttribute('fill', 'url(#pat-photo)');
      }
      return;
    }
    set(el, {
      fontSize: size + 'px',
      left: '0px',
      top: y + 'px',
      transform: `translate(${x}px, 0) scale(${o.scale == null ? 1 : o.scale})`,
      transformOrigin: `0px ${size * 0.43}px`,
      opacity: o.opacity == null ? 1 : o.opacity,
    });
    const mode = o.mode || 'solid';
    el.style.backgroundImage = 'none';
    el.style.webkitBackgroundClip = '';
    el.style.backgroundClip = '';
    el.style.backgroundPosition = '0px 0px';
    el.style.webkitTextStroke = '0px transparent';
    if (mode === 'solid') { el.style.color = G; el.style.textShadow = 'none'; }
    if (mode === 'outline') { el.style.color = 'transparent'; el.style.webkitTextStroke = '9px ' + G; el.style.textShadow = 'none'; }
    if (mode === 'cream') { el.style.color = CREAM; el.style.textShadow = '0 6px 24px rgba(0,0,0,.28)'; }
    if (mode === 'stripe') {
      el.style.color = 'transparent';
      el.style.textShadow = 'none';
      el.style.backgroundImage = `repeating-linear-gradient(45deg, ${G} 0 28px, transparent 28px 42px)`;
      el.style.webkitBackgroundClip = 'text';
      el.style.backgroundClip = 'text';
      el.style.backgroundPosition = `${o.scroll || 0}px 0px`;
    }
    if (mode === 'photo') {
      el.style.color = 'transparent';
      el.style.textShadow = 'none';
      el.style.backgroundImage = `url(${o.plate})`;
      el.style.webkitBackgroundClip = 'text';
      el.style.backgroundClip = 'text';
      el.style.backgroundSize = `${W}px ${H}px`;
      el.style.backgroundPosition = `${-x}px ${-y}px`;
    }
  }

  // 奶白细字行（原片那种撑开字距的粗体小字）
  function placeLine(el, o) {
    set(el, {
      fontSize: (o.size || 58) + 'px',
      fontWeight: 700,
      webkitTextStroke: '1.2px ' + (o.color || CREAM),
      left: (o.left || 0) + 'px',
      top: (o.top || 0) + 'px',
      letterSpacing: (o.track == null ? 0.20 : o.track) + 'em',
      opacity: o.opacity == null ? 1 : o.opacity,
      transform: `translateY(${o.dy || 0}px)`,
      color: o.color || CREAM,
      textShadow: o.shadow === false ? 'none' : '0 4px 18px rgba(0,0,0,.45)',
    });
  }

  // 斜条纹扫屏：p 0→1 时整块从左侧扫到右侧
  function sweep(el, p) {
    set(el, {opacity: 1, transform: `translateX(${lerp(-1.55, 1.55, p) * 100}%)`});
  }

  const PAGES = {};

  // ===================== C01 · 0.000–2.083s（S01–S04） =====================
  PAGES.C01 = () => {
    const base = photo(IMG.COAST);
    const tint = photo(IMG.COAST, TINT);
    const band = stripes();
    const A = slab('去旅行');
    const B = slab('出发');
    const line = stand('说走就走 · 趁现在');
    const brk = mk('field');
    set(brk, {background: 'transparent', border: '3px solid ' + G, opacity: 0,
      left: '78px', top: '432px', width: '840px', height: '112px'});
    vignette();

    const axPos = keys([[0.167, 1150], [0.292, 520], [0.560, 20], [1.180, -1250], [1.420, -2600]]);
    const axScale = keys([[0.167, 0.60], [0.292, 1.0]]);
    const axMode = (t) => (t < 0.62 ? 'solid' : t < 1.02 ? 'solid' : t < 1.20 ? 'stripe' : 'outline');
    const bxPos = keys([[1.790, 1150], [2.000, 260], [2.083, -120]]);

    return (t) => {
      const drift = lerp(1.075, 1.020, ease.smooth(seg(t, 0, 2.083)));
      set(base, {transform: `scale(${drift})`});
      set(tint, {transform: `scale(${drift})`, opacity: keys([
        [0, 0], [1.02, 0], [1.10, 0.80], [1.52, 0.80], [1.74, 0.20], [1.94, 0.70], [2.083, 0.45]])(t)});

      // 巨字 A：0.167 顶入 → 1.42 出画
      const showA = t >= 0.167 && t <= 1.42;
      if (showA) {
        const x = axPos(t);
        place(A, {size: 1080, x, y: 0, scale: axScale(t), mode: axMode(t), scroll: -x * 0.6});
      } else { A.style.opacity = 0; }

      // 巨字 B：1.79 从右侧入，2.083 仍被画幅裁着
      if (t >= 1.79) place(B, {size: 1080, x: bxPos(t), y: 0, mode: 'outline'});
      else B.style.opacity = 0;

      // 字行：0.42 淡入
      const pin = ease.out(seg(t, 0.420, 0.560));
      placeLine(line, {left: 78, top: 452, size: 66, opacity: pin, dy: lerp(26, 0, pin)});
      set(brk, {opacity: keys([[0.58, 0], [0.70, 1], [1.62, 1], [1.74, 0]])(t)});

      // 斜条纹扫屏：0.95 → 1.18
      if (t >= 0.95 && t <= 1.19) sweep(band, ease.inOut(seg(t, 0.95, 1.18)));
      else band.style.opacity = 0;
    };
  };

  // ===================== C02 · 2.083–5.000s（S05–S09） =====================
  PAGES.C02 = () => {
    const base = photo(IMG.COAST);
    const tint = photo(IMG.COAST, TINT_SOFT);
    const gold = field(G);
    const band = stripes();
    const A = slab('就现在');
    const B = slab('就现');
    const C = slab('现在');
    const line = stand('说走就走');
    const panel = field(CREAM);
    vignette();

    const axPos = keys([[0, 700], [0.10, 420], [0.52, 60], [1.20, -180], [1.90, -760]]);
    const axScale = keys([[0, 0.45], [0.30, 1.0]]);
    const axMode = (u) => (u < 0.72 ? 'solid' : u < 0.94 ? 'stripe' : 'outline');
    const bxPos = keys([[2.337, 240], [2.507, -520]]);
    const cxPos = keys([[2.797, 300], [2.917, -180]]);

    return (t0) => {
      const t = t0;
      const drift = lerp(1.06, 1.02, ease.smooth(seg(t, 0, 2.917)));
      set(base, {transform: `scale(${drift})`});
      set(tint, {transform: `scale(${drift})`, opacity: keys([
        [0, 0.30], [0.90, 0.72], [1.50, 0.72], [2.00, 0.18], [2.34, 0.30]])(t)});

      set(gold, {opacity: keys([[2.34, 0], [2.40, 1], [2.507, 1], [2.52, 0], [2.86, 0], [2.90, 1]])(t)});

      if (t >= 0.20 && t <= 1.95) {
        place(A, {size: 1150, x: axPos(t), y: 80, scale: axScale(t), mode: axMode(t), scroll: -axPos(t) * 0.55});
      } else A.style.opacity = 0;

      if (t >= 2.337 && t <= 2.517) {
        place(B, {size: 1000, x: bxPos(t), y: 120, mode: 'photo', plate: IMG.COAST});
      } else B.style.opacity = 0;

      if (t >= 2.797) place(C, {size: 1150, x: cxPos(t), y: 80, mode: 'outline'});
      else C.style.opacity = 0;

      // 字行：0.90 淡入（S05 段），到 S06 段收起，S07 再出现一次
      const pin = ease.out(seg(t, 0.90, 1.02));
      const pin2 = ease.out(seg(t, 2.507, 2.60));
      const vis = t < 2.34 ? pin : (t < 2.517 ? 0 : pin2);
      placeLine(line, {left: 620, top: 470, size: 60, opacity: vis, dy: lerp(20, 0, Math.max(pin, pin2))});

      // 斜条纹：0.52–0.87 扫屏；2.63–2.80 压过照片
      if (t >= 0.52 && t <= 0.88) sweep(band, ease.inOut(seg(t, 0.52, 0.87)));
      else if (t >= 2.63 && t <= 2.80) sweep(band, ease.inOut(seg(t, 2.63, 2.80)));
      else band.style.opacity = 0;

      // 奶白块从右缘推入（S09 尾）
      const pp = ease.inOut(seg(t, 2.855, 2.917));
      set(panel, {opacity: pp > 0 ? 1 : 0, left: lerp(1920, 0, pp) + 'px', top: '0px',
        width: '1920px', height: '1080px'});
    };
  };

  // ===================== C03 · 5.000–8.083s（S10–S12） =====================
  PAGES.C03 = () => {
    const base = photo(IMG.LAGOON);
    const gold = field(G);
    const cream = field(CREAM);
    const band = stripes();
    const panelA = slab('出发');
    const hl = mk('field');
    set(hl, {background: G, opacity: 0, height: '104px', top: '0px', left: '0px', width: '0px'});
    const big = slab('目的');
    const l1 = stand('出发');
    const l2 = stand('去看海');
    const l3 = stand('也看沙');
    const l4 = stand('目的地');
    vignette();

    const bxPos = keys([[2.760, 760], [3.083, 150]]);

    return (t) => {
      // 底：黄底盖住照片（0.76 之前、2.70 之后）
      set(gold, {opacity: keys([[0, 1], [0.930, 1], [0.960, 0], [2.50, 0], [2.70, 1]])(t)});
      set(cream, {opacity: keys([[2.50, 0], [2.66, 1], [2.70, 0]])(t)});

      const rise = ease.smooth(seg(t, 0.76, 0.95));
      set(base, {transform: `translateY(${lerp(1080, 0, rise)}px) scale(${lerp(1.03, 1.10, seg(t, 0.95, 3.083))})`});

      // 条纹巨字面板 0.59–0.76
      if (t >= 0.59 && t <= 0.775) {
        const px = keys([[0.59, 520], [0.76, -900]])(t);
        place(panelA, {size: 1080, x: px, y: 0, mode: 'stripe', scroll: -px * 0.7});
      } else panelA.style.opacity = 0;

      // 三行文案：0.05 / 0.19 / 0.34 逐行出现，照片上来后整体上移
      const shift = lerp(0, -60, ease.smooth(seg(t, 0.95, 1.10)));
      const baseLeft = t >= 0.95 ? 560 : 700;
      const rows = [[l1, 0.05, 300], [l2, 0.19, 424], [l3, 0.34, 548]];
      const gout = 1 - ease.smooth(seg(t, 2.46, 2.66));
      for (const [el, at, top] of rows) {
        const p = ease.out(seg(t, at, at + 0.07)) * gout;
        placeLine(el, {left: baseLeft, top: top + shift, size: 96, track: 0.10, dy: lerp(26, 0, p), opacity: p});
      }
      // 高亮条从第三行左侧扫开（2.00–2.25）
      const hp = ease.inOut(seg(t, 2.00, 2.25));
      set(hl, {opacity: t >= 2.00 && t <= 2.45 ? 1 : 0, left: '536px', top: (486 + shift) + 'px',
        width: (hp * 720) + 'px'});

      // S12：照片填充巨字 + 一行白字
      if (t >= 2.760) place(big, {size: 1000, x: bxPos(t), y: 40, mode: 'photo', plate: IMG.LAGOON});
      else big.style.opacity = 0;
      const pin = ease.out(seg(t, 2.80, 2.92));
      placeLine(l4, {left: 380, top: 860, size: 78, track: 0.16, opacity: pin, dy: lerp(18, 0, pin)});
    };
  };

  // ===================== C04 · 8.083–12.458s（S13–S14） =====================
  PAGES.C04 = () => {
    const gold = field(G);
    const dunes = photo(IMG.DUNES, 'sepia(.34) saturate(1.30) brightness(.62) contrast(1.06)');
    const walker = photo(IMG.TRAVELER, TINT_SOFT);
    const band = stripes();
    const big = slab('目的地');
    const line = stand('目的地');
    const dark = stripes();
    set(dark, {backgroundImage: `repeating-linear-gradient(45deg, ${INK} 0 34px, transparent 34px 52px)`});
    vignette();


    return (t0) => {
      const t = t0;
      set(gold, {opacity: keys([[0, 1], [0.02, 0]])(t)});

      // 沙丘照片从下缘顶入（0.52–0.87），之后缓推
      const dunesOn = t < 2.117;
      set(dunes, {transform: `scale(${lerp(1.00, 1.10, ease.smooth(seg(t, 0, 2.117)))})`,
        opacity: dunesOn ? 1 : 0});

      // 人物背影：2.117 切进来，缓推；4.10 起被深条纹压住
      const walkerOn = t >= 2.117;
      set(walker, {transform: `scale(${lerp(1.03, 1.14, ease.smooth(seg(t, 2.117, 4.375)))})`,
        opacity: walkerOn ? 1 : 0});

      // 巨字：照片填充 → 实心，左移出画
      const bx = keys([[0.02, 1180], [0.30, 60], [1.50, -620], [1.90, -980]])(t);
      if (t <= 1.90) place(big, {size: 1150, x: bx, y: 70, mode: 'solid'});
      else big.style.opacity = 0;

      // 白字行：0.07 淡入，压在照片上一直留到 2.117
      const pin = ease.out(seg(t, 0.07, 0.20));
      placeLine(line, {left: 470, top: 470, size: 60, opacity: t < 2.117 ? pin : 0, dy: lerp(18, 0, pin)});

      // 斜条纹：0.62–0.87 擦过沙丘
      if (t >= 0.62 && t <= 0.88) sweep(band, ease.inOut(seg(t, 0.62, 0.87)));
      else band.style.opacity = 0;

      // 深条纹：2.117–2.30 从左扫开露出人物；4.10–4.375 重新压满
      if (t >= 2.117 && t <= 2.30) sweep(dark, ease.inOut(seg(t, 2.117, 2.30)));
      else if (t >= 4.10) {
        const p = ease.inOut(seg(t, 4.10, 4.29));
        set(dark, {opacity: lerp(0, 1, p), transform: `translateX(${lerp(0, 0, p)}%)`});
      } else dark.style.opacity = 0;
    };
  };

  // ===================== C05 · 12.458–15.125s（S15–S19） =====================
  PAGES.C05 = () => {
    const base = photo(IMG.LAGOON);
    const band = stripes();
    const cream = field(CREAM);
    const badge = mk('badge');
    badge.innerHTML = '<div class="ring"></div><div class="b1">出发</div><div class="b2">就现在</div>'
      + '<div class="b3">#去看世界</div>';
    const ghost = mk('badge');
    ghost.innerHTML = '<div class="ring"></div><div class="b1">出发</div><div class="b2">就现在</div>'
      + '<div class="b3">#去看世界</div>';
    set(ghost, {background: 'rgba(233,168,28,.16)'});
    ghost.querySelectorAll('.b1,.b2,.b3').forEach((n) => { n.style.color = 'rgba(233,168,28,.35)'; });
    ghost.querySelector('.ring').style.borderColor = 'rgba(233,168,28,.30)';
    vignette();


    return (t0) => {
      const t = t0;
      const push = lerp(1.05, 1.16, ease.smooth(seg(t, 0, 2.667)));
      set(base, {transform: `scale(${push})`});

      // 条纹：0.00–0.22 扫开；0.93–1.22 再压一次
      if (t <= 0.22) {
        set(band, {opacity: 1, transform: `translateX(${lerp(-0.15, 1.6, ease.inOut(seg(t, 0, 0.22))) * 100}%)`});
      } else if (t >= 0.93 && t <= 1.23) {
        sweep(band, ease.inOut(seg(t, 0.93, 1.22)));
      } else band.style.opacity = 0;

      // 徽标：0.04–0.55 放大到整幅；之后定住
      const bp = ease.out(seg(t, 0.04, 0.55));
      const bScale = lerp(0.12, 1.0, bp);
      set(badge, {opacity: t >= 0.02 && t <= 0.60 ? 1 : 0, transform: `scale(${bScale})`,
        zIndex: t >= 0.93 ? 6 : 2});
      set(ghost, {opacity: t >= 0.60 && t <= 0.76 ? 1 : 0, transform: 'scale(1.0)', zIndex: 5});

      // 奶白闪帧 0.60–0.76
      set(cream, {opacity: keys([[0.595, 0], [0.615, 1], [0.735, 1], [0.765, 0]])(t)});

      // 0.76 之后徽标固定，回到画面最上层
      if (t > 0.76) set(badge, {opacity: 1, transform: 'scale(1.0)', zIndex: t >= 0.93 ? 6 : 2});
      if (t > 0.76) ghost.style.opacity = 0;
    };
  };

  const build = PAGES[window.PAGE];
  if (!build) throw new Error('未知页面 ' + window.PAGE);
  const render = build();

  window.renderAt = async (t) => { render(t); };
  (async () => {
    await document.fonts.ready;
    await document.fonts.load('700 200px SerifSC', '去旅行就现在目的地出发去看海也看沙');
    await document.fonts.load('900 40px HeavySC', '就现在去看世界');
    const imgs = [IMG.COAST, IMG.LAGOON, IMG.DUNES, IMG.TRAVELER];
    await Promise.all(imgs.map((src) => new Promise((res) => {
      const im = new Image(); im.onload = res; im.onerror = res; im.src = src;
    })));
    await window.renderAt(0);
    window.__ready = true;
  })().catch((e) => { window.__error = String(e); });
})();
