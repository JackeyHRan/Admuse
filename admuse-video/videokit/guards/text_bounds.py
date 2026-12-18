"""复用 FX.fit 当前浏览器帧：Range 定位 + 实际字体字形度量，不是像素/全动效扫描。"""
from __future__ import annotations

import json
import math

from .. import packaging
from .base import info, warn

_FIX = ('仅在新技能开发或明确开发迭代时，按报告目标调整文字位置或尺寸；'
        '既有技能生产不必为版式建议修改画布，公共组件默认样式与字段单位保持不变。')


def _scale(W, H):
    if W > 0 and H > 0:
        if W * 16 == H * 9:
            return '竖版', W / 1080.0
        if W * 9 == H * 16:
            return '横版', W / 1920.0
    return None

_MEASURE_JS = r"""
((eid) => {
  const root=[...document.querySelectorAll('[data-fx-id]')].find(e=>e.dataset.fxId===eid);
  const boxes=[], skipped=new Set(), gap=s=>skipped.add(s);
  if(!root) return {boxes,skipped:['当前帧未找到目标文字事件']};
  const ctx=document.createElement('canvas').getContext('2d');
  const alpha=c=>c!=='transparent'&&!(/^(rgba|hsla)\(/.test(c)&&/,\s*0(?:\.0+)?\)$/.test(c))
    &&!/\/\s*0(?:\.0+)?\)$/.test(c);
  const stretch={'50%':'ultra-condensed','62.5%':'extra-condensed','75%':'condensed',
    '87.5%':'semi-condensed','100%':'normal','112.5%':'semi-expanded',
    '125%':'expanded','150%':'extra-expanded','200%':'ultra-expanded'};
  for(const el of [root,...root.querySelectorAll('*')]) {
    if(el.closest('[data-vk-collision="background"],canvas,img,script,style')) continue;
    for(const node of el.childNodes) {
      if(node.nodeType!==Node.TEXT_NODE||!/[\p{L}\p{N}]/u.test(node.data)) continue;
      const st=getComputedStyle(el), ancestors=[];
      for(let p=el;p;p=p.parentElement) ancestors.push([p,getComputedStyle(p)]);
      if(st.visibility!=='visible'||ancestors.some(([p,s])=>s.display==='none')
         ||ancestors.reduce((o,[p,s])=>o*Number(s.opacity),1)<=.05) continue;
      if(el.namespaceURI!=='http://www.w3.org/1999/xhtml') {gap('SVG 文字');continue;}
      let sx=1,sy=1,unsupported=false;
      for(const a of ancestors.slice().reverse()) {
        const [p,s]=a, m=new DOMMatrixReadOnly(s.transform==='none'?undefined:s.transform);
        const sc=s.scale==='none'?[1,1]:s.scale.split(/\s+/).map(Number);
        const z=Number(s.zoom), x=m.a*sc[0]*z, y=m.d*(sc[1]??sc[0])*z;
        if(!m.is2D||Math.abs(m.b)>1e-7||Math.abs(m.c)>1e-7||s.rotate!=='none'
           ||s.perspective!=='none'||!(x>0&&y>0)||sc.length>2) unsupported=true;
        sx*=x;sy*=y;
        // Range 已含平移；裁切 padding box 的边框/滚动条使用祖先自己的累计尺度。
        a.push(sx,sy);
        if(s.clipPath!=='none'||s.maskImage!=='none'||s.clip!=='auto'
           ||((s.overflowX==='clip'||s.overflowY==='clip')&&s.overflowClipMargin!=='0px')) unsupported=true;
      }
      if(unsupported) {gap('旋转、非轴对齐变换或特殊裁切');continue;}
      if(st.writingMode!=='horizontal-tb'||st.direction!=='ltr'||st.textTransform!=='none'
         ||st.textCombineUpright!=='none'||/[\n\r\t]/.test(node.data)||el.querySelector('br')) {
        gap('多行换行、竖排或特殊文字排版');continue;
      }
      const text=node.data.trim(), start=node.data.indexOf(text), rg=document.createRange();
      rg.setStart(node,start);rg.setEnd(node,start+text.length);
      const rects=[...rg.getClientRects()].filter(r=>r.width>0&&r.height>0);
      if(rects.length!==1) {gap('多行换行或无法定位的文字');continue;}
      const r=rects[0];
      if(['fontFeatureSettings','fontVariationSettings','fontVariantLigatures','fontVariantNumeric',
          'fontVariantEastAsian','fontVariantPosition'].some(k=>st[k]&&st[k]!=='normal')
         ||st.fontSizeAdjust!=='none'||st.fontOpticalSizing==='none'||!stretch[st.fontStretch]) {
        gap('无法确认的字体参数或尺度');continue;
      }
      ctx.font='10px sans-serif';
      ctx.font=`${st.fontStyle} ${st.fontWeight} ${st.fontSize} ${st.fontFamily}`;
      let fontOK=true;
      for(const [k,v] of Object.entries({fontStretch:stretch[st.fontStretch],fontVariantCaps:st.fontVariantCaps,
          fontKerning:st.fontKerning,textRendering:st.textRendering,
          letterSpacing:st.letterSpacing==='normal'?'0px':st.letterSpacing,
          wordSpacing:st.wordSpacing==='normal'?'0px':st.wordSpacing})) {
        if(!(k in ctx)) {fontOK=false;continue;}
        ctx[k]=v;if(ctx[k]!==v) fontOK=false;
      }
      ctx.textAlign='left';ctx.textBaseline='alphabetic';ctx.direction='ltr';
      if(!fontOK||!document.fonts.check(ctx.font,text)) {gap('无法确认的字体参数或尺度');continue;}
      const m=ctx.measureText(text), stroke=parseFloat(st.webkitTextStrokeWidth);
      const values=['width','fontBoundingBoxAscent','fontBoundingBoxDescent','actualBoundingBoxAscent',
        'actualBoundingBoxDescent','actualBoundingBoxLeft','actualBoundingBoxRight'].map(k=>m[k]);
      // 不从盒宽反推字号；只接受真实字体的 advance/字体行盒与已知变换尺度吻合。
      if(!values.every(Number.isFinite)||!Number.isFinite(stroke)||!Number.isFinite(sx+sy)
         ||Math.abs(r.width-m.width*sx)>.75*sx
         ||Math.abs(r.height-(m.fontBoundingBoxAscent+m.fontBoundingBoxDescent)*sy)>1.01*sy) {
        gap('无法确认的字体参数或尺度');continue;
      }
      const fill=alpha(st.webkitTextFillColor), outline=stroke>0&&alpha(st.webkitTextStrokeColor);
      if(!fill&&!outline) {gap('无法确认的可见字形填充');continue;}
      const half=outline?stroke/2:0, baseline=r.top+m.fontBoundingBoxAscent*sy;
      const ink=[r.left-(m.actualBoundingBoxLeft+half)*sx,
        baseline-(m.actualBoundingBoxAscent+half)*sy,
        r.left+(m.actualBoundingBoxRight+half)*sx,baseline+(m.actualBoundingBoxDescent+half)*sy];
      if(ink[2]<=ink[0]||ink[3]<=ink[1]) continue;
      const visible=ink.slice();
      for(const [p,s,px,py] of ancestors) {
        // 画布自身的裁切不钳坐标，画外的字形仍须报告；内部 overflow 扣除可见范围。
        if(p===document.body||p===document.documentElement||p.id==='vkfx') continue;
        const b=p.getBoundingClientRect(), l=b.left+p.clientLeft*px, t=b.top+p.clientTop*py;
        if(['hidden','clip','scroll','auto'].includes(s.overflowX)) {
          visible[0]=Math.max(visible[0],l);visible[2]=Math.min(visible[2],l+p.clientWidth*px);
        }
        if(['hidden','clip','scroll','auto'].includes(s.overflowY)) {
          visible[1]=Math.max(visible[1],t);visible[3]=Math.min(visible[3],t+p.clientHeight*py);
        }
      }
      const clipped=visible.some((v,i)=>Math.abs(v-ink[i])>.01);
      if(clipped) gap('祖先 overflow 裁掉字形，保留未裁切边界，不据裁切判合格');
      boxes.push(clipped?ink:visible);
    }
  }
  return {boxes,skipped:[...skipped]};
})
"""


def check_text_bounds(browser, tl, event, frame):
    """仅对当前事件读一次浏览器；所有度量/计算失败降级，绝不新增 ERROR。"""
    try:
        from ..fx.registry import ALIASES, REGISTRY, tags_of

        scale = _scale(tl.width, tl.height)
        if scale is None:
            return []
        kind = ALIASES.get(event.kind, event.kind)
        if kind in {'broll', 'watermark', 'ai_banner_muse', 'drmark', 'subtitle'} or (
                kind in REGISTRY and '合规' in tags_of(kind)):
            return []
        aspect, s = scale
        result = browser.eval(_MEASURE_JS + '(' + json.dumps(event.id) + ')')
        boxes, skipped = result['boxes'], result['skipped']
        if any(len(b) != 4 or not all(math.isfinite(v) for v in b) for b in boxes):
            raise ValueError
        out = []
        if boxes:
            sides = [('左', min(b[0] for b in boxes), (46 if aspect == '竖版' else 48)*s),
                     ('右', min(tl.width-b[2] for b in boxes), (46 if aspect == '竖版' else 48)*s)]
            if aspect == '横版':
                sides += [('上', min(b[1] for b in boxes), 40*s),
                          ('下', min(tl.height-b[3] for b in boxes), 40*s)]
            # 字形度量与栅格化有取整差异，不为一像素内的接触提示越界。
            bad = [f'距{side}边 {got:.1f}px，建议至少 {target:.1f}px'
                   for side, got, target in sides if got < target - 1]
            if bad:
                out.append(warn('LAYOUT.text_boundary', f'文字特效 {event.id} 在第 {frame} 帧的文字安全边不足：'
                                + '；'.join(bad) + '。使用当前浏览器实际字体的字形度量（含描边），'
                                '不计背景及阴影；不是逐像素或全动效逐帧测量。', fix=_FIX))
            band_top = packaging.zones(tl.width, tl.height).bottom_keep_top
            low = max(b[3] for b in boxes)
            if low > band_top + 1:
                keep = tl.height - band_top
                out.append(warn('TXT.safeband', f'文字特效 {event.id} 在第 {frame} 帧的字形进入底部警示语预留区：'
                                f'字形底边距画面底 {tl.height-low:.0f}px，规范要求留 {keep:.0f}px'
                                '（这块是给后期工程贴警示语/合规小字的）。'
                                '这里按实际字形度量，banner 底板、边框和阴影不参与。',
                                fix=f'把文字往上挪到距画面底 ≥{keep:.0f}px；或者不在画布写这句，交给后期统一加。'))
        if skipped:
            out.append(info('LAYOUT.text_boundary', f'文字特效 {event.id} 的部分版式提醒未完成：'
                            + '；'.join(skipped) + '。未覆盖部分请人工确认，原有检查照常，不挡提交。'))
        return out
    except Exception:
        return [warn('LAYOUT.text_boundary', '文字安全边的版式提醒本次未完成，'
                     '原有检查照常生效，不挡提交。', fix=_FIX)]
