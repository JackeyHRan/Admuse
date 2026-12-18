// J048 叠层包（v4 重构：盖在口播上的动效层；参数来源＝长视频拆解样本逐镜实拆）
import React from 'react';
import {AbsoluteFill, Img, spring, staticFile, useCurrentFrame, interpolate} from 'vk-fx';
import {clamp,Metal,GoldNum,Blurred} from './ui';
// ── v4 叠层包（2026-09-13 用户反馈：开头第一镜改口播 + 多做特效 + 论文原图/GPT 图叠层；长视频拆解语法：品牌词 chip / 满屏大字锤 / 数据大字 / 左侧 logo 卡停留 / 图卡右滑入）──
// v5：background-clip:text flaky → 纯色+发光（与 ui.Metal 同策略）
const goldG={color:'#EFC75E',textShadow:'0 4px 14px rgba(0,0,0,0.65), 0 0 26px rgba(229,181,75,0.35)'};
// ① 开场钩子大标题：盖在口播上（不再全屏压镜），金色金属大字，上三分之一
// v7.5 A11：大字 单色平金+泛光 → 纯色+分层 bevel 金属（无 background-clip/filter，Metal 口径）；副行 白→蓝灰让位金字主标题；字号/位置/时序不变
export const HookTitle48:React.FC<{e:any}>=({e})=>{
 const lf=useCurrentFrame();const du=e.end-e.start;
 const inP=spring({frame:lf,fps:30,config:{damping:15,stiffness:200,mass:0.7}});
 const out=lf>du-14?Math.max(0,1-(lf-(du-14))/14):1;
 return <AbsoluteFill style={{justifyContent:'flex-start',alignItems:'center',pointerEvents:'none'}}>
  <div style={{marginTop:150,transform:`scale(${0.82+0.18*inP}) translateY(${(1-inP)*-26}px)`,opacity:inP*out,textAlign:'center'}}>
   <div style={{fontSize:104,fontWeight:900,letterSpacing:8,color:'#F5D87A',
    textShadow:'0 1px 0 #C89B3C,0 2px 0 #A87E28,0 3px 0 #8A651D,0 4px 0 #6E4E14,0 5px 0 #52390E,0 10px 26px rgba(0,0,0,0.72),0 0 44px rgba(229,181,75,0.40)'}}>{e.text}</div>
   <div style={{marginTop:16,fontSize:26,fontWeight:700,letterSpacing:10,color:'#C7D2E4',opacity:0.88,textShadow:'0 2px 14px rgba(0,0,0,0.65)'}}>{e.small}</div>
  </div></AbsoluteFill>;
};
// ② 品牌词 chip：口播说到品牌词时右侧弹 pill（长视频拆解 shot-003 'ChatGPT 黑字' 语法）
export const BrandChip48:React.FC<{e:any}>=({e})=>{
 const lf=useCurrentFrame();const du=e.end-e.start;
 const inP=spring({frame:lf,fps:30,config:{damping:13,stiffness:240,mass:0.6}});
 const out=lf>du-10?Math.max(0,1-(lf-(du-10))/10):1;
 return <div style={{position:'absolute',right:44,top:e.y??300,opacity:out*inP,transform:`translateX(${(1-inP)*54}px) scale(${0.88+0.12*inP})`,pointerEvents:'none'}}>
  <div style={{display:'flex',alignItems:'center',gap:14,background:'rgba(9,13,22,0.9)',border:'1.5px solid rgba(229,181,75,0.75)',borderRadius:64,padding:'12px 28px',boxShadow:'0 10px 34px rgba(0,0,0,0.55)'}}>
   <div style={{width:10,height:10,borderRadius:'50%',background:'#E5B54B',boxShadow:'0 0 14px #E5B54B'}}/>
   <span style={{fontSize:34,fontWeight:900,color:'#fff',letterSpacing:1,whiteSpace:'nowrap'}}>{e.en}</span>
   <span style={{fontSize:23,fontWeight:600,color:'#C7D2E4',whiteSpace:'nowrap'}}>{e.zh}</span>
  </div></div>;
};
// ③ 满屏大字锤：白描边巨字+暗化背景（长视频拆解 shot-012 '乱' 语法）
export const BigChar48:React.FC<{e:any}>=({e})=>{
 const lf=useCurrentFrame();const du=e.end-e.start;
 const inP=spring({frame:lf,fps:30,config:{damping:16,stiffness:190,mass:0.8}});
 const out=lf>du-10?Math.max(0,1-(lf-(du-10))/10):1;
 return <AbsoluteFill style={{justifyContent:'center',alignItems:'center',background:'radial-gradient(ellipse at center,rgba(4,7,13,0.30) 0%,rgba(4,7,13,0.62) 100%)',opacity:out,pointerEvents:'none'}}>
  <div style={{fontSize:560,fontWeight:900,lineHeight:1.05,transform:`scale(${1.3-0.3*inP}) rotate(${(1-inP)*-5}deg)`,WebkitTextStroke:'10px rgba(255,255,255,0.94)',color:'rgba(255,255,255,0.10)',textShadow:'0 0 70px rgba(229,181,75,0.6)'}}>{e.text}</div>
 </AbsoluteFill>;
};
// ④ 数据大字：金色金属数字+白说明（长视频拆解 shot-037 数字定格语法）
export const DataChip48:React.FC<{e:any}>=({e})=>{
 const lf=useCurrentFrame();const du=e.end-e.start;
 const inP=spring({frame:lf,fps:30,config:{damping:14,stiffness:230,mass:0.6}});
 const out=lf>du-12?Math.max(0,1-(lf-(du-12))/12):1;
 return <div style={{position:'absolute',left:76,top:380,opacity:out*inP,transform:`translateY(${(1-inP)*-30}px) scale(${0.9+0.1*inP})`,pointerEvents:'none'}}>
  <div style={{background:'rgba(9,13,22,0.88)',border:'2px solid rgba(229,181,75,0.75)',borderRadius:22,padding:'22px 34px',boxShadow:'0 12px 40px rgba(0,0,0,0.55)'}}>
   <div style={{fontSize:92,fontWeight:900,letterSpacing:2,...goldG,filter:'drop-shadow(0 4px 16px rgba(0,0,0,0.6))'}}>{e.num}</div>
   <div style={{marginTop:10,fontSize:27,fontWeight:700,color:'#fff',letterSpacing:3,opacity:0.95}}>{e.zh}</div>
  </div></div>;
};
// ⑤ 论文原图卡：右滑入+金边+底部标签条（label/caption 给）
export const PCard48:React.FC<{e:any}>=({e})=>{
 const lf=useCurrentFrame();const du=e.end-e.start;
 const inP=spring({frame:lf,fps:30,config:{damping:16,stiffness:170,mass:0.8}});
 const out=lf>du-14?Math.max(0,1-(lf-(du-14))/14):1;
 const portrait=!!e.portrait;const big=!!e.big;
 // J061 v6：big 模式（竖屏论文原图大卡）：600 宽居中（fig1_hq 2167×1417≈1.53:1→390 高），J048 默认小右卡不变
 const w=big?600:portrait?268:340;const h=big?390:portrait?452:222;
 return <div style={{position:'absolute',left:big?(768-w)/2:undefined,right:big?undefined:34,top:big?450:e.top??316,opacity:out*inP,transform:`translateX(${(1-inP)*70}px) rotate(${(1-inP)*1.6}deg)`,pointerEvents:'none'}}>
  <div style={{border:'2px solid #E5B54B',borderRadius:16,overflow:'hidden',boxShadow:'0 16px 50px rgba(0,0,0,0.65)',background:'#0B0F1A'}}>
   <Img src={staticFile(e.src)} style={{width:w,height:h,objectFit:'cover',display:'block'}}/>
   <div style={{padding:big?'14px 22px 16px':'10px 16px 12px',background:'rgba(9,13,22,0.94)',borderTop:'1px solid rgba(229,181,75,0.55)'}}>
    <div style={{fontSize:big?26:22,fontWeight:800,color:'#E5B54B',letterSpacing:2}}>{e.label}</div>
    <div style={{fontSize:big?24:21,fontWeight:600,color:'#fff',marginTop:5,letterSpacing:1}}>{e.cap}</div>
   </div></div></div>;
};
// ⑥ GPT 金线卡：暗底金线插画右滑入（叠层示意，无边条文字）
export const OvImg48:React.FC<{e:any}>=({e})=>{
 const lf=useCurrentFrame();const du=e.end-e.start;
 const inP=spring({frame:lf,fps:30,config:{damping:17,stiffness:160,mass:0.85}});
 const out=lf>du-14?Math.max(0,1-(lf-(du-14))/14):1;
 return <div style={{position:'absolute',right:40,top:e.top??352,opacity:out*inP,transform:`translateX(${(1-inP)*64}px)`,pointerEvents:'none'}}>
  <div style={{border:'2px solid rgba(229,181,75,0.8)',borderRadius:18,overflow:'hidden',boxShadow:'0 16px 50px rgba(0,0,0,0.6)'}}>
   <Img src={staticFile(e.src)} style={{width:296,height:395,display:'block'}}/>
  </div></div>;
};

// ── 长视频拆解实拆新增（参数见 特效拆解.md）──
// ⑦ 故障闪光（shot-002 $ 语法）：章卡前 0.3s 全屏 RGB 分离+扫描撕裂
// v7.5 A11：降「花」——竖纹周期 54→96px 且 alpha 减半；扫描线 4→3 条、3→2px；白色横带 8%→4.5% 高、alpha 0.16→0.09；包络/blend/时长不变
export const GlitchFlash48:React.FC<{e:any}>=({e})=>{
 const lf=useCurrentFrame();const du=Math.max(1,e.end-e.start);
 const p=1-Math.abs(lf/du-0.5)*2;
 return <AbsoluteFill style={{opacity:p,pointerEvents:'none',mixBlendMode:'screen'}}>
  <div style={{position:'absolute',inset:0,background:'repeating-linear-gradient(90deg,rgba(255,60,110,0.16) 0 7px,transparent 7px 55px,rgba(60,205,255,0.14) 55px 62px,transparent 62px 96px)',transform:`translateX(${((lf%3)-1)*10}px)`}}/>
  {[0.18,0.44,0.72].map((y,i)=>(<div key={i} style={{position:'absolute',left:`${(i*31+9)%60}%`,top:`${y*100}%`,width:'34%',height:2,background:i%2?'rgba(60,205,255,0.55)':'rgba(255,60,110,0.55)',transform:`translateX(${((lf*7+i*13)%36)-18}px)`}}/>))}
  <div style={{position:'absolute',left:0,right:0,top:'42%',height:'4.5%',background:'rgba(255,255,255,0.09)',transform:`translateX(${((lf*11)%20)-10}px)`}}/>
 </AbsoluteFill>;
};
// ⑧ 灰字墙+白字钉（shot-012 「乱」语法：氛围层灰墙+焦点层白钉，两层字设计）
export const CharWall48:React.FC<{e:any}>=({e})=>{
 const lf=useCurrentFrame();const du=e.end-e.start;
 const inP=spring({frame:lf,fps:30,config:{damping:12,stiffness:220,mass:0.7}});
 const fade=lf>du-16?Math.max(0,1-(lf-(du-16))/16):1;
 const cells:React.ReactNode[]=[];
 for(let r=0;r<3;r++)for(let c=0;c<7;c++){
  const h1=Math.sin(r*12.9898+c*78.233)*43758.5453;const fr=h1-Math.floor(h1);
  const h2=Math.sin(r*4.898+c*91.7)*24634.62;const fr2=h2-Math.floor(h2);
  const x=c*(768/7)+(fr-0.5)*44;const y=150+r*330+(fr2-0.5)*70;const sc=0.65+fr*0.85;
  cells.push(<div key={`${r}-${c}`} style={{position:'absolute',left:x,top:y,transform:`rotate(${(fr-0.5)*7}deg) scale(${sc*inP})`,opacity:(0.13+fr2*0.2)*fade,fontSize:118,fontWeight:900,color:'#C8D2E4',transformOrigin:'center',lineHeight:1}}>{e.text}</div>);
 }
 const nailIn=interpolate(lf,[8,18],[0,1],clamp);
 return <AbsoluteFill style={{pointerEvents:'none'}}>
  {cells}
  <div style={{position:'absolute',left:0,right:0,top:'56%',textAlign:'center',opacity:nailIn*fade,transform:`translateY(${(1-nailIn)*-16}px)`}}>
   <span style={{fontSize:216,fontWeight:900,lineHeight:1,color:'rgba(255,255,255,0.96)',WebkitTextStroke:'6px rgba(255,255,255,0.96)',textShadow:'0 0 48px rgba(229,181,75,0.65)'}}>{e.text}</span>
  </div>
 </AbsoluteFill>;
};
// ⑨ 知识卡（shot-020 语法）：左缘卡+黄书签标签压顶，组入场 0.3-0.4s 轻回弹，刚性停留无呼吸
export const KnowledgeCard48:React.FC<{e:any}>=({e})=>{
 const lf=useCurrentFrame();const du=e.end-e.start;
 const inP=spring({frame:lf,fps:30,config:{damping:13,stiffness:240,mass:0.65}});
 const out=lf>du-12?Math.max(0,1-(lf-(du-12))/12):1;
 return <div style={{position:'absolute',left:38,top:e.top??352,width:358,opacity:out*inP,transform:`scale(${0.94+0.06*inP})`,transformOrigin:'left top',pointerEvents:'none'}}>
  <div style={{position:'absolute',left:22,top:-14,background:'#FFD24D',color:'#0B0F1A',fontSize:20,fontWeight:900,letterSpacing:2,padding:'5px 14px',borderRadius:6,boxShadow:'0 4px 14px rgba(0,0,0,0.5)',zIndex:2}}>{e.tag}</div>
  <div style={{borderRadius:16,overflow:'visible',border:'2px solid rgba(229,181,75,0.5)',boxShadow:'0 14px 40px rgba(0,0,0,0.55)',
   background:'linear-gradient(135deg,rgba(16,28,54,0.94) 0%,rgba(9,14,28,0.94) 100%)'}}>
   <div style={{padding:'26px 24px 20px'}}>
    <div style={{fontSize:38,fontWeight:900,letterSpacing:2,color:'#fff'}}>{e.title}</div>
    <div style={{fontSize:17,fontWeight:700,letterSpacing:4,color:'#8FA3C4',marginTop:5}}>{e.en}</div>
    {(e.lines||[]).map((l:string,i:number)=>(<div key={i} style={{display:'flex',gap:10,marginTop:14,alignItems:'flex-start'}}>
      <div style={{width:6,height:6,borderRadius:'50%',background:'#E5B54B',marginTop:12,flexShrink:0}}/>
      <span style={{fontSize:24,fontWeight:600,color:'#DCE5F2',lineHeight:1.35}}>{l}</span></div>))}
   </div>
  </div></div>;
};
// ⑩ 同心环脉冲（shot-028 语法）：关键句时主持人身后暗金环扩散一次（3 重环波，不抢脸）
// v7.5 A11：原 2.5px@0.30 几乎不可见+大半径冲出屏只剩散弧 → 中心上移颈口（头侧光晕感，支持 e.x/e.y 缺省 384/490）、
// 半径 250→520（防出屏）、线 3.5/2.5/1.8px、峰值 alpha 0.42/0.30/0.20、光晕 26px；3 重错峰/时长不变
//+ e.color：环色可自定义（hex；缺省 #E5B54B = J048/J061 原口径，数据不传色 = 渲染零漂移）
const _ringRgbCache:Record<string,string>={};
const ringRgb=(hex?:string)=>{
 const h=(hex||'').replace('#','');
 if(!/^[0-9a-fA-F]{6}$/.test(h))return '229,181,75';
 return _ringRgbCache[h]??=`${parseInt(h.slice(0,2),16)},${parseInt(h.slice(2,4),16)},${parseInt(h.slice(4,6),16)}`;
};
export const RingPulse48:React.FC<{e:any}>=({e})=>{
 const lf=useCurrentFrame();const du=Math.max(1,e.end-e.start);
 const p=Math.min(1,lf/du);const cx=e.x??384,cy=e.y??490;const rgb=ringRgb(e.color);
 const conf:[number,number][]=[[0.42,3.5],[0.30,2.5],[0.20,1.8]];
 return <AbsoluteFill style={{pointerEvents:'none'}}>
  {[0,1,2].map(i=>{const pi=Math.min(1,Math.max(0,p-i*0.16));if(pi<=0)return null;
   const Ri=210+pi*310;const oi=conf[i][0]*(1-pi)*(1-p*0.35);
   return <div key={i} style={{position:'absolute',left:cx-Ri/2,top:cy-Ri/2,width:Ri,height:Ri,borderRadius:'50%',border:`${conf[i][1]}px solid rgba(${rgb},${oi})`,boxShadow:`0 0 26px rgba(${rgb},${oi*0.55})`}}/>;})}
 </AbsoluteFill>;
};
// ⑪ 判定徽章（shot-026 语法）：✓→✗ 翻转（启示卡角标用）
export const Verdict48:React.FC<{e:any}>=({e})=>{
 const lf=useCurrentFrame();
 const flipAt=e.flipAt??99999;const isFlip=lf>=flipAt;
 const inP=spring({frame:Math.max(0,lf-(e.appearAt??0)),fps:30,config:{damping:11,stiffness:280,mass:0.5}});
 const sc=isFlip?1.3-0.3*Math.min(1,(lf-flipAt)/10):1;
 return <div style={{position:'absolute',left:e.x??636,top:e.y??930,opacity:inP,transform:`scale(${sc*inP})`,pointerEvents:'none'}}>
  <div style={{width:62,height:62,borderRadius:'50%',display:'flex',alignItems:'center',justifyContent:'center',
   background:isFlip?'rgba(92,20,26,0.92)':'rgba(24,30,14,0.92)',border:'3px solid '+(isFlip?'#FF5A5A':'#E5B54B'),boxShadow:'0 6px 20px rgba(0,0,0,0.5)'}}>
   <span style={{fontSize:34,fontWeight:900,lineHeight:1,color:isFlip?'#FF8080':'#FFD24D'}}>{isFlip?'✕':'✓'}</span>
  </div></div>;
};
// ⑫ 章节进度轨（顶部居中，9 章点，当前章金点亮+标签）
// v7.5 A11：全片常驻→只克制微调：轨线 2→3px 圆头、alpha 0.16→0.22；灰点 4px(2px 边框=实心)→5px/1px 真空心环；
// 金点 8→9px 光晕 12→14px；标签 16→17px；位置/点数/间距/入场逻辑一律不变
export const ProgressRail48:React.FC<{chaps:{f0:number;id:string;label:string}[]}>=({chaps})=>{
 const f=useCurrentFrame();
 let idx=-1;chaps.forEach((c,i)=>{if(f>=c.f0)idx=i;});
 const x0=384-chaps.length*17,gap=34,y=112;
 return <div style={{position:'absolute',left:0,right:0,top:0,pointerEvents:'none'}}>
  <div style={{position:'absolute',left:x0+3,top:y-1,width:gap*(chaps.length-1),height:3,borderRadius:2,background:'rgba(180,195,220,0.22)'}}/>
  {chaps.map((c,i)=>{const on=i<=idx;const act=i===idx;
   return <div key={c.id} style={{position:'absolute',left:x0+i*gap+(act?0:2),top:y+(act?0:2),width:act?9:5,height:act?9:5,borderRadius:'50%',
    background:on?'#E5B54B':'transparent',border:act?'none':'1px solid rgba(180,195,220,0.42)',boxShadow:act?'0 0 14px rgba(229,181,75,0.95)':'none'}}/>;})}
  {idx>=0&&<div style={{position:'absolute',left:0,right:0,top:y+14,textAlign:'center',fontSize:17,fontWeight:800,letterSpacing:3,color:'#E5B54B',opacity:0.92}}>{chaps[idx].label}</div>}
 </div>;
};

const cl01=(x:number)=>interpolate(x,[0,1],[0,1],clamp);
// ══ v5 信息层升级（2026-09-12 用户反馈：论文图表转原生浮层+动效 / 开头关键词+滤镜底图 / 后段文本干货 / 人脸不必总在）══
// ⑫ 冷开场：3s 关键词+滤镜底图（长视频拆解「賭球」语法：金属 3D 大字压暗化底图，无人脸）
const metal3d:React.CSSProperties={fontSize:104,fontWeight:900,letterSpacing:10,lineHeight:1.15,color:'#F9ECC0',
 textShadow:'0 1px 0 #B98A2E,0 2px 0 #9A7122,0 3px 0 #7C5818,0 4px 0 #5F4210,0 5px 0 #45300A,0 8px 20px rgba(0,0,0,0.85),0 0 60px rgba(229,181,75,0.38)'};
export const ColdOpen48:React.FC<{e:any}>=({e})=>{
 const f=useCurrentFrame();const du=e.end-e.start;
 const inP=spring({frame:f,fps:24,config:{damping:13,stiffness:110,mass:1.1}});
 const out=f>du-8?Math.max(0,1-(f-(du-8))/8):1;
 const kb=1.09-0.09*Math.min(1,f/du);
 return <AbsoluteFill style={{opacity:out,background:'#05070D'}}>
  <div style={{position:'absolute',inset:0,transform:`scale(${kb})`,backgroundImage:`url(${staticFile('j048/ov_camerabrain.png')})`,backgroundSize:'cover',backgroundPosition:'center 34%',filter:'brightness(0.66) saturate(0.9)'}}/>
  <AbsoluteFill style={{background:'radial-gradient(130% 95% at 50% 40%, transparent 0%, rgba(3,5,10,0.5) 62%, rgba(3,5,10,0.92) 100%)'}}/>
  <div style={{position:'absolute',inset:0,opacity:0.16,backgroundImage:'radial-gradient(rgba(229,181,75,0.55) 1px, transparent 1.7px)',backgroundSize:'26px 26px'}}/>
  <AbsoluteFill style={{justifyContent:'center',alignItems:'center'}}>
   <div style={{opacity:inP,transform:`scale(${1.14-0.14*inP})`,textAlign:'center',pointerEvents:'none'}}>
    <div style={{fontSize:27,fontWeight:700,letterSpacing:14,color:'rgba(232,238,249,0.72)',marginBottom:24}}>COMPETITIVE RESEARCH</div>
    <div style={metal3d}>教AI做广告</div>
    <div style={{marginTop:28,fontSize:22,letterSpacing:8,color:'#D8C08A',fontWeight:600}}>TEACHING AI TO RUN THE ADS</div>
    <div style={{margin:'32px auto 0',width:130,height:2,background:'linear-gradient(90deg,transparent,#E5B54B,transparent)'}}/>
    <div style={{marginTop:20,fontSize:21,letterSpacing:4,color:'rgba(232,238,249,0.88)',fontWeight:600}}>字节 AgenticGen · 论文全拆</div>
   </div>
  </AbsoluteFill>
 </AbsoluteFill>;
};
// ⑬ 论文 Figure 1 原生浮层：竖直流程+金线生长（替换贴论文截图）
export const FigNative48:React.FC<{e:any}>=({e})=>{
 const f=useCurrentFrame();const du=e.end-e.start;
 const inP=spring({frame:f,fps:30,config:{damping:16,stiffness:170,mass:0.8}});
 const out=f>du-12?Math.max(0,1-(f-(du-12))/12):1;
 const node=(at:number,title:string,sub:string,ac?:string)=>{
  const p=cl01((f-at)/10);
  return <div style={{opacity:p,transform:`translateY(${(1-p)*12}px)`,display:'flex',alignItems:'flex-start',gap:10}}>
   <div style={{border:`2px solid ${ac??'rgba(229,181,75,0.75)'}`,borderRadius:12,background:'rgba(9,13,22,0.92)',padding:'10px 12px',flex:1,boxShadow:'0 8px 24px rgba(0,0,0,0.5)'}}>
    <div style={{fontSize:21,fontWeight:900,letterSpacing:2,color:ac??'#E5B54B'}}>{title}</div>
    <div style={{fontSize:15.5,fontWeight:600,color:'#B9C6DE',marginTop:4,letterSpacing:1,lineHeight:1.45}}>{sub}</div>
   </div></div>;
 };
 const conn=(at:number)=>{const p=cl01((f-at)/8);
  return <div style={{height:26,marginLeft:8,position:'relative'}}><div style={{position:'absolute',left:12,top:0,width:2,height:26,background:'#2A3550'}}/>
   <div style={{position:'absolute',left:12,top:0,width:2,height:26*p,background:'linear-gradient(180deg,#E5B54B,#A9761C)'}}/>
   <div style={{position:'absolute',left:8,top:20,fontSize:14,color:'#E5B54B',opacity:p}}>▼</div></div>;};
 return <div style={{position:'absolute',right:30,top:280,opacity:out*inP,transform:`translateX(${(1-inP)*64}px)`,pointerEvents:'none',width:352}}>
  <div style={{border:'2px solid #E5B54B',borderRadius:16,overflow:'hidden',background:'rgba(7,10,18,0.94)',boxShadow:'0 16px 50px rgba(0,0,0,0.65)'}}>
   <div style={{padding:'12px 16px 10px',borderBottom:'1px solid rgba(229,181,75,0.5)',display:'flex',alignItems:'baseline',gap:10}}>
    <div style={{fontSize:20,fontWeight:900,letterSpacing:2,color:'#E5B54B'}}>论文 Figure 1</div>
    <div style={{fontSize:13,letterSpacing:2,color:'#8FA3C8'}}>AGENTICGEN 框架</div>
   </div>
   <div style={{padding:'14px 14px 16px'}}>
    {node(4,'输入','商品 · 素材包 · 策略目录 · 约束')}
    {conn(11)}
    {node(18,'① 策略脑','从目录里选「怎么拍」→ 策略组 S')}
    {conn(25)}
    {node(32,'② 做初稿','写成可执行的初稿 D（分镜/脚本/音乐）')}
    {conn(39)}
    {node(46,'🎬 出片投放','生成模型出片 → 投到线上广告位','#7FD8A0')}
    {conn(53)}
    {node(60,'↺ 数据回流','线上反馈 → DPO/GRPO 训练策略脑','#7FB8E8')}
   </div>
  </div>
 </div>;
};
// ⑭ 论文 5 秒广告样例原生浮层：4 步时间轴（替换 p04 橙鞋截图）
export const P04Native48:React.FC<{e:any}>=({e})=>{
 const f=useCurrentFrame();const du=e.end-e.start;
 const inP=spring({frame:f,fps:30,config:{damping:16,stiffness:170,mass:0.8}});
 const out=f>du-12?Math.max(0,1-(f-(du-12))/12):1;
 const steps=[['1s','商品特写'],['2s','模特上身'],['3s','场景切换'],['2s','收口卖点']];
 return <div style={{position:'absolute',right:30,top:330,opacity:out*inP,transform:`translateX(${(1-inP)*64}px)`,pointerEvents:'none',width:352}}>
  <div style={{border:'2px solid #E5B54B',borderRadius:16,overflow:'hidden',background:'rgba(7,10,18,0.94)',boxShadow:'0 16px 50px rgba(0,0,0,0.65)'}}>
   <div style={{padding:'12px 16px 10px',borderBottom:'1px solid rgba(229,181,75,0.5)',display:'flex',alignItems:'baseline',gap:10}}>
    <div style={{fontSize:20,fontWeight:900,letterSpacing:2,color:'#E5B54B'}}>论文样例 · 5 秒广告</div>
    <div style={{fontSize:13,letterSpacing:2,color:'#8FA3C8'}}>第一秒到第五秒</div>
   </div>
   <div style={{padding:'16px 16px 8px'}}>
    {steps.map((st:string[],i:number)=>{const p=cl01((f-(10+i*14))/10);
     return <div key={i} style={{opacity:p,transform:`translateX(${(1-p)*18}px)`,display:'flex',alignItems:'center',gap:12,marginBottom:14}}>
      <div style={{minWidth:52,textAlign:'center',border:'2px solid #E5B54B',borderRadius:10,padding:'6px 8px',fontSize:20,fontWeight:900,color:'#E5B54B',background:'rgba(229,181,75,0.10)'}}>{st[0]}</div>
      <div style={{fontSize:23,fontWeight:800,letterSpacing:3,color:'#F0E9D8'}}>{st[1]}</div>
      {i<3&&<div style={{position:'absolute',marginLeft:70,marginTop:-2,fontSize:13,color:'rgba(229,181,75,0.5)'}}>↓</div>}
     </div>;})}
   </div>
   <div style={{height:6,background:'rgba(229,181,75,0.14)'}}>
    <div style={{height:6,background:'linear-gradient(90deg,#F9ECC0,#A9761C)',width:`${Math.min(1,(f-10)/56)*100}%`,transition:'none'}}/>
   </div>
  </div>
 </div>;
};
// ⑮ 文本干货屏（长视频拆解新闻稿语法：彩大标+白副标+meta+灰正文+金句）——全屏无人脸
export const TextDoc48:React.FC<{e:any}>=({e})=>{
 const f=useCurrentFrame();const du=e.end-e.start;
 const out=f>du-10?Math.max(0,1-(f-(du-10))/10):1;
 const inO=cl01(f/10);
 const fade=(at:number)=>cl01((f-at)/10);
 return <AbsoluteFill style={{opacity:Math.min(inO,out),background:'#060A13'}}>
  <Blurred src={e.bg} dim={0.86}/>
  <AbsoluteFill style={{background:'linear-gradient(180deg,rgba(5,8,15,0.55) 0%,rgba(5,8,15,0.2) 30%,rgba(5,8,15,0.35) 70%,rgba(5,8,15,0.85) 100%)'}}/>
  <div style={{position:'absolute',top:236,left:64,right:64}}>
   <div style={{opacity:fade(4),transform:`translateY(${(1-fade(4))*-14}px)`}}>
    <div style={{fontSize:41,fontWeight:900,letterSpacing:3,lineHeight:1.35,color:'#FFFFFF',textShadow:'0 2px 18px rgba(0,0,0,0.8)'}}>{e.head}</div>
   </div>
   <div style={{opacity:fade(14),fontSize:29,fontWeight:800,letterSpacing:2,color:'rgba(255,255,255,0.92)',marginTop:14,textShadow:'0 2px 14px rgba(0,0,0,0.8)'}}>{e.sub}</div>
   <div style={{opacity:fade(22),fontSize:16.5,letterSpacing:3,color:'#8FA3C8',marginTop:20,fontWeight:600}}>{e.meta}</div>
   <div style={{height:1,background:'linear-gradient(90deg,rgba(229,181,75,0.7),transparent)',margin:'22px 0 20px',transform:`scaleX(${fade(28)})`,transformOrigin:'0 50%'}}/>
   {e.lines.map((ln:string,i:number)=>(
    <div key={i} style={{opacity:fade(32+i*8),fontSize:21.5,fontWeight:500,lineHeight:1.72,letterSpacing:1.5,color:'#C4CFE2',marginBottom:10}}>{ln}</div>
   ))}
   <div style={{opacity:fade(58),display:'flex',alignItems:'stretch',gap:14,marginTop:20,transform:`translateX(${(1-fade(58))*-16}px)`}}>
    <div style={{width:6,borderRadius:3,background:'linear-gradient(180deg,#F9ECC0,#A9761C)',boxShadow:'0 0 18px rgba(229,181,75,0.5)'}}/>
    <div style={{fontSize:27,fontWeight:900,letterSpacing:2.5,color:'#F3D789',textShadow:'0 0 30px rgba(229,181,75,0.45)'}}>{e.gold}</div>
   </div>
  </div>
 </AbsoluteFill>;
};
// ⑯ Table 6 原生表格屏（替换论文表格截图）：行渐显+金数滚动
export const ABTable48:React.FC<{e:any}>=({e})=>{
 const f=useCurrentFrame();const du=e.end-e.start;
 const rows:[number,string,string,string,string,boolean][]=[[22,'Pre-Agent → SFT','+3.48%','+2.30%','+9.83%',true],[44,'SFT → RL','+2.72%','+2.63%','+9.61%',false]];
 const out=f>du-6?Math.max(0,1-(f-(du-6))/6):1;
 const inO=cl01(f/12);
 const cell=(at:number,txt:string,ac:string,w=700,fs=24)=>{const p=cl01((f-at)/12);
  return <div style={{opacity:p,fontSize:fs,fontWeight:w,letterSpacing:1,color:ac,textAlign:'center'}}>{txt}</div>;};
 return <AbsoluteFill style={{opacity:Math.min(inO,out),background:'#08101E'}}>
  <Blurred src="j048/poster_投放.jpg" dim={0.78}/>
  <div style={{position:'absolute',top:170,left:0,right:0,textAlign:'center'}}>
   <Metal t="两行数字，两层账" size={54} ls={8}/>
   <div style={{fontSize:13,letterSpacing:6,color:'#C7D2E4',fontWeight:700,marginTop:10}}>ONLINE A/B · TIKTOK AD SYSTEM · TABLE 6</div>
  </div>
  <div style={{position:'absolute',top:380,left:56,right:56}}>
   <div style={{display:'flex',borderBottom:'2px solid rgba(229,181,75,0.65)',opacity:cl01((f-10)/10)}}>
    <div style={{flex:1.5,fontSize:20,fontWeight:800,color:'#8FA3C8',letterSpacing:1,padding:'0 6px 12px'}}>优化阶段</div>
    <div style={{flex:1,fontSize:20,fontWeight:800,color:'#8FA3C8',letterSpacing:1,textAlign:'center',paddingBottom:12}}>CTR ↑</div>
    <div style={{flex:1,fontSize:20,fontWeight:800,color:'#8FA3C8',letterSpacing:1,textAlign:'center',paddingBottom:12}}>CVR ↑</div>
    <div style={{flex:1,fontSize:20,fontWeight:800,color:'#8FA3C8',letterSpacing:1,textAlign:'center',paddingBottom:12}}>Advv ↑</div>
   </div>
   {rows.map((r,ri)=>{const p=cl01((f-r[0])/12);const hi=r[4];
    return <div key={ri} style={{display:'flex',alignItems:'center',opacity:p,transform:`translateY(${(1-p)*14}px)`,
     borderBottom:ri<1?'1px solid rgba(143,163,200,0.25)':'2px solid rgba(229,181,75,0.45)',
     background:hi?'linear-gradient(90deg,rgba(229,181,75,0.10),transparent 70%)':'transparent',padding:'20px 0'}}>
     <div style={{flex:1.5,fontSize:23,fontWeight:800,color:hi?'#F3D789':'#C4CFE2',letterSpacing:1,paddingLeft:6}}>{r[1]}</div>
     <div style={{flex:1,textAlign:'center'}}>{cell(r[0]+6,r[2],hi?'#F3D789':'#93A5C4',900,27)}</div>
     <div style={{flex:1,textAlign:'center'}}>{cell(r[0]+10,r[3],hi?'#F3D789':'#93A5C4',900,27)}</div>
     <div style={{flex:1,textAlign:'center'}}>{cell(r[0]+14,r[4],hi?'#F3D789':'#93A5C4',900,27)}</div>
    </div>;})}
   <div style={{marginTop:18,fontSize:17,letterSpacing:2,color:'#8FA3C8',opacity:cl01((f-60)/12),fontWeight:600}}>同一套线上 A/B：换的是「脑子」，不是相机</div>
  </div>
  <div style={{position:'absolute',top:930,left:0,right:0,display:'flex',justifyContent:'space-evenly',opacity:cl01((f-66)/14)}}>
   {[['CTR','+3.48%'],['CVR','+2.30%'],['Advv','+9.83%']].map((g,i)=>(
    <div key={i}><GoldNum f={f} f0={66+i*8} k={g[0]+' · 相对 SPT'} v={g[1]} size={50}/></div>))}
  </div>
 </AbsoluteFill>;
};

export const BURNSET48=new Set(['S03','S04','S13','S16','S16B','S21','S25','S37','S41','S47','S58','S69B','S70']);
export const BurnPlate48:React.FC<{f:number}>=({f})=>{
 const o=cl01(f/4);
 return <div style={{position:'absolute',left:0,right:0,top:612,height:483,opacity:o,
  background:'linear-gradient(180deg,rgba(7,11,19,0.6) 0%,rgba(7,11,19,0.97) 14%,rgba(5,8,14,0.99) 45%,rgba(5,8,14,0.99) 100%)',
  borderTop:'2px solid rgba(229,181,75,0.55)',
  display:'flex',alignItems:'flex-start',padding:'14px 26px 0'}}>
  <div style={{display:'flex',alignItems:'center',gap:10,opacity:cl01((f-4)/8)}}>
   <div style={{width:26,height:26,borderRadius:13,background:'linear-gradient(135deg,#E5B54B,#9C7420)',display:'flex',alignItems:'center',justifyContent:'center',fontSize:14,fontWeight:900,color:'#0A0F1E'}}>AG</div>
   <div>
    <div style={{fontSize:14,fontWeight:800,letterSpacing:2,color:'rgba(233,240,250,0.92)'}}>字节 · AgenticGen</div>
    <div style={{fontSize:11,letterSpacing:2,color:'rgba(143,163,200,0.75)',marginTop:2}}>arXiv 2609.09187 · AGENTIC VIDEO GENERATION</div>
   </div>
  </div>
 </div>;
};
