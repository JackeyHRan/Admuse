import React from 'react';
import {AbsoluteFill, interpolate, spring, useCurrentFrame, useVideoConfig} from 'vk-fx';

// J038-1 专用扩展卡：quote（引用卡）/ split（左右分屏对比）/ stack（症状卡堆叠拆解）
export const J0411C = {
  paper: '#F3EFE4', ink: '#16110D', yellow: '#FFD24D', red: '#DA563F',
  green: '#2E8B72', gray: '#8FA6A0', dim: '#5A5048',
};
const FONT = 'NotoSansSC';
const FONT_BIG = 'J0411Big';
const clamp = {extrapolateLeft: 'clamp' as const, extrapolateRight: 'clamp' as const};
const useLocal = (a: number, b: number) => {
  const frame = useCurrentFrame(); const {fps} = useVideoConfig();
  return {frame, fps, local: frame - a * fps, durF: Math.max(1, Math.round((b - a) * fps)),
          active: frame >= a * fps && frame <= b * fps};
};
const pop = (local: number, fps: number, stiffness = 200) =>
  spring({frame: local, fps, config: {damping: 14, stiffness, mass: 0.55}});

// ── quote：顶部引用条 +「广告原话」角标（第一帧即可出现，不挡脸）──
export const QuoteCard: React.FC<{text: string; tag?: string; g_start: number; g_end: number}> = ({text, tag, g_start, g_end}) => {
  const {fps, local, durF, active} = useLocal(g_start, g_end);
  const {width: W} = useVideoConfig();
  if (!active) return null;
  const p = pop(local, fps, 240);
  const out = interpolate(local, [durF - 4, durF], [1, 0], clamp);
  // 按「可容两行」预算字号，避免最后一个字孤字换行；上限 38 保证 15-16 字也排得开
  const fs = Math.max(28, Math.min(38, Math.floor((W * 0.80 * 2) / Math.max(1, text.length))));
  return (
    <AbsoluteFill style={{justifyContent: 'flex-start', alignItems: 'center', pointerEvents: 'none'}}>
      <div style={{
        position: 'relative',
        marginTop: 196, width: '92%', transform: `translateY(${(1 - p) * -40}px)`, opacity: out,
        background: 'rgba(18,13,10,0.88)', border: `3px solid ${J0411C.red}`, borderRadius: 10,
        padding: '16px 22px 18px', boxShadow: '0 8px 26px rgba(0,0,0,0.5)',
      }}>
        <div style={{
          position: 'absolute', top: -22, left: 16, background: J0411C.red, color: '#fff',
          fontFamily: FONT, fontSize: 24, fontWeight: 800, padding: '3px 14px', borderRadius: 5, letterSpacing: 2,
        }}>{tag ?? '长辈的说法'}</div>
        <div style={{fontFamily: FONT, fontSize: fs, fontWeight: 700, color: '#F2E7D5', lineHeight: 1.35, textAlign: 'center'}}>
          {text}
        </div>
      </div>
    </AbsoluteFill>
  );
};

// ── split：左右分屏价签（货架方案 ¥??? / 你嘴里 ¥0）──
export const SplitCard: React.FC<{left: string[]; right: string[]; sub?: string; g_start: number; g_end: number}> = ({left, right, sub, g_start, g_end}) => {
  const {fps, local, durF, active} = useLocal(g_start, g_end);
  if (!active) return null;
  const p = pop(local, fps, 180);
  const out = interpolate(local, [durF - 4, durF], [1, 0], clamp);
  const leftX = interpolate(p, [0, 1], [-420, 0]);
  const rightX = interpolate(p, [0, 1], [420, 0]);
  const panel = (side: 'L' | 'R') => {
    const [label, price] = side === 'L' ? left : right;
    const hot = side === 'R';
    return (
      <div style={{
        flex: 1, margin: '0 10px', padding: '28px 12px 34px', borderRadius: 16,
        background: hot ? 'rgba(46,139,114,0.92)' : 'rgba(24,18,14,0.9)',
        border: `4px solid ${hot ? J0411C.yellow : J0411C.dim}`, textAlign: 'center',
        boxShadow: '0 10px 30px rgba(0,0,0,0.5)', transform: `translateX(${side === 'L' ? leftX : rightX}px)`, opacity: out,
      }}>
        <div style={{fontFamily: FONT, fontSize: 34, fontWeight: 700, color: hot ? '#EAF6F1' : '#C9BFB2'}}>{label}</div>
        <div style={{fontFamily: FONT_BIG, fontSize: hot ? 96 : 78, fontWeight: 900, color: hot ? J0411C.yellow : '#E0553A', marginTop: 6, textShadow: '0 4px 14px rgba(0,0,0,0.5)'}}>{price}</div>
      </div>
    );
  };
  return (
    <AbsoluteFill style={{justifyContent: 'center', alignItems: 'center', pointerEvents: 'none'}}>
      <div style={{width: '94%', display: 'flex', alignItems: 'stretch', opacity: p}}>
        {panel('L')}{panel('R')}
      </div>
      <div style={{fontFamily: FONT, fontSize: 30, color: '#EFE3D2', marginTop: 22, fontWeight: 700, textShadow: '0 2px 8px #000', opacity: out}}>
        {sub ?? ''}
      </div>
    </AbsoluteFill>
  );
};

// ── stack：三张阶梯卡依次砸入 → 整组变灰打红叉 → 结论 ──
export const StackCard: React.FC<{items: string[]; text?: string; g_start: number; g_end: number}> = ({items, text, g_start, g_end}) => {
  const {fps, local, durF, active} = useLocal(g_start, g_end);
  if (!active) return null;
  const step = Math.max(8, Math.round(fps * 0.42));
  const allIn = step * items.length;
  const grey = interpolate(local, [allIn + 4, allIn + 12], [0, 1], clamp);
  const xOn = interpolate(local, [allIn + 10, allIn + 20], [0, 1], clamp);
  const out = interpolate(local, [durF - 4, durF], [1, 0], clamp);
  const verdict = interpolate(local, [allIn + 22, allIn + 34], [0, 1], clamp);
  return (
    <AbsoluteFill style={{justifyContent: 'center', alignItems: 'center', pointerEvents: 'none', opacity: out}}>
      <div style={{position: 'relative'}}>
        {items.map((it, i) => {
          const lp = local - i * step;
          const p = pop(Math.max(-6, lp), fps, 320);
          const sc = interpolate(p, [0, 1], [1.5, 1]);
          return (
            <div key={i} style={{
              transform: `scale(${sc})`, margin: '0 0 16px', textAlign: 'center',
              filter: `grayscale(${grey})`, opacity: interpolate(p, [0, 1], [0, 1], clamp),
            }}>
              <span style={{
                display: 'inline-block', fontFamily: FONT, fontSize: 56, fontWeight: 800,
                color: '#F6EEDF', background: 'rgba(20,15,11,0.86)', border: `3px solid ${J0411C.dim}`,
                borderRadius: 10, padding: '10px 26px', transform: `rotate(${i % 2 ? 1.2 : -1.2}deg)`,
                WebkitTextStroke: '1px rgba(0,0,0,0.5)', paintOrder: 'stroke fill',
              }}>{it}</span>
            </div>
          );
        })}
        {xOn > 0 && (
          <AbsoluteFill style={{justifyContent: 'center', alignItems: 'center', opacity: xOn}}>
            <svg width="300" height="300" viewBox="0 0 100 100">
              <line x1="14" y1="14" x2="86" y2="86" stroke={J0411C.red} strokeWidth="9" strokeLinecap="round"/>
              <line x1="86" y1="14" x2="14" y2="86" stroke={J0411C.red} strokeWidth="9" strokeLinecap="round"/>
            </svg>
          </AbsoluteFill>
        )}
      </div>
      {text && verdict > 0 && (
        <div style={{
          marginTop: 12, fontFamily: FONT_BIG, fontSize: 62, fontWeight: 900, color: J0411C.yellow,
          WebkitTextStroke: '4px #1A120C', paintOrder: 'stroke fill', opacity: verdict,
          transform: `scale(${interpolate(verdict, [0, 1], [0.8, 1])})`,
        }}>{text}</div>
      )}
    </AbsoluteFill>
  );
};

// ── 左侧竖排常驻标识 ──
export const SideMark: React.FC<{text: string}> = ({text}) => {
  const {height: H} = useVideoConfig();
  return (
    <div style={{
      position: 'absolute', left: 26, top: H * 0.30, fontFamily: FONT, fontSize: 25,
      fontWeight: 700, color: 'rgba(255,255,255,0.94)', letterSpacing: 3,
      writingMode: 'vertical-rl', textShadow: '0 2px 8px rgba(0,0,0,0.8)',
      borderLeft: `4px solid ${J0411C.yellow}`, paddingLeft: 12,
    }}>{text}</div>
  );
};

// ═════════════════ J041-3 新装置（退休审批叙事，5 组件）═════════════════
// 组件在事件 Sequence 内渲染：useCurrentFrame() 即事件内本地帧。

// ── petition：退休申请书（B 段）。红头公文，字段逐条打字，「没有年假」红字 ──
// fields: rows: [{k,v,hot?}]，at: number[]（各字段本地帧）
export const PetitionCard: React.FC<{e: any}> = ({e}) => {
  const f = useCurrentFrame();
  const {fps} = useVideoConfig();
  const dur = (e.end - e.start) / fps;
  const out = interpolate(f, [dur * fps - 4, dur * fps], [1, 0], clamp);
  const rows: any[] = e.rows ?? []; const at: number[] = e.at ?? rows.map((_p: any, i: number) => i * 16);
  const appear = pop(f, fps, 220);
  return (
    <AbsoluteFill style={{pointerEvents: 'none'}}>
      <div style={{
        position: 'absolute', left: 40, top: 430, width: 470, opacity: out,
        transform: `rotate(-2.4deg) scale(${interpolate(appear,[0,1],[0.72,1])})`,
        background: '#F2ECDD', borderRadius: 4, boxShadow: '0 14px 34px rgba(0,0,0,0.5)',
        border: '2px solid #C9BFA9', padding: '20px 30px 30px',
      }}>
        <div style={{textAlign:'center',fontSize:52,fontWeight:900,color:'#B8402F',letterSpacing:8}}>退休申请书</div>
        <div style={{height:4,background:'#B8402F',opacity:0.8,margin:'10px 0 22px'}}/>
        {rows.map((r, i) => {
          if (f < (at[i] ?? 0)) return null;
          const lp = pop(f - (at[i] ?? 0), fps, 300);
          return (
            <div key={i} style={{marginBottom: i < rows.length - 1 ? 16 : 0, minHeight: 56,
              opacity: interpolate(lp,[0,1],[0,1],clamp), transform:`translateX(${interpolate(lp,[0,1],[-40,0])}px)`}}>
              <div style={{fontSize:22,color:'#8B7F68',letterSpacing:4,marginBottom:4}}>{r.k}：</div>
              <div style={{fontSize: r.hot ? 38 : 34, fontWeight: 900, color: r.hot ? '#B8402F' : '#3A3128', letterSpacing: 1, lineHeight:1.3}}>{r.v}</div>
            </div>
          );
        })}
      </div>
    </AbsoluteFill>
  );
};

// ── appraisal：鉴定单（C 段）。表格三行，结论行黄底+「诊」红章 ──
// fields: rows: [{k,v,hot?}]，at: number[]，sealAt: number
export const AppraisalCard: React.FC<{e: any}> = ({e}) => {
  const f = useCurrentFrame();
  const {fps} = useVideoConfig();
  const dur = (e.end - e.start) / fps;
  const out = interpolate(f, [dur * fps - 4, dur * fps], [1, 0], clamp);
  const rows: any[] = e.rows ?? []; const at: number[] = e.at ?? rows.map((_p: any, i: number) => i * 18);
  const sealAt: number = e.sealAt ?? 9999;
  const appear = pop(f, fps, 220);
  return (
    <AbsoluteFill style={{pointerEvents: 'none'}}>
      <div style={{
        position: 'absolute', right: 36, top: 402, width: 430, opacity: out,
        transform: `rotate(1.8deg) scale(${interpolate(appear,[0,1],[0.75,1])})`,
        background: '#F0EADB', borderRadius: 6, boxShadow: '0 14px 34px rgba(0,0,0,0.5)',
        border: '2px solid #C9BFA9', padding: '22px 28px 28px',
      }}>
        <div style={{display:'flex',justifyContent:'space-between',alignItems:'baseline',borderBottom:'3px solid #8B7F68',paddingBottom:10,marginBottom:14}}>
          <span style={{fontSize:32,fontWeight:900,color:'#3A3128',letterSpacing:8}}>鉴 定 单</span>
          <span style={{fontSize:19,color:'#8B7F68',letterSpacing:2}}>中医坐堂 · 诊室</span>
        </div>
        {rows.map((r, i) => {
          if (f < (at[i] ?? 0)) return null;
          const lp = pop(f - (at[i] ?? 0), fps, 300);
          const hot = !!r.hot;
          return (
            <div key={i} style={{display:'flex',alignItems:'center',gap:16,padding:'10px 12px',marginBottom:8,
              border: hot ? `3px solid #C98A12` : 'none', borderRadius: 8,
              background: hot ? 'rgba(201,138,18,0.14)' : 'transparent',
              opacity: interpolate(lp,[0,1],[0,1],clamp), transform:`translateX(${interpolate(lp,[0,1],[40,0])}px)`}}>
              <span style={{fontSize:24,color:'#7A6F5C',letterSpacing:3,flexShrink:0,width:104}}>{r.k}</span>
              <span style={{fontSize: hot ? 36 : 31, fontWeight: 900, color: hot ? '#8A5A08' : '#3A3128', letterSpacing: 1}}>{r.v}</span>
            </div>
          );
        })}
        {f >= sealAt && (
          <div style={{position:'absolute',right:34,bottom:26,display:'flex',alignItems:'center',justifyContent:'center',
            width:84,height:84,borderRadius:'50%',border:'5px solid #B8402F',transform:`rotate(-12deg) scale(${interpolate(pop(f-sealAt,fps,340),[0,1],[1.9,1])})`,
            color:'#B8402F',fontSize:48,fontWeight:900,opacity:0.92,boxShadow:'inset 0 0 0 2px rgba(184,64,47,0.35)'}}>诊</div>
        )}
      </div>
    </AbsoluteFill>
  );
};

// ── sponge：海绵卡（D 段）。学名交底：湿硬/干软双色＋白膜＋「干放了半年」变灰 ──
// fields: at: [atTitle, atWetDry, atWhite]，dryAt: number（「干放了半年」起变灰）
export const SpongeCard: React.FC<{e: any}> = ({e}) => {
  const f = useCurrentFrame();
  const {fps} = useVideoConfig();
  const dur = (e.end - e.start) / fps;
  const out = interpolate(f, [dur * fps - 4, dur * fps], [1, 0], clamp);
  const at: number[] = e.at ?? [0, 14, 30];
  const dryAt: number = e.dryAt ?? 9999;
  const appear = pop(f, fps, 220);
  const grey = interpolate(f, [dryAt, dryAt + 10], [0, 1], clamp);
  const cell = (label: string, val: string, color: string, bg: string, on: boolean) => (
    <div style={{flex:1, textAlign:'center', padding:'14px 6px 16px', borderRadius:10,
      background: bg, border:'3px solid rgba(0,0,0,0.25)', opacity: on ? 1 : 0.18,
      filter: `grayscale(${on ? 0 : grey})`,
      transform: on ? 'none' : `scale(${interpolate(grey,[0,1],[1,0.94])})`}}>
      <div style={{fontSize:24,fontWeight:800,color:color,letterSpacing:5,marginBottom:6}}>{label}</div>
      <div style={{fontSize:44,fontWeight:900,color:color,letterSpacing:2}}>{val}</div>
    </div>
  );
  return (
    <AbsoluteFill style={{pointerEvents: 'none'}}>
      <div style={{
        position: 'absolute', left: 44, top: 500, width: 500, opacity: out,
        transform: `rotate(-2deg) scale(${interpolate(appear,[0,1],[0.75,1])})`,
        background: '#F0EADB', borderRadius: 8, boxShadow: '0 14px 34px rgba(0,0,0,0.5)',
        border: '2px solid #C9BFA9', padding: '22px 26px 26px',
      }}>
        <div style={{display:'flex',alignItems:'baseline',gap:14,marginBottom:16,borderBottom:'3px solid #8B7F68',paddingBottom:12}}>
          <span style={{fontSize:38,fontWeight:900,color:'#3A3128',letterSpacing:4}}>海绵体</span>
          <span style={{fontSize:30,fontWeight:900,color:'#B8402F',letterSpacing:2}}>＝ 海绵</span>
        </div>
        <div style={{display:'flex',gap:14,marginBottom:16,opacity: f >= at[1] ? 1 : 0}}>
          {cell('湿 了', '硬', '#8A5A08', 'rgba(201,138,18,0.16)', true)}
          {cell('干 了', '软', '#5A5048', 'rgba(90,80,72,0.12)', f < dryAt)}
        </div>
        <div style={{opacity: f >= at[2] ? 1 : 0, transform:`translateY(${interpolate(pop(Math.max(0,f-at[2]),fps,280),[0,1],[-18,0])}px)`}}>
          <div style={{fontSize:26,fontWeight:800,color:'#3A3128',letterSpacing:3,marginBottom:6}}>外面包着一层：白膜</div>
          <div style={{fontSize:22,color:'#8B7F68',letterSpacing:4}}>（白的，膜。名字起得很老实。）</div>
        </div>
      </div>
    </AbsoluteFill>
  );
};

// ── handover：交接清单（E 段）。三行逐条打勾 ──
// fields: items: [{text,small?}]，at: number[]（逐行本地帧）
export const HandoverList: React.FC<{e: any}> = ({e}) => {
  const f = useCurrentFrame();
  const {fps} = useVideoConfig();
  const dur = (e.end - e.start) / fps;
  const out = interpolate(f, [dur * fps - 4, dur * fps], [1, 0], clamp);
  const items: any[] = e.items ?? []; const at: number[] = e.at ?? items.map((_p: any, i: number) => i * 16);
  const appear = pop(f, fps, 220);
  return (
    <AbsoluteFill style={{pointerEvents: 'none'}}>
      <div style={{
        position: 'absolute', left: 40, top: 470, width: 452, opacity: out,
        transform: `rotate(-1.6deg) scale(${interpolate(appear,[0,1],[0.75,1])})`,
        background: '#F5F1E8', borderRadius: 6, boxShadow: '0 14px 34px rgba(0,0,0,0.5)',
        border: '2px solid #C9BFA9', padding: '20px 26px 26px',
      }}>
        <div style={{display:'flex',justifyContent:'space-between',alignItems:'baseline',borderBottom:'3px solid #8B7F68',paddingBottom:10,marginBottom:14}}>
          <span style={{fontSize:32,fontWeight:900,color:'#3A3128',letterSpacing:8}}>交接清单</span>
          <span style={{fontSize:19,color:'#8B7F68',letterSpacing:2}}>申请人：肾</span>
        </div>
        {items.map((it, i) => {
          const on = f >= (at[i] ?? 0);
          const lp = pop(f - (at[i] ?? 0), fps, 320);
          const tick = interpolate(f - (at[i] ?? 0), [0, 5], [0, 1], clamp);
          return (
            <div key={i} style={{display:'flex',alignItems:'center',gap:16,padding:'12px 0',
              borderTop: i>0 ? '2px dashed #B5AA92' : 'none',
              opacity: on ? interpolate(lp,[0,1],[0,1],clamp) : 0.25,
              filter: on ? 'none' : 'grayscale(1)'}}>
              <span style={{width:40,height:40,borderRadius:6,border:'3px solid #3A3128',flexShrink:0,position:'relative',
                background: on ? 'rgba(46,139,114,0.16)' : 'transparent'}}>
                {on && (
                  <svg width="40" height="40" viewBox="0 0 40 40" style={{position:'absolute',inset:0}}>
                    <path d="M8 21 L17 30 L33 10" stroke="#2E8B72" strokeWidth="6" fill="none" strokeLinecap="round"
                      strokeDasharray="44" strokeDashoffset={44*(1-tick)}/>
                  </svg>
                )}
              </span>
              <span style={{fontSize:34,fontWeight:900,color:'#3A3128',letterSpacing:2}}>{it.text}</span>
            </div>
          );
        })}
      </div>
    </AbsoluteFill>
  );
};

// ── recap：三集回顾屏（H 段）。三张小卡横排＋底部主题大字 ──
// fields: cards: [{ep,title,line}]，at: number[]（逐卡本地帧），themeAt: number
export const RecapThree: React.FC<{e: any}> = ({e}) => {
  const f = useCurrentFrame();
  const {fps} = useVideoConfig();
  const out = interpolate(f, [e.end - e.start - 4, e.end - e.start], [1, 0], clamp);
  const cards: any[] = e.cards ?? []; const at: number[] = e.at ?? cards.map((_p: any, i: number) => i * 14);
  const themeAt: number = e.themeAt ?? 9999;
  const theme = e.theme ?? '';
  const tp = pop(f - themeAt, fps, 260);
  return (
    <AbsoluteFill style={{pointerEvents:'none'}}>
      <div style={{position:'absolute',left:0,right:0,top:430,display:'flex',justifyContent:'center',gap:16,opacity:out}}>
        {cards.map((c, i) => {
          if (f < (at[i] ?? 0)) return null;
          const lp = pop(f - (at[i] ?? 0), fps, 300);
          return (
            <div key={i} style={{width:206,background:'rgba(20,15,11,0.88)',border:`3px solid ${i===cards.length-1?J0411C.yellow:J0411C.dim}`,
              borderRadius:10,padding:'16px 12px 18px',textAlign:'center',
              transform:`scale(${interpolate(lp,[0,1],[0.7,1])}) rotate(${i%2? 1.6:-1.6}deg)`,
              opacity:interpolate(lp,[0,1],[0,1],clamp),boxShadow:'0 10px 26px rgba(0,0,0,0.5)'}}>
              <div style={{fontSize:22,color:'#8FA6A0',letterSpacing:4,marginBottom:8}}>{c.ep}</div>
              <div style={{fontSize:44,fontWeight:900,color:i===cards.length-1?J0411C.yellow:'#E8DCC8',letterSpacing:4,marginBottom:10}}>{c.title}</div>
              <div style={{fontSize:22,color:'#CFC4B4',letterSpacing:2,lineHeight:1.4}}>{c.line}</div>
            </div>
          );
        })}
      </div>
      {f >= themeAt && (
        <div style={{position:'absolute',left:0,right:0,top:760,textAlign:'center',
          opacity:interpolate(tp,[0,1],[0,1],clamp),transform:`scale(${interpolate(tp,[0,1],[1.35,1])})`}}>
          <span style={{fontSize:74,fontWeight:900,color:J0411C.yellow,letterSpacing:6,
            WebkitTextStroke:'5px #14100B',paintOrder:'stroke fill',textShadow:'0 8px 24px rgba(0,0,0,0.6)'}}>{theme}</span>
        </div>
      )}
    </AbsoluteFill>
  );
};

// ── EP3 v2 · minitag：小字条签（替代白卡族）。文字已在口播里，只点道具位，不打扰画面 ──
// fields: text / sub? / pos:{left?,right?,top?} / tone:'red'|'yellow'
export const MiniTag: React.FC<{e: any}> = ({e}) => {
  const f = useCurrentFrame();
  const {fps} = useVideoConfig();
  const dur = (e.end - e.start) / fps;
  const out = interpolate(f, [dur * fps - 4, dur * fps], [1, 0], clamp);
  const ap = pop(f, fps, 300);
  const pos: any = e.pos ?? {left: 40, top: 300};
  const red = (e.tone ?? 'red') === 'red';
  return (
    <AbsoluteFill style={{pointerEvents: 'none'}}>
      <div style={{
        position: 'absolute', ...pos, opacity: out,
        transform: `scale(${interpolate(ap, [0, 1], [0.82, 1])}) rotate(${red ? -1.6 : 1.4}deg)`,
        transformOrigin: 'top left',
      }}>
        <div style={{
          background: red ? '#B8402F' : '#FFD24D', color: red ? '#F6EEDF' : '#14100B',
          fontSize: 34, fontWeight: 900, letterSpacing: 3, padding: '10px 22px',
          borderRadius: 6, boxShadow: '0 10px 26px rgba(0,0,0,0.45)',
        }}>{e.text}</div>
        {e.sub && (
          <div style={{
            marginTop: 10, display: 'inline-block', fontSize: 25, fontWeight: 700, color: '#F6EEDF',
            background: 'rgba(12,9,7,0.74)', padding: '6px 14px', borderRadius: 6, letterSpacing: 2,
          }}>{e.sub}</div>
        )}
      </div>
    </AbsoluteFill>
  );
};
