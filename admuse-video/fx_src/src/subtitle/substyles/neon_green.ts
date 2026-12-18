// 荧光绿：黑字 + 荧光泛光（参考素材用的是粗黑展示字，这里走包内思源黑体 Heavy；
// 那套商业展示体不随仓库分发，要贴近原字形就把 RenderPlan.fonts 换成你自己的同款字重）；
// 泛光颜色沿整行横向渐变：两端荧光绿、中段白，贴在字后的一层渐变字按四档模糊叠出，
// 近字处浓、远处散。参考实测：字形外 2-4px 环带两端绿度≈85-109、中段≈5。强调字换纯白。
import type {SubStyle} from './base';

export const STYLE:SubStyle={color:'#050505',sw:0,stroke:'transparent',shadow:'none',
  glowGrad:'linear-gradient(90deg,#45C015 0%,#66D42A 10%,#B6F090 24%,#FFFFFF 33%,#FFFFFF 47%,#DCF6C6 56%,#B6F090 68%,#66D42A 82%,#45C015 100%)',
  glowBlur:9,
  bg:'transparent',padding:'8px 20px',radius:'5px',hl:()=>'#FFFFFF',fade:0,heavy:true,ls:'6.5px'};
