// J048 CH2 屏（v4 竖屏重构）：Agent 解剖浮卡 / 摄影师 vs 导演浮卡 / 传统流水线（横 6 列 → 竖 6 行）
import React from 'react';
import {AbsoluteFill, interpolate, spring, useCurrentFrame} from 'vk-fx';
import {clamp, pop, Metal, Blurred, Tilt, Ico} from './ui';
import type {IK} from './ui';

// ── Agent 解剖浮卡（外环四动作+内芯「模型＝肌肉」；竖屏右浮卡 352×470）──
export const AgentAnatomy:React.FC<{e:any}>=({e})=>{
 const f=useCurrentFrame();const dur=e.end-e.start;
 const acts:[string,IK][]=[['规划','compass'],['调用','gear'],['观察','eye'],['决定','target']];
 const ap=pop(f,24,240);
 const out=interpolate(f,[dur-5,dur],[1,0],clamp);
 const R=118,cx=176,cy=190;
 return (
  <div style={{position:'absolute',right:16,top:400,width:352,height:470,opacity:Math.min(interpolate(ap,[0,1],[0,1],clamp),out),
   transform:`translateY(${(1-ap)*16}px)`,transformOrigin:'50% 0',
   border:'2px solid rgba(150,170,205,0.4)',borderRadius:16,overflow:'hidden',
   background:'linear-gradient(163deg,#121826 0%,#0A0E17 60%,#070A11 100%)',
   boxShadow:'0 22px 48px rgba(0,0,0,0.62)'}}>
   <div style={{padding:'18px 22px 0'}}>
    <div style={{fontSize:10,letterSpacing:3,color:'#66758F'}}>WHAT IS AN AGENT</div>
    <div style={{fontSize:20,fontWeight:800,letterSpacing:4,color:'#C7D2E4',marginTop:2}}>Agent ＝ 模型外面包一层</div>
   </div>
   <svg width="352" height="392" viewBox="0 0 352 392" style={{display:'block',margin:'0 auto'}}>
    {acts.map(([t],i)=>{
     const a=[e.n2??8,e.n3??16,e.n4??24,e.n5??32][i];const th=(-90+i*90)*Math.PI/180;
     const x=cx+R*Math.cos(th),y=cy+R*Math.sin(th);
     const on=f>=a;const sp=spring({frame:f-a,fps:24,config:{damping:16,stiffness:260,mass:0.5}});
     return (
      <g key={i} transform={`translate(${x},${y}) scale(${on?interpolate(sp,[0,1],[1.25,1],clamp):1})`}>
       <circle r="37" fill={on?'rgba(229,181,75,0.14)':'rgba(143,163,200,0.06)'}
        stroke={on?'#E5B54B':'rgba(143,163,200,0.4)'} strokeWidth={on?3:2}/>
       <text y="10" fill={on?'#FFD24D':'#8FA3C8'} fontSize="21" fontWeight="900" textAnchor="middle">{t}</text>
      </g>
     );
    })}
    <circle cx={cx} cy={cy} r={R} fill="none" stroke="rgba(158,174,204,0.3)" strokeWidth="2" strokeDasharray="8 7"/>
    <circle cx={cx} cy={cy} r="66" fill="rgba(12,18,30,0.95)" stroke="rgba(158,174,204,0.5)" strokeWidth="2.5"/>
    <text x={cx} y={cy-8} fill="#F0E9D8" fontSize="24" fontWeight="900" textAnchor="middle">模型</text>
    <text x={cx} y={cy+24} fill="#8FA3C8" fontSize="15" fontWeight="700" textAnchor="middle">＝ 肌肉</text>
   </svg>
   <div style={{padding:'0 22px 14px',fontSize:13,letterSpacing:2,color:'#66758F',lineHeight:1.55}}>
    肌肉决定能出多少力<br/>神经系统决定往哪使劲
   </div>
  </div>
 );
};
// ── 摄影师/导演 浮卡（竖屏浮卡：上灰「摄影师」下金「Agent＝导演」三合一；J061 v5 bottom 分支放大 560×580）──
export const CameramanCard:React.FC<{e:any}>=({e})=>{
 const f=useCurrentFrame();const dur=e.end-e.start;
 const ap=pop(f,24,240);const out=interpolate(f,[dur-5,dur],[1,0],clamp);
 const big=e.pos==='bottom';
 const pos=big?{left:104,top:470}:{right:16,top:400}; // J061 v5：竖屏浮卡下方位放大（用户反馈「放大」）
 const w=big?560:352;
 const fsE=big?13:10,fsT=big?30:20;                    // 眉标 / 标题
 const pad=big?'18px 22px':'14px 16px';                // 两盒内边距
 const fsL=big?19:13,fsB=big?23:17;                    // 盒标签 / 上盒正文
 const fsI=big?25:18,fsC=big?21:14,mbI=big?12:6;       // Agent 条目 / 金句收尾 / 条目间距
 const ic=big?22:18,icI=big?20:17;                     // 标签图标 / 条目图标
 // J061 v7.4 动画完整化：讲生成模型（前半）只显上盒（两行逐条对位“参数/又快又稳”）；
 // 金 Agent 框在“编导”说出帧（at2）才 spring 展开，三行逐条对位 编导/策划/投手 说出点，收尾对“三个人”（无空框期）
 const boxAt=e.at2??24;
 const p2=Math.max(0,spring({frame:f-boxAt,fps:24,config:{damping:16,stiffness:170,mass:0.7}}));
 const r1=e.r1??20,r2=e.r2??34;
 const c1=e.c1??boxAt+10,c2=e.c2??boxAt+22,c3=e.c3??boxAt+34,c4=e.c4??boxAt+46;
 // J061 v7.6（资产预览发现：小变体 h2=172 比金盒实际内容矮 19px → 收尾句+金盒底边框被卡片 overflow 裁掉）：
 // 手调定高已翻过两次车（v7.5 big 240→268；v7.6 small 172 实测矮 19px），改为运行时量金盒内容高：
 // 金盒常驻 DOM（未展开时只是 wrapper 高 0 裁掉），mount 量 offsetHeight + 字体就绪后复量
 // （预览 @font-face / 真渲 staticFile 字体换字后行高会变）；量到 0 时回落旧值防首帧 0 高闪。
 const goldRef=React.useRef<HTMLDivElement>(null);
 const [hGold,setHGold]=React.useState(0);
 React.useLayoutEffect(()=>{
  const m=()=>{if(goldRef.current)setHGold(goldRef.current.offsetHeight)};
  m();
  try{(document as any).fonts?.ready?.then(m)}catch{}
 },[]);
 const h2=12+(hGold||(big?268:196)); // 12=金盒 top margin（由 wrapper 占位）；兜底=两次实锤后的旧定高
 const rIn=(from:number,el:React.ReactElement)=>(
  <div style={{opacity:interpolate(f,[from,from+8],[0,1],clamp),transform:`translateY(${(1-interpolate(f,[from,from+8],[0,1],clamp))*8}px)`}}>{el}</div>
 );
 return (
  <div style={{position:'absolute',...pos,width:w,opacity:Math.min(interpolate(ap,[0,1],[0,1],clamp),out),
   transform:`translateY(${(1-ap)*16}px)`,transformOrigin:'50% 0',
   border:'2px solid rgba(150,170,205,0.4)',borderRadius:16,overflow:'hidden',
   background:'linear-gradient(163deg,#121826 0%,#0A0E17 60%,#070A11 100%)',
   boxShadow:'0 22px 48px rgba(0,0,0,0.62)'}}>
   <div style={{padding:'18px 22px 0'}}>
    <div style={{fontSize:fsE,letterSpacing:3,color:'#66758F'}}>{e.eyebrow}</div>
    <div style={{fontSize:fsT,fontWeight:800,letterSpacing:4,color:'#C7D2E4',marginTop:2}}>{e.title}</div>
   </div>
   <div style={{margin:'14px 22px 0',border:big?'2px solid rgba(158,174,204,0.45)':'2px solid rgba(158,174,204,0.35)',borderRadius:12,padding:pad}}>
    <div style={{display:'flex',alignItems:'center',gap:8,marginBottom:8}}>
     <Ico k="camera" s={ic} st="#8FA3C8"/><span style={{fontSize:fsL,letterSpacing:3,color:'#8FA3C8',fontWeight:800}}>{e.box1Label}</span>
    </div>
    {rIn(r1,<div style={{fontSize:fsB,letterSpacing:1,color:'#C7D2E4',lineHeight:big?1.5:1.7}}>{e.box1r1}</div>)}
    {rIn(r2,<div style={{fontSize:fsB,letterSpacing:1,color:'#C7D2E4',lineHeight:big?1.5:1.7}}>{e.box1r2}</div>)}
   </div>
   <div style={{height:h2*p2,opacity:p2,overflow:'hidden'}}>
    <div ref={goldRef} style={{margin:'12px 22px 0',border:'3px solid #E5B54B',borderRadius:12,padding:pad,
     background:'rgba(229,181,75,0.07)',boxShadow:'0 0 22px rgba(229,181,75,0.16)'}}>
     <div style={{display:'flex',alignItems:'center',gap:8,marginBottom:8}}>
      <Ico k="user" s={ic} st="#FFD24D"/><span style={{fontSize:fsL,letterSpacing:3,color:'#FFD24D',fontWeight:900}}>{e.box2Label}</span>
     </div>
     {rIn(c1,<div style={{display:'flex',alignItems:'center',gap:10,marginBottom:mbI}}><Ico k="pen" s={icI} st="#E5B54B"/><span style={{fontSize:fsI,fontWeight:800,letterSpacing:2,color:'#F0E9D8'}}>{e.box2Rows[0]}</span></div>)}
     {rIn(c2,<div style={{display:'flex',alignItems:'center',gap:10,marginBottom:mbI}}><Ico k="story" s={icI} st="#E5B54B"/><span style={{fontSize:fsI,fontWeight:800,letterSpacing:2,color:'#F0E9D8'}}>{e.box2Rows[1]}</span></div>)}
     {rIn(c3,<div style={{display:'flex',alignItems:'center',gap:10,marginBottom:mbI}}><Ico k="chart" s={icI} st="#E5B54B"/><span style={{fontSize:fsI,fontWeight:800,letterSpacing:2,color:'#F0E9D8'}}>{e.box2Rows[2]}</span></div>)}
     <div style={{fontSize:fsC,letterSpacing:2,color:big?'#FFD24D':'#8FA3C8',fontWeight:big?900:undefined,marginTop:10,
      opacity:interpolate(f,[c4,c4+8],[0,1],clamp)}}>{e.box2Foot}</div>
    </div>
   </div>
  </div>
 );
};
// ── 传统流水线 v2（竖版：6 人工环节自上而下逐行落位+下箭头，红系；底部金色「压缩到 1」判定）──
export const OldPipeline:React.FC<{e:any}>=({e})=>{
 const f=useCurrentFrame();const dur=e.end-e.start;
 const steps:[string,IK][]=[['写需求单','pen'],['挑素材','film'],['写分镜','story'],['选模型','gear'],['看片','eye'],['重拍','redo']];
 const out=interpolate(f,[dur-5,dur],[1,0],clamp);
 const y0=340,sh=62,gapA=12; // 行高+箭头间距（紧凑，底部判定避开 PiP 圆）
 return (
  <AbsoluteFill style={{opacity:Math.min(interpolate(f,[0,10],[0,1],clamp),out)}}>
   <Blurred src="j048/poster_片场.jpg" dim={0.66}/>
   <div style={{position:'absolute',top:180,left:0,right:0,textAlign:'center'}}>
    <Metal t="传统流水线" size={64} ls={8}/>
    <div style={{fontSize:13,letterSpacing:6,color:'#C7D2E4',fontWeight:700,marginTop:8}}>PRE-AGENT · MANUAL</div>
   </div>
   {/* 竖直红虚线脊 */}
   <div style={{position:'absolute',left:118,top:y0+10,width:3,height:sh*5+gapA*5+sh-20,
    background:'repeating-linear-gradient(180deg,rgba(214,110,110,0.5) 0 8px,transparent 8px 16px)'}}/>
   {steps.map(([t,ik],i)=>{
    const at=6+i*6;const on=f>=at;
    const sp=spring({frame:f-at,fps:24,config:{damping:16,stiffness:250,mass:0.55}});
    const y=y0+i*(sh+gapA);
    return (
     <React.Fragment key={i}>
      <div style={{position:'absolute',left:109,top:y+sh/2-6,width:21,height:21,borderRadius:'50%',
       background:on?'#E8B4B4':'rgba(158,174,204,0.4)',transform:`scale(${on?interpolate(sp,[0,1],[1.4,1],clamp):1})`,
       boxShadow:on?'0 0 14px rgba(232,180,180,0.7)':'none'}}/>
      <div style={{position:'absolute',left:152,top:y,width:560,
       opacity:on?interpolate(sp,[0,1],[0,1],clamp):0.3,
       transform:`translateY(${on?interpolate(sp,[0,1],[22,0],clamp):22}px)`}}>
       <div style={{border:'2px solid rgba(214,110,110,0.55)',borderRadius:12,padding:'10px 20px',
        background:'rgba(40,14,18,0.6)',display:'flex',alignItems:'center',gap:14,height:sh,boxSizing:'border-box'}}>
        <div style={{width:40,height:40,borderRadius:10,background:'rgba(214,110,110,0.14)',border:'1.5px solid rgba(214,110,110,0.5)',
         display:'flex',alignItems:'center',justifyContent:'center',flexShrink:0}}><Ico k={ik} s={22} st="#E8B4B4"/></div>
        <span style={{fontSize:26,fontWeight:900,letterSpacing:2,color:'#E8B4B4'}}>{t}</span>
        <span style={{marginLeft:'auto',fontSize:14,letterSpacing:2,color:'#8A5A5A',fontWeight:700}}>等人</span>
       </div>
      </div>
      {i<5&&<div style={{position:'absolute',left:110,top:y+sh+1,width:18,fontSize:20,color:'rgba(214,110,110,0.75)',
       opacity:interpolate(f,[at+5,at+9],[0,1],clamp),lineHeight:1}}>↓</div>}
     </React.Fragment>
    );
   })}
   <div style={{position:'absolute',top:y0+6*(sh+gapA)-gapA+8,left:0,right:0,textAlign:'center'}}>
    <div style={{opacity:interpolate(f,[(e.hit??40),(e.hit??40)+8],[0,1],clamp)}}>
     <span style={{fontSize:24,fontWeight:900,letterSpacing:4,color:'#E8B4B4'}}>六个环节，每个都要等</span>
    </div>
    <div style={{display:'inline-flex',alignItems:'center',gap:14,marginTop:12,
     opacity:interpolate(f,[(e.one??56),(e.one??56)+10],[0,1],clamp),
     border:'3px solid #E5B54B',borderRadius:14,padding:'14px 28px',background:'rgba(20,16,8,0.7)',
     boxShadow:'0 0 30px rgba(229,181,75,0.3)',transform:`scale(${interpolate(f,[(e.one??56),(e.one??56)+10],[0.9,1],clamp)})`}}>
     <Ico k="check" s={28} st="#FFD24D"/>
     <span style={{fontSize:30,fontWeight:900,letterSpacing:4,color:'#FFD24D'}}>人工环节 ×1 · 只看结果</span>
    </div>
   </div>
  </AbsoluteFill>
 );
};
