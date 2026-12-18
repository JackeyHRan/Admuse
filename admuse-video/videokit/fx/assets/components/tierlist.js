/* fx: tierlist —— 等级栏板（『从夯到拉』锐评系列的常驻画框）
 *
 * 出处：系列模板规格 + 已下架工单的 ep02.json 实测数据结构收编（对标 463万/184万 播放拆解，361 帧逐段看片）。
 * 图形语法（不按内容命名，换期换主题复用）：
 *   · 顶部黑标题条：系列名 + EP 徽章（黄底黑字）+ 主题副标 + 红分隔线
 *   · 左侧等级栏：N 行完全等高色块（行色实测取自对标：夯爆 #D94F5E /
 *     顶级 #E9B84A / 人上人 #F1EE57 / NPC #EFECE4 / 拉完了 #F0F0F0），常驻全程
 *   · 右主区：浅灰 + 与等级行严格对齐的横网格线
 *   · 定级落位：drops[i] 在 beat d(i+1)（锚在等级词的「说出点」）**硬切落进**
 *     对应行槽（对标口径：无飞行动画）；同行多卡右下递减套娃阶梯
 * 数据：{rows:[{label,color}], title, ep, topic, rail, drops:[{label,row}], grid}
 * beats：d1..d9 = 第 i 个落位时刻（compile 从词锚算出，组件只读帧号）
 */
'use strict';
const VK = window.VK;

VK.def('tierlist', {
  build(root, d) {
    const rows = d.rows || [];
    const drops = d.drops || [];
    const HEADER = 150;
    const rail = d.rail || 250;

    // ── 主区底：浅灰（网格感由横线给，见下）──
    root.appendChild(VK.el('div', {
      position: 'absolute', inset: '0', background: '#F2F1EF',
    }));

    // ── 顶部黑标题条 ──
    const head = VK.el('div', {
      position: 'absolute', left: '0', top: '0', right: '0', height: VK.px(HEADER),
      background: '#0D0D0D', overflow: 'hidden',
    });
    head.appendChild(VK.el('div', {
      position: 'absolute', left: '26px', top: '26px',
      fontSize: '58px', fontWeight: '900', color: '#FFFFFF', letterSpacing: '2px',
    }, d.title || ''));
    if (d.ep) {
      head.appendChild(VK.el('div', {
        position: 'absolute', left: '26px' , top: '96px',
        background: '#F5C531', color: '#111', borderRadius: '6px',
        fontSize: '26px', fontWeight: '900', padding: '3px 14px', letterSpacing: '1px',
      }, d.ep));
    }
    if (d.topic) {
      head.appendChild(VK.el('div', {
        position: 'absolute', left: '150px', top: '100px', right: '20px',
        fontSize: '28px', color: 'rgba(255,255,255,0.62)', letterSpacing: '3px',
        whiteSpace: 'nowrap', overflow: 'hidden',
      }, d.topic));
    }
    // 标题条下的红分隔线（对标实测）
    head.appendChild(VK.el('div', {
      position: 'absolute', left: '0', right: '0', bottom: '0', height: '7px',
      background: '#E0483E',
    }));
    root.appendChild(head);

    // ── 右主区横网格线：与等级行严格对齐（5 行 → 4 条内线）──
    const bodyTop = HEADER;
    const rowH = (1344 - HEADER) / Math.max(1, rows.length);
    if (d.grid !== false) {
      for (let i = 1; i < rows.length; i++) {
        root.appendChild(VK.el('div', {
          position: 'absolute', left: VK.px(rail), right: '0',
          top: VK.px(Math.round(bodyTop + rowH * i - 1)), height: '2px',
          background: 'rgba(0,0,0,0.10)',
        }));
      }
    }
    // 左栏与主区之间的浅灰竖线
    root.appendChild(VK.el('div', {
      position: 'absolute', left: VK.px(rail - 2), top: VK.px(bodyTop),
      bottom: '0', width: '2px', background: 'rgba(0,0,0,0.08)',
    }));

    // ── 左侧等级栏：N 行完全等高、底色直接拼接、行间无间隙 ──
    const maxLen = Math.max(1, ...rows.map((r) => VK.itemText(r).length));
    const cells = rows.map((r, i) => {
      const cell = VK.el('div', {
        position: 'absolute', left: '0', width: VK.px(rail),
        top: VK.px(Math.round(bodyTop + rowH * i)), height: VK.px(Math.ceil(rowH) + 1),
        background: (r && r.color) || '#DDDDDD',
        display: 'flex', alignItems: 'center', justifyContent: 'center',
        overflow: 'hidden',
      });
      // 字号 ≈ 行高 55-65%（2 字行），再按「最长行 × 字宽 ≤ 栏宽 86%」兜底
      // （CJK 字宽 = 字号本身；实测 3 字行不缩就换行溢出 —— J903 首渲）
      const fs = Math.min(rowH * 0.56, (rail * 0.86) / maxLen);
      cell.appendChild(VK.el('div', {
        fontSize: VK.px(Math.round(fs)), fontWeight: '900', color: '#111111',
        letterSpacing: '2px', whiteSpace: 'nowrap',
      }, VK.itemText(r)));
      root.appendChild(cell);
      return cell;
    });

    // ── 定级落位卡：beat 到 → 硬切出现在对应行槽（无飞行动画，对标口径）──
    // 同行多卡：右下递减套娃阶梯（后卡压前卡，越往后越小、越偏右下）
    const perRow = {};
    const cards = drops.map((dr, i) => {
      const rowIdx = (typeof dr.row === 'number')
        ? dr.row
        : rows.findIndex((r) => VK.itemText(r) === dr.row);
      const k = perRow[rowIdx] = (perRow[rowIdx] ?? -1) + 1;
      const shrink = Math.max(0.55, 1 - k * 0.12);
      const cw = Math.round((rail - 20) * shrink);
      const ch = Math.round((rowH - 20) * shrink);
      const card = VK.el('div', {
        position: 'absolute',
        left: VK.px(Math.round(10 + k * 14)),
        top: VK.px(Math.round(bodyTop + rowH * rowIdx + 10 + k * 14)),
        width: VK.px(cw), height: VK.px(ch),
        background: '#FFFFFF', border: '3px solid #1A1A1A', borderRadius: '14px',
        display: 'flex', alignItems: 'center', justifyContent: 'center',
        boxShadow: '0 3px 10px rgba(0,0,0,0.18)',
        opacity: '0',                   // draw 里按 beat 硬切现身
        zIndex: String(10 + k),
      });
      const fs = Math.min(ch * 0.42, (cw * 0.84) / Math.max(1, (dr.label || '').length));
      card.appendChild(VK.el('div', {
        fontSize: VK.px(Math.round(fs)), fontWeight: '900', color: '#111111',
        padding: '0 8px', textAlign: 'center', whiteSpace: 'nowrap',
      }, dr.label || ''));
      root.appendChild(card);
      return card;
    });

    return { cells, cards };
  },
  draw(root, f, dur, d, ctx) {
    const s = ctx.state;
    // 落位：纯硬切（对标口径「无飞行动画」）—— beat 前不出现，beat 起常驻
    (s.cards || []).forEach((card, i) => {
      const at = d['d' + (i + 1)];
      card.style.opacity = (at != null && f >= at) ? '1' : '0';
    });
  },
});
