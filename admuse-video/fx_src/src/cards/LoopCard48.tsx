// LoopCard48 —— 闭环环图卡资产 = LoopDiagram48 + FrozenBadge（原 J061FullEdit renderEv loop 分支的组合，
//抽出成单一组件，供 J061FullEdit 与 videokit tsx 通道共用，行为逐式一致）。
import React from 'react';
import {interpolate, useCurrentFrame} from 'vk-fx';
import {LoopDiagram48} from '../j048/InfoScreens48';

export const FrozenBadge48:React.FC<{e:any}>=({e})=>{
 const f=useCurrentFrame();
 const at=e.frozenAt??Infinity;
 if(f<at-8)return null;
 const p=interpolate(f,[at-8,at],[0,1],{extrapolateLeft:'clamp',extrapolateRight:'clamp'});
 return <div style={{position:'absolute',left:0,right:0,top:930,textAlign:'center',opacity:p,transform:`scale(${interpolate(p,[0,1],[0.85,1],{extrapolateRight:'clamp'})})`}}>
  <div style={{display:'inline-block',border:'2px solid #7FD8A0',borderRadius:10,padding:'10px 22px',background:'rgba(8,18,12,0.88)',
   boxShadow:'0 0 24px rgba(127,216,160,0.35)'}}>
   <span style={{fontSize:24,fontWeight:900,letterSpacing:4,color:'#7FD8A0'}}>{e.badge}</span>
  </div>
 </div>;
};

export const LoopCard48:React.FC<{e:any}>=({e})=>(
 <>
  <LoopDiagram48 e={e}/>
  <FrozenBadge48 e={e}/>
 </>
);
