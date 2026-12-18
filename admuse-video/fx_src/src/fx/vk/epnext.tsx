// epnext.tsx —— 下集卡：纯黑底 + 白宋体全屏件（vk-原片实测：em75，
// ink x[125,906] y[880,951]，居中 ink 中心 515.5；1080 基准标定，
// 几何随画布宽等比缩放 useVScale）。注册表 fullscreen=True。
//：只许手动换行 —— text 用 \n 拆行（显式多行，块整体围绕原
// 单行文本中心锚定，n=1 零漂移），每行单行 nowrap，**不自动折行**；单行长文
// 溢出 = FX.textwidth 守卫拦（guards/static.py 逐 kind 宽度模型已挂 epnext）。
import React from 'react';
import {AbsoluteFill, useCurrentFrame} from 'vk-fx';
import {CardFonts, fade, useVScale, SERIF} from './cardfonts';

export function EpNext({e}: {e: any}) {
  const f = useCurrentFrame();
  const len = e.end - e.start;
  const s = useVScale();
  // 手动换行：\n 拆行（空行忽略）；每行 nowrap，组件不自动折行
  const lines: string[] = String(e.text || '').split(/\r?\n/)
    .map(l => l.trim()).filter(Boolean);
  const fs = 75 * s;
  const lh = fs * 1.3;                                  // 行盒高（手动换行行距）
  const top = 858 * s - (lines.length - 1) * lh / 2;    // 块中心 = 原单行文本中心（n=1 零漂移）
  return (
    <AbsoluteFill style={{pointerEvents: 'none', opacity: fade(f, len, 3, 3), background: '#000000'}}>
      <CardFonts />
      <div style={{
        width: '100%', marginTop: top, textAlign: 'center', fontFamily: SERIF, fontWeight: 700,
        fontSize: fs, color: '#FFFFFF', letterSpacing: 0,
      }}>
        {lines.map((l, i) => (
          <div key={i} style={{whiteSpace: 'nowrap', lineHeight: 1.3}}>{l}</div>
        ))}
      </div>
    </AbsoluteFill>
  );
}
