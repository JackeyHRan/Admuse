// 「执行流程」一屏的流水线概念图（来自 design-explore 的 v6-pipeline-flat 原型）。
// 一条 S 形传送带分五步：编写画布图层 → 规则检查 → 生成素材 → 轨道合成 → 渲染成片。机器和企鹅是黑白灰、带 1px 轮廓线；
// 传送带上的“视频工件”（画布四层、时间线、成片）不描边，只用颜色画：紫 #D800FF → 红 #FF0047 → 橙 #FF9300 → 琥珀 #FFB200，
// 成片是四色渐变。生成那一步素材落回画布时，画布顶层显出一张真的图（media/gen-sunset.jpg）。终点的电脑和手机放真实的成片。
// 流水线前面地上贴着五块步骤卡片（沿一条压浅了的 S 形排开），悬停卡片或机器会画一条虚线把两者连起来、卡片展开：一段叙述加一段会动的小演示；
// 没在悬停哪一步时，卡片跟着流水线自己一张张展开（自动导览，见 TOUR）。
// 企鹅会和鼠标玩：鼠标靠近就扭头看；碰到头顶正中就抱头、轻轻摇头，碰到肚皮正中就抱肚子、肚子轻轻晃，碰在边上就用离鼠标近的那只翅膀去拍。
// 动作之间都有过渡，不硬切。
// 出场：零件沿着线从投料口到屏幕依次升起、淡入，四只企鹅从后面走过来；滚到图露出三成时才开始。
// 规则：实心零件按朝向分几档明暗；轮廓线由法线、深度和零件编号的断层算出来；任何时刻只有一处被点亮；图里不放字。
//
// 官网里的用法（src/components/Workflow.tsx）：import { mountWorkflow } from '/Admuse/workflow/main.js';
//   const handle = await mountWorkflow(根元素, { lang });   handle.setLang('en'); handle.setFilm({ video, name, nameEn })
// 根元素里要有 .wf-stage（里面放 canvas.wf-scene）和 ol.wf-parts；卡片和清单由这里生成。.wf-phase、.wf-detail、.wf-counter（读数）可有可无，官网不放。
// three 走页面的 importmap（和首屏的妙妙鹅共用一份）。页面里只挂一次。
// 文案（中英）都在下面的 STEPS / CARD_INFO / EX / INFO 和 work() 里的旁白。
import * as THREE from 'three';
import { RoundedBoxGeometry } from 'three/addons/geometries/RoundedBoxGeometry.js';
import { loadMiaomiao, makeMiaomiao, stepMiaomiao, toAct, gesture, face, GEST, MARK_GLSL, angD } from './miaomiao.js';     // 妙妙鹅（和首屏片场共用）

let mounting = null;
export function mountWorkflow(ROOT, OPTS = {}) { return (mounting ??= mount(ROOT, OPTS)); }

async function mount(ROOT, OPTS) {
const $ = s => ROOT.querySelector(s);
const clamp = (x, a, b) => Math.min(b, Math.max(a, x));
const lerp = (a, b, t) => a + (b - a) * t;
const ease = t => t < 0.5 ? 4 * t * t * t : 1 - Math.pow(-2 * t + 2, 3) / 2;
const V3 = (x = 0, y = 0, z = 0) => new THREE.Vector3(x, y, z);
const sstep = (a, b, x) => { const t = clamp((x - a) / (b - a), 0, 1); return t * t * (3 - 2 * t); };
const REDUCED = matchMedia('(prefers-reduced-motion: reduce)').matches;
// 语言：文案都写成 [中文, English]，tx() 按当前语言取
let LANG = OPTS.lang === 'en' ? 'en' : 'zh';
const tx = v => Array.isArray(v) ? v[LANG === 'en' ? 1 : 0] : v;
// 场景底色 = 页面底色（图不加卡片底，直接站在页面上）
const BG = getComputedStyle(ROOT).getPropertyValue('--bg').trim() || '#08090a';

// ───────────────────────── 五个步骤（图里的卡片、窄屏时图下面的清单；悬停时点亮那一步的机器） ─────────────────────────
// 文案：中性、平静，不写具体条数——说清做了什么，让人感到覆盖得全、做得稳
const STEPS = [
  { id: 'write', name: ['编写画布图层', 'Write the canvas'], d: ['Agent 查阅资料，把镜头、角色、特效、声音分层写入画布', 'The agent researches, then writes shots, characters, effects and sound onto the canvas as layers'] },
  { id: 'check', name: ['规则检查', 'Rule check'], d: ['生成素材之前，用规则校验画布；问题连同修法送回 Agent', 'Rules check the canvas before anything is generated; each issue goes back to the agent with its fix'] },
  { id: 'gen', name: ['生成素材', 'Generate media'], d: ['画布需要的画面与声音交由模型生成；相同的请求直接复用', 'Models generate the images and sound the canvas calls for; identical requests reuse earlier results'] },
  { id: 'timeline', name: ['轨道合成', 'Compose tracks'], d: ['画布图层合成为时间线轨道，再校验冲突与节奏', 'Canvas layers become timeline tracks, then are checked for clashes and pacing'] },
  { id: 'render', name: ['渲染成片', 'Render the ad'], d: ['Chrome 渲染特效，FFmpeg 编码；出片前逐帧检查', 'Chrome renders the effects and FFmpeg encodes; every frame is checked before delivery'] },
];
// 图里贴在地上的五块卡片：收起时两行（图标 + 编号名字 / 一句话，不折行）；展开时是一段叙述（**…** 是加粗的重点）
// 加一段会动的小演示（DEMO），演示这一步实际在做什么。catch = 这一步拦下的问题，给图下的清单和读屏用
const CARD_INFO = {
  write: { icon: 'layers', s: ['用代码描述每个镜头', 'Every shot, in code'],
    p: ['Agent 先查**营销资产**：从**样本库**找同类广告的镜头结构，从**跑量人设**里挑出镜的人，再配上特效和音乐，和商品图、卖点一起写成**四层画布**。',
      'The agent starts from your **marketing assets**: shot structures from the **sample library**, an on-camera face from the **top-performing personas**, plus effects and music. With the product shots and selling points, they become a **four-layer canvas**.'] },
  check: { icon: 'shield', s: ['生成之前排除问题', 'Issues caught early'],
    p: ['调用模型之前，先用规则把画布查一遍：结构、文字、版式。问题会写明**在哪、什么问题、怎么改**，送回 Agent 改好再查。',
      'Before any model is called, rules check the canvas: structure, text and layout. Each issue goes back to the agent with **where it is, what is wrong and how to fix it**, and is checked again once fixed.'],
    catch: [['标题超出画面', 'Titles off the frame']] },
  gen: { icon: 'spark', s: ['按需调用多种模型', 'Models on demand'],
    p: ['画布要的画面和声音，按需交给**图像、视频、音频模型**生成。每个请求记下**指纹**，同样的请求再来就直接复用。',
      'The images and sound the canvas calls for go to **image, video and audio models** as needed. Each request is **fingerprinted**, so an identical one reuses the earlier result.'] },
  timeline: { icon: 'tracks', s: ['逐轨对齐并复核', 'Aligned and rechecked'],
    p: ['四层画布排成时间线上的四条轨道，再按时间查一遍：**文字相撞**就错开出现，**一闪而过**的画面就延长。',
      'The four layers become four timeline tracks, then are checked over time: **colliding text** is staggered, and a shot **gone in a flash** is held longer.'],
    catch: [['文字相撞', 'Colliding text'], ['一闪而过', 'Shots gone in a flash']] },
  render: { icon: 'play', s: ['逐帧渲染并检查', 'Checked frame by frame'],
    p: ['Chrome 逐帧画出特效，FFmpeg 编码成 MP4。出片前每一帧都过一遍，**黑帧**这类坏帧会被拦下，这一镜重新渲染。',
      'Chrome draws the effects frame by frame and FFmpeg encodes the MP4. Every frame is checked before delivery: a bad one, such as a **black frame**, is caught and its shot rendered again.'],
    catch: [['黑帧', 'Black frames']] },
};
const CATCH_WORD = ['拦下：', 'Catches: '];
const INFO = {
  penguin: { name: ['妙妙鹅', 'Miaomiao'], d: ['四只小企鹅：投料、守门、看生成、看片。护目镜表情跟着流程变；鼠标靠近会看过来；碰头顶它抱头，碰肚皮它抱肚子，碰边上它拿翅膀拍', 'Four little penguins feed the line, guard the checks, watch generation and watch the films. Their visors change with the work; bring the mouse close and they look. Touch the top of a head and it covers it, the belly and it hugs it, an edge and it swats with a flipper'] },
};

// 图下面的清单：窄屏才显示（宽屏用图里的卡片，清单只留给读屏）；和卡片一样只写一句。
// 先于 WebGL 建好：场景起不来时官网会把这份清单显示出来，五步至少还在
let sceneUp = false;
const partsEl = $('.wf-parts');
const PART_LI = STEPS.map(p => {
  const li = document.createElement('li'); li.dataset.part = p.id;
  li.addEventListener('pointerenter', () => { if (sceneUp) setHover(p.id, 'card'); }); li.addEventListener('pointerleave', () => { if (sceneUp) setHover(null); });
  partsEl.appendChild(li); return li;
});
function renderList() {
  STEPS.forEach((p, i) => {
    const ci = CARD_INFO[p.id];
    PART_LI[i].innerHTML = `<span class="n">${String(i + 1).padStart(2, '0')}</span><b>${tx(p.name)}</b><span class="d">${tx(ci.s)}</span>`
      + (ci.catch ? `<span class="x">${tx(CATCH_WORD)}${ci.catch.map(tx).join(tx(['、', ', ']))}</span>` : '');
  });
}
renderList();

// ───────────────────────── 渲染器、相机 ─────────────────────────
const canvas = $('.wf-scene');
const renderer = new THREE.WebGLRenderer({ canvas, antialias: false, alpha: false });
renderer.setClearColor(BG, 1);
const scene = new THREE.Scene();
const camera = new THREE.OrthographicCamera(-10, 10, 6, -6, 0.1, 200);
// 等轴测：从左前上方看，俯角 30°；主线沿 +x，在画面上从左下往右上走
const CAM_DIR = V3(-1, 0, 1).normalize().multiplyScalar(Math.cos(THREE.MathUtils.degToRad(30))).setY(Math.sin(THREE.MathUtils.degToRad(30)));
const CENTER = V3(1.2, 1.2, -0.3);
camera.position.copy(CENTER).addScaledVector(CAM_DIR, 60);
camera.lookAt(CENTER);
camera.layers.enable(1);

// ───────────────────────── 材质：四档明暗（按朝向），点亮的零件换成橙色 ─────────────────────────
// 光从左上方来：顶面最亮，朝左的面其次，朝右的面最暗。颜色写成“最暗 → 最亮”两端，按朝向插值再量化成几档
const TONES = {
  lo: ['#111114', '#2e2e34'],
  mid: ['#151518', '#424249'],
  hi: ['#1c1c21', '#585861'],
  paper: ['#2a2a2f', '#9a9aa3'],
  lit: ['#5c5c66', '#f2f2f5'],     // v4 的点亮：最亮的一档（近白）。v5 里只在“机器高亮 = 近白”时用
  white: ['#5a5a62', '#f2f2f5'],    // 播放三角
  ink: ['#0b0b0d', '#29292f'],      // 企鹅的黑色短绒
  visor: ['#1a1a1e', '#5a5a62'],    // 面罩：纯灰，和机器同一套明暗
};
// 出场：一组全局 uniform。uIntro = (计时, 从头到尾的时间差, 每件升起的时长, 升起高度)；uAx 把位置折算成“在线上的哪儿”（0 起点 → 1 屏幕）
// 每个零件渲染前写自己的 uRv：x=0 按它所在那台机器的位置（整台一起出来，y = 位置），x=1 按这一点自己的位置（传送带一路长出来），
// x=2 直接用 y 当出场进度（企鹅）；z = 升起高度的比例。出场进度 vRev 同时管升起（缓出）和淡入（颜色从背景色过渡过来，描边一起淡入）
const INTRO_U = { uIntro: { value: new THREE.Vector4(1e4, 1.6, 0.7, 0.6) }, uRv: { value: new THREE.Vector3() }, uAx: { value: new THREE.Vector4(0.7071, 0.7071, -9, 18) },
  uFadeEnd: { value: 0.85 }, uBg: { value: new THREE.Color(BG) } };
const QS = new URLSearchParams(location.search);
const INTRO = { t: 99, live: false, go: false, flush: 0, wait: 0, skip: QS.get('intro') === '0' || REDUCED, speed: +(QS.get('introspeed') || 1) };
// 顶点着色器带骨骼蒙皮（企鹅是绑了骨骼的），别的零件走同一段代码、蒙皮部分不生效
const SKIN_VS = (extra = '') => `#include <common>
#include <skinning_pars_vertex>
uniform vec4 uIntro, uAx; uniform vec3 uRv;
varying vec3 vN, vLP; varying vec2 vUv; varying float vRev; ${extra}
float introRev(vec3 f) {
  if (uRv.x > 1.5) return uRv.y;
  float t = uRv.x > 0.5 ? clamp((dot(f.xz, uAx.xy) - uAx.z) / uAx.w, 0.0, 1.0) : uRv.y;
  return clamp((uIntro.x - 0.2 - t * uIntro.y) / uIntro.z, 0.0, 1.0);
}
void main() {
  #include <beginnormal_vertex>
  #include <skinbase_vertex>
  #include <skinnormal_vertex>
  #include <begin_vertex>
  #include <skinning_vertex>
  vN = normalize(mat3(modelMatrix) * objectNormal); vUv = uv; vLP = transformed;
  vec4 wp = modelMatrix * vec4(transformed, 1.0);
  vRev = introRev(wp.xyz);
  float r1 = 1.0 - vRev; wp.y -= r1 * r1 * r1 * uIntro.w * uRv.z;      // 从下面升上来，越到最后越慢
  vec4 mv = viewMatrix * wp;
  ${extra ? 'vZ = -mv.z;' : ''}
  gl_Position = projectionMatrix * mv;
}`;
const TONE_VS = SKIN_VS();
// 点亮 = 在原来的颜色上乘一点、加一点（uHL = 增亮, 提亮），颜色不变，只是亮一些
const TONE_FS = `
uniform vec3 uLo, uHi, uBg; uniform float uLit, uFadeEnd; uniform vec2 uHL;
varying vec3 vN; varying float vRev;
void main() {
  if (vRev < 0.005) discard;
  vec3 n = normalize(vN);
  vec3 L = normalize(vec3(-0.62, 1.0, 0.28));
  float k = clamp(0.5 + 0.5 * dot(n, L), 0.0, 1.0);
  k = mix(k, floor(k * 5.0 + 0.5) / 5.0, 0.65);         // 向四五档靠，曲面上留一点渐变
  vec3 c = mix(uLo, uHi, k);
  c = mix(c, c * (1.0 + uHL.x) + uHL.y, uLit);
  float f = smoothstep(0.0, uFadeEnd, vRev);
  gl_FragColor = vec4(mix(uBg, c, f), f);      // alpha = 淡入了多少（描边跟着淡入）；点亮与否记在描边用的编号的正负号上
}`;
const lin = c => new THREE.Color(c);
// 两套高亮参数：彩色工件一套、机器（黑白灰零件）一套，所有材质共用这两个 uniform
const HL_ITEM = { value: new THREE.Vector2() }, HL_MACH = { value: new THREE.Vector2() };
// 成片的渐变：四个色标沿零件自己的坐标斜着排（左下紫 → 右上琥珀），暗面 = 亮面乘一个比例再往冷色偏，和单色档同一套明暗
const GRAD_FS = `
uniform vec3 uG0, uG1, uG2, uG3, uCoolC, uBg; uniform float uLit, uFadeEnd, uShade, uCool, uMul; uniform vec2 uHL;
varying vec3 vN, vLP; varying float vRev;
vec3 grad(float t) { t = clamp(t, 0.0, 1.0) * 3.0; return t < 1.0 ? mix(uG0, uG1, t) : t < 2.0 ? mix(uG1, uG2, t - 1.0) : mix(uG2, uG3, t - 2.0); }
void main() {
  if (vRev < 0.005) discard;
  vec3 hi = grad(0.5 + vLP.x * 0.9 + vLP.y * 0.5) * uMul;
  vec3 lo = mix(hi * uShade, uCoolC, uCool);
  vec3 n = normalize(vN);
  vec3 L = normalize(vec3(-0.62, 1.0, 0.28));
  float k = clamp(0.5 + 0.5 * dot(n, L), 0.0, 1.0);
  k = mix(k, floor(k * 5.0 + 0.5) / 5.0, 0.65);
  vec3 c = mix(lo, hi, k);
  c = mix(c, c * (1.0 + uHL.x) + uHL.y, uLit);
  float f = smoothstep(0.0, uFadeEnd, vRev);
  gl_FragColor = vec4(mix(uBg, c, f), f);
}`;
function toneMat(a, b, lit, hl, grad = false) {
  const gu = grad ? { uG0: { value: lin('#fff') }, uG1: { value: lin('#fff') }, uG2: { value: lin('#fff') }, uG3: { value: lin('#fff') }, uCoolC: { value: lin('#151a36') }, uShade: { value: 0.22 }, uCool: { value: 0.2 }, uMul: { value: 1 } } : {};
  return new THREE.ShaderMaterial({
    uniforms: { ...INTRO_U, ...gu, uLo: { value: lin(a) }, uHi: { value: lin(b) }, uLit: { value: lit ? 1 : 0 }, uHL: hl },
    vertexShader: TONE_VS, fragmentShader: grad ? GRAD_FS : TONE_FS, side: THREE.DoubleSide,
    polygonOffset: true, polygonOffsetFactor: 1, polygonOffsetUnits: 1,
  });
}
// 彩色的档：画布四层（镜头 / 角色 / 特效 / 声音）和它们上面的图案（m = 同色更深）、成片、亮起的屏幕。颜色由面板算出来
// 工件上的灰色部分（底板 ip、立柱和进度条 ih、齿孔 il）也算工件：和彩色部分用同一套高亮，整件一起稍微变亮
// og / ogm = 成片的渐变（本体 / 齿孔，齿孔是同一条渐变压暗）
const COLOR_TONES = ['c0', 'c1', 'c2', 'c3', 'c0m', 'c1m', 'c2m', 'c3m', 'out', 'outm', 'scrOn', 'ip', 'ih', 'il', 'og', 'ogm'];
const GRAD_TONES = ['og', 'ogm'];
const MAT = {}, MATL = {};     // 平时的材质、点亮时的材质（每一档各一份）
for (const k of [...Object.keys(TONES), ...COLOR_TONES]) {
  const [a, b] = TONES[k] || TONES.hi, hl = COLOR_TONES.includes(k) ? HL_ITEM : HL_MACH, gr = GRAD_TONES.includes(k);
  MAT[k] = toneMat(a, b, false, hl, gr); MATL[k] = toneMat(a, b, true, hl, gr);
}

// ───────────────────────── 配色参数（只在这一页生效，不存） ─────────────────────────
const PRESETS = {
  紫红橙: { c0: '#D800FF', c1: '#FF0047', c2: '#FF9300', c3: '#FFB200', out: '#FF9300', scr: '#2c0b47' },
  鲜亮: { c0: '#4f7cff', c1: '#ff7a45', c2: '#c45cff', c3: '#2fd39c', out: '#ffc933', scr: '#22307a' },
  柔和: { c0: '#8fb0ff', c1: '#ffab8a', c2: '#dba6ff', c3: '#8fe0c4', out: '#ffe08a', scr: '#2b3566' },
  暖调胶片: { c0: '#3f72ad', c1: '#e07a5f', c2: '#f2c46d', c3: '#7fb59a', out: '#f4a259', scr: '#3b2a20' },
  三原色: { c0: '#2f5bea', c1: '#e8412c', c2: '#f5c400', c3: '#1a9e5f', out: '#f5f5f5', scr: '#1b2340' },
  单色橙: { c0: '#ff5a1f', c1: '#ff7f4d', c2: '#ffa47d', c3: '#ffc8ad', out: '#ff5a1f', scr: '#3a1608' },
};
const DEF = {
  color: true, preset: '紫红橙', ...PRESETS.紫红橙, base: '#8a8a94',
  itemLine: false, outGrad: true,                // 工件不描边，只靠颜色；成片用四层颜色的渐变
  vidBright: 0.92, filmRate: 1.5,
  sat: 1, light: 1, shade: 0.22, cool: 0.35, mark: 0.42, scrGlow: 1,
  litGain: 0.3, litLift: 0.015,                  // 彩色工件的高亮：稍微亮一点
  mLit: 'soft', mGain: 1.2, mLift: 0.03,         // 机器的高亮：soft = 同样只是提亮；white = v4 的近白
  line: '#b4b4bc', lineLit: '#ffffff', lineAmt: 0.9,
  speed: 1, paused: false,
  introSpan: 1.6, introDur: 0.7, introRise: 0.6, introFade: 0.85,   // 出场：从头到尾的时间差、每件的时长、升起高度、淡入占前多少
};
const TUNE = { ...DEF };
// 一种颜色 → 这一档的最亮（顶面）和最暗（背光面）：在 sRGB 里按饱和度、亮度调；暗面 = 亮面乘一个比例，再往冷色偏一点
const _hsl = {}, COOL = lin('#151a36');
function tint(hex) {
  const c = new THREE.Color(hex); c.getHSL(_hsl, THREE.SRGBColorSpace);
  return c.setHSL(_hsl.h, clamp(_hsl.s * TUNE.sat, 0, 1), clamp(_hsl.l * TUNE.light, 0, 1), THREE.SRGBColorSpace);
}
function setTone(name, hi, shade = TUNE.shade) {
  const lo = hi.clone().multiplyScalar(shade).lerp(COOL, TUNE.cool * 0.6);
  for (const M of [MAT[name], MATL[name]]) { M.uniforms.uLo.value.copy(lo); M.uniforms.uHi.value.copy(hi); }
}
function setGrad(name, stops, mul, shade, cool) {
  for (const M of [MAT[name], MATL[name]]) { const u = M.uniforms; stops.forEach((c, i) => u['uG' + i].value.copy(c)); u.uMul.value = mul; u.uShade.value = shade; u.uCool.value = cool; }
}
const setToneHex = (name, [a, b]) => { for (const M of [MAT[name], MATL[name]]) { M.uniforms.uLo.value.copy(lin(a)); M.uniforms.uHi.value.copy(lin(b)); } };
function refreshPalette() {
  if (TUNE.color) {
    for (let i = 0; i < 4; i++) { const h = tint(TUNE['c' + i]); setTone('c' + i, h); setTone('c' + i + 'm', h.clone().multiplyScalar(TUNE.mark)); }
    const o = tint(TUNE.out); setTone('out', o); setTone('outm', o.clone().multiplyScalar(TUNE.mark));
    setTone('scrOn', tint(TUNE.scr).multiplyScalar(TUNE.scrGlow), 0.55);
    const gs = [0, 1, 2, 3].map(i => tint(TUNE.outGrad ? TUNE['c' + i] : TUNE.out));
    setGrad('og', gs, 1, TUNE.shade, TUNE.cool * 0.6); setGrad('ogm', gs, TUNE.mark, TUNE.shade, TUNE.cool * 0.6);
    const b = lin(TUNE.base); setTone('ip', b, 0.3); setTone('ih', b.clone().multiplyScalar(0.55), 0.3); setTone('il', b.clone().multiplyScalar(0.12), 0.4);
  } else {
    setToneHex('ip', TONES.paper); setToneHex('ih', TONES.hi); setToneHex('il', TONES.lo);       // 关掉彩色 = 回到 v4 的黑白灰
    for (let i = 0; i < 4; i++) { setToneHex('c' + i, TONES.hi); setToneHex('c' + i + 'm', TONES.lo); }
    setToneHex('out', TONES.paper); setToneHex('outm', TONES.lo); setToneHex('scrOn', TONES.mid);
    const g = Array(4).fill(lin(TONES.paper[1])); setGrad('og', g, 1, 0.28, 0); setGrad('ogm', g, 0.3, 0.28, 0);
  }
  post.uniforms.uItemCut.value = TUNE.itemLine ? 1e9 : 50;
  HL_ITEM.value.set(TUNE.litGain, TUNE.litLift);
  VID_BRIGHT.value = TUNE.vidBright;
  // 卡片图标的颜色：五步沿着四层的颜色走一遍（第二步取紫和红的中间）
  { const cs = [TUNE.c0, '#' + lin(TUNE.c0).lerp(lin(TUNE.c1), 0.5).getHexString(), TUNE.c1, TUNE.c2, TUNE.c3]; STEPS.forEach((st, i) => CARDS[st.id].el.style.setProperty('--acc', cs[i])); }
  for (let i = 0; i < 4; i++) cardsEl.style.setProperty('--l' + i, TUNE['c' + i]);     // 卡片演示里的四层颜色
  for (const d of devs) d.film.video.defaultPlaybackRate = d.film.video.playbackRate = TUNE.filmRate;
  // 机器：soft = 原色乘一点加一点；white = 点亮时换成 v4 那档近白
  const white = TUNE.mLit === 'white';
  HL_MACH.value.set(white ? 0 : TUNE.mGain, white ? 0 : TUNE.mLift);
  for (const k of Object.keys(TONES)) { const [a, b] = TONES[white ? 'lit' : k]; MATL[k].uniforms.uLo.value.copy(lin(a)); MATL[k].uniforms.uHi.value.copy(lin(b)); }
  const iu = INTRO_U.uIntro.value; iu.y = TUNE.introSpan; iu.z = TUNE.introDur; iu.w = TUNE.introRise; INTRO_U.uFadeEnd.value = TUNE.introFade;
  post.uniforms.uLine.value.set(TUNE.line); post.uniforms.uLineLit.value.set(TUNE.lineLit); post.uniforms.uLineAmt.value = TUNE.lineAmt;
}
// 法线 + 零件编号 + 深度（给描边用）。法线压成两个分量（八面体编码），空出一个通道放零件编号：
// 编号变了就画线，所以同一个曲面上的不同零件（企鹅的面罩、肚皮和身体）也有分界线，而不是只靠明暗
// 护目镜表情：表情图集 16 列 × 10 行（Blender 工程里那张），按表情编号取格子；表情的白色笔画在描边时也算一个“零件”，所以会被线勾出来
const ATLAS = { value: null };
const ND_MAT = new THREE.ShaderMaterial({
  uniforms: { ...INTRO_U, uId: { value: 0 }, uAtlas: ATLAS, uCell: { value: new THREE.Vector2() }, uMark: { value: 0 } },
  vertexShader: SKIN_VS('varying float vZ;'),
  fragmentShader: `uniform float uId; varying vec3 vN; varying float vZ; varying vec2 vUv; varying float vRev; ${MARK_GLSL}
  vec2 oct(vec3 n) { n /= abs(n.x) + abs(n.y) + abs(n.z); return n.z >= 0.0 ? n.xy : (1.0 - abs(n.yx)) * vec2(n.x >= 0.0 ? 1.0 : -1.0, n.y >= 0.0 ? 1.0 : -1.0); }
  void main() {
    if (vRev < 0.005) discard;
    float id = abs(uId) + markAt(vUv) * 0.0006;           // 编号为负 = 这个零件正被点亮（描边换高亮线色）
    gl_FragColor = vec4(oct(normalize(vN) * (gl_FrontFacing ? 1.0 : -1.0)), uId < 0.0 ? -id : id, vZ);
  }`,
  side: THREE.DoubleSide,
});
let partSeq = 0;
// 每个零件渲染前：出场期间写它的出场参数；描边那一遍写它的编号（点亮的取负）
function setNdId(r, sc, cam, geo, material) {
  const ud = this.userData;
  if (INTRO.live || INTRO.flush > 0) {
    const v = INTRO_U.uRv.value;
    if (ud.pg) v.set(2, ud.pg.fade, 0);
    else if (ud.grow) v.set(1, 0, ud.grow);
    else v.set(0, lineT((ud.top || this).position), 1);
    material.uniformsNeedUpdate = true;
  }
  if (!this.parent || scene.overrideMaterial !== ND_MAT) return;
  const u = ND_MAT.uniforms; u.uId.value = ud.ndId * (litSet.has(this) ? -1 : 1);
  u.uMark.value = ud.cell ? 1 : 0; if (ud.cell) u.uCell.value.copy(ud.cell);
  ND_MAT.uniformsNeedUpdate = true;
}

// ───────────────────────── 几何小工具 ─────────────────────────
const all = [];           // 所有实心零件
const root = new THREE.Group(); scene.add(root);
function P(geo, tone, parent, x = 0, y = 0, z = 0, part) {
  const m = new THREE.Mesh(geo, MAT[tone]);
  m.position.set(x, y, z);
  m.userData = { tone, part: part ?? parent.userData?.part, ndId: (++partSeq % 997 + 1) / 1000 };
  m.onBeforeRender = setNdId;
  (parent || root).add(m); all.push(m);
  return m;
}
const G = (parent, part, x = 0, y = 0, z = 0) => { const g = new THREE.Group(); g.position.set(x, y, z); g.userData.part = part ?? parent?.userData?.part; (parent || root).add(g); return g; };
const box = (w, h, d, r = 0.03) => r > 0 ? new RoundedBoxGeometry(w, h, d, 2, Math.min(r, w / 2, h / 2, d / 2)) : new THREE.BoxGeometry(w, h, d);
// 底面贴着 y=0 的盒子：方便“一样坐在另一样上面”
const boxUp = (w, h, d, r) => box(w, h, d, r).translate(0, h / 2, 0);
const cyl = (r, h, seg = 28, r2 = r) => new THREE.CylinderGeometry(r, r2, h, seg).translate(0, h / 2, 0);
const cylZ = (r, len, seg = 28) => new THREE.CylinderGeometry(r, r, len, seg).rotateX(Math.PI / 2);
const cylX = (r, len, seg = 28) => new THREE.CylinderGeometry(r, r, len, seg).rotateZ(Math.PI / 2);

// ───────────────────────── 场景：一条拱形的传送带 ─────────────────────────
// 曲线在地面上（y=0），传送带顶面高 BELT.top。沿曲线用“弧长比例 u”定位（0 起点 → 1 终点）
// 一个平缓的 S：在画面上从左往右横着走（世界里沿 (1,0,1) 方向），前半段往上拱、后半段往下（靠近读者）弯
const AX = V3(1, 0, 1).normalize(), BW = V3(1, 0, -1).normalize();
const CURVE = new THREE.CatmullRomCurve3(Array.from({ length: 41 }, (_, i) => { const a = -8.6 + i * 17.2 / 40; return AX.clone().multiplyScalar(a).addScaledVector(BW, 2.0 * Math.sin(Math.PI * (a + 8.6) / 8.6)); }), false, 'centripetal');
const LEN = CURVE.getLength();
const BELT = { top: 0.98, w: 1.5 };
// 工位等距：传送带一次往前走一格（0.16），三件东西隔一格放，所有工位同时干活
const U = { hopper: 0.03, write: 0.19, check: 0.35, gen: 0.51, press: 0.67, oven: 0.83, end: 1 };
const PITCH = 0.16, SLOTS = 7;     // 0 投料 1 写画布 2 检查 3 生成 4 时间线 5 渲染 6 出片
// 曲线上一点：位置、前进方向、左手方向（局部 z），以及把“局部 x = 前进方向”摆正的转角
function at(u) {
  const uc = clamp(u, 0, 1);
  const p = CURVE.getPointAt(uc), t = CURVE.getTangentAt(uc).setY(0).normalize();
  if (u !== uc) p.addScaledVector(t, (u - uc) * LEN);      // 两头之外沿切线延长（底座要伸出去一点）
  return { p, t, n: V3(-t.z, 0, t.x), rot: Math.atan2(-t.z, t.x) };
}
// 在曲线某处摆一组零件：局部 x 沿传送带，局部 z 横跨传送带（正方向 = 左手边）
function station(u, part, lat = 0, along = 0) {
  const f = at(u), g = G(null, part);
  g.position.copy(f.p).addScaledVector(f.n, lat).addScaledVector(f.t, along); g.rotation.y = f.rot;
  return g;
}
const xz3 = (v, y) => [v.x, y, v.z];
const sideOf = (u, lat, along = 0) => { const f = at(u); return f.p.clone().addScaledVector(f.n, lat).addScaledVector(f.t, along); };

// 沿曲线扫出一根矩形截面的长条（一整块网格，所以弯的地方不会断成一节节）
function sweep(w, y0, y1, off = 0, u0 = 0, u1 = 1, N = 160) {
  const pos = [], idx = [];
  const corners = [[-w / 2, y0], [w / 2, y0], [w / 2, y1], [-w / 2, y1]];
  const pts = []; for (let i = 0; i <= N; i++) pts.push(at(lerp(u0, u1, i / N)));
  for (let s = 0; s < 4; s++) {
    const [a, b] = [corners[s], corners[(s + 1) % 4]], base = pos.length / 3;
    for (const f of pts) for (const [l, y] of [a, b]) { const q = f.p.clone().addScaledVector(f.n, l + off); pos.push(q.x, y, q.z); }
    for (let i = 0; i < N; i++) { const k = base + i * 2; idx.push(k, k + 2, k + 1, k + 1, k + 2, k + 3); }
  }
  for (const [f, flip] of [[pts[0], true], [pts[N], false]]) {           // 两头的端面
    const base = pos.length / 3;
    for (const [l, y] of corners) { const q = f.p.clone().addScaledVector(f.n, l + off); pos.push(q.x, y, q.z); }
    idx.push(...(flip ? [base, base + 1, base + 2, base, base + 2, base + 3] : [base, base + 2, base + 1, base, base + 3, base + 2]));
  }
  const g = new THREE.BufferGeometry(); g.setAttribute('position', new THREE.Float32BufferAttribute(pos, 3)); g.setIndex(idx); g.computeVertexNormals();
  return g;
}

// 不要底座：机器和企鹅直接站在页面上（用户要求去掉底座）
// 传送带：机架、带面、两边挡条（都是沿曲线的整条），腿、两头滚筒，一节节横条（会走）
const slats = [];
{
  const g = G(null, null);
  P(sweep(BELT.w, 0.55, 0.9), 'mid', g);
  P(sweep(BELT.w - 0.2, 0.9, BELT.top - 0.01), 'lo', g);
  for (const s of [-1, 1]) P(sweep(0.07, 0.9, BELT.top + 0.09, s * (BELT.w / 2 - 0.04)), 'hi', g);
  const nLeg = Math.round(LEN / 1.7);
  for (let i = 0; i <= nLeg; i++) for (const s of [-1, 1]) { const f = at(lerp(0.01, 0.99, i / nLeg)); const m = P(boxUp(0.18, 0.55, 0.18, 0.03), 'lo', g); m.position.copy(f.p).addScaledVector(f.n, s * 0.6); m.rotation.y = f.rot; }
  for (const u of [0, 1]) { const f = at(u); const m = P(cylZ(0.2, BELT.w - 0.1).translate(0, 0.75, 0), 'hi', g); m.position.copy(f.p); m.rotation.y = f.rot; }
  const n = Math.round(LEN / 0.38);
  for (let i = 0; i < n; i++) { const m = P(boxUp(0.05, 0.02, BELT.w - 0.3, 0), 'mid', g); m.userData.d = i * LEN / n; slats.push(m); }
  g.traverse(o => { if (o.isMesh) o.userData.grow = 0.5; });     // 出场：传送带从起点一路长到终点
}
function placeSlats(off) {
  for (const m of slats) { const d = ((m.userData.d + off) % LEN + LEN) % LEN; const f = at(d / LEN); m.position.copy(f.p).setY(BELT.top - 0.01); m.rotation.y = f.rot; }
}

// 01 写画布：投料口（门架 + 漏斗 + 一摞需求卡）、Agent 机械臂、资料柜（四个抽屉 + 一摞手册）
{
  const g = station(U.hopper, 'write');
  for (const s of [-1, 1]) { P(boxUp(0.16, 2.6, 0.16, 0.03), 'mid', g, 0, 0, s * 1.05); P(boxUp(0.4, 0.1, 0.4, 0.03), 'lo', g, 0, 0, s * 1.05); }
  P(boxUp(0.3, 0.16, 2.3, 0.04), 'mid', g, 0, 2.45, 0);
  P(new THREE.CylinderGeometry(0.78, 0.26, 0.85, 32, 1, true).translate(0, 2.9, 0), 'hi', g);
  P(new THREE.TorusGeometry(0.78, 0.04, 8, 40).rotateX(Math.PI / 2).translate(0, 3.33, 0), 'hi', g);
  P(cyl(0.27, 0.18), 'lo', g, 0, 2.3, 0);
  for (let i = 0; i < 3; i++) { const c = P(boxUp(0.9, 0.04, 0.66, 0.01), 'paper', g, 0.05 * i - 0.05, 3.0 + i * 0.12, 0.05 * i); c.rotation.z = -0.5 + i * 0.25; c.rotation.x = 0.15 * (i - 1); }
}
// 两只 Agent 机械臂，传送带两侧各一只：后侧那只从资料柜取料，前侧那只直接画
function makeArm(side) {
  const A = { base: sideOf(U.write, side * 1.75), shoulderY: 1.3, L1: 1.55, L2: 1.45 };
  A.rest = sideOf(U.write, side * 0.9).setY(2.4); A.cur = A.rest.clone();
  const g = G(null, 'write'); g.position.copy(A.base);
  P(cyl(0.72, 0.18, 40), 'mid', g);
  for (let i = 0; i < 8; i++) { const a = i / 8 * Math.PI * 2; P(cyl(0.05, 0.04, 12), 'hi', g, Math.cos(a) * 0.6, 0.18, Math.sin(a) * 0.6); }
  A.yaw = G(g, 'write', 0, 0.18, 0);
  P(cyl(0.5, 0.2, 36), 'hi', A.yaw);
  P(boxUp(0.42, 0.95, 0.5, 0.08), 'mid', A.yaw, 0, 0.2, 0);
  A.sh = G(A.yaw, 'write', 0, A.shoulderY - 0.18, 0);
  P(cylX(0.27, 0.62), 'hi', A.sh);
  P(box(0.22, 0.24, A.L1, 0.07).translate(0, 0, A.L1 / 2), 'mid', A.sh);
  A.el = G(A.sh, 'write', 0, 0, A.L1);
  P(cylX(0.2, 0.5), 'hi', A.el);
  P(box(0.17, 0.19, A.L2, 0.06).translate(0, 0, A.L2 / 2), 'mid', A.el);
  A.wr = G(A.el, 'write', 0, 0, A.L2);
  P(new THREE.SphereGeometry(0.15, 20, 12), 'hi', A.wr);
  A.head = G(A.wr, 'write');
  P(cylZ(0.11, 0.34).translate(0, 0, 0.2), 'mid', A.head);
  P(new THREE.ConeGeometry(0.08, 0.2, 20).rotateX(Math.PI / 2).translate(0, 0, 0.46), 'hi', A.head);
  return A;
}
const ARMS = [makeArm(-1), makeArm(1)];
const drawers = [];
{
  const g = station(U.write, 'write', -2.25, -1.75);     // 机械臂左边（靠投料口那侧），抽屉朝前
  P(boxUp(1.7, 1.5, 1.0, 0.05), 'mid', g);
  P(boxUp(1.8, 0.08, 1.1, 0.03), 'hi', g, 0, 1.5, 0);
  for (let i = 0; i < 4; i++) {
    const d = G(g, 'write', (i % 2 ? 0.4 : -0.4), 0.18 + Math.floor(i / 2) * 0.64, 0.5);
    P(boxUp(0.74, 0.54, 0.7, 0.03), 'hi', d, 0, 0, -0.33);
    P(boxUp(0.26, 0.06, 0.08, 0.02), 'paper', d, 0, 0.32, 0.04);
    d.userData.z0 = 0.5; drawers.push(d);
  }
  for (let i = 0; i < 3; i++) P(boxUp(0.14, 0.6 - i * 0.06, 0.46, 0.02), i === 1 ? 'paper' : 'hi', g, -0.55 + i * 0.17, 1.58, 0);
  const b = P(boxUp(0.14, 0.54, 0.44, 0.02), 'lo', g, -0.06, 1.58, 0); b.rotation.z = -0.38;
}

// 02 / 04 检查门：门架，横梁下一排探针（扫的时候依次落下），顶上一盏灯
function gate(u, nPins, part) {
  const g = station(u, part);
  for (const s of [-1, 1]) { P(boxUp(0.24, 2.3, 0.24, 0.05), 'mid', g, 0, 0.55, s * 1.0); P(boxUp(0.44, 0.1, 0.44, 0.03), 'lo', g, 0, 0.55, s * 1.0); }
  P(boxUp(0.5, 0.26, 2.3, 0.06), 'mid', g, 0, 2.6, 0);
  P(boxUp(0.36, 0.06, 2.0, 0.02), 'hi', g, 0, 2.54, 0);
  const pins = [], two = nPins > 24, n = two ? nPins / 2 : nPins;
  for (let i = 0; i < nPins; i++) {
    const row = two ? i % 2 : 0, k = two ? Math.floor(i / 2) : i;
    const p = P(boxUp(0.035, 0.34, 0.035, 0).translate(0, -0.34, 0), 'hi', g, two ? (row - 0.5) * 0.12 : 0, 2.54, -0.85 + k * 1.7 / (n - 1));
    p.userData.y0 = 2.54; pins.push(p);
  }
  P(cyl(0.16, 0.12, 24), 'lo', g, 0, 2.86, 0);
  P(new THREE.SphereGeometry(0.14, 20, 10, 0, Math.PI * 2, 0, Math.PI / 2), 'hi', g, 0, 2.98, 0);
  return { g, pins, top: sideOf(u, 0).setY(3.1) };
}
const G1 = gate(U.check, 36, 'check');

// 03 生成素材：传送带旁的生成塔（三层：图像 / 视频 / 音频），后面虚线框 = 外部模型服务，三根线缆连过去
const GEN = sideOf(U.gen, -2.25);
{
  const t = station(U.gen, 'gen', -2.25);
  P(boxUp(1.5, 0.14, 1.2, 0.04), 'lo', t);
  for (let i = 0; i < 3; i++) {
    P(boxUp(1.3, 0.56, 1.05, 0.06), i === 1 ? 'hi' : 'mid', t, 0, 0.16 + i * 0.64, 0);
    for (let k = 0; k < 4; k++) P(boxUp(0.16, 0.05, 0.02, 0), 'lo', t, -0.4 + k * 0.22, 0.38 + i * 0.64, 0.53);
    P(cylZ(0.08, 0.5).translate(0, 0.44 + i * 0.64, -0.7), 'hi', t);
  }
  P(cyl(0.34, 0.12, 28), 'hi', t, 0, 2.08, 0);
  P(new THREE.TorusGeometry(0.3, 0.04, 8, 32).rotateX(Math.PI / 2).translate(0, 2.22, 0), 'mid', t);
}
const extBox = (() => {
  const g = station(U.gen, 'gen', -4.9);
  const l = new THREE.LineSegments(new THREE.EdgesGeometry(new THREE.BoxGeometry(2.6, 1.9, 1.5).translate(0, 0.95, 0)), new THREE.LineDashedMaterial({ color: 0x7a7a82, dashSize: 0.14, gapSize: 0.1 }));
  l.computeLineDistances(); l.layers.set(1); g.add(l);
  for (let i = 0; i < 3; i++) {
    const e = new THREE.LineSegments(new THREE.EdgesGeometry(new THREE.BoxGeometry(0.55, 0.9 + i * 0.2, 0.55).translate(-0.8 + i * 0.8, 0.45 + i * 0.1, 0)), new THREE.LineBasicMaterial({ color: 0x4a4a52 }));
    e.layers.set(1); g.add(e);
  }
  const cg = G(null, 'gen'), f = at(U.gen);
  for (let i = 0; i < 3; i++) {
    const a = GEN.clone().addScaledVector(f.n, -0.95).setY(0.44 + i * 0.64);
    const b = sideOf(U.gen, -4.15, -0.8 + i * 0.8).setY(0.5 + i * 0.25);
    const c = new THREE.CatmullRomCurve3([a, a.clone().lerp(b, 0.5).setY(Math.min(a.y, b.y) - 0.25), b]);
    P(new THREE.TubeGeometry(c, 16, 0.035, 8), 'lo', cg).userData.grow = 0.5;
  }
  return l;
})();

// 04 排成时间线：门架 + 两根会转的辊子 + 21 根探针
const G2 = gate(U.press, 21, 'timeline');
const rollers = [], ROLLER_Y = 1.66, ROLLER_LOW = 1.22;   // 压辊平时的高度、压下去的高度（压到托盘四层画布的顶上）
let rollerY = ROLLER_Y, rollSpin = 0;
for (const dx of [-0.32, 0.32]) {
  const r = P(cylZ(0.2, 1.9, 24), 'hi', G2.g, dx, 1.66, 0); rollers.push(r);
  for (let k = 0; k < 6; k++) { const a = k / 6 * Math.PI * 2; P(box(0.03, 0.03, 1.9, 0), 'lo', r, Math.cos(a) * 0.2, Math.sin(a) * 0.2, 0); }
}

// 05 渲染出片：渲染炉（顶板 + 两侧墙，带子穿过；观察窗、两只旋钮、两根烟囱、5 盏检查灯），终点前方一块屏
const ovenLamps = [], CHIMNEYS = [];
let ovenWin, OVEN_G;
{
  const g = OVEN_G = station(U.oven, 'render');
  P(boxUp(1.9, 0.4, 2.5, 0.08), 'mid', g, 0, 2.15, 0);
  for (const s of [-1, 1]) P(boxUp(1.9, 1.3, 0.28, 0.06), 'mid', g, 0, 0.85, s * 1.11);
  P(boxUp(1.7, 0.1, 2.3, 0.03), 'lo', g, 0, 2.05, 0);
  // 观察窗开在朝读者的那面墙上（左手边）
  ovenWin = P(boxUp(0.9, 0.55, 0.04, 0.03), 'lo', g, -0.2, 1.25, 1.27);
  P(boxUp(1.04, 0.69, 0.03, 0.04), 'hi', g, -0.2, 1.18, 1.255);
  for (const dy of [1.65, 1.2]) P(cylZ(0.11, 0.08), 'hi', g, 0.58, dy, 1.29);
  // 两根烟囱：各自一组，转轴在根部，能伸缩（帽子坐在管子顶上跟着走）
  [-0.45, 0.2].forEach((dx, i) => {
    const cg = G(g, 'render', dx, 2.55, -0.6);
    CHIMNEYS.push({ pipe: P(cyl(0.13, 0.75, 20), 'hi', cg), cap: P(cyl(0.17, 0.08, 20), 'mid', cg, 0, 0.75, 0), ph: i * Math.PI });
  });
  for (let i = 0; i < 5; i++) ovenLamps.push(P(new THREE.SphereGeometry(0.09, 16, 8, 0, Math.PI * 2, 0, Math.PI / 2), 'hi', g, -0.6 + i * 0.3, 2.55, 0.95));
}
// ── 渲染炉在干活时：炉子左右两头的口子里不时蹦出几根小细纸带（四层的四种颜色，不描边），往上抛、打着转，
//    到最高点就缩没——不落到传送带上，只是让人知道炉子里有东西在忙。出炉那一下从出口多蹦几根。
//    烟囱：闲着时一高一低慢慢起伏，干活时一伸一缩地泵 ──
// 一根小纸带：又细又短，略弯成一道弧、带一点扭（转起来时一闪一闪地反光），不是螺旋
function stripGeo(k) {
  const gm = new THREE.PlaneGeometry(0.04, 0.34 + k * 0.05, 1, 8), pa = gm.attributes.position;
  for (let i = 0; i < pa.count; i++) {
    const x = pa.getX(i), y = pa.getY(i), a = y * (2 + k);       // 沿长度扭一点
    pa.setXYZ(i, x * Math.cos(a), y, x * Math.sin(a) + 0.35 * y * y * (k % 2 ? 1 : -1));     // 弯成一道浅弧
  }
  gm.computeVertexNormals(); return gm;
}
const RIBBON_GEOS = [0, 1, 2].map(stripGeo);
const ribbons = Array.from({ length: 30 }, (_, i) => {
  const m = P(RIBBON_GEOS[i % 3], 'c' + (i % 4), null, 0, -50, 0, 'render');
  m.visible = false; m.userData.ndId += 100; m.userData.noFrame = true;      // 不描边；取景时不算它
  return { m, v: V3(), w: V3(), age: 0, die: -1, s: 1 };
});
let ribbonK = 0, ovenBusyW = 0, spillAcc = 0;
const _rv = V3(), _rd = V3();
// 从口子上（x = ±0.95，口子高 0.98–2.05）往外上方抛：side = +1 出口（下游）、−1 进口。就从口子边上起飞，免得往上飞时穿过炉顶
function spillRibbon(side, power = 1) {
  const r = ribbons[ribbonK++ % ribbons.length], z = (Math.random() * 2 - 1) * 0.55;
  r.m.position.copy(OVEN_G.localToWorld(_rv.set(side * (0.98 + Math.random() * 0.08), 1.2 + Math.random() * 0.55, z)));
  _rd.set(side * (0.8 + Math.random() * 0.7), (3.0 + Math.random() * 0.9) * power, z * 0.5 + (Math.random() - 0.5) * 0.4).applyQuaternion(OVEN_G.quaternion);
  r.v.copy(_rd);
  r.w.set((Math.random() - 0.5) * 16, (Math.random() - 0.5) * 12, (Math.random() - 0.5) * 16);
  r.m.rotation.set(Math.random() * 6, Math.random() * 6, Math.random() * 6);
  r.age = 0; r.die = -1; r.s = 0.85 + Math.random() * 0.35; r.m.visible = true;
}
function ribbonBurst(n = 5) { if (REDUCED) return; for (let i = 0; i < n; i++) spillRibbon(1, 1.1); }     // 出炉：从出口多蹦几根
function updateOven(dt) {
  if (REDUCED) return;
  const busy = !INTRO.live && pool.some(it => it.vis && Math.abs(it.d / LEN - U.oven) < 0.05);
  ovenBusyW += ((busy ? 1 : 0) - ovenBusyW) * (1 - Math.exp(-5 * dt));
  const W = ovenBusyW, TAU = Math.PI * 2;
  for (const c of CHIMNEYS) {
    c.ph += dt * TAU * lerp(0.55, 2.3, W);
    const sn = Math.sin(c.ph);
    const pump = lerp(0.5 + 0.5 * sn, Math.pow(Math.max(0, sn), 1.5), W);
    const sy = 1 + lerp(0.07, 0.32, W) * pump, sq = 1 - 0.3 * (sy - 1);
    c.pipe.scale.set(sq, sy, sq); c.cap.position.y = 0.75 * sy; c.cap.scale.setScalar(1 + 0.3 * (sy - 1));
  }
  // 炉子里有东西：不时蹦出来（每秒约 4 根），左右两头轮流
  if (busy) { spillAcc += dt * 4; while (spillAcc >= 1) { spillAcc -= 1; spillRibbon(ribbonK % 2 ? 1 : -1); } } else spillAcc = 0;
  for (const r of ribbons) {
    if (!r.m.visible) continue;
    r.age += dt;
    r.v.y -= 5.5 * dt; r.v.multiplyScalar(Math.exp(-0.6 * dt));
    r.m.position.addScaledVector(r.v, dt);
    r.m.rotation.x += r.w.x * dt; r.m.rotation.y += r.w.y * dt; r.m.rotation.z += r.w.z * dt;
    if (r.die < 0 && r.v.y < 0.4) r.die = 0;            // 快到最高点：开始缩没
    if (r.die >= 0) { r.die += dt; if (r.die > 0.2) { r.m.visible = false; continue; } }
    const k = Math.min(r.age / 0.06, 1) * (r.die >= 0 ? 1 - sstep(0, 0.2, r.die) : 1);
    r.m.scale.setScalar(Math.max(0.001, r.s * k));
  }
}
// 出片：终点前方不放台子，成片的载体直接从地上弹出来，电脑和手机轮流换
// 载体斜着摆：一半朝读者、一半朝来料的传送带，不正对镜头
const OUT = (() => { const f = at(1); return { p: f.p.clone().addScaledVector(f.t, 2.4), rot: f.rot }; })();
// 出场用：一个位置在线上的哪儿（0 投料口 → 1 屏幕），沿主方向 AX 投影
{ const A = at(0).p.dot(AX) - 0.4, B = OUT.p.dot(AX); INTRO_U.uAx.value.set(AX.x, AX.z, A, B - A); }
const lineT = p => { const a = INTRO_U.uAx.value; return clamp((p.x * a.x + p.z * a.y - a.z) / a.w, 0, 1); };
const introK = t => { const u = INTRO_U.uIntro.value, r = clamp((INTRO.t - 0.2 - t * u.y) / u.z, 0, 1); const e = clamp(r / INTRO_U.uFadeEnd.value, 0, 1); return e * e * (3 - 2 * e); };
const DEV_S = +(QS.get('devs') || 1.5);
const DEV_YAW = (() => { const f = at(1), toCam = V3(-1, 0, 1).normalize(), toBelt = f.t.clone().negate(); const d = toCam.add(toBelt.multiplyScalar(0.8)).normalize(); return Math.atan2(d.x, d.z); })();
// 播放符号：圆角片 + 三角 + 两排齿孔（像一格胶片）。屏幕上放一个，飞来飞去的“成片”也用它
const TRI = r => new THREE.CylinderGeometry(r, r, 0.05, 3).rotateX(Math.PI / 2).rotateZ(Math.PI / 2);
function playIcon(parent, x, y, z, s) {
  const g = G(parent, 'render', x, y, z); g.scale.setScalar(s);
  P(TRI(0.32), 'white', g, 0.06, 0, 0.02);
  P(box(1.6, 0.05, 0.02, 0.01), 'ih', g, 0, -0.62, 0);
  P(box(0.55, 0.07, 0.03, 0.02), 'out', g, -0.52, -0.62, 0.01);
  g.visible = false; return g;
}
function device(kind) {
  const g = G(null, 'render'); g.position.copy(OUT.p).setY(0); g.rotation.y = DEV_YAW;   // 不要台子：屏直接立在地上
  g.scale.setScalar(DEV_S);       // 电脑和手机整体放大（v6：1.5 倍，放的是真片子，要看得清）
  const d = { kind, g, inner: G(g, 'render') };
  if (kind === 'monitor') {
    P(boxUp(1.1, 0.06, 0.7, 0.03), 'mid', d.inner, 0, 0, -0.1);
    P(cyl(0.07, 0.95, 16), 'hi', d.inner, 0, 0.06, -0.1);
    P(boxUp(0.42, 0.14, 0.12, 0.04), 'mid', d.inner, 0, 0.9, -0.1);
    P(box(3.5, 2.0, 0.12, 0.08).translate(0, 2.0, 0), 'mid', d.inner);
    d.screen = P(box(3.3, 1.82, 0.02, 0.04).translate(0, 2.0, 0.07), 'lo', d.inner);
    P(boxUp(0.5, 0.04, 0.02, 0.01), 'hi', d.inner, 0, 1.03, 0.065);
    d.play = playIcon(d.inner, 0, 2.0, 0.085, 1);
  } else {
    // 手机放大：高 3.4，和电脑屏差不多高
    P(boxUp(1.4, 0.1, 1.0, 0.05), 'mid', d.inner, 0, 0, 0);
    P(boxUp(1.4, 0.22, 0.2, 0.05), 'hi', d.inner, 0, 0.1, 0.32);
    const ph = G(d.inner, 'render', 0, 0.12, 0.14); ph.rotation.x = -0.12;
    P(box(1.8, 3.4, 0.16, 0.24).translate(0, 1.72, 0), 'mid', ph);
    d.screen = P(box(1.6, 3.06, 0.02, 0.18).translate(0, 1.72, 0.09), 'lo', ph);
    P(boxUp(0.46, 0.07, 0.02, 0.03), 'lo', ph, 0, 3.2, 0.09);
    d.play = playIcon(ph, 0, 1.72, 0.1, 0.8);
  }
  return d;
}
// 屏幕上放真的成片，转成长边 640、取前 20 秒（不到 20 秒的取整条）、无声，放在 media/。来源：muse-studio 仓库 site/assets/launch 的样片
// （耳机、面膜、护发精华、玻璃茶具、随行杯）和首屏片墙上的片子（零食、彩妆、眼镜商品、开箱、城市漫游）。
// 选的都是写实的商品广告：不放卡通片，也不用复刻真实品牌的那几条。电脑放横屏，手机放竖屏，每来一件成片换下一条；
// 手机上相邻两条的画风错开。片名和首屏片墙上同一条片子的叫法一致（随行杯、面膜不在片墙上）
const FILMS = {
  monitor: [['snacks', ['零食', 'Snacks']], ['headphones', ['头戴式耳机', 'Over-ear headphones']], ['mask', ['水润面膜', 'Hydrating sheet mask']]],
  phone: [['luxury', ['护发精华', 'Hair care essence']], ['cosmetics', ['彩妆', 'Cosmetics']], ['tea', ['玻璃茶具', 'Glass tea set']], ['eyewear', ['眼镜商品', 'Eyewear']],
    ['selfie', ['车里的随行杯', 'Travel mug in the car']], ['unboxing', ['开箱', 'Product unboxing']], ['city', ['城市漫游', 'City roam']]],
};
const VID_BRIGHT = { value: 0.92 };
// 视频不走明暗档：原样贴上（按 sRGB 解码回线性），按“铺满裁切”取中间，圆角和屏幕对上；高亮、出场淡入和别的零件一样
const VID_FS = `uniform sampler2D uMap; uniform vec4 uCrop; uniform vec2 uSize, uHL; uniform float uRad, uLit, uBright, uFadeEnd; uniform vec3 uBg;
varying vec2 vUv; varying float vRev;
vec3 toLin(vec3 c) { return mix(c / 12.92, pow((c + 0.055) / 1.055, vec3(2.4)), step(0.04045, c)); }
void main() {
  if (vRev < 0.005) discard;
  vec2 p = (vUv - 0.5) * uSize, q = abs(p) - (uSize * 0.5 - uRad);
  if (length(max(q, 0.0)) > uRad) discard;
  vec3 c = toLin(texture2D(uMap, vUv * uCrop.xy + uCrop.zw).rgb) * uBright;
  c = mix(c, c * (1.0 + uHL.x) + uHL.y, uLit);
  float f = smoothstep(0.0, uFadeEnd, vRev);
  gl_FragColor = vec4(mix(uBg, c, f), f);
}`;
function filmScreen(d, parent, w, h, x, y, z) {
  const video = document.createElement('video');
  video.muted = true; video.loop = true; video.playsInline = true; video.preload = 'auto';
  video.crossOrigin = 'anonymous';        // 首页片源在 COS，贴图要能读入像素
  video.defaultPlaybackRate = video.playbackRate = TUNE.filmRate;      // 1.5 倍速：换 src 时会回到 defaultPlaybackRate，所以两个都设
  video.setAttribute('muted', ''); video.setAttribute('playsinline', '');
  const tex = new THREE.VideoTexture(video); tex.colorSpace = THREE.NoColorSpace; tex.minFilter = THREE.LinearFilter; tex.generateMipmaps = false;
  const mat = new THREE.ShaderMaterial({
    uniforms: { ...INTRO_U, uMap: { value: tex }, uCrop: { value: new THREE.Vector4(1, 1, 0, 0) }, uSize: { value: new THREE.Vector2(w, h) }, uRad: { value: 0.02 }, uLit: { value: 0 }, uHL: HL_ITEM, uBright: VID_BRIGHT },
    vertexShader: TONE_VS, fragmentShader: VID_FS,
  });
  const mesh = P(new THREE.PlaneGeometry(w, h), 'lo', parent, x, y, z);
  mesh.material = mat; mesh.userData.baseMat = mat; mesh.userData.ndId += 100;     // 画面里不描边（和工件一样按“只有颜色”处理）
  mesh.visible = false;
  video.addEventListener('loadedmetadata', () => {      // 铺满：画面比屏宽就裁两边，比屏高就裁上下
    const va = video.videoWidth / video.videoHeight, pa = w / h, c = mat.uniforms.uCrop.value;
    if (va > pa) c.set(pa / va, 1, (1 - pa / va) / 2, 0); else c.set(1, va / pa, 0, (1 - va / pa) / 2);
  });
  d.film = { video, tex, mat, mesh, stillTex: null, still: false, aspect: w / h, i: -1, on: false, ready: false, tok: 0 };
}
// 跨域片源没有 CORS 头时 WebGL 读不到视频像素，改用首页同一条片子的本地定帧贴图。
function useVideoFrame(f) {
  f.still = false;
  f.mat.uniforms.uMap.value = f.tex;
}
function loadStill(f, src, onFail) {
  const token = ++f.tok;
  f.still = true;
  new THREE.TextureLoader().load(src, tex => {
    if (token !== f.tok) { tex.dispose(); return; }
    tex.colorSpace = THREE.NoColorSpace; tex.minFilter = THREE.LinearFilter; tex.generateMipmaps = false;
    const va = tex.image.width / tex.image.height, pa = f.aspect, c = f.mat.uniforms.uCrop.value;
    if (va > pa) c.set(pa / va, 1, (1 - pa / va) / 2, 0); else c.set(1, va / pa, 0, (1 - va / pa) / 2);
    f.stillTex?.dispose();
    f.stillTex = tex;
    f.mat.uniforms.uMap.value = tex;
    f.ready = true;
  }, undefined, () => {
    if (token !== f.tok) return;
    f.still = false;
    f.mat.uniforms.uMap.value = f.tex;
    f.ready = false;
    onFail?.();
  });
}
const devs = [device('monitor'), device('phone')];
filmScreen(devs[0], devs[0].inner, 3.26, 1.78, 0, 2.0, 0.083);
filmScreen(devs[1], devs[1].screen.parent, 1.54, 2.94, 0, 1.71, 0.103);
let pinnedFilm = null;          // 「看制作流程」带来的首页影片：{ src, poster, name, device, still }
const nextFilm = d => pinnedFilm && pinnedFilm.device === d.kind
  ? [pinnedFilm.still ? FILMS[d.kind][0][0] : pinnedFilm.src, pinnedFilm.name]
  : FILMS[d.kind][(d.film.i + 1) % FILMS[d.kind].length];
// 换片时贴图里还留着上一条的最后一帧：新片子真正出第一帧之前不显示画面（只露黑屏），否则会先闪一下上一条
function armReady(f) {
  const tok = ++f.tok; f.ready = false;
  const done = () => { if (tok !== f.tok || f.ready) return; f.ready = true; f.tex.needsUpdate = true; };
  if (f.video.requestVideoFrameCallback) f.video.requestVideoFrameCallback(done);
  else f.video.addEventListener('loadeddata', done, { once: true });
  setTimeout(done, 1500);       // 兜底：迟迟不出帧（比如被浏览器拦了自动播放）也别一直黑着
}
const filmSrc = file => new URL(`media/${file}.mp4`, import.meta.url).href;
const filmURL = file => /^https?:\/\//.test(file) ? file : filmSrc(file);
function showFilm(d) {         // 成片飞进这块屏：换下一条样片，从头放
  const f = d.film, [file] = nextFilm(d), pinned = pinnedFilm?.device === d.kind;
  if (pinnedFilm?.device === d.kind && pinnedFilm.still) {
    f.ready = true; f.on = true; return;
  }
  useVideoFrame(f);
  if (!pinned) f.i = (f.i + 1) % FILMS[d.kind].length;
  const src = filmURL(file);
  if (f.video.src !== src) f.video.src = src;
  f.video.currentTime = 0; armReady(f); f.video.play().catch(() => { });
  f.on = true;
}
// 收起时暂停，并且顺手把下一条先载好、停在第一帧：下次弹出来时马上就有画面
function hideFilm(d) {
  const f = d.film; f.on = false; f.ready = false; f.tok++; f.mesh.visible = false;
  if (pinnedFilm?.device === d.kind && pinnedFilm.still) return;
  f.video.pause();
  const src = filmURL(nextFilm(d)[0]);
  if (f.video.src !== src) { f.video.src = src; f.video.load(); }
}
// 首页每打开一部片子都会接到这里（见 Theater）：按画幅钉在对应屏幕上。
// 同源片源直接播同一条视频；跨域片源（COS）并不总有跨域许可，带跨域去请求会在控制台报错，所以一律用首页同一条
// 片子的定帧贴图。视频出不了画面就退回定帧，定帧也没有时退回本地样片，屏幕不会一直黑着。
function pinVideo(f, onFail) {
  const tok = ++f.tok; f.ready = false;
  let settled = false;
  const fail = () => { if (settled || tok !== f.tok) return; settled = true; onFail(); };
  const done = () => { if (tok !== f.tok || f.ready) return; f.ready = true; f.tex.needsUpdate = true; settled = true; };
  if (f.video.requestVideoFrameCallback) f.video.requestVideoFrameCallback(done);
  else f.video.addEventListener('loadeddata', done, { once: true });
  f.video.addEventListener('error', fail, { once: true });
  setTimeout(fail, 2500);        // 迟迟不出第一帧就换退路
}
function setFilm(film) {
  if (!film?.video) return;
  const pin = pinnedFilm = {
    src: film.video, poster: film.poster,
    name: [film.name || '当前影片', film.nameEn || film.name || 'Current film'],
    device: film.portrait ? 'phone' : 'monitor', still: false,
  };
  ROOT.dataset.film = film.id;
  const d = devs.find(item => item.kind === pin.device) ?? devs[0];
  const f = d.film;
  const local = () => {           // 退回本地样片：不再钉住
    if (pinnedFilm !== pin) return;
    pinnedFilm = null; delete ROOT.dataset.film;
    f.tok++; f.still = false; useVideoFrame(f); f.i = -1;
    if (sceneUp) showFilm(d);
  };
  const still = () => {           // 退回定帧
    if (pinnedFilm !== pin) return;
    if (!pin.poster) return local();
    pin.still = true;
    loadStill(f, filmURL(pin.poster), local);
  };
  if (new URL(film.video, location.href).origin !== location.origin) return still();
  useVideoFrame(f);
  const src = filmURL(pin.src);
  if (f.video.src !== src) { f.video.src = src; f.video.load(); }
  f.video.currentTime = 0; pinVideo(f, still);
  if (sceneUp) {               // 场景已经起来就立刻切到对应屏幕，并一直保持它，别又被动画换走
    devs.forEach(item => { item.g.visible = item === d; });
    devCur = devs.indexOf(d);
    d.inner.scale.setScalar(1);
    d.inner.position.y = 0;
    d.screen.userData.tone = 'ink';
    f.on = true;
    f.video.play().catch(() => { });
  }
}
let devCur = 1;          // 一开始两块屏都不在，第一件成片出来时电脑屏弹出
devs.forEach(d => { d.g.visible = false; });
const backOut = x => { x = clamp(x, 0, 1); const c1 = 1.9, c3 = c1 + 1; return 1 + c3 * Math.pow(x - 1, 3) + c1 * Math.pow(x - 1, 2); };
// 换屏：旧的往上升、缩没；新的从出口弹出来，带一点回弹
function* swapDevice() {
  const old = devs[devCur];
  const nw = pinnedFilm ? devs.find(item => item.kind === pinnedFilm.device) ?? devs[0] : devs[1 - devCur];
  if (old === nw) { old.g.visible = true; return; }
  devCur = devs.indexOf(nw);
  nw.g.visible = true; nw.inner.scale.set(1, 0.001, 1); nw.inner.position.y = 0; nw.play.visible = false; nw.screen.userData.tone = 'lo'; hideFilm(nw);
  yield* par(
    tween(0.4, k => { old.inner.position.y = k * 1.4; old.inner.scale.setScalar(Math.max(0.001, 1 - k)); }),
    (function* () { yield* wait(0.12); let t = 0; while (t < 0.5) { t += yield; const k = clamp(t / 0.5, 0, 1); nw.inner.scale.set(1, Math.max(0.001, backOut(k)), 1); } nw.inner.scale.set(1, 1, 1); })(),
  );
  old.g.visible = false; old.inner.position.y = 0; old.inner.scale.setScalar(1); hideFilm(old);
}

// 托盘（画布）：需求卡当底板，Agent 往上加四层；时间线：一条胶片。线上同时有三件，所以做一个小池子轮流用
const LANE_W = 0.115, LANE_Z = i => -0.1875 + i * 0.125;
const CLIPS = [      // 每条轨道上的片段 [起点, 长度]（沿胶片 -1.05 → 1.05）
  [[-1.05, 0.5], [-0.55, 0.66], [0.11, 0.4], [0.51, 0.54]],     // 镜头：一个接一个
  [[-0.92, 0.74], [0.16, 0.62]],                                // 角色
  [[-0.62, 0.26], [-0.12, 0.22], [0.42, 0.32]],                 // 特效：短的几段
  [[-1.05, 1.32], [0.27, 0.78]],                                // 声音：两段长的音乐
];
// 03 生成素材：素材回来、落到画布上时，画布顶层显出一张真的图——从落点往外一圈圈“显影”，边上带一圈暖光。
// 图用的是仓库里项目自己生成的成片的一帧（experiments/demos/c758272050ba7d01_kf2.jpg，出处见 site/assets/data/media-provenance.json，
// CC-BY-4.0；画面里没有人、没有字）：日落时的晚霞和山脊，裁成画布顶层的比例放在 media/gen-sunset.jpg
const GEN_TEX = new THREE.TextureLoader().load(new URL('media/gen-sunset.jpg', import.meta.url).href); GEN_TEX.colorSpace = THREE.NoColorSpace;
const GEN_FS = `uniform sampler2D uMap; uniform vec2 uSize, uHL; uniform float uRad, uLit, uReveal, uFadeEnd; uniform vec3 uBg;
varying vec2 vUv; varying float vRev;
vec3 toLin(vec3 c) { return mix(c / 12.92, pow((c + 0.055) / 1.055, vec3(2.4)), step(0.04045, c)); }
void main() {
  if (vRev < 0.005) discard;
  vec2 p = (vUv - 0.5) * uSize, q = abs(p) - (uSize * 0.5 - uRad);
  if (length(max(q, 0.0)) > uRad) discard;
  float r = length(p) / length(uSize * 0.5), e = uReveal * 1.25 - r;      // 从中间往外显：e > 0 的地方已经显出来
  if (e < 0.0) discard;
  vec3 c = toLin(texture2D(uMap, vUv).rgb);
  c += vec3(1.0, 0.55, 0.12) * smoothstep(0.14, 0.0, e) * (1.0 - smoothstep(0.85, 1.0, uReveal)) * 1.4;     // 显影的前沿一圈暖光，显完就收
  c = mix(c, c * (1.0 + uHL.x) + uHL.y, uLit);
  float f = smoothstep(0.0, uFadeEnd, vRev);
  gl_FragColor = vec4(mix(uBg, c, f), f);
}`;
function makeItem() {
  const tray = G(null, 'write'), strip = G(null, 'timeline'), layers = [], bars = []; tray.userData.item = strip.userData.item = true;
  P(boxUp(1.3, 0.05, 0.95, 0.015), 'ip', tray);
  for (const [sx, sz] of [[-1, -1], [1, -1], [-1, 1], [1, 1]]) P(cyl(0.025, 0.42, 10), 'ih', tray, sx * 0.55, 0.05, sz * 0.38);
  for (let i = 0; i < 4; i++) {
    const L = G(tray, 'write', 0, 0.13 + i * 0.09, 0);
    const c = 'c' + i, cm = c + 'm';      // 每层一种颜色，图案用同色更深的一档
    P(boxUp(1.12, 0.035, 0.8, 0.01), c, L);
    if (i === 0) P(boxUp(0.5, 0.012, 0.34, 0), cm, L, -0.2, 0.035, 0);
    if (i === 1) P(cyl(0.13, 0.012, 20), cm, L, 0.25, 0.035, -0.1);
    if (i === 2) for (let k = 0; k < 5; k++) P(cyl(0.04, 0.012, 8), cm, L, -0.4 + k * 0.2, 0.035, ((k * 7) % 5 - 2) * 0.12);
    if (i === 3) for (let k = 0; k < 9; k++) bars.push(P(boxUp(0.05, 0.012 + ((k * 5) % 4) * 0.012, 0.05, 0), cm, L, -0.42 + k * 0.1, 0.035, 0.22));
    L.userData.y0 = L.position.y;
    layers.push(L);
  }
  // 顶层上面平铺一张图（生成之后才显出来；图的上边朝传送带后侧，从镜头看是正的）
  const imgMat = new THREE.ShaderMaterial({ uniforms: { ...INTRO_U, uMap: { value: GEN_TEX }, uSize: { value: new THREE.Vector2(1.1, 0.78) }, uRad: { value: 0.02 }, uLit: { value: 0 }, uHL: HL_ITEM, uReveal: { value: 0 } }, vertexShader: TONE_VS, fragmentShader: GEN_FS });
  const img = P(new THREE.PlaneGeometry(1.1, 0.78), 'c3', layers[3], 0, 0.0375, 0); img.rotation.x = -Math.PI / 2;
  img.material = imgMat; img.userData.baseMat = imgMat; img.visible = false;
  // 时间线：四条轨道（从后往前：镜头、角色、特效、声音），颜色和画布的四层对上——压辊把四层压平、摊开，就成了这四条轨道
  P(boxUp(2.3, 0.03, 0.72, 0.01), 'ip', strip);
  CLIPS.forEach((row, i) => row.forEach(([x0, w]) => P(boxUp(w - 0.03, 0.022, LANE_W, 0.005), 'c' + i, strip, x0 + w / 2, 0.03, LANE_Z(i))));
  for (let k = 0; k < 14; k++) for (const s of [-1, 1]) P(boxUp(0.06, 0.01, 0.05, 0), 'il', strip, -1.04 + k * 0.16, 0.03, s * 0.3);
  // 成片：出炉后变成一团——中间一格“播放”胶片，外面一圈小颗粒绕着转；最后飞进屏幕
  const orb = G(null, 'render'), sym = G(orb, 'render'), motes = []; orb.userData.item = true;
  P(new RoundedBoxGeometry(0.8, 0.56, 0.07, 3, 0.07), 'og', sym);
  P(TRI(0.15), 'white', sym, 0.03, 0, 0.05);
  for (let k = 0; k < 5; k++) for (const sy of [-1, 1]) P(box(0.07, 0.05, 0.02, 0), 'ogm', sym, -0.3 + k * 0.15, sy * 0.21, 0.04);
  for (let i = 0; i < 16; i++) {      // 颗粒：四层的四种颜色轮着来
    const m = P(new THREE.OctahedronGeometry(0.035 + (i % 3) * 0.018), 'c' + (i % 4), orb);
    m.userData.o = { r: 0.55 + ((i * 37) % 10) / 30, sp: (1.4 + ((i * 13) % 7) / 5) * (i % 2 ? 1 : -1), ph: i * 2.39, tilt: ((i * 29) % 9) / 9 - 0.5 };
    motes.push(m);
  }
  orb.visible = false;
  tray.visible = strip.visible = false;
  // 工件的描边编号挪到 100 以上：描边那一遍据此认出“这是工件”，不给它画线
  for (const g of [tray, strip, orb]) g.traverse(o => { if (o.isMesh) o.userData.ndId += 100; });
  return { tray, strip, layers, bars, img, imgK: 0, orb, sym, motes, d: 0, y: null, mode: 'tray', nLayers: 0, vis: false, slot: 0, cached: false, stripS: 1, orbS: 0, fly: null };
}
const pool = Array.from({ length: 4 }, makeItem);
// 会动的小东西：送去生成的胶囊
const capsule = G(null, 'gen'), capsuleM = P(new THREE.CapsuleGeometry(0.12, 0.22, 6, 14), 'paper', capsule); capsule.visible = false;   // 去的时候是灰的请求，回来时带着素材的颜色
const arcPts = (a, b, h, n = 48) => { const c = a.clone().lerp(b, 0.5); c.y = Math.max(a.y, b.y) + h; return new THREE.QuadraticBezierCurve3(a, c, b).getPoints(n); };

const xz = v => [v.x, v.z];
// 妙妙鹅：模型、动作、扭头、表情、鼠标逗它都在 miaomiao.js（和首屏片场共用一份，模型只加载一次）。
// 这里只管它在流水线上的样子（灰阶明暗 + 描边，护目镜用表情图集）、站在哪、往哪走、盯着什么看
const { gltf: PENG_GLTF, atlas: ATLAS_TEX } = await loadMiaomiao();
ATLAS.value = ATLAS_TEX;
const PENG_TONE = [['Plumage', 'ink'], ['Bib', 'hi'], ['Beak', 'mid'], ['Display', 'paper']];
function visorMat() {
  const [a, b] = TONES.visor, [c, d] = TONES.paper;
  return new THREE.ShaderMaterial({
    uniforms: { uLo: { value: lin(a) }, uHi: { value: lin(b) }, uMLo: { value: lin(c) }, uMHi: { value: lin(d) }, uAtlas: ATLAS, uCell: { value: new THREE.Vector2() }, uMark: { value: 1 }, uLit: { value: 0 }, uHL: HL_MACH, ...INTRO_U },
    vertexShader: TONE_VS,
    fragmentShader: `uniform vec3 uLo, uHi, uMLo, uMHi, uBg; uniform float uLit, uFadeEnd; uniform vec2 uHL; varying vec3 vN; varying vec2 vUv; varying float vRev; ${MARK_GLSL}
    void main() {
      if (vRev < 0.005) discard;
      vec3 n = normalize(vN); vec3 L = normalize(vec3(-0.62, 1.0, 0.28));
      float k = clamp(0.5 + 0.5 * dot(n, L), 0.0, 1.0); k = mix(k, floor(k * 5.0 + 0.5) / 5.0, 0.65);
      vec3 c = mix(mix(uLo, uHi, k), mix(uMLo, uMHi, k), markAt(vUv));
      c = mix(c, c * (1.0 + uHL.x) + uHL.y, uLit);
      float f = smoothstep(0.0, uFadeEnd, vRev);
      gl_FragColor = vec4(mix(uBg, c, f), f);
    }`,
    side: THREE.DoubleSide, polygonOffset: true, polygonOffsetFactor: 1, polygonOffsetUnits: 1,
  });
}
const penguins = [];
function penguin(x, z, faceX, faceZ, s = 1.6) {
  const p = makeMiaomiao(PENG_GLTF, s), { g, body, model: m } = p;
  g.position.set(x, 0, z); g.userData.part = body.userData.part = 'penguin'; root.add(g);
  const vm = visorMat(), ids = new Map(); vm.uniforms.uCell.value = p.cell;      // 表情格子由 miaomiao.js 每帧写进 p.cell
  m.traverse(o => {
    if (!o.isMesh) return;
    o.frustumCulled = false;
    const mn = o.material.name || '';
    if (mn.startsWith('Visor')) { o.material = vm; o.userData = { tone: 'visor', baseMat: vm, cell: p.cell }; }
    else { const tone = (PENG_TONE.find(([k]) => mn.startsWith(k)) || [0, 'mid'])[1]; o.material = MAT[tone]; o.userData = { tone }; }
    // 同一种材质（身体和两只翅膀都是黑绒）共用一个描边编号：翅膀根部和身体顺滑接上的地方不画线，
    // 只有真正的折角和前后落差才出线；肚皮、护目镜、嘴脚还是各自一个编号
    // 企鹅的编号放在 2 以上：描边时把它当“光滑的身体”，同一块里只画轮廓和前后落差，不画曲面转折
    let id = ids.get(mn); if (id === undefined) { id = 2 + (++partSeq % 997 + 1) / 1000; ids.set(mn, id); }
    Object.assign(o.userData, { part: 'penguin', ndId: id, pg: p });      // pg：出场时每只企鹅自己淡入；鼠标碰到的是哪一只
    o.onBeforeRender = setNdId; all.push(o);
  });
  const toSt = Math.atan2(faceX - x, faceZ - z);
  Object.assign(p, { watch: null, watchT: 0, vm, home: V3(x, 0, z), gspeed: 1, yaw0: toSt, yawNow: toSt, myaw: toSt });
  g.rotation.y = toSt;
  penguins.push(p); return p;
}
// 企鹅都站在传送带后侧，面朝传送带 = 正脸朝读者；守门的在两道门之间走时绕到生成塔后面
const INSPECT = { check: () => sideOf(U.check, -1.7, -2.4), timeline: () => sideOf(U.press, -1.7, 2.0), around: () => sideOf(U.gen, -4.0, 0) };
const PG = {
  feeder: penguin(...xz(sideOf(U.hopper, -1.5, -1.5)), ...xz(at(U.hopper).p)),
  inspector: penguin(...xz(INSPECT.check()), ...xz(at(U.check).p)),
  genWatch: penguin(...xz(sideOf(U.gen, -1.7, -2.1)), ...xz(at(U.gen).p)),
  viewer: penguin(...xz(sideOf(1, -2.0, 0.6)), ...xz(at(1).p)),
};
const bend = p => { if (p.cur !== 'bend') toAct(p, 'bend', 0.2); };
const walkTo = (p, x, z, fast = false, via = null) => { p.route = via ? [via.clone().setY(0)] : []; p.goal = V3(x, 0, z); p.gspeed = fast ? 1.6 : 0.95; toAct(p, fast ? 'fast' : 'walk'); };
// 鼠标：画面里的位置、压在哪只企鹅身上（onPointer 里用射线判），给 miaomiao.js 逗企鹅用
const MOUSE = { in: false, ndc: new THREE.Vector2(), hitP: null, hitPt: V3() };
const mray = new THREE.Raycaster(), CAM_UP = V3(0, 1, 0).applyQuaternion(camera.quaternion);
const MOUSE_P = { in: false, hit: false, hitPt: MOUSE.hitPt, ndcX: 0, ray: mray.ray, camera, up: CAM_UP, toCam: CAM_DIR };
function updatePenguins(dt, now, rdt = dt) {
  const tgt = V3(); let has = false;
  const o = hoverPart ? null : lit.objs[0];
  if (o) { o.getWorldPosition(tgt); has = true; }
  if (MOUSE.in) mray.setFromCamera(MOUSE.ndc, camera);
  MOUSE_P.in = MOUSE.in; MOUSE_P.ndcX = MOUSE.ndc.x;
  for (const p of penguins) {
    // 走路：朝目标走，到了回到静止，转回原来的朝向
    let want = p.yaw0;
    if (p.goal) {
      const tgtP = p.route?.length ? p.route[0] : p.goal;
      const d = tgtP.clone().sub(p.g.position); d.y = 0; const L = d.length();
      if (L < 0.05 && p.route?.length) p.route.shift();
      else if (L < 0.05) { p.g.position.copy(p.goal); p.goal = null; toAct(p, 'rest'); }
      else { p.g.position.addScaledVector(d.normalize(), Math.min(L, p.gspeed * dt)); want = Math.atan2(d.x, d.z); }
    }
    // 盯着某样东西（出片时那块新屏幕）：整个身子转过去，抬头看；没盯着就朝正在点亮的那处稍微侧一点
    let look = 0, pitch = 0;
    if (p.watch && p.watchT > 0 && !p.goal && !p.engaged) {
      p.watchT -= dt; const w = p.watch.getWorldPosition(V3()), d = w.clone().sub(p.g.position);
      want = Math.atan2(d.x, d.z); look = 1;
      pitch = clamp(Math.atan2(d.y - 1.5, Math.hypot(d.x, d.z)) + 0.2, 0.35, 0.7);   // 至少抬 0.35，看得出来是在仰头
    } else if (!p.goal && has) want = p.yaw0 + clamp(angD(Math.atan2(tgt.x - p.g.position.x, tgt.z - p.g.position.z), p.yaw0), -0.3, 0.3);
    MOUSE_P.hit = MOUSE.hitP === p;
    stepMiaomiao(p, { dt, rdt, now, reduced: REDUCED, want, look, pitch, mouse: MOUSE_P });
  }
}
// ───────────────────────── 描边：法线/深度断层 → 1px 线；点亮零件的边用浅橙 ─────────────────────────
const RT_OPTS = { type: THREE.HalfFloatType, depthBuffer: true };
let colorRT = new THREE.WebGLRenderTarget(4, 4, { ...RT_OPTS, samples: 4 });
let ndRT = new THREE.WebGLRenderTarget(4, 4, { type: THREE.FloatType, depthBuffer: true });
const post = new THREE.ShaderMaterial({
  uniforms: { tC: { value: null }, tN: { value: null }, uPx: { value: new THREE.Vector2() }, uW: { value: 1 },
    uLine: { value: lin('#b4b4bc') }, uLineLit: { value: lin('#ffffff') }, uBg: { value: lin(BG) }, uLineAmt: { value: 0.9 }, uItemCut: { value: 50 } },
  vertexShader: `varying vec2 vUv; void main() { vUv = uv; gl_Position = vec4(position.xy, 0.0, 1.0); }`,
  fragmentShader: `
  uniform sampler2D tC, tN; uniform vec2 uPx; uniform float uW, uLineAmt, uItemCut; uniform vec3 uLine, uLineLit, uBg;
  varying vec2 vUv;
  vec3 dec(vec2 f) { vec3 n = vec3(f, 1.0 - abs(f.x) - abs(f.y)); float t = max(-n.z, 0.0); n.x += n.x >= 0.0 ? -t : t; n.y += n.y >= 0.0 ? -t : t; return normalize(n); }
  float edge(vec2 uv, vec4 c, vec2 o) {
    vec4 n = texture2D(tN, uv + o);
    bool cb = c.w <= 0.0, nb = n.w <= 0.0;
    if (cb && nb) return 0.0;
    if (cb) return 0.0;                  // 背景像素不画，线落在零件这一侧
    float cz = abs(c.z), nz = abs(n.z);       // 编号的正负号只表示点亮与否
    if (cz > uItemCut) return 0.0;       // 传送带上的工件（编号 100 起）：自己身上一根线都不画，只靠颜色
    if (nb) return 1.0;                  // 外轮廓
    float dz = n.w - c.w;                 // 邻居更远：这里是前面那个零件的边
    float e = smoothstep(0.06, 0.12, dz);
    if (nz > uItemCut) return e;          // 旁边是工件：机器挡在工件前面时照样有轮廓，别的线（贴着工件的分界）不画
    float fwd = o.x + o.y > 0.0 ? 1.0 : 0.0;          // 折痕和零件分界只往一个方向判，线是 1px
    float dn = 1.0 - dot(dec(c.xy), dec(n.xy));
    float smoothBody = step(1.5, cz) * step(abs(cz - nz), 0.0005);    // 同一块企鹅身体：不画曲面转折线
    e = max(e, smoothstep(0.25, 0.45, dn) * step(abs(dz), 0.2) * fwd * (1.0 - smoothBody));
    e = max(e, step(0.0005, abs(cz - nz)) * step(abs(dz), 0.2) * fwd);   // 零件编号不同
    return e;
  }
  void main() {
    vec4 col = texture2D(tC, vUv);
    vec4 c = texture2D(tN, vUv);
    vec2 px = uPx * uW;
    float e = 0.0;
    e = max(e, edge(vUv, c, vec2(px.x, 0.0)));
    e = max(e, edge(vUv, c, vec2(-px.x, 0.0)));
    e = max(e, edge(vUv, c, vec2(0.0, px.y)));
    e = max(e, edge(vUv, c, vec2(0.0, -px.y)));
    float lit = (c.z < -1e-4 || texture2D(tN, vUv + vec2(px.x, 0.0)).z < -1e-4 || texture2D(tN, vUv + vec2(0.0, px.y)).z < -1e-4) ? 1.0 : 0.0;
    vec3 line = mix(uLine, uLineLit, lit);
    gl_FragColor = vec4(mix(col.rgb, line, e * uLineAmt * clamp(col.a, 0.0, 1.0)), 1.0);
    #include <colorspace_fragment>
  }`,
  depthTest: false, depthWrite: false,
});
const postQuad = new THREE.Mesh(new THREE.PlaneGeometry(2, 2), post);
const postScene = new THREE.Scene(); postScene.add(postQuad);
const postCam = new THREE.OrthographicCamera(-1, 1, 1, -1, 0, 1);

// ───────────────────────── 取景 ─────────────────────────
const stage = $('.wf-stage');
let CW = 1, CH = 1;
const framePts = [], cardPts = [];
function collectFrame() {
  root.updateMatrixWorld(true);
  const b = new THREE.Box3();
  // 取景用零件的真实顶点（弯曲的长条和底座按包围盒算会大很多）；企鹅不算，底座已经包住它们
  const v = V3();
  for (const m of all) {
    if (m.isSkinnedMesh || partOf(m) === 'penguin' || m.userData.noFrame) continue;
    const pa = m.geometry.attributes.position;
    for (let i = 0; i < pa.count; i += Math.max(1, Math.floor(pa.count / 400))) framePts.push(v.fromBufferAttribute(pa, i).applyMatrix4(m.matrixWorld).clone());
  }
  for (const p of penguins) for (const [dx, dy, dz] of [[-0.5, 0, -0.5], [0.5, 0, 0.5], [-0.5, 1.7, 0.5], [0.5, 1.7, -0.5]]) framePts.push(p.g.position.clone().add(V3(dx, dy, dz)));
  const e = new THREE.Box3().setFromObject(extBox); for (let i = 0; i < 8; i++) framePts.push(V3(i & 1 ? e.max.x : e.min.x, i & 2 ? e.max.y : e.min.y, i & 4 ? e.max.z : e.min.z));
}
function resize() {
  const r = stage.getBoundingClientRect(); CW = Math.max(1, r.width); CH = Math.max(1, r.height);
  const dpr = Math.min(window.devicePixelRatio || 1, 2);
  renderer.setPixelRatio(dpr); renderer.setSize(CW, CH, false);
  const W = Math.round(CW * dpr), H = Math.round(CH * dpr);
  colorRT.setSize(W, H); ndRT.setSize(W, H);
  post.uniforms.uPx.value.set(1 / W, 1 / H); post.uniforms.uW.value = dpr > 1.5 ? 1.5 : 1;
  // 让整台机器（宽屏时连同卡片）放进画框；四角不放字，上下只留一点边
  camera.updateMatrixWorld();
  const inv = camera.matrixWorldInverse, v = V3();
  let x0 = Infinity, x1 = -Infinity, y0 = Infinity, y1 = -Infinity;
  const pts = getComputedStyle(cardsEl).display === 'none' ? framePts : framePts.concat(cardPts);
  for (const p of pts) { v.copy(p).applyMatrix4(inv); x0 = Math.min(x0, v.x); x1 = Math.max(x1, v.x); y0 = Math.min(y0, v.y); y1 = Math.max(y1, v.y); }
  const padX = CW < 600 ? 0.02 : 0.04, padTop = CW < 600 ? 0.04 : 0.05, padBot = CW < 600 ? 0.04 : 0.05;
  const s = Math.min(CW * (1 - 2 * padX) / (x1 - x0), CH * (1 - padTop - padBot) / (y1 - y0));
  const cx = (x0 + x1) / 2, cy = (y0 + y1) / 2, ry = (padTop - padBot) / 2 * CH / s;
  camera.left = cx - CW / 2 / s; camera.right = cx + CW / 2 / s;
  camera.top = cy + CH / 2 / s + ry; camera.bottom = cy - CH / 2 / s + ry;
  camera.updateProjectionMatrix();
  if (pts !== framePts) { placeCards(); frameCards(); }      // 卡片的空隙、外形按屏幕上的大小算，缩放变了要重排
}

// ───────────────────────── 机械臂（两节臂的反解） ─────────────────────────
function armTo(A, T) {
  const B = A.base, dx = T.x - B.x, dz = T.z - B.z;
  A.yaw.rotation.y = Math.atan2(dx, dz);
  const h = Math.hypot(dx, dz), v = T.y - A.shoulderY;
  const d = clamp(Math.hypot(h, v), 0.3, A.L1 + A.L2 - 0.02);
  const a1 = Math.atan2(v, h) + Math.acos(clamp((A.L1 ** 2 + d * d - A.L2 ** 2) / (2 * A.L1 * d), -1, 1));
  const b = -(Math.PI - Math.acos(clamp((A.L1 ** 2 + A.L2 ** 2 - d * d) / (2 * A.L1 * A.L2), -1, 1)));
  A.sh.rotation.x = -a1; A.el.rotation.x = -b;
  A.head.rotation.x = Math.PI / 2 + (a1 + b);   // 笔头始终朝下
}
// 笔尖离手腕 0.56，所以目标点往上抬一点
const penAt = p => V3(p.x, p.y + 0.56, p.z);

// ───────────────────────── 动画脚本（生成器：yield 拿到这一帧的时间） ─────────────────────────
let lit = { part: null, objs: [] };     // 当前被点亮的东西
let hoverPart = null;
// 读数（当前步骤、在做什么、出片计数）：官网的图四角不放字，根元素里没有这几个元素时读数就不写（旁白文案留着，原型里用）
const UI = { phase: $('.wf-phase'), detail: $('.wf-detail'), counter: $('.wf-counter') };
function say(phase, detail = '', isLit = false) { if (!UI.phase) return; UI.phase.textContent = phase; if (UI.detail) UI.detail.textContent = detail; UI.phase.classList.toggle('lit', isLit); }
function setLit(...objs) { lit.objs = objs; }
let beltV = 0, slow = 1;
const SPEED = +(new URLSearchParams(location.search).get('speed') || 1);   // 只给截图测试用
const stats = { runs: 0 };
function* wait(s) { let t = 0; while (t < s) t += yield; }
function* tween(s, fn) { let t = 0; fn(0); while (t < s) { t += yield; fn(ease(clamp(t / s, 0, 1))); } fn(1); }
function* par(...gs) {
  let live = gs.map(g => ({ g, done: false }));
  for (const L of live) L.done = L.g.next().done;
  while (live.some(L => !L.done)) { const dt = yield; for (const L of live) if (!L.done) L.done = L.g.next(dt).done; }
}
function* armGo(A, T, s = 0.3) { const a = A.cur.clone(); yield* tween(s, k => { A.cur.lerpVectors(a, T, k); A.cur.y += Math.sin(k * Math.PI) * 0.3; }); }
// ── 同时有好几件事：每件事报一个“焦点”（优先级 + 要点亮的东西 + 读数），每帧取最重要的那个点亮（图里始终只亮一处）
const FOCUS = new Map(); let fseq = 0;
// 标题、读数存原样（步骤 id / [中文, English] / 函数），显示时才按当前语言取：换语言马上生效
const focus = (key, pri, objs, title, detail = '') => FOCUS.set(key, { pri, objs, title, detail, seq: ++fseq });
const textOf = v => typeof v === 'function' ? v() : STEPS.some(s => s.id === v) ? stepName(v) : tx(v);
const unfocus = key => FOCUS.delete(key);
function pickFocus() {
  let best = null; for (const f of FOCUS.values()) if (!best || f.pri > best.pri || (f.pri === best.pri && f.seq > best.seq)) best = f;
  lit.objs = best ? best.objs : [];
  if (!hoverPart && best) say(textOf(best.title), textOf(best.detail), true);
}
const stepName = id => { const i = STEPS.findIndex(s => s.id === id); return `${String(i + 1).padStart(2, '0')} ${tx(STEPS[i].name)}`; };
const OUT_TITLE = ['成片 MP4', 'Finished MP4'];
const topOf = (it, h = 0) => at(it.d / LEN).p.setY(BELT.top + h);
function* scan(Gt, n, step, key, objs) {
  for (let i = 0; i < Gt.pins.length; i++) {
    yield* wait(0.65 / Gt.pins.length);
    Gt.pins[i].position.y = Gt.pins[i].userData.y0 - 0.12;
    focus(key, 1.5, objs, step, ['逐条检查', 'Checking rule by rule']);
    if (i > 2) Gt.pins[i - 3].position.y = Gt.pins[i - 3].userData.y0;
  }
  yield* wait(0.05);
  for (const p of Gt.pins) p.position.y = p.userData.y0;
}
function* flyArc(obj, pts, s) {
  obj.visible = true;
  yield* tween(s, k => { const i = k * (pts.length - 1), a = Math.floor(i); obj.position.lerpVectors(pts[a], pts[Math.min(a + 1, pts.length - 1)], i - a); });
}
// 每个工位对停在它那儿的东西干活
function* work(it) {
  const key = 'it' + it.id;
  if (it.ready) { it.ready = false; return; }     // 开场摆好的工件：这一步的活已经干完了，等着往下走
  switch (it.slot) {
    case 1: {   // 01 写画布：两只机械臂同时干。后侧那只去资料柜拉抽屉取料，前侧那只直接画；一共四层
      const NAMES = [['镜头', 'Shots'], ['角色', 'Characters'], ['特效', 'Effects'], ['声音', 'Sound']], FROM = [['示例画布', 'sample canvases'], ['角色参考', 'character references'], ['特效组件', 'effect components'], ['音乐音效', 'music and sound effects']];
      const fetchLayer = function* (i, drawer) {     // 后侧：抽屉 → 托盘
        const A = ARMS[0], d = drawers[drawer], dw = d.localToWorld(V3(0, 0.55, 0.55));
        yield* par(armGo(A, penAt(dw)), tween(0.3, k => { d.position.z = d.userData.z0 + 0.38 * k; }));
        yield* par(armGo(A, penAt(topOf(it, 0.2 + i * 0.09))), tween(0.3, k => { d.position.z = d.userData.z0 + 0.38 * (1 - k); }));
        it.nLayers = Math.max(it.nLayers, i + 1);
      };
      const drawLayer = function* (i) {             // 前侧：伸过来，落笔两下
        const A = ARMS[1], T = topOf(it, 0.2 + i * 0.09);
        yield* wait(0.25);
        yield* armGo(A, penAt(T), 0.3);
        for (let k = 0; k < 2; k++) yield* tween(0.12, e => { A.cur.y = penAt(T).y + 0.15 * Math.sin(e * Math.PI); });
        it.nLayers = Math.max(it.nLayers, i + 1);
      };
      for (let i = 0; i < 4; i += 2) {
        focus(key, 1, [it.tray], 'write', () => LANG === 'en' ? `Layers ${i + 1}–${i + 2} of 4: ${tx(NAMES[i])} · ${tx(NAMES[i + 1])} (from ${tx(FROM[i])})` : `第 ${i + 1}–${i + 2} / 4 层：${tx(NAMES[i])} · ${tx(NAMES[i + 1])}（查${tx(FROM[i])}）`);
        yield* par(fetchLayer(i, i ? 2 : 1), drawLayer(i + 1));
      }
      yield* par(armGo(ARMS[0], ARMS[0].rest), armGo(ARMS[1], ARMS[1].rest));
      break;
    }
    case 2: {   // 02 先查一遍
      face(PG.inspector, 'thinking'); gesture(PG.inspector, 'point', 0.75);
      yield* scan(G1, 36, 'check', key, [it.tray]);
      focus(key, 1.5, [it.tray], 'check', ['通过', 'Passed']); face(PG.inspector, 'complete', 1.0); gesture(PG.inspector, 'flap', 0.5);
      yield* wait(0.15); break;
    }
    case 3: {   // 03 生成素材：同样的请求生成过就直接复用
      if (it.cached) { focus(key, 2, [it.tray], 'gen', ['指纹相同，直接复用已有素材', 'Same fingerprint: reusing the existing media']); face(PG.genWatch, 'complete', 1.0); gesture(PG.genWatch, 'flex', 1.2); yield* tween(0.6, k => { it.imgK = k; }); break; }
      const genTop = GEN.clone().setY(2.35);
      focus(key, 2, [capsule], 'gen', ['把要的画面和声音交给模型', 'Sending the images and sound it needs to the models']); gesture(PG.genWatch, 'point', 0.6);
      yield* flyArc(capsule, arcPts(topOf(it, 0.5), genTop, 1.2), 0.55);
      capsule.visible = false; focus(key, 2, [extBox.parent], 'gen', ['外部模型生成中：图像 · 视频 · 音频', 'External models at work: image · video · audio']); face(PG.genWatch, 'generating', 1.4); gesture(PG.genWatch, 'type', 0.8);
      yield* wait(0.75);
      focus(key, 2, [capsule], 'gen', ['素材回来了，记下指纹', 'Media is back; fingerprint recorded']); capsuleM.userData.tone = 'out';
      yield* flyArc(capsule, arcPts(genTop, topOf(it, 0.5), 1.2), 0.55);
      capsule.visible = false; capsuleM.userData.tone = 'paper'; face(PG.genWatch, 'happy', 1.0); gesture(PG.genWatch, 'cheer', 0.7);
      focus(key, 2, [it.tray], 'gen', ['素材落到画布上', 'Media lands on the canvas']);
      yield* tween(0.55, k => { it.imgK = k; });      // 落下的地方往外显出真的图
      break;
    }
    case 4: {   // 04 排成时间线：压辊压成胶片，再查 21 条
      // 压面机：两根压辊转起来往下压，把四层画布压扁、擀长，变成一条和胶片一样长的薄片，再换成胶片
      focus(key, 1.5, [it.tray], 'timeline', ['压辊把四层画布压成一条时间线', 'Rollers press the four layers into a timeline']);
      rollSpin = 1;     // 压辊一边转一边跟着画布的顶往下压（始终贴着顶面，不会切进画布里）
      yield* tween(0.7, k => { it.press = k; rollerY = lerp(ROLLER_Y, ROLLER_LOW, k); });
      it.mode = 'strip'; it.press = 0;
      focus(key, 1.5, [it.strip], 'timeline', ['镜头排上时间轴', 'Shots laid out on the timeline']);
      yield* tween(0.18, k => { rollerY = lerp(ROLLER_LOW, ROLLER_Y, k); });
      rollSpin = 0;
      yield* scan(G2, 21, 'timeline', key, [it.strip]);
      break;
    }
    case 5: {   // 05 渲染出片：胶片进炉，窗里亮，5 盏检查灯依次过；出炉时胶片化成一团“成片”
      face(PG.viewer, 'loading', 1.5); gesture(PG.viewer, 'scratch', 1.0);
      focus(key, 1.5, [ovenWin], 'render', ['Chrome 画特效 · FFmpeg 编码', 'Chrome draws effects · FFmpeg encodes']);
      if (!it.inOven) yield* tween(0.35, k => { it.stripS = 1 - k; });     // 开场时它已经在炉子里了
      it.inOven = false;
      yield* wait(0.15);
      for (let i = 0; i < 5; i++) { focus(key, 1.5, [ovenLamps[i]], 'render', ['出片前逐帧检查', 'Checking every frame before delivery']); yield* wait(0.13); }
      it.mode = 'orb'; ribbonBurst();
      focus(key, 1.5, [it.orb], 'render', ['编码好了：一条 MP4', 'Encoded: one MP4']);
      yield* tween(0.35, k => { it.orbS = k; });
      break;
    }
    case 6: {   // 成片：那一团沿弧线飞进屏幕中间、越飞越小；飞的同时换屏（旧屏收走、新屏弹出），快落到时新屏开始放这条片子
      // 起飞之前旧屏不动、上一条接着放；换屏和飞行同时进行，不再先换屏、再起飞
      const ND = pinnedFilm ? devs.find(item => item.kind === pinnedFilm.device) ?? devs[0] : devs[1 - devCur], nextKind = ND.kind, film = nextFilm(ND)[1];
      focus(key, 2.5, [it.orb], OUT_TITLE, () => nextKind === 'phone' ? tx([`${film[0]} · 竖屏，换到手机`, `${film[1]} · vertical, to the phone`]) : tx([`${film[0]} · 横屏，换到电脑`, `${film[1]} · landscape, to the monitor`]));
      PG.viewer.watch = ND.play; PG.viewer.watchT = 3.2; face(PG.viewer, 'thinking', 1.2);
      // 飞到哪：按新屏弹到位以后的样子先量出屏幕中心
      ND.inner.scale.setScalar(1); ND.inner.position.y = 0; ND.g.updateMatrixWorld(true);
      const to = ND.play.getWorldPosition(V3()), from = it.orb.position.clone();
      it.fly = from.clone(); let shown = false;
      const show = () => { if (shown) return; shown = true; ND.screen.userData.tone = 'ink'; showFilm(ND); };     // 屏幕底色换成黑，四周露出的一圈像真屏幕的黑边
      yield* par(
        swapDevice(),
        tween(0.8, k => { it.fly.lerpVectors(from, to, k); it.fly.y += Math.sin(Math.PI * k) * 1.1; it.orbS = 1 - 0.85 * k; if (k > 0.82) show(); }),
      );
      show(); it.vis = false; it.fly = null; const D = ND;
      stats.runs++;
      focus(key, 2.5, [D.screen, D.film.mesh], OUT_TITLE, () => tx([`${film[0]} · 每一帧都检查过`, `${film[1]} · every frame checked`]));
      face(PG.viewer, 'happy', 1.8); gesture(PG.viewer, 'cheer', 1.1); face(PG.feeder, 'happy', 1.2); gesture(PG.feeder, 'wave', 1.2);
      yield* wait(0.8);
      it.done = true; break;
    }
  }
  unfocus(key);
}
let live = [], serial = 0, cycle = 0;
function spawn() {
  const it = pool.find(p => !live.includes(p));
  const k = serial++;
  Object.assign(it, { id: k, d: U.hopper * LEN, y: 2.3, mode: 'tray', imgK: 0, nLayers: 0, vis: true, slot: 0, done: false, stripS: 1, orbS: 0, fly: null, press: 0, cached: k % 3 === 2, ready: false, inOven: false });
  live.push(it); return it;
}
function* drop(it) {
  focus('drop', 1.2, [it.tray], 'write', ['需求卡落下：商品图、卖点、参考片', 'The brief drops in: product shots, selling points, reference ads']);
  gesture(PG.feeder, 'toss', 0.7); face(PG.feeder, 'happy', 1.6);
  yield* tween(0.4, k => { it.y = lerp(2.3, BELT.top, k * k); });
  it.y = null; yield* wait(0.15); unfocus('drop');
}
// 传送带往前走一格：所有东西一起走，绝不倒退
function* advance() {
  let moved = 0; const dist = PITCH * LEN;
  yield* tween(0.75, k => { const m = dist * k, dv = m - moved; moved = m; beltV = dv; for (const it of live) it.d += dv; });
  beltV = 0;
  for (const it of live) it.slot++;
}
function* run() {
  face(PG.inspector, 'idle');
  while (true) {
    tourCycle();
    const jobs = live.filter(it => it.slot >= 1).map(work);
    if (cycle % 2 === 0) jobs.push(drop(spawn()));
    yield* par(...jobs);
    live = live.filter(it => !it.done);
    for (const it of pool) if (!live.includes(it)) { it.vis = false; }
    yield* advance();
    cycle++;
  }
}

// ───────────────────────── 每帧：把状态摆到零件上，点亮，渲染 ─────────────────────────
let slatOff = 0, clockT = 0;
const CAM_YAW = Math.atan2(CAM_DIR.x, CAM_DIR.z);
function place() {
  for (const d of devs) d.film.mesh.visible = d.film.on && d.film.ready;
  for (const it of pool) {
    const f = at(it.d / LEN);
    it.tray.visible = it.vis && it.mode === 'tray';
    const k = it.press || 0;     // 压的程度：变薄、沿传送带擀长到胶片那么长（1.3 → 2.3）、稍微变窄（0.95 → 0.72）
    const sz = 1 - 0.24 * k;
    it.tray.scale.set(1 + 0.77 * k, 1 - 0.88 * k, sz);
    // 压的后半段，四层从叠着摊成并排：各自挪到时间线上那条轨道的位置、变成轨道那么窄（抵掉托盘整体的横向缩放）
    const fan = ease(clamp((k - 0.3) / 0.7, 0, 1));
    it.layers.forEach((L, i) => { L.position.set(0, lerp(L.userData.y0, 0.07, fan), lerp(0, LANE_Z(i) / sz, fan)); L.scale.set(1, 1, lerp(1, LANE_W / (0.8 * sz), fan)); });
    it.strip.visible = it.vis && it.mode === 'strip' && it.stripS > 0.01;
    it.strip.scale.setScalar(Math.max(0.001, it.stripS));
    it.orb.visible = it.vis && it.mode === 'orb' && it.orbS > 0.01;
    if (it.orb.visible) {
      if (it.fly) it.orb.position.copy(it.fly); else it.orb.position.copy(f.p).setY(BELT.top + 0.85 + Math.sin(clockT * 2.4 + it.id) * 0.08);
      it.orb.scale.setScalar(it.orbS);
      it.sym.rotation.set(0, CAM_YAW, Math.sin(clockT * 1.7 + it.id) * 0.08);
      for (const m of it.motes) { const o = m.userData.o, a = o.ph + clockT * o.sp;
        m.position.set(Math.cos(a) * o.r, Math.sin(a * 1.3 + o.ph) * 0.22 + o.tilt * Math.sin(a) * 0.35, Math.sin(a) * o.r);
        m.rotation.set(a, a * 0.7, 0); }
    }
    for (const o of [it.tray, it.strip]) { o.position.copy(f.p).setY(o === it.tray && it.y != null ? it.y : BELT.top); o.rotation.y = f.rot; }
    it.layers.forEach((L, i) => (L.visible = i < it.nLayers));
    const ik = it.imgK || 0; it.img.visible = ik > 0.001; it.img.material.uniforms.uReveal.value = ik; it.bars.forEach(b => (b.visible = ik <= 0.001));
  }
  for (const A of ARMS) armTo(A, A.cur);
  placeSlats(slatOff);
}
const litSet = new Set();
const EXT_LINES = extBox.parent.children.filter(o => o.isLineSegments); EXT_LINES.forEach(o => { o.userData.c0 = o.material.color.getHex(); });
let FORCE_LIT = null;      // 调试：截图时指定点亮什么
function applyLit() {
  litSet.clear();
  const objs = FORCE_LIT || (hoverPart && hoverPart !== 'penguin' ? all.filter(m => partOf(m) === hoverPart && m.visible) : lit.objs);     // 悬停企鹅不点亮
  for (const o of objs) { if (o.isMesh) litSet.add(o); else o.traverse(m => { if (m.isMesh) litSet.add(m); }); }
  // 点亮：换成同一档颜色的“点亮”材质（只是稍微亮一点）；护目镜是每只企鹅自己的材质，直接拨开关
  for (const m of all) {
    const on = litSet.has(m);
    if (m.userData.baseMat) { m.material = m.userData.baseMat; m.material.uniforms.uLit.value = on ? 1 : 0; }
    else m.material = (on ? MATL : MAT)[m.userData.tone];
  }
  // 虚线框（外部模型）：点亮时变白；出场时跟着淡入
  const ek = INTRO.live ? introK(lineT(extBox.parent.position)) : 1;
  for (const o of EXT_LINES) o.material.color.set(o === extBox && (hoverPart === 'gen' || lit.objs.includes(extBox.parent)) ? 0xf2f2f5 : o.userData.c0).lerp(INTRO_U.uBg.value, 1 - ek);
}
function partOf(o) { while (o && !o.userData?.part) o = o.parent; return o?.userData?.part ?? null; }
function isItem(o) { for (; o; o = o.parent) if (o.userData?.item) return true; return false; }

let gen = null;        // 流水线等出场把线铺出来再开动

// ───────────────────────── 出场 ─────────────────────────
// 企鹅从后面两边走过来：左边两只（投料、守门）从左后方，右边两只（看生成、看片）从右后方；边走边淡入
const PENG_IN = [
  [PG.feeder, sideOf(U.hopper, -4.2, -2.8), 0.35],
  [PG.inspector, sideOf(U.check, -4.4, -2.6), 0.55],
  [PG.genWatch, sideOf(U.gen, -3.9, -0.9), 0.65],
  [PG.viewer, sideOf(1, -4.4, 2.2), 0.45],
];
// 开场时线上是流水线正常运转中的样子：隔一格一件——写画布那儿一件刚写完、生成那儿一件素材已经回来、
// 最后一件已经进了渲染炉（看不见，正在渲染）。出场完成后炉子先把它渲染完、吐出成片，传送带走一格，成片飞进屏幕，同时投料口落下下一张卡
function prefill() {
  const slotD = s => (U.hopper + s * PITCH) * LEN;
  for (const sl of [1, 3]) Object.assign(spawn(), { d: slotD(sl), slot: sl, y: null, mode: 'tray', nLayers: 4, ready: true, imgK: sl === 3 ? 1 : 0 });     // 生成那儿那件素材已经回来，图已经显出来
  Object.assign(spawn(), { d: slotD(5), slot: 5, y: null, mode: 'strip', nLayers: 4, stripS: 0, inOven: true });
}
function startIntro(skip = false) {
  INTRO.t = skip ? 99 : 0; INTRO.live = !skip; INTRO.flush = 2; INTRO.wait = 0; gen = null;
  INTRO_U.uIntro.value.x = skip ? 1e4 : 0;
  FOCUS.clear(); lit.objs = []; live = []; cycle = 1;     // 开场的三件在 1、3、5 格上，是“单数”的一拍：这一拍不投料
  TOUR.k = TOUR.by = TOUR.at = -1; TOUR.wait = 0; if (LINK.id && !CARD_INFO[hoverPart]) linkTo(null);     // 自动导览从头来
  for (const it of pool) Object.assign(it, { vis: false, fly: null, press: 0, done: false, ready: false, inOven: false });
  prefill();
  devs.forEach(d => { d.g.visible = false; d.play.visible = false; d.screen.userData.tone = 'lo'; d.film.i = -1; hideFilm(d); d.inner.position.y = 0; d.inner.scale.setScalar(1); }); devCur = 1;
  for (const A of ARMS) A.cur.copy(A.rest);
  drawers.forEach(d => { d.position.z = d.userData.z0; });
  for (const Gt of [G1, G2]) Gt.pins.forEach(q => { q.position.y = q.userData.y0; });
  rollerY = ROLLER_Y; rollSpin = 0; beltV = 0; capsule.visible = false; ribbons.forEach(r => { r.m.visible = false; }); capsuleM.userData.tone = 'paper';
  for (const [p, from, at0] of PENG_IN) {
    p.goal = null; p.route = []; p.watch = null; p.watchT = 0; p.gest = null; p.gestW = 0; p.lastPose = null; toAct(p, 'rest', 0);
    if (skip) { p.g.position.copy(p.home); p.yawNow = p.yaw0; p.fade = 1; p.intro = null; }
    else { p.g.position.copy(from); p.yawNow = Math.atan2(p.home.x - from.x, p.home.z - from.z); p.fade = 0; p.intro = { at: at0, started: false }; }
    p.g.rotation.y = p.yawNow;
  }
  say('—', '');
}
function updateIntro(dt) {
  INTRO.t += dt;
  const u = INTRO_U.uIntro.value; u.x = INTRO.t;
  const lineDone = 0.2 + u.y + u.z;
  let pengDone = 0;
  for (const [p, , at0] of PENG_IN) {
    if (!p.intro) continue;
    if (!p.intro.started && INTRO.t >= at0) { p.intro.started = true; walkTo(p, p.home.x, p.home.z, true); }
    p.fade = clamp((INTRO.t - at0) / 0.6, 0, 1); pengDone = Math.max(pengDone, at0 + 0.6);
  }
  // 出场完成 = 线全部铺好、企鹅都走到了位置；再停 0.3 秒，成片才飞出去
  const arrived = PENG_IN.every(([p]) => !p.intro || (p.intro.started && !p.goal));
  if (INTRO.t > Math.max(lineDone, pengDone) + 0.05 && arrived) {
    INTRO.live = false; INTRO.flush = 2; INTRO.wait = 0.3; u.x = 1e4;
    for (const [p] of PENG_IN) p.fade = 1;
  }
}
let t0 = performance.now(), visible = true, rot = 0;
function frame(now) {
  requestAnimationFrame(frame);
  const dt = Math.min((now - t0) / 1000, 0.05); t0 = now;
  if (!visible) return;
  const hold = TUNE.paused, sp = SPEED * TUNE.speed;      // 悬停（机器、卡片、企鹅、工件……）都不停线，只有面板里的“暂停”会停
  if (INTRO.live && !TUNE.paused) { if (INTRO.go) updateIntro(dt * SPEED * INTRO.speed); }     // 出场等图露出三成才开始（之前画面是空的）
  else if (INTRO.flush > 0) INTRO.flush--;
  if (!hold) clockT += dt * sp;
  if (!gen && !REDUCED && !INTRO.live && !hold) { INTRO.wait -= dt * sp; if (INTRO.wait <= 0) { gen = run(); gen.next(); } }
  if (gen && !hold) gen.next(dt * slow * sp);
  slatOff += beltV;
  rot += beltV * 4 + (hold ? 0 : rollSpin * dt * sp * 9); rollers.forEach((r, i) => { r.rotation.z = (i ? -1 : 1) * rot; r.position.y = rollerY; });
  pickFocus();
  place();
  if (TOUR.wait > 0 && (TOUR.wait -= dt) <= 0) syncLink();
  updateLink(dt); layoutCards(dt);
  updateOven(hold ? 0 : dt * sp);
  updatePenguins(dt * (TUNE.paused ? 0.3 : TUNE.speed) * SPEED, now, dt);
  applyLit();
  if (UI.counter) { const cnt = tx(['已出片 ', 'Films out: ']) + stats.runs; if (UI.counter.textContent !== cnt) UI.counter.textContent = cnt; }
  camera.layers.enable(1);
  renderer.setRenderTarget(colorRT); renderer.render(scene, camera);
  camera.layers.disable(1);
  scene.overrideMaterial = ND_MAT; renderer.setClearColor(0x000000, 0);
  renderer.setRenderTarget(ndRT); renderer.render(scene, camera);
  scene.overrideMaterial = null; renderer.setClearColor(BG, 1);
  camera.layers.enable(1);
  post.uniforms.tC.value = colorRT.texture; post.uniforms.tN.value = ndRT.texture;
  renderer.setRenderTarget(null); renderer.render(postScene, postCam);
}

// ───────────────────────── 交互：悬停步骤 / 图里的机器，S 放慢 ─────────────────────────
let savedSay = null;
// from：从哪儿悬停过来的——'scene' 图里的机器（虚线从机器连到卡片），'card' 卡片或清单（虚线从卡片连到机器）
function setHover(id, from = 'scene') {
  if (id === hoverPart) return;
  if (id && !hoverPart && UI.phase) savedSay = [UI.phase.textContent, UI.detail?.textContent || '', UI.phase.classList.contains('lit')];
  if (CARD_INFO[hoverPart] && !CARD_INFO[id]) TOUR.wait = 0.6;     // 刚从某一步移开：停一下再回到导览那张
  hoverPart = id;
  syncLink(from);
  partsEl.querySelectorAll('li').forEach(li => li.classList.toggle('on', li.dataset.part === id));
  if (id) sayHover(id);
  else if (savedSay) say(...savedSay);
}
function sayHover(id) { const s = STEPS.find(q => q.id === id); if (s) say(stepName(id), tx(s.d), true); else if (INFO[id]) say(tx(INFO[id].name), tx(INFO[id].d), true); }
const ray = new THREE.Raycaster(), ndc = new THREE.Vector2();
// 悬停统一在这里判（整页的 pointermove）：先看卡片，再看图里的机器。
// 卡片按“收起时的外形”和“展开后的外形”判，不按正在变形的样子判，而且展开期间两者都算在里面——
// 否则鼠标停在边缘：展开 → 移出了 → 收起 → 收起时的外形又碰到鼠标 → 再展开……来回抖
let ptrHover = false;      // 当前的悬停是不是鼠标在图里 / 卡片上弄出来的（图外的清单、键盘聚焦弄出来的不归这里管）
function onPointer(e) {
  if (!visible) { if (ptrHover || MOUSE.in) leaveScene(); return; }        // 图不在屏幕上：不算
  const r = stage.getBoundingClientRect(), x = e.clientX - r.left, y = e.clientY - r.top;
  const inStage = x >= 0 && y >= 0 && x < r.width && y < r.height;
  ndc.set(x / r.width * 2 - 1, -y / r.height * 2 + 1);
  const c = cardAt(x, y);
  document.documentElement.classList.toggle('wf-card-hover', !!c);
  if (c) { MOUSE.in = inStage; MOUSE.ndc.copy(ndc); MOUSE.hitP = null; setHover(c.id, 'card'); ptrHover = true; canvas.classList.add('point'); return; }
  if (!inStage) { if (ptrHover || MOUSE.in) leaveScene(); return; }
  ray.setFromCamera(ndc, camera);
  const hits = ray.intersectObjects(all.filter(m => m.visible), false);
  const hit = hits.find(h => !isItem(h.object));        // 传送带上的工件不算悬停目标（鼠标从它身上穿过去，落到后面的机器上）
  let id = hit ? partOf(hit.object) : null;
  MOUSE.in = true; MOUSE.ndc.copy(ndc); MOUSE.hitP = hit?.object.userData.pg || null; if (MOUSE.hitP) MOUSE.hitPt.copy(hit.point);
  if (!hit) { const b = new THREE.Box3().setFromObject(extBox); if (ray.ray.intersectsBox(b)) id = 'gen'; }
  setHover(id); ptrHover = !!id; canvas.classList.toggle('point', !!id);
}
function leaveScene() { ptrHover = false; setHover(null); canvas.classList.remove('point'); document.documentElement.classList.remove('wf-card-hover'); MOUSE.in = false; MOUSE.hitP = null; }
addEventListener('pointermove', onPointer, { passive: true });
document.documentElement.addEventListener('pointerleave', leaveScene);

// ───────────────────────── 卡片展开后的小演示 ─────────────────────────
// 每张卡一段几秒的循环动画，只在卡片展开时播（展开那一刻从头开始）：
//   01 从营销资产取料：样本库、跑量人设、特效、音乐依次亮起，画布的四层跟着一层层填满
//   02 规则检查：扫描线扫过画面，标题伸出画面被拦下 → 写明在哪、什么问题、怎么改，送回 Agent → 改短，通过
//   03 生成素材：请求交给模型，生成的图显出来、记下指纹 → 同样的请求再来，绕过模型直接复用
//   04 轨道合成：播放头走过四条轨道，标题和字幕撞在一起 → 字幕往后错开；一闪而过的镜头 → 拉长
//   05 渲染成片：胶片走过检查窗，黑帧被拦下 → 这一镜重新画出来，接着走完，编码成 MP4
// 样式、关键帧和结构写在一起（官网和原型共用这一份）；颜色只用这一步的颜色（--acc）和四层的颜色（--l0…--l3）。
// 系统设了减少动态：停在最能说明问题的那一刻（--F）。官网全局的减少动态会把动画时长压成几乎 0，这里把时长要回来，才停得准
const MEDIA = f => new URL('media/' + f, import.meta.url).href;
const bold = s => s.replace(/\*\*(.+?)\*\*/g, '<b>$1</b>');
const plainText = s => s.replace(/\*\*/g, '');
const status = (k, list) => list.map((s, i) => `<span class="fd-st ${k}${i}">${tx(s)}</span>`).join('');
const FD = { write: 'write', check: 'check', gen: 'gen', timeline: 'tl', render: 'rd' };     // 演示的类名
const DEMO = {
  write: () => {
    const pics = (cls, n, w, h, src) => `<span class="fdw-pics ${cls}">` + Array.from({ length: n }, (_, i) => `<i style="background-image:url(${src});background-size:${w * n}px ${h}px;background-position:${-i * w}px 0"></i>`).join('') + '</span>';
    const grp = (k, inner, label) => `<span class="fdw-g fdw-g${k}">${inner}<em>${tx(label)}</em></span>`;
    return grp(0, pics('fdw-samp', 3, 20, 36, MEDIA('card-samples.jpg')), ['样本库', 'Samples'])
      + grp(1, pics('fdw-pers', 3, 26, 26, MEDIA('card-personas.jpg')), ['跑量人设', 'Personas'])
      + grp(2, `<svg class="fdw-ic" viewBox="0 0 16 16">${ICON.spark}</svg>`, ['特效', 'Effects'])
      + grp(3, '<svg class="fdw-ic" viewBox="0 0 16 16"><path d="M1.5 8h1.4M4.4 5.6v4.8M6.9 3v10M9.4 5.2v5.6M11.9 6.6v2.8M14.4 8h.1"/></svg>', ['音乐', 'Music'])
      + '<svg class="fdw-arr" viewBox="0 0 24 10"><path d="M1 5h19"/><path d="M16.5 1.5 20 5l-3.5 3.5"/></svg>'
      + `<span class="fdw-cv"><span class="fdw-ls"><i></i><i></i><i></i><i></i></span><em>${tx(['四层画布', 'Canvas'])}</em></span>`;
  },
  check: () => {
    const long = tx(['夏日上新，全场低至五折', 'Summer sale, half off']);
    return '<span class="fdc-fr"><i class="fdc-prod"></i><i class="fdc-scan"></i></span>'
      + `<span class="fdc-t fdc-long">${long}<span class="fdc-over">${long}</span></span><i class="fdc-hit"></i>`
      + `<span class="fdc-t fdc-short">${tx(['全场五折', 'Half off'])}</span>`
      + status('fdc-s', [['逐条检查…', 'Checking…'], ['拦下问题', 'Caught'], ['✓ 改好了，通过', '✓ Fixed, passed']])
      + `<span class="fdc-tk"><code>shots[1].title</code><b>${tx(['标题超出画面', 'Title off the frame'])}</b>`
      + `<span>→ ${tx(['缩短文案', 'Shorten the copy'])}</span><em>↩ ${tx(['送回 Agent', 'Back to the agent'])}</em></span>`;
  },
  gen: () => '<svg class="fdg-arc" viewBox="0 0 310 92"><path pathLength="1" d="M53 16C100 -1 220 -1 272 16"/></svg>'
    + `<span class="fdg-req"><em>${tx(['画面请求', 'Image request'])}</em><b>${tx(['日落 · 山脊', 'Sunset ridge'])}</b><code>#7f3a</code></span>`
    + '<i class="fdg-a fdg-a1"><i></i></i><i class="fdg-a fdg-a2"><i></i></i>'
    + `<span class="fdg-m"><b>${tx(['模型', 'Models'])}</b><span class="fdg-ics">`
    + '<svg viewBox="0 0 16 16"><rect x="1.5" y="3" width="13" height="10" rx="1.5"/><path d="m3.5 11.5 3.2-3.6 2.3 2.4 1.6-1.6 2.3 2.8"/></svg>'
    + '<svg viewBox="0 0 16 16"><rect x="1.5" y="3" width="13" height="10" rx="1.5"/><path d="M6.6 5.9 10.2 8l-3.6 2.1z"/></svg>'
    + '<svg viewBox="0 0 16 16"><path d="M1.5 8h1.4M4.4 5.6v4.8M6.9 3v10M9.4 5.2v5.6M11.9 6.6v2.8M14.4 8h.1"/></svg>'
    + `</span><i class="fdg-sh"></i></span>`
    + `<span class="fdg-out" style="background-image:url(${MEDIA('gen-sunset.jpg')})"><code>#7f3a</code></span><i class="fdg-ring"></i>`
    + `<span class="fd-cap fdg-c0">${tx(['第一次：交给模型生成，记下指纹', 'First time: generated, fingerprint kept'])}</span>`
    + `<span class="fd-cap fdg-c1">${tx(['同样的请求：指纹相同，直接复用', 'Same request, same fingerprint: reused'])}</span>`,
  timeline: () => {
    const rows = [['镜头', 'Shots'], ['角色', 'Cast'], ['特效', 'Effects'], ['声音', 'Sound']];
    const clip = (row, x, w, cls = '', label = '') => `<i class="fdt-c ${cls}" style="--c:var(--l${row});top:${row * 14}px;left:${x}px;width:${w}px">${label && `<b>${tx(label)}</b>`}</i>`;
    return status('fdt-s', [['逐轨检查…', 'Checking tracks…'], ['文字相撞 → 字幕错开出现', 'Text collides → stagger it'], ['一闪而过 → 镜头延长', 'Gone in a flash → hold it'], ['✓ 时间线通过', '✓ Timeline passed']])
      + '<span class="fdt-pv"><i class="fdt-pt"></i><i class="fdt-pc"></i></span>'
      + rows.map((r, i) => `<em class="fdt-lb" style="top:${42 + i * 14}px">${tx(r)}</em>`).join('')
      + '<span class="fdt-tr">'
      + clip(0, 0, 76) + clip(0, 78, 6, 'fdt-b') + clip(0, 86, 80, 'fdt-cc') + clip(0, 168, 84)
      + clip(1, 10, 138) + clip(1, 158, 86)
      + clip(2, 22, 78, 'fdt-ti', ['标题', 'Title']) + clip(2, 54, 78, 'fdt-su', ['字幕', 'Caption'])
      + clip(3, 0, 252, 'fdt-snd')
      + '<i class="fdt-ph"></i></span>';
  },
  render: () => status('fdr-s', [['逐帧检查…', 'Checking each frame…'], ['黑帧 → 这一镜重新渲染', 'Black frame → render the shot again'], ['✓ 编码完成：MP4', '✓ Encoded: MP4']])
    + `<span class="fdr-strip" style="--strip:url(${MEDIA('card-strip.jpg')})">`
    + Array.from({ length: 12 }, (_, i) => `<i${i === 5 ? ' class="fdr-bad"' : ''} style="background-position:${-i * 44}px 0"></i>`).join('') + '</span><i class="fdr-win"></i>',
};
// 关键帧：k(名字, [[百分比, 样式], …])；同一个百分比可以写成 '0,4'
const k = (name, stops) => `@keyframes ${name}{${stops.map(([p, v]) => `${String(p).split(',').map(q => q + '%').join(',')}{${v}}`).join('')}}`;
// 渐显、停住、渐隐：a 开始显出，b 开始隐去（各 f 个百分点）
const fade = (name, ...wins) => { const f = 2.5, s = [[0, 'opacity:0']]; for (const [a, b] of wins) s.push([a, 'opacity:0'], [a + f, 'opacity:1'], [b, 'opacity:1'], [Math.min(100, b + f), 'opacity:0']); if (wins[0][0] <= 0) s.splice(0, 3, [0, 'opacity:1']); return k(name, s); };
const DEMO_CSS = `
.fcard .fc-p { display: block; margin: 9px 0 10px; padding-top: 9px; border-top: 1px solid var(--line, #ffffff14); font-size: var(--text-mini, 13px); line-height: 1.6; color: var(--fg-secondary, #b4bcd0); white-space: normal; text-wrap: pretty; }
.fcard .fc-p b { color: var(--fg, #f7f8f8); font-weight: var(--weight-semibold, 600); }
.fcard .fd { position: relative; display: block; margin-bottom: 2px; border-radius: var(--radius-md, 8px); background: #0f0f11; border: 1px solid var(--line, #ffffff14); overflow: hidden;
  font-size: var(--text-micro, 12px); line-height: 1.4; color: var(--fg-secondary, #b4bcd0); white-space: nowrap; }
.fcard .fd :is(i, em, b, span, code) { font-style: normal; }
.fcard .fd b { font-weight: var(--weight-semibold, 600); color: var(--fg, #f7f8f8); }
.fcard .fd code { font: var(--text-tiny, 10px)/1.4 var(--font-mono, ui-monospace, Menlo, monospace); color: var(--muted, #8a8f98); }
.fcard.open .fd *, .fcard.open .fd *::before, .fcard.open .fd *::after { animation-duration: var(--T); animation-iteration-count: infinite; animation-fill-mode: both; animation-timing-function: ease-in-out; }
@media (prefers-reduced-motion: reduce) { .fcard.open .fd *, .fcard.open .fd *::before, .fcard.open .fd *::after { animation-duration: var(--T) !important; animation-play-state: paused !important; animation-delay: calc(-1 * var(--F)) !important; } }
.fcard .fd-st, .fcard .fd-cap { position: absolute; left: 10px; opacity: 0; }
.fcard .fd-st { top: 8px; } .fcard .fd-cap { bottom: 8px; color: var(--muted, #8a8f98); }

/* 01 写画布 */
.fcard .fd-write { --T: 5s; --F: 3.8s; height: 84px; display: flex; align-items: flex-start; justify-content: space-between; padding: 12px 12px 0; }
.fcard .fdw-g { display: flex; flex-direction: column; align-items: center; gap: 8px; opacity: .42; }
.fcard .fdw-pics { display: flex; align-items: center; height: 36px; padding-left: 8px; }
.fcard .fdw-pics i { flex: none; display: block; background-repeat: no-repeat; border: 1.5px solid #0f0f11; }
.fcard .fdw-samp i { width: 20px; height: 36px; margin-left: -8px; border-radius: 3px; }
.fcard .fdw-pers i { width: 26px; height: 26px; margin-left: -9px; border-radius: 50%; }
.fcard .fdw-pers { padding-left: 9px; }
.fcard .fdw-ic { width: 22px; height: 22px; margin: 7px 0; fill: none; stroke: var(--fg, #f7f8f8); stroke-width: 1.3; stroke-linecap: round; stroke-linejoin: round; }
.fcard .fdw-g em { display: flex; align-items: center; gap: 4px; color: var(--fg-secondary, #b4bcd0); }
.fcard .fdw-g em::before { content: ''; width: 5px; height: 5px; border-radius: 2px; background: var(--c); }
.fcard .fdw-arr { flex: none; width: 20px; height: 10px; margin-top: 13px; fill: none; stroke: var(--muted, #8a8f98); stroke-width: 1.2; stroke-linecap: round; stroke-linejoin: round; }
.fcard .fdw-arr path:first-child { stroke-dasharray: 3 3; }
.fcard.open .fd .fdw-arr path:first-child { animation: fdw-dash .6s linear infinite; }
.fcard .fdw-cv { display: flex; flex-direction: column; align-items: center; gap: 8px; color: var(--muted, #8a8f98); }
.fcard .fdw-ls { display: flex; flex-direction: column; justify-content: center; gap: 3px; width: 56px; height: 36px; }
.fcard .fdw-ls i { position: relative; display: block; height: 6px; border-radius: 2px; background: #ffffff14; overflow: hidden; }
.fcard .fdw-ls i::after { content: ''; position: absolute; inset: 0; background: var(--c); transform-origin: 0 50%; transform: scaleX(0); }
${[0, 1, 2, 3].map(i => `.fcard .fdw-g${i}, .fcard .fdw-ls i:nth-child(${i + 1}) { --c: var(--l${i}); }
.fcard.open .fd .fdw-g${i} { animation-name: fdw-g${i}; } .fcard.open .fd .fdw-ls i:nth-child(${i + 1})::after { animation-name: fdw-l${i}; }`).join('\n')}
.fcard.open .fd .fdw-cv { animation-name: fdw-cv; }
${k('fdw-dash', [[100, 'stroke-dashoffset:-6']])}
${[6, 24, 42, 58].map((a, i) => k(`fdw-g${i}`, [[`0,${a}`, 'opacity:.42;transform:none'], [a + 4, 'opacity:1;transform:translateY(-2px)'], [`${a + 12},88`, 'opacity:1;transform:none'], ['96,100', 'opacity:.42']])
  + k(`fdw-l${i}`, [[`0,${a + 2}`, 'transform:scaleX(0);opacity:1'], [`${a + 12},88`, 'transform:scaleX(1);opacity:1'], [96, 'transform:scaleX(1);opacity:0'], [100, 'transform:scaleX(0);opacity:0']])).join('\n')}
${k('fdw-cv', [['0,68', 'color:var(--muted, #8a8f98)'], ['72,88', 'color:var(--fg, #f7f8f8)'], ['96,100', 'color:var(--muted, #8a8f98)']])}

/* 02 规则检查：画面 128×76；标题从 x=20 起，伸出画面右边（x=138）的部分标成这一步的颜色 */
.fcard .fd-check { --T: 5.5s; --F: 2.2s; height: 100px; }
.fcard .fdc-fr { position: absolute; left: 10px; top: 12px; width: 128px; height: 76px; border-radius: 4px; overflow: hidden; border: 1px solid #5a5a60;
  background: radial-gradient(90% 90% at 50% 100%, #3a3542, #18181b 72%); }
.fcard .fdc-prod { position: absolute; left: 55px; bottom: 9px; width: 18px; height: 30px; border-radius: 5px 5px 3px 3px; background: linear-gradient(90deg, #5d5965, #b3afba 45%, #5d5965); }
.fcard .fdc-prod::before { content: ''; position: absolute; left: 5px; top: -6px; width: 8px; height: 6px; border-radius: 2px 2px 0 0; background: #8a8690; }
.fcard .fdc-scan { position: absolute; top: 0; bottom: 0; left: 0; width: 1px; background: #ffffffb3; box-shadow: 0 0 8px #ffffff88; opacity: 0; }
.fcard .fdc-t { position: absolute; left: 20px; top: 24px; font-size: var(--text-mini, 13px); font-weight: var(--weight-semibold, 600); line-height: 18px; color: var(--fg, #f7f8f8); }
.fcard .fdc-over { position: absolute; left: 0; top: 0; color: var(--acc); clip-path: inset(0 0 0 118px); opacity: 0; }
.fcard .fdc-hit { position: absolute; left: 138px; top: 22px; width: 30px; height: 22px; border: 1px solid var(--acc); border-left: 0; border-radius: 0 4px 4px 0; background: color-mix(in srgb, var(--acc) 16%, transparent); opacity: 0; }
.fcard .fdc-short { opacity: 0; }
.fcard .fd-check .fd-st { left: 184px; top: 10px; }
.fcard .fdc-tk { position: absolute; left: 184px; top: 32px; display: flex; flex-direction: column; gap: 1px; opacity: 0; }
.fcard .fdc-tk > span { color: var(--fg-secondary, #b4bcd0); }
.fcard .fdc-tk em { margin-top: 3px; font-size: var(--text-tiny, 10px); color: var(--acc); opacity: 0; }
.fcard.open .fd .fdc-scan { animation-name: fdc-scan; animation-timing-function: linear; } .fcard.open .fd .fdc-fr { animation-name: fdc-fr; }
.fcard.open .fd .fdc-long { animation-name: fdc-long; } .fcard.open .fd .fdc-over { animation-name: fdc-over; } .fcard.open .fd .fdc-hit { animation-name: fdc-over; }
.fcard.open .fd .fdc-short { animation-name: fdc-short; } .fcard.open .fd .fdc-tk { animation-name: fdc-tk; } .fcard.open .fd .fdc-tk em { animation-name: fdc-em; }
.fcard.open .fd .fdc-s0 { animation-name: fdc-s0; } .fcard.open .fd .fdc-s1 { animation-name: fdc-s1; } .fcard.open .fd .fdc-s2 { animation-name: fdc-s2; }
${k('fdc-scan', [[0, 'transform:translateX(0);opacity:0'], [2, 'opacity:1'], [18, 'transform:translateX(126px);opacity:1'], ['20,100', 'transform:translateX(126px);opacity:0']])}
${k('fdc-fr', [['0,19', 'border-right-color:#5a5a60'], ['21,60', 'border-right-color:var(--acc)'], ['64,100', 'border-right-color:#5a5a60']])}
${k('fdc-long', [['0,60', 'opacity:1'], ['64,96', 'opacity:0'], [100, 'opacity:1']])}
${fade('fdc-over', [20, 60])}${fade('fdc-short', [62, 93])}${fade('fdc-em', [40, 60])}
${k('fdc-tk', [['0,22', 'opacity:0;transform:translateY(4px)'], ['26,60', 'opacity:1;transform:none'], ['64,92', 'opacity:.32;transform:none'], ['96,100', 'opacity:0']])}
${fade('fdc-s0', [0, 18])}${fade('fdc-s1', [21, 60])}${fade('fdc-s2', [63, 93])}

/* 03 生成素材：请求 → 模型 → 结果；第二次同样的请求从上面绕过模型 */
.fcard .fd-gen { --T: 6.5s; --F: 4.7s; height: 92px; }
.fcard .fdg-req, .fcard .fdg-m { position: absolute; top: 16px; height: 46px; border: 1px solid #3a3a40; border-radius: 6px; background: #17171a; display: flex; flex-direction: column; justify-content: center; }
.fcard .fdg-req { left: 10px; width: 86px; padding: 0 8px; }
.fcard .fdg-req em { font-size: var(--text-tiny, 10px); line-height: 1.3; color: var(--muted, #8a8f98); }
.fcard .fdg-req b { line-height: 1.35; }
.fcard .fdg-req code { line-height: 1.3; }
.fcard .fdg-m { left: 130px; width: 80px; align-items: center; gap: 3px; overflow: hidden; }
.fcard .fdg-ics { display: flex; gap: 6px; }
.fcard .fdg-ics svg { width: 13px; height: 13px; fill: none; stroke: var(--fg-secondary, #b4bcd0); stroke-width: 1.3; stroke-linecap: round; stroke-linejoin: round; }
.fcard .fdg-sh { position: absolute; left: 0; bottom: 0; width: 30%; height: 2px; background: linear-gradient(90deg, transparent, var(--acc), transparent); opacity: 0; }
.fcard .fdg-a { position: absolute; top: 39px; width: 26px; height: 1px; background: #4a4a50; }
.fcard .fdg-a1 { left: 100px; } .fcard .fdg-a2 { left: 214px; }
.fcard .fdg-a > i { position: absolute; left: 0; top: -2px; width: 5px; height: 5px; border-radius: 50%; background: var(--fg, #f7f8f8); opacity: 0; }
.fcard .fdg-out, .fcard .fdg-ring { position: absolute; left: 244px; top: 16px; width: 56px; height: 46px; border-radius: 6px; }
.fcard .fdg-out { background-size: cover; background-position: center; clip-path: circle(0% at 50% 50%); }
.fcard .fdg-out code { position: absolute; left: 3px; top: 3px; padding: 0 3px; border-radius: 3px; background: #000000b3; color: var(--fg, #f7f8f8); opacity: 0; }
.fcard .fdg-ring { border: 1px solid var(--fg, #f7f8f8); opacity: 0; }
.fcard .fdg-arc { position: absolute; left: 0; top: 0; width: 310px; height: 92px; overflow: visible; fill: none; stroke: var(--fg-secondary, #b4bcd0); stroke-width: 1.2; stroke-dasharray: 1; stroke-dashoffset: 1; }
.fcard.open .fd .fdg-a1 > i { animation-name: fdg-d1; } .fcard.open .fd .fdg-a2 > i { animation-name: fdg-d2; }
.fcard.open .fd .fdg-m { animation-name: fdg-m; } .fcard.open .fd .fdg-sh { animation-name: fdg-sh; animation-timing-function: linear; }
.fcard.open .fd .fdg-out { animation-name: fdg-out; } .fcard.open .fd .fdg-out code { animation-name: fdg-fp; } .fcard.open .fd .fdg-ring { animation-name: fdg-ring; }
.fcard.open .fd .fdg-arc path { animation-name: fdg-arc; } .fcard.open .fd .fdg-req { animation-name: fdg-req; }
.fcard.open .fd .fdg-c0 { animation-name: fdg-c0; } .fcard.open .fd .fdg-c1 { animation-name: fdg-c1; }
${k('fdg-d1', [['0,6', 'opacity:0;transform:none'], [7, 'opacity:1'], [13, 'opacity:1;transform:translateX(21px)'], ['14,100', 'opacity:0;transform:translateX(21px)']])}
${k('fdg-d2', [['0,36', 'opacity:0;transform:none'], [37, 'opacity:1'], [42, 'opacity:1;transform:translateX(21px)'], ['43,100', 'opacity:0;transform:translateX(21px)']])}
${k('fdg-m', [['0,13', 'border-color:#3a3a40;opacity:1'], ['15,35', 'border-color:var(--acc);opacity:1'], ['38,54', 'border-color:#3a3a40;opacity:1'], ['58,90', 'border-color:#3a3a40;opacity:.3'], ['96,100', 'border-color:#3a3a40;opacity:1']])}
${k('fdg-sh', [['0,14', 'opacity:0;transform:translateX(-100%)'], [15, 'opacity:1;transform:translateX(-100%)'], [25, 'opacity:1;transform:translateX(340%)'], [25.1, 'opacity:1;transform:translateX(-100%)'], [35, 'opacity:1;transform:translateX(340%)'], ['36,100', 'opacity:0;transform:translateX(340%)']])}
${k('fdg-out', [['0,42', 'clip-path:circle(0% at 50% 50%);opacity:1'], ['51,90', 'clip-path:circle(75% at 50% 50%);opacity:1'], [96, 'clip-path:circle(75% at 50% 50%);opacity:0'], [100, 'clip-path:circle(0% at 50% 50%);opacity:0']])}
${fade('fdg-fp', [48, 92])}
${k('fdg-ring', [['0,66', 'opacity:0;transform:none'], [69, 'opacity:1;transform:none'], ['78,100', 'opacity:0;transform:scale(1.12)']])}
${k('fdg-arc', [['0,56', 'stroke-dashoffset:1;opacity:1'], ['67,90', 'stroke-dashoffset:0;opacity:1'], [96, 'stroke-dashoffset:0;opacity:0'], [100, 'stroke-dashoffset:1;opacity:0']])}
${k('fdg-req', [['0,51', 'border-color:#3a3a40'], [54, 'border-color:var(--fg, #f7f8f8)'], ['60,100', 'border-color:#3a3a40']])}
${fade('fdg-c0', [0, 50])}${fade('fdg-c1', [53, 92])}

/* 04 轨道合成：四条轨道 252 宽，从 x=48 起；右上角一小块画面预览标题和字幕撞没撞 */
.fcard .fd-tl { --T: 7s; --F: 1.9s; height: 106px; }
.fcard .fdt-lb { position: absolute; left: 10px; font-size: var(--text-tiny, 10px); line-height: 12px; color: var(--muted, #8a8f98); }
.fcard .fdt-tr { position: absolute; left: 48px; top: 42px; width: 252px; height: 54px; }
.fcard .fdt-c { position: absolute; display: block; height: 12px; border-radius: 3px; background: var(--c); box-shadow: 0 0 0 1px #0f0f11; }
.fcard .fdt-c b { display: block; padding-left: 5px; font-size: var(--text-tiny, 10px); line-height: 12px; font-weight: var(--weight-medium, 500); color: #141416; }
.fcard .fdt-snd { opacity: .55; }
.fcard .fdt-ph { position: absolute; top: -5px; bottom: -5px; left: 0; width: 1px; background: var(--fg, #f7f8f8); box-shadow: 0 0 6px #ffffff99; }
.fcard .fdt-pv { position: absolute; right: 10px; top: 8px; width: 56px; height: 28px; border-radius: 3px; border: 1px solid #3a3a40; overflow: hidden; background: color-mix(in srgb, var(--l0) 30%, #141416); }
.fcard .fdt-pt, .fcard .fdt-pc { position: absolute; border-radius: 1.5px; }
.fcard .fdt-pt { left: 8px; top: 8px; width: 34px; height: 6px; background: #f2f2f2; }
.fcard .fdt-pc { left: 14px; top: 12px; width: 30px; height: 5px; background: #d6d6d6; }
.fcard.open .fd .fdt-ph { animation-name: fdt-ph; } .fcard.open .fd .fdt-ti { animation-name: fdt-hl; } .fcard.open .fd .fdt-su { animation-name: fdt-su, fdt-hl; }
.fcard.open .fd .fdt-pt { animation-name: fdt-pt; } .fcard.open .fd .fdt-pc { animation-name: fdt-pc; }
.fcard.open .fd .fdt-b { animation-name: fdt-b; } .fcard.open .fd .fdt-cc { animation-name: fdt-cc; }
${[0, 1, 2, 3].map(i => `.fcard.open .fd .fdt-s${i} { animation-name: fdt-s${i}; }`).join(' ')}
${k('fdt-ph', [[0, 'transform:translateX(0);opacity:1'], ['16,34', 'transform:translateX(70px);opacity:1'], ['46,66', 'transform:translateX(81px);opacity:1'], [86, 'transform:translateX(251px);opacity:1'], [92, 'transform:translateX(251px);opacity:0'], [99, 'transform:translateX(0);opacity:0'], [100, 'transform:translateX(0);opacity:1']])}
${k('fdt-hl', [['0,16', 'box-shadow:0 0 0 1px #0f0f11'], ['19,30', 'box-shadow:0 0 0 1.5px var(--fg, #f7f8f8)'], ['34,100', 'box-shadow:0 0 0 1px #0f0f11']])}
${k('fdt-su', [['0,22', 'transform:none;opacity:1'], ['32,92', 'transform:translateX(50px);opacity:1'], [96, 'transform:translateX(50px);opacity:0'], [98, 'transform:none;opacity:0'], [100, 'transform:none;opacity:1']])}
${k('fdt-pt', [['0,16', 'box-shadow:none'], ['19,30', 'box-shadow:0 0 0 1px var(--acc)'], ['34,100', 'box-shadow:none']])}
${k('fdt-pc', [['0,16', 'box-shadow:none;opacity:1'], ['19,24', 'box-shadow:0 0 0 1px var(--acc);opacity:1'], ['31,96', 'box-shadow:none;opacity:0'], [100, 'box-shadow:none;opacity:1']])}
${k('fdt-b', [['0,46', 'box-shadow:0 0 0 1px #0f0f11;width:6px'], ['49,56', 'box-shadow:0 0 0 1.5px var(--fg, #f7f8f8);width:6px'], ['66,92', 'box-shadow:0 0 0 1px #0f0f11;width:38px;opacity:1'], [96, 'width:38px;opacity:0'], [98, 'width:6px;opacity:0'], [100, 'width:6px;opacity:1']])}
${k('fdt-cc', [['0,56', 'left:86px;width:80px'], ['66,92', 'left:118px;width:48px;opacity:1'], [96, 'left:118px;width:48px;opacity:0'], [98, 'left:86px;width:80px;opacity:0'], [100, 'left:86px;width:80px;opacity:1']])}
${fade('fdt-s0', [0, 15], [35, 46])}${fade('fdt-s1', [17, 33])}${fade('fdt-s2', [48, 67])}${fade('fdt-s3', [70, 92])}

/* 05 渲染成片：胶片（12 帧，每帧 44×25，间隔 4）走过中间的检查窗；第 6 帧是黑帧 */
.fcard .fd-rd { --T: 5.5s; --F: 2.1s; height: 78px; }
.fcard .fdr-strip { position: absolute; left: 10px; top: 38px; display: flex; gap: 4px; }
.fcard .fdr-strip i { position: relative; flex: none; display: block; width: 44px; height: 25px; border-radius: 2px; background-image: var(--strip); background-size: 528px 25px; background-repeat: no-repeat; }
.fcard .fdr-bad::after { content: ''; position: absolute; inset: 0; border-radius: 2px; background: #000; }
.fcard .fdr-bad::before { content: ''; position: absolute; inset: -1px; z-index: 1; border-radius: 3px; border: 1px solid var(--acc); opacity: 0; }
.fcard .fdr-win { position: absolute; left: 131px; top: 33px; width: 48px; height: 35px; border-radius: 4px; border: 1px solid #ffffff59; }
.fcard.open .fd .fdr-strip { animation-name: fdr-strip; } .fcard.open .fd .fdr-bad::after { animation-name: fdr-black; } .fcard.open .fd .fdr-bad::before { animation-name: fdr-flag; }
.fcard.open .fd .fdr-win { animation-name: fdr-win; }
${[0, 1, 2].map(i => `.fcard.open .fd .fdr-s${i} { animation-name: fdr-s${i}; }`).join(' ')}
${k('fdr-strip', [[0, 'transform:translateX(0);opacity:1'], ['30,52', 'transform:translateX(-117px);opacity:1'], ['84,92', 'transform:translateX(-262px);opacity:1'], [96, 'transform:translateX(-262px);opacity:0'], [99, 'transform:translateX(0);opacity:0'], [100, 'transform:translateX(0);opacity:1']])}
${k('fdr-black', [['0,37', 'clip-path:inset(0 0 0 0)'], ['49,97', 'clip-path:inset(100% 0 0 0)'], [100, 'clip-path:inset(0 0 0 0)']])}
${fade('fdr-flag', [30, 50])}
${k('fdr-win', [['0,29', 'border-color:#ffffff59;box-shadow:none'], ['32,50', 'border-color:var(--acc);box-shadow:0 0 10px color-mix(in srgb, var(--acc) 45%, transparent)'], ['54,100', 'border-color:#ffffff59;box-shadow:none']])}
${fade('fdr-s0', [0, 28], [53, 83])}${fade('fdr-s1', [30, 51])}${fade('fdr-s2', [85, 94])}
`;
document.head.appendChild(Object.assign(document.createElement('style'), { textContent: DEMO_CSS }));

// ───────────────────────── 步骤卡片：贴在流水线前面地上的五块牌子 ─────────────────────────
// 位置：沿传送带前侧（读者这边）一条离中线 CARD.lat 的平行线，先磨平（去掉内弯的尖角），再把弯曲压浅（CARD.bend：
// 0 = 拉成直线，1 = 跟传送带一样弯），从左头铺到右头。卡片中心落在这条线上。
// 外形：就是场景里的一块薄板——和传送带用同一台相机的真实投影（正交相机，所以 3D → 屏幕正好是一个 2D 仿射矩阵）：
// 横边 = 线在地上的走向，竖边 = 地上朝读者的方向，近读者那条边着地、远边抬起 CARD.lift 度（0 = 平躺，字会压得很扁）；
// 近边下面再露出一条板厚（CARD.edge）。间距：相邻两块“边到边的空隙”一样大（按每块在屏幕上的实际外形量）。
// 悬停：卡片立起来、转正、展开说明；同时一条 3D 虚线从机器画到卡片（先悬停机器）或从卡片画到机器（先悬停卡片）
let CARD_PATH = [];
const CARD = { path: 'sketch', lat: +(QS.get('cardlat') || 3.3), bend: 0.55, smooth: 0.08, u0: -0.07, u1: 1.03, lift: 22, edge: 5, size: 1.05 };
const ICON = {
  layers: '<path d="M8 2.2 14 5.2 8 8.2 2 5.2z"/><path d="M2 8.2l6 3 6-3"/><path d="M2 11.2l6 3 6-3"/>',
  shield: '<path d="M8 1.8l5.2 1.9v3.8c0 3.1-2.2 5.4-5.2 6.7-3-1.3-5.2-3.6-5.2-6.7V3.7z"/><path d="m5.6 8 1.7 1.7 3.2-3.3"/>',
  spark: '<path d="M7 2.2c.5 2.9 1.9 4.3 4.8 4.8-2.9.5-4.3 1.9-4.8 4.8-.5-2.9-1.9-4.3-4.8-4.8 2.9-.5 4.3-1.9 4.8-4.8z"/><path d="M12.6 10.4c.2 1.2.8 1.8 2 2-1.2.2-1.8.8-2 2-.2-1.2-.8-1.8-2-2 1.2-.2 1.8-.8 2-2z"/>',
  tracks: '<rect x="1.8" y="2.8" width="12.4" height="10.4" rx="1.6"/><path d="M1.8 6.3h12.4M1.8 9.7h12.4M6 2.8v3.5M10.5 6.3v3.4M7.5 9.7v3.5"/>',
  play: '<rect x="1.6" y="2.8" width="12.8" height="10.4" rx="2"/><path d="M6.6 5.9 10.2 8l-3.6 2.1z"/>',
};
const cardsEl = document.createElement('div'); cardsEl.className = 'wf-cards'; stage.appendChild(cardsEl);
const CARDS = Object.fromEntries(STEPS.map(st => {
  const el = document.createElement('button');
  el.className = 'fcard'; el.type = 'button'; el.dataset.part = st.id;
  // 鼠标悬停不靠卡片自己的 pointerenter / leave（卡片会变形，边缘处会来回触发），见 onPointer / cardAt；键盘照常能聚焦
  el.addEventListener('focus', () => setHover(st.id, 'card'));
  el.addEventListener('blur', () => setHover(null));
  cardsEl.appendChild(el);
  return [st.id, { id: st.id, el, body: null, u: 0, anchor: V3(), t: V3(), front: V3(), elem: V3(), end: V3(), e: 0, open: false }];
}));
// 卡片里的字（换语言时重写；写完要重新量外形、重排）
function renderCards() {
  STEPS.forEach((st, i) => {
    const ci = CARD_INFO[st.id], c = CARDS[st.id], n = String(i + 1).padStart(2, '0'), sep = tx(['：', ': ']), dot = tx(['。', '. ']);
    c.el.setAttribute('aria-label', `${n} ${tx(st.name)}${sep}${tx(ci.s)}${dot}${plainText(tx(ci.p))}`);
    c.el.innerHTML = `<span class="fc-body"><span class="fc-head"><svg class="fc-ic" viewBox="0 0 16 16" aria-hidden="true">${ICON[ci.icon]}</svg>`
      + `<b>${tx(st.name)}</b><span class="fc-s">${tx(ci.s)}</span></span>`
      + `<span class="fc-more"><span class="fc-in"><span class="fc-p">${bold(tx(ci.p))}</span>`
      + `<span class="fd fd-${FD[st.id]}" aria-hidden="true">${DEMO[st.id]()}</span></span></span></span>`;
    c.body = c.el.firstChild; c.hc = 0; c.bw = 0; c.slabKey = null;
  });
}
renderCards();
const CARD_U = { write: U.write, check: U.check, gen: U.gen, timeline: U.press, render: U.oven };
// 卡片沿哪条线排：用户在截图上画的线——01 到 02 微微上升、02 附近到顶，往右下沉，最低点在 03 和 04 之间偏 04，
// 从 04 起往上升到 05（第二次画的线把 04 抬高了约 13px，坡也更早开始往上走）。两次画的线按截图里的画框比例取出来，
// 拼成一条、拟合成平滑的五次曲线（和画的线最大差 2.6px），再按当时的相机换算成地面上的坐标（x, z）。
// 头尾各多一个点只用来定两头的走向：画的线收尾时往上一勾，照原样 05 会转到 −30°，尾点往右放平一些
const CARD_LINE = [[-9.66, -3.607], [-7.484, -3.366], [-6.25, -2.835], [-5.284, -2.036], [-4.545, -1.01], [-3.982, 0.192], [-3.538, 1.513], [-3.153, 2.893], [-2.765, 4.27], [-2.315, 5.585], [-1.747, 6.782], [-1.014, 7.814], [-0.079, 8.644], [1.082, 9.248], [2.478, 9.616], [4.098, 9.761], [5.911, 9.713], [7.287, 10.128]];
function cardLinePts(N) {
  if (CARD.path === 'belt') return beltLinePts(N);
  const P = CARD_LINE.map(([x, z]) => V3(x, 0.02, z)), curve = new THREE.CatmullRomCurve3(P, false, 'centripetal');
  // 从第二个点（01 的位置）取到倒数第二个点（05 的位置），按长度均匀取 N+1 个点
  const dense = curve.getSpacedPoints(4000), near = q => { let s = 0, best = 1e9; dense.forEach((d, i) => { const e = d.distanceTo(q); if (e < best) { best = e; s = i / 4000; } }); return s; };
  const s0 = near(P[1]), s1 = near(P[P.length - 2]);
  const out = []; for (let i = 0; i <= N; i++) out.push(curve.getPointAt(lerp(s0, s1, i / N)).setY(0.02));
  return out;
}
// 备选：沿传送带前侧的平行线（磨平、压浅），面板里可以切回来对比
function beltLinePts(N) {
  const M = Math.ceil(CARD.smooth * 3 * N), raw = [];
  for (let i = -M; i <= N + M; i++) { const f = at(lerp(CARD.u0, CARD.u1, i / N)); raw.push(f.p.addScaledVector(f.n, CARD.lat).setY(0.02)); }
  const sg = Math.max(1, CARD.smooth * N), R = Math.ceil(sg * 2.5), sm = [];
  for (let i = M; i <= N + M; i++) {
    const a = V3(); let w = 0;
    for (let j = Math.max(0, i - R); j <= Math.min(raw.length - 1, i + R); j++) { const k = Math.exp(-((j - i) ** 2) / (2 * sg * sg)); a.addScaledVector(raw[j], k); w += k; }
    sm.push(a.multiplyScalar(1 / w));
  }
  const A = sm[0], dir = sm[N].clone().sub(A).normalize();
  return sm.map(p => { const d = p.clone().sub(A), s = d.dot(dir); return A.clone().addScaledVector(dir, s).addScaledVector(d.addScaledVector(dir, -s), CARD.bend); });
}
function placeCards() {
  camera.updateMatrixWorld(); const inv = camera.matrixWorldInverse;
  const N = 1440, pts = cardLinePts(N);
  const vs = pts.map(p => p.clone().applyMatrix4(inv)); CARD_PATH = pts;
  // 沿线排：第一块中心在左头、第五块在右头，中间让相邻两块“边到边的空隙”一样大；每块的外形按它所在位置的真实投影算
  const R3 = new THREE.Matrix3().setFromMatrix4(inv), c0 = Object.values(CARDS)[0], ppu = CW / ((camera.right - camera.left) || 1);
  const k = CARD.size * clamp(CW / 1240, 0.82, 1.1) / ppu, bw = c0.body.offsetWidth || 186, bh = c0.hc || c0.body.offsetHeight || 60;
  const axes = pts.map((_, j) => { const f = cardFrame(pts[Math.max(0, j - 2)], pts[Math.min(N, j + 3)], R3); return [f.X.x * k * bw, f.X.y * k * bw, f.D.x * k * bh, f.D.y * k * bh, f.t, f.n]; });
  const sup = (j, ux, uy) => { const q = axes[j]; return Math.abs(q[0] * ux + q[1] * uy) / 2 + Math.abs(q[2] * ux + q[3] * uy) / 2; };
  const gapOf = (i, j) => { const dx = vs[j].x - vs[i].x, dy = vs[j].y - vs[i].y, L = Math.hypot(dx, dy) || 1e-6; return L - sup(i, dx / L, dy / L) - sup(j, dx / L, dy / L); };
  const chain = g => { const idx = [0]; for (let q = 1; q < STEPS.length; q++) { let j = idx[q - 1] + 1; while (j < N && gapOf(idx[q - 1], j) < g) j++; idx.push(j); } return idx; };
  let lo = -50, hi = 50;
  for (let it = 0; it < 40; it++) { const mid = (lo + hi) / 2; if (chain(mid)[STEPS.length - 1] >= N) hi = mid; else lo = mid; }
  const idx = chain(lo);
  STEPS.forEach((st, i) => {
    const j = Math.min(idx[i], N), c = CARDS[st.id];
    c.u = lerp(CARD.u0, CARD.u1, j / N); c.anchor.copy(pts[j]); c.t.copy(axes[j][4]); c.front.copy(axes[j][5]);
  });
}
// 一块卡片在地上的朝向：t = 线的走向（屏幕上从左往右），n = 地上朝读者的方向，D = 卡片“往下”（近边方向，按抬起角度带一点向下）。
// X、D 是它们在相机坐标里的投影（每个世界单位多少相机单位，y 朝上）
const _Yw = V3(0, 1, 0);
function cardFrame(pa, pb, R3) {
  const t = pb.clone().sub(pa).setY(0).normalize(); if (t.clone().applyMatrix3(R3).x < 0) t.negate();
  const n = V3(-t.z, 0, t.x); if (n.clone().applyMatrix3(R3).y > 0) n.negate();
  const al = CARD.lift * Math.PI / 180, d = n.clone().multiplyScalar(Math.cos(al)).addScaledVector(_Yw, -Math.sin(al));
  return { t, n, X: t.clone().applyMatrix3(R3), D: d.applyMatrix3(R3) };
}
// 卡片也要放进画框（只在宽屏显示卡片时）：卡片中心前后各一截
function frameCards() {
  cardPts.length = 0;
  const ppu = CW / ((camera.right - camera.left) || 1), k = CARD.size * clamp(CW / 1240, 0.82, 1.1) / ppu, al = CARD.lift * Math.PI / 180;
  for (const c of Object.values(CARDS)) {
    const hw = (c.body.offsetWidth || 186) * k / 2, hh = (c.hc || c.body.offsetHeight || 64) * k / 2, th = CARD.edge * k;
    const d = c.front.clone().multiplyScalar(Math.cos(al)).addScaledVector(_Yw, -Math.sin(al));
    for (const sx of [-1, 1]) for (const sy of [-1, 1]) cardPts.push(c.anchor.clone().addScaledVector(c.t, sx * hw).addScaledVector(d, sy * hh).addScaledVector(_Yw, sy > 0 ? -th : 0));
  }
}
function refreshCards() { placeCards(); frameCards(); resize(); frameCards(); resize(); }
// 虚线连到机器的哪一点：这一步的机器（离工位 2.6 以内、当下看得见的零件）包围盒的顶面中心再高一点
function placeElemAnchors() {
  root.updateMatrixWorld(true);
  const shown = o => { for (let q = o; q; q = q.parent) if (!q.visible) return false; return true; };
  for (const st of STEPS) {
    const at0 = at(CARD_U[st.id]).p, b = new THREE.Box3(), bb = new THREE.Box3();
    for (const m of all) {
      if (partOf(m) !== st.id || m.userData.noFrame || !shown(m)) continue;
      if (!m.geometry.boundingBox) m.geometry.computeBoundingBox();
      bb.copy(m.geometry.boundingBox).applyMatrix4(m.matrixWorld);
      const c = bb.getCenter(V3()); if (Math.hypot(c.x - at0.x, c.z - at0.z) > 2.6) continue;
      b.union(bb);
    }
    const c = b.getCenter(V3()); CARDS[st.id].elem.set(c.x, b.max.y + 0.12, c.z);
  }
}
// 每帧：把卡片摆到屏幕上（卡片中心对准线上那一点）。收起 = 场景里的一块薄板（真实投影）；
// 展开 = 立起来转正、原大，上沿大致不动、往下长；可以伸进图下面的留白，伸不下才往上提，太靠边往里挪。两种之间插值
const _ndc = V3();
const toScr = (p, out) => { _ndc.copy(p).project(camera); out.x = (_ndc.x + 1) / 2 * CW; out.y = (1 - _ndc.y) / 2 * CH; return out; };
const _s0 = { x: 0, y: 0 }, _R3 = new THREE.Matrix3();
// 屏幕上一点正下方的地面点（虚线的卡片一头跟着卡片走：卡片立起来、挪位置时，线始终连在卡片上沿正中）
const _gray = new THREE.Raycaster(), _gnd = new THREE.Plane(V3(0, 1, 0), -0.02), _gv = new THREE.Vector2();
const toGround = (x, y, out) => { _gv.set(x / CW * 2 - 1, 1 - y / CH * 2); _gray.setFromCamera(_gv, camera); return _gray.ray.intersectPlane(_gnd, out) || out; };
const secEl = stage.closest('.section') || stage.parentElement;
function layoutCards(rdt) {
  const S = CARD.size * clamp(CW / 1240, 0.82, 1.1);
  camera.updateMatrixWorld(); _R3.setFromMatrix4(camera.matrixWorldInverse);
  const up = _Yw.clone().applyMatrix3(_R3);      // 竖直方向的投影（板厚往下露）
  let maxB = CH - 6;
  if (Object.values(CARDS).some(c => c.e > 0.002)) { const st = stage.getBoundingClientRect(), sec = secEl.getBoundingClientRect(); maxB = Math.max(CH - 6, sec.bottom - parseFloat(getComputedStyle(secEl).paddingBottom) * 0.15 - st.top); }
  for (const c of Object.values(CARDS)) {
    c.e += ((c.open ? 1 : 0) - c.e) * (REDUCED ? 1 : 1 - Math.exp(-12 * rdt));
    if (c.e < 0.002 || !c.hc) { c.hc = c.body.offsetHeight; c.bw = c.body.offsetWidth; }      // 收起时的高、宽
    toScr(c.anchor, _s0);
    const f = cardFrame(c.anchor.clone().addScaledVector(c.t, -0.5), c.anchor.clone().addScaledVector(c.t, 0.5), _R3);
    const A0 = f.X.x * S, B0 = -f.X.y * S, C0 = f.D.x * S, D0 = -f.D.y * S;      // 相机坐标 y 朝上，屏幕 y 朝下
    c.q = { x: _s0.x, y: _s0.y, a: A0, b: B0, c: C0, d: D0, hw: c.bw / 2, hh: c.hc / 2, th: CARD.edge * 1.2 };      // 收起时的外形（给悬停判定用）
    let ox = _s0.x, oy = _s0.y;
    if (c.e > 0.002) {
      const w = c.body.offsetWidth, h = c.body.offsetHeight, top = Math.min(_s0.y - c.hc * Math.abs(D0) / 2, maxB - h);
      ox = clamp(ox, w / 2 + 6, CW - w / 2 - 6); oy = top + h / 2;
    }
    const k = ease(clamp(c.e, 0, 1)), a = lerp(A0, 1, k), b = lerp(B0, 0, k), cc = lerp(C0, 0, k), d = lerp(D0, 1, k);
    const X = lerp(_s0.x, ox, k), Y = lerp(_s0.y, oy, k), hh = c.body.offsetHeight / 2;
    c.el.style.transform = `matrix(${a.toFixed(4)},${b.toFixed(4)},${cc.toFixed(4)},${d.toFixed(4)},${X.toFixed(1)},${Y.toFixed(1)})`;
    // 板厚：把卡片的外形沿“世界竖直向下”一层层往下叠（box-shadow，和卡片同一个圆角），叠出一块实心的板：
    // 侧面和卡片面连在一起，描边沿外轮廓走。竖直向下换算到卡片自己的坐标里是 e = M⁻¹ · (竖直向下的投影)
    const det = A0 * D0 - B0 * C0 || 1, vx = -up.x * S, vy = up.y * S, e1 = (D0 * vx - C0 * vy) / det, e2 = (-B0 * vx + A0 * vy) / det;
    const th = Math.round(CARD.edge), key = `${e1.toFixed(3)},${e2.toFixed(3)},${th}`;
    if (c.slabKey !== key) {
      c.slabKey = key; const fill = [], line = [];
      for (let i = 1; i <= th; i++) { const x = (e1 * i).toFixed(2), y = (e2 * i).toFixed(2); fill.push(`${x}px ${y}px 0 -1px var(--slab-side)`); line.push(`${x}px ${y}px 0 0 var(--slab-line)`); }
      c.body.style.setProperty('--slab', th ? fill.concat(line).join(',') : 'none');
    }
    toGround(X - cc * hh, Y - d * hh, c.end);       // 卡片上沿正中
    c.el.classList.toggle('open', c.e > 0.5 || c.open);
    c.el.style.opacity = INTRO.live ? introK(lineT(c.anchor)).toFixed(3) : '';      // 出场时跟着线一起淡入
    c.el.style.zIndex = c.open ? 3 : 1;
  }
}
// 鼠标在不在某块卡片上（画框坐标）。展开的卡片：展开后的矩形 ∪ 收起时的外形；收起的卡片：收起时的外形（含板厚）
function inQuad(c, x, y) {
  const q = c.q; if (!q) return false;
  const det = q.a * q.d - q.b * q.c || 1, dx = x - q.x, dy = y - q.y, u = (q.d * dx - q.c * dy) / det, v = (-q.b * dx + q.a * dy) / det;
  return Math.abs(u) <= q.hw && v >= -q.hh && v <= q.hh + q.th;
}
function cardAt(x, y) {
  if (getComputedStyle(cardsEl).display === 'none') return null;
  const list = Object.values(CARDS).filter(c => +(c.el.style.opacity || 1) > 0.3), s = stage.getBoundingClientRect();
  for (const c of list) if (c.open) {
    const b = c.body.getBoundingClientRect();
    if ((x >= b.left - s.left && x <= b.right - s.left && y >= b.top - s.top && y <= b.bottom - s.top) || inQuad(c, x, y)) return c;
  }
  for (const c of list) if (!c.open && inQuad(c, x, y)) return c;
  return null;
}
// 3D 虚线：机器顶上 ↔ 卡片。路径是一段二次曲线：从机器顶先水平探向卡片上方，再落到卡片上；按悬停先后决定从哪头开始画
const LINK_N = 64;
const link = new THREE.Line(new THREE.BufferGeometry().setAttribute('position', new THREE.Float32BufferAttribute(new Float32Array((LINK_N + 1) * 3), 3)),
  new THREE.LineDashedMaterial({ color: 0xf2f2f5, dashSize: 0.13, gapSize: 0.09, depthTest: false, depthWrite: false, transparent: true }));
link.layers.set(1); link.renderOrder = 20; link.frustumCulled = false; link.visible = false; scene.add(link);
const linkDots = [0, 1].map(() => { const m = new THREE.Mesh(new THREE.SphereGeometry(0.07, 12, 8), new THREE.MeshBasicMaterial({ color: 0xf2f2f5, depthTest: false, depthWrite: false, transparent: true })); m.layers.set(1); m.renderOrder = 21; m.visible = false; scene.add(m); return m; });
const LINK = { id: null, from: 'scene', p: 0 };
function linkTo(id, from) {
  for (const c of Object.values(CARDS)) c.open = false;
  LINK.id = id; LINK.from = from; LINK.p = REDUCED ? 1 : 0;
  link.visible = !!id; linkDots.forEach(d => (d.visible = false));
  if (!id) return;
  linkCurve(); link.geometry.setDrawRange(0, 0); linkDots[0].visible = true;
  if (from === 'card') CARDS[id].open = true;          // 先悬停卡片：卡片马上展开，虚线往机器画
}
// 自动导览：没在悬停哪一步时，卡片跟着流水线一张张自己展开。出场结束、机械臂第一次开始写画布时展开 01；
// 之后每张都等“上一张那件工件的下一件”走到这一步才换（01 跟第 1 件，02 跟第 2 件走到 02 时，03 跟第 3 件……），
// 工件之间隔两格，所以一张卡停三拍（约 8 秒），不是跟着同一件工件一步一换。05 之后，下一件新工件开始写画布时回到 01。
// 悬停卡片、清单或图里的机器时听悬停的；移开后停 0.6 秒再回到导览当前那张（鼠标从一块卡片划到另一块时不闪）。减少动态时不导览
const TOUR = { k: -1, by: -1, at: -1, wait: 0 };     // 导览到第几张（-1 = 还没开始）、是哪件工件带出来的、在第几拍；wait = 移开悬停后还要等几秒
function tourCycle() {        // 每一拍开工前看一次
  const k = (TOUR.k + 1) % STEPS.length, it = live.find(q => q.slot === k + 1 && !q.ready && q.id > TOUR.by);     // 开场摆好的工件这一步已经做完，不算
  if (!it || cycle <= TOUR.at) return;
  TOUR.k = k; TOUR.by = it.id; TOUR.at = cycle;
  if (TOUR.wait <= 0) syncLink();
}
function tourCard() {
  if (TOUR.k < 0 || getComputedStyle(cardsEl).display === 'none') return null;
  const id = STEPS[TOUR.k].id;
  return TOUR.wait > 0 && id !== LINK.id ? null : id;     // 刚移开悬停：导览那张要是已经开着就留着，没开就先等
}
// 卡片现在听谁的：悬停在某一步上听悬停的，否则听导览的；已经是这张就不重来（不收起再展开）
function syncLink(from = 'scene') {
  const id = CARD_INFO[hoverPart] ? hoverPart : tourCard();
  if (id !== LINK.id) linkTo(id, from);
  else if (id && from === 'card') CARDS[id].open = true;
}
// 曲线：A → B 一段二次曲线，控制点在卡片一头的正上方、和机器顶差不多高（从机器顶先水平探出去，再落到卡片上）
function linkCurve() {
  const c = CARDS[LINK.id], E = c.elem, C = c.end, A = LINK.from === 'card' ? C : E, B = LINK.from === 'card' ? E : C;
  const ctrl = V3(C.x, E.y + 0.2, C.z), pa = link.geometry.attributes.position, v = V3();
  for (let i = 0; i <= LINK_N; i++) {
    const t = i / LINK_N, a = (1 - t) * (1 - t), b = 2 * (1 - t) * t, cc = t * t;
    v.set(0, 0, 0).addScaledVector(A, a).addScaledVector(ctrl, b).addScaledVector(B, cc); pa.setXYZ(i, v.x, v.y, v.z);
  }
  pa.needsUpdate = true; link.computeLineDistances(); link.geometry.computeBoundingSphere();
  linkDots[0].position.copy(A); linkDots[1].position.copy(B);
}
function updateLink(rdt) {
  if (!LINK.id) return;
  linkCurve();
  LINK.p = Math.min(1, LINK.p + rdt / (0.42 * (LINK.slow || 1)));     // slow：调试时放慢
  const k = ease(LINK.p); link.geometry.setDrawRange(0, Math.max(2, Math.ceil(k * LINK_N) + 1));
  if (LINK.p >= 1) linkDots[1].visible = true;
  if (LINK.from === 'scene' && LINK.p > 0.8) CARDS[LINK.id].open = true;     // 先悬停机器：虚线画到卡片，卡片再展开
}

// 离屏：不画、屏幕上的片子暂停；图第一次露出三成时开始出场
new IntersectionObserver(es => {
  const e = es[es.length - 1];
  visible = e.isIntersecting;
  if (e.intersectionRatio >= 0.3) INTRO.go = true;
  for (const d of devs) if (d.film.on) { if (visible && !REDUCED) d.film.video.play().catch(() => { }); else if (!visible) d.film.video.pause(); }
}, { threshold: [0, 0.3] }).observe(stage);
new ResizeObserver(resize).observe(stage);

collectFrame();
resize();                       // 先只按机器取景，拿到缩放；再按卡片在这个缩放下的实际外形重新取景（取景里会再排一次卡片）
placeCards(); frameCards();
placeElemAnchors();
resize(); resize();
for (const A of ARMS) armTo(A, A.cur);
placeSlats(0);
refreshPalette();
// 出场按“整台机器”算位置：每个零件记下它最外层的那个组（机器、托盘、屏幕……）
for (const m of all) { let o = m; while (o.parent && o.parent !== root) o = o.parent; m.userData.top = o; }
startIntro(INTRO.skip);
if (REDUCED) { [1, 3, 5].forEach((sl, i) => Object.assign(pool[i], { d: (U.hopper + sl * PITCH) * LEN, vis: sl !== 5, nLayers: 4, mode: sl >= 4 ? 'strip' : 'tray' })); devs[0].g.visible = true; devCur = 0; showFilm(devs[0]); devs[0].film.video.pause(); devs[0].film.video.currentTime = 3; say(stepName('check'), tx(['（已关闭动画）', '(animation off)']), true); }
sceneUp = true;
requestAnimationFrame(frame);
if (QS.get('tune') === '1') window.__workflow = { PG, devs, pool, at, roll: k => { rollerY = lerp(ROLLER_Y, ROLLER_LOW, k); }, scr: k => { const v = PG[k].g.position.clone().setY(1.2).project(camera); const r = canvas.getBoundingClientRect(); return [r.left + (v.x + 1) / 2 * r.width, r.top + (1 - v.y) / 2 * r.height]; }, live: () => live.map(it => it.slot), stats, U, LEN, hover: setHover, PITCH, TUNE, refreshPalette, forceLit: o => { FORCE_LIT = o; }, ovenWin, G1, INTRO, startIntro, MOUSE, FILMS, showFilm, camera, V3: THREE.Vector3, CARDS, LINK, TOUR, CARD, placeCards, refreshCards, gesture, GEST, cardPath: () => CARD_PATH,
  boneScr: (k, b = 'head', dy = 0) => { const P = PG[k], o = b === 'head' ? P.head : P.wing[b][0]; const v = o.getWorldPosition(V3()); v.y += dy; v.project(camera); const r = canvas.getBoundingClientRect(); return [r.left + (v.x + 1) / 2 * r.width, r.top + (1 - v.y) / 2 * r.height]; },   // 调试用
  pengPos: () => Object.fromEntries(Object.entries(PG).map(([k, p]) => [k, p.g.position.toArray().map(v => +v.toFixed(2))])),
  extremes() { camera.updateMatrixWorld(); const inv = camera.matrixWorldInverse, v = V3(), b = new THREE.Box3(); let r = { x0: [1e9], x1: [-1e9], y0: [1e9], y1: [-1e9] };
    for (const m of all) { if (m.isSkinnedMesh || partOf(m) === 'penguin') continue; b.copy(m.geometry.boundingBox).applyMatrix4(m.matrixWorld);
      for (let i = 0; i < 8; i++) { v.set(i & 1 ? b.max.x : b.min.x, i & 2 ? b.max.y : b.min.y, i & 4 ? b.max.z : b.min.z).applyMatrix4(inv);
        const tag = (m.name || '') + '|' + partOf(m) + '|' + m.geometry.type + '|' + m.position.toArray().map(x => x.toFixed(1));
        if (v.x < r.x0[0]) r.x0 = [v.x, tag]; if (v.x > r.x1[0]) r.x1 = [v.x, tag]; if (v.y < r.y0[0]) r.y0 = [v.y, tag]; if (v.y > r.y1[0]) r.y1 = [v.y, tag]; } }
    return JSON.stringify(r); } };

// 换语言：卡片、清单重写（宽度变了，重新量、重排），右上角的读数下一帧按新语言取
function setLang(lang) {
  const next = lang === 'en' ? 'en' : 'zh';
  if (next === LANG) return;
  LANG = next;
  renderCards(); renderList();
  layoutCards(0); refreshCards();
  if (hoverPart) sayHover(hoverPart);
}
// 字体晚到时卡片的高会变：到了再排一次
document.fonts?.ready.then(() => { for (const c of Object.values(CARDS)) c.hc = 0; layoutCards(0); refreshCards(); });
return { setLang, setFilm };
}
