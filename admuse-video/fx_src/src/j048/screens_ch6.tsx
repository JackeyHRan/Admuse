// J048 CH6 屏（v4 竖屏重构）：冷启动浮卡 / 闭环环图（j046 迁移+竖屏调参）/ 花字 WordPop v3（两态统一荧光笔划线样式）
import React from 'react';
import {AbsoluteFill, OffthreadVideo, interpolate, spring, staticFile, useCurrentFrame, useVideoConfig} from 'vk-fx';
import {clamp, pop, Metal} from './ui';

// ── 冷启动 浮卡（竖屏右浮卡：基线+探索预算 → 第一圈燃料）──
export const ColdStartCard:React.FC<{e:any}>=({e})=>{
 const f=useCurrentFrame();const dur=e.end-e.start;
 const ap=pop(f,24,240);const out=interpolate(f,[dur-5,dur],[1,0],clamp);
 return (
  <div style={{position:'absolute',right:16,top:400,width:352,height:420,opacity:Math.min(interpolate(ap,[0,1],[0,1],clamp),out),
   transform:`translateY(${(1-ap)*16}px)`,transformOrigin:'50% 0',
   border:'2px solid rgba(150,170,205,0.4)',borderRadius:16,overflow:'hidden',
   background:'linear-gradient(163deg,#121826 0%,#0A0E17 60%,#070A11 100%)',
   boxShadow:'0 22px 48px rgba(0,0,0,0.62)'}}>
   <div style={{padding:'18px 22px 0'}}>
    <div style={{fontSize:10,letterSpacing:3,color:'#66758F'}}>COLD START</div>
    <div style={{fontSize:20,fontWeight:800,letterSpacing:4,color:'#C7D2E4',marginTop:2}}>第一圈的反馈从哪来</div>
   </div>
   <div style={{margin:'14px 22px 0',border:'2px solid rgba(158,174,204,0.4)',borderRadius:12,padding:'14px 16px'}}>
    <div style={{display:'flex',alignItems:'center',gap:8,marginBottom:6}}>
     <svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="#8FA3C8" strokeWidth="1.9"><path d="M5 9 C5 5.5,9 4.5,12 6.5 L15 4.5 L15 10 L10 10 L12.5 7.8 C10 6.3,7 7.3,7 9.5"/><path d="M19 15 C19 18.5,15 19.5,12 17.5 L9 19.5 L9 14 L14 14 L11.5 16.2 C14 17.7,17 16.7,17 14.5"/></svg>
     <span style={{fontSize:15,letterSpacing:3,color:'#8FA3C8',fontWeight:800}}>基线</span>
    </div>
    <div style={{fontSize:18,fontWeight:800,letterSpacing:1,color:'#F0E9D8'}}>标准训练先跑起来</div>
   </div>
   <div style={{margin:'10px 22px 0',border:'2px solid #E5B54B',borderRadius:12,padding:'14px 16px',background:'rgba(229,181,75,0.08)'}}>
    <div style={{display:'flex',alignItems:'center',gap:8,marginBottom:6}}>
     <svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="#FFD24D" strokeWidth="1.9"><circle cx="12" cy="12" r="8.5"/><circle cx="12" cy="12" r="4.8"/></svg>
     <span style={{fontSize:15,letterSpacing:3,color:'#FFD24D',fontWeight:800}}>＋ 探索预算</span>
    </div>
    <div style={{fontSize:18,fontWeight:800,letterSpacing:1,color:'#F0E9D8'}}>主动试新策略（花钱买的）</div>
   </div>
   <div style={{margin:'14px 22px 0',textAlign:'center',opacity:interpolate(f,[e.fuel??30,(e.fuel??30)+10],[0,1],clamp)}}>
    <div style={{fontSize:24,color:'#E5B54B',marginBottom:6}}>↓</div>
    <div style={{display:'inline-block',border:'3px solid #E5B54B',borderRadius:10,padding:'10px 20px',
     background:'rgba(229,181,75,0.12)',boxShadow:'0 0 24px rgba(229,181,75,0.25)'}}>
     <span style={{fontSize:21,fontWeight:900,letterSpacing:3,color:'#FFD24D'}}>第一圈的燃料</span>
    </div>
   </div>
  </div>
 );
};

// ── 闭环环图（j046 LoopDiagram 迁移：四节点顺时针环+巡走光点；竖屏中心 (384,600) R=250）──
export type LoopNode={cn:string;en:string;icon:'play'|'send'|'chart'|'bulb';at:number};
const NodeIcon6:React.FC<{k:string}>=({k})=>{
 const st='#FFD24D';
 if(k==='play')return <svg width="44" height="44" viewBox="0 0 44 44" style={{marginBottom:6}}>
  <rect x="7" y="8" width="30" height="28" rx="5" fill="none" stroke={st} strokeWidth="3"/>
  <path d="M19 15 L30 22 L19 29 Z" fill="none" stroke={st} strokeWidth="2.6" strokeLinejoin="round"/></svg>;
 if(k==='send')return <svg width="44" height="44" viewBox="0 0 44 44" style={{marginBottom:6}}>
  <path d="M8 22 L36 9 L28 35 L20 26 Z" fill="none" stroke={st} strokeWidth="3" strokeLinejoin="round"/>
  <path d="M20 26 L36 9" stroke={st} strokeWidth="2.4"/></svg>;
 if(k==='chart')return <svg width="44" height="44" viewBox="0 0 44 44" style={{marginBottom:6}}>
  <path d="M8 34 L16 22 L24 28 L36 10" fill="none" stroke={st} strokeWidth="3" strokeLinecap="round" strokeLinejoin="round"/>
  <path d="M29 10 L36 10 L36 17" fill="none" stroke={st} strokeWidth="3" strokeLinecap="round" strokeLinejoin="round"/></svg>;
 return <svg width="44" height="44" viewBox="0 0 44 44" style={{marginBottom:6}}>
  <path d="M22 7 C13 7,8 14,8 20 C8 26,12 30,16 33 L16 37 L28 37 L28 33 C32 30,36 26,36 20 C36 14,31 7,22 7 Z" fill="none" stroke={st} strokeWidth="3" strokeLinejoin="round"/>
  <path d="M17 41 L27 41" stroke={st} strokeWidth="3" strokeLinecap="round"/></svg>;
};
const LoopNodeV6:React.FC<{n:LoopNode;cx:number;cy:number;f:number;last:boolean}>=({n,cx,cy,f,last})=>{
 const {fps}=useVideoConfig();
 const revealed=f>=n.at;
 const rp=spring({frame:f-n.at,fps,config:{damping:24,stiffness:220,mass:0.6}});
 const qo=revealed?interpolate(rp,[0.25,1],[1,0],clamp):1;
 return (
  <div style={{position:'absolute',left:cx-75,top:cy-75,width:150,height:150,borderRadius:'50%',
   display:'flex',flexDirection:'column',alignItems:'center',justifyContent:'center',
   background:'radial-gradient(80% 80% at 50% 32%,#182236 0%,#0C1220 70%)',
   border:last?'3px solid #E5B54B':'2px solid rgba(158,174,204,0.4)',
   boxShadow:last?'0 0 34px rgba(229,181,75,0.4)':'0 12px 26px rgba(0,0,0,0.5)'}}>
   {revealed?(
    <div style={{opacity:interpolate(rp,[0,1],[0,1],clamp),transform:`scale(${interpolate(rp,[0,1],[0.9,1],clamp)})`,display:'flex',flexDirection:'column',alignItems:'center'}}>
     <NodeIcon6 k={n.icon}/>
     <Metal t={n.cn} size={24} ls={6}/>
     <div style={{fontSize:15,letterSpacing:4,color:'#7484A0',fontWeight:700,marginTop:4}}>{n.en}</div>
    </div>
   ):(
    <div style={{opacity:qo,display:'flex',alignItems:'center',justifyContent:'center'}}>
     <svg width="64" height="64" viewBox="0 0 64 64">
      <circle cx="32" cy="32" r="26" fill="none" stroke="#D8E4FF" strokeWidth="2" opacity="0.8"/>
      <path d="M22 22 C22 12,44 12,42 26 C40 35,30 33,30 41" fill="none" stroke="#F5F8FF" strokeWidth="4.5" strokeLinecap="round" opacity="0.95"/>
      <circle cx="30.5" cy="49" r="3.4" fill="#F5F8FF" opacity="0.95"/>
     </svg>
    </div>
   )}
  </div>
 );
};
export const LoopDiagram48:React.FC<{e:any}>=({e})=>{
 const f=useCurrentFrame();const dur=e.end-e.start;
 const inO=interpolate(f,[0,10],[0,1],clamp);
 const out=interpolate(f,[dur-5,dur],[1,0],clamp);
 const nodes:LoopNode[]=e.nodes??[];
 const revealed=nodes.filter((n:LoopNode)=>f>=n.at).length;
 const allIn=revealed>=nodes.length;
 const firstReveal=allIn?nodes[nodes.length-1].at+8:-1;
 const dotA=allIn?(((f-firstReveal)%140)/140)*360-90:-90;
 // v7.5 A10：环心上提 640→600——底部“反馈”节点与冻结 pill（top 930，J061FullEdit）间距 15→55px
 const R=200,cx=384,cy=600;
 const cIn=interpolate(f,[0,14],[0,1],clamp);
 return (
  <AbsoluteFill style={{opacity:Math.min(inO,out)}}>
   {/* J061 v6：bgSrc——同主题 b-roll 视频作背景（模糊+压暗+中心遮罩），与上一镜 b-roll 视觉连续；
        J048 无 bgSrc 时保持原纯渐变背景 */}
   {e.bgSrc&&<><OffthreadVideo src={staticFile(e.bgSrc)} startFrom={0} muted
     style={{position:'absolute',inset:0,width:'100%',height:'100%',objectFit:'cover',filter:'blur(7px) brightness(0.34) saturate(0.8)'}}/>
    <AbsoluteFill style={{background:'radial-gradient(58% 44% at 50% 48%,rgba(6,10,19,0.9) 0%,rgba(6,10,19,0.4) 55%,rgba(6,10,19,0.8) 100%)'}}/></>}
   <AbsoluteFill style={{background:'radial-gradient(120% 90% at 50% 8%,#101A2E 0%,#0A1120 44%,#060A13 100%)',opacity:e.bgSrc?0.35:1}}/>
   <div style={{position:'absolute',left:cx-300,top:cy-300,width:600,height:600}}>
    <ArcArrows6 o={0.8}/>
    {allIn&&(
     <div style={{position:'absolute',left:300+R*Math.cos(dotA*Math.PI/180)-5,top:300+R*Math.sin(dotA*Math.PI/180)-5,
      width:10,height:10,borderRadius:'50%',background:'#FFD24D',boxShadow:'0 0 14px rgba(255,210,77,0.9)'}}/>
    )}
   </div>
   <div style={{position:'absolute',left:cx-120,top:cy-120,width:240,height:240,borderRadius:'50%',
    display:'flex',flexDirection:'column',alignItems:'center',justifyContent:'center',
    opacity:cIn,background:'radial-gradient(70% 70% at 50% 40%,rgba(16,26,46,0.9) 0%,rgba(6,10,19,0.55) 75%,transparent 100%)'}}>
    <Metal t={e.title} size={60} ls={8}/>
    <div style={{fontSize:13,letterSpacing:8,color:'#7484A0',fontWeight:700,marginTop:8}}>{e.titleEn}</div>
   </div>
   {nodes.map((n,i)=>{
    const pos=[[cx,cy-R],[cx+R,cy],[cx,cy+R],[cx-R,cy]][i];
    return <LoopNodeV6 key={i} n={n} cx={pos[0]} cy={pos[1]} f={f} last={i===revealed-1&&revealed>0}/>;
   })}
   {/* v7.5 A10：footer 上提 bottom 180→270（原 y≈1149 撞字幕区 1090-1163，与冻结 pill 文案重复压行） */}
   <div style={{position:'absolute',bottom:270,left:0,right:0,textAlign:'center',
    fontSize:14,letterSpacing:4,color:'#5F6E8C',opacity:interpolate(f,[24,36],[0,1],clamp)}}>
    {e.footer}
   </div>
  </AbsoluteFill>
 );
};
const ArcArrows6:React.FC<{o:number}>=({o})=>{
 const R=200,cx=300,cy=300;
 const a=(deg:number)=>(deg-90)*Math.PI/180;
 const arcs:[number,number][]=[[26,64],[116,154],[206,244],[296,334]];
 return (
  <svg width="600" height="600" viewBox="0 0 600 600" style={{position:'absolute',inset:0,opacity:o}}>
   {arcs.map(([s,en],i)=>{
    const x1=cx+R*Math.cos(a(s)),y1=cy+R*Math.sin(a(s));
    const x2=cx+R*Math.cos(a(en)),y2=cy+R*Math.sin(a(en));
    const hr=en*Math.PI/180;
    return (
     <g key={i}>
      <path d={`M ${x1} ${y1} A ${R} ${R} 0 0 1 ${x2} ${y2}`} fill="none" stroke="rgba(158,174,204,0.5)" strokeWidth="2.5" strokeDasharray="10 8"/>
      <path d={`M ${x2} ${y2} L ${x2-14*Math.cos(hr-0.5)} ${y2-14*Math.sin(hr-0.5)} M ${x2} ${y2} L ${x2-14*Math.cos(hr+0.5)} ${y2-14*Math.sin(hr+0.5)}`}
       stroke="rgba(229,181,75,0.8)" strokeWidth="2.5" strokeLinecap="round"/>
     </g>
    );
   })}
  </svg>
 );
};

// ── 花字 v3（两态统一「荧光笔划线」——白字黑描边叠手绘黄 marker 划带；
//    subtle=顶部轻划（60px）；strong=下置重锤（96px+首帧抖动）。弹入过冲/硬切消失保留）──

// 手绘荧光笔横带路径：上下缘微波浪 + 端头斜切，确定性伪随机（sin hash，无随机源）
const markerBand=(w:number,h:number,seed:number)=>{
 const fr=(x:number)=>x-Math.floor(x);
 const jit=(i:number)=>fr(Math.sin(seed*12.9898+i*78.233)*43758.5453)-0.5; // -0.5..0.5
 const n=(v:number)=>v.toFixed(1);
 const edge=(i:number)=>h*(0.14+((jit(i)+0.5)*0.10)); // 边缘波动 0.14h..0.24h
 return [
  `M ${n(w*0.02+jit(0)*w*0.015)},${n(h*0.26+edge(1))}`,
  `Q ${n(w*0.24)},${n(h*0.16+edge(3))} ${n(w*0.5)},${n(h*0.21+edge(5))}`,
  `Q ${n(w*0.76)},${n(h*0.25+edge(7))} ${n(w*0.98-jit(8)*w*0.015)},${n(h*0.18+edge(9))}`,
  `L ${n(w*0.965-jit(10)*w*0.015)},${n(h*0.74+edge(11))}`,
  `Q ${n(w*0.7)},${n(h*0.86+edge(13))} ${n(w*0.42)},${n(h*0.81+edge(15))}`,
  `Q ${n(w*0.14)},${n(h*0.74+edge(17))} ${n(w*0.025+jit(18)*w*0.015)},${n(h*0.66+edge(19))}`,
  'Z'].join(' ');
};

// 荧光笔划带：主划 + 半透明叠划（marker 双笔触质感），入场随弹入从中心展开
const MarkerSwipe:React.FC<{w:number;h:number;seed:number;grow:number}>=({w,h,seed,grow})=>(
 <svg width={w} height={h} viewBox={`0 0 ${w} ${h}`} style={{position:'absolute',left:'50%',top:'50%',
  transform:`translate(-50%,-38%) rotate(-2.5deg) scale(${grow.toFixed(3)})`,overflow:'visible',opacity:0.95}}>
  <path d={markerBand(w,h,seed)} fill='#EDC33A'/>
  <path d={markerBand(w*0.9,h*0.52,seed+7)} fill='#DCAE2B' opacity={0.4}
   transform={`translate(${(w*0.04).toFixed(1)},${(h*0.24).toFixed(1)})`}/>
 </svg>
);

export const WordPop48:React.FC<{e:any}>=({e})=>{
 const f=useCurrentFrame();const dur=e.end-e.start;
 const ap=pop(f,24,320);
 const out=interpolate(f,[dur-4,dur],[1,0],clamp);
 const strong=e.strong===true; //：去掉 strong 下置坐字幕槽设计，top 固定 175，strong 仅保留重锤视觉
 const text:string=e.text||'';
 //J212 实锤：strong 固定 96px，9 字句宽 ≈1073px 直接溢出 768 画幅（左右各裁半字）。
 // 按字数收字号：带宽 ≈1.12em/字 + 1.1em 端头余量，留 6% 边距（参考渲染与 DOM 通道 innerWidth=画幅宽同源）
 const fs=Math.min(strong?96:60,
  Math.floor(((typeof innerWidth==='number'&&innerWidth>0?innerWidth:768)*0.94)/(text.length*1.12+1.1)));
 // 划带随字数伸缩（≈1.12em/字 + 端头余量），高 ≈1.55em
 const w=Math.round(text.length*fs*1.12+fs*1.1);
 const h=Math.round(fs*1.55);
 const shake=strong&&f<8?Math.sin(f*2.2)*(1-f/8)*6:0;
 return (
  <div style={{position:'absolute',left:0,right:0,
   top:175,textAlign:'center',pointerEvents:'none',
   opacity:Math.min(interpolate(ap,[0,1],[0,1],clamp),out)}}>
   <div style={{display:'inline-block',position:'relative',lineHeight:1,
    transform:`scale(${interpolate(ap,[0,1],[strong?1.55:1.45,1],clamp)}) translateX(${shake}px) rotate(${strong?shake*0.12:-2}deg)`,
    transformOrigin:'50% 60%'}}>
    <MarkerSwipe w={w} h={h} seed={strong?3:11} grow={interpolate(ap,[0,1],[0.45,1],clamp)}/>
    <span style={{position:'relative',display:'block',lineHeight:1.15,fontSize:fs,fontWeight:900,letterSpacing:4,color:'#FFFFFF',whiteSpace:'nowrap',
     WebkitTextStroke:`${Math.round(fs*0.10)}px #1F1B16`,paintOrder:'stroke fill',
     textShadow:'0 4px 14px rgba(0,0,0,0.45)'}}>{text}</span>
   </div>
  </div>
 );
};
