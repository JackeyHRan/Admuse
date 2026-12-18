// src/fx/vk/productbar.tsx —— 产品浮条（商品图+名+tagline+CTA 胶囊，底部上浮）
//
// 出处：fx/kit KeyPointCardLayer（三层叠加体系第 3 层，带货收口件；
//       VK-CH1 自 keypoint.js::productbar 移植，逐式对位）。
// 动效口径：vkSpring 解析解上浮弹入（translateY 60→0 + scale .94→1）+ 尾 4 帧速隐；确定性纯函数。
// 数据：{name, image?, tagline?, cta?, bottom?（默认 74）}
import React from 'react';
import {useCurrentFrame, useVideoConfig} from 'vk-fx';
import {effLen, fadeOut, fit, vkSpring} from './util';

export const Productbar: React.FC<{e: any}> = ({e}) => {
  const f = useCurrentFrame();
  const {fps} = useVideoConfig();
  const dur = e.end - e.start;
  const p = vkSpring(f, {fps, damping: 15, stiffness: 190, mass: 0.55});
  const out = fadeOut(f, dur, 4);
  // 名字可用宽 = 卡内宽 − 图 − 间隙 − CTA 胶囊（J207：默认 430 不扣 CTA，长 CTA 把名字挤成省略号）
  const ctaW = e.cta ? Math.ceil(effLen(e.cta) * 30) + 48 : 0;
  const nameAvail = 640 - (e.image ? 120 : 0) - 40 - ctaW - 12;
  const nameFs = fit(38, e.name, nameAvail, 24);

  return (
    <div
      style={{
        position: 'absolute', left: '44px', right: '44px',
        bottom: e.bottom != null ? `${e.bottom}px` : '74px',
        display: 'flex', alignItems: 'center', gap: '20px',
        background: 'rgba(20,14,8,0.86)', border: '3px solid #E8B04B', borderRadius: '20px',
        padding: '14px 20px', boxShadow: '0 10px 30px rgba(0,0,0,0.5)',
        transformOrigin: '50% 100%',
        opacity: out,
        transform: `translateY(${((1 - p) * 60).toFixed(2)}px) scale(${(0.94 + 0.06 * p).toFixed(4)})`,
      }}
    >
      {e.image && (
        <img
          src={e.image}
          style={{
            width: '120px', height: '120px', objectFit: 'cover',
            borderRadius: '14px', flexShrink: '0',
          }}
        />
      )}
      <div style={{flex: '1', minWidth: '0'}}>
        <div
          style={{
            fontSize: `${nameFs}px`, fontWeight: '800', color: '#FFF3D6', lineHeight: '1.4',
            whiteSpace: 'nowrap', overflow: 'hidden', textOverflow: 'ellipsis',
          }}
        >
          {e.name || ''}
        </div>
        {e.tagline && (
          <div
            style={{
              fontSize: '26px', color: '#FFC93C', marginTop: '8px', fontWeight: '700', whiteSpace: 'nowrap',
              overflow: 'hidden', textOverflow: 'ellipsis',
            }}
          >
            {e.tagline}
          </div>
        )}
      </div>
      {e.cta && (
        <div
          style={{
            flexShrink: '0', background: 'linear-gradient(135deg,#FF9A3C,#FF5E3A)',
            borderRadius: '999px', padding: '10px 24px', fontSize: '30px', fontWeight: '900',
            color: '#FFF', whiteSpace: 'nowrap', boxShadow: '0 4px 12px rgba(255,94,58,0.45)',
          }}
        >
          {e.cta}
        </div>
      )}
    </div>
  );
};
