// J048 CH8 屏（v4 竖屏重构）：broll v2（词触发标题+底部图注条，shot-012「Trevian」标签语法）
//：broll 入场**硬切**——不加渐入、不加横线扫描（原 inO 8 帧淡入 + 金色扫描线已删）
import React from 'react';
import {AbsoluteFill, OffthreadVideo, interpolate, spring, staticFile, useCurrentFrame} from 'vk-fx';
import {clamp} from './ui';

export const Broll48:React.FC<{e:any}>=({e})=>{
 const f=useCurrentFrame();const dur=e.end-e.start;
 const out=interpolate(f,[dur-4,dur],[1,0],clamp);
 const p=spring({frame:Math.max(0,f-(e.titleAt??0)),fps:24,config:{damping:13,stiffness:240,mass:0.6}});
 return (
  <AbsoluteFill style={{background:'#0B0907'}}>
   {/* src 口径（去硬编码）：事件填什么就查什么 —— src = 相对 public/ 的
       素材键（VKFX_STATIC 同名键；生成镜头由 compile 派生 '<job>/<shot>.mp4'）。
       旧版这里硬编码拼 'j048/' 前缀，J210 原生 take 键查不到 → <video> 404 →
       __vkfxPending 卡死；现改为数据填完整键，组件零转换。 */}
   <OffthreadVideo src={staticFile(e.src)} startFrom={e.offset??0} muted
    playbackRate={e.rate??1}
    style={{width:'100%',height:'100%',objectFit:'cover'}}/>
   {/* A12：整体轻压暗 + 上/下渐变加强（顶部标题区 / 底部字幕区，中段保视频通透）
：仅当本 broll 带 title/note 标签时才压暗（J048/J061 标签语法需要）；
       裸插片窗（data={'shot'} 无标签，如 J232）= 干净全幅画面，不加黑幕 */}
   {(e.title||e.note)&&(
   <>
   <AbsoluteFill style={{background:'rgba(4,5,9,0.16)'}}/>
   <AbsoluteFill style={{background:'linear-gradient(180deg,rgba(8,6,4,0.78),transparent 42%,transparent 60%,rgba(8,6,4,0.78))'}}/>
   </>
   )}
   {e.title&&(
    <div style={{position:'absolute',top:170,left:0,right:0,textAlign:'center',opacity:out}}>
     {/* A12：平涂黄块贴纸 → 暗底金框金字（与章卡 tag/底部图注条同一套 Metal 语言） */}
     <div style={{display:'inline-block',transform:`translateY(${(1-p)*-30}px) scale(${0.92+0.08*p})`,
      background:'rgba(8,10,16,0.84)',border:'1.5px solid rgba(229,181,75,0.65)',borderRadius:10,
      padding:'10px 28px',boxShadow:'0 0 26px rgba(229,181,75,0.25), 0 8px 22px rgba(0,0,0,0.5)'}}>
      <span style={{fontSize:42,fontWeight:900,letterSpacing:5,color:'#FFD24D',
       textShadow:'0 2px 5px rgba(0,0,0,0.55), 0 0 18px rgba(229,181,75,0.35)'}}>{e.title}</span>
     </div>
     {e.sub&&<div style={{marginTop:12,fontSize:16,letterSpacing:4,color:'#C7D2E4',fontWeight:700,
      opacity:interpolate(f,[(e.titleAt??0)+8,(e.titleAt??0)+16],[0,1],clamp)}}>{e.sub}</div>}
    </div>
   )}
   {/* 底部图注条（shot-012 名词标签语法：黑底白字圆角，淡入+左滑；A12：底边 1108→1064，让开字幕区 y1090-1163 且 ≤1072 红线） */}
   {e.note&&f>=(e.noteAt??e.start+12)&&(
    <div style={{position:'absolute',left:48,bottom:280,
     opacity:interpolate(f,[e.noteAt??e.start+12,(e.noteAt??e.start+12)+8],[0,1],clamp),
     transform:`translateX(${interpolate(f,[e.noteAt??e.start+12,(e.noteAt??e.start+12)+8],[12,0],clamp)}px)`}}>
     <div style={{background:'rgba(6,8,14,0.92)',border:'1.5px solid rgba(229,181,75,0.6)',borderRadius:10,
      padding:'10px 20px',fontSize:20,fontWeight:800,letterSpacing:3,color:'#fff',
      boxShadow:'0 8px 20px rgba(0,0,0,0.45)'}}>{e.note}</div>
    </div>
   )}
  </AbsoluteFill>
 );
};
