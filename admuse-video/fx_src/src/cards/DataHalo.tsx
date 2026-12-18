import React from 'react';
import {AbsoluteFill, OffthreadVideo, interpolate, spring, staticFile, useCurrentFrame} from 'vk-fx';
import {clamp} from '../j048/ui';

// J061 v7.2 数据光环卡（长视频拆解样式，用户参考图①：发光圆环 + 超大金字 + 3D 钞票，横版右侧内容区 → 竖屏上下结构）
// 作为可复用积累，两种模式：
// ① hero（全屏数据高潮）：实拍 b-roll 模糊压暗底 + 中心发光圆环（旋转虚线环）+ EN/CN 标签 + 超大金字（说出口播数时弹）
//    + 金色金句徽章（逐个对位口播）+ 等距 3D 钞票堆（纯 SVG）
// ② chips（底部 2×2 光环芯片，替换单调行列表浮卡）：眉标 + 2×2 发光环芯片（图标+标签，逐个点亮）
// 字号铁律：hero 数 ≥72 / 标签 30 / 金句 24 / chips 标签 24；block 宽 ≥600 居中；底边 ≤1072。
// Metal 口径：金字=纯色+textShadow（禁 background-clip:text，v5 金条 bug 根因）

const ICONS: Record<string, React.ReactNode> = {
  eye: (
    <g>
      <path d="M12 30 Q30 12 48 30 Q30 48 12 30 Z" fill="none" stroke="currentColor" strokeWidth="3.5" />
      <circle cx="30" cy="30" r="7" fill="currentColor" />
    </g>
  ),
  text: (
    <g stroke="currentColor" strokeWidth="4" strokeLinecap="round">
      <line x1="14" y1="18" x2="46" y2="18" />
      <line x1="14" y1="30" x2="46" y2="30" />
      <line x1="14" y1="42" x2="34" y2="42" />
    </g>
  ),
  brain: (
    <g>
      <circle cx="30" cy="30" r="13" fill="none" stroke="currentColor" strokeWidth="3.5" />
      <g stroke="currentColor" strokeWidth="3.5" strokeLinecap="round">
        <line x1="30" y1="9" x2="30" y2="16" /><line x1="30" y1="44" x2="30" y2="51" />
        <line x1="9" y1="30" x2="16" y2="30" /><line x1="44" y1="30" x2="51" y2="30" />
        <line x1="15" y1="15" x2="20" y2="20" /><line x1="40" y1="40" x2="45" y2="45" />
        <line x1="45" y1="15" x2="40" y2="20" /><line x1="20" y1="40" x2="15" y2="45" />
      </g>
      <circle cx="30" cy="30" r="4.5" fill="currentColor" />
    </g>
  ),
  pen: (
    <g>
      <path d="M16 44 L14 36 L38 12 L46 20 L22 44 Z" fill="none" stroke="currentColor" strokeWidth="3.5" strokeLinejoin="round" />
      <line x1="34" y1="16" x2="42" y2="24" stroke="currentColor" strokeWidth="3.5" />
    </g>
  ),
};

const Ico: React.FC<{k: string; size?: number; color?: string}> = ({k, size = 48, color = '#FFD24D'}) => (
  <svg viewBox="0 0 60 60" style={{width: size, height: size, color}}>{ICONS[k] ?? null}</svg>
);

// 等距 3D 钞票堆（参考图①的绿色钞票）：stack(x, y, n) 一摞 n 张
// v7.5 回炉：viewBox 收紧到实际包围盒（旧 0 0 250 150 把右侧 loose 钞票裁掉一截）+ 底部接地阴影（不再悬空漂浮）
const bill = (x: number, y: number, key: string) => (
  <g key={key}>
    <polygon points={`${x},${y} ${x + 44},${y - 14} ${x + 72},${y} ${x + 28},${y + 14}`} fill="#3B9A63" />
    <polygon points={`${x + 28},${y + 14} ${x + 72},${y} ${x + 72},${y + 10} ${x + 28},${y + 24}`} fill="#2B7048" />
    <polygon points={`${x},${y} ${x + 28},${y + 14} ${x + 28},${y + 24} ${x},${y + 10}`} fill="#225C3B" />
    <circle cx={x + 36} cy={y + 2} r="5.5" fill="#FFE9A8" stroke="#2B7048" strokeWidth="1.5" />
  </g>
);
const stack = (x: number, y: number, n: number, pre: string) =>
  Array.from({length: n}).map((_, i) => bill(x, y - i * 11, `${pre}${i}`));
const MoneyPile: React.FC = () => (
  <svg viewBox="0 40 270 138" style={{width: '100%', height: '100%'}}>
    <ellipse cx="138" cy="164" rx="122" ry="10" fill="rgba(0,0,0,0.5)" />
    {stack(18, 128, 4, 'a')}
    {stack(86, 122, 6, 'b')}
    {stack(156, 128, 3, 'c')}
    {bill(120, 140, 'loose1')}
    {bill(196, 142, 'loose2')}
  </svg>
);

// ── ① hero 模式（全屏）──
export const DataHalo: React.FC<{e: any}> = ({e}) => {
  const f = useCurrentFrame();
  const dur = e.end - e.start;
  const out = interpolate(f, [dur - 5, dur], [1, 0], clamp);
  const popAt = e.popAt ?? 10;
  const badge2At = e.badge2At ?? null;

  const ringIn = interpolate(f, [4, 18], [0, 1], clamp);
  const lblIn = interpolate(f, [8, 20], [0, 1], clamp);
  const numP = spring({frame: f - popAt, fps: 24, config: {damping: 14, stiffness: 160, mass: 0.9}});
  const b1 = popAt + 14;
  const b1In = interpolate(f, [b1, b1 + 10], [0, 1], clamp);
  const b2In = badge2At == null ? 0 : interpolate(f, [badge2At, badge2At + 10], [0, 1], clamp);
  const pileIn = interpolate(f, [6, 22], [0, 1], clamp);
  const spin = f * 0.5; // 虚线环慢转

  const CEN = {x: 384, y: 520};
  const R = 205;

  return (
    <AbsoluteFill style={{opacity: out, background: '#060A13'}}>
      {/* 实拍 b-roll 底（模糊+压暗+中心遮罩，同 loop 屏底口径） */}
      {e.bgSrc && (
        <AbsoluteFill>
          {/* v7.5：b-roll 再压暗一点——金币背景太亮，把金字主角的对比度吃掉了 */}
          <OffthreadVideo src={staticFile(e.bgSrc)} startFrom={0} muted
            style={{width: '100%', height: '100%', objectFit: 'cover', filter: 'blur(6px) brightness(0.30) saturate(0.80)'}} />
          <AbsoluteFill style={{background: `radial-gradient(circle at 50% 39%, rgba(6,10,19,0.86) 0%, rgba(6,10,19,0.42) 34%, rgba(6,10,19,0.90) 78%)`}} />
        </AbsoluteFill>
      )}

      {/* 发光圆环 */}
      <div style={{position: 'absolute', left: CEN.x - R, top: CEN.y - R, width: R * 2, height: R * 2, opacity: ringIn,
        transform: `scale(${0.94 + 0.06 * ringIn})`}}>
        {/* v7.5：环内金雾降一档（0.17→0.12）——原来环里糊一层光，抢金字主角 */}
        <div style={{position: 'absolute', inset: 0, borderRadius: '50%',
          background: 'radial-gradient(circle, rgba(229,181,75,0.12) 0%, rgba(229,181,75,0.05) 52%, rgba(229,181,75,0.02) 72%, transparent 78%)',
          boxShadow: '0 0 90px rgba(229,181,75,0.18), inset 0 0 60px rgba(229,181,75,0.07)'}} />
        <div style={{position: 'absolute', inset: 0, borderRadius: '50%', border: '2px solid rgba(229,181,75,0.42)'}} />
        <svg viewBox="0 0 410 410" style={{position: 'absolute', inset: 0, width: '100%', height: '100%', transform: `rotate(${spin}deg)`}}>
          <circle cx="205" cy="205" r="196" fill="none" stroke="rgba(229,181,75,0.55)" strokeWidth="3" strokeDasharray="4 26" strokeLinecap="round" />
        </svg>
      </div>

      {/* 环内：EN/CN 标签 + 超大金字（口播说出数时弹） */}
      <div style={{position: 'absolute', left: CEN.x - 200, top: CEN.y - 130, width: 400, textAlign: 'center', opacity: lblIn}}>
        <div style={{fontSize: 20, fontWeight: 700, letterSpacing: 5, color: '#8FA3C8'}}>{e.en ?? ''}</div>
        <div style={{fontSize: 30, fontWeight: 900, letterSpacing: 6, color: '#F5F7FA', marginTop: 10}}>{e.cn ?? ''}</div>
      </div>
      {/* v7.5：金字是绝对主角——84→92，阴影加深一档立住对比（Metal 口径：纯色+textShadow） */}
      <div style={{position: 'absolute', left: CEN.x - 230, top: CEN.y - 30, width: 460, textAlign: 'center',
        opacity: Math.max(0, numP), transform: `scale(${0.8 + 0.2 * numP})`}}>
        <span style={{fontSize: 92, fontWeight: 900, letterSpacing: -2, color: '#F3D789',
          textShadow: '0 0 40px rgba(243,215,137,0.55), 0 6px 14px rgba(0,0,0,0.65)',
          fontVariantNumeric: 'tabular-nums'}}>{e.value ?? ''}</span>
      </div>

      {/* 金句徽章（逐个对位口播）v7.5：补深色投影，亮背景上也读得清 */}
      <div style={{position: 'absolute', left: 0, right: 0, top: 775, textAlign: 'center', opacity: b1In, transform: `translateY(${(1 - b1In) * 12}px)`}}>
        <span style={{fontSize: 26, fontWeight: 900, letterSpacing: 3, color: '#FFD24D', textShadow: '0 0 20px rgba(255,210,77,0.35), 0 2px 10px rgba(0,0,0,0.85)'}}>{e.badge1 ?? ''}</span>
      </div>
      {badge2At != null && (
        <div style={{position: 'absolute', left: 0, right: 0, top: 830, textAlign: 'center', opacity: b2In, transform: `translateY(${(1 - b2In) * 12}px)`}}>
          <span style={{fontSize: 26, fontWeight: 900, letterSpacing: 3, color: '#FFD24D', textShadow: '0 0 20px rgba(255,210,77,0.35), 0 2px 10px rgba(0,0,0,0.85)'}}>{e.badge2 ?? ''}</span>
        </div>
      )}

      {/* 3D 钞票堆（底部）v7.5：260→300 略放大+接地阴影，绿色降饱和不跟金字抢戏；底边 1053 ≤1072 */}
      <div style={{position: 'absolute', left: 384 - 150, top: 900, width: 300, height: 153, opacity: pileIn, transform: `translateY(${(1 - pileIn) * 16}px)`}}>
        <MoneyPile />
      </div>
    </AbsoluteFill>
  );
};

// ── ② chips 模式（底部 2×2 光环芯片，替换单调行列表浮卡；overlay，不遮口播主画面）──
export const HaloChips: React.FC<{e: any}> = ({e}) => {
  const f = useCurrentFrame();
  const dur = e.end - e.start;
  const out = interpolate(f, [dur - 5, dur], [1, 0], clamp);
  const items: {t: string; icon: string; at: number}[] = e.items ?? [];
  //J204（对标美妆教程样本 #3-4）：红底白字卖点标签变体——纯色深红圆角小标签，
  // 侧边位（e.pos=[x,y]，可叠多条），无金环无 icon 无 label；J061 原版样式不动
  if (e.style === 'tag') {
    const [tx, ty] = e.pos ?? [36, 796];
    return (
      <AbsoluteFill style={{opacity: out}}>
        {items.slice(0, 3).map((it, i) => {
          const at = it.at ?? i * 10;
          const p = spring({frame: f - at, fps: 24, config: {damping: 14, stiffness: 200}});
          return (
            <div key={i} style={{position: 'absolute', left: tx, top: ty + i * 84,
              opacity: Math.max(0, p), transform: `scale(${0.8 + 0.2 * p})`, transformOrigin: '0 50%'}}>
              <span style={{display: 'inline-block', padding: '10px 22px', borderRadius: 10,
                background: '#8E3B4A', boxShadow: '0 4px 14px rgba(0,0,0,0.35)',
                fontSize: 30, fontWeight: 900, letterSpacing: 4, color: '#fff'}}>{it.t}</span>
            </div>
          );
        })}
      </AbsoluteFill>
    );
  }
  const lblIn = interpolate(f, [0, 8], [0, 1], clamp);
  const RING = 118;
  return (
    <AbsoluteFill style={{opacity: out}}>
      {/* v7.5：眉标加深色胶囊底——原来直接飘在人脸上，亮背景上几乎读不清 */}
      {e.label && (
        <div style={{position: 'absolute', left: 0, right: 0, top: 548, textAlign: 'center', opacity: lblIn}}>
          <span style={{display: 'inline-block', padding: '7px 24px', borderRadius: 999,
            background: 'rgba(6,10,19,0.62)', border: '1px solid rgba(143,163,200,0.28)',
            fontSize: 22, fontWeight: 800, letterSpacing: 4, color: '#A9BBD8', textShadow: '0 2px 8px rgba(0,0,0,0.7)'}}>{e.label}</span>
        </div>
      )}
      {items.slice(0, 4).map((it, i) => {
        const at = it.at ?? i * 6;
        const p = spring({frame: f - at, fps: 24, config: {damping: 16, stiffness: 150}});
        const cx = i % 2 === 0 ? 254 : 514;
        const cy = 700 + Math.floor(i / 2) * 180;
        return (
          <div key={i} style={{position: 'absolute', left: cx - 120, top: cy - 120, width: 240, height: 250,
            opacity: Math.max(0, p), transform: `scale(${0.86 + 0.14 * p})`}}>
            {/* v7.5：环内加暗色垫底（chip 叠在人脸/亮背景上不再透成噪声），金色只留薄薄一层；图标 52→60 填环 */}
            <div style={{position: 'absolute', left: 120 - RING / 2, top: 0, width: RING, height: RING, borderRadius: '50%',
              background: 'radial-gradient(circle, rgba(6,10,19,0.80) 0%, rgba(6,10,19,0.66) 56%, rgba(6,10,19,0.34) 74%, transparent 77%)',
              border: '2px solid rgba(229,181,75,0.6)', boxShadow: '0 0 30px rgba(229,181,75,0.22), 0 6px 22px rgba(0,0,0,0.45)'}}>
              <div style={{position: 'absolute', inset: 0, borderRadius: '50%',
                background: 'radial-gradient(circle, rgba(229,181,75,0.16) 0%, rgba(229,181,75,0.05) 55%, transparent 74%)'}} />
              <div style={{position: 'absolute', inset: 0, display: 'flex', alignItems: 'center', justifyContent: 'center'}}>
                <Ico k={it.icon} size={60} />
              </div>
            </div>
            <div style={{position: 'absolute', left: 0, right: 0, top: RING + 8, textAlign: 'center',
              fontSize: 26, fontWeight: 900, letterSpacing: 3, color: '#F5F7FA', textShadow: '0 2px 10px rgba(0,0,0,0.85)'}}>{it.t}</div>
          </div>
        );
      })}
    </AbsoluteFill>
  );
};
