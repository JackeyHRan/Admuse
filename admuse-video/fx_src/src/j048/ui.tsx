// J048 共享 UI 件（v4 重构 2026-09-13：从 InfoScreens48 抽出，供 overlays/screens_ch* 复用）
import React from 'react';
import {OffthreadVideo, AbsoluteFill, Img, interpolate, spring, staticFile, useCurrentFrame, useVideoConfig} from 'vk-fx';
import {J0411C as C} from '../j0411/J0411Extras';
export const clamp={extrapolateLeft:'clamp' as const,extrapolateRight:'clamp' as const};
export const pop=(f:number,fps:number,stiffness=260)=>spring({frame:f,fps,config:{damping:14,stiffness,mass:0.55}});
// J048 信息屏（长视频拆解语法，二轮逐镜研究回填 2026-09-12）：
// ①章卡＝模糊主题背景（broll 海报）+金金属大字+英文（shot-019/056 logo墙语法）
// ②卡片＝3D 微倾斜+分层阴影（shot-081 立体卡语法）+SVG 图标（非纯文字）
// ③数字＝金色金属滚动定格大字（长视频拆解 shot-037/125/132 语法）
// ④结构预告＝彩色分层带（shot-030 四层色带语法）
// 全屏屏＝暗底/模糊底+PiP（主入口负责）；浮卡＝右侧。

// v5 修复（2026-09-12 用户反馈 02/03 标题变金条）：background-clip:text+filter 在 headless 合成层上 flaky（同帧同组件时好时坏），
// 改纯色+textShadow 发光＝确定性渲染，视觉等价（card-test D/E 验证）。
export const Metal:React.FC<{t:string;size:number;ls?:number;gold?:boolean}>=({t,size,ls=4,gold})=>(
 <div style={{fontSize:size,fontWeight:900,letterSpacing:ls,lineHeight:1.12,
  color:gold?'#F2CE6E':'#E9EFF8',
  textShadow:gold?'0 2px 5px rgba(0,0,0,0.55), 0 0 20px rgba(229,181,75,0.3)':'0 2px 5px rgba(0,0,0,0.55)'}}>{t}</div>
);
// 模糊主题背景（章卡/数据屏用）
export const Blurred:React.FC<{src:string;dim?:number}>=({src,dim=0.55})=>(
 <AbsoluteFill>
  <img src={staticFile(src)} style={{position:'absolute',inset:0,width:'100%',height:'100%',objectFit:'cover',filter:'blur(10px) brightness(0.5)',transform:'scale(1.12)'}} alt=""/>
  <AbsoluteFill style={{background:`rgba(5,8,15,${dim})`}}/>
 </AbsoluteFill>
);
export const Dark:React.FC=()=>(<AbsoluteFill style={{background:'radial-gradient(120% 90% at 50% 10%,#101A2E 0%,#0A1120 46%,#060A13 100%)'}}/>);
// 3D 微倾斜卡壳（shot-081 语法：perspective + rotateY + 分层阴影）
export const Tilt:React.FC<{dir?:1|-1;children:React.ReactNode;style?:React.CSSProperties}>=({dir=1,children,style})=>(
 <div style={{transform:`perspective(900px) rotateY(${dir*-5}deg)`,transformStyle:'preserve-3d',
  boxShadow:'0 26px 50px rgba(0,0,0,0.6), 0 8px 18px rgba(0,0,0,0.4)',...style}}>{children}</div>
);
// ── SVG 图标库（24 网格，stroke 线性）──
export type IK='scissors'|'sparkle'|'shuffle'|'pen'|'gear'|'eye'|'redo'|'coin'|'chart'|'star'|'image'|'wave'|'story'|'mega'|'camera'|'cut'|'film'|'compass'|'check'|'play'|'send'|'bulb'|'target'|'shield'|'flask'|'user'|'filter'|'loop';
export const Ico:React.FC<{k:IK;s?:number;st?:string}>=({k,s=26,st='#B9C6DE'})=>{
 const p:Record<IK,React.ReactNode>={
  scissors:<><circle cx="7" cy="7" r="3.2"/><circle cx="7" cy="17" r="3.2"/><path d="M9.5 9.5 L20 20 M9.5 14.5 L20 4"/></>,
  sparkle:<path d="M12 3 L14 10 L21 12 L14 14 L12 21 L10 14 L3 12 L10 10 Z M19 4 L19.8 6.5 L22 7.3 L19.8 8 L19 10.5 L18.2 8 L16 7.3 L18.2 6.5 Z"/>,
  shuffle:<><path d="M3 7 L8 7 L17 17 L22 17"/><path d="M3 17 L8 17 L17 7 L22 7"/><path d="M19 4 L22 7 L19 10 M19 14 L22 17 L19 20"/></>,
  pen:<path d="M4 20 L6 14 L16 4 L20 8 L10 18 Z M14 6 L18 10"/>,
  gear:<><circle cx="12" cy="12" r="3.4"/><path d="M12 3.5 L13.2 6.4 L16.3 6 L16.6 9.1 L19.5 10.3 L17.7 12.9 L19.5 15.5 L16.6 16.7 L16.3 19.8 L13.2 19.4 L12 22.3 L10.8 19.4 L7.7 19.8 L7.4 16.7 L4.5 15.5 L6.3 12.9 L4.5 10.3 L7.4 9.1 L7.7 6 L10.8 6.4 Z"/></>,
  eye:<><path d="M2.5 12 C6 6.5,18 6.5,21.5 12 C18 17.5,6 17.5,2.5 12 Z"/><circle cx="12" cy="12" r="3"/></>,
  redo:<><path d="M20 12 A8 8 0 1 1 12 4"/><path d="M12 1 L17 4.5 L12 8"/></>,
  coin:<><ellipse cx="12" cy="7" rx="8" ry="3.4"/><path d="M4 7 L4 12 C4 13.9,7.6 15.4,12 15.4 C16.4 15.4,20 13.9,20 12 L20 7"/><path d="M4 12 L4 17 C4 18.9,7.6 20.4,12 20.4 C16.4 20.4,20 18.9,20 17 L20 12"/></>,
  chart:<><path d="M4 20 L4 4"/><path d="M4 20 L20 20"/><path d="M8 16 L12 10 L15 13 L20 6"/><path d="M17 6 L20 6 L20 9"/></>,
  star:<path d="M12 3.5 L14.6 9.2 L20.7 9.8 L16.1 13.9 L17.5 19.9 L12 16.6 L6.5 19.9 L7.9 13.9 L3.3 9.8 L9.4 9.2 Z"/>,
  image:<><rect x="3.5" y="5" width="17" height="14" rx="2"/><circle cx="9" cy="10" r="1.8"/><path d="M4.5 17 L10 12 L14 15.5 L17.5 12.5 L20 14.5"/></>,
  wave:<path d="M3 12 C5 7,7 7,9 12 C11 17,13 17,15 12 C17 7,19 7,21 12"/>,
  story:<><path d="M4 5 C8 3.5,12 3.5,16 5 L16 17 C12 15.5,8 15.5,4 17 Z"/><path d="M20 5 C17 4,15 4,15 5 L15 17 C15 18,17 18,20 19 Z"/></>,
  mega:<><path d="M4 10 L4 14 L8 14 L16 19 L16 5 L8 10 Z"/><path d="M16 9 C19 10,19 14,16 15"/></>,
  camera:<><rect x="3" y="7" width="13" height="11" rx="2"/><path d="M16 11 L21 8 L21 16 L16 13 Z"/><circle cx="9.5" cy="12.5" r="2.6"/></>,
  cut:<><rect x="5" y="4" width="4.4" height="16" rx="1"/><rect x="14.6" y="4" width="4.4" height="16" rx="1"/><path d="M9.4 8.5 L14.6 8.5 M9.4 12 L14.6 12 M9.4 15.5 L14.6 15.5"/></>,
  film:<><rect x="3.5" y="5" width="17" height="14" rx="2"/><path d="M8 5 L8 19 M16 5 L16 19 M3.5 9.5 L8 9.5 M3.5 14.5 L8 14.5 M16 9.5 L20.5 9.5 M16 14.5 L20.5 14.5"/></>,
  compass:<><circle cx="12" cy="12" r="8.5"/><path d="M15.5 8.5 L13.6 13.6 L8.5 15.5 L10.4 10.4 Z"/></>,
  check:<path d="M4.5 12.5 L10 18 L19.5 6.5"/>,
  play:<><rect x="4" y="5" width="16" height="14" rx="3"/><path d="M10.5 9.5 L16 12 L10.5 14.5 Z"/></>,
  send:<><path d="M4 12 L21 4 L16 20 L11.5 14 Z"/><path d="M11.5 14 L21 4"/></>,
  bulb:<><path d="M12 3 C8 3,6 6,6 9 C6 12,8 13.5,9 15.5 L9 18 L15 18 L15 15.5 C16 13.5,18 12,18 9 C18 6,16 3,12 3 Z"/><path d="M9.5 21 L14.5 21"/></>,
  target:<><circle cx="12" cy="12" r="8.5"/><circle cx="12" cy="12" r="4.8"/><circle cx="12" cy="12" r="1.4"/></>,
  shield:<><path d="M12 3 L19 6 L19 12 C19 17,16 20,12 21.5 C8 20,5 17,5 12 L5 6 Z"/><path d="M9 12 L11.5 14.5 L15.5 9.5"/></>,
  flask:<><path d="M10 3.5 L10 9 L5.5 18 C4.7 19.6,6 21,7.8 21 L16.2 21 C18 21,19.3 19.6,18.5 18 L14 9 L14 3.5"/><path d="M8 3.5 L16 3.5 M9 14 L15 14"/></>,
  user:<><circle cx="12" cy="8" r="3.6"/><path d="M5 20 C5.5 15.5,8.5 14,12 14 C15.5 14,18.5 15.5,19 20"/></>,
  filter:<path d="M4 5 L20 5 L13.5 13 L13.5 19 L10.5 21 L10.5 13 Z"/>,
  loop:<><path d="M5 9 C5 5.5,9 4.5,12 6.5 L15 4.5 L15 10 L10 10 L12.5 7.8 C10 6.3,7 7.3,7 9.5"/><path d="M19 15 C19 18.5,15 19.5,12 17.5 L9 19.5 L9 14 L14 14 L11.5 16.2 C14 17.7,17 16.7,17 14.5"/></>,
 };
 return <svg width={s} height={s} viewBox="0 0 24 24" fill="none" stroke={st} strokeWidth="1.9" strokeLinecap="round" strokeLinejoin="round">{p[k]}</svg>;
};
// 金色滚动定格大字（长视频拆解语法：跳变闪烁→定格金属金）
export const GoldNum:React.FC<{f:number;f0:number;k:string;v:string;size?:number}>=({f,f0,k,v,size=64})=>{
 const p=interpolate(f,[f0,f0+16],[0,1],clamp);
 const flick=0.55+0.45*Math.min(1,Math.max(0,(f-f0)/7));
 return (
  <div style={{opacity:p,transform:`scale(${interpolate(p,[0,1],[1.3,1],clamp)})`,textAlign:'center'}}>
   <div style={{fontSize:Math.round(size*.24),letterSpacing:4,color:'#7484A0',fontWeight:800,marginBottom:2}}>{k}</div>
   <div style={{fontSize:size,fontWeight:900,letterSpacing:1,lineHeight:1.05,
    color:'#F2CE6E',
    textShadow:'0 4px 10px rgba(0,0,0,0.6), 0 0 24px rgba(229,181,75,0.35)',
    opacity:flick}}>{v}</div>
  </div>
 );
};

// ── 章卡：模糊主题背景 + 金金属大字 + 英文 + tag 眉标（shot-019/056 语法）──
