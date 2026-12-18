import React from 'react';
import {Easing, interpolate, staticFile, useCurrentFrame} from 'vk-fx';
import {STYLES} from './substyles';
// J048 字幕：ASR 字级时序；高亮词＝本片信息锚点（竞品钩子/术语/数字/金句）。
type Region=[number,number,number,number];
type Caption={text:string;startMs:number;endMs:number,timestampMs:number|null,confidence:number|null;region?:Region};
// VK-CH1 单通道收敛：吸收 JS 通道 subtitle.js 的数据驱动能力（styles 表/逐行 font_size/
// bottom/margin/highlight/suppress），JS 侧文件退役 —— 一种件只留一个实现。
//  去硬编码：高亮词表不再内置（原 HL 表已迁到数据侧 manifest/timeline 的 highlight 字段）——
// highlight 必填，缺省=不高亮。lines 路径（帧号行，videokit timeline.subtitle 分块）= 原 subtitle.js 语义逐式对位。
//台词内联 【】 高亮：行带 hl（行文本字符偏移跨度）= 按跨度上高亮色，忽略旧 highlight 词表
// （compile 已把旧词表首个命中词并进 hl）；full = 整行高亮（整行高亮色，放大已折进 font_size，
// compile 按可用宽封顶 → 不出画面、nowrap 不折行）。无 hl 的行仍走旧词表口径（legacy 对齐不变）。
// chars = 行内每个字开始说出的帧，words = 词跨度：逐字点亮（karaoke）与强调弹出用。
type Line={text:string;start:number;end:number;font_size?:number;hl?:[number,number][];full?:boolean;region?:Region;chars?:number[];words?:[number,number][]};
// 样式表在 ./substyles/（一个样式一个文件，元信息见 base.ts 的 PresetMeta）。
// 字体文件由引擎统一注入，不依赖宿主系统字体。
const SUB_FONT="'VKSub','Noto Sans CJK SC',VKSans,sans-serif";
// Heavy 使用独立文件；引擎装配时验证存在，不映射到 Regular。
const SUB_FONT_HEAVY="'VKSubHeavy','VKSub','Noto Sans CJK SC',VKSans,sans-serif";
const SUB_FONT_FACE=`@font-face{font-family:'VKSub';src:url('${staticFile('fonts/VKSans')}');font-weight:400 900;font-display:block}`
  +`@font-face{font-family:'VKSubHeavy';src:url('${staticFile('fonts/SourceHanSansSC-Heavy.otf')}');font-weight:900;font-display:block}`;
// 画幅缩放（描边宽度随字号一起放大，1080×1920 才不会显得描边变细）
const vkScale=():number=>{const h=Number((window as any)?.VK_TL?.height||0);return h>0?h/1280:1;};
export const CaptionTrack:React.FC<{subs?:Caption[];lines?:Line[];bottom?:number;margin?:number;
  vkStyle?:string;highlight:string[];light?:boolean;hideIn?:[number,number][]}>=
({subs,lines,bottom=400,margin=46,vkStyle,highlight,light=false,hideIn})=>{
 const f=useCurrentFrame();if(hideIn&&hideIn.some(([a,b])=>f>=a&&f<b))return null;
 const st=STYLES[vkStyle||'']||STYLES.stroke_shadow;   // 缺省=stroke_shadow（白字细边+柔影、无底板），与 SubtitlePolicy 默认一致
 const VK_S=vkScale();
 // 两种数据形：subs（ms，J061 原版 manifest 形）/ lines（帧，videokit timeline.subtitle 分块形）
 const subFps=(s:Caption)=>s.region?Number((window as any)?.VK_TL?.fps||24):24;
 const ln=lines
  ?lines.find(x=>f>=x.start&&f<x.end)
  :(subs||[]).find(s=>f/subFps(s)*1000>=s.startMs&&f/subFps(s)*1000<s.endMs);
 if(!ln)return null;
 const text=(ln as any).text as string;
 // 渐显渐隐（pill）：确定性纯函数，按行内帧号算（lines 帧号直用；subs 由 ms 折算帧）
 const lineFps=(ln as any).region?Number((window as any)?.VK_TL?.fps||24):24;
 const lf=lines?f-(ln as any).start:Math.round(f-(ln as any).startMs/1000*lineFps);
 const len=lines?((ln as any).end-(ln as any).start):Math.round(((ln as any).endMs-(ln as any).startMs)/1000*lineFps);
 const op=st.fade>0?String(Math.min(Math.max(0,lf/st.fade),1,Math.max(0,(len-lf)/st.fade))):undefined;
 const hl=(ln as any).hl as [number,number][]|undefined;const full=!!(ln as any).full;
 const chars=(ln as any).chars as number[]|undefined;const words=(ln as any).words as [number,number][]|undefined;
 // 整行花字轻量弹出：从基准字号缓升到放大字号（HL_FULL_SCALE，compile 侧 ×1.08），
 // ~8f ease-out 无回弹——只抬高起点，落定仍是编译折进 font_size 的放大态；transform 不影响布局/nowrap。
 const HL_FULL_SCALE=1.08;
 const grow=full?interpolate(lf,[0,8],[1/HL_FULL_SCALE,1],{easing:Easing.out(Easing.cubic),extrapolateLeft:'clamp',extrapolateRight:'clamp'}):1;
 // 强调：预设决定放大倍率与是否弹出；逐字点亮由预设决定
 const POP=st.pop||1;const kara=!!st.karaoke;
 const isHl=(i:number)=>!!hl&&hl.some(([a,b])=>i>=a&&i<b);
 const spanStart=(i:number)=>{const sp=hl?.find(([a,b])=>i>=a&&i<b);return sp&&chars?chars[sp[0]]:(ln as any).start;};
 const bounce=(f0:number)=>(!st.bounce||f<f0)?1:interpolate(f-f0,[0,3,7],[0.75,1.12,1],{easing:Easing.out(Easing.cubic),extrapolateLeft:'clamp',extrapolateRight:'clamp'});
 // 逐字点亮：在读的词 = 起始帧 ≤ 当前帧的最后一个词
 let nowW=-1;
 if(kara&&chars&&words&&words.length){words.forEach(([a],k)=>{if(chars[a]!==undefined&&chars[a]<=f)nowW=k;});}
 const stateOf=(i:number):'read'|'now'|'unread'|null=>{
  if(!(kara&&chars&&words&&words.length))return null;
  const k=words.findIndex(([a,b])=>i>=a&&i<b);
  if(k<0){const prev=words.filter(([,b])=>b<=i).length-1;return prev<=nowW-1?'read':'unread';}
  return k<nowW?'read':k===nowW?'now':'unread';
 };
 let body:React.ReactNode;
 if(full){
  body=<span style={{color:st.hl()}}>{text}</span>;
 }else if((hl&&hl.length)||(kara&&chars&&words)){
  // 按「是否强调 + 点亮状态」把行切成连续段
  const runs:{a:number;b:number;h:boolean;s:string|null}[]=[];
  for(let i=0;i<text.length;i++){const h=isHl(i),k=stateOf(i);const r=runs[runs.length-1];
   if(r&&r.h===h&&r.s===k)r.b=i+1;else runs.push({a:i,b:i+1,h,s:k});}
  body=runs.map((r,i)=>{
   const t=text.slice(r.a,r.b);
   const kc=r.s==='read'?st.kRead:r.s==='now'?st.kNow:r.s==='unread'?st.kUnread:undefined;
   if(!r.h){
    const nowScale=r.s==='now'?1.06:1;
    return <span key={i} style={{color:kc,display:'inline-block',transform:nowScale!==1?`scale(${nowScale})`:undefined,transformOrigin:'50% 70%'}}>{t}</span>;
   }
   const sc=bounce(spanStart(r.a));
   const box:React.CSSProperties={display:'inline-block',fontSize:POP!==1?`${POP}em`:undefined,lineHeight:1,verticalAlign:POP!==1?'-0.04em':undefined,transform:sc!==1?`scale(${sc})`:undefined,transformOrigin:'50% 70%'};
   if(st.eGrad&&r.s!=='unread')return <span key={i} style={box}><GradText t={t} grad={st.eGrad} strokes={st.eStrokes||[]} k={VK_S}/></span>;
   return <span key={i} style={{...box,color:r.s==='unread'?st.kUnread:st.hl()}}>{t}</span>;
  });
 }else{
  const word=(highlight||[]).find(w=>text.includes(w));const parts=word?text.split(word):[text];
  body=parts.map((p,i)=><React.Fragment key={i}>{p}{i<parts.length-1&&<span style={{color:st.hl()}}>{word}</span>}</React.Fragment>);
 }
 // 弹出大字：本行第一处强调，说到时弹出并停到行尾
 let burstEl:React.ReactNode=null;
 if(st.burst&&st.eGrad&&hl&&hl.length&&!full){
  const [a,b]=hl[0];const f0=chars&&chars[a]!==undefined?chars[a]:(ln as any).start;
  if(f>=f0){
   const k=interpolate(f-f0,[0,4,8],[0.4,1.12,1],{easing:Easing.out(Easing.cubic),extrapolateLeft:'clamp',extrapolateRight:'clamp'});
   const fs=((ln as any).font_size??42)*st.burst;
   burstEl=<div style={{position:'absolute',left:0,right:0,bottom:'100%',marginBottom:6*VK_S,display:'flex',justifyContent:'center',pointerEvents:'none'}}>
    <div style={{fontFamily:SUB_FONT_HEAVY,fontWeight:900,fontSize:fs,lineHeight:1.15,whiteSpace:'nowrap',transform:`rotate(-6deg) scale(${k})`,transformOrigin:'50% 80%',filter:'drop-shadow(0 4px 3px rgba(0,0,0,.45))'}}>
     <GradText t={text.slice(a,b)} grad={st.eGrad} strokes={(st.eStrokes||[]).map(([c,w])=>[c,w*1.5] as [string,number])} k={VK_S}/></div></div>;
  }
 }
 const region=(ln as any).region as Region|undefined;
 const placement:React.CSSProperties=region
  ?{left:`${region[0]*100}%`,width:`${(region[2]-region[0])*100}%`,top:`${(region[1]+region[3])*50}%`,transform:'translateY(-50%)'}
  :{left:margin,right:margin,bottom};
 // 预设可指定包内字形文件（fonts/<文件名>）；未指定走字幕默认 Heavy
 const presetFace=st.fontFile?`@font-face{font-family:'VKSubPreset';src:url('${staticFile(`fonts/${st.fontFile}`)}');font-weight:100 900;font-display:block}`:'';
 const fontFamily=st.fontFile?`'VKSubPreset',${SUB_FONT_HEAVY}`:(st.heavy?SUB_FONT_HEAVY:SUB_FONT);
 const GB=st.glowBlur??9;
 const glowLayers=!light&&st.glowGrad?[[GB*1.15,0.95],[GB*0.55,0.75],[Math.max(1.2,GB*0.26),1],[Math.max(0.6,GB*0.1),1]].map(([bl,op],i)=>
  <span key={`g${i}`} aria-hidden style={{position:'absolute',left:0,top:0,whiteSpace:'nowrap',color:'transparent',
   backgroundImage:st.glowGrad,WebkitBackgroundClip:'text',backgroundClip:'text',
   WebkitTextStroke:'0px transparent',textShadow:'none',filter:`blur(${(bl*VK_S).toFixed(1)}px)`,opacity:op}}>{text}</span>):null;
 return <div data-vk-subtitle-region={region?'original':undefined} style={{position:'absolute',...placement,display:'flex',justifyContent:(st.align||'center') as any,opacity:op??1}}>
  <style>{SUB_FONT_FACE}{presetFace}</style>
  <div style={{fontFamily,fontSize:(ln as any).font_size??Math.min(42,Math.floor(600/text.length)),lineHeight:1.4,whiteSpace:'nowrap',fontWeight:st.weight??(st.heavy?900:700),letterSpacing:st.ls,transform:`scale(${grow})`,color:light?'#fff':st.color,
   WebkitTextStroke:light||!st.sw?'0px transparent':`${(st.sw*VK_S).toFixed(1)}px ${st.stroke}`,paintOrder:'stroke fill',
   textShadow:light?'none':(st.shadow==='none'?undefined:st.shadow),
   filter:light?undefined:st.glow,background:light?'#1A130D':st.bg,
   padding:region?'0':st.padding,borderRadius:st.radius,boxShadow:st.shadow==='none'?'none':undefined}}>
   {glowLayers?<span style={{position:'relative',display:'inline-block'}}>{glowLayers}<span style={{position:'relative'}}>{body}</span></span>:body}</div>
  {burstEl}
 </div>;
};
// 渐变字：底下逐层画描边（外层宽→内层窄），最上层只画渐变填充（background-clip:text），描边不吃进字形。
const GradText:React.FC<{t:string;grad:string;strokes:[string,number][];k:number}>=({t,grad,strokes,k})=>
 <span style={{position:'relative',display:'inline-block'}}>
  {strokes.map(([c,w],j)=><span key={j} aria-hidden style={{position:j===0?'relative':'absolute',left:0,top:0,color:c,WebkitTextStroke:`${(w*2*k).toFixed(1)}px ${c}`,textShadow:j===0?undefined:'none'}}>{t}</span>)}
  <span style={{position:strokes.length?'absolute':'relative',left:0,top:0,backgroundImage:grad,WebkitBackgroundClip:'text',backgroundClip:'text',color:'transparent',WebkitTextStroke:'0px transparent',textShadow:'none'}}>{t}</span>
 </span>;
