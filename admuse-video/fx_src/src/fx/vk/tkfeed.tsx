// tkfeed.tsx —— TikTok 信息流界面外壳（右侧头像/点赞/评论/收藏/分享栏 + 左下 @账号/文案/音乐 + 底部进度条）。
//
// 出处：海外 demo 合集把成片包装成「刷 TikTok」的外壳；也用于
//       「刷到这条视频」类开场、竞品拆解、平台投放效果演示。图形全部矢量，不依赖截图素材。
// like_at（秒，相对事件起点）= 该刻心形变红弹一下、点赞数 +1 档；progress 进度条跟随事件时长走满。
import React from 'react';
import {useCurrentFrame, useVideoConfig} from 'vk-fx';
import {useVScale} from './cardfonts';
import {TkFonts, fam} from './tkfonts';
import {clamp, vkSpring} from './util';

const ICON: Record<string, string> = {
  heart: 'M12 21s-7.5-4.6-10-9.3C.3 8.4 2.2 4.5 6 4.5c2.2 0 3.6 1.2 4.4 2.4h3.2c.8-1.2 2.2-2.4 4.4-2.4 3.8 0 5.7 3.9 4 7.2C19.5 16.4 12 21 12 21z',
  com: 'M12 3C6.5 3 2 6.8 2 11.5c0 2.6 1.4 4.9 3.6 6.5L5 21.5l4-2.1c.9.2 1.9.3 3 .3 5.5 0 10-3.8 10-8.5S17.5 3 12 3z',
  save: 'M6 2.5h12a1 1 0 0 1 1 1v18l-7-4.5-7 4.5v-18a1 1 0 0 1 1-1z',
  share: 'M13.5 4.5 22 12l-8.5 7.5v-4.3C7.8 15 4.4 16.9 2 21c.8-6.3 4.4-11 11.5-12.2V4.5z',
};

export const Tkfeed: React.FC<{e: any}> = ({e}) => {
  const f = useCurrentFrame();
  const {fps} = useVideoConfig();
  const s = useVScale();
  const dur = Math.max(1, e.end - e.start);
  const handle: string = e.handle || '@creator';
  const likeF = e.like_at != null ? Math.round(e.like_at * fps) : -1;
  const liked = likeF >= 0 && f >= likeF;
  const lp = liked ? vkSpring(f - likeF, {fps, damping: 9, stiffness: 320, mass: 0.5}) : 0;
  const heartScale = liked ? 1 + 0.45 * Math.sin(Math.min(1, lp) * Math.PI) : 1;
  const sh = 'drop-shadow(0 2px 6px rgba(0,0,0,.45))';
  const txtSh = '0 2px 8px rgba(0,0,0,.6)';
  const av = 92 * s;
  const items: [string, string][] = [
    ['heart', e.likes || '128.4K'], ['com', e.comments || '1,024'],
    ['save', e.saves || '9,876'], ['share', e.shares || '2,345'],
  ];
  const initial = (Array.from(handle.replace(/^@/, ''))[0] || '?').toLocaleUpperCase();
  return (
    <div style={{position: 'absolute', inset: 0, pointerEvents: 'none', fontFamily: fam('tiktok'), color: '#fff'}}>
      <TkFonts />
      {e.dim !== false ? (
        <div style={{position: 'absolute', left: 0, right: 0, bottom: 0, height: 620 * s,
                     background: 'linear-gradient(to top, rgba(0,0,0,.55), rgba(0,0,0,0))'}} />
      ) : null}
      <div style={{position: 'absolute', right: 24 * s, bottom: 300 * s, width: 110 * s,
                   display: 'flex', flexDirection: 'column', alignItems: 'center', gap: 34 * s}}>
        <div style={{position: 'relative', width: av, height: av, marginBottom: 14 * s}}>
          {e.avatar ? (
            <img src={e.avatar} style={{width: av, height: av, borderRadius: '50%', objectFit: 'cover',
                                        border: `${4 * s}px solid #fff`, boxSizing: 'border-box'}} />
          ) : (
            <div style={{width: av, height: av, borderRadius: '50%', background: e.avatar_color || '#FE2C55',
                         border: `${4 * s}px solid #fff`, boxSizing: 'border-box', display: 'flex',
                         alignItems: 'center', justifyContent: 'center', fontWeight: 800, fontSize: av * 0.44}}>{initial}</div>
          )}
          {e.follow !== false ? (
            <div style={{position: 'absolute', left: av / 2 - 19 * s, bottom: -19 * s, width: 38 * s, height: 38 * s,
                         borderRadius: '50%', background: '#FE2C55', fontWeight: 800, fontSize: 32 * s,
                         lineHeight: `${36 * s}px`, textAlign: 'center'}}>+</div>
          ) : null}
        </div>
        {items.map(([k, n], i) => (
          <div key={k} style={{display: 'flex', flexDirection: 'column', alignItems: 'center',
                               fontWeight: 700, fontSize: 27 * s, textShadow: txtSh}}>
            <svg viewBox="0 0 24 24" style={{width: 76 * s, height: 76 * s, filter: sh,
                 transform: i === 0 ? `scale(${heartScale.toFixed(3)})` : undefined}}>
              <path d={ICON[k]} fill={i === 0 && liked ? '#FE2C55' : '#fff'} />
              {k === 'com' ? [7.5, 12, 16.5].map((x) => <circle key={x} cx={x} cy={11.5} r={1.3} fill="#222" />) : null}
            </svg>
            <div style={{marginTop: 4 * s}}>{i === 0 && liked && e.likes_after ? e.likes_after : n}</div>
          </div>
        ))}
      </div>
      <div style={{position: 'absolute', left: 36 * s, bottom: 120 * s, width: 800 * s, textShadow: txtSh}}>
        <div style={{fontWeight: 800, fontSize: 42 * s, marginBottom: 10 * s}}>{handle}</div>
        {e.caption ? <div style={{fontWeight: 500, fontSize: 34 * s, lineHeight: 1.35, wordBreak: 'break-word'}}>{e.caption}</div> : null}
        {e.music ? <div style={{fontWeight: 500, fontSize: 30 * s, marginTop: 14 * s, opacity: 0.92,
                                whiteSpace: 'nowrap', overflow: 'hidden', textOverflow: 'ellipsis'}}>♫ {e.music}</div> : null}
      </div>
      {e.progress !== false ? (
        <div style={{position: 'absolute', left: 0, bottom: 0, height: 7 * s, width: `${(clamp(f / dur) * 100).toFixed(2)}%`,
                     background: 'rgba(255,255,255,.88)'}} />
      ) : null}
    </div>
  );
};
