// src/fx/vk/promofire.tsx —— 火焰描边促销大字 + 左上品牌角标（720x1280 画布坐标）
// 出处：短剧带货长片口播段后半「厂家直销 13.9元5斤包邮」job-local 转正。
// 结构：主视觉 = 三叠描边大字（深红外描 + 橙中描 + 黄芯），整体微斜；
//       左上可选品牌字 + 小方印（seal，默认「食」，空串隐藏）。
import React from 'react';
import {AbsoluteFill} from 'vk-fx';

const B = 'HeiB';  // RenderPlan.fonts 注册族名

export function Promofire({e}) {
  const size = e.size || 56;
  const y = e.y === undefined ? 96 : e.y;
  const seal = e.seal === undefined ? '食' : e.seal;
  return (
    <AbsoluteFill>
      {/* 左上品牌字 + 红印（可选） */}
      {e.brand ? (
        <div style={{position: 'absolute', left: 26, top: 28, display: 'flex', alignItems: 'center'}}>
          <span style={{fontFamily: B, fontWeight: 900, fontSize: 30, color: '#FFFFFF',
                        textShadow: '0 2px 6px rgba(0,0,0,0.55)', letterSpacing: 3}}>{e.brand}</span>
          {seal ? (
            <span style={{marginLeft: 8, width: 24, height: 24, background: '#C22A1E', borderRadius: 4,
                          color: '#FFFFFF', fontSize: 15, fontFamily: B, fontWeight: 900,
                          display: 'flex', alignItems: 'center', justifyContent: 'center'}}>{seal}</span>
          ) : null}
        </div>
      ) : null}
      {/* 火焰描边大字：深红外描 + 橙中描 + 黄芯，微斜 */}
      <div style={{position: 'absolute', left: 0, top: y, width: 720, textAlign: 'center',
                   transform: 'skewX(-2deg)'}}>
        <div style={{position: 'relative', fontFamily: B, fontWeight: 900, fontSize: size, lineHeight: 1.2}}>
          <div style={{WebkitTextStroke: `${size * 0.19}px #7E1F00`, color: 'transparent',
                       whiteSpace: 'pre'}}>{e.l1}</div>
          <div style={{position: 'absolute', left: 0, right: 0, top: 0,
                       WebkitTextStroke: `${size * 0.09}px #FF6A00`, color: 'transparent',
                       whiteSpace: 'pre'}}>{e.l1}</div>
          <div style={{position: 'absolute', left: 0, right: 0, top: 0, color: '#FFE14D',
                       whiteSpace: 'pre', textShadow: '0 3px 8px rgba(0,0,0,0.45)'}}>{e.l1}</div>
        </div>
      </div>
    </AbsoluteFill>
  );
}

export const SCHEMAS = {
  Promofire: {
    l1: ['str', true, '火焰大字文本（单行，如：厂家直销 13.9元5斤包邮）'],
    brand: ['str', false, '左上品牌字（不给=不显示品牌行）'],
    seal: ['str', false, '品牌字右侧小方印字（默认 食；空串=隐藏印章）'],
    y: ['int', false, '大字顶 y（720 口径），默认 96'],
    size: ['int', false, '字号（720 口径），默认 56'],
  },
};

export const META = {Promofire: {full: false}};
