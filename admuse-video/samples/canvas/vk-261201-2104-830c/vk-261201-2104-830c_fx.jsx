// 奢侈品风样例的花字层（720x1280 画布坐标）
//
// 组件 = 纯渲染：颜色/文本/位置/字号全部来自画布 Fx data（设计令牌 THEME/COPY 集中在画布）。
// 语法 = 奢侈品广告：细金线 + 衬线（SongB 思源宋体）+ 大字距 + 慢淡入，无促销感。
//   ClaimBar   开场品牌主张条（细金线框 + 左右饰线）
//   ColorTag   专属颜色名标签（右侧竖排金字 + 细金竖线 + 小注）
//   Quote      金句屏中央衬线大字（逐行错峰淡入 + 轻微上浮）
//   LogoCard   终幕 logo 卡（wordmark + 字距副行 + tagline + 产品名，黑场收尾）
//   Compliance 底部合规小字（全片常驻）
//
// 踩坑对齐（样例工单实测）：e.left 是保留键（=事件帧偏移）→ 坐标字段用 lx/top；
// interpolate inputRange 端点不得相等 → fade() 内部保证严格递增：fout≈0 时 b≤1，
// win-b 与 win-1 重合（[0,a,131,131] 退化）→ 整窗每帧抛 'inputRange must be in
// ascending order'，VKStage 无 error boundary → 同窗所有 fx（含常驻合规小字）全灭。
// 修法：b≤1 时走三点区间（淡入+持有到窗尾，不淡出）。
import React from 'react';
import {AbsoluteFill, useCurrentFrame, interpolate} from 'vk-fx';

const F_SONG = 'SongB';    // SourceHanSerifSC-Bold（衬线，RenderPlan.fonts 提供）
const F_BOLD = 'HeiB';     // NotoSansSC-Bold

// ── 公共动效：整块淡入淡出（fin/fout 单位=秒，自动转帧；端点严格递增）──
function fade(f, win, fin = 0.4, fout = 0.4) {
  if (win < 6) return 1;
  const a = Math.max(1, Math.min(Math.round(fin * 24), Math.floor(win / 3)));
  const b = Math.min(Math.round(fout * 24), Math.floor(win / 3));
  if (b <= 1) {
    // 无淡出（fout≈0）：淡入 + 持有到窗尾——三点区间（四点会把 win-b 与 win-1 撞重合）
    return interpolate(f, [0, a, win - 1], [0, 1, 1],
                       {extrapolateLeft: 'clamp', extrapolateRight: 'clamp'});
  }
  return interpolate(f, [0, a, win - b, win - 1], [0, 1, 1, 0],
                    {extrapolateLeft: 'clamp', extrapolateRight: 'clamp'});
}

// ── ClaimBar：开场品牌主张条（左右细金饰线 + 衬线字）──────────────────
export function ClaimBar({e}) {
  const f = useCurrentFrame();
  const win = Math.max(1, e.end - e.start);
  const o = fade(f, win, e.fin ?? 0.5, e.fout ?? 0.4);
  const drift = interpolate(f, [0, 16], [12, 0], {extrapolateLeft: 'clamp', extrapolateRight: 'clamp'});
  return (
    <AbsoluteFill pointerEvents="none">
      <div style={{position: 'absolute', left: 0, right: 0, top: (e.top ?? 150) + drift,
                   display: 'flex', alignItems: 'center', justifyContent: 'center', gap: 20, opacity: o}}>
        <div style={{width: 40, height: 1, backgroundColor: e.lineColor || 'rgba(217,179,106,0.85)'}}/>
        <div style={{fontFamily: F_SONG, fontWeight: 700, fontSize: e.fontSize ?? 26,
                     color: e.color || '#F2E8D8', letterSpacing: e.letterSpacing ?? 7,
                     whiteSpace: 'nowrap', textShadow: '0 1px 6px rgba(0,0,0,0.6)'}}>
          {e.text || ''}
        </div>
        <div style={{width: 40, height: 1, backgroundColor: e.lineColor || 'rgba(217,179,106,0.85)'}}/>
      </div>
    </AbsoluteFill>
  );
}

// ── ColorTag：专属颜色名标签（右侧竖排金字 + 细金竖线 + 横排小注）────
export function ColorTag({e}) {
  const f = useCurrentFrame();
  const win = Math.max(1, e.end - e.start);
  const o = fade(f, win, e.fin ?? 0.45, e.fout ?? 0.4);
  const dx = interpolate(f, [0, 16], [16, 0], {extrapolateLeft: 'clamp', extrapolateRight: 'clamp'});
  return (
    <AbsoluteFill pointerEvents="none">
      <div style={{position: 'absolute', right: e.right ?? 58, top: (e.top ?? 430),
                   transform: `translateX(${dx}px)`, opacity: o}}>
        <div style={{display: 'flex', alignItems: 'flex-start', gap: 16}}>
          <div style={{width: 1, height: 208, backgroundColor: e.lineColor || 'rgba(217,179,106,0.7)',
                       marginTop: 8}}/>
          <div style={{writingMode: 'vertical-rl', fontFamily: F_SONG, fontWeight: 700,
                       fontSize: e.fontSize ?? 48, color: e.color || '#D9B36A',
                       letterSpacing: e.letterSpacing ?? 16,
                       textShadow: '0 1px 8px rgba(0,0,0,0.65)', whiteSpace: 'nowrap'}}>
            {e.name || ''}
          </div>
        </div>
        <div style={{marginTop: 20, fontFamily: F_SONG, fontSize: e.capFontSize ?? 18,
                     color: e.capColor || 'rgba(242,232,216,0.85)', letterSpacing: 8,
                     whiteSpace: 'nowrap', textShadow: '0 1px 5px rgba(0,0,0,0.6)'}}>
          {e.caption || ''}
        </div>
      </div>
    </AbsoluteFill>
  );
}

// ── Quote：金句屏中央衬线大字（逐行错峰淡入 + 轻微上浮）──────────────
export function Quote({e}) {
  const f = useCurrentFrame();
  const win = Math.max(1, e.end - e.start);
  const o = fade(f, win, e.fin ?? 0.5, e.fout ?? 0.45);
  const lines = Array.isArray(e.lines) ? e.lines : [String(e.lines || '')];
  const dy = interpolate(f, [0, 20], [14, 0], {extrapolateLeft: 'clamp', extrapolateRight: 'clamp'});
  return (
    <AbsoluteFill pointerEvents="none">
      <div style={{position: 'absolute', left: 0, right: 0, top: (e.top ?? 560) + dy,
                   textAlign: 'center', opacity: o}}>
        {lines.map((t, i) => {
          const oo = interpolate(f, [i * 7, i * 7 + 10], [0, 1],
                                {extrapolateLeft: 'clamp', extrapolateRight: 'clamp'});
          return (
            <div key={i} style={{fontFamily: F_SONG, fontWeight: 700,
                                 fontSize: e.fontSize ?? 40, lineHeight: e.lineHeight ?? 2.0,
                                 color: e.color || '#F2E8D8', letterSpacing: e.letterSpacing ?? 8,
                                 opacity: oo, whiteSpace: 'nowrap',
                                 textShadow: '0 2px 10px rgba(0,0,0,0.7)'}}>
              {t}
            </div>
          );
        })}
      </div>
    </AbsoluteFill>
  );
}

// ── LogoCard：终幕 logo 卡（wordmark → 副行 → tagline → 产品名，错峰淡入）──
export function LogoCard({e}) {
  const f = useCurrentFrame();
  const win = Math.max(1, e.end - e.start);
  const o = fade(f, win, e.fin ?? 0.6, e.fout ?? 0.01);
  const tag = Array.isArray(e.tagline) ? e.tagline : [String(e.tagline || '')];
  const step = (delay) => interpolate(f, [delay, delay + 12], [0, 1],
                                      {extrapolateLeft: 'clamp', extrapolateRight: 'clamp'});
  return (
    <AbsoluteFill pointerEvents="none">
      <div style={{position: 'absolute', left: 0, right: 0, top: e.top ?? 430,
                   textAlign: 'center', opacity: o}}>
        {/* 饰线 · 菱形 · 饰线 */}
        <div style={{display: 'flex', alignItems: 'center', justifyContent: 'center', gap: 14,
                     opacity: step(0)}}>
          <div style={{width: 52, height: 1, backgroundColor: 'rgba(217,179,106,0.8)'}}/>
          <div style={{width: 7, height: 7, transform: 'rotate(45deg)',
                       border: '1px solid rgba(217,179,106,0.9)'}}/>
          <div style={{width: 52, height: 1, backgroundColor: 'rgba(217,179,106,0.8)'}}/>
        </div>
        <div style={{marginTop: 40, fontFamily: F_SONG, fontWeight: 700,
                     fontSize: e.wordSize ?? 74, color: e.color || '#E9D6A6',
                     letterSpacing: e.letterSpacing ?? 18, opacity: step(2),
                     whiteSpace: 'nowrap', textShadow: '0 2px 14px rgba(0,0,0,0.65)'}}>
          {e.wordmark || ''}
        </div>
        <div style={{marginTop: 26, fontFamily: F_BOLD, fontWeight: 500,
                     fontSize: e.subSize ?? 16, color: 'rgba(233,214,166,0.72)',
                     letterSpacing: 7, opacity: step(12), whiteSpace: 'nowrap'}}>
          {e.sub || ''}
        </div>
        <div style={{marginTop: 46, opacity: step(24)}}>
          {tag.map((t, i) => (
            <div key={i} style={{fontFamily: F_SONG, fontSize: e.tagSize ?? 21, lineHeight: 2.1,
                                 color: 'rgba(245,238,226,0.9)', letterSpacing: 4,
                                 whiteSpace: 'nowrap'}}>{t}</div>
          ))}
        </div>
        <div style={{marginTop: 44, fontFamily: F_SONG, fontSize: e.prodSize ?? 15,
                     color: 'rgba(233,214,166,0.55)', letterSpacing: 3, opacity: step(36),
                     whiteSpace: 'nowrap'}}>
          {e.product || ''}
        </div>
      </div>
    </AbsoluteFill>
  );
}

// ── Compliance：底部合规小字（全片常驻，8 帧淡入）────────────────────
export function Compliance({e}) {
  const f = useCurrentFrame();
  const win = Math.max(1, e.end - e.start);
  const o = interpolate(f, [0, 8, Math.max(9, win - 1)], [0, 1, 1],
                        {extrapolateLeft: 'clamp', extrapolateRight: 'clamp'});
  return (
    <AbsoluteFill pointerEvents="none">
      <div style={{position: 'absolute', left: 0, top: e.top ?? 1240, width: 720, textAlign: 'center',
                   fontFamily: F_BOLD, fontWeight: 500, fontSize: e.fontSize ?? 17,
                   color: e.color || 'rgba(255,255,255,0.85)',
                   letterSpacing: e.letterSpacing ?? 1, opacity: o, whiteSpace: 'nowrap',
                   textShadow: '0 1px 3px rgba(0,0,0,0.55)'}}>
        {e.text || ''}
      </div>
    </AbsoluteFill>
  );
}

// ════════════════════════════════════════════════════════════════════════
// SCHEMAS：字段契约（vk check 静态校验）
// ════════════════════════════════════════════════════════════════════════
export const SCHEMAS = {
  ClaimBar: {
    text: ['str', true, '主张条文字'],
    top: ['int', false, '顶边 y（画布 px），默认 150'],
    color: ['str', false, '字色，默认 #F2E8D8'],
    lineColor: ['str', false, '饰线色，默认 rgba(217,179,106,0.85)'],
    fontSize: ['int', false, '字号，默认 26'],
    letterSpacing: ['int', false, '字距，默认 7'],
    fin: ['float', false, '淡入秒数，默认 0.5'],
    fout: ['float', false, '淡出秒数，默认 0.4'],
  },
  ColorTag: {
    name: ['str', true, '专属颜色名（竖排）'],
    caption: ['str', true, '小注（横排）'],
    right: ['int', false, '右边距 x，默认 58'],
    top: ['int', false, '顶边 y，默认 430'],
    color: ['str', false, '主字色，默认 #D9B36A'],
    lineColor: ['str', false, '竖线色，默认 rgba(217,179,106,0.7)'],
    capColor: ['str', false, '小注色，默认 rgba(242,232,216,0.85)'],
    fontSize: ['int', false, '主字号，默认 48'],
    capFontSize: ['int', false, '小注字号，默认 18'],
    letterSpacing: ['int', false, '主字字距，默认 16'],
    fin: ['float', false, '淡入秒数，默认 0.45'],
    fout: ['float', false, '淡出秒数，默认 0.4'],
  },
  Quote: {
    lines: ['list', true, '金句行数组（每行一条）'],
    top: ['int', false, '首行顶边 y，默认 560'],
    color: ['str', false, '字色，默认 #F2E8D8'],
    fontSize: ['int', false, '字号，默认 40'],
    lineHeight: ['float', false, '行高倍数，默认 2.0'],
    letterSpacing: ['int', false, '字距，默认 8'],
    fin: ['float', false, '淡入秒数，默认 0.5'],
    fout: ['float', false, '淡出秒数，默认 0.45'],
  },
  LogoCard: {
    wordmark: ['str', true, '品牌 wordmark（衬线大字）'],
    sub: ['str', true, '字距副行（拉丁）'],
    tagline: ['list', true, 'tagline 行数组'],
    product: ['str', true, '底部产品名小字'],
    top: ['int', false, '整体顶边 y，默认 430'],
    color: ['str', false, 'wordmark 色，默认 #E9D6A6'],
    wordSize: ['int', false, 'wordmark 字号，默认 74'],
    subSize: ['int', false, '副行字号，默认 16'],
    tagSize: ['int', false, 'tagline 字号，默认 21'],
    prodSize: ['int', false, '产品名字号，默认 15'],
    letterSpacing: ['int', false, 'wordmark 字距，默认 18'],
    fin: ['float', false, '淡入秒数，默认 0.6'],
    fout: ['float', false, '淡出秒数，默认 0.01（持有到片尾）'],
  },
  Compliance: {
    text: ['str', true, '合规小字'],
    color: ['str', false, '字色，默认 rgba(255,255,255,0.85)'],
    top: ['int', false, '顶边 y，默认 1240'],
    fontSize: ['int', false, '字号，默认 17'],
    letterSpacing: ['int', false, '字距，默认 1'],
  },
};
