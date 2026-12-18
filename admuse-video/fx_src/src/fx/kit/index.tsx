// ─────────────────────────────────────────────────────────────────────
// fx/kit · 字幕字卡·特效渲染体系 v2
// 依据：公开参考片逐镜拆解三层叠加体系 + J010-J024 已验证机制
//   第1层 顶部常驻水印（TopWatermark）
//   第2层 底部逐句字幕（SubtitleTrack，字级同步）
//   第3层 中央大字卡（KeyPointCard：point 知识点 / golden 金句 / product 产品浮卡）
//   特效层 B-roll 叠加（BrollLayer）/ 段间白闪+微冲（FlashLayer）
// 约定：
//   - 所有时间均为「全局秒」（合成坐标系），组件内部转帧
//   - 时间线 JSON 由各工单 build_timeline.py 产出，schema 见 TimelineV2
//   - 组件不写死工单号，跨工单复用
// ─────────────────────────────────────────────────────────────────────
import React from 'react';
import {
  AbsoluteFill,
  Audio,
  Easing,
  Img,
  interpolate,
  OffthreadVideo,
  Sequence,
  spring,
  staticFile,
  useCurrentFrame,
  useVideoConfig,
} from 'vk-fx';

// ── schema ───────────────────────────────────────────────────────────
export type SubLine = {
  g_start: number; // 全局秒
  g_end: number;
  text: string;
  /** 行内高亮词（渲染为主色，其余白），可选 */
  hl?: string;
  /** 本行主色（覆盖 defaultColor），可选 */
  color?: string;
  /** 高亮词颜色（覆盖 hl 默认色），可选 */
  hlColor?: string;
  /** 重点强调行：pop-in 后额外放大到 1.09 + 阴影加强 */
  emph?: boolean;
};

export type KeyPointCard = {
  g_start: number;
  g_end: number;
  variant: 'point' | 'badge' | 'golden' | 'product';
  /** point/badge: 主词；golden: 行数组 [[文本, 颜色], ...]；product: 商品名 */
  text?: string;
  lines?: [string, string][];
  /** point/badge 装饰角标（✦ / ☺ / ▲ 等），可选 */
  deco?: string;
  /** badge 底色（默认 #D93A2B 红底），point 描边色（默认 #FFB300 橙黄） */
  color?: string;
  /** product 专用 */
  image?: string;
  tagline?: string;
  cta?: string;
};

export type BrollItem = {
  id: string;
  src: string; // staticFile 相对路径（public/ 下）
  g_start: number;
  g_end: number;
  /** 左下角来源角标，可选 */
  credit?: string;
  /** 叠加不透明度（默认 1 = 全屏插片；0.9 以下为半透垫片） */
  opacity?: number;
};

export type Dip = { t: number; alpha: number; frames?: number };

export type SfxCue = {
  src: string; // 绝对路径或 staticFile 相对路径
  /** 播放起点（已扣除峰值偏移） */
  at: number;
  gain: number;
};

export type Watermark = { text: string };

export type TimelineV2 = {
  job: string;
  fps: number;
  width: number;
  height: number;
  total_frames: number;
  total_dur: number;
  // 主线（整数帧 piece 序列）
  segsrc: string[];
  flat: { at: number; from: number; dur: number; si: number }[];
  // 三层叠加
  subs: SubLine[];
  cards: KeyPointCard[];
  watermark?: Watermark;
  brolls: BrollItem[];
  dips: Dip[];
  audio: SfxCue[];
  bgm?: { src: string; gain: number; fade_out: number };
};

// 按最长行/可用宽度自适应字号（防换行）
const fitFont = (base: number, chars: number, availPx: number, min = 30) =>
  Math.max(min, Math.min(base, Math.floor(availPx / Math.max(1, chars))))

// ── 内部工具 ─────────────────────────────────────────────────────────
const FONT = 'NotoSansSC';

const useLocal = (gStart: number, gEnd: number) => {
  const frame = useCurrentFrame();
  const { fps } = useVideoConfig();
  const a = gStart * fps;
  const b = gEnd * fps;
  return { frame, fps, local: frame - a, durF: Math.max(1, Math.round(b - a)), active: frame >= a && frame <= b };
};

const popIn = (local: number, fps: number, stiffness = 220) =>
  spring({ frame: local, fps, config: { damping: 15, stiffness, mass: 0.55 } });

// ── 第1层：顶部常驻水印 ──────────────────────────────────────────────
export const TopWatermark: React.FC<{ text: string }> = ({ text }) => {
  const { height: H } = useVideoConfig();
  return (
    <AbsoluteFill style={{ justifyContent: 'flex-start', alignItems: 'center', pointerEvents: 'none' }}>
      <div
        style={{
          marginTop: H * 0.035,
          fontFamily: FONT,
          fontWeight: 500,
          fontSize: 26,
          letterSpacing: 2,
          color: 'rgba(255,255,255,0.82)',
          textShadow: '0 1px 4px rgba(0,0,0,0.55)',
        }}
      >
        {text}
      </div>
    </AbsoluteFill>
  );
};

// ── 第2层：底部逐句字幕 ──────────────────────────────────────────────
export const SubtitleTrack: React.FC<{
  subs: SubLine[];
  bottom?: number;
  fontSize?: number;
  /** 全部行的默认主色（未指定 sub.color 时生效）；默认白字黑边 */
  defaultColor?: string;
  /** 行内高亮词的默认色；默认黄 */
  defaultHlColor?: string;
}> = ({
  subs,
  bottom = 0.16,
  fontSize = 46,
  defaultColor = '#FFFFFF',
  defaultHlColor = '#FFD24D',
}) => {
  const { height: H } = useVideoConfig();
  return (
    <>
      {subs.map((s, i) => (
        <SubtitleLine key={i} sub={s} bottom={bottom} fontSize={fontSize} containerH={H}
          baseColor={s.color ?? defaultColor} hlColor={s.hlColor ?? defaultHlColor} />
      ))}
    </>
  );
};

const SubtitleLine: React.FC<{
  sub: SubLine;
  bottom: number;
  fontSize: number;
  containerH: number;
  baseColor: string;
  hlColor: string;
}> = ({ sub, bottom, fontSize, containerH, baseColor, hlColor }) => {
  const { fps, local, durF, active } = useLocal(sub.g_start, sub.g_end);
  if (!active) return null;
  const pop = popIn(local, fps, 260);
  // 重点强调行：落定后再缓升到 1.09，普通行落定在 1.0
  const boost = interpolate(local, [0, durF * 0.45], [0, 1], {
    extrapolateRight: 'clamp',
  });
  const emphScale = sub.emph ? 1 + 0.09 * boost : 1;
  const scale = interpolate(pop, [0, 1], [0.92, 1]) * emphScale;
  const fadeOut = interpolate(local, [durF - 3, durF], [1, 0], {
    extrapolateLeft: 'clamp',
    extrapolateRight: 'clamp',
  });
  // 高亮词拆分
  let parts: { t: string; hl: boolean }[] = [{ t: sub.text, hl: false }];
  if (sub.hl && sub.text.includes(sub.hl)) {
    const [pre, post] = sub.text.split(sub.hl);
    parts = [
      ...(pre ? [{ t: pre, hl: false }] : []),
      { t: sub.hl, hl: true },
      ...(post ? [{ t: post, hl: false }] : []),
    ];
  }
  return (
    <AbsoluteFill
      style={{
        justifyContent: 'flex-end',
        alignItems: 'center',
        paddingBottom: containerH * bottom,
        pointerEvents: 'none',
      }}
    >
      <div
        style={{
          transform: `scale(${scale})`,
          opacity: fadeOut,
          fontFamily: FONT,
          fontWeight: 700,
          fontSize,
          lineHeight: 1.32,
          textAlign: 'center',
          maxWidth: '88%',
          whiteSpace: 'pre-wrap',
        }}
      >
        {parts.map((p, i) => (
          <span
            key={i}
            style={{
              color: p.hl ? hlColor : baseColor,
              WebkitTextStroke: sub.emph && p.hl ? '2.8px #000' : '2.2px #000',
              paintOrder: 'stroke fill',
              textShadow: '0 3px 8px rgba(0,0,0,0.6)',
            }}
          >
            {p.t}
          </span>
        ))}
      </div>
    </AbsoluteFill>
  );
};

// ── 第3层：中央大字卡 ────────────────────────────────────────────────
export const KeyPointCardLayer: React.FC<{ cards: KeyPointCard[] }> = ({ cards }) => (
  <>
    {cards.map((c, i) => (
      <KeyPointCardView key={i} card={c} />
    ))}
  </>
);

const KeyPointCardView: React.FC<{ card: KeyPointCard }> = ({ card }) => {
  const { fps, local, durF, active } = useLocal(card.g_start, card.g_end);
  if (!active) return null;
  const pop = popIn(local, fps, 190);
  const exit = interpolate(local, [durF - 4, durF], [1, 0], {
    extrapolateLeft: 'clamp',
    extrapolateRight: 'clamp',
  });
  const scale = interpolate(pop, [0, 1], [0.55, 1], { easing: Easing.out(Easing.back(1.6)) });
  const base: React.CSSProperties = {
    transform: `scale(${scale})`,
    opacity: exit,
    fontFamily: FONT,
    fontWeight: 900,
  };
  return (
    <AbsoluteFill style={{ alignItems: 'center', justifyContent: 'center', pointerEvents: 'none' }}>
      {card.variant === 'point' && <PointCard card={card} style={base} />}
      {card.variant === 'badge' && <BadgeCard card={card} style={base} />}
      {card.variant === 'golden' && <GoldenCard card={card} style={base} />}
      {card.variant === 'product' && <ProductCard card={card} style={base} />}
    </AbsoluteFill>
  );
};

// point：知识点大字（橙黄描边白字 + 装饰），参考片 #5「凤梨」式
const PointCard: React.FC<{ card: KeyPointCard; style: React.CSSProperties }> = ({ card, style }) => {
  const color = card.color ?? '#FFB300';
  const { height: H, width: W } = useVideoConfig();
  const fs = fitFont(108, (card.text ?? '').length + 1, W * 0.9, 60);
  return (
    <div style={{ ...style, position: 'relative', marginBottom: H * 0.08, textAlign: 'center', whiteSpace: 'nowrap' }}>
      {card.deco && (
        <div
          style={{
            position: 'absolute',
            top: -34,
            right: -44,
            fontSize: 52,
            transform: 'rotate(14deg)',
            filter: 'drop-shadow(0 2px 4px rgba(0,0,0,0.45))',
          }}
        >
          {card.deco}
        </div>
      )}
      <span
        style={{
          fontSize: fs,
          color: '#FFFFFF',
          WebkitTextStroke: `${Math.round(fs * 0.09)}px ${color}`,
          paintOrder: 'stroke fill',
          textShadow: `0 6px 18px rgba(0,0,0,0.55), 0 2px 0 ${color}`,
          letterSpacing: fs * 0.04,
        }}
      >
        {card.text}
      </span>
    </div>
  );
};

// badge：红底黄边圆角块（参考片 #9「菠萝科」式）
const BadgeCard: React.FC<{ card: KeyPointCard; style: React.CSSProperties }> = ({ card, style }) => {
  const color = card.color ?? '#D93A2B';
  const { height: H, width: W } = useVideoConfig();
  const fs = fitFont(76, (card.text ?? '').length + 1, W * 0.82);
  return (
    <div style={{ ...style, position: 'relative', marginBottom: H * 0.08 }}>
      <div
        style={{
          background: color,
          border: '6px solid #FFC93C',
          borderRadius: 18,
          padding: `16px ${Math.round(fs * 0.5)}px`,
          boxShadow: '0 8px 24px rgba(0,0,0,0.45)',
          whiteSpace: 'nowrap',
        }}
      >
        <span style={{ fontSize: fs, color: '#FFF6E3', letterSpacing: fs * 0.08 }}>{card.text}</span>
      </div>
      {card.deco && (
        <div style={{ position: 'absolute', top: -40, right: -30, fontSize: 48, transform: 'rotate(12deg)' }}>
          {card.deco}
        </div>
      )}
    </div>
  );
};

// golden：金句卡（黑底 scrim + 白/黄双色行），J024 htmlfx 金句卡移植
const GoldenCard: React.FC<{ card: KeyPointCard; style: React.CSSProperties }> = ({ card, style }) => {
  const { fps, local } = useLocal(card.g_start, card.g_end);
  const { width: W } = useVideoConfig();
  const scrim = interpolate(popIn(local, fps, 140), [0, 1], [0, 0.72]);
  const lines = card.lines ?? [];
  const maxLen = Math.max(1, ...lines.map(([t]) => t.length));
  const fs = fitFont(62, maxLen, W * 0.86, 40);
  return (
    <AbsoluteFill style={{ alignItems: 'center', justifyContent: 'center' }}>
      <AbsoluteFill style={{ background: '#000', opacity: scrim }} />
      <div style={{ ...style, textAlign: 'center', padding: '0 40px' }}>
        {lines.map(([t, c], i) => (
          <div
            key={i}
            style={{
              fontSize: fs,
              lineHeight: 1.5,
              whiteSpace: 'nowrap',
              color: c === 'yellow' ? '#FFD24D' : '#FFFFFF',
              WebkitTextStroke: '1.4px rgba(0,0,0,0.8)',
              paintOrder: 'stroke fill',
              letterSpacing: fs * 0.04,
            }}
          >
            {t}
          </div>
        ))}
      </div>
    </AbsoluteFill>
  );
};

// product：产品浮卡（商品图 + 名 + tagline + CTA），底部上浮式
const ProductCard: React.FC<{ card: KeyPointCard; style: React.CSSProperties }> = ({ card, style }) => {
  const { height: H, width: W } = useVideoConfig();
  const cta = card.cta ?? '';
  const ctaW = cta ? Math.max(120, cta.length * 34 + 52) : 0;
  const nameFs = fitFont(38, (card.text ?? '').length, W * 0.62 - 132 - 44 - ctaW, 28);
  return (
    <div
      style={{
        ...style,
        position: 'absolute',
        bottom: H * 0.055,
        left: 44,
        right: 44,
        display: 'flex',
        alignItems: 'center',
        gap: 20,
        background: 'rgba(20,14,8,0.86)',
        border: '3px solid #E8B04B',
        borderRadius: 20,
        padding: '14px 20px',
        boxShadow: '0 10px 30px rgba(0,0,0,0.5)',
      }}
    >
      {card.image && (
        <Img
          src={staticFile(card.image)}
          style={{ width: 120, height: 120, objectFit: 'cover', borderRadius: 14, flexShrink: 0 }}
        />
      )}
      <div style={{ flex: 1, minWidth: 0 }}>
        <div
          style={{
            fontSize: nameFs,
            fontWeight: 800,
            color: '#FFF3D6',
            lineHeight: 1.2,
            whiteSpace: 'nowrap',
            overflow: 'hidden',
            textOverflow: 'ellipsis',
          }}
        >
          {card.text}
        </div>
        {card.tagline && (
          <div style={{ fontSize: 26, color: '#FFC93C', marginTop: 8, fontWeight: 700, whiteSpace: 'nowrap' }}>
            {card.tagline}
          </div>
        )}
      </div>
      {cta && (
        <div
          style={{
            flexShrink: 0,
            background: 'linear-gradient(135deg,#FF9A3C,#FF5E3A)',
            borderRadius: 999,
            padding: '10px 24px',
            fontSize: 30,
            fontWeight: 900,
            color: '#FFF',
            whiteSpace: 'nowrap',
            boxShadow: '0 4px 12px rgba(255,94,58,0.45)',
          }}
        >
          {cta}
        </div>
      )}
    </div>
  );
};

// ── 特效层：B-roll 叠加 ──────────────────────────────────────────────
export const BrollLayer: React.FC<{ brolls: BrollItem[] }> = ({ brolls }) => {
  const { fps } = useVideoConfig();
  return (
    <>
      {brolls.map((b, i) => (
        <Sequence
          key={b.id ?? i}
          from={Math.round(b.g_start * fps)}
          durationInFrames={Math.max(1, Math.round((b.g_end - b.g_start) * fps))}
          name={`broll-${b.id}`}
        >
          <BrollClip b={b} />
        </Sequence>
      ))}
    </>
  );
};

const BrollClip: React.FC<{ b: BrollItem }> = ({ b }) => {
  const frame = useCurrentFrame();
  const { fps } = useVideoConfig();
  const durF = Math.round((b.g_end - b.g_start) * fps);
  if (frame < 0 || frame >= durF) return null;
  const fadeIn = interpolate(frame, [0, 6], [0, 1], { extrapolateLeft: 'clamp', extrapolateRight: 'clamp' });
  const fadeOut = interpolate(frame, [durF - 6, durF], [1, 0], { extrapolateLeft: 'clamp', extrapolateRight: 'clamp' });
  const scale = interpolate(frame, [0, durF], [1.06, 1.0], { extrapolateLeft: 'clamp', extrapolateRight: 'clamp' });
  return (
    <AbsoluteFill style={{ opacity: Math.min(fadeIn, fadeOut) * (b.opacity ?? 1) }}>
      <AbsoluteFill style={{ transform: `scale(${scale})` }}>
        <OffthreadVideo src={staticFile(b.src)} startFrom={0} muted />
      </AbsoluteFill>
      {b.credit && (
        <div
          style={{
            position: 'absolute',
            left: 24,
            bottom: 24,
            fontFamily: FONT,
            fontSize: 22,
            color: 'rgba(255,255,255,0.75)',
            textShadow: '0 1px 3px rgba(0,0,0,0.7)',
          }}
        >
          {b.credit}
        </div>
      )}
    </AbsoluteFill>
  );
};

// ── 特效层：段间白闪 + 微冲（punch-in）───────────────────────────────
export const FlashLayer: React.FC<{ dips: Dip[] }> = ({ dips }) => (
  <>
    {dips.map((d, i) => (
      <FlashOne key={i} dip={d} />
    ))}
  </>
);

const FlashOne: React.FC<{ dip: Dip }> = ({ dip }) => {
  const frame = useCurrentFrame();
  const { fps } = useVideoConfig();
  const frames = dip.frames ?? 2;
  const f = dip.t * fps;
  if (frame < f - 3 || frame > f + frames + 2) return null;
  const opacity = interpolate(frame, [f - 3, f, f + frames + 2], [0, dip.alpha, 0], {
    extrapolateLeft: 'clamp',
    extrapolateRight: 'clamp',
  });
  return <AbsoluteFill style={{ background: '#FFF7E8', opacity }} />;
};

/** 主线包一层：在 dip 时刻做 1.0→1.035→1.0 的 punch-in */
export const PunchIn: React.FC<{ dips: Dip[]; children: React.ReactNode }> = ({ dips, children }) => {
  const frame = useCurrentFrame();
  const { fps } = useVideoConfig();
  let scale = 1.0;
  for (const d of dips) {
    const f = d.t * fps;
    if (frame >= f - 3 && frame <= f + 4) {
      scale = interpolate(frame, [f - 3, f, f + 4], [1.0, 1.035, 1.0], {
        extrapolateLeft: 'clamp',
        extrapolateRight: 'clamp',
      });
    }
  }
  return <AbsoluteFill style={{ transform: `scale(${scale})` }}>{children}</AbsoluteFill>;
};

// ── 音频：SFX 队列 + BGM ─────────────────────────────────────────────
export const SfxTrack: React.FC<{ cues: SfxCue[] }> = ({ cues }) => (
  <>
    {cues.map((c, i) => (
      <Sequence key={i} from={Math.max(0, Math.round(c.at * 24))} durationInFrames={24 * 2} name={`sfx-${i}`}>
        <Audio src={staticFile(c.src)} volume={c.gain} />
      </Sequence>
    ))}
  </>
);

export const BgmTrack: React.FC<NonNullable<TimelineV2['bgm']> & { totalDur: number }> = ({
  src,
  gain,
  fade_out,
  totalDur,
}) => {
  const { fps } = useVideoConfig();
  const fadeFrom = (totalDur - fade_out) * fps;
  return (
    <Audio
      src={staticFile(src)}
      volume={(f) =>
        f < fadeFrom
          ? gain
          : gain * interpolate(f, [fadeFrom, totalDur * fps], [1, 0], {
              extrapolateLeft: 'clamp',
              extrapolateRight: 'clamp',
            })
      }
    />
  );
};
