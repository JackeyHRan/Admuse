// Hud48 —— J061 HUD 特效资产（自 J061FullEdit 本地组件抽出，特效 tsx 通道资产化）。
// 行为与 J061FullEdit 原实现逐式一致（Branding/MUSE/HookPip/BrollPip），仅把 TL 改成可注入：
//   tl 缺省 = window.VKFX_TL（videokit tsx 通道运行时注入的时间轴）。
// 资产登记：videokit fx/registry.py（watermark / hookpip / brollpip），卡片见 assets/fx-cards/自研/。
import React from 'react';
import {OffthreadVideo, Sequence, interpolate, staticFile, useCurrentFrame} from 'vk-fx';
import {C} from '../j0413/FocusScenes';

const defaultTL=()=> (typeof window!=='undefined'&&(window as any).VKFX_TL)||{segments:[],brand:''};

// 角标：右上白字（P04-1 人设口径）
export const Branding48:React.FC<{tl?:any}>=({tl=defaultTL()})=>{
 const f=useCurrentFrame();
 const on=tl.brandAt==null||f>=tl.brandAt;
 const brand=tl.brand??'';
 if(!brand)return null;
 return <div style={{position:'absolute',top:62,right:52,opacity:on?1:0}}>
  <span style={{fontSize:28,fontWeight:900,letterSpacing:4,color:'#fff',textShadow:'0 2px 10px rgba(0,0,0,0.55)'}}>{brand}</span>
 </div>;
};

// AI 水印：左下常驻 -3° 小牌（硬性约定 AI 标识；261004 改：右下→左下 26/40 + 整体缩小）
export const Muse48:React.FC<{tl?:any}>=({tl})=>{
 const f=useCurrentFrame();
 //videokit：受控模式（tl.brand 存在，含 ''）不出 MUSE·MCN 角标；J048/J061 原版缺省行为不变
 if(tl&&tl.brand!==undefined)return null;
 const pulse=0.5+0.18*Math.sin(f/18);
 return (
  <div style={{position:'absolute',left:26,bottom:40,transform:'rotate(-3deg)',
   display:'flex',alignItems:'center',gap:8,
   background:'rgba(10,8,6,0.42)',border:'1.2px solid rgba(255,255,255,0.5)',borderRadius:9,
   padding:'6px 12px',backdropFilter:'blur(2px)'}}>
   <div style={{width:8,height:8,borderRadius:'50%',background:'#FFD24D',boxShadow:`0 0 ${5+pulse*7}px rgba(255,210,77,${pulse+0.3})`}}/>
   <div style={{display:'flex',flexDirection:'column',lineHeight:1.15}}>
    <div style={{fontSize:13,fontWeight:900,letterSpacing:2,color:'rgba(255,255,255,0.92)'}}>MUSE·MCN</div>
    <div style={{fontSize:10,letterSpacing:1.5,color:'rgba(255,255,255,0.68)'}}>AI 生成内容</div>
   </div>
  </div>
 );
};

// watermark 资产 = Branding + MUSE + AIGC 警示（一个 kind 一个组件，registry 口径）
// AI 标识底部通栏（videokit，J110 口径；改版：去背景通栏牌，只留一行白字+轻投影，bottom 几何不变）。
//改名为 legacy：现行默认 AIGC 警示 = 左下 MUSE「AI生成」logo（AiBannerMuse48，Muse 警示语）；
// 仅显式传 ai_banner 时才回退本底部通栏文字（旧行为兼容旧工单）。
 export const AiBanner48Legacy:React.FC<{text?:string}>=({text})=>{
 if(!text)return null;
 return <div style={{position:'absolute',left:0,right:0,bottom:0,height:44,display:'flex',alignItems:'center',justifyContent:'center'}}>
  <div style={{fontSize:22,color:'#fff',letterSpacing:4,textShadow:'0 2px 10px rgba(0,0,0,0.55)'}}>{text}</div>
 </div>;
};

//：默认 AIGC 警示 = 左下 MUSE「AI生成」logo（AiBannerMuse48，Muse 警示语，默认左下 26/40 宽 112）；
// 显式传 ai_banner → legacy 底部通栏文字（AiBanner48Legacy，旧行为兼容旧工单）；
// brand 角标（右上）在场时不叠 logo（旧工单兼容口径；logo 已移左下，不再与角标同位）。
export const Watermark48:React.FC<{tl?:any}>=({tl=defaultTL()})=>{
 const brand=tl.brand??'';
 const ai=tl.aiBanner??'';
 return <><Branding48 tl={tl}/><Muse48 tl={tl}/>{ai&&<AiBanner48Legacy text={ai}/>}{!ai&&!brand&&<AiBannerMuse48/>}</>;
};

// J061 v7：开场 PIP 重做（方形/圆角方 + 段跟原片嘴型同步 + 呼吸缩放 + 金角标 + 金晕脉动）。
// 同步根因（原注释保留）：预裁 s06_face.mp4 固定 0 帧起点循环 → 开场口播是 S01，嘴型错位；
// 改段跟：直接播 TL.segments[0] 原片，嵌套 Sequence from=-(hookStart-segStart) 对齐绝对时间轴。
export const HookPip48:React.FC<{tl?:any}>=({tl=defaultTL()})=>{
 const f=useCurrentFrame();
 const seg=(tl.segments as any[]).find((s:any)=>f+19>=s.start&&f+19<s.end)??tl.segments[0];
 const hk=(tl.events as any[]).find((e:any)=>e.kind==='goldbevelhook'||e.kind==='hooktitle'); // 旧名兼容（j061gt/GT manifest）
 const A=-(hk.start-seg.start); // 子帧 f-A = 绝对帧-段起 = 视频帧（嘴型同步）
 const D=300;
 const face=seg.face;
 const scale=Math.min(D*.66/face.h,D*.72/face.w);
 const tx=Math.min(0,Math.max(D-768*scale,D/2-face.cx*scale));
 const ty=Math.min(0,Math.max(D-1344*scale,D*.42-face.cy*scale));
 const p=interpolate(f,[10,26],[0,1],{extrapolateLeft:'clamp',extrapolateRight:'clamp'});
 const breathe=1+0.025*Math.sin(f*0.05);
 const glow=0.26+0.15*Math.sin(f*0.07);
 // J061 v7.5（A13 视觉回炉，同步逻辑未动）：四角 30×5 金条 / outline 4px / 内晕压角 / 金晕加宽
 const LB=30,TK=5,OF=16;
 const HPOS=[{left:OF,top:OF},{left:D-OF-LB,top:OF},{left:OF,top:D-OF-TK},{left:D-OF-LB,top:D-OF-TK}];
 const VPOS=[{left:OF,top:OF},{left:D-OF-TK,top:OF},{left:OF,top:D-OF-LB},{left:D-OF-TK,top:D-OF-LB}];
 const CBAR={background:'#FFD24D',borderRadius:2.5,boxShadow:'0 0 8px rgba(255,210,77,0.5), 0 1px 4px rgba(0,0,0,0.6)'};
 return <div style={{position:'absolute',left:384-D/2,top:540,width:D,height:D,borderRadius:26,overflow:'hidden',
  opacity:p,transform:`scale(${(0.92+0.08*p)*breathe})`,
  outline:'4px solid rgba(243,236,221,0.88)',boxShadow:`0 16px 44px rgba(0,0,0,0.65), 0 0 42px rgba(229,181,75,${glow})`,
  background:'#0B0907'}}>
  <Sequence from={A} layout="none">
   <OffthreadVideo src={staticFile(seg.src)} startFrom={0} muted
    style={{position:'absolute',left:0,top:0,width:768,height:1344,transformOrigin:'0 0',transform:`translate(${tx}px,${ty}px) scale(${scale})`}}/>
  </Sequence>
  <div style={{position:'absolute',inset:0,pointerEvents:'none',
   background:'radial-gradient(135% 135% at 50% 42%, rgba(0,0,0,0) 52%, rgba(0,0,0,0.34) 100%)'}}/>
  {HPOS.map((s,i)=>(<div key={'h'+i} style={{position:'absolute',left:s.left,top:s.top,width:LB,height:TK,...CBAR}}/>))}
  {VPOS.map((s,i)=>(<div key={'v'+i} style={{position:'absolute',left:s.left,top:s.top,width:TK,height:LB,...CBAR}}/>))}
 </div>;
};

// BrollPip —— b-roll 全屏期间人在场（左下 180 圆，段跟 + 人脸裁切）。原 J061FullEdit <Host pip/> 的 pip 分支，逐式一致。
export const BrollPip48:React.FC<{tl?:any}>=({tl=defaultTL()})=>{
 const f=useCurrentFrame();
 const seg=(tl.segments as any[]).find((s:any)=>f>=s.start&&f<s.end);
 if(!seg)return null;
 // GT 对齐：段内多 face 子窗逐帧查 face（原版 <Host pip/> 同式）；无 faces 时回落 seg.face
 const lf=f-seg.start;
 const shots=(seg.faces&&seg.faces.length?seg.faces:[{start:0,end:seg.end-seg.start,face:seg.face}]);
 const face=((shots.find((x:{start:number;end:number;face:any})=>lf>=x.start&&lf<x.end)||shots[shots.length-1]) as any).face;
 const D0=180,D1=180;
 const scale=Math.min(D0*.66/face.h,D1*.72/face.w);
 const tx=Math.min(0,Math.max(D0-768*scale,D0/2-face.cx*scale));
 const ty=Math.min(0,Math.max(D1-1344*scale,D1*.42-face.cy*scale));
 const pos={position:'absolute' as const,left:48,top:880,width:D0,height:D1,borderRadius:'50%',outline:'5px solid '+C.paper,boxShadow:'0 10px 30px #0007'};
 return <Sequence from={seg.start} durationInFrames={seg.end-seg.start} layout="none" name={`PiP-${seg.id}`}>
  <div style={{...pos,overflow:'hidden',background:'#0B0907'}}>
   <OffthreadVideo src={staticFile(seg.src)} startFrom={0} muted style={{position:'absolute',left:0,top:0,width:768,height:1344,transformOrigin:'0 0',transform:`translate(${tx}px,${ty}px) scale(${scale})`}}/>
  </div>
 </Sequence>;
};

// ai_banner_muse —— 左下 MUSE logo（资产开发，用户指定 SVG 92×29：图标+MUSE 字，
// 白 30% + 投影/内阴影水印质感）。原 SVG 内联进 JSX（纯函数帧渲、无 staticFile 加载竞态，
// filter 原样保留）。w=渲染宽（高按 29/92 比例自动跟，缺省 112≈35px 高，261004 自 140 缩小）；
// 缺省定位=左下角 left 26 / bottom 40（与 MUSE·MCN 牌同边距口径），显式 top/right 仍走旧
// 右上定位（缺省 62/52，legacy 工单兼容，如 vk-261002-1154-201c 像素复刻 top=232）；
// opacity 整体不透明度微调（缺省 1）。
export const AiBannerMuse48:React.FC<{e?:any}>=({e={}})=>{
 const w=e.w??112, op=e.opacity??1;
 const h=w*29/92;
 const useTR=e.top!==undefined||e.right!==undefined;
 const pos=useTR?{top:e.top??62,right:e.right??52}:{left:e.left??26,bottom:e.bottom??40};
 return <div style={{position:'absolute',...pos,width:w,height:h,opacity:op}}>
  <svg viewBox="0 0 92 29" fill="none" width={w} height={h} style={{display:'block'}}>
   <g filter="url(#filter0_di_1_9)">
    <path d="M39.2055 6.74C42.4455 6.74 43.5855 7.58 43.5855 9.84C43.5855 10.66 43.4655 11.56 43.2855 12.56L41.6255 22H38.9255L39.9455 16.24H34.5255L33.5055 22H30.8655L32.7855 11.22C33.1655 9.04 33.5655 7.84 34.9055 7.22C35.6855 6.86 36.8855 6.74 38.5655 6.74H39.2055ZM34.9055 14.06H40.3255L40.6055 12.52C40.7655 11.62 40.8855 10.82 40.8855 10.3C40.8855 9.18 40.4055 8.96 38.8055 8.96H38.2855C37.3055 8.96 36.6055 9.06 36.1855 9.4C35.7255 9.76 35.5455 10.44 35.3255 11.66L34.9055 14.06ZM44.5816 22L47.2616 6.86H49.9416L47.2816 22H44.5816ZM68.32 11.18H61.84L61.3 15.1H67.22L66.94 16.92H61.04L60.4 21.56H68L67.7 23.44H50.14L50.42 21.56H57.92L58.58 16.92H52.66L52.92 15.1H58.84L59.4 11.18H55.34C54.34 12.5 53.08 13.58 51.34 14.72L51.78 11.68C53.3 10.46 54.58 8.76 55.24 6.68H57.68C57.32 7.68 56.94 8.56 56.52 9.36H59.66L60.2 5.64H62.62L62.1 9.36H68.6L68.32 11.18ZM89.28 10.46H83.52C83.6 12.64 83.74 14.52 84.02 16.34C84.98 14.9 85.76 13.12 86.16 11.64H88.46C87.72 14.22 86.32 16.76 84.5 18.74C84.76 19.88 85.06 20.84 85.46 21.8H88.1L87.36 23.64H83.7C83.3 22.64 83 21.62 82.7 20.5C81.3 21.7 79.46 23 77.36 23.84L78.02 21.34C79.6 20.58 81.1 19.44 82.2 18.38C81.72 15.86 81.52 13.22 81.4 10.46H75.22C75.12 11.34 75.02 12.22 74.88 13.1H79.16C80.18 13.1 80.3 13.4 80.16 14.44C79.94 16.12 79.58 18.36 79.24 20.26H75.04L74.6 18.5H77.32C77.54 17.34 77.72 16.08 77.82 15.18C77.84 14.96 77.82 14.84 77.62 14.84H74.6C74.06 17.9 73.28 20.96 72.08 23.64H69.54C71.98 18.64 72.78 13.66 73.2 8.7H81.36C81.36 7.46 81.36 6.26 81.38 5.64H83.54C83.52 6.26 83.5 7.44 83.5 8.7H89.54L89.28 10.46ZM88.18 8.3H85.72C85.34 7.5 84.96 6.72 84.64 5.96H86.84C87.24 6.74 87.7 7.48 88.18 8.3Z" fill="white" fillOpacity="0.3" style={{fill:'white',fillOpacity:0.3}}/>
   </g>
   <g filter="url(#filter1_di_1_9)">
    <path d="M14.3091 5.52834C16.3138 5.52837 18.1461 6.33283 19.4898 7.64052C20.9125 8.16506 21.8607 9.45853 21.8608 11.0896C21.8608 11.4848 21.8032 11.8656 21.7027 12.2321C21.7098 12.311 21.7319 12.3901 21.7319 12.4762L22.0118 15.9546L23.0325 15.3936L22.7877 12.3902C22.7518 11.8729 22.6657 11.3772 22.5436 10.8887L24.9005 12.1747L24.9222 12.1817C26.3593 12.9649 26.3593 15.0348 24.9222 15.8252L19.5758 18.7496C19.2238 18.9436 18.9436 19.231 18.7496 19.5758L15.8252 24.9222C15.43 25.6406 14.7184 25.9996 13.9999 25.9996C13.2815 25.9996 12.5699 25.6406 12.1747 24.9222L9.2503 19.5758C9.05629 19.2238 8.7761 18.9436 8.42404 18.7496L3.0777 15.8252C1.64077 15.0419 1.64076 12.9721 3.0777 12.1817L6.1965 10.4788C6.00249 11.0968 5.87304 11.7436 5.82992 12.4118L5.64312 15.2285C5.63594 15.3219 5.57119 15.509 5.51371 15.588L5.4493 15.6741L6.3833 16.1841C6.5485 15.9471 6.67791 15.5808 6.69951 15.2935L6.88631 12.4762C7.14512 8.56744 10.3931 5.52834 14.3091 5.52834ZM19.1232 14.7401C18.6058 15.1568 17.5497 15.4369 16.3212 15.4369C15.2362 15.4369 14.2729 15.2143 13.7124 14.8765C12.2611 15.5448 11.406 16.989 11.3197 18.7636L11.2266 20.5461L13.2814 24.2968C13.4898 24.6704 13.8422 24.7137 13.9859 24.7137C14.1297 24.7137 14.4815 24.6773 14.6898 24.2968L17.6141 18.9504C17.9231 18.39 18.383 17.9301 18.9434 17.6212L20.7616 16.6298C20.4455 15.7028 19.8489 15.0778 19.1232 14.7401ZM22.0476 18.6055V18.5844C22.0691 18.5557 22.0839 18.5411 22.0839 18.5411C22.0839 18.5411 22.0763 18.5624 22.0476 18.6055ZM13.1807 7.9784C11.5712 7.97848 10.2634 9.23599 10.2634 10.788C10.2634 12.4191 11.6003 13.655 13.3751 13.655H13.4753C13.971 13.2311 15.0993 12.9295 16.3136 12.9295C17.5279 12.9295 18.5771 13.2023 19.0945 13.6047C20.2082 13.3604 20.7903 12.2179 20.7903 11.0826C20.7903 9.65273 19.8132 8.59655 18.3619 8.45272L13.2744 7.98543H13.1807V7.9784ZM18.2395 9.55186C18.5485 9.55186 18.7999 9.79641 18.7999 10.0982V11.729C18.7999 12.0308 18.5485 12.2754 18.2395 12.2754C17.9306 12.2754 17.6791 12.0308 17.6791 11.729V10.0982C17.6791 9.79641 17.9306 9.55186 18.2395 9.55186ZM13.7628 9.35803C13.9927 9.14246 14.3594 9.14976 14.575 9.3797L15.4803 10.3278C15.6958 10.5577 15.696 10.9102 15.4733 11.1329L14.5603 12.0382C14.4526 12.146 14.3089 12.2034 14.158 12.2034C14.0073 12.2033 13.8636 12.146 13.7487 12.0312H13.7411C13.5184 11.8013 13.5185 11.4418 13.7411 11.219L14.2588 10.709L13.7411 10.1702C13.5256 9.94032 13.5329 9.57361 13.7628 9.35803ZM12.1677 3.07768C12.9509 1.64073 15.0201 1.64081 15.8106 3.07768L16.7662 4.83091C15.9903 4.59385 15.1641 4.46494 14.3091 4.46492C13.1594 4.46492 12.0599 4.69448 11.0539 5.11843L12.1677 3.07768Z" fill="white" fillOpacity="0.3" style={{fill:'white',fillOpacity:0.3}}/>
   </g>
   <defs>
    <filter id="filter0_di_1_9" x="28.8655" y="4.64" width="62.6745" height="22.2" filterUnits="userSpaceOnUse" colorInterpolationFilters="sRGB">
     <feFlood floodOpacity="0" result="BackgroundImageFix"/>
     <feColorMatrix in="SourceAlpha" type="matrix" values="0 0 0 0 0 0 0 0 0 0 0 0 0 0 0 0 0 0 127 0" result="hardAlpha"/>
     <feOffset dy="1"/>
     <feGaussianBlur stdDeviation="1"/>
     <feComposite in2="hardAlpha" operator="out"/>
     <feColorMatrix type="matrix" values="0 0 0 0 0 0 0 0 0 0 0 0 0 0 0 0 0 0 0.08 0"/>
     <feBlend mode="normal" in2="BackgroundImageFix" result="effect1_dropShadow_1_9"/>
     <feBlend mode="normal" in="SourceGraphic" in2="effect1_dropShadow_1_9" result="shape"/>
     <feColorMatrix in="SourceAlpha" type="matrix" values="0 0 0 0 0 0 0 0 0 0 0 0 0 0 0 0 0 0 127 0" result="hardAlpha"/>
     <feOffset/>
     <feGaussianBlur stdDeviation="1"/>
     <feComposite in2="hardAlpha" operator="arithmetic" k2="-1" k3="1"/>
     <feColorMatrix type="matrix" values="0 0 0 0 0 0 0 0 0 0 0 0 0 0 0 0 0 0 0.08 0"/>
     <feBlend mode="normal" in2="shape" result="effect2_innerShadow_1_9"/>
    </filter>
    <filter id="filter1_di_1_9" x="-1.90735e-06" y="0.999998" width="28" height="27.9996" filterUnits="userSpaceOnUse" colorInterpolationFilters="sRGB">
     <feFlood floodOpacity="0" result="BackgroundImageFix"/>
     <feColorMatrix in="SourceAlpha" type="matrix" values="0 0 0 0 0 0 0 0 0 0 0 0 0 0 0 0 0 0 127 0" result="hardAlpha"/>
     <feOffset dy="1"/>
     <feGaussianBlur stdDeviation="1"/>
     <feComposite in2="hardAlpha" operator="out"/>
     <feColorMatrix type="matrix" values="0 0 0 0 0 0 0 0 0 0 0 0 0 0 0 0 0 0 0.08 0"/>
     <feBlend mode="normal" in2="BackgroundImageFix" result="effect1_dropShadow_1_9"/>
     <feBlend mode="normal" in="SourceGraphic" in2="effect1_dropShadow_1_9" result="shape"/>
     <feColorMatrix in="SourceAlpha" type="matrix" values="0 0 0 0 0 0 0 0 0 0 0 0 0 0 0 0 0 0 127 0" result="hardAlpha"/>
     <feOffset/>
     <feGaussianBlur stdDeviation="1"/>
     <feComposite in2="hardAlpha" operator="arithmetic" k2="-1" k3="1"/>
     <feColorMatrix type="matrix" values="0 0 0 0 0 0 0 0 0 0 0 0 0 0 0 0 0 0 0.08 0"/>
     <feBlend mode="normal" in2="shape" result="effect2_innerShadow_1_9"/>
    </filter>
   </defs>
  </svg>
 </div>;
};
