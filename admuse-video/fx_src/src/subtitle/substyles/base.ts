// 字幕样式的公共基座：类型、调色板、派生基样式。
// 样式文件只从这里取公共件；本文件不引用任何样式文件（防循环 import）。
import {J0411C as C} from '../../j0411/J0411Extras';

// sw = 描边宽度（px，按 720×1280 画幅口径；渲染时按画面高 ÷ 1280 缩放，1080×1920 → ×1.5）
// pop：强调字放大倍率（与 STYLES 表 params 一致，字号已按放大后宽度封顶）；bounce：说到时弹一下；
// karaoke：逐字点亮（kRead/kNow/kUnread 只换明度）
// eGrad：强调字竖向渐变填充；eStrokes：强调字描边层（外→内，[颜色, 宽 px]），渐变与描边分层画，描边不吃字形
// burst：强调词另在字幕上方弹出一枚倾斜大字（同一 eGrad/eStrokes，字号 × burst）
// glow：整体外发光（CSS filter drop-shadow，叠在 textShadow 之外，做出贴字形的浓光晕）
// glowGrad/glowBlur：渐变泛光——整行字复制一层渐变填充（横向可做绿→白→绿等配色）再高斯模糊垫在字后，
//   glowBlur 是外圈模糊半径（720 设计稿 px），内圈自动取 0.22 倍做贴字形的亮边。
// fontFile：覆盖字幕默认字形，取包内 fonts/ 下的文件名（如 XiHei.otf）
export type SubStyle={eGrad?:string;eStrokes?:[string,number][];burst?:number;color:string;sw:number;stroke:string;shadow:string;glow?:string;glowGrad?:string;glowBlur?:number;fontFile?:string;bg:string;padding:string;radius:string;align?:string;hl:()=>string;fade:number;weight?:number;ls?:string;heavy?:boolean;pop?:number;bounce?:boolean;karaoke?:boolean;kRead?:string;kNow?:string;kUnread?:string};

// 样式名单、说明（family/doc/hl）、排版参数（pop/karaoke）与展示范围都在
// videokit/substyles.py 的 STYLES 表，这里只放样子本身。

// 信息流预设：取色对齐客户跑量素材（白/暖黄字黑描边、白/黄圆角底板），饱和度压一档，
// 强调只用一个邻近色，放在短视频里不跳色。
export const INK='#1B1B1B', CREAM='#FFF9EC', WARM='#FFD84A', VERM='#E8452C', AMBER='#FFC247';
// 强调渐变取自在投素材：金（亮黄→橙，黑描边）、焰（橙→朱红，白内描边 + 深外描边）
export const GOLD='linear-gradient(180deg,#FFF6A0 0%,#FFE03A 38%,#FFB21C 72%,#FF8A12 100%)';
export const FLAME='linear-gradient(180deg,#FFD25A 0%,#FF8A2A 45%,#F0381C 100%)';

// 默认字幕：白字 + 细黑描边 + 柔和投影，无底板，字重走包内思源黑体 Heavy。
// 白字压亮背景也清楚、边缘不硬；`stroke` 与 `stroke_shadow` 都用它（历史工单/模板里写的 stroke 一并换成新字形）。
export const SUB_NEW:SubStyle={color:'#FFFFFF',sw:2.2,stroke:'#000',shadow:'0 3px 8px rgba(0,0,0,.6)',bg:'transparent',padding:'8px 20px',radius:'5px',hl:()=>C.yellow,fade:0,heavy:true};
export const FEED:SubStyle={color:'#FFFFFF',sw:3.6,stroke:INK,shadow:'0 2px 0 rgba(0,0,0,.45)',bg:'transparent',padding:'8px 20px',radius:'5px',hl:()=>WARM,fade:0,heavy:true,pop:1.1,bounce:true,eGrad:GOLD,eStrokes:[[INK,2.2]]};
export const PILL:SubStyle={color:'#222222',sw:0,stroke:'transparent',shadow:'0 2px 8px rgba(0,0,0,.18)',bg:CREAM,padding:'4px 22px',radius:'14px',hl:()=>VERM,fade:3,heavy:true};
export const KARA:SubStyle={color:'#FFFFFF',sw:2,stroke:'#0F3B24',shadow:'0 0 3px rgba(32,120,70,.9), 0 0 10px rgba(80,200,140,.45), 0 2px 1px rgba(0,0,0,.35)',bg:'transparent',padding:'8px 20px',radius:'5px',hl:()=>AMBER,fade:0,heavy:true,karaoke:true,kRead:'#F2F2EF',kNow:'#FFFFFF',kUnread:'#AEB3AF'};
