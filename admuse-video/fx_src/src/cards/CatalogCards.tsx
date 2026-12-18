import React from 'react';
import {AbsoluteFill, interpolate, useCurrentFrame} from 'vk-fx';
import {clamp} from '../j048/ui';

// J061 v7：策略目录「多块卡 + 直观示意图」（用户反馈：纯文字列表太素）。
// 3 块卡上下堆叠（656 宽，y 540-986，中屏位避开 b-roll 左下 PiP），每块 = 左 SVG 示意图 + 右标题/副行；
// 示意图=论文三大策略家族的直观图示（纯 SVG 形状，无文字，无字体风险）：
//   ① 素材编辑：视频帧+音符+CTA 徽章（轻改造）
//   ② 参考生成：参考视频 → 箭头 → 分镜三格（末格金框产品）
//   ③ 跨素材混剪：三素材 → 箭头 → 合并成片（金框）
// 行数据复用 float 契约 rows:[{t,at,sub}]；footnote「共十几条·完整目录属商业机密」末现。
// 版式契约（竖屏原生）：block 宽 ≥600 居中 / 标题 30 / 副行 20 / 底边 ≤1072。
//
// v7.5 美观度回炉（只改视觉）：
//  - 三幅 SVG 重绘：统一「左输入(灰)→中箭头(金)→右结果(金)」三区网格，线宽加粗、
//    图形放大填满 84 画布（原图元素过稀过小，金 tint 大 tile 里显空）；
//  - 图标 tile 去掉金 tint+金边（与卡金边双重金框、且与灰图冲突）→ 冷色中性底+细边，让金只留在图形内；
//  - 卡边框/外发光略收（金别滥用），标题字距 3→1.5 收紧；
//  - 脚注降一档（18px、更暗、与第三卡间距加大），保持「小声注脚」气质。

// 公共网格：左输入区 x≈5-32 / 金箭头 x≈36-51 / 右结果区 x≈55-80，垂直填满 8-76。
const G = {gray: '#C7D2E4', grayD: '#8FA3C8', gold: '#FFD24D'};

const ICON_EDIT = (
  <svg viewBox="0 0 84 84" style={{width: '100%', height: '100%'}}>
    {/* 胶片孔（输入提示，灰） */}
    <rect x="12" y="10" width="9" height="6" rx="1.5" fill={G.grayD} />
    <rect x="27" y="10" width="9" height="6" rx="1.5" fill={G.grayD} />
    <rect x="42" y="10" width="9" height="6" rx="1.5" fill={G.grayD} />
    {/* 视频帧（主体，灰，加粗） */}
    <rect x="6" y="22" width="46" height="46" rx="5" fill="none" stroke={G.gray} strokeWidth="3" />
    <path d="M23 37 L38 45 L23 53 Z" fill={G.gray} />
    {/* 音符（换 BGM，金，右上叠出帧外） */}
    <circle cx="64" cy="30" r="7.5" fill={G.gold} />
    <path d="M71.5 30 V10 L80 7 V22" fill="none" stroke={G.gold} strokeWidth="3" strokeLinecap="round" />
    {/* CTA 徽章（金，右下） */}
    <rect x="54" y="52" width="28" height="20" rx="10" fill="rgba(255,210,77,0.16)" stroke={G.gold} strokeWidth="2.5" />
    <circle cx="63" cy="62" r="3" fill={G.gold} />
    <rect x="69" y="59" width="8" height="6" rx="2" fill={G.gold} />
  </svg>
);

const ICON_REF = (
  <svg viewBox="0 0 84 84" style={{width: '100%', height: '100%'}}>
    {/* 参考视频（左，灰） */}
    <rect x="5" y="27" width="27" height="30" rx="3.5" fill="none" stroke={G.gray} strokeWidth="3" />
    <path d="M14.5 38 L24.5 42 L14.5 46 Z" fill={G.gray} />
    {/* 箭头（金） */}
    <path d="M36.5 42 H49 M44.5 36.5 L50.5 42 L44.5 47.5" fill="none" stroke={G.gold} strokeWidth="3" strokeLinecap="round" strokeLinejoin="round" />
    {/* 分镜三格（右，1/2 灰含内容线，末格金框+产品） */}
    <rect x="55" y="11" width="24" height="18" rx="2.5" fill="none" stroke={G.grayD} strokeWidth="2.5" />
    <rect x="59.5" y="17.5" width="15" height="2.5" rx="1.25" fill="rgba(143,163,200,0.6)" />
    <rect x="55" y="33" width="24" height="18" rx="2.5" fill="none" stroke={G.grayD} strokeWidth="2.5" />
    <rect x="59.5" y="39.5" width="15" height="2.5" rx="1.25" fill="rgba(143,163,200,0.6)" />
    <rect x="55" y="55" width="24" height="18" rx="2.5" fill="rgba(255,210,77,0.15)" stroke={G.gold} strokeWidth="3" />
    <rect x="62" y="60" width="10" height="8" rx="1" fill={G.gold} />
  </svg>
);

const ICON_REMIX = (
  <svg viewBox="0 0 84 84" style={{width: '100%', height: '100%'}}>
    {/* 三个素材（左，灰，错落，各带小播放三角=视频片） */}
    <rect x="5" y="14" width="24" height="15" rx="2.5" fill="none" stroke={G.grayD} strokeWidth="2.5" />
    <path d="M12 17.5 L19 21.5 L12 25.5 Z" fill="rgba(143,163,200,0.8)" />
    <rect x="10" y="34.5" width="24" height="15" rx="2.5" fill="none" stroke={G.grayD} strokeWidth="2.5" />
    <path d="M17 38 L24 42 L17 46 Z" fill="rgba(143,163,200,0.8)" />
    <rect x="5" y="55" width="24" height="15" rx="2.5" fill="none" stroke={G.grayD} strokeWidth="2.5" />
    <path d="M12 58.5 L19 62.5 L12 66.5 Z" fill="rgba(143,163,200,0.8)" />
    {/* 箭头（金） */}
    <path d="M42 42 H54 M49.5 36.5 L55.5 42 L49.5 47.5" fill="none" stroke={G.gold} strokeWidth="3" strokeLinecap="round" strokeLinejoin="round" />
    {/* 合并成片（右，金框+播放） */}
    <rect x="58" y="21" width="23" height="42" rx="3.5" fill="rgba(255,210,77,0.13)" stroke={G.gold} strokeWidth="3" />
    <path d="M65.5 34.5 L76 42 L65.5 49.5 Z" fill={G.gold} />
  </svg>
);

const ICONS = [ICON_EDIT, ICON_REF, ICON_REMIX];

export const CatalogCards: React.FC<{e: any}> = ({e}) => {
  const f = useCurrentFrame();
  const dur = e.end - e.start;
  const rows: {t: string; at: number; sub?: string}[] = e.rows ?? [];
  const out = interpolate(f, [dur - 5, dur], [1, 0], clamp);
  const TOP = typeof e.top === 'number' ? e.top : 540;
  const BW = 656, BH = 138, GAP = 16, L = 56;
  return (
    <AbsoluteFill style={{opacity: out}}>
      {rows.slice(0, 3).map((r, i) => {
        const at = r.at ?? i * 22;
        const p = interpolate(f, [at, at + 6], [0, 1], clamp);
        const top = TOP + i * (BH + GAP);
        return (
          <div key={i} style={{position: 'absolute', left: L, top, width: BW, height: BH,
            opacity: p, transform: `translateY(${(1 - p) * 14}px)`,
            display: 'flex', alignItems: 'center', gap: 20, padding: '0 24px', boxSizing: 'border-box',
            border: '2px solid rgba(229,181,75,0.45)', borderRadius: 16,
            background: 'rgba(9,12,20,0.93)',
            boxShadow: '0 0 20px rgba(229,181,75,0.10), 0 14px 30px rgba(0,0,0,0.5)'}}>
            {/* 图标 tile：冷色中性底（不再金 tint+金边双重金框），金只留在图形内 */}
            <div style={{width: 104, height: 104, borderRadius: 12, flexShrink: 0,
              display: 'flex', alignItems: 'center', justifyContent: 'center',
              background: 'rgba(199,210,228,0.07)', border: '1.5px solid rgba(199,210,228,0.20)'}}>
              <div style={{width: 88, height: 88}}>{ICONS[i]}</div>
            </div>
            <div style={{minWidth: 0}}>
              <div style={{fontSize: 30, fontWeight: 900, letterSpacing: 1.5, color: '#F5F7FA', lineHeight: 1.15}}>{r.t}</div>
              {r.sub && <div style={{fontSize: 20, fontWeight: 600, letterSpacing: 0.5, color: '#8FA3C8', marginTop: 8, lineHeight: 1.25}}>{r.sub}</div>}
            </div>
          </div>
        );
      })}
      {/* 脚注：共十几条·完整目录属商业机密（论文 Appendix A 公开口径，小声注脚） */}
      {rows.length > 3 && (
        <div style={{position: 'absolute', left: L, top: TOP + 3 * (BH + GAP) + 16, width: BW, textAlign: 'center',
          fontSize: 18, fontWeight: 700, letterSpacing: 2.5, color: '#7A8BB0',
          opacity: interpolate(f, [rows[3].at, rows[3].at + 8], [0, 0.95], clamp)}}>
          {rows[3].t}
          {rows[3].sub ? ` · ${rows[3].sub}` : ''}
        </div>
      )}
    </AbsoluteFill>
  );
};
