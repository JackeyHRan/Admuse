import React from 'react';
import {AbsoluteFill, OffthreadVideo, interpolate, spring, staticFile, useCurrentFrame, useVideoConfig} from 'vk-fx';
import {J0411C as C} from './J0411Extras';
const clamp={extrapolateLeft:'clamp' as const,extrapolateRight:'clamp' as const};
const pop=(f:number,fps:number,stiffness=260)=>spring({frame:f,fps,config:{damping:14,stiffness,mass:0.55}});
// ── EP3 v3 · 浮窗：右侧非全屏 inset（科普视觉进窗，医生主体不动）──
const WIN={right:20,top:470,width:380,height:500};
const FloatFrame:React.FC<{e:any;children:React.ReactNode;header?:string}>=({e,children,header})=>{
 const f=useCurrentFrame();const dur=e.end-e.start;
 const ap=pop(f,24);const out=interpolate(f,[dur-4,dur],[1,0],clamp);
 return (
  <div style={{position:'absolute',...WIN,opacity:out,transform:`scale(${interpolate(ap,[0,1],[0.92,1])}) rotate(0.6deg)`,
   border:'2px solid rgba(120,255,190,0.55)',borderRadius:14,background:'#04090 6'.replace(' ',''),overflow:'hidden',
   boxShadow:'0 18px 44px rgba(0,0,0,0.65), 0 0 24px rgba(120,255,190,0.12)'}}>
   {children}
   {header&&<div style={{position:'absolute',top:10,left:14,right:14,display:'flex',justifyContent:'space-between',
     color:'#7CFFBE',fontSize:17,letterSpacing:2,opacity:0.9,fontFamily:'monospace'}}><span>{header}</span><span>●</span></div>}
   {/* 四角括号 */}
   {[{t:6,l:6,bt:0,bl:0},{t:6,r:6,bt:0,br:0},{b:6,l:6,bb:0,bl:0},{b:6,r:6,bb:0,br:0}].map((c,i)=>{
    const st:any={position:'absolute',width:26,height:26,borderColor:'#7CFFBE',opacity:0.85};
    if('t' in c)st.top=c.t;else st.bottom=c.b;
    if('l' in c)st.left=c.l;else st.right=c.r;
    if(c.bt)st.borderTop='3px solid #7CFFBE';
    if(c.bb)st.borderBottom='3px solid #7CFFBE';
    if(c.bl)st.borderLeft='3px solid #7CFFBE';
    if(c.br)st.borderRight='3px solid #7CFFBE';
    return <div key={i} style={st}/>;
   })}
  </div>
 );
};
// ── 浮窗扫描屏：X光/CT 风格剖面（扫描线自上而下揭示，白膜标注）──
export const FloatScan:React.FC<{e:any}>=({e})=>{
 const f=useCurrentFrame();
 const W=WIN.width,H=WIN.height;
 const sweepEnd=62;
 const sy=interpolate(f,[0,sweepEnd],[-40,H+30],clamp);
 const done=interpolate(f,[sweepEnd,sweepEnd+10],[0,1],clamp);
 const cx=W/2;
 const pillar=(x:number)=>(
  <g>
   <ellipse cx={x} cy={300} rx={118} ry={172} fill="url(#cav)"/>
   <g opacity={0.5}>{Array.from({length:60}).map((_p,i)=>{
    const a=i*2.399,rr=10+(i*37)%150;
    return <circle key={i} cx={x+Math.cos(a)*rr*0.72} cy={300+Math.sin(a)*rr*0.94} r={1.6+((i*13)%3)} fill="#3B0E08" opacity={0.55}/>})}
   </g>
   <ellipse cx={x} cy={300} rx={118} ry={172} fill="none" stroke="#E8B7A0" strokeWidth={2} opacity={0.7}/>
  </g>
 );
 return (
  <FloatFrame e={e} header="海绵体 · 截面扫描">
   <svg width={W} height={H} style={{position:'absolute',inset:0}}>
    <defs>
     <radialGradient id="cav" cx="50%" cy="42%" r="75%">
      <stop offset="0%" stopColor="#E07A58"/><stop offset="70%" stopColor="#C2543A"/><stop offset="100%" stopColor="#8E3524"/>
     </radialGradient>
     <linearGradient id="sweepbar" x1="0" y1="0" x2="0" y2="1">
      <stop offset="0%" stopColor="rgba(124,255,190,0)"/><stop offset="80%" stopColor="rgba(124,255,190,0.28)"/><stop offset="100%" stopColor="#7CFFBE"/>
     </linearGradient>
     <clipPath id="reveal"><rect x={0} y={0} width={W} height={Math.max(0,sy)}/></clipPath>
    </defs>
    {/* 网格 */}
    {Array.from({length:9}).map((_p,i)=><line key={'h'+i} x1={0} y1={i*64+32} x2={W} y2={i*64+32} stroke="#7CFFBE" opacity={0.07}/>)}
    {Array.from({length:6}).map((_p,i)=><line key={'v'+i} x1={i*72+40} y1={0} x2={i*72+40} y2={H} stroke="#7CFFBE" opacity={0.07}/>)}
    {/* 低亮底稿（未扫到） */}
    <g opacity={0.38}>
     <path d="M 92 150 C 92 96, 308 96, 308 150 L 322 470 C 322 540, 78 540, 78 470 Z" fill="none" stroke="#E8D9B8" strokeWidth={5} opacity={0.8}/>
     {pillar(cx-118)}{pillar(cx+118)}
     <rect x={cx-14} y={118} width={28} height={330} rx={12} fill="#EFE3C2"/>
     <circle cx={cx} cy={478} r={62} fill="url(#cav)" stroke="#E8B7A0" strokeWidth={2}/>
    </g>
    {/* 扫描揭示层 */}
    <g clipPath="url(#reveal)">
     <path d="M 92 150 C 92 96, 308 96, 308 150 L 322 470 C 322 540, 78 540, 78 470 Z" fill="rgba(124,255,190,0.10)" stroke="#F2E4C0" strokeWidth={6}/>
     {pillar(cx-118)}{pillar(cx+118)}
     <rect x={cx-16} y={112} width={32} height={340} rx={14} fill="#F5EAD0" stroke="#FFF7DE" strokeWidth={2}/>
     <circle cx={cx} cy={478} r={62} fill="url(#cav)" stroke="#F2E4C0" strokeWidth={3}/>
     <circle cx={cx} cy={478} r={62} fill="none" stroke="#7CFFBE" strokeWidth={1.5} opacity={0.6}/>
    </g>
    {/* 扫描线 */}
    {f<=sweepEnd+6&&<g>
     <rect x={0} y={sy-46} width={W} height={46} fill="url(#sweepbar)"/>
     <line x1={0} y1={sy} x2={W} y2={sy} stroke="#7CFFBE" strokeWidth={2.5} opacity={0.95}/>
    </g>}
    {/* 白膜标注（扫完后） */}
    <g opacity={done} transform={`translate(0,${(1-done)*-14})`}>
     <line x1={cx+16} y1={238} x2={W-78} y2={208} stroke="#7CFFBE" strokeWidth={1.5}/>
     <circle cx={cx+16} cy={238} r={3.5} fill="#7CFFBE"/>
     <rect x={W-166} y={186} width={92} height={40} rx={6} fill="rgba(4,9,6,0.85)" stroke="#7CFFBE" strokeWidth={1.5}/>
     <text x={W-120} y={213} textAnchor="middle" fill="#7CFFBE" fontSize={22} fontWeight={700} letterSpacing={4}>白 膜</text>
    </g>
   </svg>
  </FloatFrame>
 );
};
// ── 浮窗海绵：BR4 实物视频 + 湿=硬/干=软 标签 + 灰化 ──
export const FloatSponge:React.FC<{e:any}>=({e})=>{
 const f=useCurrentFrame();const dur=e.end-e.start;
 const desat=e.grayAt==null?1:interpolate(f,[e.grayAt,e.grayAt+14],[1,0.12],clamp);
 const labels:{at:number;text:string}[]=e.labels??[];
 return (
  <FloatFrame e={e} header="海绵 · 实测">
   <OffthreadVideo src={staticFile('j0413/BR4.mp4')} startFrom={0} muted
    style={{position:'absolute',inset:0,width:'100%',height:'100%',objectFit:'cover',
     filter:`saturate(${desat}) brightness(${e.grayAt==null?1:interpolate(f,[e.grayAt,e.grayAt+14],[1,0.86],clamp)})`}}/>
   {labels.map((lb,i)=>{
    if(f<lb.at)return null;
    const lp=pop(f-lb.at,24,320);
    return <div key={i} style={{position:'absolute',left:0,right:0,bottom:54,textAlign:'center',
     opacity:interpolate(lp,[0,1],[0,1],clamp)}}>
     <span style={{display:'inline-block',transform:`scale(${interpolate(lp,[0,1],[0.7,1])})`,
      background:'rgba(4,9,6,0.85)',color:'#F6EEDF',border:`2px solid ${i===0?C.green:C.yellow}`,
      fontSize:34,fontWeight:900,letterSpacing:4,padding:'7px 26px',borderRadius:10}}>{lb.text}</span>
    </div>;
   })}
  </FloatFrame>
 );
};
// ── 全屏文书盖版：KIE 干净字退休申请书（B 段「退休申请书→末」）──
export const FormInsert:React.FC<{e:any}>=({e})=>{
 const f=useCurrentFrame();const dur=e.end-e.start;
 const inF=interpolate(f,[0,10],[0,1],clamp);
 const out=interpolate(f,[dur-5,dur],[1,0],clamp);
 const zoom=interpolate(f,[0,dur],[1.0,1.07],clamp);
 return (
  <AbsoluteFill style={{opacity:Math.min(inF,out),background:'#0B0906'}}>
   <div style={{position:'absolute',inset:0,transform:`scale(${zoom}) rotate(0.4deg)`,transformOrigin:'50% 42%'}}>
    <img src={staticFile('j0413/br_form.png')} style={{width:'100%',height:'100%',objectFit:'cover'}}/>
   </div>
   <AbsoluteFill style={{background:'radial-gradient(ellipse at 50% 45%, rgba(0,0,0,0) 55%, rgba(0,0,0,0.55) 100%)'}}/>
  </AbsoluteFill>
 );
};
