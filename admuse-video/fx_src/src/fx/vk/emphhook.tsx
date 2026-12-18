// src/fx/vk/emphhook.tsx —— 知识点大字卡（彩描边大字 + 装饰角标）
//
//改名：kind pointcard → emphhook；旧名走 registry.ALIASES 兼容，
// 旧工单/样本 kind='pointcard' 仍可编可渲（双舞台组件表双名同挂本组件）。
//
// 出处：fx/kit KeyPointCardLayer（三层叠加体系第 3 层，J024/J026/J027-4/J028-3 实测；
//       VK-CH1 自 keypoint.js::pointcard 移植，逐式对位）。
// 动效口径：静态（不需要动画，就静态放在那）——卡全窗满尺寸/满不透明度钉住；
//   旧口径 vkSpring 解析解弹入（scale .55→1）+ 尾 4 帧速隐，移除。
// 数据：{text, rows?, color, fill?, strokeW?, fontSize?, top, deco}——rows（+，S2 成分名大字卡）
//   给定时覆盖 text：多行大字同式叠排（字号按最长行 fit，行距 0.3em）。
//+（游艇带货口播两行花字对标沉淀：白「只要不到90岁」/黄「皱纹都可以用它改善」）：
//   fill 填充色（缺省 #FFFFFF 白 = 原口径零漂移；rows 时可逐行 rows=[{v, fill?}] 覆盖该行）
//   + strokeW 描边宽/字号系数（缺省 0.09 原口径，对标 0.13–0.15）
//   + 逐行描边色 rows=[{v, stroke?}]（复核：行1 白字浅玫红描边、行2 黄字黑描边，非同色）
//   + leading 行盒高度 em（复核：对标两行紧挨咬合 ≈0.95；缺省 1.45 = lineHeight 1.15+margin 0.3em 原口径）
//   + flat 平面设计（复核：对标无投影——去 textShadow 双影+deco drop-shadow；缺省 false 原口径）。
//出厂默认翻转：上款对标样式转正为缺省（出厂花字）——
//   行1 白填充 #FFFFFF + 浅玫红描边 #F0507A；行2+ 黄填充 #F9E536 + 黑描边 #111111；
//   strokeW 0.14 / leading 1.1 / flat=True 无投影（二档：实机复核第二行下移一点点，
//   出厂 0.95→1.1 定档；对标咬合 ≈0.95 显式给可回）。全局 fill/color 给了=所有行统一覆盖，
//   行内 fill/stroke 仍最优先；flat=False 显式给回旧双影，strokeW/leading 显式给回旧口径。
//三档（出厂字太细）：组件自带 @font-face 思源黑体 Heavy
//   （包内 SourceHanSansSC-Heavy.otf；tierlist 同款挂载法），
//   行内 fontFamily 写死 Heavy——出厂花字终态=对标综艺体粗黑观感。
import React from 'react';
import {staticFile} from 'vk-fx';
import {effLen, fit, itemText} from './util';

// 出厂花字字体：包内思源黑体 Heavy。
const HEAVY = "'SourceHanSansSC', sans-serif";

export const Emphhook: React.FC<{e: any}> = ({e}) => {
  const W = 768;
  const rowObjs: any[] = Array.isArray(e.rows) && e.rows.length > 0 ? e.rows : [];
  const rowStrs: string[] = rowObjs.map(itemText);
  const lines: string[] = rowStrs.length > 0 ? rowStrs : [e.text || ''];
  const longest = lines.reduce((m, s) => Math.max(m, effLen(s)), 0);
  // 单行 = 原 fit(108, text, W*0.9, 60) 逐式（零漂移）；多行 = 同式按最长行倒推（effLen 口径一致）
  // 显式 fontSize 是成片像素，直接覆盖自动适配，不影响未设置的调用。
  const autoFs = rowStrs.length > 0
    ? Math.max(60, Math.min(108, Math.floor((W * 0.9) / Math.max(1, longest + 0.5))))
    : fit(108, e.text, W * 0.9, 60);
  const fs = typeof e.fontSize === 'number' && e.fontSize > 0 ? e.fontSize : autoFs;
  const color = e.color;   // 全局描边覆盖（给了=所有行缺省描边；不给=出厂逐行：行1 玫红/行2+ 黑）
  const fillDef = e.fill;  // 全局填充覆盖（给了=所有行缺省填充；不给=出厂逐行：行1 白/行2+ 黄）
  const swF = typeof e.strokeW === 'number' ? e.strokeW : 0.14;
  // 行盒高度 em：缺省 1.1 = 两行紧挨留缝（对标咬合 ≈0.95、旧宽松口径 1.45 显式给可回）
  const leading = typeof e.leading === 'number' ? Math.max(0.6, e.leading) : 1.1;
  const flat = e.flat == null ? true : !!e.flat;
  const fillOf = (i: number): string => {
    const r = rowObjs[i];
    if (r && typeof r === 'object' && r.fill) return r.fill;
    if (fillDef) return fillDef;
    return i === 0 ? '#FFFFFF' : '#F9E536';   // 出厂花字：行1 白填充 / 行2+ 黄填充
  };
  const strokeOf = (i: number): string => {
    const r = rowObjs[i];
    if (r && typeof r === 'object' && r.stroke) return r.stroke;
    if (color) return color;
    return i === 0 ? '#F0507A' : '#111111';   // 出厂花字：行1 浅玫红描边 / 行2+ 黑描边
  };
  const wrapStyle: React.CSSProperties = {
    position: 'absolute', inset: 0, display: 'flex',
    alignItems: 'center', justifyContent: 'center',
  };
  const boxStyle: React.CSSProperties = {
    position: 'relative', marginBottom: '170px', textAlign: 'center', whiteSpace: 'nowrap',
  };
  if (e.top != null) {
    // top = 文字中心线距顶 px（J191/J193 花字不遮脸：近景大脸单顶部发区/胸口带）
    // 改列向 flex：行向时 justifyContent 管的是水平轴，会直接把字挤到左缘（J207 v3 实测）
    wrapStyle.flexDirection = 'column';
    wrapStyle.justifyContent = 'flex-start';
    wrapStyle.alignItems = 'center';
    boxStyle.marginBottom = '0';
    boxStyle.marginTop = `${Math.max(0, e.top - Math.round(fs / 2))}px`;
  }
  return (
    <>
      {/* 出厂字体：思源黑体 Heavy（@font-face 随组件挂载，晚加载由渲染器字体门兜底） */}
      <style>{`@font-face{font-family:'SourceHanSansSC';src:url('${staticFile('fonts/SourceHanSansSC-Heavy.otf')}')}`}</style>
      <div style={wrapStyle}>
        <div style={boxStyle}>
          {e.deco && (
            <div style={{
              position: 'absolute', top: '-34px', right: '-44px', fontSize: '52px',
              transform: 'rotate(14deg)',
              filter: flat ? 'none' : 'drop-shadow(0 2px 4px rgba(0,0,0,0.45))',
            }}>{e.deco}</div>
          )}
          {lines.map((s, i) => (
            <span key={i} style={{
              display: 'block',
              fontFamily: HEAVY, fontWeight: 900,
              fontSize: `${fs}px`, color: fillOf(i), letterSpacing: `${Math.round(fs * 0.04)}px`,
              lineHeight: 1.15,
              marginBottom: i < lines.length - 1 ? `${Math.round(fs * (leading - 1.15))}px` : 0,
              WebkitTextStroke: `${Math.round(fs * swF)}px ${strokeOf(i)}`, paintOrder: 'stroke fill',
              textShadow: flat ? 'none'
                : `0 6px 18px rgba(0,0,0,0.55), 0 2px 0 ${strokeOf(i)}`,
            }}>{s}</span>
          ))}
        </div>
      </div>
    </>
  );
};
