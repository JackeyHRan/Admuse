// 妙妙鹅：流水线（/workflow/main.js）和首屏片场（/vendor/mascot.js）共用的一只企鹅——同一份模型、同一套动作和鼠标互动。
// 模型 miaomiao.glb 和护目镜表情图集 visor-atlas.png 只加载一次：两边都从这个模块拿，浏览器里这个模块按网址只有一份。
// 这里只管“企鹅自己”：骨骼、翅膀动作、扭头、表情、呼吸、鼠标逗它。材质、往哪走、在场景里看什么由各自的场景决定。
// 长度按流水线里的企鹅算（模型 1 个单位高、放大 1.6 倍）；别的场景放大 s 倍，就按 p.k = s / 1.6 换算。
//
// 模型来自 Miaomiao-等宽圆点闭眼.blend（用户重做的低模，绑了骨骼）。用 Blender（bpy）把细分降到 1 级导出成 miaomiao.glb，
// 约 5400 个三角形，带三个动作：普通走、快走、弯腰；护目镜表情图集单独导出成 visor-atlas.png。编号和 Blender 里的 expression 一致：
// 0 俏皮（两个立体标记）1 思考中 2 加载中 3 生成中（这三个是 48 帧循环）4 完成 5 发呆 6 开心 7 晕 8 哭泣 9 难过 10 闭眼
import * as THREE from 'three';
import { GLTFLoader } from 'three/addons/loaders/GLTFLoader.js';
import * as SkeletonUtils from 'three/addons/utils/SkeletonUtils.js';

const clamp = (x, a, b) => Math.min(b, Math.max(a, x));
const lerp = (a, b, t) => a + (b - a) * t;

let assets;
export function loadMiaomiao() {
  return assets ??= Promise.all([
    new GLTFLoader().loadAsync(new URL('miaomiao.glb', import.meta.url).href),
    new THREE.TextureLoader().loadAsync(new URL('visor-atlas.png', import.meta.url).href),
  ]).then(([gltf, atlas]) => {
    atlas.colorSpace = THREE.NoColorSpace; atlas.generateMipmaps = false; atlas.minFilter = THREE.LinearFilter;
    return { gltf, atlas };
  });
}

export const EXPR = { playful: 0, thinking: 1, loading: 2, generating: 3, complete: 4, idle: 5, happy: 6, dizzy: 7, crying: 8, sad: 9, closed: 10 };
// 表情在图集里是第几格（16 × 10 格）。护目镜的 UV 正好铺满一格：markAt(uv) 取 (uv.x, 1 − uv.y) + 格子，再除以 (16, 10)
export const exprCell = (id, t, out = new THREE.Vector2()) => { const i = id === 0 ? 0 : id <= 3 ? 1 + (id - 1) * 48 + Math.floor(t * 24) % 48 : 145 + (id - 4); return out.set(i % 16, 9 - Math.floor(i / 16)); };
export const MARK_GLSL = `uniform sampler2D uAtlas; uniform vec2 uCell; uniform float uMark;
float markAt(vec2 uv) { vec2 b = clamp(vec2(uv.x, 1.0 - uv.y), 0.0, 1.0); return uMark > 0.5 ? step(0.5, texture2D(uAtlas, (b + uCell) / vec2(16.0, 10.0)).r) : 0.0; }`;

// 静止姿势：用骨骼的初始姿势做一段只有一帧的动作，其他动作淡入淡出时以它为底
function restClip(rootObj) {
  const tracks = [];
  rootObj.traverse(o => { if (!o.isBone) return;
    tracks.push(new THREE.VectorKeyframeTrack(o.name + '.position', [0], o.position.toArray()));
    tracks.push(new THREE.QuaternionKeyframeTrack(o.name + '.quaternion', [0], o.quaternion.toArray()));
    tracks.push(new THREE.VectorKeyframeTrack(o.name + '.scale', [0], o.scale.toArray())); });
  return new THREE.AnimationClip('rest', -1, tracks);
}

// 搭一只：g（位置、朝向）→ body（放大 s 倍，呼吸也在这一层）→ 模型。材质还是模型自带的，由场景换成自己的
export function makeMiaomiao(gltf, s = 1.6) {
  const g = new THREE.Group(), body = new THREE.Group(); g.add(body); body.scale.setScalar(s);
  const model = SkeletonUtils.clone(gltf.scene); body.add(model);
  const wing = { L: [], R: [] }, marks = []; let head = null, bPelvis = null, bBody = null, bChest = null;
  model.traverse(o => {
    if (o.isMesh && (o.material.name || '').startsWith('Display')) marks.push(o);      // 护目镜上的两个立体标记（只有“俏皮”用，平时藏着）
    if (!o.isBone) return;
    if (o.name === 'Head') head = o; if (o.name === 'Pelvis') bPelvis = o; if (o.name === 'Body') bBody = o; if (o.name === 'Chest') bChest = o;
  });
  for (const side of ['L', 'R']) for (const seg of ['Upper', 'Mid', 'Tip']) { let b = null; model.traverse(o => { if (o.isBone && o.name.replace(/[^A-Za-z]/g, '') === 'Wing' + seg + side) b = o; }); wing[side].push(b); }
  const mixer = new THREE.AnimationMixer(model);
  const clip = pre => gltf.animations.find(a => a.name.startsWith(pre));
  const acts = { rest: mixer.clipAction(restClip(model)), walk: mixer.clipAction(clip('01')), fast: mixer.clipAction(clip('02')), bend: mixer.clipAction(clip('03')) };
  acts.bend.setLoop(THREE.LoopOnce, 1); acts.bend.clampWhenFinished = false;
  acts.rest.play();
  const p = { g, body, model, s, k: s / 1.6, mixer, acts, wing, head, bPelvis, bBody, bChest, marks, cell: new THREE.Vector2(), cur: 'rest', fade: 1, goal: null,
    yaw0: 0, yawNow: 0, lookW: 0, pitch: 0, gest: null, gestT: 0, gestW: 0, gestHold: 0, lastPose: null, mw: 0, myaw: 0, mpitch: 0, swat: null,
    shown: { L: [0, 0, 0, 0], R: [0, 0, 0, 0] }, xf: null, holdW: 0, hugW: 0, tk: 0, engaged: false,
    expr: EXPR.idle, exprHold: 0, exprT: 0, blink: 2 + Math.random() * 3, phase: Math.random() * 6 };
  mixer.addEventListener('finished', e => { if (e.action === acts.bend) toAct(p, p.goal ? 'walk' : 'rest'); });
  return p;
}
export function toAct(p, name, fade = 0.25) {
  if (p.cur === name) return;
  const from = p.acts[p.cur], to = p.acts[name];
  to.reset().setEffectiveWeight(1).play(); if (from) from.crossFadeTo(to, fade, false);
  p.cur = name;
}

// ── 翅膀动作：在骨骼动画之上叠加（每帧 mixer 先把骨骼摆回动画姿势，再乘上这里的旋转）──
const _q = new THREE.Quaternion(), _e = new THREE.Euler();
// 注意：骨骼动画在姿势不变时不会重写骨骼（three 只在值变了才写回），所以每帧先把上一帧叠的旋转撤掉，否则会越转越多
function wingRot(bone, x, z) {
  _e.set(x, 0, z); _q.setFromEuler(_e); bone.quaternion.multiply(_q);
  (bone.userData.wInv ??= new THREE.Quaternion()).copy(_q).invert();
}
function undoPose(p) { for (const b of [...p.wing.L, ...p.wing.R, p.head, p.bPelvis, p.bBody, p.bChest]) if (b.userData.wInv) { b.quaternion.multiply(b.userData.wInv).normalize(); b.userData.wInv = null; } }
// 一个姿势 = 每只翅膀四个数（在流水线的视角下一格格试出来的；往前后抬从那个视角不太看得出来，所以多半只用往外、往上）：
//   (f 0, s 0) 垂着；(0, 0.75) 斜向下张开；(-0.75, 0.75) 平举；(-1.5, 0.9) 斜举过肩；(-1.5, 0) 举到头边；f 取正是往前收（抱肚子）
//   ef：平举时 +1.2 小臂竖起来（挥手），举到头边时 -1.2 盖到头顶（挠头 / 抱头）
const sn = (t, hz, a = 1) => a * Math.sin(t * hz);
const once = (t, d) => clamp(t / d, 0, 1);
const both = q => ({ L: q, R: q });
export const GEST = {
  wave:    t => ({ L: { f: -0.75, s: 0.8, ef: 1.0 + sn(t, 11, 0.45) }, R: {} }),                                   // 挥手
  cheer:   t => { const w = sn(t, 10, 0.15); return { L: { f: -1.5, s: 0.9 + w, es: -0.3 }, R: { f: -1.5, s: 0.9 - w, es: -0.3 } }; },   // 双手举高
  flap:    t => both({ s: 0.45 + sn(t, 18, 0.35) }),                                                             // 高兴地扑腾
  point:   t => ({ L: { f: -0.75, s: 0.8 + sn(t, 4, 0.04) }, R: {} }),                                            // 平举，指着工位
  scratch: t => ({ L: {}, R: { f: -1.5, s: 0.1, ef: -1.1 + sn(t, 13, 0.25) } }),                                  // 挠头（想事情）
  type:    t => ({ L: { s: 0.55, ef: 0.7 + sn(t, 15, 0.5) }, R: { s: 0.55, ef: 0.7 - sn(t, 15, 0.5) } }),      // 两只手轮流操作
  toss:    t => { const k = Math.sin(Math.PI * once(t, 0.7)); return both({ f: -1.5 * k, s: 0.5 * k }); },          // 把卡推上去
  hold:    t => both({ f: -1.5, s: 0.1, ef: -1.15 + sn(t, 9, 0.08) }),                                           // 抱头（鼠标在头顶正中）
  hug:     t => both({ f: 0.7, s: -0.35, ef: 0.75 + sn(t, 7, 0.08), es: -0.25 }),                               // 抱肚子（鼠标在肚皮正中）：两只翅膀往前、往里收，翅尖绕到肚皮前面
  stretch: t => { const k = Math.sin(Math.PI * once(t, 1.4)); return both({ f: -1.5 * k, s: 0.6 * k }); },         // 伸懒腰
  shrug:   t => { const k = Math.sin(Math.PI * once(t, 1.0)); return both({ s: 0.85 * k, ef: 0.9 * k }); },       // 摊手
  flex:    t => { const k = Math.sin(Math.PI * once(t, 1.2)); return both({ f: -0.75 * k, s: 0.8 * k, ef: 1.3 * k }); },   // 秀肌肉：活干完了
  // 被鼠标碰到边上：靠鼠标那一侧的翅膀去拍，想把鼠标拍走（肚子是往身侧拍）
  //   碰在头上：翅膀在“举到斜上方”和“盖到头顶”之间来回拍；碰在肚子上：翅膀从贴着身子甩出去、小臂往外翻，再拍回来
  swat:    (t, p) => {
    const k = once(t, 0.12), w = 0.5 + 0.5 * Math.sin(t * 15 - 1.6), sw = p.swat || { zone: 'belly', side: 'L' };
    const q = sw.zone === 'head' ? { f: -1.5 * k, s: lerp(0.1, 0.6, w) * k, ef: lerp(-1.1, -0.6, w) * k, es: lerp(0.8, 0, w) * k }
                                 : { f: -0.2 * w * k, s: lerp(0.02, 0.85, w) * k, es: lerp(0.3, -0.6, w) * k };
    return { [sw.side]: q, [sw.side === 'L' ? 'R' : 'L']: { s: 0.25 * k } };      // 另一只翅膀微微张开，像在躲
  },
};
export const FIDGETS = ['stretch', 'scratch', 'shrug', 'wave', 'flex'];
// 鼠标碰到它时的三个动作：头顶正中抱头、肚皮正中抱肚子、碰在边上拍
export const TOUCH = new Set(['swat', 'hold', 'hug']);
// 鼠标在逗它时（p.engaged），别的动作（场景安排的、自己闲着的小动作）一律不做，只看鼠标、对鼠标做反应；鼠标走了再恢复
// 换动作不硬切：记下翅膀此刻的样子，XF 秒内过渡到新动作（新动作自己照常往下播）
const XF = 0.3;
export function gesture(p, name, hold = 1.2) {
  if (p.engaged && !TOUCH.has(name)) return;
  if (p.gestW > 0.002) p.xf = { from: { L: [...p.shown.L], R: [...p.shown.R] }, t: 0 };
  p.gest = name; p.gestT = 0; p.gestHold = hold; p.fidget = 4 + Math.random() * 5;
}
function applyWings(p, dt, reduced, idle) {
  // 闲着太久：自己找点小动作（伸懒腰、挠头、挥手、摊手、秀肌肉）
  if (idle && !p.gest && !p.goal && !p.engaged && !reduced) { p.fidget = (p.fidget ?? 3 + Math.random() * 5) - dt; if (p.fidget < 0) gesture(p, FIDGETS[Math.floor(Math.random() * FIDGETS.length)], 1.4); }
  let target = 0;
  if (p.gest) { p.gestT += dt; target = p.goal ? 0 : 1; if (p.gestT > p.gestHold) { p.lastPose = p.gest; p.gest = null; } }
  // 抬起来快（时间常数 0.1 秒），放回去慢一点（0.17 秒），像是松了口气
  p.gestW += (target - p.gestW) * (1 - Math.exp((target > p.gestW ? -10 : -6) * dt));
  const name = p.gest || p.lastPose;
  if (!name || p.gestW < 0.002) { p.lastPose = null; p.xf = null; p.shown.L.fill(0); p.shown.R.fill(0); return; }
  const pose = GEST[name](p.gestT, p), W = p.gestW;
  let x = 1;
  if (p.xf) { p.xf.t += dt; const k = clamp(p.xf.t / XF, 0, 1); x = k * k * (3 - 2 * k); }
  for (const side of ['L', 'R']) {
    const q = pose[side] || {}, sg = side === 'L' ? 1 : -1, [U, M, T] = p.wing[side], v = p.shown[side];
    const to = [(q.f || 0) * W, (q.s || 0) * W, (q.ef || 0) * W, (q.es || 0) * W];
    for (let i = 0; i < 4; i++) v[i] = x < 1 ? lerp(p.xf.from[side][i], to[i], x) : to[i];
    wingRot(U, -v[0], -v[1] * sg);
    wingRot(M, -v[2], v[3] * sg);
    wingRot(T, -v[2] * 0.6, v[3] * 0.6 * sg);
  }
  if (x >= 1) p.xf = null;
}
// 表情：hold 秒后回到发呆；不给 hold 就一直保持
export function face(p, name, hold = 0, force = false) { if (p.engaged && !force) return; p.expr = EXPR[name]; p.exprHold = hold; p.exprT = 0; }

// ── 鼠标逗企鹅：靠近了就扭头看鼠标（偏得多就整个转身），鼠标高就抬头、低就低头；碰到身上就用翅膀去拍 ──
// “看鼠标”的目标点：鼠标那条视线上离企鹅头最近的点，再往镜头这边挪一段——企鹅像是隔着屏幕看鼠标，正脸始终大致朝着读者
const NEAR_R = 3.4, LOOK_D = 2.5, HEAD_YAW = 0.75;
// 抬头 / 低头：按鼠标在屏幕上比护目镜高多少、低多少来定（和左右对称，不受斜俯视的影响），离开 1.4 个单位就到头
const PITCH_UP = 0.95, PITCH_DN = 0.6, PITCH_R = 1.4, UPV = new THREE.Vector3(0, 1, 0);
const _v1 = new THREE.Vector3(), _v2 = new THREE.Vector3(), _v3 = new THREE.Vector3(), _qa = new THREE.Quaternion(), _qb = new THREE.Quaternion(), _qc = new THREE.Quaternion(), _qd = new THREE.Quaternion();
export const angD = (a, b) => ((a - b + Math.PI * 3) % (Math.PI * 2)) - Math.PI;     // a − b，折到 (−π, π]
const sstep = (a, b, x) => { const t = clamp((x - a) / (b - a), 0, 1); return t * t * (3 - 2 * t); };
// m = { in（鼠标在画面里）, hit（鼠标正压在这只企鹅身上）, hitPt（压到的那一点）, ndcX, ray（鼠标那条视线）, camera, up（屏幕向上在世界里的方向）, toCam（指向镜头的方向） }
function sense(p, m, rdt, reduced) {
  let w = 0;
  const k = p.k;
  if (m && m.in && p.head && p.fade > 0.5) {
    const H = p.head.getWorldPosition(_v1), { origin: o, direction: d } = m.ray;
    const T = _v2.copy(d).multiplyScalar(_v3.copy(H).sub(o).dot(d)).add(o);
    w = 1 - sstep(NEAR_R * k * 0.55, NEAR_R * k, T.distanceTo(H));
    if (w > 0) {
      const u = (_v3.copy(T).sub(H).dot(m.up) - 0.2 * k) / (PITCH_R * k);      // 0.2 ≈ 头骨转轴到护目镜中间的高度
      const pitch = u > 0 ? Math.min(u, 1) * PITCH_UP : Math.max(u, -1) * PITCH_DN;
      T.addScaledVector(m.toCam, LOOK_D * k).sub(H);
      const yaw = Math.atan2(T.x, T.z);
      const r = 1 - Math.exp(-12 * rdt);
      p.myaw += angD(yaw, p.myaw) * r; p.mpitch += (pitch - p.mpitch) * r;
    }
    // 碰到了：鼠标正压在这只企鹅身上。头的转轴以上算头，以下算肚子。
    // 正中间（离身子中线不到两只翅膀根距离的一半左右）：头上就抱头，肚子上就抱肚子；碰在边上：用离鼠标近的那只翅膀去拍
    if (m.hit && !reduced) {
      const zone = m.hitPt.y > H.y - 0.05 * k ? 'head' : 'belly';
      const sx = b => b.getWorldPosition(_v3).project(m.camera).x;
      const xl = sx(p.wing.L[0]), xr = sx(p.wing.R[0]);
      const off = Math.abs(m.ndcX - (xl + xr) / 2) / Math.max(1e-4, Math.abs(xr - xl) / 2);
      const wasMid = p.gest === 'hold' || p.gest === 'hug';     // 中间和边上之间留一段缓冲，鼠标停在分界上不来回切
      const name = off < (wasMid ? 0.62 : 0.48) ? (zone === 'head' ? 'hold' : 'hug') : 'swat';
      const dLR = Math.abs(xl - m.ndcX) - Math.abs(xr - m.ndcX);
      const was = p.gest === 'swat' ? p.swat.side : null;       // 不来回换手：要明显偏到另一边才换
      const side = was && Math.abs(dLR) < 0.012 ? was : dLR < 0 ? 'L' : 'R';
      if (p.gest !== name || (name === 'swat' && (p.swat.zone !== zone || p.swat.side !== side))) {
        const keep = p.gest === name ? p.gestT : 0;
        p.swat = { zone, side }; gesture(p, name, 0.5); p.gestT = keep;
        face(p, name === 'hug' ? 'happy' : 'closed', 0.7, true);
      } else { p.gestHold = p.gestT + 0.45; p.exprHold = p.exprT + 0.6; }
    }
  }
  p.mw += (w - p.mw) * (1 - Math.exp(-7 * rdt));
  // 逗它的状态：鼠标碰到它或离得够近就算；离开后再等 0.4 秒才放开（免得在边缘来回切）
  if (p.goal) { p.engaged = false; return; }        // 走路时不理鼠标
  if ((m?.in && m.hit) || w > 0.45) {
    if (!p.engaged && p.gest && !TOUCH.has(p.gest)) { p.lastPose = p.gest; p.gest = null; }      // 正在做的别的动作收掉（翅膀过渡回去）
    p.engaged = true; p.engOff = 0;
  } else if (p.engaged) { p.engOff = (p.engOff || 0) + rdt; if (p.engOff > 0.4 && w < 0.2) { p.engaged = false; p.fidget = 0.8 + Math.random() * 1.5; } }
}
// 看向画面上的某一点（比如首屏展开的影片中心）：和看鼠标同一个算法——那条视线上离头最近的点，往镜头这边挪一段，
// 所以它转过去的同时侧脸还朝着读者；比头高多少就抬多少头，最多抬 up 弧度。返回 { yaw（身子该朝哪）, pitch }
export function aimAt(p, ray, up, toCam, maxUp = PITCH_UP) {
  const k = p.k, H = p.head.getWorldPosition(_v1), { origin: o, direction: d } = ray;
  const T = _v2.copy(d).multiplyScalar(_v3.copy(H).sub(o).dot(d)).add(o);
  const u = (_v3.copy(T).sub(H).dot(up) - 0.2 * k) / (PITCH_R * k);
  const pitch = u > 0 ? Math.min(u, 1) * maxUp : Math.max(u, -1) * PITCH_DN;
  T.addScaledVector(toCam, LOOK_D * k).sub(H);
  return { yaw: Math.atan2(T.x, T.z), pitch };
}
// 看过去 = 在“世界坐标里”转：先绕身子的左右轴抬/低，再绕竖直轴扭。企鹅的头和身子是一整块，只转头骨看不太出来，
// 所以从骨盆到头四节骨头一起转（抬头时上半身跟着往后仰，低头时往前探），每节换算到骨骼自己的坐标里再乘上去。
// 扭头从骨盆起一节节往上分，累计 0.15 → 0.45 → 0.8 → 1：脖子那里网格只有几圈顶点，转角挤在头和胸之间就会折出一道棱；
// 这样每圈顶点之间转得差不多一样多。翅膀长在胸骨上，胸骨转得多，翅膀根才跟得上身子表面
// 摇头（抱头时）跟扭头一样往下分；摇肚子（抱肚子时）是绕前后轴左右晃：骨盆晃得最多，胸和头各往回扳一半，头基本不歪
const LOOK_SPLIT = [      // [骨头, 扭头, 抬低头, 摇头, 摇肚子]
  ['bPelvis', 0.15, 0,   0.05, 1],
  ['bBody',   0.30, 0.3, 0.2,  0],
  ['bChest',  0.35, 0.3, 0.4, -0.5],
  ['head',    0.20, 0.4, 0.35, -0.5],
];
function turnHead(p, yaw, pitch, shake = 0, roll = 0) {
  p.g.updateMatrixWorld(true);
  const F = _v1.set(Math.sin(p.yawNow), 0, Math.cos(p.yawNow)), A = _v2.crossVectors(F, UPV).normalize();
  // 注意都要归一化：three 的 invert() 只取共轭（默认是单位四元数），带着一点误差每帧叠一次、撤一次，几秒就会发散
  const Wp = p.bPelvis.parent.getWorldQuaternion(_qa).normalize();
  for (const [key, ky, kp, ks, kr] of LOOK_SPLIT) {
    const b = p[key], W = _qd.copy(Wp).multiply(b.quaternion).normalize();
    const R = _qb.setFromAxisAngle(UPV, yaw * ky + shake * ks).multiply(_qc.setFromAxisAngle(A, pitch * kp)).multiply(_qc.setFromAxisAngle(F, roll * kr));
    const q = _qc.copy(W).invert().multiply(R).multiply(W).normalize();
    b.quaternion.multiply(q); (b.userData.wInv ??= new THREE.Quaternion()).copy(q).invert();
    Wp.multiply(b.quaternion).normalize();      // 这节转完后的朝向，就是下一节的父
  }
}

// 每帧一次。o = { dt（场景时间）, rdt（真实时间：逗它时按这个走，场景放慢 / 暂停也照常反应）, now（毫秒）, reduced,
//   want（场景想让它朝哪：走路的方向、盯着的东西）, look / pitch（场景让它抬头看东西：0–1 / 弧度）, idle（闲着时可以自己做小动作）, mouse（见 sense） }
export function stepMiaomiao(p, o) {
  const { dt, rdt = dt, reduced = false } = o;
  undoPose(p);
  p.mixer.update(dt);
  sense(p, o.mouse, rdt, reduced);
  applyWings(p, p.engaged ? rdt : dt, reduced, o.idle !== false);
  // 鼠标在旁边：头先扭过去，偏出头能扭的范围（±0.75）的那部分由身子转过去补上，最多转 90°
  let wantYaw = o.want ?? p.yaw0;
  if (p.mw > 0.002 && !p.goal) {
    const rel = angD(p.myaw, p.yaw0), body = Math.sign(rel) * Math.min(Math.max(0, Math.abs(rel) - 0.5), 1.6);
    wantYaw += angD(p.yaw0 + body, wantYaw) * p.mw;
  }
  const turn = (1 - Math.exp(-(o.turn ?? 6) * dt)) * (1 - p.mw) + (1 - Math.exp(-5 * rdt)) * p.mw;      // 跟鼠标时用真实时间
  p.yawNow += angD(wantYaw, p.yawNow) * turn;
  p.g.rotation.y = p.yawNow;
  const look = o.look || 0;
  p.lookW += (look - p.lookW) * (1 - Math.exp(-5 * dt)); if (look) p.pitch = o.pitch || 0;
  let ty = 0;
  if (p.mw > 0.002) ty = clamp(angD(p.myaw, p.yawNow), -HEAD_YAW, HEAD_YAW) * p.mw;
  let tp = p.pitch * p.lookW * (1 - p.mw) + p.mpitch * p.mw;
  // 抱头：不再仰头看鼠标，缩着脖子轻轻摇头；抱肚子：肚子左右轻轻晃。都跟着翅膀动作的轻重淡入淡出
  const pose = p.gest || p.lastPose, ease = 1 - Math.exp(-8 * rdt);
  p.holdW += ((pose === 'hold' ? p.gestW : 0) - p.holdW) * ease; p.hugW += ((pose === 'hug' ? p.gestW : 0) - p.hugW) * ease;
  p.tk += rdt;
  ty *= 1 - 0.7 * p.holdW; tp = lerp(tp, -0.15, p.holdW);
  const shake = Math.sin(p.tk * 11) * 0.11 * p.holdW, roll = Math.sin(p.tk * 9) * 0.08 * p.hugW;
  if (p.head && (Math.abs(ty) > 1e-3 || Math.abs(tp) > 1e-3 || p.holdW > 1e-3 || p.hugW > 1e-3)) turnHead(p, ty, tp, shake, roll);
  // 表情：到时回到发呆；发呆时偶尔眨眼（闭眼那一格）
  p.exprT += dt;
  if (p.exprHold > 0 && p.exprT > p.exprHold) face(p, 'idle', 0, true);
  let shown = p.expr;
  if (p.expr === EXPR.idle) { p.blink -= dt; if (p.blink < 0) { shown = EXPR.closed; if (p.blink < -0.14) p.blink = 2.5 + Math.random() * 3; } }
  exprCell(shown, p.exprT, p.cell);
  for (const m of p.marks) m.visible = false;
  // 呼吸：身子微微一胀一缩
  const br = reduced ? 0 : Math.sin(o.now * 0.0021 + p.phase) * 0.012;
  p.body.scale.set(p.s * (1 - br * 0.5), p.s * (1 + br), p.s * (1 - br * 0.5));
}
