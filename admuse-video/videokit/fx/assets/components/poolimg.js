/* fx: poolimg —— 右侧方图池贴片（『从夯到拉』锐评系列的梗图/产品图语法）
 *
 * 出处：系列模板规格 §4（对标同款来源逻辑）+ ep02.json images 事件收编。
 * 图形语法：一张近似方形的图放进主区（右中或水平居中，宽 ≈ 主区 40-45%），
 *   **硬切入场、静止停留、硬切离场** —— 无淡入、无 Ken Burns、无缩放位移（对标口径）。
 * 数据：{img(文件路径，compile 转 file:// URI), w, x, y}
 *   w    图宽 px（默认 320 ≈ 主区 40%）
 *   x,y  图中心点 px（默认主区右中：x=W*0.655, y=H*0.46）
 */
'use strict';
const VK = window.VK;

VK.def('poolimg', {
  build(root, d) {
    const img = VK.el('img');
    img.style.position = 'absolute';
    img.style.objectFit = 'cover';
    img.style.display = 'none';          // src 在 draw 首帧再置（避免空图闪框）
    img.alt = '';
    root.appendChild(img);
    return { img, set: false };
  },
  draw(root, f, dur, d, ctx) {
    const s = ctx.state;
    if (!s.set) {
      s.img.src = d.img || '';
      s.set = true;
    }
    const w = d.w || 320;
    const x = (d.x != null) ? d.x : Math.round(ctx.W * 0.655);
    const y = (d.y != null) ? d.y : Math.round(ctx.H * 0.46);
    s.img.style.left = VK.px(Math.round(x - w / 2));
    s.img.style.top = VK.px(Math.round(y - w / 2));
    s.img.style.width = VK.px(w);
    s.img.style.height = VK.px(w);
    s.img.style.display = 'block';
  },
});
