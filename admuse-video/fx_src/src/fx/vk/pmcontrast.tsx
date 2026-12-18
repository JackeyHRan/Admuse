// Same reference palette; support follows glyphs, never a blurred plate.
function rgb(hex) {
  const h = String(hex || '#000').replace('#', '');
  const s = h.length === 3 ? h.split('').map((c) => c + c).join('') : h.slice(0, 6);
  return [0, 2, 4].map((i) => parseInt(s.slice(i, i + 2), 16) / 255);
}
function hex(c) {
  return '#' + c.map((v) => Math.round(Math.max(0, Math.min(1, v)) * 255)
    .toString(16).padStart(2, '0')).join('');
}
function lin(v) { return v <= 0.03928 ? v / 12.92 : Math.pow((v + 0.055) / 1.055, 2.4); }
export function lum(c) { const [r, g, b] = rgb(c).map(lin); return 0.2126 * r + 0.7152 * g + 0.0722 * b; }
export function cr(a, b) { return (Math.max(a, b) + 0.05) / (Math.min(a, b) + 0.05); }
function mix(c, to, k) { const a = rgb(c); return hex(a.map((v, i) => v + (to[i] - v) * k)); }
function bgL(e) {
  if (e.adaptive === false) return null;
  return e.linear ?? (e.lum == null ? null : lin(e.lum));
}

function chooseText(e, color, alt, samples) {
  if (e.adaptive === false) return {color, halo: null};
  const valid = samples.filter(s => bgL(s) != null);
  if (!valid.length) return {color, halo: null};
  // A restrained glyph shadow cannot repair a large luminance deficit.
  // Choose one variant for the worst sampled row, before adding soft support.
  const contrast = c => Math.min(...valid.map(s => cr(lum(c), bgL(s))));
  let c = color;
  if (contrast(c) < 4.5) {
    const variants = alt ? [alt] : [mix(color, [0,0,0], 0.8), mix(color, [1,1,1], 0.9)];
    for (const candidate of variants) {
      if (contrast(candidate) > contrast(c)) c = candidate;
    }
  }
  const k = contrast(c), busy = valid.some(s => s.busy);
  if (k >= 4.5 && !busy) return {color: c, halo: null};
  const a = Math.min(0.45, 0.2 + Math.max(0, 1-k/4.5)*0.15 + (busy ? 0.1 : 0));
  return {color: c, halo: {rgb: lum(c) < 0.18 ? '255,255,255' : '10,12,14', a}};
}
export function adapt(e, color, alt, slot = 'main') {
  return chooseText(e, color, alt, [{...e, ...(e._bgSamples?.[slot] || {})}]);
}
export function adaptStack(e, color, alt) {
  const rows = Object.entries(e._bgSamples || {}).filter(([slot]) => /^row\d+$/.test(slot));
  return chooseText(e, color, alt, rows.length ? rows.map(([,s]) => s) : [e]);
}
export function strokeFix(e, color) {
  e = {...e, ...(e._bgSamples?.main || {})};
  const Lb = bgL(e);
  if (Lb == null || cr(lum(color), Lb) >= 1.8) return color;
  return Lb > 0.3 ? mix(color, [0, 0, 0], 0.55) : mix(color, [1, 1, 1], 0.6);
}
export function edgeRing(e, fill) {
  e = {...e, ...(e._bgSamples?.main || {})};
  const Lb = bgL(e);
  if (Lb == null || cr(lum(fill), Lb) >= 1.6) return null;
  return Lb > 0.3 ? 'rgba(20,22,24,0.55)' : 'rgba(255,255,255,0.8)';
}
export function shadowOf(orig, halo) {
  if (!halo) return orig;
  const a = Math.min(0.45, halo.a);
  return `${orig ? orig + ', ' : ''}0 0 2px rgba(${halo.rgb},${a}), 0 1px 4px rgba(${halo.rgb},${a})`;
}

