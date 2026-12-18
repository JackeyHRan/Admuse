import React from 'react';
import {useCurrentFrame} from 'vk-fx';
import {J0411C as C} from './J0411Extras';
// 结构兼容逐字字幕轨；时序全部来自 Qwen ASR 字级对齐（逐字回写 ASR 误转写后）。
type Caption={text:string;startMs:number;endMs:number;timestampMs:number|null;confidence:number|null};
// 高亮词＝本片信息锚点：概念词、算账词、结论词。广告原话不进高亮（避免像在替广告喊话）。
const HL=['阳痿','退休申请书','工龄','年假','鉴定','过劳','废车场','海绵体','海绵','白膜','干放','交接','闹钟','弹匣','上诉','歇了','泌尿科','家丑','三讲','罢工','本讲结束','坐堂'];
export const CaptionTrack:React.FC<{subs:Caption[];light:boolean;hideIn?:[number,number][]}>=({subs,light,hideIn})=>{
 const f=useCurrentFrame();if(hideIn&&hideIn.some(([a,b])=>f>=a&&f<b))return null;const s=subs.find(s=>f/24*1000>=s.startMs&&f/24*1000<s.endMs);if(!s)return null;
 const word=HL.find(w=>s.text.includes(w));const parts=word?s.text.split(word):[s.text];
 return <div style={{position:'absolute',left:44,right:44,bottom:181,display:'flex',justifyContent:'center'}}>
  <div style={{fontSize:46,lineHeight:1.4,whiteSpace:'nowrap',fontWeight:700,color:'#fff',
   WebkitTextStroke:light?'0px transparent':'2px #14100B',paintOrder:'stroke fill',
   textShadow:light?'none':'0 3px 6px #0009',background:light?'#1A130D':'rgba(16,12,9,.36)',
   padding:'8px 20px',borderRadius:5}}>
   {parts.map((p,i)=><React.Fragment key={i}>{p}{i<parts.length-1&&<span style={{color:C.yellow}}>{word}</span>}</React.Fragment>)}
  </div></div>;
};
