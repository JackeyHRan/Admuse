import React from 'react';
import {AbsoluteFill, OffthreadVideo, Sequence, interpolate, spring, staticFile, useCurrentFrame} from 'vk-fx';
import {clamp} from '../j048/ui';
// J061 v7 论文第一屏（v5 大字+荧光 基础上，按 v6 用户 4 条批注重做）：
// ① 复用长视频拆解「线上英文 + 说到展开中文高亮」特效：英文原句常驻大字（线上英文），
//    口播说到“广告视频生成…”时中文翻译展开（e.zhAt），荧光 wipe 在“不是”说出点恰好完成（e.hlAt=完成帧，同 v5 契约）
// ② 左下人脸框改**段跟活体**（修“音画不同步”）：按当前帧所属 segment 播对应口播视频（S06→S07），
//    startFrom 用嵌套 Sequence 偏移对齐绝对时间轴，嘴型与 mix 音轨同步（原 s06_face.mp4 固定 0 帧起点，
//    且用在标题屏时配 S01 音频=错段不同步，实锤）
// ③ 真实论文页缩 316 宽右移（让位中文翻译+左下人脸框，实物证据：倾斜+阴影，弱化但不失清晰）
// 版式（768×1344 纵向）：y146 来源(18px) / y232-450 英文大字(30px 5行, 屏内主角)
//   / y472-548 中文翻译(24px 2行+弱荧光) / 论文页 316×410 @ (250,595) rotate(-6°) / 人脸框 170×240 @ (36,800)
// 契约：{start,end,hlAt,zhAt,en,zh,label,bgSrc,pageSrc}，hlAt/zhAt=相对帧，其余内容必填（去硬编码）
export const DocCard: React.FC<{e: any}> = ({e}) => {
  const TL: any = (typeof window !== 'undefined' && (window as any).VKFX_TL) || {segments: []};
  const f = useCurrentFrame();
  const dur = e.end - e.start;
  const hlAt = e.hlAt ?? 40;
  const zhAt = e.zhAt ?? Math.max(10, hlAt - 40);
  const out = interpolate(f, [dur - 5, dur], [1, 0], clamp);

  const txtIn = interpolate(f, [0, 10], [0, 1], clamp);
  // 英文荧光 wipe：恰在 hlAt 完成
  const wipeEn = interpolate(f, [hlAt - 44, hlAt], [0, 1], clamp);
  // 中文块展开：zhAt 起 26f 淡入上移；中文荧光：[zhAt+16, hlAt] 左→右 wipe，说到“不是”时快结束
  const zhIn = interpolate(f, [zhAt, zhAt + 26], [0, 1], clamp);
  const wipeZh = interpolate(f, [zhAt + 16, hlAt], [0, 1], clamp);
  const pgIn = interpolate(f, [8, 24], [0, 1], clamp);
  const faceIn = spring({frame: f - 10, fps: 24, config: {damping: 200, stiffness: 200}});

  // 论文页显示尺寸（真实 PDF 页 1445×1870）：v7.5 缩 316 宽弱化层级（主角=英文大字）
  const PW = 316, PH = Math.round(PW * 1870 / 1445); // 316×410

  // 内容全部数据驱动（去硬编码）：en/zh=label/label/bgSrc/pageSrc 必填

  // 段跟活体人脸：窗口内覆盖的每个 segment 播对应口播视频（嘴型同步），人脸居中裁切同 Host pip 公式
  const absF = e.start + f;
  const winSegs = (TL as any).segments.filter((s: any) => s.start < e.end && s.end > e.start);
  const D0 = 170, D1 = 240;

  return (
    <AbsoluteFill style={{opacity: out}}>
      {/* 虚化实拍背景（数据指定，原 J061=S06 书房帧） */}
      <div style={{position: 'absolute', inset: '-40px', backgroundImage: `url('${staticFile(e.bgSrc)}')`, backgroundSize: 'cover', backgroundPosition: 'center 30%', filter: 'blur(16px) brightness(0.30) saturate(0.75)'}} />
      <AbsoluteFill style={{background: 'radial-gradient(120% 90% at 50% 28%, rgba(13,24,48,0.55) 0%, rgba(6,10,19,0.82) 62%, rgba(5,9,16,0.92) 100%)'}} />

      {/* 来源小字 */}
      <div style={{position: 'absolute', left: 0, right: 0, top: 146, textAlign: 'center', fontSize: 18, letterSpacing: 2, color: '#8FA3C8', opacity: interpolate(f, [6, 16], [0, 1], clamp)}}>
        {e.label}
      </div>

      {/* 英文荧光条（盖英文首行，渲染在大字之下；荧光笔渐变，右缘淡出更自然） */}
      <div style={{position: 'absolute', left: 50, top: 233, width: 617, height: 44, borderRadius: 8, background: 'linear-gradient(90deg, rgba(255,225,77,0.40) 0%, rgba(255,225,77,0.30) 65%, rgba(255,225,77,0.10) 100%)', transform: `scaleX(${wipeEn})`, transformOrigin: '0 50%'}} />

      {/* 英文原句大字（线上英文，屏内主角） */}
      <div style={{position: 'absolute', left: 56, top: 232, width: 656, fontSize: 30, lineHeight: 1.55, fontWeight: 800, color: '#E9EFF8', textAlign: 'left', textShadow: '0 2px 6px rgba(0,0,0,0.45)', opacity: txtIn, transform: `translateY(${(1 - txtIn) * 12}px)`}}>
        {e.en}
      </div>

      {/* 中文翻译（说到时展开 + 荧光）：长视频拆解「英文→中文高亮」特效 */}
      <div style={{position: 'absolute', left: 56, top: 472, width: 656, opacity: zhIn, transform: `translateY(${(1 - zhIn) * 10}px)`}}>
        <div style={{position: 'relative'}}>
          {/* 中文荧光：宽度=首行整行（654），右缘淡出与英文条同构；整体强度低于英文条，金文压在荧光上仍需清晰可读 */}
          <div style={{position: 'absolute', left: -6, top: 2, width: 654, height: 38, borderRadius: 8, background: 'linear-gradient(90deg, rgba(255,225,77,0.30) 0%, rgba(255,225,77,0.22) 65%, rgba(255,225,77,0.08) 100%)', transform: `scaleX(${wipeZh})`, transformOrigin: '0 50%'}} />
          <div style={{position: 'relative', fontSize: 24, lineHeight: 1.5, fontWeight: 800, color: '#F3D789', textAlign: 'left', textShadow: '0 2px 6px rgba(0,0,0,0.5)'}}>
            {e.zh}
          </div>
        </div>
      </div>

      {/* 论文页（实物证据：316 宽弱化+右移，与左下人脸框留 ~24px 间距；底边 ~1020 远离字幕区） */}
      <div style={{position: 'absolute', left: 250, top: 595, width: PW, height: PH, opacity: 0.82 * pgIn, transform: `translateY(${(1 - pgIn) * 18}px) scale(${0.97 + 0.03 * pgIn})`}}>
        <div style={{width: PW, height: PH, transform: 'rotate(-6deg)', transformOrigin: '50% 50%', filter: 'drop-shadow(0 18px 30px rgba(0,0,0,0.55))'}}>
          <img src={staticFile(e.pageSrc)} style={{width: PW, height: PH, display: 'block', filter: 'brightness(0.85) saturate(0.95)'}} alt="" />
        </div>
      </div>

      {/* 段跟活体人脸框（左下，压纸页左缘；嘴型与 mix 音轨同步） */}
      <div style={{position: 'absolute', left: 36, top: 800, width: D0, height: D1, borderRadius: 12, overflow: 'hidden', outline: '2px solid #E5B54B', boxShadow: '0 14px 30px rgba(0,0,0,0.55)', background: e.noPip ? 'linear-gradient(160deg,#16233c 0%,#0e1930 50%,#0b1322 100%)' : '#0B0907', opacity: faceIn, transform: `translateY(${(1 - faceIn) * 14}px)`}}>
        {winSegs.map((s: any) => {
          if (e.noPip) return null;
          const A = s.start - e.start;              // 可负（首段已开始）；子帧 f-A = 绝对帧-段起 = 视频帧（嘴型同步）
          const b = Math.min(dur, s.end - e.start);
          if (b <= Math.max(0, A)) return null;
          const face = s.face;
          const scale = Math.min((D0 * 0.66) / face.h, (D1 * 0.72) / face.w);
          const tx = Math.min(0, Math.max(D0 - 768 * scale, D0 / 2 - face.cx * scale));
          const ty = Math.min(0, Math.max(D1 - 1344 * scale, D1 * 0.42 - face.cy * scale));
          return (
            <Sequence key={s.id} from={A} durationInFrames={b - A} layout="none">
              <OffthreadVideo src={staticFile(s.src)} startFrom={0} muted
                style={{position: 'absolute', left: 0, top: 0, width: 768, height: 1344, transformOrigin: '0 0', transform: `translate(${tx}px,${ty}px) scale(${scale})`}} />
            </Sequence>
          );
        })}
      </div>
    </AbsoluteFill>
  );
};
