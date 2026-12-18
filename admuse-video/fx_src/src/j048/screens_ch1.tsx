// J048 CH1 屏（v4 竖屏重构 2026-09-13）：章卡 v2（Ken Burns+两段金）/ 时间线竖版 / 艺术vs广告 / 论文页
import React from 'react';
import {AbsoluteFill, Img, interpolate, spring, staticFile, useCurrentFrame} from 'vk-fx';
import {clamp, pop, Metal, Blurred, Dark, Tilt, Ico, GoldNum} from './ui';
import type {IK} from './ui';

// ── 章卡 v2（shot-016 语法：背景 Ken Burns 呼吸 + 主金字 0.5s 纯透明度落定 + 副字二次淡入 + 斜面高光）
// v7.5 A12：①章号入金框 tag 胶囊（章节号/EN 副标口径）②背景提亮+中心压暗保金字对比 ③EN 副标加强
export const ChapterCard:React.FC<{e:any}>=({e})=>{
 const f=useCurrentFrame();const dur=e.end-e.start;
 const out=interpolate(f,[dur-5,dur],[1,0],clamp);
 const kb=1+0.045*Math.min(1,f/(dur*0.8)); // Ken Burns <5% 呼吸
 const t=e.text;let _eff=0;for(const _ch of t){_eff+=(/[\u2e80-\u9fff\uff00-\uffef]/.test(_ch)?1:0.56)}
 const _size=Math.min(96,Math.floor(680/_eff)-10);
 const mainIn=interpolate(f,[3,13],[0,1],clamp); // 主字 0.4s 纯透明度（无位移，shot-016 实测）
 const subIn=interpolate(f,[14,22],[0,1],clamp); // 副字二次淡入 0.3s
 const _m=String(e.id??'').match(/CH(\d+)/i); // 章号（J048/J061 同 id 口径；缺失则不画号，保持原行为）
 const _num=_m?_m[1].padStart(2,'0'):null;
 return (
  <AbsoluteFill style={{opacity:out}}>
   <div style={{position:'absolute',inset:0,transform:`scale(${kb})`,transformOrigin:'50% 42%'}}>
    {e.bg?<Img src={staticFile(e.bg)} style={{width:'100%',height:'100%',objectFit:'cover',filter:'blur(16px) brightness(0.62)'}}/>:<Dark/>}
   </div>
   <AbsoluteFill style={{background:'radial-gradient(90% 70% at 50% 45%,transparent 0%,rgba(4,6,12,0.55) 100%)'}}/>
   {/* A12：中心柔和压暗——海报中央亮柱不再贯穿金字，保标题对比 */}
   <AbsoluteFill style={{background:'radial-gradient(58% 30% at 50% 46%,rgba(4,6,12,0.5) 0%,transparent 100%)'}}/>
   <div style={{position:'absolute',inset:0,display:'flex',flexDirection:'column',alignItems:'center',justifyContent:'center',gap:18}}>
    <div style={{display:'flex',alignItems:'center',gap:12,fontSize:16,letterSpacing:8,color:'#C7D2E4',fontWeight:700,
     border:'1px solid rgba(229,181,75,0.55)',borderRadius:6,padding:'5px 18px',background:'rgba(8,10,18,0.55)',
     boxShadow:'0 0 16px rgba(229,181,75,0.18)',
     opacity:interpolate(f,[0,8],[0,1],clamp)}}>
     {_num&&<span style={{color:'#FFD24D',letterSpacing:3,fontWeight:900}}>{_num}</span>}
     {_num&&<span style={{width:1,height:14,background:'rgba(229,181,75,0.5)'}}/>}
     {e.tag}
    </div>
    <div style={{opacity:mainIn,textAlign:'center'}}>
     <Metal t={t} size={_size} ls={10} gold/>
     <div style={{height:2,width:'72%',margin:'14px auto 0',background:'linear-gradient(90deg,transparent,rgba(229,181,75,0.9),transparent)'}}/>
    </div>
    {e.en&&<div style={{fontSize:16,letterSpacing:6,color:'#C7D2E4',fontWeight:700,opacity:subIn}}>{e.en}</div>}
   </div>
  </AbsoluteFill>
 );
};
// ── 时间线屏 v2（竖版：年份金标在左、卡行自上而下、竖直金线推进；原横轴 4 列改竖排）──
export const Timeline48:React.FC<{e:any}>=({e})=>{
 const f=useCurrentFrame();
 const nodes:[string,IK,string,string,number][]=[
  ['2024','sparkle','Sora 发布','10 秒海底世界 · 行业炸穿',e.n1??10],
  ['2025','target','Veo · 可灵 · Seedance','军备竞赛 · 一年一换代',e.n2??24],
  ['','check','生成，解决了','画质在线 · 成本几分钱',e.n4??40],
  ['2026','bulb','问题变了','生成任务 → 推理问题',e.n5??56]];
 const y0=372,gap=168;
 const lineP=interpolate(f,[(e.n1??10),(e.n5??56)+24],[0,1],clamp);
 return (
  <AbsoluteFill style={{opacity:interpolate(f,[0,10],[0,1],clamp)}}>
   <Dark/>
   <div style={{position:'absolute',top:168,left:0,right:0,textAlign:'center'}}>
    <Metal t="能生成，不再是难题" size={56} ls={6}/>
    <div style={{fontSize:14,letterSpacing:6,color:'#7484A0',fontWeight:700,marginTop:8}}>THE BOTTLENECK MOVED</div>
   </div>
   {/* 竖直金线 */}
   <div style={{position:'absolute',left:150,top:y0-8,width:4,height:gap*3+16,background:'rgba(158,174,204,0.22)',borderRadius:2}}/>
   <div style={{position:'absolute',left:150,top:y0-8,width:4,height:(gap*3+16)*lineP,background:'linear-gradient(180deg,#F4DFA0,#E5B54B)',borderRadius:2,
    boxShadow:'0 0 14px rgba(229,181,75,0.6)'}}/>
   {nodes.map((n,i)=>{
    const [en,ik,cn,d,at]=n;const y=y0+i*gap;const on=f>=at;
    const sp=spring({frame:f-at,fps:24,config:{damping:15,stiffness:240,mass:0.55}});
    return (
     <React.Fragment key={i}>
      {/* 年份金标（左） */}
      {en&&<div style={{position:'absolute',left:52,top:y-16,opacity:on?interpolate(sp,[0,1],[0,1],clamp):0.3,
       fontSize:34,fontWeight:900,letterSpacing:3,color:on?'#FFD24D':'#8FA3C8'}}>{en}</div>}
      {/* 节点点 */}
      <div style={{position:'absolute',left:141,top:y-12,width:22,height:22,borderRadius:'50%',
       background:on?'#FFD24D':'rgba(158,174,204,0.5)',boxShadow:on?'0 0 18px rgba(255,210,77,0.85)':'none',
       transform:`scale(${on?interpolate(sp,[0,1],[1.5,1],clamp):1})`}}/>
      {/* 卡行（右） */}
      <div style={{position:'absolute',left:206,top:y-46,width:500,opacity:on?interpolate(sp,[0,1],[0,1],clamp):0.25,
       transform:`translateX(${on?interpolate(sp,[0,1],[26,0],clamp):26}px)`}}>
       <Tilt dir={i%2?1:-1} style={{border:`2px solid ${on?'#E5B54B':'rgba(158,174,204,0.35)'}`,borderRadius:13,
        padding:'14px 20px',background:'linear-gradient(163deg,rgba(18,24,38,0.95) 0%,rgba(10,14,23,0.95) 100%)',
        boxShadow:on?'0 0 22px rgba(229,181,75,0.22), 0 12px 26px rgba(0,0,0,0.5)':'none'}}>
        <div style={{display:'flex',alignItems:'center',gap:12}}>
         <Ico k={ik} s={26} st={on?'#FFD24D':'#8FA3C8'}/>
         <span style={{fontSize:26,fontWeight:900,letterSpacing:2,color:'#F0E9D8'}}>{cn}</span>
        </div>
        <div style={{fontSize:15,letterSpacing:2,color:'#8FA3C8',marginTop:7}}>{d}</div>
       </Tilt>
      </div>
     </React.Fragment>
    );
   })}
   <div style={{position:'absolute',bottom:190,left:0,right:0,textAlign:'center',fontSize:16,letterSpacing:4,color:'#8FA3C8',
    opacity:interpolate(f,[(e.n5??56)+6,(e.n5??56)+16],[0,1],clamp)}}>下一个瓶颈：判断力</div>
  </AbsoluteFill>
 );
};
// ── 艺术 vs 广告（竖屏左右双卡：左灰「美不美」右金「三个数字」；数字逐条对位）──
export const ArtVsAd:React.FC<{e:any}>=({e})=>{
 const f=useCurrentFrame();const dur=e.end-e.start;
 const out=interpolate(f,[dur-5,dur],[1,0],clamp);
 const L=interpolate(f,[0,12],[0,1],clamp);
 const Rr=interpolate(f,[8,20],[0,1],clamp);
 return (
  <AbsoluteFill style={{opacity:Math.min(Math.min(L,Rr),out)}}>
   <Blurred src="j048/poster_投放.jpg" dim={0.62}/>
   <div style={{position:'absolute',top:190,left:0,right:0,textAlign:'center'}}>
    <Metal t="广告不是艺术品" size={64} ls={8}/>
   </div>
   <div style={{position:'absolute',top:420,left:44,width:322,transform:`translateX(${(1-L)*-40}px)`,opacity:L}}>
    <Tilt dir={-1} style={{border:'2px solid rgba(158,174,204,0.4)',borderRadius:14,overflow:'hidden',background:'linear-gradient(163deg,rgba(16,22,34,0.94),rgba(10,14,23,0.94))'}}>
     <div style={{padding:'12px 18px',background:'rgba(143,163,200,0.14)',display:'flex',alignItems:'center',gap:8}}>
      <Ico k="image" s={18} st="#8FA3C8"/><span style={{fontSize:15,letterSpacing:4,fontWeight:800,color:'#8FA3C8'}}>艺术品</span>
     </div>
     <div style={{padding:'24px 20px'}}>
      <div style={{fontSize:44,fontWeight:900,color:'#C7D2E4',letterSpacing:6}}>美不美？</div>
      <div style={{fontSize:16,letterSpacing:2,color:'#66758F',marginTop:16,lineHeight:1.7}}>画质表 · 审美分<br/>创作者说了算</div>
     </div>
    </Tilt>
   </div>
   <div style={{position:'absolute',top:420,right:44,width:360,transform:`translateX(${(1-Rr)*40}px)`,opacity:Rr}}>
    <Tilt dir={1} style={{border:'3px solid #E5B54B',borderRadius:14,overflow:'hidden',background:'linear-gradient(163deg,rgba(22,20,14,0.96),rgba(12,12,10,0.96))'}}>
     <div style={{padding:'12px 18px',background:'rgba(229,181,75,0.16)',display:'flex',alignItems:'center',gap:8}}>
      <Ico k="chart" s={18} st="#FFD24D"/><span style={{fontSize:15,letterSpacing:4,fontWeight:900,color:'#FFD24D'}}>广告</span>
     </div>
     <div style={{padding:'24px 20px'}}>
      <div style={{fontSize:25,fontWeight:900,color:'#F0E9D8',letterSpacing:3,marginBottom:16}}>三个数字：</div>
      {['多少人点','多少人买','投一块钱回来几块钱'].map((t,i)=>(
       <div key={i} style={{opacity:interpolate(f,[18+i*10,26+i*10],[0,1],clamp),
        display:'flex',alignItems:'center',gap:12,marginBottom:14}}>
        <div style={{width:34,height:34,borderRadius:'50%',background:'#E5B54B',color:'#14100B',fontSize:19,fontWeight:900,
         display:'flex',alignItems:'center',justifyContent:'center'}}>{i+1}</div>
        <span style={{fontSize:23,fontWeight:800,letterSpacing:2,color:'#F0E9D8'}}>{t}</span>
       </div>
      ))}
     </div>
    </Tilt>
   </div>
  </AbsoluteFill>
 );
};
// ── 论文页（j046 DocScene 迁移 + 竖屏适配：斜页+高亮擦+中文对照；金章改右上）──
export const DocScene48:React.FC<{e:any}>=({e})=>{
 const f=useCurrentFrame();const dur=e.end-e.start;
 const inO=interpolate(f,[0,12],[0,1],clamp);
 const scrollY=interpolate(f,[0,dur],[110,-70],clamp);
 const hlAt=e.hlAt??Infinity;
 const zhAt=e.zhAt??hlAt+14;
 const zhLineAt=e.zhLineAt??zhAt;
 const stampAt=e.stampAt??Infinity;
 const lastAt=e.lastAt??Infinity;
 const wipe=(from:number,at:number)=>interpolate(f,[at,at+22],[0,1],clamp);
 const line=(en:string,zh:string|undefined,hi:'off'|'en'|'zh'|'both'|'dimhi'='off',hlAt2?:number)=>{
  const enHi=hi==='en'||hi==='both'?wipe(0,hlAt2??hlAt):0;
  const zhHi=hi==='zh'||hi==='both'?wipe(0,hlAt2??zhAt):0;
  return (
   <div style={{marginBottom:13}}>
    <div style={{position:'relative',fontSize:16,lineHeight:1.52,color:hi==='dimhi'?'#C9D6EE':'#6E7F9E'}}>
     <div style={{position:'absolute',left:-4,right:'-100vw',bottom:1,top:2,background:'#3E55B5',transform:`scaleX(${enHi})`,transformOrigin:'0 50%',zIndex:0}}/>
     <span style={{position:'relative',zIndex:1,fontWeight:hi==='dimhi'?700:400,color:enHi>0?'#FFFFFF':'inherit'}}>{en}</span>
    </div>
    {zh&&f>=zhLineAt&&(
     <div style={{position:'relative',marginTop:6,fontSize:18,lineHeight:1.5,fontWeight:700,color:'#E8EEF9',
      opacity:interpolate(f,[zhLineAt,zhLineAt+10],[0,1],clamp),transform:`translateY(${interpolate(f,[zhLineAt,zhLineAt+10],[-8,0],clamp)}px)`}}>
      <div style={{position:'absolute',left:-5,right:'-100vw',bottom:1,top:1,background:'#3E55B5',transform:`scaleX(${zhHi})`,transformOrigin:'0 50%',zIndex:0}}/>
      <span style={{position:'relative',zIndex:1}}>{zh}</span>
     </div>
    )}
   </div>
  );
 };
 return (
  <AbsoluteFill style={{opacity:inO,background:'#08101E'}}>
   <AbsoluteFill style={{background:'radial-gradient(120% 90% at 50% 30%, #0D1830 0%, #08101E 60%, #050B16 100%)'}}/>
   <div style={{position:'absolute',inset:'-6% -3%',transform:`rotate(-1.6deg) translateY(${scrollY*0.35}px)`}}>
    <div style={{position:'absolute',inset:0,background:'rgba(13,24,44,0.55)',backdropFilter:'blur(1px)'}}/>
    <div style={{position:'absolute',top:150,left:56,right:56}}>
     <div style={{display:'flex',alignItems:'baseline',gap:12,marginBottom:8}}>
      <div style={{fontSize:32,fontWeight:900,letterSpacing:2,color:'#E8EEF9'}}>AgenticGen</div>
      <div style={{fontSize:12,letterSpacing:2,color:'#5F7396'}}>ByteDance · 清华 · 港中文 · 2026-09-10</div>
     </div>
     <div style={{fontSize:15,letterSpacing:1,color:'#8FA3C8',marginBottom:22,lineHeight:1.45}}>
      Reward-Guided Agentic Video Generation for Advertising
     </div>
     <div style={{borderTop:'1px solid rgba(120,145,190,0.25)',marginBottom:26}}/>
     {line('Advertising video generation is a product-conditioned reasoning problem, measured by online business metrics.','广告视频生成，是一个由线上业务指标衡量的产品条件化推理问题。','off')}
     {line('AgenticGen decomposes it into two trainable stages: strategy selection, then draft generation.','AgenticGen 把它拆成两段可训练推理：先选策略，再做初稿。','off')}
     {line('The agent writes the script, storyboard and tool calls, and calls a video model to shoot the draft.','Agent 自己写剧本、分镜和工具指令，调用视频模型拍初稿。','off')}
     {line('In online A/B tests, CTR improves by 2.72% and CVR by 2.63% over the SFT baseline.','线上 A/B 实验：点击率 +2.72%，转化率 +2.63%（vs SFT 基线）','both')}
     <div style={{height:10}}/>
     <div style={{opacity:interpolate(f,[lastAt,lastAt+10],[0.45,0.95],clamp)}}>
      {line('Rewards come from balanced online exposure feedback plus expert quality, trained with DPO and GRPO.','奖励＝均衡曝光的真实投放反馈＋专家质量，DPO 先学偏好，GRPO 再精修。','dimhi')}
     </div>
     <div style={{marginTop:30,fontSize:11,letterSpacing:2,color:'#4A5E82'}}>
      注：竞品调研 · 论文公开信息整理
     </div>
    </div>
   </div>
   {f>=stampAt&&(
    <div style={{position:'absolute',right:56,top:540,transform:`rotate(-9deg) scale(${interpolate(pop(f-stampAt,24,320),[0,1],[1.6,1])})`,
     opacity:interpolate(pop(f-stampAt,24,320),[0,1],[0,1])}}>
     <div style={{padding:'10px 22px',border:'4px solid #E5B54B',borderRadius:10,background:'rgba(10,14,24,0.35)',
      boxShadow:'0 0 30px rgba(229,181,75,0.4), inset 0 0 14px rgba(229,181,75,0.25)'}}>
      <span style={{fontSize:40,fontWeight:900,color:'#E5B54B',letterSpacing:6}}>真金白银</span>
     </div>
    </div>
   )}
  </AbsoluteFill>
 );
};
