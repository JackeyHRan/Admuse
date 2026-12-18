// tkfonts.tsx —— TikTok/海外特效族共享字体与排版工具（tktext/tkcaption/boldword/tkreply/tkcta）。
// 包内 OFL/Apache 开源字体，清册见 vk lookup font。只给存在的文件挂
// @font-face：缺文件时整族退 VKSans，不会因加载失败卡住渲染器的字体门。
// 族链统一「展示字 → 彩色 emoji → 韩文超粗 → 日文超粗 → VKSans」，同一行混排多语种自动分字落字体。
import React from 'react';

const FILES: Record<string, string> = {
  TKSans: 'TikTokSans-VF.ttf',
  TKMont: 'Montserrat-VF.ttf',
  TKAnton: 'Anton-Regular.ttf',
  TKLucky: 'LuckiestGuy-Regular.ttf',
  TKDela: 'DelaGothicOne-Regular.ttf',
  TKHan: 'BlackHanSans-Regular.ttf',
  TKEmoji: 'NotoColorEmoji.ttf',
};

// emoji 字体自带数字/空格字形，不限 unicode-range 会把「12 $129」渲成全角 emoji 数字
const EMOJI_RANGE = 'U+00A9,U+00AE,U+200D,U+203C,U+2049,U+2122,U+2139,U+2194-21AA,U+231A-23FF,U+24C2,' +
  'U+25AA-25FE,U+2600-27BF,U+2934-2935,U+2B05-2B55,U+3030,U+303D,U+3297,U+3299,U+FE0F,U+1F000-1FAFF,U+E0020-E007F';

export const TkFonts = () => {
  const st = (window as any).VKFX_STATIC || {};
  const css = Object.entries(FILES)
    .filter(([, f]) => st[`fonts/${f}`])
    .map(([fam, f]) => `@font-face{font-family:'${fam}';src:url('${st[`fonts/${f}`]}');font-weight:100 900;${
      fam === 'TKEmoji' ? `unicode-range:${EMOJI_RANGE};` : ''}}`)
    .join('');
  return css ? <style>{css}</style> : null;
};

// 彩色 emoji 紧跟拉丁字：须排在 VKSans 前，否则 CJK 字体里的单色 emoji/缺字豆腐会抢先
const EMOJI = "'TKEmoji'";
const TAIL = "'VKSans',sans-serif";
const CJK_HEAVY = "'TKHan','TKDela'";
export const FAM: Record<string, string> = {
  tiktok: `'TKSans',${EMOJI},${TAIL}`,
  mont: `'TKMont',${EMOJI},${CJK_HEAVY},${TAIL}`,
  anton: `'TKAnton',${EMOJI},${CJK_HEAVY},${TAIL}`,
  lucky: `'TKLucky',${EMOJI},${CJK_HEAVY},${TAIL}`,
  dela: `'TKDela',${EMOJI},'TKHan',${TAIL}`,
  han: `'TKHan',${EMOJI},'TKDela',${TAIL}`,
};
export const fam = (k?: string, dflt = 'tiktok'): string => FAM[k || dflt] || FAM[dflt];

/** 拉丁字宽系数（字号倍数；大写+数字平均字宽实测 ×1.05 余量，CJK/韩/假名按 1.0）——autofit 用。 */
export const LATIN_W: Record<string, number> = {tiktok: 0.52, mont: 0.75, anton: 0.5, lucky: 0.6, dela: 0.93, han: 0.7};

export const isWide = (c: string): boolean => /[\u1100-\u11ff\u2e80-\u9fff\uac00-\ud7af\uf900-\ufaff\uff00-\uffef]/.test(c);

const isEmoji = (c: string): boolean => {
  const cp = c.codePointAt(0) || 0;
  return cp >= 0x1f000 || (cp >= 0x2600 && cp <= 0x27bf);
};

export const estW = (s: string, font: string): number => {
  const k = LATIN_W[font] ?? 0.6;
  let n = 0;
  for (const c of Array.from(s || '')) {
    if (c === '\u200d' || c === '\ufe0f') continue;          // ZWJ / 变体选择符不占宽
    n += c === ' ' ? 0.28 : isEmoji(c) ? 1.25 : isWide(c) ? 1 : k;
  }
  return n;
};

/** 【】内联高亮 → 段列表（与字幕【】同口径：成对、不嵌套）。 */
export const hlSegs = (s: string): {t: string; hl: boolean}[] => {
  const out: {t: string; hl: boolean}[] = [];
  const re = /【([^【】]*)】/g;
  let at = 0, m: RegExpExecArray | null;
  while ((m = re.exec(s))) {
    if (m.index > at) out.push({t: s.slice(at, m.index), hl: false});
    out.push({t: m[1], hl: true});
    at = m.index + m[0].length;
  }
  if (at < s.length) out.push({t: s.slice(at), hl: false});
  return out;
};

export const stripHl = (s: string): string => (s || '').replace(/[【】]/g, '');
