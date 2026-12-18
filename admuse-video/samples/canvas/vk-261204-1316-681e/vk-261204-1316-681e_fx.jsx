import React from 'react';
import {useCurrentFrame, interpolate, spring, staticFile} from 'vk-fx';

// 科普表情包带货：HookCard 钩子卡、MemeCard 表情包卡、InfoCard 图解/商品卡。
// 复制为 <job>_fx.jsx，画布用 tsx='<job>_fx::<Export>'。
// 显式定位、按字宽换行；内容留在 210..1020，避开常驻字幕和 AI 标识。

const W = 720;
const H = 1280;
const FONT = '"Noto Sans CJK SC", "Source Han Sans SC", "Noto Sans SC", "PingFang SC", sans-serif';

// 常驻层占位（按 720×1280 实测）：顶部留白 118-152；
// 字幕走规范默认 bottom=400 → 约 880 收底（不再贴 1080）；AI 标识通栏 → 约 1200 起。
const SAFE = {top: 210, bottom: 1020, left: 48, right: 672};
const SAFE_W = SAFE.right - SAFE.left;      // 624
const SAFE_H = SAFE.bottom - SAFE.top;      // 810
const TOP_BAND = 176;                        // 浅底卡上沿深色带（承托标题白字）
const BOT_BAND = 1076;                       // 浅底卡下沿深色带（承托字幕/AI 标识）
const MEME_BOTTOM = 760;                     // 表情包卡内容下界：字幕带从约 760 起，卡片压下去会互相遮挡

const fadeWin = (f, len, fin = 5, fout = 5) =>
  interpolate(f, [0, fin, Math.max(fin + 1, len - fout), len], [0, 1, 1, 0], {
    extrapolateLeft: 'clamp', extrapolateRight: 'clamp',
  });

// ── 字宽量算：CJK/全角 = 1em，其余（半角字母数字标点）= 0.56em ──────────
const isWide = (ch) => /[\u2E80-\u9FFF\uFF00-\uFFEF\u3000-\u303F]/.test(ch);
const textEm = (s) => [...String(s)].reduce((a, ch) => a + (isWide(ch) ? 1 : 0.56), 0);

// 给定可用宽，求最大可用字号（夹在 [minFs, maxFs]）
// 0.94 = 左右留白系数：字体实际步进比 1em 略宽（含描边/字距），贴着 624 算必顶边
const fitFs = (s, maxW, maxFs, minFs) => {
  const em = Math.max(1, textEm(s));
  return Math.max(minFs, Math.min(maxFs, Math.floor((maxW * 0.94) / em)));
};

// 按宽度硬折行（中文任意断行；宽度算不透的极少数字符按行末兜底）
const wrapTo = (s, fs, maxW) => {
  const rows = [];
  let cur = '';
  for (const ch of [...String(s)]) {
    const next = cur + ch;
    if (cur && textEm(next) * fs > maxW) { rows.push(cur); cur = ch; } else { cur = next; }
  }
  if (cur) rows.push(cur);
  return rows.length ? rows : [''];
};

// 一组逻辑行 → {rows, fs, h}，逐行定字号 + 必要时折行
const layoutLines = (lines, maxFs, minFs, maxW = SAFE_W) =>
  (Array.isArray(lines) ? lines : [lines])
    .map((ln) => String(ln ?? ''))
    .filter((ln) => ln.length > 0)
    .map((ln) => {
      const fs = fitFs(ln, maxW, maxFs, minFs);
      const rows = textEm(ln) * fs > maxW * 0.94 ? wrapTo(ln, fs, maxW * 0.94) : [ln];
      return {rows, fs, h: rows.length * fs * 1.18};
    });

const bandStyle = (top, height, color) => ({
  position: 'absolute', left: 0, top, width: W, height, backgroundColor: color,
});

// ── 纸质底（全片统一的纸感）：暖米色 + 横线 + 纸纤维斜纹 + 纸面明暗（不画页边线、不画圆角）
const PAPER_BG = '#F7EEDB';
const INK = '#2A2118';
const BROWN = '#8A6A45';
const MARK_Y = 'rgba(255,224,90,0.62)';
const MARK_P = 'rgba(255,186,205,0.62)';
// 标题宋体：与笔记卡的宋体同族（思源宋体 Bold），用来做“标题字”
const SERIF = "'VKSerif', 'Source Han Serif SC', 'Songti SC', serif";
const serifFace = (
  <style>{`@font-face{font-family:'VKSerif';src:url('${staticFile('fonts/SourceHanSerifSC-Bold.otf')}');font-weight:400 900;font-display:block}`}</style>
);
const paperBg = (rules = true, subDim = true) => (
  <>
    <div style={{position: 'absolute', left: 0, top: 0, width: W, height: H,
                 backgroundColor: PAPER_BG}}/>
    {rules ? (
      <div style={{position: 'absolute', left: 0, top: 0, width: W, height: H, opacity: 0.9,
                   backgroundImage: 'repeating-linear-gradient(180deg, rgba(150,172,205,0.34) 0 2px, rgba(0,0,0,0) 2px 56px)'}}/>
    ) : null}
    <div style={{position: 'absolute', left: 0, top: 0, width: W, height: H, opacity: 0.55,
                 backgroundImage: 'repeating-linear-gradient(58deg, rgba(160,140,110,0.05) 0 1px, rgba(0,0,0,0) 1px 7px), repeating-linear-gradient(-32deg, rgba(160,140,110,0.04) 0 1px, rgba(0,0,0,0) 1px 9px)'}}/>
    <div style={{position: 'absolute', left: 0, top: 0, width: W, height: H,
                 background: 'radial-gradient(125% 82% at 50% 42%, rgba(255,255,255,0.34), rgba(176,154,120,0.24) 80%)'}}/>
    {/* 不再铺字幕带压深：纸卡/表情包/笔记页上会变成一道莫名其妙的渐变阴影 */}
  </>
);

// ── HookCard：深底大字钩子卡（内容在安全区内垂直居中，绝不撞字幕/标识）──────
// data: {lines: ['为什么', '补钙越补膝盖越疼？'], kicker: '科普 · 一分钟', bg, color, accent, maxFs}
export function HookCard({e}) {
  const f = useCurrentFrame();
  const len = Math.max(1, e.end - e.start);
  const o = fadeWin(f, len, 4, 6);
  const bg = e.bg || '#0E1B3D';
  const color = e.color || '#FFFFFF';
  const accent = e.accent || '#FFC53D';
  const kicker = e.kicker ? String(e.kicker) : '';
  const items = layoutLines(e.lines, e.maxFs || 92, 44);
  const gap = 26;
  const kickerH = kicker ? 64 : 0;
  const bodyH = items.reduce((s, it) => s + it.h, 0) + gap * Math.max(0, items.length - 1);
  const totalH = kickerH + bodyH;
  const top = Math.round(SAFE.top + Math.max(0, (SAFE_H - totalH) / 2));
  let cur = top + kickerH;

  return (
    <div style={{position: 'absolute', left: 0, top: 0, width: W, height: H,
                 backgroundColor: bg, opacity: o, overflow: 'hidden'}}>
      <div style={{position: 'absolute', left: 0, top: 0, width: W, height: H,
                   background: 'radial-gradient(120% 78% at 50% 40%, rgba(255,255,255,0.10), rgba(0,0,0,0.30) 72%)'}}/>
      {kicker ? (
        <div style={{
          position: 'absolute', left: SAFE.left, top, width: SAFE_W, height: 40,
          lineHeight: '40px', textAlign: 'center', fontFamily: FONT, fontWeight: 700,
          fontSize: 28, letterSpacing: 6, color: accent, opacity: 0.85,
        }}>{kicker}</div>
      ) : null}
      {items.map((it, i) => {
        const s = spring({frame: f - i * 8, fps: 24, config: {damping: 13, stiffness: 170, mass: 0.7}});
        const isLast = i === items.length - 1;
        const blockTop = cur;
        cur += it.h + gap;
        return (
          <div key={i} style={{position: 'absolute', left: SAFE.left, top: blockTop,
                               width: SAFE_W, height: it.h}}>
            {it.rows.map((row, r) => (
              <div key={r} style={{
                position: 'absolute', left: 0, top: r * it.fs * 1.18, width: SAFE_W,
                height: it.fs * 1.18, lineHeight: `${it.fs * 1.18}px`,
                textAlign: 'center', fontFamily: FONT, fontWeight: 900, fontSize: it.fs,
                color: isLast ? accent : color,
                textShadow: '0 6px 0 rgba(0,0,0,0.30)',
                WebkitTextStroke: '2px rgba(0,0,0,0.22)',
                transform: `scale(${0.86 + 0.14 * s}) translateY(${(1 - s) * 26}px)`,
                transformOrigin: '50% 50%',
                opacity: Math.min(1, Math.max(0, s * 1.4)),
              }}>{row}</div>
            ))}
          </div>
        );
      })}
      <div style={{
        position: 'absolute', left: W / 2 - 62, top: Math.min(SAFE.bottom - 10, top + totalH + 26),
        width: 124, height: 6, borderRadius: 3, backgroundColor: accent, opacity: 0.9,
      }}/>
    </div>
  );
}

// ── MemeCard：底卡 + 表情包方图 + 底部大字（默认不歪，整组居中）────────
// data: {img: 'img:MEME01', caption: '膝盖：我先退休了', color: '#FFC53D', imgH: 520, tilt: 0,
//        bg: '#000', paper: 0（纸底：米色横线纸+页边线+纸面明暗+胶带）, light: 0（浅底→深墨字）,
//        mark: 0（1=给字幕铺一道荧光笔条，只有单行字幕时生效）}
export function MemeCard({e}) {
  const f = useCurrentFrame();
  const len = Math.max(1, e.end - e.start);
  const fout = Math.max(0, Math.round(e.fadeOut ?? 4));   // 0=硬切（卡片正好卡在切镜点上时用，避免淡出闪出底片）
  const fin = Math.max(0, Math.round(e.fadeIn ?? 3));     // 0=直接铺满（上一张卡硬切过来时用）
  const o = Math.max(0, Math.min(
    fin > 0 ? Math.min(1, f / fin) : 1,
    fout > 0 ? Math.min(1, (len - 1 - f) / fout) : 1,
  ));
  const hardCut = !!e.hardCut;   // 1=不做入场动画（弹入/上浮），直接硬切铺满
  const pop = hardCut ? 1 : spring({frame: f, fps: 24, config: {damping: 12, stiffness: 170, mass: 0.6}});
  const tilt = Math.max(-6, Math.min(6, e.tilt ?? 0));   // 默认正放，明确要斜才给 tilt
  const color = e.color || '#FFC53D';
  const bg = e.bg || '#000';
  const paper = !!e.paper;      // 纸底版：横线纸+页边线，替代纯黑底
  const light = !!e.light;      // 浅底版：字幕改深墨色（白字在纸上不可读）
  const capInk = light ? '#2A2118' : '#fff';
  const zoom = Math.max(1, Math.min(1.6, e.zoom ?? 1));   // 贴纸留白多 → 图内放大裁掉边距
  // 贴纸裁切：crop='x0,y0,x1,y1'（0-1 比例）按内容外框裁，生成图自带的米色底就不会留在纸上
  const cr = String(e.crop || '').split(',').map((v) => Number(v));
  const hasCrop = cr.length === 4 && cr.every((v) => Number.isFinite(v));
  const cw = hasCrop ? Math.min(1, Math.max(0.05, cr[2] - cr[0])) : 1;
  const chh = hasCrop ? Math.min(1, Math.max(0.05, cr[3] - cr[1])) : 1;
  const cap = String(e.caption || '');
  const capFs = cap ? fitFs(cap, SAFE_W - 12, 68, 40) : 0;   // -12：给描边留边
  const capW = (SAFE_W - 12) * 0.94;
  const capRows = cap ? (textEm(cap) * capFs > capW ? wrapTo(cap, capFs, capW) : [cap]) : [];
  const mark = !!e.mark && capRows.length === 1;   // 荧光笔条：单行字幕才铺（多行宽度算不准）
  const markW = Math.min(SAFE_W, Math.round(textEm(capRows[0] || '') * capFs * 1.02) + 34);
  const capH = capRows.length * capFs * 1.26;
  const gapImgCap = 44;
  // 表情包卡只占 SAFE.top..MEME_BOTTOM：下方 760-880 是字幕带，压到那里必然和字幕互相遮挡
  const avH = Math.max(320, MEME_BOTTOM - SAFE.top - gapImgCap - (cap ? capH : 0));
  const imgH = Math.min(e.imgH || 520, 540, avH);
  const imgW = Math.min(SAFE_W, Math.round(imgH * (cw / chh)));
  const total = imgH + (cap ? gapImgCap + capH : 0);
  const top = Math.round(SAFE.top + Math.max(0, (MEME_BOTTOM - SAFE.top - total) / 2));
  const capTop = top + imgH + gapImgCap;

  return (
    <div style={{position: 'absolute', left: 0, top: 0, width: W, height: H,
                 backgroundColor: bg, opacity: o, overflow: 'hidden'}}>
      {paper ? paperBg(true, false) : null}
      {/* 表情包本体：不套容器——无底色、无描边、无圆角、无投影，图像按自身宽高比摆上去 */}
      <div style={{
        position: 'absolute', left: (W - imgW) / 2, top, width: imgW, height: imgH, overflow: 'hidden',
        transform: `rotate(${tilt}deg) scale(${0.82 + 0.18 * pop})`,
        opacity: Math.min(1, pop * 1.6),
      }}>
        {e.img ? (
          <img src={e.img} style={{
            position: 'absolute',
            left: hasCrop ? `${(-cr[0] / cw) * 100}%` : '0%',
            top: hasCrop ? `${(-cr[1] / chh) * 100}%` : '0%',
            width: `${100 / cw}%`, height: `${100 / chh}%`,
            objectFit: 'fill',
            // 生成图那层米色底比纸面亮一档：压一点亮度让它贴到纸色上（裁切没裁掉的部分也看不出边界）
            filter: 'brightness(0.95)',
            transform: `scale(${zoom})`, transformOrigin: '50% 50%'}}/>
        ) : null}
      </div>
      {paper ? (
        /* 胶带：把贴纸贴在笔记纸上的一句话就出来了 */
        <div style={{
          position: 'absolute', left: W / 2 - 62, top: Math.max(0, top - 26), width: 124, height: 32,
          backgroundColor: 'rgba(255,245,196,0.86)', transform: 'rotate(-2.5deg)',
          opacity: pop,
        }}/>
      ) : null}
      {cap ? (
        <div style={{position: 'absolute', left: SAFE.left, top: capTop, width: SAFE_W, height: capH,
                     opacity: pop, transform: `translateY(${(1 - pop) * 26}px)`}}>
          {mark ? (
            <div style={{
              position: 'absolute', left: Math.round((SAFE_W - markW) / 2), top: capH * 0.42,
              width: markW, height: Math.round(capFs * 0.62), borderRadius: 4,
              backgroundColor: 'rgba(255,224,90,0.60)', transform: 'rotate(-0.8deg)',
              transformOrigin: '0% 50%', clipPath: 'polygon(0 12%, 100% 0, 99% 88%, 1% 100%)',
            }}/>
          ) : null}
          {capRows.map((row, r) => (
            <div key={r} style={{
              position: 'absolute', left: 0, top: r * capFs * 1.26, width: SAFE_W,
              height: capFs * 1.26, lineHeight: `${capFs * 1.26}px`, textAlign: 'center',
              fontFamily: FONT, fontWeight: 900, fontSize: capFs, color: capInk,
              ...(light
                ? {WebkitTextStroke: '0', textShadow: '0 2px 0 rgba(255,255,255,0.60)'}
                : {WebkitTextStroke: `3px ${color}`, paintOrder: 'stroke fill',
                   textShadow: '0 6px 18px rgba(0,0,0,0.55)'}),
            }}>{row}</div>
          ))}
        </div>
      ) : null}
    </div>
  );
}

// ── InfoCard：图解卡 / 商品卡（flow 布局：标题→图→注脚，图框封顶不出血）──────
// data: {img: 'img:ILL2', title: '软骨：骨头中间的减震垫', sub: '磨薄了，骨头磨骨头',
//        bg, dark, imgH, titleFs, frame}
export function InfoCard({e}) {
  const f = useCurrentFrame();
  const len = Math.max(1, e.end - e.start);
  const o = fadeWin(f, len, 4, 5);
  const rise = spring({frame: f, fps: 24, config: {damping: 14, stiffness: 130, mass: 0.8}});
  const dark = !!e.dark;
  const paper = !!e.paper;                 // 纸底版：米色横线纸 + 纸纤维，替代纯色底
  const bg = e.bg || (paper ? PAPER_BG : (dark ? '#101826' : '#F5F2EC'));
  const band = dark ? '#0B1220' : '#0E1B3D';
  const fg = paper ? INK : (dark ? '#FFFFFF' : '#1B2430');
  const accent = e.accent || (paper ? '#B2452F' : (dark ? '#FFC53D' : '#0E1B3D'));
  const frame = !paper && (e.frame ?? !dark);   // 浅底卡默认加深色上下带：保证字幕/AI 标识可读
  const paste = !!e.paste;                 // 贴图样式：白边相纸 + 阴影 + 微斜 + 胶带
  const bare = !!e.bare;                   // 裸图：不套相纸、不加投影，按原图比例直接摆

  const title = String(e.title || '');
  const sub = String(e.sub || '');
  const titleFs = title ? fitFs(title, SAFE_W, e.titleFs || 60, 40) : 0;
  const serifTitle = !!e.titleSerif;   // 标题用宋体标题字（比默认黑体更有“标题感”）
  const titleRows = title ? (textEm(title) * titleFs > SAFE_W * 0.94 ? wrapTo(title, titleFs, SAFE_W * 0.94) : [title]) : [];
  const titleH = titleRows.length * titleFs * 1.22;
  const subFs = sub ? fitFs(sub, SAFE_W, 46, 32) : 0;
  const subRows = sub ? (textEm(sub) * subFs > SAFE_W * 0.94 ? wrapTo(sub, subFs, SAFE_W * 0.94) : [sub]) : [];
  const subH = subRows.length * subFs * 1.3;

  const gTitle = title ? 34 : 0;
  const gSub = sub ? 32 : 0;
  // 图片框：宽 ≤ SAFE_W，高 = 剩余空间，绝不超出画幅也绝不压标题/注脚
  const room = SAFE_H - titleH - subH - gTitle - gSub;
  const imgH = Math.max(200, Math.min(e.imgH || 640, room, 700));
  const imgW = Math.min(SAFE_W, Number(e.imgW) || 620);
  const fit = e.fit === 'cover' ? 'cover' : 'contain';   // cover：把实拍图两侧的白边裁掉，贴合商品本体
  const total = titleH + gTitle + imgH + gSub + subH;
  // topOffset 给了就按顶对齐摆（给花字/备注留出下方空带），不给则按安全区垂直居中
  const topOffset = e.topOffset === undefined ? null : Number(e.topOffset);
  const top = topOffset === null || !Number.isFinite(topOffset)
    ? Math.round(SAFE.top + Math.max(0, (SAFE_H - total) / 2))
    : Math.round(SAFE.top + topOffset);
  const imgTop = top + titleH + gTitle;
  const subTop = imgTop + imgH + gSub;

  return (
    <div style={{position: 'absolute', left: 0, top: 0, width: W, height: H,
                 backgroundColor: bg, opacity: o, overflow: 'hidden'}}>
      {serifTitle ? serifFace : null}
      {paper ? paperBg(true) : null}
      {frame ? (
        <>
          <div style={bandStyle(0, TOP_BAND, band)}/>
          <div style={{...bandStyle(TOP_BAND, 5, accent), opacity: 0.9}}/>
          <div style={{...bandStyle(BOT_BAND, 5, accent), opacity: 0.9}}/>
          <div style={bandStyle(BOT_BAND + 5, H - BOT_BAND - 5, band)}/>
        </>
      ) : null}
      {title ? (
        <div style={{position: 'absolute', left: SAFE.left, top, width: SAFE_W, height: titleH,
                     transform: `translateY(${(1 - rise) * -22}px)`,
                     opacity: Math.min(1, Math.max(0, rise * 1.4))}}>
          {titleRows.map((row, r) => (
            <div key={r} style={{
              position: 'absolute', left: 0, top: r * titleFs * 1.22, width: SAFE_W,
              height: titleFs * 1.22, lineHeight: `${titleFs * 1.22}px`, textAlign: 'center',
              fontFamily: serifTitle ? SERIF : FONT, fontWeight: 900, fontSize: titleFs, color: fg,
            }}>{row}</div>
          ))}
        </div>
      ) : null}
      <div style={{
        position: 'absolute', left: (W - imgW) / 2, top: imgTop, width: imgW, height: imgH,
        transform: `scale(${0.88 + 0.12 * rise}) rotate(${paste && !bare ? -1.2 : 0}deg)`,
        transformOrigin: '50% 50%',
        opacity: Math.min(1, Math.max(0, rise * 1.3)),
        ...(paste && !bare ? {backgroundColor: '#FFFCF3', padding: 12, boxSizing: 'border-box',
                              boxShadow: '0 10px 28px rgba(120,98,66,0.28)'} : {}),
      }}>
        {e.img ? <img src={e.img} style={{width: '100%', height: '100%', objectFit: fit,
                                         // 商品实拍是白底 JPG：正片叠底后白底融进纸面，只剩商品本身
                                         filter: bare ? 'sepia(0.3) saturate(1.05) brightness(0.97)' : 'none'}}/> : null}
        {paste && !bare ? (
          <div style={{position: 'absolute', left: imgW / 2 - 56, top: -17, width: 112, height: 28,
                       backgroundColor: 'rgba(255,245,196,0.88)', transform: 'rotate(-2.5deg)'}}/>
        ) : null}
      </div>
      {sub ? (
        <div style={{position: 'absolute', left: SAFE.left, top: subTop, width: SAFE_W, height: subH,
                     opacity: interpolate(f, [8, 14], [0, 1], {extrapolateLeft: 'clamp', extrapolateRight: 'clamp'})}}>
          {subRows.map((row, r) => (
            <div key={r} style={{
              position: 'absolute', left: 0, top: r * subFs * 1.3, width: SAFE_W,
              height: subFs * 1.3, lineHeight: `${subFs * 1.3}px`, textAlign: 'center',
              fontFamily: FONT, fontWeight: 800, fontSize: subFs, color: accent,
            }}>{row}</div>
          ))}
        </div>
      ) : null}
    </div>
  );
}

// ── MedNote：用药笔记（纸页叠放版）────────────────────────────────────
// 版式：最底一块牛皮纸底卡，上面压暖黄插页、再压一张白色正文纸，三层微微错位；
//       商品图做成白框小照，用回形针别在纸角；正文用空心圆点 + 细下划线，数字用黄荧光条压。
// data: {img: 'img:BOX', title: '本单标题', kicker: '标题上方小字（可选）',
//        caption: '图注（可选）', note: '旁注1|旁注2|旁注3', cells: ['2700mg|每瓶', '45mg|一片', '1片|一天'], fadeOut}
// 节拍：beats={'c1': word(...), 'c2': ..., 'c3': ...} 让三格数字各自对上口播说出点（缺省按 1 秒错峰）。
// 版式口径：标题用黑体（titleSerif=false）；纸不加投影；内容留在 210..1020，避开字幕带与 AI 标识。
export function MedNote({e}) {
  const f = useCurrentFrame();
  const len = Math.max(1, e.end - e.start);
  const fout = Math.max(0, Math.round(e.fadeOut ?? 4));
  const o = fout > 0 ? fadeWin(f, len, 4, fout) : Math.min(1, f / 4);

  const title = String(e.title || '');
  const kicker = String(e.kicker || '');
  const caption = String(e.caption || '');
  const notes = String(e.note || '').split('|').map((v) => v.trim()).filter(Boolean).slice(0, 3);
  const cells = (Array.isArray(e.cells) ? e.cells : []).slice(0, 3).map((c) => {
    const [v, l] = String(c).split('|');
    return {v: (v || '').trim(), l: (l || '').trim()};
  });
  const cellAt = [e.c1, e.c2, e.c3].map((v, i) => (typeof v === 'number' ? v : 14 + i * 24));   // 窗内相对帧

  const YEL = '#F8E5B6';          // 米黄插页（比荧光笔黄淡一档，只做层次不抢眼）
  const CARD = '#E7D6B4';         // 牛皮纸底卡
  const SHEET = '#FFFDF4';        // 正文纸
  const SHEET_L = 46, SHEET_T = 150, SHEET_W = 628, SHEET_H = 864;
  const IN_L = SHEET_L + 38, IN_R = SHEET_L + SHEET_W - 36;
  const IN_W = IN_R - IN_L;

  // 三层纸依次压上来（每层晚 3 帧入场）
  const layerIn = (delay) => Math.max(0, Math.min(1, (f - delay) / 6));

  const TITLE_TOP = 286;
  const titleFs = fitFs(title, IN_W - 40, 54, 42);
  const titleEmW = textEm(title) * titleFs;
  const TITLE_H = titleFs * 1.2;
  const RULE_Y = Math.round(TITLE_TOP + TITLE_H + 34);

  const PHOTO = {left: 424, top: RULE_Y + 24, w: 226, h: 286};
  const NOTE_TOP = RULE_Y + 40;
  const CELL_RULE = 862;
  const CELL_W = Math.round(IN_W / 3);

  const pBase = layerIn(0), pYel = layerIn(2), pShe = layerIn(4);
  const pPhoto = Math.max(0, Math.min(1, (f - 8) / 8));
  const pClip = Math.max(0, Math.min(1, (f - 12) / 8));

  return (
    <div style={{position: 'absolute', left: 0, top: 0, width: W, height: H, opacity: o, overflow: 'hidden'}}>
      {serifFace}
      {paperBg(false)}

      {/* ① 最底：牛皮纸底卡（只露一圈边） */}
      <div style={{position: 'absolute', left: SHEET_L - 26, top: SHEET_T - 24,
                   width: SHEET_W + 52, height: SHEET_H + 46,
                   backgroundColor: CARD, transform: `rotate(-1.8deg) translateY(${(1 - pBase) * 26}px)`,
                   opacity: pBase * 0.96}}/>
      {/* ② 暖黄插页：比正文纸大一圈，右侧与下侧露出黄边 */}
      <div style={{position: 'absolute', left: SHEET_L - 14, top: SHEET_T - 12,
                   width: SHEET_W + 30, height: SHEET_H + 26,
                   backgroundColor: YEL, transform: `rotate(1.1deg) translateY(${(1 - pYel) * 20}px)`,
                   opacity: pYel}}/>
      {/* ③ 正文纸：横线纸，微微歪一点 */}
      <div style={{position: 'absolute', left: SHEET_L, top: SHEET_T, width: SHEET_W, height: SHEET_H,
                   backgroundColor: SHEET, border: '1px solid rgba(42,33,24,0.10)',
                   transform: `rotate(-0.35deg) translateY(${(1 - pShe) * 16}px)`, opacity: pShe,
                   overflow: 'hidden'}}>
        <div style={{position: 'absolute', left: 0, top: 0, width: '100%', height: '100%',
                     backgroundImage: 'repeating-linear-gradient(180deg, rgba(150,172,205,0.28) 0 1px, rgba(0,0,0,0) 1px 54px)'}}/>
      </div>

      {/* 活页打孔：左侧四个圆孔，孔里露出下面那层米黄插页 */}
      {[116, 186, 255, 325, 395, 465, 535, 604].map((x, i) => (
        <div key={i} style={{position: 'absolute', left: x - 9, top: SHEET_T + 34, width: 18, height: 18,
                             borderRadius: '50%', backgroundColor: '#F1DDAF', opacity: pShe,
                             border: '1px solid rgba(42,33,24,0.16)',
                             boxShadow: 'inset 0 2px 3px rgba(42,33,24,0.34), inset 0 -1px 1px rgba(255,255,255,0.65), 0 1px 0 rgba(255,255,255,0.7)'}}/>
      ))}

      {/* 页眉小字 + 页眉细线 */}
      <div style={{position: 'absolute', left: IN_L, top: TITLE_TOP - 50, width: IN_W, height: 30,
                   lineHeight: '30px', fontFamily: FONT, fontWeight: 700, fontSize: 24, letterSpacing: 4,
                   color: BROWN, opacity: pShe}}>{kicker}</div>
      {/* 标题：黑体 + 底下压一道荧光笔条 */}
      <div style={{position: 'absolute', left: IN_L, top: TITLE_TOP, width: IN_W, height: TITLE_H,
                   opacity: pShe}}>
        <div style={{position: 'absolute', left: Math.round((IN_W - titleEmW) / 2 - 10), top: TITLE_H * 0.42,
                     width: Math.round(titleEmW + 22), height: Math.round(titleFs * 0.56),
                     backgroundColor: 'rgba(255,224,90,0.66)', transform: 'rotate(-0.7deg)',
                     clipPath: 'polygon(0 16%, 4% 4%, 22% 9%, 46% 2%, 74% 8%, 92% 0%, 100% 22%, 97% 62%, 100% 92%, 78% 100%, 52% 94%, 26% 100%, 6% 90%, 2% 58%)'}}/>
        <div style={{position: 'absolute', left: 0, top: 0, width: IN_W, height: TITLE_H,
                     lineHeight: `${TITLE_H}px`, textAlign: 'center', fontFamily: FONT, fontWeight: 900,
                     fontSize: titleFs, color: INK, whiteSpace: 'nowrap'}}>{title}</div>
      </div>
      <div style={{position: 'absolute', left: IN_L, top: RULE_Y, width: IN_W, height: 2,
                   backgroundColor: 'rgba(42,33,24,0.45)', opacity: pShe}}/>

      {/* 商品小照：白框 + 回形针别在纸角 */}
      <div style={{position: 'absolute', left: PHOTO.left, top: PHOTO.top, width: PHOTO.w, height: PHOTO.h,
                   backgroundColor: '#FFFFFF', border: '1px solid rgba(42,33,24,0.12)',
                   padding: 9, boxSizing: 'border-box',
                   transform: `rotate(5.5deg) scale(${0.92 + 0.08 * pPhoto}) translateY(${(1 - pPhoto) * -14}px)`,
                   opacity: pPhoto}}>
        <div style={{position: 'absolute', left: 9, top: 9, width: PHOTO.w - 20, height: PHOTO.h - 40,
                     overflow: 'hidden', backgroundColor: '#F4EFE6'}}>
          {e.img ? <img src={e.img} style={{width: '100%', height: '100%', objectFit: 'cover'}}/> : null}
        </div>
        {caption ? (
          <div style={{position: 'absolute', left: 10, top: PHOTO.h - 27, width: PHOTO.w - 20, height: 20,
                       lineHeight: '20px', textAlign: 'center', fontFamily: FONT, fontWeight: 700,
                       fontSize: 17, color: BROWN}}>{caption}</div>
        ) : null}
      </div>
      {/* 回形针：金属丝两层，扣在照片上沿 */}
      <div style={{position: 'absolute', left: PHOTO.left + 92, top: PHOTO.top - 36,
                   width: 34, height: 84,
                   transform: `rotate(9deg) translateY(${(1 - pClip) * -18}px)`, opacity: pClip}}>
        <svg width="34" height="84" viewBox="0 0 30 74" fill="none">
          <defs>
            <linearGradient id="clipMetal" x1="0" y1="0" x2="1" y2="1">
              <stop offset="0%" stopColor="#F2F3F5"/>
              <stop offset="45%" stopColor="#B9BEC6"/>
              <stop offset="100%" stopColor="#8C929B"/>
            </linearGradient>
          </defs>
          <path d="M15 6 C9.5 6 7 10 7 14 L7 54 C7 62 10.5 67 15 67 C19.5 67 23 62 23 54 L23 22 C23 17 20.5 14 17.5 14 C14.5 14 12.5 17 12.5 22 L12.5 50"
                stroke="rgba(30,26,20,0.30)" strokeWidth="5.6" strokeLinecap="round"/>
          <path d="M15 6 C9.5 6 7 10 7 14 L7 54 C7 62 10.5 67 15 67 C19.5 67 23 62 23 54 L23 22 C23 17 20.5 14 17.5 14 C14.5 14 12.5 17 12.5 22 L12.5 50"
                stroke="url(#clipMetal)" strokeWidth="3.6" strokeLinecap="round"/>
        </svg>
      </div>

      {/* 左侧旁注：空心圆点 + 细下划线 */}
      {notes.map((line, i) => {
        const k = interpolate(f, [12 + i * 5, 20 + i * 5], [0, 1], {extrapolateLeft: 'clamp', extrapolateRight: 'clamp'});
        const fs = Math.min(33, Math.floor((IN_W - 250) / Math.max(1, textEm(line))));
        const w = Math.round(textEm(line) * fs);
        return (
          <div key={i} style={{position: 'absolute', left: IN_L, top: NOTE_TOP + i * 88, width: IN_W - 250,
                               height: 48, opacity: k, transform: `translateX(${(1 - k) * 10}px)`}}>
            <div style={{position: 'absolute', left: 2, top: 15, width: 16, height: 16, borderRadius: '50%',
                         border: '2.5px solid #C9A24E', boxSizing: 'border-box'}}/>
            <div style={{position: 'absolute', left: 32, top: 0, width: w + 20, height: 48,
                         lineHeight: '48px', fontFamily: FONT, fontWeight: 800, fontSize: fs,
                         color: i === 0 ? INK : '#4A3B2A', whiteSpace: 'nowrap'}}>{line}</div>
            <div style={{position: 'absolute', left: 32, top: 44, width: w + 6, height: 2,
                         backgroundColor: 'rgba(96,126,170,0.36)'}}/>
          </div>
        );
      })}

      {/* 底部三格：规格 / 用量（第一格数字压黄条强调） */}
      <div style={{position: 'absolute', left: IN_L, top: CELL_RULE, width: IN_W, height: 1.5,
                   backgroundColor: 'rgba(42,33,24,0.28)', opacity: pShe}}/>
      {[1, 2].map((i) => (
        <div key={i} style={{position: 'absolute', left: IN_L + CELL_W * i, top: CELL_RULE + 10,
                             width: 1.5, height: 92, backgroundColor: 'rgba(42,33,24,0.16)'}}/>
      ))}
      {cells.map((c, i) => {
        const p = Math.max(0, Math.min(1, (f - cellAt[i]) / 6));
        const numFs = Math.max(28, Math.min(44, Math.floor((CELL_W - 24) / Math.max(1, textEm(c.v)))));
        const mkW = Math.round(textEm(c.v) * numFs * 1.06);
        return (
          <div key={i} style={{position: 'absolute', left: IN_L + CELL_W * i, top: CELL_RULE + 14,
                               width: CELL_W, height: 100, opacity: p,
                               transform: `translateY(${(1 - p) * 10}px)`}}>
            <div style={{position: 'absolute', left: Math.round((CELL_W - mkW) / 2), top: 6 + Math.round(numFs * 0.34),
                         width: Math.round(mkW * p), height: Math.round(numFs * 0.52),
                         backgroundColor: 'rgba(255,224,90,0.62)', transform: 'rotate(-0.8deg)'}}/>
            <div style={{position: 'absolute', left: 0, top: 2, width: CELL_W, height: 52,
                         lineHeight: '52px', textAlign: 'center', fontFamily: FONT,
                         fontWeight: 900, fontSize: numFs, color: INK}}>{c.v}</div>
            <div style={{position: 'absolute', left: 0, top: 62, width: CELL_W, height: 28,
                         lineHeight: '28px', textAlign: 'center', fontFamily: FONT,
                         fontWeight: 700, fontSize: 24, letterSpacing: 2, color: BROWN}}>{c.l}</div>
          </div>
        );
      })}

    </div>
  );
}

// ── BoxNote：收口商品页（叠纸版）──────────────────────────────────────
// 跟 MedNote 同一套叠纸语法（底下牛皮纸 + 中间纤维纸 + 上面正文纸，微微错位），
// 但纸张肌理换成点阵纸，避免和「用药笔记」撞；商品图放大后裸摆，标题压荧光笔条。
// data: {img: 'img:BOX', title: '本单标题', note: '说明行1|说明行2', imgW, imgH, fadeOut}
// 版式：全部内容收在字幕带（≈y785）之上，字幕落在纸的下半截空白里，不压说明行。
export function BoxNote({e}) {
  const f = useCurrentFrame();
  const len = Math.max(1, e.end - e.start);
  const fout = Math.max(0, Math.round(e.fadeOut ?? 5));
  const o = fout > 0 ? fadeWin(f, len, 4, fout) : Math.min(1, f / 4);

  const title = String(e.title || '');
  const notes = String(e.note || '').split('|').map((v) => v.trim()).filter(Boolean).slice(0, 2);

  const CARD = '#E3D2B0';         // 牛皮纸底卡
  const FIBER = '#F1E3C4';        // 中间纤维纸
  const SHEET = '#FFFDF6';        // 正文点阵纸
  const SHEET_L = 46, SHEET_T = 130, SHEET_W = 628, SHEET_H = 848;
  const IN_L = SHEET_L + 38, IN_R = SHEET_L + SHEET_W - 36;
  const IN_W = IN_R - IN_L;

  const layerIn = (delay) => Math.max(0, Math.min(1, (f - delay) / 6));
  const pBase = layerIn(0), pYel = layerIn(2), pShe = layerIn(4);
  const pImg = Math.max(0, Math.min(1, (f - 8) / 9));

  const TITLE_TOP = 232;
  const titleFs = fitFs(title, IN_W - 40, 56, 44);
  const titleEmW = textEm(title) * titleFs;
  const TITLE_H = titleFs * 1.2;

  const SUB_TOP = 785;            // 字幕带上沿（bottom 440 / 字号 36）：内容不越过这条线
  const imgTop = Math.round(TITLE_TOP + TITLE_H + 40);
  const NOTE_H = notes.length ? 22 + notes.length * 52 : 0;
  const imgH = Math.min(Number(e.imgH) || 315, SUB_TOP - imgTop - NOTE_H);
  const imgW = Math.round(imgH * ((Number(e.imgW) || 257) / (Number(e.imgH) || 315)));
  const noteTop = imgTop + imgH + 22;

  return (
    <div style={{position: 'absolute', left: 0, top: 0, width: W, height: H, opacity: o, overflow: 'hidden'}}>
      {paperBg(false)}

      {/* ① 牛皮纸底卡 */}
      <div style={{position: 'absolute', left: SHEET_L - 26, top: SHEET_T - 24,
                   width: SHEET_W + 52, height: SHEET_H + 46, backgroundColor: CARD,
                   backgroundImage: 'repeating-linear-gradient(58deg, rgba(150,126,92,0.10) 0 1px, rgba(0,0,0,0) 1px 9px), repeating-linear-gradient(-32deg, rgba(150,126,92,0.08) 0 1px, rgba(0,0,0,0) 1px 13px)',
                   transform: `rotate(-1.7deg) translateY(${(1 - pBase) * 26}px)`, opacity: pBase * 0.97}}/>
      {/* ② 中间纤维纸：右侧与下侧露出边 */}
      <div style={{position: 'absolute', left: SHEET_L - 13, top: SHEET_T - 12,
                   width: SHEET_W + 28, height: SHEET_H + 24, backgroundColor: FIBER,
                   backgroundImage: 'repeating-linear-gradient(90deg, rgba(160,140,110,0.07) 0 1px, rgba(0,0,0,0) 1px 7px)',
                   transform: `rotate(1.2deg) translateY(${(1 - pYel) * 20}px)`, opacity: pYel}}/>
      {/* ③ 正文点阵纸 */}
      <div style={{position: 'absolute', left: SHEET_L, top: SHEET_T, width: SHEET_W, height: SHEET_H,
                   backgroundColor: SHEET, border: '1px solid rgba(42,33,24,0.10)',
                   backgroundImage: 'radial-gradient(rgba(122,108,86,0.20) 1.3px, rgba(0,0,0,0) 1.4px)',
                   backgroundSize: '26px 26px',
                   transform: `rotate(-0.4deg) translateY(${(1 - pShe) * 16}px)`, opacity: pShe,
                   overflow: 'hidden'}}/>

      {/* 活页打孔：左侧四个圆孔，孔里露出下面那层纤维纸 */}
      {[116, 186, 255, 325, 395, 465, 535, 604].map((x, i) => (
        <div key={i} style={{position: 'absolute', left: x - 9, top: SHEET_T + 34, width: 18, height: 18,
                             borderRadius: '50%', backgroundColor: '#E6D3AD', opacity: pShe,
                             border: '1px solid rgba(42,33,24,0.16)',
                             boxShadow: 'inset 0 2px 3px rgba(42,33,24,0.34), inset 0 -1px 1px rgba(255,255,255,0.65), 0 1px 0 rgba(255,255,255,0.7)'}}/>
      ))}

      {/* 标题：黑体 + 荧光笔条 */}
      <div style={{position: 'absolute', left: IN_L, top: TITLE_TOP, width: IN_W, height: TITLE_H, opacity: pShe}}>
        <div style={{position: 'absolute', left: Math.round((IN_W - titleEmW) / 2 - 10), top: TITLE_H * 0.42,
                     width: Math.round(titleEmW + 22), height: Math.round(titleFs * 0.56),
                     backgroundColor: 'rgba(255,224,90,0.66)', transform: 'rotate(-0.7deg)',
                     clipPath: 'polygon(0 16%, 4% 4%, 22% 9%, 46% 2%, 74% 8%, 92% 0%, 100% 22%, 97% 62%, 100% 92%, 78% 100%, 52% 94%, 26% 100%, 6% 90%, 2% 58%)'}}/>
        <div style={{position: 'absolute', left: 0, top: 0, width: IN_W, height: TITLE_H,
                     lineHeight: `${TITLE_H}px`, textAlign: 'center', fontFamily: FONT, fontWeight: 900,
                     fontSize: titleFs, color: INK, whiteSpace: 'nowrap'}}>{title}</div>
      </div>

      {/* 商品图：放大裸摆（白底实拍正片叠底融进纸面） */}
      <div style={{position: 'absolute', left: Math.round((W - imgW) / 2), top: imgTop, width: imgW, height: imgH,
                   transform: `scale(${0.9 + 0.1 * pImg}) rotate(-1.1deg)`, transformOrigin: '50% 50%',
                   opacity: pImg, overflow: 'hidden'}}>
        {e.img ? <img src={e.img} style={{width: '100%', height: '100%', objectFit: 'cover',
                                          objectPosition: '43% 52%',
                                          transform: 'scale(1.22)', transformOrigin: '43% 52%',
                                          filter: 'sepia(0.42) saturate(1.02) brightness(1.02) contrast(1.02)',
                                          mixBlendMode: 'multiply'}}/> : null}
      </div>

      {/* 纸面下半的说明行：空心圆点 + 细下划线 */}
      {notes.map((line, i) => {
        const k = interpolate(f, [14 + i * 6, 22 + i * 6], [0, 1], {extrapolateLeft: 'clamp', extrapolateRight: 'clamp'});
        const fs = i === 0 ? Math.min(32, Math.floor(IN_W / Math.max(1, textEm(line)))) : 26;
        const w = Math.round(textEm(line) * fs);
        return (
          <div key={i} style={{position: 'absolute', left: IN_L, top: noteTop + i * 52, width: IN_W,
                               height: 48, opacity: k * pShe, transform: `translateX(${(1 - k) * 10}px)`}}>
            <div style={{position: 'absolute', left: 2, top: 12, width: 15, height: 15, borderRadius: '50%',
                         border: `2.5px solid ${i === 0 ? '#C9A24E' : 'rgba(138,106,69,0.55)'}`, boxSizing: 'border-box'}}/>
            <div style={{position: 'absolute', left: 32, top: 0, width: w + 20, height: 44,
                         lineHeight: '44px', fontFamily: FONT, fontWeight: i === 0 ? 800 : 700, fontSize: fs,
                         letterSpacing: i === 0 ? 0 : 1, color: i === 0 ? INK : BROWN, whiteSpace: 'nowrap'}}>{line}</div>
            {i === 0 ? (
              <div style={{position: 'absolute', left: 32, top: 40, width: w + 6, height: 2,
                           backgroundColor: 'rgba(96,126,170,0.36)'}}/>
            ) : null}
          </div>
        );
      })}
    </div>
  );
}


export const SCHEMAS = {
  HookCard: {
    lines: ['list', true, '大字行数组，逐行砸入（自动定字号 + 折行，内容锁安全区 210-1020）'],
    kicker: ['str', false, '标题上方小字标签（如「科普 · 一分钟」），不给则无'],
    bg: ['str', false, '底色 hex，默认 #0E1B3D'],
    color: ['str', false, '普通行字色，默认白'],
    accent: ['str', false, '末行强调色 + 分隔条，默认 #FFC53D'],
    maxFs: ['int', false, '最大字号，默认 92'],
  },
  MemeCard: {
    img: ['str', true, '表情包图（img:图名 vault 引用）'],
    caption: ['str', true, '底部大字（jsx 渲染，图上无字，自动折行）'],
    color: ['str', false, '描边色，默认 #FFC53D'],
    imgH: ['int', false, '方图显示高 px，默认 520（上限 540）'],
    tilt: ['float', false, '倾角（度），默认 0 = 正放；需要俏皮才给，限 ±6'],
    bg: ['str', false, '底色 hex，默认 #000'],
    paper: ['bool', false, '纸底：米色横线纸+页边线+纸面明暗+胶带，替代纯黑底'],
    light: ['bool', false, '浅底模式：字幕改深墨色（纸底必须开，白字在纸上不可读）'],
    mark: ['bool', false, '字幕底下铺一道荧光笔条（仅单行字幕生效）'],
    zoom: ['float', false, '图内缩放，默认 1；贴纸留白多时给 1.25~1.35 把主角放大'],
    crop: ['str', false, '按内容外框裁切「x0,y0,x1,y1」（0-1），把生成图自带的米色底裁掉'],
    fadeOut: ['int', false, '收尾淡出帧数，默认 4；卡片正好卡在切镜点上时给 0（硬切，别闪底片）'],
    fadeIn: ['int', false, '入场淡入帧数，默认 3；接着上一张卡硬切过来时给 0'],
    hardCut: ['bool', false, '入场不做弹入/上浮动画，直接铺满（上一张卡硬切过来时用）'],
  },
  MedNote: {
    img: ['str', true, '商品图（img:图名）'],
    title: ['str', true, '页首大标题（本单自己写，≤10 字）'],
    titleSerif: ['bool', false, '标题用宋体标题字（false=黑体）'],
    kicker: ['str', false, '标题上方小字（不给=不显示；写就写本单品牌/栏目）'],
    caption: ['str', false, '商品图下方小字说明（自动折行）'],
    note: ['str', false, '右侧旁注，多条用 | 分隔（最多 3 条）'],
    cells: ['list', false, '底部三格强调：「值|标签」，最多 3 条，如 2700mg|每瓶；出现时机用 beats c1/c2/c3 的 word() 对位口播'],
    fadeOut: ['int', false, '收尾淡出帧数，默认 4；正好卡在切镜点上给 0'],
  },
  BoxNote: {
    img: ['str', true, '商品图（img:图名）'],
    title: ['str', true, '标题（压荧光笔条）'],
    note: ['str', false, '商品图下的说明行，用 | 分隔，最多 2 条'],
    imgW: ['int', false, '商品图宽高比里的宽（默认 257；按 imgW:imgH 的比例摆）'],
    imgH: ['int', false, '商品图高 px（默认 315；超过字幕带以上的空间会自动收）'],
    fadeOut: ['int', false, '收尾淡出帧数，默认 5'],
  },
  InfoCard: {
    img: ['str', true, '无字插图/商品图（img:图名）'],
    title: ['str', true, '顶部标题（自动定字号，最多折两行）'],
    sub: ['str', false, '底部注脚（延迟入场）'],
    bg: ['str', false, '底色，默认 #F5F2EC'],
    dark: ['bool', false, '深色模式'],
    imgH: ['int', false, '图片框高度上限，默认 640（按剩余空间自动收缩，宽上限 620）'],
    titleFs: ['int', false, '标题最大字号，默认 60'],
    titleSerif: ['bool', false, '标题用宋体标题字（false=黑体）'],
    topOffset: ['int', false, '给了就顶对齐（值=距安全区顶的偏移），不给=垂直居中'],
    frame: ['bool', false, '浅底卡上下加深色带（承托字幕/AI 标识），默认浅底=开'],
    paper: ['bool', false, '纸底：米色横线纸+纸纤维，自动取消上下深色带'],
    paste: ['bool', false, '贴图样式：插图变白边相纸 + 阴影 + 微斜 + 胶带'],
    bare: ['bool', false, '裸图：不套相纸、不加投影（paste 开着也按裸图摆）'],
    imgW: ['int', false, '图片框宽（默认 620 或安全区宽）'],
    fit: ['str', false, '图片贴合方式：contain（默认）/ cover（裁掉实拍图白边）'],
  },
};

export const META = {HookCard: {full: true}, MemeCard: {full: true}, InfoCard: {full: true}, MedNote: {full: true}, BoxNote: {full: true}};
