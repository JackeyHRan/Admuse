// J048 CH5 屏（v4 竖屏重构）：双奖励（左右双卡+合流）/ 特征四格 / 4×5 评分矩阵 / 均衡曝光 / 训练顺序
import React from 'react';
import {AbsoluteFill, interpolate, spring, useCurrentFrame} from 'vk-fx';
import {clamp, Metal, Blurred, Tilt, Ico, GoldNum} from './ui';
import {RollNumber} from './numberFx';
import type {IK} from './ui';

// ── 双奖励（竖屏上下：上蓝「业务效果·真数字」→ 下橙「专家质量·细则」→ 合流；J061 v5 重设计）──
export const DualReward:React.FC<{e:any}>=({e})=>{
 const f=useCurrentFrame();const dur=e.end-e.start;
 const la0=e.left??10;const ra0=e.right??22;
 const out=interpolate(f,[dur-5,dur],[1,0],clamp);
 const L=interpolate(f,[la0,la0+10],[0,1],clamp);
 const R=interpolate(f,[ra0,ra0+10],[0,1],clamp);
 const M=interpolate(f,[ra0+12,ra0+20],[0,1],clamp);
 return (
  <AbsoluteFill style={{opacity:Math.min(interpolate(f,[0,10],[0,1],clamp),out)}}>
   <Blurred src={e.bg} dim={0.62}/>
   <div style={{position:'absolute',top:258,left:0,right:0,textAlign:'center'}}>
    <Metal t={e.title} size={64} ls={10}/>
    <div style={{fontSize:13,letterSpacing:6,color:'#C7D2E4',fontWeight:700,marginTop:8}}>{e.eyebrow}</div>
   </div>
   {/* 上卡 · 业务效果（蓝）v7.5：卡高 284→268，给底部合流箭头留呼吸位 */}
   <div style={{position:'absolute',top:396,left:64,width:640,height:268,opacity:L,transform:`translateY(${(1-L)*16}px)`}}>
    <div style={{width:'100%',height:'100%',border:'3px solid #7FB8E8',borderRadius:16,overflow:'hidden',
     background:'linear-gradient(163deg,rgba(10,18,30,0.95),rgba(6,10,18,0.95))',boxShadow:'0 20px 40px rgba(0,0,0,0.55)',
     display:'flex',flexDirection:'column'}}>
     <div style={{padding:'12px 24px',background:'rgba(127,184,232,0.15)',borderBottom:'2px solid rgba(127,184,232,0.35)',display:'flex',alignItems:'center',justifyContent:'center',gap:10}}>
      <Ico k="chart" s={20} st="#7FB8E8"/><span style={{fontSize:19,letterSpacing:5,fontWeight:900,color:'#7FB8E8'}}>{e.upLabel}</span>
     </div>
     <div style={{flex:1,display:'flex',flexDirection:'column',justifyContent:'center',gap:18,padding:'0 44px'}}>
      {(e.upRows as string[]).map((t,i)=>{
       const ik=['coin','target','shield'][i] as IK;
       const p=interpolate(f,[la0+4+i*5,la0+9+i*5],[0,1],clamp);
       return (
        <div key={i} style={{display:'flex',alignItems:'center',gap:16,opacity:p,transform:`translateX(${(1-p)*-22}px)`}}>
         <Ico k={ik} s={24} st="#7FB8E8"/>
         <span style={{fontSize:26,fontWeight:800,letterSpacing:3,color:'#E8EEF9'}}>{t}</span>
        </div>
       );
      })}
     </div>
    </div>
   </div>
   {/* 下卡 · 专家质量（橙）*/}
   <div style={{position:'absolute',top:692,left:64,width:640,height:268,opacity:R,transform:`translateY(${(1-R)*16}px)`}}>
    <div style={{width:'100%',height:'100%',border:'3px solid #E8A07F',borderRadius:16,overflow:'hidden',
     background:'linear-gradient(163deg,rgba(30,16,10,0.95),rgba(16,9,6,0.95))',boxShadow:'0 20px 40px rgba(0,0,0,0.55)',
     display:'flex',flexDirection:'column'}}>
     <div style={{padding:'12px 24px',background:'rgba(232,160,127,0.15)',borderBottom:'2px solid rgba(232,160,127,0.35)',display:'flex',alignItems:'center',justifyContent:'center',gap:10}}>
      <Ico k="star" s={20} st="#E8A07F"/><span style={{fontSize:19,letterSpacing:5,fontWeight:900,color:'#E8A07F'}}>{e.downLabel}</span>
     </div>
     <div style={{flex:1,display:'flex',flexDirection:'column',alignItems:'center',justifyContent:'center',gap:16,padding:'0 32px'}}>
      <div style={{fontSize:40,fontWeight:900,letterSpacing:5,color:'#F0E9D8',lineHeight:1.15}}>{e.downBig}</div>
      <div style={{fontSize:20,letterSpacing:2,color:'#C8A08F',textAlign:'center',lineHeight:1.8}}>
       {(e.downSub as string[]).map((s,i)=>(<React.Fragment key={i}>{i>0&&<br/>}{s}</React.Fragment>))}
      </div>
     </div>
    </div>
   </div>
   {/* 合流（right 之后）v7.5：蓝/橙两线汇入金色箭头（纯 SVG 无 text），与下卡留 20px 呼吸位，副标压到 15px 远离字幕区 */}
   <div style={{position:'absolute',top:980,left:0,right:0,textAlign:'center',opacity:M,transform:`scale(${interpolate(M,[0,1],[0.9,1],clamp)})`}}>
    <svg width="150" height="36" viewBox="0 0 150 36" style={{filter:'drop-shadow(0 0 10px rgba(255,210,77,0.3))'}}>
     <path d="M36 3 L73 19" stroke="#7FB8E8" strokeWidth="3.5" strokeLinecap="round" fill="none"/>
     <path d="M114 3 L77 19" stroke="#E8A07F" strokeWidth="3.5" strokeLinecap="round" fill="none"/>
     <path d="M75 19 L75 24" stroke="#FFD24D" strokeWidth="3.5" strokeLinecap="round"/>
     <polygon points="65,24 85,24 75,34" fill="#FFD24D"/>
    </svg>
    <div style={{fontSize:30,color:'#E5B54B',fontWeight:900,letterSpacing:4,lineHeight:1.15,marginTop:2,textShadow:'0 0 18px rgba(229,181,75,0.35)'}}>{e.mergeTitle}</div>
    <div style={{fontSize:15,letterSpacing:3,color:'#C7D2E4',marginTop:4,lineHeight:1.3}}>{e.mergeSub}</div>
   </div>
  </AbsoluteFill>
 );
};
// ── 特征四格（竖排四行：图标+标题+说明，逐行滑入）──
export const Feat4:React.FC<{e:any}>=({e})=>{
 const f=useCurrentFrame();const dur=e.end-e.start;
 const cells:[string,string,IK,number][]=[['画面帧','画质 · 产品可见性','image',e.f1??8],
  ['音频 + 口播','节奏 · 情绪 · ASR','wave',e.f2??18],
  ['结构化故事线','叙事逻辑','story',e.f3??28],
  ['广告专属要素','钩子 · 卖点 · CTA','mega',e.f4??38]];
 const out=interpolate(f,[dur-5,dur],[1,0],clamp);
 return (
  <AbsoluteFill style={{opacity:Math.min(interpolate(f,[0,10],[0,1],clamp),out)}}>
   <Blurred src="j048/poster_实验.jpg" dim={0.66}/>
   <div style={{position:'absolute',top:200,left:0,right:0,textAlign:'center'}}>
    <Metal t="对比模型看四组东西" size={52} ls={4}/>
    <div style={{fontSize:13,letterSpacing:5,color:'#C7D2E4',fontWeight:700,marginTop:8}}>REWARD MODEL INPUTS</div>
   </div>
   <div style={{position:'absolute',top:420,left:0,right:0,display:'flex',flexDirection:'column',gap:22,padding:'0 70px'}}>
    {cells.map(([t,d,ik,at],i)=>{
     const on=f>=at;const sp=interpolate(f,[at,at+10],[0,1],clamp);
     return (
      <Tilt key={i} dir={i%2?1:-1} style={{display:'flex',alignItems:'center',gap:20,
       border:`2px solid ${on?'#E5B54B':'rgba(158,174,204,0.3)'}`,borderRadius:14,padding:'18px 24px',
       background:'linear-gradient(163deg,rgba(18,24,38,0.95),rgba(10,14,23,0.95))',
       boxShadow:on?'0 0 22px rgba(229,181,75,0.2), 0 14px 30px rgba(0,0,0,0.5)':'none',
       opacity:on?sp:0.4,
       transform:`translateX(${on?interpolate(sp,[0,1],[24,0],clamp):24}px)`}}>
       <div style={{width:58,height:58,borderRadius:14,background:on?'rgba(229,181,75,0.14)':'rgba(143,163,200,0.1)',
        border:`2px solid ${on?'#E5B54B':'rgba(158,174,204,0.3)'}`,display:'flex',alignItems:'center',justifyContent:'center',flexShrink:0}}>
        <Ico k={ik} s={32} st={on?'#FFD24D':'#8FA3C8'}/>
       </div>
       <div>
        <div style={{fontSize:27,fontWeight:900,letterSpacing:3,color:on?'#FFD24D':'#8FA3C8'}}>{t}</div>
        <div style={{fontSize:15,letterSpacing:2,color:'#8FA3C8',marginTop:5}}>{d}</div>
       </div>
      </Tilt>
     );
    })}
   </div>
  </AbsoluteFill>
 );
};
// ── 4×5 评分矩阵（行=4 内容维度，列=5 质量面；逐格点亮；竖屏内 576 宽网格）──
export const Rubric45:React.FC<{e:any}>=({e})=>{
 const f=useCurrentFrame();const dur=e.end-e.start;
 const rows:[string,IK,number][]=[['脚本','pen',e.r1??8],['画面','image',e.r2??18],['包装','star',e.r3??28],['音频','wave',e.r4??38]];
 const aspAt=e.aspects??50;
 const cols=['原生感','抓注意','连贯','一致','和谐'];
 const out=interpolate(f,[dur-5,dur],[1,0],clamp);
 return (
  <AbsoluteFill style={{opacity:Math.min(interpolate(f,[0,10],[0,1],clamp),out)}}>
   <Blurred src="j048/poster_实验.jpg" dim={0.68}/>
   <div style={{position:'absolute',top:190,left:0,right:0,textAlign:'center'}}>
    <Metal t="评分细则" size={64} ls={10}/>
    <div style={{fontSize:13,letterSpacing:6,color:'#C7D2E4',fontWeight:700,marginTop:8}}>RUBRIC · 专家总结 · 20 格</div>
   </div>
   <div style={{position:'absolute',top:400,left:88,right:88}}>
    <div style={{display:'grid',gridTemplateColumns:'150px repeat(5,1fr)',gap:8}}>
     <div/>
     {cols.map((c,i)=>(
      <div key={i} style={{textAlign:'center',padding:'10px 4px',border:'2px solid #E5B54B',borderRadius:8,
       background:'rgba(229,181,75,0.12)',
       opacity:f>=aspAt?interpolate(f,[aspAt+i*4,aspAt+i*4+6],[0,1],clamp):0.25,
       transform:`scale(${f>=aspAt?interpolate(f,[aspAt+i*4,aspAt+i*4+6],[0.8,1],clamp):1})`}}>
       <span style={{fontSize:19,fontWeight:900,letterSpacing:2,color:'#FFD24D'}}>{c}</span>
      </div>
     ))}
     {rows.map(([t,ik,at],ri)=>(
      <React.Fragment key={ri}>
       <div style={{display:'flex',alignItems:'center',gap:8,padding:'14px 10px',
        border:`2px solid ${f>=at?'#E5B54B':'rgba(158,174,204,0.3)'}`,borderRadius:8,
        background:f>=at?'rgba(229,181,75,0.1)':'rgba(10,14,23,0.85)'}}>
        <Ico k={ik} s={20} st={f>=at?'#FFD24D':'#8FA3C8'}/>
        <span style={{fontSize:23,fontWeight:900,letterSpacing:3,color:f>=at?'#FFD24D':'#8FA3C8'}}>{t}</span>
       </div>
       {cols.map((_,ci)=>(
        <div key={ci} style={{height:62,border:'1.5px solid rgba(158,174,204,0.3)',borderRadius:8,
         background:f>=at?'rgba(229,181,75,0.1)':'rgba(10,14,23,0.85)',
         opacity:f>=at?interpolate(f,[at+3+ci*4,at+8+ci*4],[0.4,1],clamp):0.25,
         display:'flex',alignItems:'center',justifyContent:'center'}}>
         <Ico k="check" s={22} st={f>=at?'#F0E9D8':'#5F6E8C'}/>
        </div>
       ))}
      </React.Fragment>
     ))}
    </div>
   </div>
   <div style={{position:'absolute',bottom:170,left:0,right:0,textAlign:'center',fontSize:15,letterSpacing:3,color:'#8FA3C8',
    opacity:interpolate(f,[aspAt+26,aspAt+36],[0,1],clamp)}}>分维度打分 → 错误才能落到具体环节</div>
  </AbsoluteFill>
 );
};
// ── 均衡曝光（竖屏上下：上金字塔「赢家通吃」→ 下 12 池「随机均等」+≥1000 阈值徽章；J061 v5 重设计，底部鞋对位行已删）──
export const BalancedExposure:React.FC<{e:any}>=({e})=>{
 const f=useCurrentFrame();const dur=e.end-e.start;
 const pyrAt=e.pyrAt??6;const poolAt=e.pool??24;const thrAt=e.thr??40;
 const out=interpolate(f,[dur-5,dur],[1,0],clamp);
 const b1=interpolate(f,[4,12],[0,1],clamp);
 const pIn=f>=poolAt?spring({frame:f-poolAt,fps:24,config:{damping:16,stiffness:250,mass:0.55}}):0;
 const pO=Math.max(0,Math.min(1,pIn));
 // pyrAt 顶层金色脉冲（约 10 帧：提前 2 帧起，保证锚点帧已可见）
 const pw=(f-(pyrAt-2))/11;
 const pulse=f>=pyrAt-2?Math.sin(Math.PI*Math.min(1,Math.max(0,pw))):0;
 const glow=pulse>0.02?`drop-shadow(0 0 ${(6+16*pulse).toFixed(1)}px rgba(255,210,77,${(0.45+0.5*pulse).toFixed(2)}))`:'drop-shadow(0 0 6px rgba(229,181,75,0.35))';
 const green=f>=thrAt;
 return (
  <AbsoluteFill style={{opacity:Math.min(interpolate(f,[0,10],[0,1],clamp),out)}}>
   <Blurred src={e.bg} dim={0.62}/>
   <div style={{position:'absolute',top:258,left:0,right:0,textAlign:'center'}}>
    <Metal t={e.title} size={64} ls={10}/>
    <div style={{fontSize:13,letterSpacing:6,color:'#C7D2E4',fontWeight:700,marginTop:8}}>{e.eyebrow}</div>
   </div>
   {/* block1 · 标准投放 · 赢家通吃（上）*/}
   <div style={{position:'absolute',top:388,left:0,right:0,opacity:b1,transform:`translateY(${(1-b1)*14}px)`}}>
    <div style={{textAlign:'center',fontSize:20,letterSpacing:3,color:'#E8B4B4',fontWeight:800,lineHeight:1.3}}>{e.b1Label}</div>
    {/* v7.5：金字塔灰层提亮（原 0.14 底+7484A0 字在暗底上近不可读）；SVG 只画形，文字改 HTML 叠加（零字体风险，原 <text> 违反规则 7）；顶层金字随脉冲同步缩放 */}
    <div style={{position:'relative',width:420,height:300,margin:'6px auto 0'}}>
     <svg width="420" height="300" viewBox="0 0 420 300">
      <polygon points="90,206 330,206 376,292 44,292" fill="rgba(158,174,204,0.18)" stroke="rgba(158,174,204,0.5)" strokeWidth="1.5"/>
      <polygon points="130,112 290,112 312,196 108,196" fill="rgba(158,174,204,0.32)" stroke="rgba(158,174,204,0.6)" strokeWidth="1.5"/>
      <g style={{transform:`scale(${(1+0.06*pulse).toFixed(4)})`,transformOrigin:'210px 58px',transformBox:'view-box',filter:glow}}>
       <polygon points="210,14 272,64 272,102 148,102 148,64" fill="rgba(229,181,75,0.9)"/>
      </g>
     </svg>
     <div style={{position:'absolute',left:'50%',top:83,transform:`translate(-50%,-50%) scale(${(1+0.06*pulse).toFixed(4)})`,fontSize:18,fontWeight:900,letterSpacing:1,color:'#14100B',whiteSpace:'nowrap'}}>{e.pyrTop}</div>
     <div style={{position:'absolute',left:'50%',top:154,transform:'translate(-50%,-50%)',fontSize:17,fontWeight:700,letterSpacing:2,color:'#C7D2E4',whiteSpace:'nowrap'}}>{e.pyrMid}</div>
     <div style={{position:'absolute',left:'50%',top:249,transform:'translate(-50%,-50%)',fontSize:17,fontWeight:700,letterSpacing:2,color:'#93A5C4',whiteSpace:'nowrap'}}>{e.pyrBase}</div>
    </div>
   </div>
   {/* block2 · 专门流量池 · 随机均等（下，pool 时刻整块 spring 入场）*/}
   <div style={{position:'absolute',top:730,left:0,right:0,opacity:pO,transform:`translateY(${(1-pO)*18}px)`}}>
    <div style={{textAlign:'center',fontSize:20,letterSpacing:3,color:'#8FD4B2',fontWeight:800,lineHeight:1.3}}>{e.b2Label}</div>
    {/* v7.5：格 128×76→142×78（网格宽 560→610 满足全屏屏 block≥600 居中）；绿调降饱和去荧光（#8FE8B0+0.4 光晕×12 格与金蓝灰打架）改柔玉色，光晕 0.4→0.28；格内图标 22/文字 17 居中 */}
    <div style={{display:'grid',gridTemplateColumns:'repeat(4,142px)',gap:14,justifyContent:'center',marginTop:8}}>
     {Array.from({length:12}).map((_,i)=>(
      <div key={i} style={{width:142,height:78,boxSizing:'border-box',borderRadius:10,
       border:`2.5px solid ${green?'#8ED8B2':'rgba(125,196,164,0.5)'}`,
       background:green?'rgba(125,196,164,0.16)':'rgba(125,196,164,0.08)',
       boxShadow:green?'0 0 12px rgba(125,196,164,0.28)':'none',
       opacity:interpolate(f,[poolAt+2+i*2,poolAt+6+i*2],[0,1],clamp),
       display:'flex',flexDirection:'column',alignItems:'center',justifyContent:'center',gap:4}}>
       <Ico k="film" s={22} st={green?'#A5E3C4':'#7FC7A4'}/>
       <span style={{fontSize:17,fontWeight:800,letterSpacing:1,color:green?'#D6F4E4':'#8FCDB0'}}>V{i+1}</span>
      </div>
     ))}
    </div>
    <div style={{marginTop:10,display:'flex',justifyContent:'center'}}>
     <div style={{display:'inline-flex',alignItems:'center',gap:9,border:'2px solid #E5B54B',borderRadius:9,padding:'6px 18px',
      background:'rgba(229,181,75,0.14)',boxShadow:'0 0 18px rgba(229,181,75,0.3)',
      opacity:interpolate(f,[thrAt,thrAt+8],[0,1],clamp),transform:`scale(${interpolate(f,[thrAt,thrAt+8],[0.85,1],clamp)})`}}>
      <Ico k="shield" s={20} st="#FFD24D"/>
      <span style={{fontSize:20,fontWeight:900,letterSpacing:1,color:'#FFD24D',lineHeight:1.3}}>≥</span>
      {/* J061 v7.3：阈值数字改滚动定格（长视频拆解 shot-037 语法，数字口播说出帧起滚，落定≈说出点+1s） */}
      <RollNumber at={thrAt} value={e.thrValue} size={34} color="#FFD24D"/>
      <span style={{fontSize:20,fontWeight:900,letterSpacing:1,color:'#FFD24D',lineHeight:1.3}}>{e.thrLabel}</span>
     </div>
    </div>
   </div>
  </AbsoluteFill>
 );
};
// ── 训练顺序（竖屏上下：DPO 学方向（上）→ 金 ↓ → GRPO 抠细节（下）；J061 v5 重设计）──
export const TrainOrder:React.FC<{e:any}>=({e})=>{
 const f=useCurrentFrame();const dur=e.end-e.start;
 const dpoAt=e.dpo??10;const grpoAt=e.grpo??30;
 const out=interpolate(f,[dur-5,dur],[1,0],clamp);
 const D=interpolate(f,[dpoAt,dpoAt+10],[0,1],clamp);
 const G=interpolate(f,[grpoAt,grpoAt+10],[0,1],clamp);
 const A=interpolate(f,[grpoAt-8,grpoAt-1],[0,1],clamp);
 const W=interpolate(f,[grpoAt+18,grpoAt+26],[0,1],clamp);
 return (
  <AbsoluteFill style={{opacity:Math.min(interpolate(f,[0,10],[0,1],clamp),out)}}>
   <Blurred src="j048/poster_神经.jpg" dim={0.62}/>
   <div style={{position:'absolute',top:258,left:0,right:0,textAlign:'center'}}>
    <Metal t="训练顺序" size={64} ls={10}/>
    <div style={{fontSize:13,letterSpacing:6,color:'#C7D2E4',fontWeight:700,marginTop:8}}>先方向 · 后细节 · 不能反</div>
   </div>
   {/* DPO 卡（上）*/}
   <div style={{position:'absolute',top:400,left:64,width:640,height:264,opacity:D,transform:`translateY(${(1-D)*16}px)`}}>
    <div style={{width:'100%',height:'100%',border:'3px solid #7FB8E8',borderRadius:16,
     background:'linear-gradient(163deg,rgba(10,18,30,0.95),rgba(6,10,18,0.95))',boxShadow:'0 20px 40px rgba(0,0,0,0.55)',
     display:'flex',flexDirection:'column',alignItems:'center',justifyContent:'center',gap:10}}>
     <div style={{display:'flex',alignItems:'center',gap:12}}>
      <Ico k="compass" s={28} st="#7FB8E8"/>
      <span style={{fontSize:40,fontWeight:900,letterSpacing:6,color:'#7FB8E8',lineHeight:1.1}}>DPO</span>
     </div>
     <div style={{fontSize:24,letterSpacing:8,color:'#E8EEF9',fontWeight:800}}>学方向</div>
     <div style={{fontSize:20,letterSpacing:1,color:'#8FA3C8',lineHeight:1.6}}>均衡曝光偏好数据<br/>两阶段都推一把</div>
    </div>
   </div>
   {/* 金色 ↓ 大箭头（grpo-8 帧出现）*/}
   <div style={{position:'absolute',top:664,left:0,right:0,textAlign:'center',lineHeight:'60px',fontSize:54,fontWeight:900,color:'#E5B54B',opacity:A,textShadow:'0 0 20px rgba(229,181,75,0.55)'}}>↓</div>
   {/* GRPO 卡（下）*/}
   <div style={{position:'absolute',top:728,left:64,width:640,height:264,opacity:G,transform:`translateY(${(1-G)*16}px)`}}>
    <div style={{width:'100%',height:'100%',border:'3px solid #FFD24D',borderRadius:16,
     background:'linear-gradient(163deg,rgba(22,20,14,0.95),rgba(12,12,10,0.95))',
     boxShadow:'0 0 26px rgba(229,181,75,0.25), 0 20px 40px rgba(0,0,0,0.55)',
     display:'flex',flexDirection:'column',alignItems:'center',justifyContent:'center',gap:10}}>
     <div style={{display:'flex',alignItems:'center',gap:12}}>
      <Ico k="gear" s={28} st="#FFD24D"/>
      <span style={{fontSize:40,fontWeight:900,letterSpacing:6,color:'#FFD24D',lineHeight:1.1}}>GRPO</span>
     </div>
     <div style={{fontSize:24,letterSpacing:8,color:'#F0E9D8',fontWeight:800}}>抠细节</div>
     <div style={{fontSize:20,letterSpacing:1,color:'#8FA3C8',lineHeight:1.6}}>选策略＝过程奖励<br/>做初稿＝结果奖励</div>
    </div>
   </div>
   <div style={{position:'absolute',top:1002,left:0,right:0,textAlign:'center',fontSize:24,letterSpacing:4,color:'#C7D2E4',lineHeight:1.3,opacity:W}}>方向错了，细节越抠越歪</div>
  </AbsoluteFill>
 );
};
