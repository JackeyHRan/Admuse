// J048 CH7 屏（v5 竖屏原生重设计 2026-09-13；v7.5 A9 2026-09-13 美观度回炉：AB 表头双行中文标注+Advv 重点列强调；三启示收尾屏降密度）：A/B 双行数据屏（Table 6 原生表格）/ 三启示（竖 3 卡 640 宽）
import React from 'react';
import {AbsoluteFill, interpolate, spring, staticFile, useCurrentFrame} from 'vk-fx';
import {clamp, Metal, Blurred, Ico} from './ui';
import type {IK} from './ui';

// ── 双行 A-B 数据屏（v5：论文 Table 6 拆数原生渲染；表格 660 宽 left 54；y 250~390 标题区 / 384~702 表格 / 720~1000 结论+徽章）──
export const ABTable:React.FC<{e:any}>=({e})=>{
 const f=useCurrentFrame();const dur=e.end-e.start;
 const r1=e.row1??40;const r2=e.row2??180;const adv=e.advv??216;
 const out=interpolate(f,[dur-5,dur],[1,0],clamp);
 // J061 v6：骨架先行（用户反馈“空的时间太长/空镜没有内容”）：阶段名+行标签随屏骨架淡入即可见，
 // 三格数字各自在 r1/r2 弹出；解释公式（Advv=转化×出价）由 advv 参数提前到首个“广告主价值”说出点
 const rows:{name:string;tag:string;vals:string[];at:number}[]=(e.tableRows as any[]??[]).map((r,i)=>
  ({name:r?.name??'',tag:r?.tag??'',vals:r?.vals??[],at:i===0?r1:r2}));
 const rowIn=(at:number)=>interpolate(f,[at,at+12],[0,1],clamp);
 const rowTy=(at:number)=>interpolate(f,[at,at+12],[14,0],clamp);
 // 列比例：表头与数字行共用 [0.7,1,1,1]（44px 数字实测 ~160px/格，数字列 167px 装得下）
 const FL:[number,number,number,number]=[0.7,1,1,1];
 // A9：表头 [主标, 中文标注(col1 无), 是否重点列]；Advv=重点列（金标注+列带+大号数字）——数据驱动
 const HEAD:{k:string;zh?:string;focus:boolean}[]=(e.thead as any[]??[]).map((h,j)=>
  ({k:h?.k??'',zh:h?.zh,focus:!!h?.focus}));
 const colBd=(focus:boolean)=>focus?'rgba(229,181,75,0.09)':'transparent';
 return (
  <AbsoluteFill style={{opacity:Math.min(interpolate(f,[0,10],[0,1],clamp),out)}}>
   <Blurred src={e.bg} dim={0.68}/>
   <div style={{position:'absolute',top:262,left:0,right:0,textAlign:'center'}}>
    <Metal t={e.title} size={56} ls={6}/>
    <div style={{fontSize:13,letterSpacing:5,color:'#C7D2E4',fontWeight:700,marginTop:8}}>{e.eyebrow}</div>
   </div>
   {/* 原生表格：y 384 表头(56h, 金线 2px) / y 452 行一(118h) / y 580 行二(118h, 行下 1px 钢线)
        行内两行式：line1 阶段名 24px+行标签 18px / line2 三格 44px 数字（与表头同列对齐） */}
   <div style={{position:'absolute',left:54,top:384,width:660,opacity:interpolate(f,[4,12],[0,1],clamp)}}>
    <div style={{height:56,display:'flex',alignItems:'center',padding:'0 12px',boxSizing:'border-box',gap:6,
     borderBottom:'2px solid rgba(229,181,75,0.65)'}}>
     {HEAD.map((h,j)=>(
      <div key={h.k||j} style={{flex:FL[j],textAlign:j===0?'left':'center',
       background:colBd(h.focus),borderRadius:10}}>
       <div style={{fontSize:21,fontWeight:800,letterSpacing:1,lineHeight:1.2,color:h.focus?'#E5B54B':'#C7D2E4'}}>{h.k}{j>0?' ↑':''}</div>
       {h.zh?<div style={{fontSize:18,fontWeight:700,letterSpacing:2,lineHeight:1.25,color:'#7484A0',marginTop:1}}>{h.zh}</div>:null}
      </div>
     ))}
    </div>
    {rows.map(({name,tag,vals,at},i)=>{
     const gold=i===0;
     return (
      <div key={i} style={{height:118,display:'flex',flexDirection:'column',padding:'16px 12px 0',boxSizing:'border-box',
       borderBottom:'1px solid rgba(143,163,200,0.22)',
       background:gold?'rgba(229,181,75,0.06)':'none'}}>
       <div style={{display:'flex',justifyContent:'space-between',alignItems:'baseline'}}>
        <div style={{fontSize:24,fontWeight:900,letterSpacing:1,lineHeight:1,whiteSpace:'nowrap',
         color:gold?'#F3D789':'#C4CFE2'}}>{name}</div>
        <div style={{fontSize:18,fontWeight:700,letterSpacing:1,lineHeight:1,color:'#8FA3C8'}}>{tag}</div>
       </div>
       <div style={{display:'flex',gap:6,marginTop:16,opacity:rowIn(at),transform:`translateY(${rowTy(at)}px)`}}>
        <div style={{flex:FL[0]}}/>
        {vals.map((v,j)=>{
         const focus=j===2;
         //修：去硬编码后 vals 可为任意词——CJK 4 字词在 52px 金聚焦列必折行（固定栏目→固定栏/目， 演示数据实锤）。
         // 字宽单元（CJK=1em、ASCII≈0.6em）超列容量（660/3.7≈167，留 4px 余量）时等比缩字号保单行；
         // 纯数字/短 ASCII（J061 '+9.83%'）字号不变，GT 像素不变。
         const sv=String(v??'');
         const cjkN=[...sv].filter(c=>c.charCodeAt(0)>0x2e7f).length;
         const units=cjkN+([...sv].length-cjkN)*0.6;
         const base=focus?52:44;
         const fs=cjkN?Math.max(26,Math.min(base,Math.floor(163/units))):base;
         return (
          <div key={j} style={{flex:FL[j+1],textAlign:'center',whiteSpace:'nowrap',
           fontSize:fs,fontWeight:900,letterSpacing:focus?-4:-3,lineHeight:1,
           color:focus?'#F3D789':(gold?'#F3D789':'#93A5C4'),
           background:colBd(focus),borderRadius:10,padding:'2px 0',boxSizing:'border-box',
           textShadow:focus?'0 2px 8px rgba(0,0,0,0.5), 0 0 22px rgba(229,181,75,0.5)':'0 2px 8px rgba(0,0,0,0.5)'}}>{v}</div>
         );
        })}
       </div>
      </div>
     );
    })}
   </div>
   <div style={{position:'absolute',top:760,left:0,right:0,textAlign:'center',
    opacity:interpolate(f,[r2+10,r2+20],[0,1],clamp)}}>
    <span style={{fontSize:20,letterSpacing:2,color:'#C7D2E4',fontWeight:700}}>{e.foot}</span>
   </div>
   <div style={{position:'absolute',top:850,left:0,right:0,textAlign:'center',
    opacity:interpolate(f,[adv,adv+10],[0,1],clamp),transform:`translateY(${interpolate(f,[adv,adv+10],[-18,0],clamp)}px)`}}>
    <div style={{display:'inline-flex',alignItems:'center',gap:14,border:'2px solid rgba(158,174,204,0.5)',borderRadius:14,
     padding:'16px 30px',background:'rgba(8,10,18,0.85)',boxSizing:'border-box'}}>
     <Ico k="coin" s={26} st="#FFD24D"/>
     <span style={{fontSize:22,letterSpacing:2,color:'#8FA3C8',fontWeight:700}}>{e.formulaK}</span>
     <span style={{fontSize:28,fontWeight:900,letterSpacing:3,color:'#F0E9D8'}}>{e.formulaExpr}</span>
     <span style={{fontSize:18,letterSpacing:1,color:'#8FA3C8'}}>{e.formulaNote}</span>
    </div>
   </div>
  </AbsoluteFill>
 );
};
// ── 三启示 v3（v5：卡 640×190 居中 / 标题 Metal 40 / 副行 21 / 脊线 x56 圆点 x47；y0 400，屏标题区 250~390 让给大标题）──
export const Takeaways3:React.FC<{e:any}>=({e})=>{
 const f=useCurrentFrame();const dur=e.end-e.start;
 const cards:{n:string;ik:IK;t:string;ds:string[];at:number}[]=(e.cards as any[]??[]).map((c,i)=>
  ({n:c?.n??String(i+1).padStart(2,'0'),ik:(c?.ik??'star') as IK,t:c?.t??'',ds:c?.ds??[],at:[e.c1??12,e.c2??40,e.c3??64][i]}));
 const out=interpolate(f,[dur-5,dur],[1,0],clamp);
 const y0=400,sh=190,gapA=26;
 return (
  <AbsoluteFill style={{opacity:Math.min(interpolate(f,[0,10],[0,1],clamp),out)}}>
   <Blurred src={e.bg} dim={0.62}/>
   <div style={{position:'absolute',top:262,left:0,right:0,textAlign:'center'}}>
    <Metal t={e.title} size={64} ls={10}/>
    <div style={{fontSize:13,letterSpacing:6,color:'#C7D2E4',fontWeight:700,marginTop:8}}>{e.eyebrow}</div>
   </div>
   {/* 脊线（x56 与圆点 x47 对齐） */}
   <div style={{position:'absolute',left:56,top:y0+8,width:3,height:sh*3+gapA*2-16,
    background:'repeating-linear-gradient(180deg,rgba(229,181,75,0.4) 0 8px,transparent 8px 16px)'}}/>
   {cards.map(({n,ik,t,ds,at},i)=>{
    const on=f>=at;const sp=spring({frame:f-at,fps:24,config:{damping:17,stiffness:250,mass:0.55}});
    const y=y0+i*(sh+gapA);
    return (
     <React.Fragment key={i}>
      <div style={{position:'absolute',left:47,top:y+sh/2-7,width:21,height:21,borderRadius:'50%',
       background:on?'#FFD24D':'rgba(158,174,204,0.45)',transform:`scale(${on?interpolate(sp,[0,1],[1.5,1],clamp):1})`,
       boxShadow:on?'0 0 16px rgba(255,210,77,0.8)':'none'}}/>
      {/* A9：收尾屏降密度——激活卡 3px→2px 金边、辉光减半；图标/序号缩小；副行拆两级（数据行亮、评注行暗） */}
      <div style={{position:'absolute',left:64,top:y,width:640,height:sh,
       border:`${on?'2px solid #E5B54B':'2px dashed rgba(158,174,204,0.3)'}`,borderRadius:14,
       background:'linear-gradient(163deg,rgba(18,24,38,0.95) 0%,rgba(10,14,23,0.95) 100%)',boxSizing:'border-box',
       boxShadow:on?'0 0 20px rgba(229,181,75,0.16), 0 14px 30px rgba(0,0,0,0.5)':'0 10px 24px rgba(0,0,0,0.5)',
       opacity:on?interpolate(sp,[0,1],[0,1],clamp):0,
       transform:`translateX(${on?interpolate(sp,[0,1],[30,0],clamp):30}px)`}}>
       <div style={{display:'flex',alignItems:'center',gap:20,height:'100%',padding:'0 26px',boxSizing:'border-box'}}>
        <div style={{display:'flex',alignItems:'center',gap:14,flexShrink:0}}>
         <div style={{width:58,height:58,borderRadius:12,background:'rgba(229,181,75,0.10)',border:'2px solid rgba(229,181,75,0.55)',
          display:'flex',alignItems:'center',justifyContent:'center'}}><Ico k={ik} s={32} st="#FFD24D"/></div>
         <span style={{fontSize:44,fontWeight:900,color:'#E5B54B',letterSpacing:1}}>{n}</span>
        </div>
        <div style={{flex:1}}>
         <Metal t={t} size={40} ls={3} gold={on}/>
         {on&&ds.map((l,j)=>(
          <div key={j} style={{fontSize:20,letterSpacing:1,lineHeight:1.65,marginTop:4,
           fontWeight:j===0?800:700,color:j===0?'#C7D2E4':'#8FA3C8',
           opacity:interpolate(f,[at+8+j*8,at+15+j*8],[0,1],clamp)}}>{l}</div>
         ))}
        </div>
       </div>
      </div>
     </React.Fragment>
    );
   })}
  </AbsoluteFill>
 );
};
