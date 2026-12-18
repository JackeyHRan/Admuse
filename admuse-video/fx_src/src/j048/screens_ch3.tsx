// J048 CH3 屏（v4 竖屏重构）：策略目录（横 3 列 → 竖 3 层货架）/ 轻剪浮卡 / 约束浮卡 / 创意疲劳曲线
import React from 'react';
import {AbsoluteFill, interpolate, spring, useCurrentFrame} from 'vk-fx';
import {clamp, pop, Metal, Blurred, Tilt, Ico} from './ui';
import type {IK} from './ui';

// ── 策略目录 v2（竖版货架：3 族自上而下逐层上架；未上架=「?」空位）──
export const CatalogCard:React.FC<{e:any}>=({e})=>{
 const f=useCurrentFrame();const dur=e.end-e.start;
 const fams:[string,IK,string,number][]=[
  ['素材剪辑','scissors','ASSET EDITING · 旧素材重新剪',e.c1??10],
  ['参考生成','sparkle','REF GENERATION · 参考图拍新的',e.c2??20],
  ['跨素材混剪','shuffle','CROSS REMIX · 拆开重组故事线重写',e.c3??30]];
 const out=interpolate(f,[dur-5,dur],[1,0],clamp);
 const y0=392,sh=158,gapA=22;
 return (
  <AbsoluteFill style={{opacity:Math.min(interpolate(f,[0,10],[0,1],clamp),out)}}>
   <Blurred src="j048/poster_物流.jpg" dim={0.6}/>
   <div style={{position:'absolute',top:190,left:0,right:0,textAlign:'center'}}>
    <Metal t="策略目录" size={66} ls={8}/>
    <div style={{fontSize:13,letterSpacing:6,color:'#C7D2E4',fontWeight:700,marginTop:8}}>STRATEGY CATALOG · 十余条 · 三大族</div>
   </div>
   {/* 货架脊线 */}
   <div style={{position:'absolute',left:96,top:y0+8,width:3,height:sh*3+gapA*2-16,
    background:'repeating-linear-gradient(180deg,rgba(229,181,75,0.4) 0 8px,transparent 8px 16px)'}}/>
   {fams.map(([cn,ik,en,at],i)=>{
    const on=f>=at;const sp=spring({frame:f-at,fps:24,config:{damping:17,stiffness:250,mass:0.55}});
    const y=y0+i*(sh+gapA);
    return (
     <React.Fragment key={i}>
      <div style={{position:'absolute',left:87,top:y+sh/2-7,width:21,height:21,borderRadius:'50%',
       background:on?'#FFD24D':'rgba(158,174,204,0.45)',transform:`scale(${on?interpolate(sp,[0,1],[1.5,1],clamp):1})`,
       boxShadow:on?'0 0 16px rgba(255,210,77,0.8)':'none'}}/>
      <div style={{position:'absolute',left:140,top:y,width:568,height:sh,
       opacity:on?interpolate(sp,[0,1],[0,1],clamp):1,
       transform:`translateX(${on?interpolate(sp,[0,1],[30,0],clamp):30}px)`,
       border:`${on?'3px solid #E5B54B':'2px dashed rgba(158,174,204,0.35)'}`,borderRadius:14,boxSizing:'border-box',
       background:on?'linear-gradient(163deg,rgba(18,24,38,0.94) 0%,rgba(10,14,23,0.94) 100%)':'rgba(10,14,23,0.5)',
       boxShadow:on?'0 0 26px rgba(229,181,75,0.25), 0 16px 32px rgba(0,0,0,0.5)':'none'}}>
       {on?(
        <div style={{display:'flex',alignItems:'center',gap:18,height:'100%',padding:'0 22px',boxSizing:'border-box'}}>
         <div style={{width:64,height:64,borderRadius:14,background:'rgba(229,181,75,0.14)',border:'2px solid #E5B54B',
          display:'flex',alignItems:'center',justifyContent:'center',flexShrink:0}}><Ico k={ik} s={34} st="#FFD24D"/></div>
         <div>
          <div style={{fontSize:12,letterSpacing:3,color:'#7484A0',fontWeight:700,marginBottom:6}}>{en}</div>
          <Metal t={cn} size={40} ls={4} gold/>
         </div>
        </div>
       ):(
        <div style={{display:'flex',alignItems:'center',justifyContent:'center',height:'100%'}}>
         <span style={{fontSize:56,fontWeight:900,color:'#5F6E8C'}}>?</span>
        </div>
       )}
      </div>
     </React.Fragment>
    );
   })}
   <div style={{position:'absolute',bottom:180,left:0,right:0,textAlign:'center',fontSize:14,letterSpacing:3,color:'#8FA3C8'}}>
    专家定义 · 有效性约束 · 当场推理
   </div>
  </AbsoluteFill>
 );
};
// ── 轻剪例 浮卡（竖屏右浮卡：两个动作逐条+论文发现金框）──
export const LightEditCard:React.FC<{e:any}>=({e})=>{
 const f=useCurrentFrame();const dur=e.end-e.start;
 const rows:[string,string,IK,number][]=[['旧片表现好','轻剪就行','check',6],
  ['动作①','换更带劲的 BGM','wave',e.bgmAt??16],
  ['动作②','加强行动号召 CTA','mega',e.ctaAt??26]];
 const ap=pop(f,24,240);const out=interpolate(f,[dur-5,dur],[1,0],clamp);
 return (
  <div style={{position:'absolute',right:16,top:400,width:352,height:440,opacity:Math.min(interpolate(ap,[0,1],[0,1],clamp),out),
   transform:`translateY(${(1-ap)*16}px)`,transformOrigin:'50% 0',
   border:'2px solid rgba(150,170,205,0.4)',borderRadius:16,overflow:'hidden',
   background:'linear-gradient(163deg,#121826 0%,#0A0E17 60%,#070A11 100%)',
   boxShadow:'0 22px 48px rgba(0,0,0,0.62)'}}>
   <div style={{padding:'18px 22px 0'}}>
    <div style={{fontSize:10,letterSpacing:3,color:'#66758F'}}>LIGHTWEIGHT EDIT</div>
    <div style={{fontSize:20,fontWeight:800,letterSpacing:4,color:'#C7D2E4',marginTop:2}}>轻剪 · 两个动作</div>
   </div>
   <div style={{margin:'14px 22px 0',borderTop:'1px solid rgba(150,170,205,0.22)',paddingTop:12,display:'flex',flexDirection:'column',gap:11}}>
    {rows.filter(r=>f>=r[3]).map(([k,v,ik,at],i)=>(
     <div key={i} style={{display:'flex',alignItems:'center',gap:10,
      opacity:interpolate(f,[at,at+8],[0,1],clamp),transform:`translateX(${interpolate(f,[at,at+8],[14,0],clamp)}px)`}}>
      <div style={{width:34,height:34,borderRadius:9,background:'rgba(143,163,200,0.1)',display:'flex',alignItems:'center',justifyContent:'center',flexShrink:0}}>
       <Ico k={ik} s={19} st="#C7D2E4"/>
      </div>
      <span style={{fontSize:14,letterSpacing:2,color:'#66758F',width:76}}>{k}</span>
      <span style={{fontSize:17,fontWeight:900,letterSpacing:1,color:'#F0E9D8'}}>{v}</span>
     </div>
    ))}
   </div>
   <div style={{margin:'16px 22px 0',border:'2px solid #E5B54B',borderRadius:10,padding:'12px 14px',background:'rgba(229,181,75,0.08)',
    opacity:interpolate(f,[e.beatAt??38,(e.beatAt??38)+10],[0,1],clamp)}}>
    <div style={{display:'flex',alignItems:'center',gap:8,marginBottom:6}}>
     <Ico k="star" s={15} st="#FFD24D"/><span style={{fontSize:12,letterSpacing:3,color:'#FFD24D',fontWeight:800}}>论文发现</span>
    </div>
    <div style={{fontSize:17,fontWeight:900,letterSpacing:2,color:'#FFD24D',lineHeight:1.5}}>BGM 节拍 × 剪辑点<br/>与线上效果强相关</div>
   </div>
  </div>
 );
};
// ── 有效性约束 浮卡（竖屏右浮卡：红叉约束行）──
export const ConstraintCard:React.FC<{e:any}>=({e})=>{
 const f=useCurrentFrame();const dur=e.end-e.start;
 const ap=pop(f,24,240);const out=interpolate(f,[dur-5,dur],[1,0],clamp);
 return (
  <div style={{position:'absolute',right:16,top:400,width:352,height:350,opacity:Math.min(interpolate(ap,[0,1],[0,1],clamp),out),
   transform:`translateY(${(1-ap)*16}px)`,transformOrigin:'50% 0',
   border:'2px solid rgba(150,170,205,0.4)',borderRadius:16,overflow:'hidden',
   background:'linear-gradient(163deg,#121826 0%,#0A0E17 60%,#070A11 100%)',
   boxShadow:'0 22px 48px rgba(0,0,0,0.62)'}}>
   <div style={{padding:'18px 22px 0'}}>
    <div style={{fontSize:10,letterSpacing:3,color:'#66758F'}}>VALIDITY CONSTRAINT</div>
    <div style={{fontSize:20,fontWeight:800,letterSpacing:4,color:'#C7D2E4',marginTop:2}}>判断是带约束的</div>
   </div>
   {[{cond:'素材不够长',act:'混剪',ik:'shuffle' as IK,at:e.r1??8},{cond:'源视频在唱歌',act:'换 BGM',ik:'wave' as IK,at:e.r2??22}].map((r,i)=>(
    <div key={i} style={{margin:'14px 22px 0',border:'2px solid rgba(214,110,110,0.5)',borderRadius:10,padding:'12px 14px',
     display:'flex',alignItems:'center',gap:10,
     opacity:interpolate(f,[r.at,r.at+8],[0,1],clamp),transform:`translateX(${interpolate(f,[r.at,r.at+8],[16,0],clamp)}px)`,
     background:'rgba(50,18,22,0.4)'}}>
     <div style={{width:36,height:36,borderRadius:9,background:'rgba(214,110,110,0.12)',display:'flex',alignItems:'center',justifyContent:'center',flexShrink:0}}>
      <Ico k={r.ik} s={20} st="#E8B4B4"/>
     </div>
     <span style={{fontSize:16,letterSpacing:1,color:'#E8B4B4',flex:1}}>{r.cond}</span>
     <span style={{display:'flex',alignItems:'center',gap:5}}>
      <span style={{fontSize:18,fontWeight:900,color:'#FF7B7B'}}>{r.act}</span>
      <svg width="20" height="20" viewBox="0 0 20 20"><path d="M4 4 L16 16 M16 4 L4 16" stroke="#FF7B7B" strokeWidth="3" strokeLinecap="round"/></svg>
     </span>
    </div>
   ))}
   <div style={{padding:'12px 22px 0',fontSize:13,letterSpacing:2,color:'#66758F',
    opacity:interpolate(f,[(e.r2??22)+12,(e.r2??22)+20],[0,1],clamp)}}>约束＝投放的人用脚投票投出来的</div>
  </div>
 );
};
// ── 创意疲劳曲线（曲线=图形保留；竖屏内收窄为 600×520，三红点逐段标注）──
export const FatigueCurve:React.FC<{e:any}>=({e})=>{
 const f=useCurrentFrame();const dur=e.end-e.start;
 const out=interpolate(f,[dur-5,dur],[1,0],clamp);
 const P:[number,number][]=[[0,120],[60,118],[120,104],[170,70],[220,44],[300,30],[380,22],[460,18],[540,16]];
 const pts=P.map(([x,y])=>`${x+80},${340-y*1.6}`).join(' ');
 const reveal=interpolate(f,[e.p1??12,(e.p3??44)+10],[0,1],clamp);
 return (
  <AbsoluteFill style={{opacity:Math.min(interpolate(f,[0,10],[0,1],clamp),out)}}>
   <Blurred src="j048/poster_投放.jpg" dim={0.68}/>
   <div style={{position:'absolute',top:180,left:0,right:0,textAlign:'center'}}>
    <Metal t="创意疲劳" size={66} ls={8}/>
    <div style={{fontSize:13,letterSpacing:6,color:'#C7D2E4',fontWeight:700,marginTop:8}}>CREATIVE FATIGUE · 投放天数 vs 点击率</div>
   </div>
   <svg width="768" height="560" viewBox="0 0 768 560" style={{position:'absolute',top:320}}>
    <line x1="80" y1="340" x2="688" y2="340" stroke="rgba(158,174,204,0.35)" strokeWidth="2"/>
    <line x1="80" y1="40" x2="80" y2="340" stroke="rgba(158,174,204,0.35)" strokeWidth="2"/>
    <text x="688" y="370" fill="#5F6E8C" fontSize="14" textAnchor="end">天数 →</text>
    <text x="70" y="52" fill="#5F6E8C" fontSize="14" textAnchor="end">CTR</text>
    <polyline points={pts} fill="none" stroke="#E5B54B" strokeWidth="5" strokeLinecap="round"
     strokeDasharray="800" strokeDashoffset={800*(1-reveal)}/>
    {[[e.p1??12,'前 3 天 · 正常',120,104],[e.p2??28,'第 7 天 · 开始掉',170,70],[e.p3??44,'第 14 天 · 必须换',220,44]].map(([at,lab,x,y],i)=>(
     <g key={i} opacity={f>=(at as number)?1:0}>
      <circle cx={(x as number)+80} cy={340-(y as number)*1.6} r="9" fill="#FFD24D" stroke="#14100B" strokeWidth="3"/>
      <text x={(x as number)+80} y={340-(y as number)*1.6-22} fill="#FFD24D" fontSize="21" fontWeight="900" textAnchor="middle">{lab as string}</text>
     </g>
    ))}
   </svg>
   <div style={{position:'absolute',top:910,left:0,right:0,textAlign:'center',fontSize:17,letterSpacing:3,color:'#C7D2E4',
    opacity:interpolate(f,[(e.p3??44)+12,(e.p3??44)+22],[0,1],clamp)}}>主战场在换，不在拍</div>
  </AbsoluteFill>
 );
};
