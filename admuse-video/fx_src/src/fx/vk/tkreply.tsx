// tkreply.tsx —— TikTok「回复评论」贴纸（Reply to X's comment 白卡 + 头像 + 粗体评论）。
//
// 出处：海外短视频素材「Reply to comment / I like it's fast and easy to use」、
//       MX「Responde al comentario de Yesi / Amiga si llegan las 50 piezas por ese precio?」。
// 标签按 lang 出官方文案（en/es/pt/ja/ko），label 可整句覆盖（{user} 占位）；avatar 缺省 = 首字母色圆。
import React from 'react';
import {useCurrentFrame, useVideoConfig} from 'vk-fx';
import {useVScale} from './cardfonts';
import {TkFonts, fam} from './tkfonts';
import {clamp, vkSpring} from './util';

export const REPLY_LABEL: Record<string, string> = {
  en: "Reply to {user}'s comment",
  es: 'Responde al comentario de {user}',
  pt: 'Responder ao comentário de {user}',
  ja: '{user}さんへの返信',
  ko: '{user}님의 댓글에 답글',
};

const AVATAR_BG = ['#FE2C55', '#25F4EE', '#7C3AED', '#F59E0B', '#10B981'];

export const Tkreply: React.FC<{e: any}> = ({e}) => {
  const f = useCurrentFrame();
  const {fps} = useVideoConfig();
  const s = useVScale();
  const dur = e.end - e.start;
  const user: string = e.user || '';
  const label = (e.label || REPLY_LABEL[e.lang || 'en'] || REPLY_LABEL.en).replace('{user}', user);
  const fs = (e.size || 54) * s;
  const w = (e.w || 800) * s;
  const x = (e.x != null ? e.x : 70) * s;
  const top = (e.top != null ? e.top : 330) * s;
  const p = vkSpring(f, {fps, damping: 14, stiffness: 280, mass: 0.5});
  const fadeN = e.fade != null ? e.fade : 0;
  const out = fadeN > 0 ? clamp((dur - f) / fadeN) : 1;
  const av = 84 * s;
  const initial = Array.from(user)[0] || '?';
  const avBg = AVATAR_BG[Array.from(user).reduce((a, c) => a + c.charCodeAt(0), 0) % AVATAR_BG.length];

  return (
    <div style={{
      position: 'absolute', left: x, top, maxWidth: w,
      transform: `scale(${(0.6 + 0.4 * p).toFixed(3)})`, transformOrigin: '0% 100%',
      opacity: Math.min(clamp(p * 2.5), out), pointerEvents: 'none',
    }}>
      <TkFonts />
      <div style={{
        display: 'flex', alignItems: 'flex-start', gap: 18 * s,
        background: '#FFFFFF', borderRadius: 24 * s, padding: `${20 * s}px ${28 * s}px ${22 * s}px ${22 * s}px`,
        boxShadow: '0 6px 22px rgba(0,0,0,.18)',
      }}>
        {e.avatar ? (
          <img src={e.avatar} style={{width: av, height: av, borderRadius: '50%', objectFit: 'cover', flex: 'none'}} />
        ) : (
          <div style={{
            width: av, height: av, borderRadius: '50%', background: avBg, flex: 'none',
            display: 'flex', alignItems: 'center', justifyContent: 'center',
            color: '#FFFFFF', fontFamily: fam('tiktok'), fontWeight: 700, fontSize: av * 0.48,
          }}>{initial.toLocaleUpperCase()}</div>
        )}
        <div style={{minWidth: 0}}>
          <div style={{fontFamily: fam('tiktok'), fontWeight: 500, fontSize: fs * 0.62, color: '#8A8B91',
                       lineHeight: 1.25, marginBottom: 4 * s}}>{label}</div>
          <div style={{fontFamily: fam('tiktok'), fontWeight: 750, fontSize: fs, color: '#161823',
                       lineHeight: 1.22, wordBreak: 'break-word'}}>{e.text}</div>
        </div>
      </div>
      <svg width={34 * s} height={20 * s} viewBox="0 0 34 20" style={{display: 'block', marginLeft: 44 * s, marginTop: -1}}>
        <path d="M0 0 H34 L8 20 Z" fill="#FFFFFF" />
      </svg>
    </div>
  );
};
