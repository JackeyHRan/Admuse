// J048 CH4 屏（v4 竖屏重构）：稿子字段（横 3 列 → 竖 3 层手风琴）/ 执行层（D → 双执行器 → V 竖流）
import React from 'react';
import {AbsoluteFill, interpolate, spring, useCurrentFrame} from 'vk-fx';
import {clamp, Metal, Blurred, Tilt, Ico} from './ui';
import type {IK} from './ui';

// ── draft 字段 v2（竖版：3 策略自上而下逐层展开，字段行内逐条点亮）──
export const DraftFields:React.FC<{e:any}>=({e})=>{
 const f=useCurrentFrame();const dur=e.end-e.start;
 const cols:[string,IK,string,string[],number][]=[
  ['剪辑策略','cut','EDIT · 轻剪',  ['换什么音乐','贴什么贴纸','卖点怎么压','CTA 写什么'],e.c1??8],
  ['混剪策略','shuffle','REMIX · 重讲故事',['故事线重写','素材选择','拼接顺序'],e.c2??20],
  ['参考生成','sparkle','REFERENCE · 拍新的',['捞流量池爆款','学叙事结构','写分镜脚本'],e.c3??32]];
 const out=interpolate(f,[dur-5,dur],[1,0],clamp);
 const y0=380,sh=150,gapA=20;
 return (
  <AbsoluteFill style={{opacity:Math.min(interpolate(f,[0,10],[0,1],clamp),out)}}>
   <Blurred src="j048/poster_片场.jpg" dim={0.62}/>
   <div style={{position:'absolute',top:180,left:0,right:0,textAlign:'center'}}>
    <Metal t="稿子长什么样" size={60} ls={6}/>
    <div style={{fontSize:13,letterSpacing:5,color:'#C7D2E4',fontWeight:700,marginTop:8}}>EXECUTABLE DRAFT · 分策略字段</div>
   </div>
   {cols.map(([h,ik,en,rows,at],i)=>{
    const on=f>=at;const sp=spring({frame:f-at,fps:24,config:{damping:17,stiffness:250,mass:0.55}});
    const y=y0+i*(sh+gapA);
    return (
     <div key={i} style={{position:'absolute',left:56,top:y,width:656,
      opacity:on?interpolate(sp,[0,1],[0,1],clamp):0.3,
      transform:`translateY(${on?interpolate(sp,[0,1],[24,0],clamp):24}px)`}}>
      <Tilt dir={i%2?1:-1} style={{border:`${on?'3px solid #E5B54B':'2px dashed rgba(158,174,204,0.35)'}`,borderRadius:14,
       background:'linear-gradient(163deg,rgba(18,24,38,0.95) 0%,rgba(10,14,23,0.95) 100%)',
       boxShadow:on?'0 0 24px rgba(229,181,75,0.22), 0 16px 32px rgba(0,0,0,0.5)':'none'}}>
       <div style={{display:'flex',alignItems:'center',gap:14,padding:'14px 20px',borderBottom:'1px solid rgba(150,170,205,0.18)'}}>
        <div style={{width:48,height:48,borderRadius:12,background:on?'rgba(229,181,75,0.14)':'rgba(143,163,200,0.1)',
         border:`2px solid ${on?'#E5B54B':'rgba(158,174,204,0.35)'}`,display:'flex',alignItems:'center',justifyContent:'center'}}>
         <Ico k={ik} s={26} st={on?'#FFD24D':'#8FA3C8'}/>
        </div>
        <div style={{flex:1}}>
         <Metal t={h} size={30} ls={3} gold={on}/>
         <div style={{fontSize:11,letterSpacing:3,color:'#7484A0',fontWeight:700,marginTop:3}}>{en}</div>
        </div>
       </div>
       <div style={{display:'flex',flexWrap:'wrap',padding:'12px 20px',gap:8}}>
        {rows.map((r,j)=>(
         <div key={j} style={{opacity:on?interpolate(f,[at+6+j*7,at+13+j*7],[0,1],clamp):0,
          border:'1.5px solid rgba(229,181,75,0.4)',borderRadius:8,padding:'8px 14px',fontSize:17,letterSpacing:1,color:'#C7D2E4',
          display:'flex',alignItems:'center',gap:8,background:'rgba(229,181,75,0.06)'}}>
          <span style={{color:'#E5B54B',fontSize:13}}>▸</span>{r}
         </div>
        ))}
       </div>
      </Tilt>
     </div>
    );
   })}
   <div style={{position:'absolute',bottom:170,left:0,right:0,textAlign:'center',fontSize:15,letterSpacing:3,color:'#8FA3C8'}}>
    不是写给人看的 · 是写给下一步工具调用看的
   </div>
  </AbsoluteFill>
 );
};
// ── 执行层（竖屏单列流水线：稿子D → 视频生成模型 → 渲染工具 → 成片V；上下单列 640 宽 + 金色↓对位口播）──
export const ExecPipeline:React.FC<{e:any}>=({e})=>{
 const f=useCurrentFrame();const dur=e.end-e.start;
 const out=interpolate(f,[dur-5,dur],[1,0],clamp);
 const modelAt=e.modelAt??36,capcutAt=e.capcutAt??96;
 // J061 v6：芯片/成片卡独立跟说话（用户反馈“卡点卡出现的早的，增加停留时长”）：
 // seedAt=“Seedance 2.0”说出点、chipAt=“CapCut”说出点、doneAt=成片 V 卡；J048 未传时芯片随卡同现、成片卡=capcutAt+12（原行为）
 const seedAt=e.seedAt??0,chipAt=e.chipAt??0,doneAt=e.doneAt??(capcutAt+12);
 const seedO=e.seedAt==null?1:interpolate(f,[seedAt,seedAt+8],[0,1],clamp);
 const chipO=e.chipAt==null?1:interpolate(f,[chipAt,chipAt+8],[0,1],clamp);
 const y0=376,sh=130,ah=36,W=640,L=64;               // 单列 4 段：y 376~1004（4×130+3×36=628）；上提收紧标题空档，底部与脚注留 36
 const segY=(i:number)=>y0+i*(sh+ah);
 const enter=(at:number)=>({op:interpolate(f,[at,at+10],[0,1],clamp),dy:interpolate(f,[at,at+10],[16,0],clamp)});
 const s1=enter(4),s2=enter(modelAt),s3=enter(capcutAt),s4=enter(doneAt);
 // v7.5 A10：文字 ↓ 字形偏细飘→SVG 竖线+V 头金箭头（更重的流程感，精确居中）
 const arrow=(top:number,at:number)=>{const a=enter(at);return (
  <div style={{position:'absolute',top,left:0,right:0,height:ah,display:'flex',alignItems:'center',justifyContent:'center',opacity:a.op}}>
   <svg width="26" height="34" viewBox="0 0 26 34" style={{filter:'drop-shadow(0 0 8px rgba(229,181,75,0.55))'}}>
    <line x1="13" y1="1" x2="13" y2="21" stroke="#E5B54B" strokeWidth="3" strokeLinecap="round"/>
    <path d="M4.5 18.5 L13 31 L21.5 18.5" fill="none" stroke="#E5B54B" strokeWidth="3.4" strokeLinecap="round" strokeLinejoin="round"/>
   </svg>
  </div>);};
 return (
  <AbsoluteFill style={{opacity:Math.min(interpolate(f,[0,10],[0,1],clamp),out)}}>
   <Blurred src={e.bg} dim={0.62}/>
   <div style={{position:'absolute',top:180,left:0,right:0,textAlign:'center'}}>
    <Metal t={e.title} size={64} ls={8}/>
    <div style={{fontSize:13,letterSpacing:6,color:'#C7D2E4',fontWeight:700,marginTop:8}}>{e.eyebrow}</div>
   </div>
   {/* ① 稿子 D（金边 3px） */}
   <div style={{position:'absolute',top:segY(0),left:L,width:W,height:sh,boxSizing:'border-box',
    border:'3px solid #E5B54B',borderRadius:16,background:'rgba(20,16,8,0.75)',
    boxShadow:'0 0 28px rgba(229,181,75,0.2), 0 16px 32px rgba(0,0,0,0.5)',
    opacity:s1.op,transform:`translateY(${s1.dy}px)`,display:'flex',alignItems:'center',gap:18,padding:'0 26px'}}>
    <div style={{width:58,height:58,borderRadius:14,background:'rgba(229,181,75,0.14)',border:'2px solid #E5B54B',
     display:'flex',alignItems:'center',justifyContent:'center',flexShrink:0}}><Ico k="pen" s={32} st="#FFD24D"/></div>
    <div>
     <div style={{fontSize:34,fontWeight:900,letterSpacing:2,color:'#FFD24D'}}>{e.s1}</div>
     <div style={{fontSize:16,letterSpacing:2,color:'#C7D2E4',marginTop:5}}>{e.s1sub}</div>
    </div>
   </div>
   {arrow(segY(0)+sh, modelAt)}
   {/* ② 视频生成模型（钢边 2px） */}
   <div style={{position:'absolute',top:segY(1),left:L,width:W,height:sh,boxSizing:'border-box',
    border:'2px solid rgba(158,174,204,0.5)',borderRadius:16,
    background:'linear-gradient(163deg,rgba(18,24,38,0.95),rgba(10,14,23,0.95))',
    boxShadow:'0 16px 32px rgba(0,0,0,0.5)',
    opacity:s2.op,transform:`translateY(${s2.dy}px)`,display:'flex',alignItems:'center',gap:16,padding:'0 24px'}}>
    <div style={{width:52,height:52,borderRadius:12,background:'rgba(143,163,200,0.1)',border:'2px solid rgba(158,174,204,0.4)',
     display:'flex',alignItems:'center',justifyContent:'center',flexShrink:0}}><Ico k="camera" s={26} st="#C7D2E4"/></div>
    <div style={{flex:1}}>
     <div style={{fontSize:28,fontWeight:900,letterSpacing:2,color:'#F0E9D8'}}>{e.s2}</div>
     <div style={{fontSize:18,letterSpacing:2,color:'#8FA3C8',marginTop:4}}>{e.s2sub}</div>
    </div>
    <div style={{border:'1.5px solid rgba(158,174,204,0.5)',borderRadius:8,padding:'8px 14px',background:'rgba(143,163,200,0.08)',flexShrink:0,opacity:seedO}}>
     <span style={{fontSize:20,fontWeight:800,letterSpacing:2,color:'#C7D2E4'}}>{e.s2chip}</span>
    </div>
   </div>
   {arrow(segY(1)+sh, capcutAt)}
   {/* ③ 渲染工具（钢边 2px） */}
   <div style={{position:'absolute',top:segY(2),left:L,width:W,height:sh,boxSizing:'border-box',
    border:'2px solid rgba(158,174,204,0.5)',borderRadius:16,
    background:'linear-gradient(163deg,rgba(18,24,38,0.95),rgba(10,14,23,0.95))',
    boxShadow:'0 16px 32px rgba(0,0,0,0.5)',
    opacity:s3.op,transform:`translateY(${s3.dy}px)`,display:'flex',alignItems:'center',gap:16,padding:'0 24px'}}>
    <div style={{width:52,height:52,borderRadius:12,background:'rgba(143,163,200,0.1)',border:'2px solid rgba(158,174,204,0.4)',
     display:'flex',alignItems:'center',justifyContent:'center',flexShrink:0}}><Ico k="cut" s={26} st="#C7D2E4"/></div>
    <div style={{flex:1}}>
     <div style={{fontSize:28,fontWeight:900,letterSpacing:2,color:'#F0E9D8'}}>{e.s3}</div>
     <div style={{fontSize:18,letterSpacing:2,color:'#8FA3C8',marginTop:4}}>{e.s3sub}</div>
    </div>
    <div style={{border:'1.5px solid rgba(158,174,204,0.5)',borderRadius:8,padding:'8px 14px',background:'rgba(143,163,200,0.08)',flexShrink:0,opacity:chipO}}>
     <span style={{fontSize:20,fontWeight:800,letterSpacing:2,color:'#C7D2E4'}}>{e.s3chip}</span>
    </div>
   </div>
   {arrow(segY(2)+sh, doneAt)}
   {/* ④ 成片 V（绿边 3px） */}
   <div style={{position:'absolute',top:segY(3),left:L,width:W,height:sh,boxSizing:'border-box',
    border:'3px solid #7FD8A0',borderRadius:16,background:'rgba(10,20,15,0.75)',
    boxShadow:'0 0 28px rgba(127,216,160,0.22), 0 16px 32px rgba(0,0,0,0.5)',
    opacity:s4.op,transform:`translateY(${s4.dy}px)`,display:'flex',alignItems:'center',gap:18,padding:'0 26px'}}>
    <div style={{width:58,height:58,borderRadius:14,background:'rgba(127,216,160,0.14)',border:'2px solid #7FD8A0',
     display:'flex',alignItems:'center',justifyContent:'center',flexShrink:0}}><Ico k="play" s={32} st="#7FD8A0"/></div>
    <div>
     <div style={{fontSize:34,fontWeight:900,letterSpacing:2,color:'#7FD8A0'}}>{e.s4}</div>
     <div style={{fontSize:16,letterSpacing:2,color:'#8FA3C8',marginTop:5}}>{e.s4sub}</div>
    </div>
   </div>
   <div style={{position:'absolute',top:1040,left:0,right:0,textAlign:'center',fontSize:20,letterSpacing:3,color:'#C7D2E4',
    opacity:interpolate(f,[doneAt+8,doneAt+18],[0,1],clamp)}}>{e.foot}</div>
  </AbsoluteFill>
 );
};
