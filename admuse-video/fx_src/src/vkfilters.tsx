// vkfilters.jsx —— 20 款免费滤镜 · 叠层风格库（纯 alpha 合成，VK 舞台实证可用）
// ═══════════════════════════════════════════════════════════════════════
// 【双件套分工】真调色（饱和/对比/灰度/分色调）烘进画面：
//   用同目录 tools/apply_filter.py（ffmpeg 滤镜链，20 preset 与本库同名同语义）
//   在素材/收货侧完成——VK 舞台 base+graphics 分离渲染，fx 层碰不到视频像素
//   （backdrop-filter / mix-blend-mode / canvas 抓帧三条路全部实测被隔离）。
//   本组件只做「叠层风格」：暗角/噪点/扫描线/色散条/故障切片/柔雾/标签，
//   全部普通 alpha 合成——这是 fx 层唯一可靠通道（混合模式一律不用）。
//
// 用法：
//   Fx(id='ov1', kind='vkfilter', tsx='vkfilters::Overlay',
//      start=shot_at('S02','start'), end=shot_at('S02','end'),
//      data={'label': '09 cine', 'style': 'cine'})
//   data 字段：
//     label      可选，左上角白胶囊标注（demo/对账用）
//     style      可选，动态叠层风格：'vhs'（色散条+跟踪带+噪点闪烁）/
//                'crt'（滚动扫描线+微闪）/'glitch'（横向切片闪烁）/'fog'（柔雾）
//     intensity  可选 0~1，叠层强度（默认 1）
//     fade       可选，首尾淡入淡出帧数（默认 0=硬切）
// preset→style 对应：vhs/crt/glitch 三款加 style；其余款只烘色不加叠层。
import React from 'react';
import {useCurrentFrame, interpolate, AbsoluteFill} from 'vk-fx';

// 确定性伪随机（同帧恒定，重渲零漂移）
const hash = (n) => {
  const x = Math.sin(n * 127.1 + 311.7) * 43758.5453;
  return x - Math.floor(x);
};

// SVG 噪点贴图（feTurbulence 去饱和，data URI 内联，无需资产文件）
const GRAIN_URI = 'data:image/svg+xml;utf8,' + encodeURIComponent(
  '<svg xmlns="http://www.w3.org/2000/svg" width="220" height="220">' +
  '<filter id="n"><feTurbulence type="fractalNoise" baseFrequency="0.85" numOctaves="2" stitchTiles="stitch"/>' +
  '<feColorMatrix type="saturate" values="0"/></filter>' +
  '<rect width="220" height="220" filter="url(#n)"/></svg>');

export function Overlay({e}) {
  const f = useCurrentFrame();
  const k = Math.max(0, Math.min(1, e.intensity == null ? 1 : e.intensity));
  const len = Math.max(1, (e.end - e.start) || 1);
  const fd = Math.max(0, e.fade | 0);
  let K = k;
  if (fd > 0 && len > fd * 2) {
    K = k * interpolate(f, [0, fd, len - fd, len], [0, 1, 1, 0],
                        {extrapolateLeft: 'clamp', extrapolateRight: 'clamp'});
  }
  const style = e.style || null;

  const layers = [];

  // ① 柔雾（低透明白纱，柔光/美颜感；配合 milk 烘色用）
  if (style === 'fog') {
    layers.push(<div key="fog" style={{position: 'absolute', inset: 0,
      background: 'linear-gradient(180deg, rgba(255,255,255,0.10), rgba(255,255,255,0.04))',
      opacity: K}}/>);
  }

  // ② VHS：左右磁头色散条 + 慢速跟踪亮带 + 噪点闪烁（配合 vhs 烘色用）
  if (style === 'vhs' && K > 0.05) {
    layers.push(<div key="vhsL" style={{position: 'absolute', top: 0, bottom: 0, left: 0, width: 26,
      background: 'linear-gradient(90deg, rgba(255,0,80,0.22), rgba(255,0,80,0))',
      opacity: 0.8 * K}}/>);
    layers.push(<div key="vhsR" style={{position: 'absolute', top: 0, bottom: 0, right: 0, width: 26,
      background: 'linear-gradient(270deg, rgba(0,220,255,0.22), rgba(0,220,255,0))',
      opacity: 0.8 * K}}/>);
    const bandY = (((hash(Math.floor(f / 9)) * 1.2 - 0.1) * 1280) % 1400) - 100;
    layers.push(<div key="vhsB" style={{position: 'absolute', left: 0, right: 0,
      top: bandY + 'px', height: 90,
      background: 'linear-gradient(180deg, rgba(255,255,255,0), rgba(255,255,255,0.13), rgba(255,255,255,0))',
      opacity: 0.6 * K}}/>);
    layers.push(<div key="vhsG" style={{position: 'absolute', inset: -40,
      backgroundImage: 'url("' + GRAIN_URI + '")', backgroundSize: '220px 220px',
      backgroundPosition: ((hash(f) * 220) | 0) + 'px ' + (((f * 37) % 220) | 0) + 'px',
      opacity: 0.09 * K * (0.45 + 0.55 * hash(f))}}/>);
  }

  // ③ CRT：滚动扫描线 + 逐帧亮度微闪白条（配合 crt 烘色用）
  if (style === 'crt' && K > 0.05) {
    layers.push(<div key="scan" style={{position: 'absolute', inset: 0,
      background: 'repeating-linear-gradient(0deg, rgba(0,0,0,0.20) 0px, rgba(0,0,0,0.20) 1px, rgba(255,255,255,0) 1px, rgba(255,255,255,0) 3px)',
      opacity: 0.5 * K, backgroundPositionY: (f * 2) + 'px'}}/>);
    layers.push(<div key="crtG" style={{position: 'absolute', inset: -40,
      backgroundImage: 'url("' + GRAIN_URI + '")', backgroundSize: '220px 220px',
      backgroundPosition: ((hash(f) * 220) | 0) + 'px ' + (((f * 53) % 220) | 0) + 'px',
      opacity: 0.06 * K}}/>);
  }

  // ④ Glitch：横向切片闪烁（确定性 hash，部分帧静默；配合 glitch 烘色用）
  if (style === 'glitch') {
    [0, 1, 2].forEach((i) => {
      const seed = Math.floor(f / 3) * 3 + i;
      if (hash(seed) <= 0.45) return;
      const y = hash(seed * 1.7) * 1180;
      const h = 8 + hash(seed * 2.3) * 36;
      const c = ['rgba(255,255,255,0.18)', 'rgba(255,47,179,0.15)', 'rgba(34,211,238,0.15)'][i];
      layers.push(<div key={'g' + i} style={{position: 'absolute', left: 0, right: 0,
        top: y + 'px', height: h + 'px', background: c,
        opacity: (0.5 + hash(seed * 3.1) * 0.5) * K}}/>);
    });
  }

  // ⑤ 老电影漏光：暖色光斑从边缘缓慢漂入（确定性漂移，配 oldfilm/sunset/polaroid）
  if (style === 'lightleak' && K > 0.05) {
    const seed = Math.floor(f / 18);
    const lx = 560 + hash(seed) * 320;         // 光斑中心 x（右缘漂入）
    const ly = 200 + hash(seed * 1.3) * 800;
    const rr = 300 + hash(seed * 2.1) * 260;
    layers.push(<div key="leak1" style={{position: 'absolute', inset: 0,
      background: `radial-gradient(circle ${rr}px at ${lx}px ${ly}px, rgba(255,170,80,0.42), rgba(255,120,50,0.14) 55%, rgba(255,120,50,0) 75%)`,
      opacity: K}}/>);
    layers.push(<div key="leak2" style={{position: 'absolute', inset: 0,
      background: `radial-gradient(circle 180px at ${lx - 160}px ${ly + 220}px, rgba(255,230,150,0.30), rgba(255,230,150,0) 70%)`,
      opacity: K}}/>);
  }

  // ⑥ 老电影尘埃划痕：白噪点灰尘 + 偶发竖向划痕（配 oldfilm/vhs）
  if (style === 'dust' && K > 0.05) {
    layers.push(<div key="dustG" style={{position: 'absolute', inset: -40,
      backgroundImage: 'url("' + GRAIN_URI + '")', backgroundSize: '220px 220px',
      backgroundPosition: ((hash(f) * 220) | 0) + 'px ' + (((f * 67) % 220) | 0) + 'px',
      opacity: 0.07 * K}}/>);
    const sd = Math.floor(f / 7);
    if (hash(sd) > 0.35) {
      const sx = hash(sd * 1.9) * 720;
      layers.push(<div key="scratch" style={{position: 'absolute', top: 0, bottom: 0,
        left: sx + 'px', width: 2,
        background: 'rgba(255,255,255,0.35)', opacity: (0.4 + hash(sd * 3.3) * 0.6) * K}}/>);
    }
    [0, 1, 2, 3].forEach((i) => {
      const s2 = Math.floor(f / 4) * 4 + i;
      if (hash(s2) <= 0.6) return;
      layers.push(<div key={'sp' + i} style={{position: 'absolute',
        left: (hash(s2 * 1.7) * 700) + 'px', top: (hash(s2 * 2.9) * 1240) + 'px',
        width: 3 + hash(s2 * 4.1) * 4, height: 3 + hash(s2 * 4.1) * 4,
        borderRadius: 999, background: 'rgba(255,255,255,0.75)',
        opacity: 0.6 * K}}/>);
    });
  }

  // ⑦ 可选标签（左上小胶囊，demo/对账用）
  if (e.label) {
    layers.push(<div key="label" style={{position: 'absolute', left: 44, top: 44,
      background: 'rgba(255,255,255,0.92)', color: '#111', fontSize: 30, fontWeight: 700,
      padding: '8px 26px', borderRadius: 999, fontFamily: 'sans-serif'}}>{e.label}</div>);
  }

  // ⑧ 通用暗角（radial 半透明黑边，alpha 合成等效 multiply）
  if (style === 'vig') {
    layers.push(<div key="vig" style={{position: 'absolute', inset: 0,
      background: 'radial-gradient(ellipse at center, rgba(0,0,0,0) 55%, rgba(0,0,0,0.38) 100%)',
      opacity: K}}/>);
  }

  return (
    <AbsoluteFill pointerEvents="none">
      {layers}
    </AbsoluteFill>
  );
}

export const SCHEMAS = {
  Overlay: {
    label: ['str', false, '可选：左上角白胶囊标注文字（demo/对账用）'],
    style: ['str', false, '可选：叠层风格 vhs/crt/glitch/fog/vig/lightleak/dust（配合同名/同族 preset 烘色使用）'],
    intensity: ['float', false, '叠层强度 0~1（默认 1）'],
    fade: ['int', false, '首尾淡入淡出帧数（默认 0=硬切；跟镜切点建议 0）'],
  },
};
