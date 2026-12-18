import React from 'react';
import {AbsoluteFill, Img, OffthreadVideo, interpolate, spring, staticFile, useCurrentFrame} from 'vk-fx';
import {J0411C as C, QuoteCard, SplitCard, StackCard, PetitionCard, AppraisalCard, SpongeCard, HandoverList, RecapThree, MiniTag} from './J0411Extras';
import {FloatScan, FloatSponge, FormInsert} from './FloatWindows';

// J041-1《中医坐堂 EP1 缺钙 · 尺度最大版》场景卡。叠加驱动节奏，
// 卡片全部「砸入 → 短停 → 撤」，不做慢悠悠的淡入淡出。
// 新增：levels（四级硬度竖排卡，VCD 装置）/ endcard（VCD 专家电话页末帧卡）。
const clamp = {extrapolateLeft: 'clamp' as const, extrapolateRight: 'clamp' as const};
export type Event = {
  id: string; kind: string; start: number; end: number;
  src?: string; title?: string; offset?: number; text?: string; small?: string;
  tag?: string; lines?: string[]; items?: any[]; steps?: any[];
  left?: string[]; right?: string[]; levels?: string[];
  rows?: any[]; cards?: any[]; at?: number[]; sealAt?: number;
  dryAt?: number; themeAt?: number; theme?: string; qa?: any[];
  sub?: string; pos?: any; grayAt?: number; labels?: {at: number; text: string}[];
};
const pop = (f: number, fps: number, stiffness = 220) =>
  spring({frame: f, fps, config: {damping: 14, stiffness, mass: 0.55}});

// ── punch：结论/态度大字，砸入 + 轻微抖动（不叠在脸上，压中下部）──
const Punch: React.FC<{e: Event}> = ({e}) => {
  const f = useCurrentFrame();
  const dur = e.end - e.start;
  const p = pop(f, 24, 340);
  const out = interpolate(f, [dur - 4, dur], [1, 0], clamp);
  const shake = f < 8 ? Math.sin(f * 2.2) * (1 - f / 8) * 5 : 0;
  const fsz = Math.min(104, Math.floor(640 / Math.max(1, (e.text ?? '').length)));
  return (
    <AbsoluteFill style={{justifyContent: 'flex-end', alignItems: 'center', paddingBottom: 330, pointerEvents: 'none'}}>
      <div style={{
        transform: `scale(${interpolate(p, [0, 1], [1.55, 1])}) rotate(${shake * 0.18}deg) translateX(${shake}px)`,
        opacity: out, fontSize: fsz, fontWeight: 900, color: C.yellow, whiteSpace: 'nowrap',
        WebkitTextStroke: '7px #14100B', paintOrder: 'stroke fill',
        textShadow: '0 8px 24px rgba(0,0,0,0.6)', letterSpacing: 2,
      }}>{e.text}</div>
      {e.small && (
        <div style={{marginTop: 14, opacity: out, fontSize: 44, fontWeight: 900, color: '#F6EEDF', whiteSpace: 'nowrap',
          WebkitTextStroke: '4px #14100B', paintOrder: 'stroke fill', letterSpacing: 3, textShadow: '0 6px 18px rgba(0,0,0,0.6)'}}>{e.small}</div>
      )}
    </AbsoluteFill>
  );
};

// ── headline：立问卡（黄条划重点 + 副行）──
const Headline: React.FC<{e: Event}> = ({e}) => {
  const f = useCurrentFrame();
  const dur = e.end - e.start;
  const p = pop(f, 24, 200);
  const out = interpolate(f, [dur - 4, dur], [1, 0], clamp);
  const wipe = interpolate(f, [2, 12], [0, 1], clamp);
  return (
    <AbsoluteFill style={{justifyContent: 'flex-start', alignItems: 'center', paddingTop: 168, pointerEvents: 'none'}}>
      <div style={{opacity: out, transform: `translateY(${(1 - p) * -30}px)`, textAlign: 'center', width: '92%'}}>
        <div style={{position: 'relative', display: 'inline-block'}}>
          <div style={{
            position: 'absolute', left: -10, right: -10, bottom: 6, height: 26,
            background: C.yellow, transform: `scaleX(${wipe})`, transformOrigin: '0 50%', opacity: 0.9,
          }}/>
          <div style={{position: 'relative', fontSize: 62, fontWeight: 900, color: '#FFF',
            WebkitTextStroke: '5px #14100B', paintOrder: 'stroke fill'}}>{e.text}</div>
        </div>
        {e.small && <div style={{marginTop: 16, fontSize: 29, fontWeight: 700, color: '#F0E6D4',
          background: 'rgba(18,13,10,0.78)', display: 'inline-block', padding: '7px 18px', borderRadius: 6}}>{e.small}</div>}
      </div>
    </AbsoluteFill>
  );
};

// ── reveal：核心反转独屏大字（「钙片管到几级？／一级」）──
const Reveal: React.FC<{e: Event}> = ({e}) => {
  const f = useCurrentFrame();
  const dur = e.end - e.start;
  const out = interpolate(f, [dur - 5, dur], [1, 0], clamp);
  const lines = e.lines ?? [];
  return (
    <AbsoluteFill style={{background: 'rgba(10,8,6,0.9)', justifyContent: 'center', alignItems: 'center', pointerEvents: 'none', opacity: out}}>
      {lines.map((ln, i) => {
        const lp = pop(f - i * 9, 24, 300);
        const big = i === 0;
        return (
          <div key={i} style={{
            transform: `scale(${interpolate(lp, [0, 1], [1.6, 1])})`, opacity: interpolate(lp, [0, 1], [0, 1], clamp),
            fontSize: big ? Math.min(156, Math.floor(600 / Math.max(1, ln.length))) : 52, fontWeight: 900, color: big ? C.yellow : '#F4EADA',
            WebkitTextStroke: big ? '8px #14100B' : '3px #14100B', paintOrder: 'stroke fill',
            marginBottom: big ? 18 : 0, letterSpacing: big ? 6 : 1, textAlign: 'center',
          }}>{ln}</div>
        );
      })}
      {e.small && (
        <div style={{marginTop: 30, fontSize: 28, color: C.gray, letterSpacing: 2,
          opacity: interpolate(f, [22, 32], [0, 1], clamp)}}>{e.small}</div>
      )}
    </AbsoluteFill>
  );
};

// ── broll：全屏 B-roll + 顶部标题条（口播者小窗由外层 PiP 负责）──
const Broll: React.FC<{e: Event}> = ({e}) => {
  const f = useCurrentFrame();
  const dur = e.end - e.start;
  const p = pop(f, 24, 200);
  const out = interpolate(f, [dur - 4, dur], [1, 0], clamp);
  // EP3 v2 · BR4 海绵：「干了就软」起画面去饱和变干（灰化），替代 SpongeCard
  const desat = e.grayAt == null ? 1 : interpolate(f, [e.grayAt, e.grayAt + 14], [1, 0.12], clamp);
  const labels: {at: number; text: string}[] = e.labels ?? [];
  return (
    <AbsoluteFill style={{background: '#0B0907'}}>
      <OffthreadVideo src={staticFile(`j0413/${e.src}`)} startFrom={e.offset ?? 0} muted
        style={{width: '100%', height: '100%', objectFit: 'cover', filter: `saturate(${desat}) brightness(${e.grayAt == null ? 1 : interpolate(f, [e.grayAt, e.grayAt + 14], [1, 0.86], clamp)})`}}/>
      <AbsoluteFill style={{background: 'linear-gradient(180deg,rgba(8,6,4,.62),transparent 34%,transparent 68%,rgba(8,6,4,.6))'}}/>
      {e.title && (
        <div style={{position: 'absolute', top: 176, left: 0, right: 0, textAlign: 'center', opacity: out}}>
          <div style={{display: 'inline-block', transform: `translateY(${(1 - p) * -26}px)`,
            background: C.yellow, color: '#14100B', fontSize: 44, fontWeight: 900,
            padding: '10px 26px', borderRadius: 8, boxShadow: '0 6px 20px rgba(0,0,0,0.45)'}}>{e.title}</div>
        </div>
      )}
      {labels.map((lb, i) => {
        if (f < lb.at) return null;
        const lp = pop(f - lb.at, 24, 300);
        return (
          <div key={i} style={{position: 'absolute', left: 0, right: 0, top: 1020, textAlign: 'center',
            opacity: out * interpolate(lp, [0, 1], [0, 1], clamp)}}>
            <span style={{display: 'inline-block', transform: `scale(${interpolate(lp, [0, 1], [0.7, 1])})`,
              background: i === 0 ? 'rgba(12,9,7,0.78)' : 'rgba(12,9,7,0.88)', color: '#F6EEDF',
              border: `2px solid ${i === 0 ? C.green : C.yellow}`, fontSize: 40, fontWeight: 900, letterSpacing: 4,
              padding: '8px 30px', borderRadius: 10}}>{lb.text}</span>
          </div>
        );
      })}
    </AbsoluteFill>
  );
};

// ── method：算账卡（两步方案）──
const Method: React.FC<{e: Event}> = ({e}) => {
  const f = useCurrentFrame();
  const dur = e.end - e.start;
  const out = interpolate(f, [dur - 4, dur], [1, 0], clamp);
  const steps = e.steps ?? [];
  return (
    <AbsoluteFill style={{background: 'rgba(12,9,7,0.93)', justifyContent: 'center', alignItems: 'center', opacity: out}}>
      <div style={{fontSize: 46, fontWeight: 900, color: C.yellow, marginBottom: 30,
        opacity: interpolate(f, [0, 7], [0, 1], clamp)}}>{e.text}</div>
      {steps.map((st, i) => {
        const lp = pop(f - 5 - i * 7, 24, 300);
        return (
          <div key={i} style={{
            display: 'flex', alignItems: 'center', gap: 16, marginBottom: 16,
            transform: `translateX(${interpolate(lp, [0, 1], [-60, 0])}px)`, opacity: interpolate(lp, [0, 1], [0, 1], clamp),
          }}>
            <span style={{width: 44, height: 44, borderRadius: '50%', background: C.yellow, color: '#14100B',
              fontSize: 26, fontWeight: 900, display: 'flex', alignItems: 'center', justifyContent: 'center'}}>{i + 1}</span>
            <span style={{fontSize: 50, fontWeight: 800, color: '#F6EEDF'}}>{st}</span>
          </div>
        );
      })}
      {e.small && <div style={{marginTop: 24, fontSize: 28, color: C.gray,
        opacity: interpolate(f, [26, 36], [0, 1], clamp)}}>{e.small}</div>}
    </AbsoluteFill>
  );
};

// ── levels：四级硬度竖排卡（VCD 装置核心，力比多爆点）──
// 四张卡随数数逐张砸入（本地第 0/10/20/30 帧），全部驻留到事件结束；
// 第 3、4 条红色，第 4 条大黄——「三级能进 / 四级又硬又能弯」。
const Levels: React.FC<{e: Event}> = ({e}) => {
  const f = useCurrentFrame();
  const dur = e.end - e.start;
  const out = interpolate(f, [dur - 4, dur], [1, 0], clamp);
  const levels = e.levels ?? [];
  return (
    <AbsoluteFill style={{background: 'rgba(10,8,6,0.92)', justifyContent: 'center', alignItems: 'center', padding: '0 56px', opacity: out}}>
      <div style={{position: 'absolute', top: 132, fontSize: 40, fontWeight: 900, color: C.paper, letterSpacing: 4,
        opacity: interpolate(f, [0, 8], [0, 1], clamp)}}>{e.title ?? '硬度，分四级'}</div>
      {levels.map((ln, i) => {
        const lp = pop(f - i * 10, 24, 300);
        const hot = i === 3;
        const red = i >= 2;
        const num = i + 1;
        return (
          <div key={i} style={{
            display: 'flex', alignItems: 'center', gap: 18, marginBottom: 18,
            transform: `translateX(${interpolate(lp, [0, 1], [-90, 0])}px) scale(${interpolate(lp, [0, 1], [1.25, 1])})`,
            opacity: interpolate(lp, [0, 1], [0, 1], clamp),
          }}>
            <span style={{width: 58, height: 58, borderRadius: '50%', background: hot ? C.yellow : red ? C.red : '#3A3128',
              color: hot || !red ? '#14100B' : '#fff', fontSize: 34, fontWeight: 900,
              display: 'flex', alignItems: 'center', justifyContent: 'center', flexShrink: 0}}>{num}</span>
            <span style={{fontSize: hot ? 72 : 56, fontWeight: 900, color: hot ? C.yellow : red ? C.red : '#F6EEDF',
              WebkitTextStroke: hot ? '5px #14100B' : '3px #14100B', paintOrder: 'stroke fill', letterSpacing: 2}}>{ln}</span>
          </div>
        );
      })}
    </AbsoluteFill>
  );
};

// ── endcard：VCD 专家电话页（末帧装置）＝ 力比多爆点落版 ──
// 结构：那东西，下班了（大字 punch）→ 本期讲座结束 → 专家热线 → 下节课：肾虚 → 署名+AI 标识
const EndCard: React.FC<{e: Event}> = ({e}) => {
  const f = useCurrentFrame();
  const p1 = pop(f, 24, 260);
  const l1 = interpolate(f, [8, 14], [0, 1], clamp);
  const l2 = interpolate(f, [18, 26], [0, 1], clamp);
  const l3 = interpolate(f, [30, 40], [0, 1], clamp);
  return (
    <AbsoluteFill style={{background: C.ink, justifyContent: 'center', alignItems: 'center', padding: '0 56px'}}>
      <div style={{transform: `scale(${interpolate(p1, [0, 1], [1.35, 1])})`, textAlign: 'center', opacity: interpolate(p1, [0, 1], [0, 1], clamp)}}>
        <div style={{fontSize: 68, fontWeight: 900, color: C.yellow, letterSpacing: 8,
          WebkitTextStroke: '5px #0B0806', paintOrder: 'stroke fill', marginBottom: 40}}>{e.text ?? '本讲结束'}</div>
        <div style={{fontSize: 28, letterSpacing: 8, color: C.gray, marginBottom: 22, opacity: l1}}>—— 系列收官 ——</div>
        <div style={{fontSize: 54, fontWeight: 900, color: C.paper, letterSpacing: 4, opacity: l1, marginBottom: 10}}>专家热线 95×××</div>
        <div style={{fontSize: 28, color: '#B7AA98', letterSpacing: 2, opacity: l2}}>（晚间，仅限男士拨打）</div>
        <div style={{marginTop: 40, display: 'inline-block', border: `3px solid ${C.red}`, borderRadius: 10,
          padding: '12px 30px', opacity: l3}}>
          <span style={{fontSize: 38, fontWeight: 900, color: '#F3EFE4', letterSpacing: 3}}>{e.tag ?? '明早八点，坐堂还开'}</span>
        </div>
        <div style={{marginTop: 44, fontSize: 26, color: C.gray, letterSpacing: 5, opacity: l3}}>
          {e.small ?? '中医坐堂 · EP3 阳痿'}
        </div>
        <div style={{marginTop: 10, fontSize: 20, color: '#6E645A', letterSpacing: 3, opacity: l3}}>AI 生成内容 · 内容恶搞，非诊疗建议</div>
      </div>
    </AbsoluteFill>
  );
};

// ── golden：末帧金句卡（系列签名）──
const Golden: React.FC<{e: Event}> = ({e}) => {
  const f = useCurrentFrame();
  const dur = e.end - e.start;
  const p = pop(f, 24, 150);
  const parts = (e.text ?? '').split('，');
  return (
    <AbsoluteFill style={{background: 'rgba(8,6,5,0.94)', justifyContent: 'center', alignItems: 'center', padding: '0 60px'}}>
      {parts.map((t, i) => {
        const lp = pop(f - i * 11, 24, 240);
        const hot = i === parts.length - 1;
        // 字号按该行字数自适应（安全宽度≈648px），杜绝末字孤字换行
        const fsz = Math.min(hot ? 86 : 58, Math.floor(648 / Math.max(1, t.length)));
        return (
          <div key={i} style={{
            fontSize: fsz, fontWeight: 900, color: hot ? C.yellow : '#CFC4B4',
            WebkitTextStroke: hot ? '6px #14100B' : '3px #14100B', paintOrder: 'stroke fill',
            textAlign: 'center', marginBottom: hot ? 0 : 18, lineHeight: 1.24, whiteSpace: 'nowrap',
            transform: `scale(${interpolate(lp, [0, 1], [0.8, 1])})`, opacity: interpolate(lp, [0, 1], [0, 1], clamp),
          }}>{t}</div>
        );
      })}
      <div style={{marginTop: 40, fontSize: 27, color: C.gray, letterSpacing: 5,
        opacity: interpolate(f, [26, 38], [0, 1], clamp), transform: `scale(${interpolate(p, [0, 1], [0.9, 1])})`}}>
        {e.small ?? '中医坐堂 · EP3'}
      </div>
    </AbsoluteFill>
  );
};

export const FocusScene: React.FC<{event: Event}> = ({event: e}) => {
  switch (e.kind) {
    case 'quote': return <QuoteCard text={e.text!} tag={e.tag} g_start={0} g_end={(e.end - e.start) / 24}/>;
    case 'split': return <SplitCard left={e.left!} right={e.right!} sub={e.small} g_start={0} g_end={(e.end - e.start) / 24}/>;
    case 'stack': return <StackCard items={e.items!} text={e.text} g_start={0} g_end={(e.end - e.start) / 24}/>;
    case 'punch': return <Punch e={e}/>;
    case 'headline': return <Headline e={e}/>;
    case 'reveal': return <Reveal e={e}/>;
    case 'broll': return <Broll e={e}/>;
    case 'method': return <Method e={e}/>;
    case 'levels': return <Levels e={e}/>;
    case 'endcard': return <EndCard e={e}/>;
    case 'golden': return <Golden e={e}/>;
    case 'petition': return <PetitionCard e={e}/>;
    case 'appraisal': return <AppraisalCard e={e}/>;
    case 'sponge': return <SpongeCard e={e}/>;
    case 'handover': return <HandoverList e={e}/>;
    case 'recap': return <RecapThree e={e}/>;
    case 'minitag': return <MiniTag e={e}/>;
    case 'floatscan': return <FloatScan e={e}/>;
    case 'floatsponge': return <FloatSponge e={e}/>;
    case 'form': return <FormInsert e={e}/>;

    default: return null;
  }
};
export {C};
