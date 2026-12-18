// VKAnim：原生代码视频的时间轴小工具。所有函数都是 t（秒）的纯函数，可在任何帧单独调用。
// 普通 <script src="anim.js"> 引入，模块脚本里同样用 window.VKAnim。
// 本文件在 examples/native-code/ 与 examples/native-three/ 各有一份，内容保持一致。
(() => {
  const clamp = (x, a = 0, b = 1) => Math.min(b, Math.max(a, x));
  const lerp = (a, b, p) => a + (b - a) * p;
  const mix = (a, b, p) => Array.isArray(a) ? a.map((v, i) => lerp(v, b[i], p)) : lerp(a, b, p);
  // t 在 [a, b] 内的进度 0..1，之前为 0，之后为 1
  const seg = (t, a, b) => clamp((t - a) / (b - a));

  const ease = {
    linear: p => p,
    in: p => p * p * p,
    out: p => 1 - Math.pow(1 - p, 3),
    inOut: p => p < 0.5 ? 4 * p * p * p : 1 - Math.pow(-2 * p + 2, 3) / 2,
    smooth: p => p * p * (3 - 2 * p),
    outBack: p => { const c = 1.70158; return 1 + (c + 1) * Math.pow(p - 1, 3) + c * Math.pow(p - 1, 2); },
    outElastic: p => p === 0 || p === 1 ? p : Math.pow(2, -10 * p) * Math.sin((p * 10 - 0.75) * (2 * Math.PI / 3)) + 1,
    outBounce: p => {
      const n = 7.5625, d = 2.75;
      if (p < 1 / d) return n * p * p;
      if (p < 2 / d) return n * (p -= 1.5 / d) * p + 0.75;
      if (p < 2.5 / d) return n * (p -= 2.25 / d) * p + 0.9375;
      return n * (p -= 2.625 / d) * p + 0.984375;
    },
  };
  const easeOf = e => typeof e === 'function' ? e : ease[e || 'inOut'] || ease.inOut;

  const catmull = (p0, p1, p2, p3, u) => {
    const u2 = u * u, u3 = u2 * u;
    return 0.5 * (2 * p1 + (-p0 + p2) * u + (2 * p0 - 5 * p1 + 4 * p2 - p3) * u2 + (-p0 + 3 * p1 - 3 * p2 + p3) * u3);
  };

  // 关键帧：keys([[0, v0], [2, v1, 'outBack'], [5, v2]]) → t => 值。
  // 值是数字或等长数组（位置、颜色）；第三项是进入该关键帧这一段的缓动，默认 inOut。
  // {smooth:true}：数组值按 Catmull-Rom 曲线穿过各关键帧，适合一镜到底的相机路径（经过关键帧时不急停）。
  function keys(list, {smooth = false} = {}) {
    const k = [...list].sort((a, b) => a[0] - b[0]);
    if (!k.length) throw Error('VKAnim.keys 至少要一个关键帧');
    return t => {
      if (t <= k[0][0]) return k[0][1];
      if (t >= k[k.length - 1][0]) return k[k.length - 1][1];
      let i = 0;
      while (t > k[i + 1][0]) i++;
      const [t0, v0] = k[i], [t1, v1, e] = k[i + 1];
      const p = (smooth ? ease.linear : easeOf(e))((t - t0) / (t1 - t0));
      if (!smooth) return mix(v0, v1, p);
      const a = k[Math.max(0, i - 1)][1], d = k[Math.min(k.length - 1, i + 2)][1];
      return Array.isArray(v0) ? v0.map((_, j) => catmull(a[j], v0[j], v1[j], d[j], p)) : catmull(a, v0, v1, d, p);
    };
  }

  // 节拍脉冲：拍点上为 1，之后按 decay 秒指数衰减。beats 是成片秒数数组（vk beats 的 beats/downbeats）。
  function beat(t, beats, {decay = 0.18} = {}) {
    let lo = 0, hi = beats.length - 1, idx = -1;
    while (lo <= hi) { const m = (lo + hi) >> 1; if (beats[m] <= t + 1e-6) { idx = m; lo = m + 1; } else hi = m - 1; }
    if (idx < 0) return {index: -1, since: Infinity, pulse: 0};
    const since = t - beats[idx];
    return {index: idx, since, pulse: Math.exp(-since / decay)};
  }

  // 逐帧电平（vk beats 的 level，0..1）
  const level = (t, data) => data && data.level && data.level.length
    ? data.level[clamp(Math.floor(t * data.fps), 0, data.level.length - 1)] : 0;

  // 打字机：从 start 秒起每秒 cps 个字，返回此刻已打出的部分（中文、emoji 按字计）
  const type = (text, t, start, cps = 8) => Array.from(text).slice(0, Math.max(0, Math.floor((t - start) * cps))).join('');

  // 按编号取稳定的伪随机 0..1：同一个 n 永远同一个值，不受调用顺序影响
  const rand = n => { const x = Math.sin(n * 127.1 + 311.7) * 43758.5453; return x - Math.floor(x); };

  window.VKAnim = {clamp, lerp, mix, seg, ease, keys, beat, level, type, rand};
})();
