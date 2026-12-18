// src/fx/vk/tierlist.tsx —— 等级栏板（『从夯到拉』锐评系列的常驻画框）
//
// 出处：J116 EP.04《洗头的方式》v9 定档成片（六轮反馈终版，用户确认）=
//       J067Commentary 数据驱动模板 v3 以 headH=0 / railCenter / railFontSize=74 实测（
//       J067/系列模板规格.md 361 帧逐段对标 + J068 ep02 + J116 ep04 真实数据）。
//      严格对齐 EP.04 定档（「tierlist 资产严格对齐之前最后的一版从夯到拉」）：
//       删黑标题条、满屏五行格、对象图漂入格，动画公式自 J067Commentary.ImageDrift 逐式对位。
// 图形语法（EP.04 定档口径，不按内容命名，换期换主题复用）：
//   · 无标题条：N 行完全等高色栏占满 1344 全屏（自上而下 = 从夯到拉；
//     系列固定五级：夯爆 #D94F5E / 顶级 #E9B84A / 人上人 #F1EE57 / NPC #EFECE4 / 拉完了 #F0F0F0）
//   · 行间 2px 白分隔（末行无）；栏右缘 3px 黑竖线（底 #0a0a0a 透出，非画线）
//   · 等级名：独立层压在图片之上，居中、SourceHanSansSC-Heavy 74px 黑字 +
//     5px 白描边（paintOrder stroke fill）
//   · 主区 #f0f0f0：1px #dedede 横网格线与等级行严格对齐 + 屏底 150px 黑渐变
//   · 定级落位（对象图漂入格，EP.04 数据语法）：登场弹跳（scale 0.72→1 低阻尼回弹）→
//     等级词前 2.2s 快给分晃动（跨格，不知道放哪一格）→ 等级词 beat d(i+1) 硬跳进
//     该行格子（缩到 250×239，常驻 opacity 0.96）——对标口径：无飞行动画
//   · 兜底：drops[i] 无 img = 白字卡硬切落位（同行多卡右下递减套娃阶梯）
// 数据：{rows:[{label,color}], rail=250, railFontSize=74, drops:[{label, img?, row}]}
//   img = 对象图（public/ 相对键或 file:// URI，staticFile 两种写法都兼容）
// beats：d1..d9 = 第 i 个落位（等级词说出点，compile 从词锚算出，组件只读帧号）；
//        i1..i9 = 对象图出现时刻（可选，缺省 d-7.2s = J116 实测驻留中位数）
import React from 'react';
import {interpolate, spring, staticFile, useCurrentFrame, useVideoConfig} from 'vk-fx';
import {itemText} from './util';

const FONT_BIG = 'J067Big';

const BigFont: React.FC = () => (
  <style>{`@font-face{font-family:${FONT_BIG};src:url('${staticFile('fonts/SourceHanSansSC-Heavy.otf')}')}`}</style>
);

export const Tierlist: React.FC<{e: any}> = ({e}) => {
  const f = useCurrentFrame();
  const {fps, width, height} = useVideoConfig();
  const t = f / fps;
  const rows = e.rows || [];
  const drops = e.drops || [];
  const rail = e.rail ?? 250;
  const railFs = e.railFontSize ?? 74;

  const rowH = height / Math.max(1, rows.length);
  // 主区几何（headH=0：EP.04 无标题条口径，栏/主区顶满全屏）
  const MA_L = rail + 3;          // 主区左缘（250→253：3px 黑线 = 底色透出，EP.04 实测）
  const MA_W = width - MA_L;
  const MA_H = height;

  // ── 定级落位（EP.04 对象图漂入格；无 img = 白字卡兜底）──
  const imgs: React.ReactNode[] = [];
  const textCards: React.ReactNode[] = [];
  const perRow: Record<number, number> = {};
  drops.forEach((dr: any, i: number) => {
    const rowIdx = (typeof dr.row === 'number')
      ? dr.row
      : rows.findIndex((r: any) => itemText(r) === dr.row);
    if (!dr.img) {
      // 兜底：beat d(i+1) 到 → 硬切出现在对应行槽（无飞行动画，对标口径）；
      // 同行多卡：右下递减套娃阶梯（后卡压前卡，越往后越小、越偏右下）
      const k = perRow[rowIdx] = (perRow[rowIdx] ?? -1) + 1;
      const shrink = Math.max(0.55, 1 - k * 0.12);
      const cw = Math.round((rail - 20) * shrink);
      const ch = Math.round((rowH - 20) * shrink);
      const at = e['d' + (i + 1)];
      const fs = Math.min(ch * 0.42, (cw * 0.84) / Math.max(1, (dr.label || '').length));
      textCards.push(
        <div key={'t' + i} style={{
          position: 'absolute',
          left: `${Math.round(10 + k * 14)}px`,
          top: `${Math.round(rowH * rowIdx + 10 + k * 14)}px`,
          width: `${cw}px`, height: `${ch}px`,
          background: '#FFFFFF', border: '3px solid #1A1A1A', borderRadius: '14px',
          display: 'flex', alignItems: 'center', justifyContent: 'center',
          boxShadow: '0 3px 10px rgba(0,0,0,0.18)',
          opacity: (at != null && f >= at) ? '1' : '0',   // beat 前不出现，beat 起常驻
          zIndex: String(10 + k),
        }}>
          <div style={{
            fontSize: `${Math.round(fs)}px`, fontWeight: '900', color: '#111111',
            padding: '0 8px', textAlign: 'center', whiteSpace: 'nowrap',
          }}>{dr.label || ''}</div>
        </div>
      );
      return;
    }
    // EP.04 图漂入格（J067Commentary.ImageDrift 逐式对位，headH=0）：
    // 关键帧动画（不规则，每对象错开）：起点=方图比一格稍微高一点(250x300) →
    // 大幅跨行晃 → 放进去正好一格(250x239)，绝不全屏
    const jAt = e['d' + (i + 1)] ?? 0;                                       // 等级词 beat（窗内帧）
    const iAtF = e['i' + (i + 1)] ?? Math.max(0, jAt - Math.round(7.2 * fps)); // 图片出现（缺省=驻留 7.2s）
    if (t < iAtF / fps) return;
    const jAtT = jAt / fps;
    const iAt = iAtF / fps;
    const cellY = rowH * rowIdx;
    const ds = jAtT - 2.2;   // 快给分：开始大幅度晃（跨格，不知道放哪一格）
    const JD = 0.55;         // 跳进时长
    const rotArr = (a: number[], n: number) => a.map((_, j: number) => a[(j + n) % a.length]);
    const midX = [1, -0.75, 0.9, -1];
    const midY = [-1, 0.85, -0.95, 1];
    const mx = rotArr(midX, i % 4);
    const my = rotArr(midY, i % 4);
    const cx0 = MA_L + MA_W / 2, cy0 = MA_H / 2;   // 右空白区中心
    const W0 = 250, H0 = 300;                      // 方图：比一格稍微高一点
    const wtX = [ds, ds + 0.32, ds + 0.7, ds + 1.25, ds + 1.75, jAtT];
    const wx = [cx0, cx0 + 120 * mx[0], cx0 - 100 * mx[1], cx0 + 130 * mx[2], cx0 - 120 * mx[3], cx0];
    const wtY = [ds, ds + 0.4, ds + 0.85, ds + 1.35, ds + 1.85, jAtT];
    const wy = [cy0, cy0 - 290 * my[0], cy0 + 240 * my[1], cy0 - 260 * my[2], cy0 + 290 * my[3], cy0];
    let L = cx0 - W0 / 2, T = cy0 - H0 / 2, W = W0, H = H0;
    if (t >= ds) {
      L = interpolate(t, wtX, wx, {extrapolateLeft: 'clamp', extrapolateRight: 'clamp'}) - W0 / 2;
      T = interpolate(t, wtY, wy, {extrapolateLeft: 'clamp', extrapolateRight: 'clamp'}) - H0 / 2;
    }
    // 登场弹跳（EP.04 起）：图片出现瞬间 scale 0.72→1 带过冲回弹（spring 低阻尼）
    let scale = 1;
    const bf = f - Math.round(iAt * fps);
    if (bf >= 0) {
      const sp = spring({frame: bf, fps, config: {damping: 7, mass: 0.5, stiffness: 170}, durationInFrames: 22});
      scale = 0.72 + 0.28 * sp;
    }
    let opacity = 1;
    if (t >= jAtT) {
      // 放进去：晃动位 → 正好一格(250x239)，相邻标签列
      const q = Math.max(0, Math.min((t - jAtT) / JD, 1));
      const dL = [6, 20, 12, 26][i % 4];
      const dT = [-10, 14, -4, 18][i % 4];
      L = interpolate(q, [0, 1], [L, MA_L + dL], {extrapolateLeft: 'clamp', extrapolateRight: 'clamp'});
      T = interpolate(q, [0, 1], [T, cellY + dT], {extrapolateLeft: 'clamp', extrapolateRight: 'clamp'});
      W = interpolate(q, [0, 1], [W0, rail], {extrapolateLeft: 'clamp', extrapolateRight: 'clamp'});
      H = interpolate(q, [0, 1], [H0, 239], {extrapolateLeft: 'clamp', extrapolateRight: 'clamp'});
      opacity = interpolate(t, [jAtT + JD, jAtT + JD + 0.35], [1, 0.96], {extrapolateLeft: 'clamp', extrapolateRight: 'clamp'});
    }
    imgs.push(
      <img key={'d' + i} src={staticFile(dr.img)} alt=''
        style={{
          position: 'absolute', top: T, left: L, width: W, height: H,
          objectFit: 'cover', opacity,
          transform: `scale(${scale})`, transformOrigin: 'center',
        }} />
    );
  });

  return (
    <div style={{position: 'absolute', inset: 0}}>
      <BigFont />
      {/* 底 #0a0a0a：栏右缘与主区之间的 3px 黑竖线 = 底色透出（EP.04 实测，非画线） */}
      <div style={{position: 'absolute', inset: 0, background: '#0a0a0a'}} />

      {/* 主区背景：浅灰 #f0f0f0 + 横网格线（与等级行严格对齐）+ 屏底 150px 黑渐变 */}
      <div style={{position: 'absolute', top: 0, left: MA_L, right: 0, bottom: 0, overflow: 'hidden', background: '#f0f0f0'}}>
        {rows.map((_: any, i: number) => i > 0 && (
          <div key={'g' + i} style={{position: 'absolute', left: 0, right: 0,
            top: `${(i / rows.length) * 100}%`, height: 1, background: '#dedede'}} />
        ))}
        <div style={{position: 'absolute', left: 0, right: 0, bottom: 0, height: 150,
          background: 'linear-gradient(0deg,rgba(0,0,0,0.45),rgba(0,0,0,0))'}} />
      </div>

      {/* 等级栏（左 rail px，N 行完全等高、底色直接拼接、行间 2px 白分隔、末行无） */}
      <div style={{position: 'absolute', top: 0, left: 0, width: `${rail}px`, height: `${height}px`}}>
        {rows.map((r: any, i: number) => (
          <div key={'c' + i} style={{
            position: 'relative', height: `${rowH}px`,
            background: (r && r.color) || '#DDDDDD',
            borderBottom: i < rows.length - 1 ? '2px solid #ffffff' : 'none',
          }} />
        ))}
      </div>

      {/* 定级落位（对象图漂入格；DOM 序 = 登场序，后图压前图） */}
      {imgs}

      {/* 等级名黑字（独立层：在跳进来的图片之上；EP.04 railCenter 74px + 5px 白描边） */}
      <div style={{position: 'absolute', top: 0, left: 0, width: `${rail}px`, height: `${height}px`, pointerEvents: 'none'}}>
        {rows.map((r: any, i: number) => (
          <div key={'n' + i} style={{
            position: 'relative', height: `${rowH}px`,
            display: 'flex', alignItems: 'center', justifyContent: 'center',
          }}>
            <div style={{
              fontFamily: FONT_BIG, fontSize: railFs, color: '#000',
              WebkitTextStroke: '5px rgba(255,255,255,0.9)', paintOrder: 'stroke fill',
              whiteSpace: 'nowrap',
            }}>{itemText(r)}</div>
          </div>
        ))}
      </div>

      {/* 兜底：文字卡定级落位（压在等级名之上，旧版口径） */}
      {textCards}
    </div>
  );
};
