// src/fx/vk/infoscreen.tsx —— 通用信息屏（VK-CH1 P2 · C 类字节移植，自 infoscreen.js）
//
// 出处：J048 screens_ch1..ch6 的 12 个屏（Timeline48/OldPipeline/CatalogCard/DraftFields/
//       ExecPipeline/DualReward/BalancedExposure/TrainOrder/ColdStartCard/FatigueCurve...）。
// 归一化：模糊主题底 + 金属大标 + EN 副标 + 竖列卡行（逐行对位说出点）+ 脚注。
// preset:
//   'rail'  竖列卡行（脊线 + 节点圆 + 右侧卡）—— Timeline/OldPipeline/CatalogCard
//   'flow'  单列流水线（卡 + 金箭头 + 尾判定）—— ExecPipeline
//   'stack' 多层手风琴（标题行 + 字段 chip 群）—— DraftFields
//   'pair'  左右双卡对比 —— ArtVsAd / DualReward
//   'bars'  横条计量（均衡曝光 12 条）—— BalancedExposure
// 骨架先行（经验 057 ①）：结构/行标签先现，内容按 rows[i].at 逐条点亮。
//
// 数据：{preset, title, en, bg, dim, drift, affine, angle, tilt,
//        rows:[{cn,en,note,tone,at,size,badge,items,pct}], cols, footer, footer_bottom,
//        beats r1..r6（编译器写入的窗内相对帧，优先于 rows[i].at）}
// 硬约束：确定性纯函数（帧号→画面），无 CSS animation / rAF / Date.now / Math.random。
//   行卡 transform 每帧按 base(tilt)+当前弹簧**全量重写**（J177 实锤：禁读上一帧累积）。
//   chip 逐个点亮：stack 的 items chip 与 pair 的编号行都吃 at+6+j*7 → at+13+j*7 淡入。
import React from 'react';
import {useCurrentFrame} from 'vk-fx';
import {effLen, interp, itemText, px, vkSpring} from './util';
import {AffineStage, affinePush, C, drift, metalStyle, tilt} from './tokens';

const TONE: Record<string, {border: string; dot: string; text: string; glow: string}> = {
  gold: {border: '3px solid #E5B54B', dot: '#FFD24D', text: '#F0E9D8', glow: 'rgba(229,181,75,0.25)'},
  steel: {border: '2px solid rgba(158,174,204,0.5)', dot: 'rgba(158,174,204,0.6)', text: '#F0E9D8', glow: 'rgba(0,0,0,0)'},
  red: {border: '2px solid rgba(214,110,110,0.55)', dot: '#E8B4B4', text: '#E8B4B4', glow: 'rgba(0,0,0,0)'},
  green: {border: '3px solid #7FD8A0', dot: '#7FD8A0', text: '#7FD8A0', glow: 'rgba(127,216,160,0.22)'},
};

export const Infoscreen: React.FC<{e: any}> = ({e}) => {
  const f = useCurrentFrame();
  const d = e;
  const dur = e.end - e.start;
  const preset: string = d.preset || 'rail';
  const rows: any[] = d.rows || [];

  // ── draw：全屏淡入淡出（root.opacity）─────────────────────────────────────
  const rootOpacity = String(
    Math.min(interp(f, [0, 10], [0, 1]), interp(f, [dur - 5, dur], [1, 0])));

  // 行节拍：beats r1..r6（窗内相对帧）优先，缺省用 rows[i].at
  const beatAt = (i: number, fallback: number): number => d[`r${i + 1}`] ?? fallback;
  const rowAnim = (at: number) => {
    const p = interp(f, [at, at + 10], [0, 1]);
    const sp = vkSpring(Math.max(0, f - at), {damping: 17, stiffness: 250, mass: 0.55});
    return {p, sp};
  };

  // ── bgLayer：底（bgWrap 包裹，drift 只动 wrapper 不动内容层）────────────────
  const bgWrapStyle: React.CSSProperties = {
    position: 'absolute', inset: '0',
    ...(d.drift ? drift(f, dur) : {}),
  };
  const bgLayer = d.bg ? (
    <>
      <div style={{
        position: 'absolute', inset: '0',
        backgroundImage: `url('${d.bg}')`, backgroundSize: 'cover', backgroundPosition: 'center',
        filter: 'blur(10px) brightness(0.5)', transform: 'scale(1.12)',
      }} />
      <div style={{position: 'absolute', inset: '0', background: `rgba(5,8,15,${d.dim ?? 0.62})`}} />
    </>
  ) : (
    <div style={{
      position: 'absolute', inset: '0',
      background: 'radial-gradient(120% 90% at 50% 10%,#101A2E 0%,#0A1120 46%,#060A13 100%)',
    }} />
  );

  // ── header：金属大标 + EN 副标（字号按有效字数倒推）─────────────────────────
  const eff = effLen(d.title || '');
  const size = Math.min(66, Math.max(34, Math.floor(640 / Math.max(1, eff))));
  const header = (
    <div style={{position: 'absolute', top: '180px', left: '0', right: '0', textAlign: 'center'}}>
      <div style={metalStyle(size, 8)}>{d.title || ''}</div>
      {d.en ? (
        <div style={{
          fontSize: '13px', letterSpacing: '6px', color: C.textDim, fontWeight: '700', marginTop: '8px',
        }}>{d.en}</div>
      ) : null}
    </div>
  );

  // ── footerLine：脚注（opacity 逐帧）────────────────────────────────────────
  const footStyle: React.CSSProperties | null = d.footer ? {
    position: 'absolute', bottom: px(d.footer_bottom ?? 180), left: '0', right: '0', textAlign: 'center',
    fontSize: '16px', letterSpacing: '3px', color: C.steel,
    opacity: String(interp(f, [dur * 0.55, dur * 0.55 + 12], [0, 1])),
  } : null;

  // ── 内容层（build 各 preset 分支逐一对位）───────────────────────────────────
  let content: React.ReactNode = null;

  if (preset === 'rail' || preset === 'flow') {
    const y0 = d.y0 ?? 380;
    const sh = d.row_height ?? (preset === 'flow' ? 130 : 84);
    const gap = d.row_gap ?? (preset === 'flow' ? 36 : 16);
    const L = preset === 'flow' ? 64 : 152;
    const W = preset === 'flow' ? 640 : 556;
    const nodes: React.ReactNode[] = [];
    if (preset === 'rail') {
      nodes.push(<div key='spine' style={{
        position: 'absolute', left: '118px', top: px(y0 + 10), width: '3px',
        height: px(Math.max(0, rows.length * (sh + gap) - gap - 20)),
        background: 'repeating-linear-gradient(180deg,rgba(229,181,75,0.4) 0 8px,transparent 8px 16px)',
      }} />);
    }
    rows.forEach((r: any, i: number) => {
      const t = TONE[r.tone || 'gold'];
      const y = y0 + i * (sh + gap);
      const at = beatAt(i, r.at ?? (6 + i * 10));
      const {p, sp} = rowAnim(at);
      if (preset === 'rail') {
        nodes.push(<div key={`dot${i}`} style={{
          position: 'absolute', left: '109px', top: px(y + sh / 2 - 10), width: '21px', height: '21px',
          borderRadius: '50%', background: t.dot,
          transform: `scale(${f >= at ? interp(sp, [0, 1], [1.5, 1]) : 1})`,
        }} />);
      }
      const cardStyle: React.CSSProperties = {
        position: 'absolute', left: px(L), top: px(y), width: px(W),
        minHeight: px(sh), boxSizing: 'border-box',
        border: t.border, borderRadius: '14px', padding: '14px 22px',
        background: 'linear-gradient(163deg,rgba(18,24,38,0.95) 0%,rgba(10,14,23,0.95) 100%)',
        boxShadow: `0 0 24px ${t.glow}, 0 16px 32px rgba(0,0,0,0.5)`,
        display: 'flex', flexDirection: 'column', justifyContent: 'center',
        opacity: String(Math.max(0.25, p)),
        transform: `${''} translateY(${((1 - sp) * 22).toFixed(2)}px)`,
      };
      nodes.push(
        <div key={`card${i}`} style={cardStyle}>
          <div style={{display: 'flex', alignItems: 'center', gap: '14px'}}>
            <span style={{
              fontSize: px(r.size ?? 28), fontWeight: '900', letterSpacing: '2px', color: t.text,
            }}>{r.cn || ''}</span>
            {r.badge ? (
              <span style={{
                marginLeft: 'auto', fontSize: '18px', fontWeight: '800', letterSpacing: '2px',
                color: C.steelDim, border: '1.5px solid rgba(158,174,204,0.5)', borderRadius: '8px',
                padding: '6px 12px',
              }}>{r.badge}</span>
            ) : null}
          </div>
          {r.note ? (
            <div style={{
              fontSize: '16px', letterSpacing: '2px', color: C.steel, marginTop: '7px', lineHeight: '1.45',
            }}>{r.note}</div>
          ) : null}
        </div>,
      );
      if (preset === 'flow' && i < rows.length - 1) {
        nodes.push(<div key={`arrow${i}`} style={{
          position: 'absolute', left: '0', right: '0', top: px(y + sh),
          height: px(gap), display: 'flex', alignItems: 'center', justifyContent: 'center',
          color: C.gold, fontSize: '30px', fontWeight: '900',
          opacity: String(p),
        }}>{'↓'}</div>);
      }
    });
    content = <>{nodes}</>;
  } else if (preset === 'stack') {
    const y0 = d.y0 ?? 380;
    const sh = d.row_height ?? 150;
    const gap = 20;
    content = (
      <>
        {rows.map((r: any, i: number) => {
          const t = TONE[r.tone || 'gold'];
          const at = beatAt(i, r.at ?? (8 + i * 12));
          const {p, sp} = rowAnim(at);
          const tl = tilt(i % 2 ? 1 : -1);
          const chips: any[] = r.items || [];
          return (
            <div key={i} style={{
              position: 'absolute', left: '56px', top: px(y0 + i * (sh + gap)), width: '656px',
              border: t.border, borderRadius: '14px',
              background: 'linear-gradient(163deg,rgba(18,24,38,0.95) 0%,rgba(10,14,23,0.95) 100%)',
              transformStyle: tl.transformStyle, boxShadow: tl.boxShadow,
              opacity: String(Math.max(0.25, p)),
              transform: `${tl.transform || ''} translateY(${((1 - sp) * 22).toFixed(2)}px)`,
            }}>
              <div style={{
                display: 'flex', alignItems: 'center', gap: '14px', padding: '14px 20px',
                borderBottom: '1px solid rgba(150,170,205,0.18)',
              }}>
                <div style={{flex: '1'}}>
                  <div style={metalStyle(30, 3, true)}>{r.cn || ''}</div>
                  {r.en ? (
                    <div style={{fontSize: '11px', letterSpacing: '3px', color: '#7484A0', fontWeight: '700', marginTop: '3px'}}>{r.en}</div>
                  ) : null}
                </div>
              </div>
              <div style={{display: 'flex', flexWrap: 'wrap', padding: '12px 20px', gap: '8px'}}>
                {chips.map((it: any, j: number) => (
                  <div key={j} style={{
                    border: '1.5px solid rgba(229,181,75,0.4)', borderRadius: '8px', padding: '8px 14px',
                    fontSize: '17px', letterSpacing: '1px', color: C.textDim,
                    background: 'rgba(229,181,75,0.06)',
                    opacity: String(interp(f, [at + 6 + j * 7, at + 13 + j * 7], [0, 1])),
                  }}>{'▸ ' + itemText(it)}</div>
                ))}
              </div>
            </div>
          );
        })}
      </>
    );
  } else if (preset === 'pair') {
    const cols: any[] = d.cols || [];
    content = (
      <>
        {cols.map((c: any, i: number) => {
          const t = TONE[c.tone || (i ? 'gold' : 'steel')];
          const at = beatAt(i, c.at ?? i * 8);
          const {p, sp} = rowAnim(at);
          const tl = tilt(i ? 1 : -1);
          const items: any[] = c.items || [];
          return (
            <div key={i} style={{
              position: 'absolute', top: px(d.y0 ?? 420),
              ...(i ? {right: '44px'} : {left: '44px'}), width: px(c.width ?? 340),
              border: t.border, borderRadius: '14px', overflow: 'hidden',
              background: 'linear-gradient(163deg,rgba(18,22,34,0.95),rgba(10,14,23,0.95))',
              transformStyle: tl.transformStyle, boxShadow: tl.boxShadow,
              opacity: String(Math.max(0.25, p)),
              transform: `${tl.transform || ''} translateY(${((1 - sp) * 22).toFixed(2)}px)`,
            }}>
              <div style={{
                padding: '12px 18px', background: i ? 'rgba(229,181,75,0.16)' : 'rgba(143,163,200,0.14)',
                fontSize: '15px', letterSpacing: '4px', fontWeight: '900', color: t.dot,
              }}>{c.tag || ''}</div>
              <div style={{padding: '24px 20px'}}>
                {c.head ? (
                  <div style={{fontSize: '40px', fontWeight: '900', color: t.text, letterSpacing: '5px'}}>{c.head}</div>
                ) : null}
                {items.map((it: any, j: number) => (
                  <div key={j} style={{display: 'flex', alignItems: 'center', gap: '12px', marginTop: '14px',
                    opacity: String(interp(f, [at + 6 + j * 7, at + 13 + j * 7], [0, 1]))}}>
                    <div style={{
                      width: '34px', height: '34px', borderRadius: '50%', background: t.dot,
                      color: '#14100B', fontSize: '19px', fontWeight: '900',
                      display: 'flex', alignItems: 'center', justifyContent: 'center', flexShrink: '0',
                    }}>{String(j + 1)}</div>
                    <span style={{fontSize: '23px', fontWeight: '800', letterSpacing: '2px', color: t.text}}>{it}</span>
                  </div>
                ))}
              </div>
            </div>
          );
        })}
      </>
    );
  } else if (preset === 'bars') {
    content = (
      <>
        {rows.map((r: any, i: number) => {
          const y = (d.y0 ?? 400) + i * (d.row_height ?? 52);
          const at = beatAt(i, r.at ?? (6 + i * 4));
          const {p} = rowAnim(at);
          const pct = r.pct ?? 100;
          return (
            <div key={i} style={{
              position: 'absolute', left: '80px', top: px(y), width: '608px',
              opacity: String(Math.max(0.25, p)),
            }}>
              <div style={{fontSize: '17px', color: C.steel, marginBottom: '5px', letterSpacing: '2px'}}>{r.cn || ''}</div>
              <div style={{height: '16px', borderRadius: '8px', background: 'rgba(158,174,204,0.18)', overflow: 'hidden'}}>
                <div style={{
                  height: '16px', width: `${(pct * p).toFixed(1)}%`, borderRadius: '8px',
                  background: 'linear-gradient(90deg,#F9ECC0,#A9761C)',
                }} />
              </div>
            </div>
          );
        })}
      </>
    );
  }

  // ── 仿射家规 044：全屏数据屏内容层包伪3D 舞台；底图/渐变留在 root 不随倾斜────
  // affinePush 每帧全量重写在内容包裹 div 上（= JS affinePush(s.stage,...) 逐字对位；
  // 该 div 与 JS 的 affineStage inner 同为 absolute inset-0 preserve-3d，保证
  // footer 的 bottom 定位与 3D 扁平化行为一致）。
  const stage = d.affine ? (
    <AffineStage>
      <div style={{
        position: 'absolute', inset: '0', transformStyle: 'preserve-3d',
        transform: affinePush(f, dur, d.angle ?? -9, d.tilt ?? 1.5),
      }}>
        {header}
        {content}
        {footStyle ? <div style={footStyle}>{d.footer}</div> : null}
      </div>
    </AffineStage>
  ) : (
    <>
      {header}
      {content}
      {footStyle ? <div style={footStyle}>{d.footer}</div> : null}
    </>
  );

  return (
    <div style={{position: 'absolute', inset: '0', opacity: rootOpacity}}>
      <div style={bgWrapStyle}>{bgLayer}</div>
      {stage}
    </div>
  );
};
