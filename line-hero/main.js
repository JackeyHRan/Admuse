// 首屏 v2 · 在 v1（卡通渲染 + 光照出来的渐变底）上改三处：
//   ① 拱门回到真折射的玻璃，玻璃里有发光颗粒游动，商品经过时整道拱发光、颗粒更亮；
//   ② 发光门换成机械臂：小人靠着机械臂在笔记本上敲代码，气泡里逐字出代码，写完一行机械臂往商品上加一样东西；
//   ③ 警灯改小：玻璃灯罩，里面能看到转的反光碗和灯芯，光只在灯附近。
// 场景沿用 v0-hero-line-fx：商品随机上线，从洞口升起 → ① 生成 → ② 写代码 → ③ 检查 → 进成片屏。
// 背景不是贴上去的图：地面被一团“光池”照亮，亮度经过一条色带（日出：墨 → 锈红 → 橙 → 桃 → 米白；
// 天空：钴蓝 → 长春花 → 淡紫粉）变成颜色。影子、网格线、物体的暗面和远处的淡出都走同一条色带，所以背景和场景是一体的。
// 两个主题：首屏根元素上的 data-theme="warm" / "sky"。
// 官网里的用法：import { mountLineHero } from '/Admuse/line-hero/main.js'; mountLineHero(根元素, { lang })。
// 嵌入模式（第二屏只要场景、不要左侧文案）：mountLineHero(根元素, { lang, embed: true })。根元素自己定宽高，场景按根元素的尺寸取景；
// 网址里的 layout 参数和移动端裁切都不生效，滚到看得见四分之一才开始出场。
// 页面里只能挂一次（会改 three.js 的全局着色器片段，所以 three 用的是这个文件夹里自己的一份，不和官网的妙妙鹅共用）。
import * as THREE from './vendor/three.module.js';
import { RoundedBoxGeometry } from './vendor/addons/geometries/RoundedBoxGeometry.js';
import { TeapotGeometry } from './vendor/addons/geometries/TeapotGeometry.js';
import { EffectComposer } from './vendor/addons/postprocessing/EffectComposer.js';
import { RenderPass } from './vendor/addons/postprocessing/RenderPass.js';
import { GTAOPass } from './vendor/addons/postprocessing/GTAOPass.js';
import { OutputPass } from './vendor/addons/postprocessing/OutputPass.js';
import { UnrealBloomPass } from './vendor/addons/postprocessing/UnrealBloomPass.js';
import { ShaderPass } from './vendor/addons/postprocessing/ShaderPass.js';
import { FullScreenQuad } from './vendor/addons/postprocessing/Pass.js';

let mounted = null;
export function mountLineHero(ROOT, OPTS = {}) {
if (mounted) return mounted;

// ───────────────────────── 文案 ─────────────────────────
const STR = {
  zh: {
    'nav.examples': '作品', 'nav.how': '原理', 'nav.report': '技术报告', 'nav.docs': '文档',
    eyebrow: '开源 · Video-as-Code',
    'pill.tag': '开源', 'pill.txt': '<b>Video-as-Code</b> 技术报告已发布',
    h1: '<span class="ln">一个对话框，</span><span class="ln">成片即出。</span>',
    lede: 'AdMuse 是纯 AI 成片工作台：脚本、分镜、生成、配音、渲染、交付，<br class="lede-br">全管线由一个对话框驱动，进度实时可见，成片即出即播。',
    'tab.skill': 'Agent skill', 'tab.cli': '命令行', 'tab.demo': '本地样例', copy: '复制', copied: '已复制',
    'note.skill': '在仓库根目录运行，接进 Claude Code、Codex 等任何编码 Agent。',
    'note.cli': '安装 vk 命令行，并检查本机的渲染环境。',
    'note.demo': '六秒的本地样例，不需要模型密钥。',
    'cta.gh': '在 GitHub 上看', 'cta.trailer': '30 秒预告',
    s1: '复刻广告，对上的剪辑点', s2: '盲评三选一，选了我们', s3: '条检查规则，分三段',
    hint: '商品随机上线，换了商品也只重跑 ① 生成；把线上任意一件拖走试试',
    'p.teapot': '茶壶', 'p.perfume': '香水', 'p.phones': '耳机',
    'st.in': '商品', 'st.gen': '生成', 'st.code': '写代码', 'st.check': '检查', 'st.out': '成片',
    'tip.in': '<b>商品</b>白模商品从这个洞口随机升上来，前一件走到一半，下一件就上来了。',
    'tip.gen': '<b>① 生成</b>画布编译成模型请求：白模进去，出来是打好光、搭好布景的素材镜头。<i>输入没变就不重跑。</i>',
    'tip.code': '<b>② 写代码</b>小人敲一行代码，机械臂就往商品上加一样东西：花字、贴纸、价格签。<i>换商品时，这三行原样复用。</i>',
    'tip.check': '<b>③ 检查</b>画布、时间轴、成片三段，共 62 条规则；每条都写明哪个对象、什么问题、怎么修。',
    'tip.out': '<b>成片</b>每做完一件，出口就弹出一块新屏幕，上一块往上升、被网点擦掉。在屏幕上滚动滚轮可以翻看之前的；横屏商品弹出来的是显示器。',
    'ch.worker': '<b>生成工</b>守着模型调用，商品一到就开工。',
    'ch.inspector': '<b>质检员</b>手里那张单子上有 62 条规则。',
    'ch.slacker': '<b>写代码的</b>靠着机械臂敲代码：写完一行，机械臂就加一样东西。', 'b.busy': '在写呢，别催～',
    'b.hey': '喂！放下！', 'b.hey2': '那是我的！', 'b.got': '拿回来了。', 'b.thanks': '这才对嘛。', 'b.awake': '我没睡！',
    'b.regen': '只重跑这一段', 'b.reuse': '代码原样复用 ✓', 'b.ok': '过！', 'b.hi': '你好呀', 'b.go': '开工！',
    toast: '换成「{p}」：只重跑 ① 生成，② 的代码原样复用',
    'code.hd': '这一件，其实是几行代码', 'code.grab': '你拿走的是这段代码', 'code.ft': '拖回去，或者等它被抢回去。',
    stages: ['原料', '已生成', '加了花字', '加了贴纸', '加了价格签', '检查通过'],
    'feed.follow': '关注', 'feed.foryou': '推荐', 'feed.music': '原声 · Admuse',
    'cap.teapot': '一壶好茶，从一行代码开始', 'cap.perfume': '新香上市，限时价', 'cap.phones': '把世界调成静音',
    word: '爆款', likes: ['2.4万', '1386', '分享'], reused: '✓ 复用',
    next1: '作品墙', next2: '画布就是源码', next3: '数据与报告', 'next.note': '下一屏的占位：要点、数据、介绍。这一版只做首屏。',
  },
  en: {
    'nav.examples': 'Examples', 'nav.how': 'How it works', 'nav.report': 'Report', 'nav.docs': 'Docs',
    eyebrow: 'Open source · Video-as-Code',
    'pill.tag': 'OSS', 'pill.txt': '<b>Video-as-Code</b> technical report is out',
    h1: '<span class="ln">One chat box. </span><span class="ln">Finished video out.</span>',
    lede: 'Miao Studio is an all-AI video workbench: script, storyboard, generation, voiceover, rendering and delivery,<br class="lede-br"> the whole pipeline driven from one chat box, with live progress and videos that play the moment they are done.',
    'tab.skill': 'Agent skill', 'tab.cli': 'CLI', 'tab.demo': 'Local demo', copy: 'Copy', copied: 'Copied',
    'note.skill': 'Run from the repo root. Works with Claude Code, Codex or any coding agent.',
    'note.cli': 'Installs the vk CLI and checks your local renderer.',
    'note.demo': 'A six-second local sample. No model key needed.',
    'cta.gh': 'View on GitHub', 'cta.trailer': '30-second trailer',
    s1: 'cuts matched when rebuilding a reference ad', s2: 'picked ours in a blind three-way test', s3: 'checks across canvas, timeline and render',
    hint: 'Products arrive at random; a new product only reruns ① Generate. Drag any piece off the line.',
    'p.teapot': 'Teapot', 'p.perfume': 'Perfume', 'p.phones': 'Headphones',
    'st.in': 'Product', 'st.gen': 'Generate', 'st.code': 'Code', 'st.check': 'Check', 'st.out': 'Output',
    'tip.in': '<b>Product</b>A plain white model rises from this hole, picked at random. The next one starts when the last is halfway down the line.',
    'tip.gen': '<b>① Generate</b>The canvas compiles into model calls: a white model goes in, a lit and staged shot comes out.<i>Skipped when its inputs have not changed.</i>',
    'tip.code': '<b>② Code</b>The bird types a line, and the arm adds one thing to the product: a caption, a sticker, a price tag.<i>The same three lines are reused when you switch products.</i>',
    'tip.check': '<b>③ Check</b>62 rules across canvas, timeline and render. Each names the object, the problem and the fix.',
    'tip.out': '<b>Output</b>Each finished piece pops a new screen out of the slot; the last one rises and dissolves in halftone dots. Scroll over the screen to flip back; 16:9 products get a monitor.',
    'ch.worker': '<b>Generator</b>Minds the model calls.',
    'ch.inspector': '<b>Inspector</b>The clipboard holds 62 rules.',
    'ch.slacker': '<b>Coder</b>Leans on the arm and types. Each finished line, the arm adds one thing.', 'b.busy': 'Typing, hold on…',
    'b.hey': 'Hey! Put it back!', 'b.hey2': 'That’s mine!', 'b.got': 'Got it back.', 'b.thanks': 'Thank you.', 'b.awake': 'Wasn’t sleeping!',
    'b.regen': 'Only this step reruns', 'b.reuse': 'Code reused ✓', 'b.ok': 'Pass!', 'b.hi': 'Hi!', 'b.go': 'On it!',
    toast: 'Switched to {p}: only ① Generate reruns. ② Code is reused as-is.',
    'code.hd': 'This piece is really a few lines of code', 'code.grab': 'You grabbed this code', 'code.ft': 'Drag it back, or wait for it to be taken back.',
    stages: ['raw', 'generated', 'captioned', 'stickered', 'priced', 'checked'],
    'feed.follow': 'Following', 'feed.foryou': 'For You', 'feed.music': 'Original sound · Admuse',
    'cap.teapot': 'A good pot of tea starts with one line of code', 'cap.perfume': 'New scent, launch price', 'cap.phones': 'Turn the world down',
    word: 'HOT', likes: ['24K', '1,386', 'Share'], reused: '✓ reused',
    next1: 'Showcase', next2: 'The canvas is the source', next3: 'Numbers and report', 'next.note': 'Placeholder for the next sections. This draft covers the hero only.',
  },
};
const CMDS = { skill: 'npx skills add ./videokit', cli: 'pip install -e ./videokit && vk doctor', demo: 'vk template native-code --output demo' };
const params = new URLSearchParams(location.search);
const EMBED = OPTS.embed === true;
let LANG = OPTS.lang === 'en' ? 'en' : 'zh';
const t = k => STR[LANG][k] ?? k;

/* ───────────────────────── 主题 ─────────────────────────
   ramp：光照强度 0..1 → 颜色（sRGB，线性插值，和 CSS 渐变一样）。地面、影子、网格线、远处的淡出都查这条色带。
   pool：光池。竖向一层（上暗下亮）+ 场景底下一团亮，位置跟着布局走（见 layout()）。
   物体：亮面 = 固有色 × 阳光色；暗面 = 固有色 × 暗面色 + 一点地面反光；边缘两色轮廓光；暗处慢慢融进地面颜色。 */
const THEMES = {
  warm: {
    // AdMuse 的日出：墨 → 锈红 → 橙 → 桃 → 米白（位置照它的 CSS 渐变）
    ramp: [[0, '#140a05'], [0.12, '#1c0d06'], [0.2, '#2a1309'], [0.36, '#511807'], [0.5, '#7a2306'], [0.7, '#ff5b14'], [0.78, '#ff7a2e'], [0.9, '#ffc9a3'], [1, '#f8f4ee']],
    vTop: 0.06, vBot: 1.0, poolAmt: 0.34,
    sun: '#ffeedd', sunI: 1, shadeMul: '#c88a86', bounce: 0.16, lift: 0.42, fog: 0.62,
    rimA: '#ffd2a1', rimB: '#ffadc6', rim: 0.16, dot: '#e7b49c', groundSh: 0.42, grid: 0.55, gridOff: 0.075,
    page: '#f8f4ee', blob: '#7a2306',
    pal: {
      body: '#fff6ec', track: '#c4b2ff', trackSide: '#9c88ff', start: '#3d5cff', end: '#ffc23a', hole: '#2a1309',
      gateCode: '#1fb79b', gateCheck: '#ff5a8a', phone: '#fff6ec', stand: '#3d5cff', glass: '#ffe7d6', neon: '#ff7a2e',
      beak: '#ff7d5c', blush: '#ff8fb0', hatWorker: '#ff5b14', hatSlacker: '#a88bff', eye: '#1a0e08', finishA: '#1a0e08', finishB: '#fff6ec',
      slot: '#5a3df0', slotRim: '#a08aff',                                  // 出口：黄砖上的紫色胶囊口，边一圈浅紫
      grad: ['#ff5b14', '#ffc23a', '#ff5a8a', '#8b74ff'],                   // 新屏幕没内容时流动的渐变
      irisIn: '#fff4d6', irisOut: '#ffb35c', irisEdge: '#ff7a2e',           // 起点光圈里透出来的光
      blade: '#2e2163', bladeLine: '#7b62ff',                               // 光圈叶片：深色，白色商品升上来时不会糊在一起
    },
  },
  sky: {
    // mesq 的天空：钴蓝 → 长春花蓝 → 淡紫 → 粉（从它首屏取的色）
    ramp: [[0, '#2457f0'], [0.18, '#3466f6'], [0.32, '#4a80f8'], [0.5, '#5c9efa'], [0.62, '#6dadfc'], [0.72, '#86b6fa'], [0.82, '#a7bef7'], [0.91, '#c4c2f2'], [1, '#ecd3ec']],
    vTop: 0.0, vBot: 1.0, poolAmt: 0.3,
    sun: '#fffaf3', sunI: 1, shadeMul: '#a9aaf2', bounce: 0.12, lift: 0.6, fog: 0.5,
    rimA: '#a6f2ff', rimB: '#ffb4e4', rim: 0.2, dot: '#b9b5f2', groundSh: 0.38, grid: 1.0, gridOff: 0.17,
    page: '#ead9ef', blob: '#2c3bb8',
    pal: {
      body: '#ffffff', track: '#b0a2ff', trackSide: '#8d7ef7', start: '#ffd23f', end: '#4338ca', hole: '#23206a',   // 终点砖：深靛蓝（比天空的蓝更深更偏紫，不会和地面混），配黄色出口
      gateCode: '#3fcf7e', gateCheck: '#8d6bff', phone: '#ffffff', stand: '#ffd23f', glass: '#e8eeff', neon: '#ff4f8b',
      beak: '#ff8a6e', blush: '#ff9ccc', hatWorker: '#ff7a1a', hatSlacker: '#b08cff', eye: '#17164a', finishA: '#17164a', finishB: '#ffffff',
      slot: '#ffd23f', slotRim: '#fff0a0',                                  // 出口：深靛蓝砖上的黄色胶囊口，边一圈浅黄
      grad: ['#3d6bff', '#ff4f8b', '#ffd23f', '#8d6bff'],
      irisIn: '#ffffff', irisOut: '#c9d6ff', irisEdge: '#8fa2ff',
      blade: '#1e2a78', bladeLine: '#7d8cff',
    },
  },
  mono: {
    // 官网第二屏的黑白线框版：地面是墨黑到灰白的光池，物体只用白和几档灰，轮廓光取白
    ramp: [[0, '#08090a'], [0.12, '#0c0d0f'], [0.2, '#111214'], [0.36, '#1b1d20'], [0.5, '#26282c'], [0.7, '#3d4046'], [0.78, '#52565d'], [0.9, '#6b7079'], [1, '#82878f']],
    vTop: 0.06, vBot: 1.0, poolAmt: 0.22,
    sun: '#ffffff', sunI: 1, shadeMul: '#9aa0aa', bounce: 0.14, lift: 0.5, fog: 0.5,
    rimA: '#ffffff', rimB: '#c8ccd4', rim: 0.22, dot: '#8a8f98', groundSh: 0.5, grid: 0.5, gridOff: 0.12,
    page: '#08090a', blob: '#26282c',
    pal: {
      body: '#f7f8f8', track: '#c8ccd4', trackSide: '#8a8f98', start: '#f7f8f8', end: '#f7f8f8', hole: '#08090a',
      gateCode: '#f7f8f8', gateCheck: '#f7f8f8', phone: '#f7f8f8', stand: '#dfe2e8', glass: '#eceef2', neon: '#ffffff',
      beak: '#c8ccd4', blush: '#e6e8ec', hatWorker: '#f7f8f8', hatSlacker: '#8a8f98', eye: '#08090a', finishA: '#08090a', finishB: '#f7f8f8',
      slot: '#dfe2e8', slotRim: '#ffffff',
      grad: ['#f7f8f8', '#8a8f98', '#f7f8f8', '#c8ccd4'],
      irisIn: '#ffffff', irisOut: '#b4bcd0', irisEdge: '#f7f8f8',
      blade: '#141516', bladeLine: '#f7f8f8',
    },
  },
};
const THEME = THEMES[ROOT.dataset.theme] ? ROOT.dataset.theme : 'warm';
const TH = THEMES[THEME];
// 线框模式：根元素带 data-wireframe 时，所有网格按线框画（黑白主题用）
const WIREFRAME = ROOT.hasAttribute('data-wireframe');
// 可调参数（原型参数面板里都能拖，代码里每帧都读这里）
const TUNE = {
  follow: true, followAmt: 1, sunSide: 0.33, sunFront: 0.94, sunEl: 40,     // 光：跟随鼠标、默认方向（右 / 前的分量）、太阳高度
  dotCell: 5,                                                                // 网点格子大小（像素，乘分辨率）
  beltSpeed: 1.15, slatPeriod: 0.75, typeCps: 38, runSpeed: 3.6,             // 流水线：商品速度、传送带每挪一节的间隔、打字速度、小人跑速
  archGlow: 1, moteBright: 1, forceGlow: false,                              // 拱门：发光强度、颗粒亮度、一直亮着
  beaconBright: 1, beamOpacity: 0.42,                                        // 警灯：亮度、光束浓淡
  popTime: 0.7, popBounce: 1, wipeTime: 0.72,                                // 换屏：弹出时长、回弹幅度、网点擦除时长
};

// ───────────────────────── 小工具 ─────────────────────────
const V3 = (x = 0, y = 0, z = 0) => new THREE.Vector3(x, y, z);
const { clamp, lerp } = THREE.MathUtils;
const smooth = x => { x = clamp(x, 0, 1); return x * x * (3 - 2 * x); };
const backOut = x => { x = clamp(x, 0, 1); const c1 = 1.9, c3 = c1 + 1; return 1 + c3 * Math.pow(x - 1, 3) + c1 * Math.pow(x - 1, 2); };
const damp = (a, b, k, dt) => lerp(a, b, 1 - Math.exp(-k * dt));
const angDiff = (a, b) => { let d = (b - a) % (Math.PI * 2); if (d > Math.PI) d -= Math.PI * 2; if (d < -Math.PI) d += Math.PI * 2; return d; };
const angDamp = (a, b, k, dt) => a + angDiff(a, b) * (1 - Math.exp(-k * dt));
const rand = (a, b) => a + Math.random() * (b - a);
const SANS = '"PingFang SC","Hiragino Sans GB","Noto Sans CJK SC","Microsoft YaHei","Inter",-apple-system,sans-serif';
const MONO = '"SF Mono","JetBrains Mono",Menlo,Consolas,"Noto Sans Mono CJK SC",monospace';
const $ = s => ROOT.querySelector(s);
function canvasTex(w, h, draw) {
  const c = document.createElement('canvas'); c.width = w; c.height = h;
  const g = c.getContext('2d'); draw(g, w, h);
  const tx = new THREE.CanvasTexture(c); tx.colorSpace = THREE.SRGBColorSpace; tx.anisotropy = 4;
  tx.userData.ctx = g; return tx;
}
function rr(g, x, y, w, h, r) { g.beginPath(); g.roundRect(x, y, w, h, r); }

// ───────────────────────── 渲染器 ─────────────────────────
const canvas = $('#scene');
let renderer;
try { renderer = new THREE.WebGLRenderer({ canvas, antialias: false, powerPreference: 'high-performance' }); }
catch (e) { const p = document.createElement('p'); p.className = 'nogl'; p.textContent = '这台设备没法运行 WebGL，3D 场景显示不了。'; ROOT.appendChild(p); throw e; }
renderer.shadowMap.enabled = true;
renderer.shadowMap.type = THREE.BasicShadowMap; // 过滤自己做（PCSS，见下）
renderer.toneMapping = THREE.NoToneMapping;     // 卡通着色的颜色是算好的，不再压高光；色带和页面的 CSS 颜色才能对上
renderer.transmissionResolutionScale = 0.5;     // 玻璃后面那张图用半分辨率，玻璃本来就有点虚
const UNLIT = new THREE.Color(1, 1, 1);
const USE_GTAO = params.get('ao') === '1';      // 屏幕空间 AO 默认关，换成烘焙的地面 AO；?ao=1 可对比
let DOTS = !WIREFRAME && params.get('dots') !== '0';
const MISPRINT = params.get('misprint') === '1';
const GOVERN = params.get('gov') !== '0';
const DBG = params.get('dbg') || '';
const FORCE_GLOW = params.get('glow') === '1';   // 调试：让拱门一直亮着
let SHOW_LABELS = params.get('labels') === '1';      // 每个步骤上面的文字标签：默认不显示，原型控制条上可以打开
const MAX_DT = +(params.get('maxdt') || 0.05);
// 分辨率档位：帧率掉下来就降一档，稳了再试着升回去
// 只有一档画质：分辨率最高 1.25 倍（不再有“高”）
const DPR_TIERS = [1.25, 1, 0.85];
const dprCap = () => Math.min(window.devicePixelRatio || 1, 1.25);
let dprTier = 0;
const dprNow = () => Math.min(dprCap(), DPR_TIERS[dprTier]);

/* ── 柔阴影（PCSS）：先找挡光物离多远，再按距离放大采样半径。贴地处锐，离得越远越虚。
   用 BasicShadowMap（深度可读），light.shadow.radius 当作光源的角大小 ── */
const SH_W = 14, SH_D = 29.5;                   // 阴影相机的宽度和深度范围，和下面 sun.shadow.camera 对应
THREE.ShaderChunk.shadowmap_pars_fragment = THREE.ShaderChunk.shadowmap_pars_fragment
  .replace('#ifdef USE_SHADOWMAP', `#ifdef USE_SHADOWMAP
  // 受光面在阴影贴图里的深度坡度（dz/du, dz/dv）：采样点挪开多远，比较深度就跟着挪多少，斜着受光的地面才不会自己挡自己
  vec2 rpdb( vec3 c ) {
    vec3 dx = dFdx( c ), dy = dFdy( c );
    float det = dx.x * dy.y - dx.y * dy.x;
    if ( abs( det ) < 1e-14 ) return vec2( 0.0 );
    vec2 g = vec2( dy.y * dx.z - dx.y * dy.z, dx.x * dy.z - dy.x * dx.z ) / det;
    float m = length( g );
    return m > 1.5 ? g * ( 1.5 / m ) : g;
  }
  #if !defined( SHADOWMAP_TYPE_PCF ) && !defined( SHADOWMAP_TYPE_VSM )
  float pcssShadow( sampler2D map, vec2 uv, float z, float size, vec2 g ) {
    float a = 6.2831853 * fract( 52.9829189 * fract( dot( gl_FragCoord.xy, vec2( 0.06711056, 0.00583715 ) ) ) );
    float reach = size * ${(3.2 / SH_W).toFixed(4)}, sum = 0.0, n = 0.0;
    for ( int i = 0; i < 10; i ++ ) {
      float t = float( i ) * 2.399963 + a;
      vec2 o = sqrt( ( float( i ) + 0.5 ) / 10.0 ) * vec2( cos( t ), sin( t ) ) * reach;
      float zr = z + dot( g, o );
      float d = texture2D( map, uv + o ).r;
      if ( d < zr - 0.0015 ) { sum += zr - d; n += 1.0; }
    }
    if ( n < 0.5 ) return 1.0;
    float rad = clamp( ( sum / n ) * ${(SH_D / SH_W).toFixed(4)} * size, 0.0004, reach );
    float lit = 0.0;
    for ( int i = 0; i < 18; i ++ ) {
      float t = float( i ) * 2.399963 + a + 1.3;
      vec2 o = sqrt( ( float( i ) + 0.5 ) / 18.0 ) * vec2( cos( t ), sin( t ) ) * rad;
      lit += step( z + dot( g, o ) - 0.0008, texture2D( map, uv + o ).r );
    }
    return lit / 18.0;
  }
  #endif`)
  .replace(/bool inFrustum = /g, 'vec2 rg = rpdb( shadowCoord.xyz );\n\t\t\tbool inFrustum = ')
  .replace('shadow = step( shadowCoord.z, depth );', 'shadow = pcssShadow( shadowMap, shadowCoord.xy, shadowCoord.z, shadowRadius, rg );');

/* ── 卡通着色（参考 mesq 的扁平非真实感渲染）──
   太阳不再按物理算亮度，只决定三件事：这一面朝不朝光（htNL）、在不在影子里（htSh）、光从哪来（htL）。
   最后由 toonShade 拼颜色：亮面 / 暗面两色、硬边高光、两色轮廓光、暗面网点、暗处融进地面颜色。
   点光、聚光（门里的绿光、警灯扫地的光斑）照旧按物理加在上面。 ── */
const HT = { htAmt: { value: 1 }, htCell: { value: 6 } };
const hexVec = hex => { const h = parseInt(hex.slice(1), 16); return new THREE.Vector3((h >> 16 & 255) / 255, (h >> 8 & 255) / 255, (h & 255) / 255); };
const TOON = {
  uRamp: { value: TH.ramp.map(([, c]) => hexVec(c)) },
  uRampPos: { value: TH.ramp.map(([p]) => p) },
  uPoolVP: { value: new THREE.Matrix4() },          // 主相机的投影：把地面上的点换成屏幕位置
  uPoolAmt: { value: 1 },                            // 成片屏里的小画面不用光池（画它之前设成 0）
  uPool: { value: new THREE.Vector4(0.66, 0.55, 0.3, 0.42) },   // 光池中心（屏幕 0..1，y 向下）和半径，layout() 里按布局改
  uPoolK: { value: new THREE.Vector3(TH.vTop, TH.vBot, TH.poolAmt) },   // 竖向：顶端、底端的亮度；光池加多少
  uSunTint: { value: new THREE.Color(TH.sun).multiplyScalar(TH.sunI) },
  uShadeMul: { value: new THREE.Color(TH.shadeMul) },
  uToon: { value: new THREE.Vector4(TH.bounce, TH.lift, TH.fog, TH.groundSh) },   // 暗面吃多少地面反光、最暗处压到多暗、融进地面多少、影子把地面压暗多少
  uRimA: { value: new THREE.Color(TH.rimA) }, uRimB: { value: new THREE.Color(TH.rimB) },
  uDotTint: { value: new THREE.Color(TH.dot) },
  uGrid: { value: new THREE.Vector2(TH.grid, TH.gridOff) },   // 网格线：浓淡、比所在位置暗多少
};
const N_RAMP = TH.ramp.length;
const DIR_INFO_LINE = 'getDirectionalLightInfo( directionalLight, directLight );';
const DIR_SHADOW_LINE = 'directLight.color *= ( directLight.visible && receiveShadow ) ? getShadow( directionalShadowMap[ i ], directionalLightShadow.shadowMapSize, directionalLightShadow.shadowIntensity, directionalLightShadow.shadowBias, directionalLightShadow.shadowRadius, vDirectionalShadowCoord[ i ] ) : 1.0;';
if (!THREE.ShaderChunk.lights_fragment_begin.includes(DIR_SHADOW_LINE) || !THREE.ShaderChunk.lights_fragment_begin.includes(DIR_INFO_LINE) || !THREE.ShaderChunk.shadowmap_pars_fragment.includes('pcssShadow( shadowMap')) console.warn('shader patch did not apply');
THREE.ShaderChunk.lights_pars_begin += `
uniform float htAmt, htCell;
uniform vec3 uRamp[ ${N_RAMP} ]; uniform float uRampPos[ ${N_RAMP} ];
uniform mat4 uPoolVP; uniform float uPoolAmt; uniform vec4 uPool; uniform vec3 uPoolK;
uniform vec3 uSunTint, uShadeMul, uRimA, uRimB, uDotTint; uniform vec4 uToon; uniform vec2 uGrid;
// 色带：sRGB 里线性插值（和 CSS 渐变一样），最后换回线性空间
vec3 toonRamp( float x ) {
  x = clamp( x, 0.0, 1.0 );
  vec3 c = uRamp[ 0 ];
  for ( int i = 1; i < ${N_RAMP}; i ++ ) c = mix( c, uRamp[ i ], clamp( ( x - uRampPos[ i - 1 ] ) / max( 1e-4, uRampPos[ i ] - uRampPos[ i - 1 ] ), 0.0, 1.0 ) );
  return sRGBTransferEOTF( vec4( c, 1.0 ) ).rgb;
}
// 光池：这一点脚下的地面投到屏幕上，竖向上暗下亮，再加场景底下那一团亮
float toonPool( vec3 w ) {
  vec4 c = uPoolVP * vec4( w.x, 0.0, w.z, 1.0 );
  vec2 s = vec2( c.x / c.w * 0.5 + 0.5, 0.5 - c.y / c.w * 0.5 );
  vec2 d = ( s - uPool.xy ) / uPool.zw;
  float v = mix( uPoolK.x, uPoolK.y, clamp( s.y, 0.0, 1.0 ) ) + uPoolK.z * exp( - dot( d, d ) );
  return mix( 1.0, clamp( v, 0.0, 1.0 ), uPoolAmt );
}
// 45° 网点：越暗点越大
vec3 toonDots( float s ) {
  vec2 hp = gl_FragCoord.xy / htCell;
  hp = vec2( hp.x + hp.y, hp.x - hp.y ) * 0.70710678;
  float hd = length( fract( hp ) - 0.5 );
  float hr = 0.5 * sqrt( smoothstep( 0.25, 1.0, s ) );
  float aa = 0.8 / htCell;
  float dm = ( 1.0 - smoothstep( hr - aa, hr + aa, hd ) ) * step( 0.02, hr );
  return mix( vec3( 1.0 ), uDotTint, dm * htAmt );
}
`;
THREE.ShaderChunk.lights_fragment_begin = 'float htSh = 1.0, htNL = 1.0; vec3 htL = vec3( 0.0, 0.0, 1.0 );\n' + THREE.ShaderChunk.lights_fragment_begin
  .replace(DIR_INFO_LINE, DIR_INFO_LINE + '\n\t\thtNL = dot( geometryNormal, directLight.direction ); htL = directLight.direction;')
  .replace(DIR_SHADOW_LINE, DIR_SHADOW_LINE.replace('directLight.color *= ', 'htSh = ') + '\n\t\tdirectLight.color *= 0.0;')
  // 没有阴影的太阳（成片屏里的小画面）也不按物理加光
  .replace('#if defined( USE_SHADOWMAP ) && ( UNROLLED_LOOP_INDEX < NUM_DIR_LIGHT_SHADOWS )\n\t\tdirectionalLightShadow', 'directLight.color *= 0.0;\n\t\t#if defined( USE_SHADOWMAP ) && ( UNROLLED_LOOP_INDEX < NUM_DIR_LIGHT_SHADOWS )\n\t\tdirectionalLightShadow');
// 拼颜色（放在 opaque_fragment 前面）。rim 是每个材质自己的轮廓光强度
const TOON_SHADE = `
{
  vec3 A = diffuseColor.rgb;
  float I = toonPool( vToonW );
  vec3 env = toonRamp( I );
  float band = smoothstep( -0.03, 0.09, htNL ) * smoothstep( 0.22, 0.72, htSh );
  float lift = mix( uToon.y, 1.0, smoothstep( 0.04, 0.72, I ) );
  vec3 col = mix( A * uShadeMul * lift + env * uToon.x * ( 1.0 - band ), A * uSunTint * lift, band );
  vec3 hv = normalize( htL + vec3( 0.0, 0.0, 1.0 ) );
  col += uSunTint * lift * band * 0.5 * smoothstep( 0.6, 0.18, roughnessFactor ) * smoothstep( 0.955, 0.972, dot( normal, hv ) );
  col += mix( uRimA, uRimB, normal.x * 0.5 + 0.5 ) * pow( 1.0 - saturate( normal.z ), 2.6 ) * uToonRim * ( 0.45 + 0.55 * band ) * lift;
  col *= mix( vec3( 1.0 ), toonDots( 1.0 - band ), 0.55 );   // 物体上的网点淡一些，地上的影子里才是主角
  col = mix( col, env, uToon.z * ( 1.0 - smoothstep( 0.1, 0.62, I ) ) );
  outgoingLight = col + reflectedLight.directDiffuse + totalEmissiveRadiance;
}
`;
const TOON_VERT = `
vec4 toonW4 = vec4( transformed, 1.0 );
#ifdef USE_INSTANCING
  toonW4 = instanceMatrix * toonW4;
#endif
vToonW = ( modelMatrix * toonW4 ).xyz;`;
/* ── 出场：每个部件从地下冒上来，同时用网点“长”出来（网点洞从大缩到无）。
   一个全局计时 uIntroT；每个材质的 uRv 决定按什么算出场进度：
   x=0 按物体原点在线上的位置（整块一起出来，“按部件”），x=1 按这一点自己的位置（传送带从起点一路长到终点），
   x=2 直接用 y 的值（小人、地面这类自己管的）；z 是往下沉多少（0 = 不升起，只用网点淡入）。
   阴影的深度图也加了同样的下沉，影子跟着部件一起冒出来。 ── */
const INTRO_U = { uIntroT: { value: 0 } };
const INTRO_FN = `
uniform float uIntroT; uniform vec3 uRv;
float introRev( vec3 o, vec3 f ) {
  if ( uRv.x > 1.5 ) return uRv.y;
  vec3 p = uRv.x > 0.5 ? f : o;
  vec2 A = vec2( 0.0, 2.55 ), D = vec2( 2.5, -6.43 );
  float t = clamp( dot( p.xz - A, D ) / dot( D, D ), 0.0, 1.0 );
  return clamp( ( uIntroT - ( 0.35 + t * 1.5 ) ) / 0.75, 0.0, 1.0 );
}`;
const INTRO_VERT = `
{
  vec4 iw = vec4( transformed, 1.0 );
  #ifdef USE_INSTANCING
    iw = instanceMatrix * iw;
  #endif
  iw = modelMatrix * iw;
  vRev = introRev( modelMatrix[ 3 ].xyz, iw.xyz );
  if ( vRev < 1.0 && uRv.z > 0.0 ) { iw.y -= ( 1.0 - ( 1.0 - pow( 1.0 - vRev, 3.0 ) ) ) * 0.9 * uRv.z; gl_Position = projectionMatrix * viewMatrix * iw; }
}`;
const INTRO_FRAG = `
if ( vRev < 1.0 ) { vec2 rp = gl_FragCoord.xy / ( htCell * 1.6 ); rp = vec2( rp.x + rp.y, rp.x - rp.y ) * 0.70710678; if ( length( fract( rp ) - 0.5 ) < ( 1.0 - vRev ) * 0.75 ) discard; }`;
const rvOf = m => (m.userData.rv?.isVector3 ? m.userData.rv : new THREE.Vector3(...(m.userData.rv || [0, 1, 1])));
function introInject(sh, m, depth = false) {
  // 深度图里所有东西都按“这一点自己的位置”算出场（传送带是一路长出来的，影子也要跟着一路长）
  sh.uniforms.uIntroT = INTRO_U.uIntroT; sh.uniforms.uRv = { value: depth ? new THREE.Vector3(1, 0, 1) : rvOf(m) };
  sh.vertexShader = sh.vertexShader.replace('#include <common>', '#include <common>\nvarying float vRev;' + INTRO_FN)
    .replace('#include <project_vertex>', '#include <project_vertex>' + INTRO_VERT);
  // 影子的深度图：还没出来多少的部件不投影（高的部件下沉 0.9 还露在地面上，不这样会先看到影子）
  sh.fragmentShader = sh.fragmentShader.replace('#include <common>', '#include <common>\nvarying float vRev;')
    .replace('#include <clipping_planes_fragment>', '#include <clipping_planes_fragment>' + (depth ? '\nif ( vRev < 0.35 ) discard;' : INTRO_FRAG));
}
function toonInject(sh, m, shade = TOON_SHADE) {
  Object.assign(sh.uniforms, HT, TOON);
  introInject(sh, m);
  sh.uniforms.uToonRim = { value: m.userData.rim ?? TH.rim };
  sh.vertexShader = sh.vertexShader.replace('#include <common>', '#include <common>\nvarying vec3 vToonW;')
    .replace('#include <project_vertex>', '#include <project_vertex>' + TOON_VERT);
  sh.fragmentShader = sh.fragmentShader.replace('#include <common>', '#include <common>\nvarying vec3 vToonW;\nuniform float uToonRim;')
    .replace('#include <opaque_fragment>', shade + '#include <opaque_fragment>');
}
// 玻璃（拱门、警灯罩）：保留物理折射（透过去看到的是后面已经画好的卡通场景），只在上面加两色轮廓光和一道硬边亮斑
function glassInject(sh, m) {
  Object.assign(sh.uniforms, HT, TOON);
  introInject(sh, m);
  sh.uniforms.uGlassRim = { value: m.userData.rim ?? 0.8 };
  sh.fragmentShader = sh.fragmentShader.replace('#include <common>', '#include <common>\nuniform float uGlassRim;')
    .replace('#include <opaque_fragment>', `{
      float fr = pow( 1.0 - saturate( normal.z ), 2.0 );
      vec3 hv = normalize( htL + vec3( 0.0, 0.0, 1.0 ) );
      outgoingLight += mix( uRimA, uRimB, normal.x * 0.5 + 0.5 ) * fr * uGlassRim + vec3( smoothstep( 0.93, 0.945, dot( normal, hv ) ) ) * 0.85;
    }
    #include <opaque_fragment>`);
}
// 传送带顶面：一节一节的板（每节 SLAT 长），板缝细细一条；整条带子一节一节往前挪（BELT.uBeltOff，见 step()）
const SLAT = 0.24, BELT = { uBeltOff: { value: 0 } };
function beltInject(sh) {
  sh.uniforms.uBeltOff = BELT.uBeltOff;
  sh.vertexShader = sh.vertexShader.replace('#include <common>', '#include <common>\nattribute vec2 aBelt;\nvarying vec2 vBelt;')
    .replace('#include <begin_vertex>', '#include <begin_vertex>\nvBelt = aBelt;');
  sh.fragmentShader = sh.fragmentShader.replace('#include <common>', '#include <common>\nvarying vec2 vBelt;\nuniform float uBeltOff;')
    .replace('#include <color_fragment>', `#include <color_fragment>
    {
      float bx = ( vBelt.x - uBeltOff ) / ${SLAT.toFixed(3)};
      float f = fract( bx ), px = fwidth( bx );
      float seam = 1.0 - smoothstep( px * 0.7, px * 1.9, min( f, 1.0 - f ) );
      float plate = smoothstep( 0.0, 0.2, f ) * smoothstep( 1.0, 0.8, f );
      diffuseColor.rgb *= ( 1.0 - 0.3 * seam ) * mix( 0.92, 1.0, plate );
    }`);
}
// 网点擦除（成片屏往上升时，从上往下被一个个网点吃掉）：wc 是这一高度被擦掉的程度，网点洞从小长到大
const WIPE_GLSL = yExpr => `{
  float wh = clamp( ( ${yExpr} - uWY0 ) / max( 1e-3, uWY1 - uWY0 ), 0.0, 1.0 );
  float wc = clamp( ( wh - ( 1.0 - uWipe * 1.45 ) ) / 0.45, 0.0, 1.0 );
  vec2 wp = gl_FragCoord.xy / ( uWCell * 1.7 ); wp = vec2( wp.x + wp.y, wp.x - wp.y ) * 0.70710678;
  if ( wc > 0.0 && length( fract( wp ) - 0.5 ) < wc * 0.75 ) discard;
}`;
function wipeInject(sh, U) {
  Object.assign(sh.uniforms, { uWipe: U.wipe, uWY0: U.y0, uWY1: U.y1, uWCell: HT.htCell });
  sh.fragmentShader = sh.fragmentShader.replace('#include <common>', '#include <common>\nuniform float uWipe, uWY0, uWY1, uWCell;')
    .replace('#include <clipping_planes_fragment>', '#include <clipping_planes_fragment>\n' + WIPE_GLSL('vToonW.y'));
}
// 起点光圈的叶片：只在圆口里面画，转出去的部分就像藏到了边圈底下
function irisInject(sh, I) {
  sh.uniforms.uIC = { value: I.c }; sh.uniforms.uIR = { value: I.r };
  sh.fragmentShader = sh.fragmentShader.replace('#include <common>', '#include <common>\nuniform vec2 uIC; uniform float uIR;')
    .replace('#include <clipping_planes_fragment>', '#include <clipping_planes_fragment>\nif ( length( vToonW.xz - uIC ) > uIR ) discard;');
}
THREE.Material.prototype.onBeforeCompile = function (sh) {
  if (this.isMeshDepthMaterial) { introInject(sh, this, true); return; }   // 影子跟着部件一起从地下冒出来
  if (this.userData.glass) glassInject(sh, this);
  else if (this.isMeshStandardMaterial) {
    toonInject(sh, this);
    if (this.userData.belt) beltInject(sh);
    if (this.userData.wipe) wipeInject(sh, this.userData.wipe);
    if (this.userData.iris) irisInject(sh, this.userData.iris);
  }
};

const scene = new THREE.Scene();
if (params.get('dbg') === 'scene') window.__scene = scene;   // 调试：?dbg=scene 把场景挂到 window 上
scene.background = new THREE.Color(TH.page);    // 只有地面以外才看得到（基本看不到）

const AZ = THREE.MathUtils.degToRad(36), EL = THREE.MathUtils.degToRad(35);
const CAM_DIR = V3(Math.sin(AZ) * Math.cos(EL), Math.sin(EL), Math.cos(AZ) * Math.cos(EL));
const CENTER = V3(1.3, 0.5, 0);
const camera = new THREE.OrthographicCamera(-5, 5, 5, -5, 0.1, 200);
camera.position.copy(CENTER).addScaledVector(CAM_DIR, 60);
camera.lookAt(CENTER);
camera.updateMatrixWorld();

// 太阳：从镜头这一侧偏右、低一点照过来（和光池同一边），朝镜头的面都是亮面，影子往画面左上方拖。
// 卡通着色只用它的方向和阴影，强度不参与
const sun = new THREE.DirectionalLight('#ffffff', 1);
// 光跟着鼠标稍微转：鼠标往右，光从更右边照过来、影子往左拖；鼠标往上，光往后挪一点、太阳略高。
// 缓动过去，影子是“跟着光慢慢转”的感觉。不加任何渲染：阴影贴图本来就每帧重画，只是换了个角度
const SUN = { R: V3(Math.cos(AZ), 0, -Math.sin(AZ)), F: V3(Math.sin(AZ), 0, Math.cos(AZ)), tx: 0, ty: 0, x: 0, y: 0, h: V3(), d: V3() };
function placeSun() {
  // 默认光从右前方照来，和成片屏正面约成 55°（原来约 80°，几乎是擦着屏幕侧面照的）：屏幕正面有光，影子仍往左后方拖
  const fx = SUN.x * TUNE.followAmt, fy = SUN.y * TUNE.followAmt;
  const h = SUN.h.copy(SUN.F).multiplyScalar(TUNE.sunFront + fy * 0.22).addScaledVector(SUN.R, TUNE.sunSide + fx * 0.5).normalize();
  const el = THREE.MathUtils.degToRad(TUNE.sunEl - fy * 4);
  sun.position.copy(CENTER).addScaledVector(SUN.d.set(h.x * Math.cos(el), Math.sin(el), h.z * Math.cos(el)), 9);
}
placeSun();
sun.target.position.copy(CENTER);
scene.add(sun, sun.target);
sun.castShadow = true;
sun.shadow.mapSize.set(2048, 2048);
Object.assign(sun.shadow.camera, { left: -SH_W / 2, right: SH_W / 2, top: SH_W / 2, bottom: -SH_W / 2, near: 0.5, far: 0.5 + SH_D });
sun.shadow.camera.updateProjectionMatrix();
sun.shadow.radius = 0.05;   // 光源角大小（约 3°）：越大，离地远的影子越虚
sun.shadow.bias = -0.0004;
sun.shadow.normalBias = 0.012;

const composer = new EffectComposer(renderer, new THREE.WebGLRenderTarget(4, 4, { type: THREE.HalfFloatType, samples: WIREFRAME ? 2 : 4 }));
composer.addPass(new RenderPass(scene, camera));
let gtao = null;
if (USE_GTAO) {
  gtao = new GTAOPass(scene, camera, 4, 4);
  gtao.blendIntensity = 0.85;
  gtao.updateGtaoMaterial({ radius: 0.42, distanceExponent: 1.4, thickness: 2.4, scale: 1.15, samples: 16, distanceFallOff: 1 });
  gtao.updatePdMaterial({ lumaPhi: 10, depthPhi: 2, normalPhi: 3, radius: 5, rings: 2, samples: 16 });
  composer.addPass(gtao);
  const ov = gtao._overrideVisibility.bind(gtao);
  gtao._overrideVisibility = function () {
    ov();
    this.scene.traverse(o => { if (o.userData.noAO && o.visible) { o.visible = false; this._visibilityCache.push(o); } });
  };
}
const bloom = new UnrealBloomPass(new THREE.Vector2(4, 4), 0.45, 0.4, 2.0);
{ const ss = bloom.setSize.bind(bloom); bloom.setSize = (w, h) => ss(Math.max(1, w >> 1), Math.max(1, h >> 1)); } // 辉光本来就是糊的，半分辨率算
if (!WIREFRAME) composer.addPass(bloom);   // 线框版不需要辉光
composer.addPass(new OutputPass());
// 收尾：一点静止的颗粒（印刷品的纸感）；?misprint=1 再加一点套色错位
const finishPass = new ShaderPass({
  uniforms: { tDiffuse: { value: null }, uGrey: { value: WIREFRAME ? 1 : 0 }, uGrain: { value: 0.03 }, uMis: { value: MISPRINT ? 1 : 0 }, uPx: { value: new THREE.Vector2(1, 1) }, uDpr: { value: 1 } },
  vertexShader: 'varying vec2 vUv; void main() { vUv = uv; gl_Position = projectionMatrix * modelViewMatrix * vec4(position, 1.0); }',
  fragmentShader: `uniform sampler2D tDiffuse; uniform float uGrain, uMis, uDpr, uGrey; uniform vec2 uPx; varying vec2 vUv;
    float h12(vec2 p) { vec3 q = fract(vec3(p.xyx) * 0.1031); q += dot(q, q.yzx + 33.33); return fract((q.x + q.y) * q.z); }
    void main() {
      vec4 c = texture2D(tDiffuse, vUv);
      if (uGrey > 0.0) c.rgb = vec3(dot(c.rgb, vec3(0.299, 0.587, 0.114)));   // 黑白版：整帧去色
      if (uMis > 0.0) { vec2 o = vec2(1.0, -0.55) * uMis * uDpr * uPx; c.r = texture2D(tDiffuse, vUv + o).r; c.b = texture2D(tDiffuse, vUv - o).b; }
      float g = h12(floor(gl_FragCoord.xy / max(1.0, uDpr * 0.75))) - 0.5;
      float l = dot(c.rgb, vec3(0.299, 0.587, 0.114));
      c.rgb += g * uGrain * (0.55 + 0.45 * (1.0 - l));
      gl_FragColor = c;
    }`,
});
composer.addPass(finishPass);

// ───────────────────────── 材质与地面网格 ─────────────────────────
// 都是 MeshStandardMaterial：卡通着色只读它的颜色和粗糙度（粗糙度低的有一块硬边高光），userData.rim 是轮廓光强度
const mat = (color, o = {}) => new THREE.MeshStandardMaterial({ color, roughness: 0.85, metalness: 0, ...o });
const rimMat = (color, rim, o) => { const m = mat(color, o); m.userData.rim = rim; return m; };
const PAL = TH.pal;
const M = {
  tile: mat(PAL.body, { roughness: 0.8 }),
  track: mat(PAL.track, { roughness: 0.75 }),
  trackSide: mat(PAL.trackSide, { roughness: 0.7 }),
  clay: mat(PAL.body),
  stand: mat(PAL.stand, { roughness: 0.35 }),
  char: rimMat(PAL.body, 0.3, { roughness: 0.6 }),
  eye: mat(PAL.eye, { roughness: 0.12 }),
  hole: mat(PAL.hole, { roughness: 0.95 }),
  lacquer: mat(PAL.body, { roughness: 0.3 }),
  gateCode: mat(PAL.gateCode, { roughness: 0.3 }),
  gateCheck: mat(PAL.gateCheck, { roughness: 0.3 }),
  phone: mat(PAL.phone, { roughness: 0.25 }),
  // 小人：mesq 的白鸽，轮廓光强一点
  felt: rimMat(PAL.body, 0.34, { roughness: 0.55 }),
  blush: mat(PAL.blush, { roughness: 0.85 }),
  beak: mat(PAL.beak, { roughness: 0.35 }),
  hatOrange: mat(PAL.hatWorker, { roughness: 0.3 }),
  hatLilac: mat(PAL.hatSlacker, { roughness: 0.75 }),
  shades: mat(PAL.eye, { roughness: 0.1 }),
  startCol: mat(PAL.start, { roughness: 0.4 }),
  endCol: mat(PAL.end, { roughness: 0.4 }),
  // 拱门：真折射的厚玻璃（带一点色散），透过去是后面的卡通场景；经过时用 emissive 发光
  glass: Object.assign(new THREE.MeshPhysicalMaterial({
    color: '#ffffff', roughness: 0.04, metalness: 0, transmission: WIREFRAME ? 0 : 1, thickness: 0.5, ior: 1.45, dispersion: 2.5,
    attenuationColor: new THREE.Color(PAL.glass), attenuationDistance: 1.4, emissive: new THREE.Color(PAL.neon), emissiveIntensity: 0,
  }), { userData: { glass: true, rim: 0.85 } }),
};
M.track.side = M.trackSide.side = THREE.DoubleSide;
M.track.userData.belt = true; M.track.customProgramCacheKey = () => 'toon-belt';
M.track.userData.rv = M.trackSide.userData.rv = [1, 0, 1];   // 出场时传送带从起点一路长到终点   // 顶面多一段板缝的着色，不能和别的材质共用程序
let LOOK = 'color';
const CLAY = new THREE.Color(PAL.body);

/* 地面：颜色完全由光决定——光池的亮度，乘上影子和贴地处的 AO，再查色带。
   影子就是“这里少了点光”，所以落在米白地上是橙色的影子、落在橙色地上是锈红的影子；
   网格线是“比这里再暗一点”，越往暗处越淡，最后融进夜色里。 */
const AO_BAKE = { tex: null, vp: new THREE.Matrix4() };
const GROUND_SHADE = `
{
  vec4 aoc = uAOVP * vec4( vToonW, 1.0 );
  vec2 aouv = aoc.xy / aoc.w * 0.5 + 0.5;
  float gao = all( greaterThan( aouv, vec2( 0.0 ) ) ) && all( lessThan( aouv, vec2( 1.0 ) ) ) ? texture2D( uAO, aouv ).r : 1.0;
  // 出场时贴地的暗按位置跟着部件一起出来（物体底下烘的是深色，部件没出来之前不能先露出一块暗的）
  { vec2 iA = vec2( 0.0, 2.55 ), iD = vec2( 2.5, -6.43 ); float it = clamp( dot( vToonW.xz - iA, iD ) / dot( iD, iD ), 0.0, 1.0 );
    gao = mix( 1.0, gao, clamp( ( uIntroT - ( 0.55 + it * 1.5 ) ) / 0.75, 0.0, 1.0 ) ); }
  float I = toonPool( vToonW );
  float occ = smoothstep( 0.18, 0.82, htSh ) * mix( 1.0, smoothstep( 0.2, 0.92, gao ), 0.8 );
  float Is = I * mix( 1.0, occ, uToon.w );
  vec3 col = toonRamp( Is );
  col = mix( col, toonRamp( Is - uGrid.y ), gLn * uGrid.x );
  col *= toonDots( ( 1.0 - occ ) * 0.9 );
  outgoingLight = col + reflectedLight.directDiffuse * 0.7;
}
`;
const groundMat = mat('#ffffff', { roughness: 1 });
groundMat.userData.rim = 0; groundMat.userData.rv = [2, 1, 0];   // 地面一直在

groundMat.onBeforeCompile = sh => {
  toonInject(sh, groundMat, GROUND_SHADE);
  sh.uniforms.uAO = { get value() { return AO_BAKE.tex; } };
  sh.uniforms.uAOVP = { value: AO_BAKE.vp };
  sh.fragmentShader = sh.fragmentShader.replace('#include <common>', '#include <common>\nuniform sampler2D uAO;\nuniform mat4 uAOVP;\nuniform float uIntroT;')
    .replace('#include <color_fragment>', `#include <color_fragment>
      vec2 gp = vToonW.xz - 0.5;
      vec2 gd = abs( fract( gp - 0.5 ) - 0.5 ) / fwidth( gp );
      float gLn = 1.0 - smoothstep( 0.35, 1.35, min( gd.x, gd.y ) );`);
};
const ground = new THREE.Mesh(new THREE.PlaneGeometry(200, 200), groundMat);
ground.rotation.x = -Math.PI / 2; ground.receiveShadow = true;
scene.add(ground);

// 线框：只画相邻面夹角 ≥ 24° 的棱（EdgesGeometry），线段数是逐三角形 wireframe 的几十分之一；
// 球这类处处平滑的几何体这样一条棱都没有，就退回画全部边。同一份几何体只算一次。
const WIRE_LINE = new THREE.LineBasicMaterial({ color: '#f7f8f8' });
const EDGE_CACHE = new Map();
function edgeLines(geo) {
  const key = geo.uuid ?? geo;
  if (!EDGE_CACHE.has(key)) {
    let edges = null;
    try {
      edges = new THREE.EdgesGeometry(geo, 24);
      if (edges.attributes.position.count < 48) { edges.dispose(); edges = new THREE.EdgesGeometry(geo, 1); }
    } catch (e) { edges = null; }
    // 没有索引的圆角盒一条棱都提取不出来：直接画全部三角形的边（数量不多）
    if (edges && edges.attributes.position.count < 12) { edges.dispose(); try { edges = new THREE.WireframeGeometry(geo); } catch (e) { edges = null; } }
    if (!edges || !edges.attributes || !edges.attributes.position) { edges = null; }   // 连顶点都没有的几何体：留 null，调用方退回逐三角形的线框
    EDGE_CACHE.set(key, edges);
  }
  return EDGE_CACHE.get(key);
}
function mesh(geo, material, parent, { cast = true, receive = true } = {}) {
  const m = new THREE.Mesh(geo, material); m.castShadow = WIREFRAME ? false : cast; m.receiveShadow = receive;
  // 线框模式：带贴图的（商品图、屏幕内容）和地面照常实心画，其余网格换成只画轮廓边的线框
  if (WIREFRAME && material !== groundMat && !material.map && !material.transparent) {
    const edges = edgeLines(geo);
    if (edges) {
      const lines = new THREE.LineSegments(edges, WIRE_LINE);
      lines.castShadow = false; lines.receiveShadow = false;
      if (parent) parent.add(lines); return lines;
    }
    material.wireframe = true;
  }
  if (parent) parent.add(m); return m;
}
const rbox = (w, h, d, r = 0.03, seg = 2) => new RoundedBoxGeometry(w, h, d, seg, Math.min(r, w / 2, h / 2, d / 2));

// ───────────────────────── 路径：直线 + 圆弧 ─────────────────────────
// 总体一路往北（屏幕上往右上），中间一个 S 弯向东错开两格
const TILE_H = 0.31, TRACK_H = 0.3, TRACK_W = 0.8, ITEM_S = 1.25;
const P = [], S = [];
(function buildPath() {
  const push = (x, z) => { const l = P[P.length - 1]; if (!l || Math.hypot(l.x - x, l.z - z) > 1e-4) P.push(V3(x, TILE_H, z)); };
  const line = (a, b, n) => { for (let i = 0; i <= n; i++) push(lerp(a[0], b[0], i / n), lerp(a[1], b[1], i / n)); };
  const arc = (c, r, a0, a1, n) => { for (let i = 0; i <= n; i++) { const a = lerp(a0, a1, i / n); push(c[0] + r * Math.cos(a), c[1] + r * Math.sin(a)); } };
  line([0, 2.55], [0, 2], 9);   // 起点砖往前挪了一点，几段间距更平均
  arc([1, 2], 1, Math.PI, Math.PI * 1.5, 32);
  arc([1, 0], 1, Math.PI / 2, 0, 32);
  line([2, 0], [2, -3.0], 40);
  S.push(0);
  for (let i = 1; i < P.length; i++) S.push(S[i - 1] + P[i].distanceTo(P[i - 1]));
})();
const LEN = S[S.length - 1];
function pathAt(s, out) {
  s = clamp(s, 0, LEN);
  let lo = 0, hi = S.length - 1;
  while (hi - lo > 1) { const m = (lo + hi) >> 1; if (S[m] <= s) lo = m; else hi = m; }
  return out.lerpVectors(P[lo], P[hi], (s - S[lo]) / ((S[hi] - S[lo]) || 1));
}
function sNear(x, z) { let best = 0, bd = 1e9; P.forEach((p, i) => { const d = (p.x - x) ** 2 + (p.z - z) ** 2; if (d < bd) { bd = d; best = i; } }); return S[best]; }

const world = new THREE.Group(); scene.add(world);
const frameObjs = [];

// 轨道：一条厚带子，没有护栏、没有花边
let trackTop;
const track = (() => {
  const n = P.length, hw = TRACK_W / 2;
  const tan = P.map((p, i) => { const a = P[Math.max(0, i - 1)], b = P[Math.min(n - 1, i + 1)]; return V3(b.x - a.x, 0, b.z - a.z).normalize(); });
  // 顶面单独一块，带顶点色：从起点的冷色一路渐变到终点的暖色
  {
    const tp = [], tb = [], ti = [];
    for (let i = 0; i < n; i++) {
      const p = P[i], q = tan[i], nx = q.z, nz = -q.x;
      tp.push(p.x + nx * hw, TRACK_H, p.z + nz * hw, p.x - nx * hw, TRACK_H, p.z - nz * hw);
      tb.push(S[i], 1, S[i], -1);
    }
    for (let i = 0; i < n - 1; i++) { const a = 2 * i, b = a + 1, c = a + 2, d = a + 3; ti.push(a, b, c, b, d, c); }
    const g = new THREE.BufferGeometry();
    g.setAttribute('position', new THREE.Float32BufferAttribute(tp, 3));
    g.setAttribute('normal', new THREE.Float32BufferAttribute(tp.map((_, k) => (k % 3 === 1 ? 1 : 0)), 3));
    g.setAttribute('aBelt', new THREE.Float32BufferAttribute(tb, 2));
    g.setIndex(ti);
    trackTop = mesh(g, M.track, world);
  }
  // 顶面两边的轨道边：一条窄窄的凸边（内侧面 + 顶面 + 外侧面），从起点砖边一直到终点砖边
  {
    const rp = [], rn = [], ri = [], RW = 0.055, RH = 0.045, s0 = 0.52, s1 = LEN - 0.52, yT = TRACK_H + RH;
    const vv = (x, y, z, nx, ny, nz) => { rp.push(x, y, z); rn.push(nx, ny, nz); return rp.length / 3 - 1; };
    const tri = (a, b, c) => {   // 按法线定绕序，保证正面朝外
      const A = V3().fromArray(rp, a * 3), B = V3().fromArray(rp, b * 3), C = V3().fromArray(rp, c * 3), N = V3().fromArray(rn, a * 3);
      if (B.clone().sub(A).cross(C.clone().sub(A)).dot(N) < 0) ri.push(a, c, b); else ri.push(a, b, c);
    };
    for (const side of [1, -1]) {
      const rows = [];
      for (let i = 0; i < n; i++) {
        if (S[i] < s0 || S[i] > s1) continue;
        const p = P[i], q = tan[i], nx = q.z * side, nz = -q.x * side, inn = hw - RW;
        rows.push([
          vv(p.x + nx * inn, TRACK_H, p.z + nz * inn, -nx, 0, -nz), vv(p.x + nx * inn, yT, p.z + nz * inn, -nx, 0, -nz),
          vv(p.x + nx * inn, yT, p.z + nz * inn, 0, 1, 0), vv(p.x + nx * hw, yT, p.z + nz * hw, 0, 1, 0),
          vv(p.x + nx * hw, yT, p.z + nz * hw, nx, 0, nz), vv(p.x + nx * hw, TRACK_H, p.z + nz * hw, nx, 0, nz),
        ]);
      }
      for (let i = 0; i < rows.length - 1; i++) for (const [u, w] of [[0, 1], [2, 3], [4, 5]]) {
        const a = rows[i][u], b = rows[i][w], c = rows[i + 1][u], d = rows[i + 1][w];
        tri(a, b, c); tri(b, d, c);
      }
    }
    const g = new THREE.BufferGeometry();
    g.setAttribute('position', new THREE.Float32BufferAttribute(rp, 3));
    g.setAttribute('normal', new THREE.Float32BufferAttribute(rn, 3));
    g.setIndex(ri);
    mesh(g, M.trackSide, world);
  }
  const pos = [], nor = [], idx = [];
  const v = (x, y, z, nx, ny, nz) => { pos.push(x, y, z); nor.push(nx, ny, nz); return pos.length / 3 - 1; };
  for (const side of [1, -1]) {
    const col = [];
    for (let i = 0; i < n; i++) {
      const p = P[i], q = tan[i], nx = q.z * side, nz = -q.x * side;
      col.push([v(p.x + nx * hw, TRACK_H, p.z + nz * hw, nx, 0, nz), v(p.x + nx * hw, 0, p.z + nz * hw, nx, 0, nz)]);
    }
    for (let i = 0; i < n - 1; i++) { const [a, b] = col[i], [c, d] = col[i + 1]; if (side > 0) idx.push(a, b, c, b, d, c); else idx.push(a, c, b, b, c, d); }
  }
  const g = new THREE.BufferGeometry();
  g.setAttribute('position', new THREE.Float32BufferAttribute(pos, 3));
  g.setAttribute('normal', new THREE.Float32BufferAttribute(nor, 3));
  g.setIndex(idx);
  const m = mesh(g, M.trackSide, world);   // 侧面是另一种颜色，传送带像一条彩色的带子
  return m;
})();
frameObjs.push(track);

// 起点：一块方砖，中间是一个会旋转打开的光圈（像相机光圈）。底下透着光（不是黑洞）；
// 有商品要升上来时，叶片一边转一边收进边圈里，同时冒出一圈发光颗粒；商品走开后再转着合上
const startTile = mesh((() => { const g = rbox(1, TILE_H, 1, 0.04, 3); g.translate(0, TILE_H / 2, 0); return g; })(), M.tile, world);
startTile.position.set(0, 0, 2.55);
const IRIS = { R: 0.3, N: 7, k: 0, g: new THREE.Group(), pivots: [] };
IRIS.g.position.set(0, TILE_H, 2.55); world.add(IRIS.g);
{
  const glowTex = canvasTex(128, 128, (g, w, h) => { const gr = g.createRadialGradient(64, 64, 0, 64, 64, 64); gr.addColorStop(0, PAL.irisIn); gr.addColorStop(0.65, PAL.irisOut); gr.addColorStop(1, PAL.irisEdge); g.fillStyle = gr; g.fillRect(0, 0, w, h); });
  IRIS.glow = new THREE.Mesh(new THREE.CircleGeometry(IRIS.R + 0.01, 48).rotateX(-Math.PI / 2), new THREE.MeshBasicMaterial({ map: glowTex, color: new THREE.Color(1, 1, 1) }));
  IRIS.glow.position.y = 0.002; IRIS.glow.userData.noAO = true; IRIS.g.add(IRIS.glow);
  const clip = { c: new THREE.Vector2(0, 2.55), r: IRIS.R };
  const bladeMat = mat(PAL.blade, { roughness: 0.45 }); bladeMat.userData = { iris: clip }; bladeMat.customProgramCacheKey = () => 'toon-iris';
  const edgeMat = mat(PAL.bladeLine, { roughness: 0.6 }); edgeMat.userData = { iris: clip }; edgeMat.customProgramCacheKey = () => 'toon-iris';
  // 每片叶子：铰在圆口边上，一条直边从铰点伸向圆心；叶身在直边背对圆心的一侧。转 0° 时所有叶子盖住圆口，转 90° 时整片都在圆外（被裁掉）
  const L = IRIS.R * 2.1, Wb = IRIS.R * 1.3;
  // 每片叶子的直边（从铰点到圆心那一段）画在所有叶子上面，合上时七条边匀匀地转成一个风车，不会有的露有的不露
  const bladeG = new THREE.BoxGeometry(L, 0.004, Wb).translate(L / 2, 0, -Wb / 2), edgeG = new THREE.BoxGeometry(IRIS.R * 1.02, 0.002, 0.013).translate(IRIS.R * 0.51, 0, -0.0065);
  const edgeTop = 0.005 + IRIS.N * 0.0008 + 0.0015;
  for (let i = 0; i < IRIS.N; i++) {
    const a = i / IRIS.N * Math.PI * 2, p = new THREE.Group();
    p.position.set(Math.cos(a) * IRIS.R, 0.005 + i * 0.0008, Math.sin(a) * IRIS.R);
    p.userData.base = Math.PI - a; p.rotation.y = p.userData.base;   // 本地 +x 指向圆心
    const b = mesh(bladeG, bladeMat, p, { cast: false }), e = mesh(edgeG, edgeMat, p, { cast: false });
    e.position.y = edgeTop - p.position.y; b.userData.noAO = e.userData.noAO = true;
    IRIS.g.add(p); IRIS.pivots.push(p);
  }
  const rim = mesh(new THREE.TorusGeometry(IRIS.R + 0.03, 0.032, 12, 56).rotateX(-Math.PI / 2), mat(PAL.body, { roughness: 0.3 }), world, { cast: false });
  rim.position.set(0, TILE_H + 0.012, 2.55); rim.userData.noAO = true;
}
// 光圈打开时散出来的发光颗粒（叠加混合的点，自己管生命周期）
const IFX_N = 48;
const ifx = { pos: new Float32Array(IFX_N * 3), a: new Float32Array(IFX_N), sz: new Float32Array(IFX_N), d: Array.from({ length: IFX_N }, () => ({ life: 0, p: new THREE.Vector3(), v: new THREE.Vector3() })), i: 0 };
const ifxPts = (() => {
  const g = new THREE.BufferGeometry();
  g.setAttribute('position', new THREE.BufferAttribute(ifx.pos, 3)); g.setAttribute('aA', new THREE.BufferAttribute(ifx.a, 1)); g.setAttribute('aS', new THREE.BufferAttribute(ifx.sz, 1));
  const m = new THREE.ShaderMaterial({
    uniforms: { uPx: { value: 1 }, uC0: { value: new THREE.Color(PAL.irisIn) }, uC1: { value: new THREE.Color(PAL.neon) } }, transparent: true, depthWrite: false, blending: THREE.AdditiveBlending,
    vertexShader: 'uniform float uPx; attribute float aA; attribute float aS; varying float vA; void main() { vA = aA; gl_Position = projectionMatrix * modelViewMatrix * vec4( position, 1.0 ); gl_PointSize = uPx * aS * ( 0.5 + 0.5 * aA ); }',
    fragmentShader: 'uniform vec3 uC0, uC1; varying float vA; void main() { float d = length( gl_PointCoord - 0.5 ) * 2.0; float a = smoothstep( 1.0, 0.1, d ); a *= a; gl_FragColor = vec4( mix( uC1, uC0, vA ) * a * vA * 1.7, 1.0 ); }',
  });
  const p = new THREE.Points(g, m); p.frustumCulled = false; p.renderOrder = 5; p.userData.noAO = true; world.add(p); return p;
})();
function irisBurst() {
  for (let n = 0; n < 26; n++) {
    const d = ifx.d[ifx.i++ % IFX_N], a = Math.random() * Math.PI * 2, r = IRIS.R * rand(0.55, 1.05), sw = rand(0.5, 1.0);
    d.life = rand(0.75, 1.1); d.p.set(Math.cos(a) * r, TILE_H + 0.03, 2.55 + Math.sin(a) * r);
    d.v.set(Math.cos(a) * rand(0.15, 0.5) - Math.sin(a) * sw, rand(0.7, 1.5), Math.sin(a) * rand(0.15, 0.5) + Math.cos(a) * sw);
    ifx.sz[(ifx.i - 1) % IFX_N] = rand(4, 8.5);
  }
}
function updateIris(dt) {
  const busy = IRIS.force || items.some(i => i.state === 'rise' || (i.state === 'belt' && i.s < 0.42));
  const prev = IRIS.k; IRIS.k = damp(IRIS.k, busy ? 1 : 0, busy ? 7 : 4, dt);
  if (busy && prev < 0.06 && IRIS.k >= 0.06) irisBurst();
  const e = smooth(IRIS.k);
  IRIS.g.rotation.y = e * 0.8;                                             // 整圈跟着转
  IRIS.pivots.forEach(p => (p.rotation.y = p.userData.base - 0.13 + e * (Math.PI / 2 + 0.12)));   // 合上时略过圆心一点，边线围成小风车
  IRIS.glow.material.color.setScalar(1 + e * 0.45);                       // 打开时里面的光更亮一点
  for (let n = 0; n < IFX_N; n++) {
    const d = ifx.d[n];
    if (d.life > 0) { d.life -= dt; d.v.y -= 0.9 * dt; d.v.multiplyScalar(1 - 0.8 * dt); d.p.addScaledVector(d.v, dt); }
    ifx.pos[n * 3] = d.p.x; ifx.pos[n * 3 + 1] = d.p.y; ifx.pos[n * 3 + 2] = d.p.z; ifx.a[n] = Math.max(0, Math.min(1, d.life * 1.4));
  }
  ifxPts.geometry.attributes.position.needsUpdate = true; ifxPts.geometry.attributes.aA.needsUpdate = true; ifxPts.geometry.attributes.aS.needsUpdate = true;
}
frameObjs.push(startTile);

// 终点：2×2 的砖，立着成片屏
const endTile = mesh((() => { const g = rbox(2, TILE_H, 2, 0.04, 3); g.translate(0, TILE_H / 2, 0); return g; })(), M.tile, world);
endTile.position.set(2.5, 0, -3.5);
frameObjs.push(endTile);
const finishTex = canvasTex(256, 64, (g, w, h) => { for (let i = 0; i < 8; i++) for (let j = 0; j < 2; j++) { g.fillStyle = (i + j) % 2 ? PAL.finishA : PAL.finishB; g.fillRect(i * 32, j * 32, 32, 32); } });
const finish = mesh(new THREE.PlaneGeometry(0.8, 0.2), new THREE.MeshStandardMaterial({ map: finishTex, roughness: 0.7 }), world, { cast: false });
finish.rotation.x = -Math.PI / 2; finish.position.set(2, TILE_H + 0.003, -2.72);

// 站点位置
// 起点 → ① → ② → ③ 在屏幕上隔得差不多一样远（1.70 / 1.55 / 1.54）。
// ① 在第一个弯的后半段：再往前，拱门会几乎侧对镜头（传送带在那里是横着走的），拱门在弯上又不能斜放（内侧腿会压到传送带）
// 拱门在 S_ARCH；商品停在拱门稍微往前一点的地方（S_GEN，靠镜头那边）：后半截还在拱下，前半截露在外面，不会被玻璃整个挡住。
// ② 在第二个弯出弯后的直道上（介于最早的位置和上一版之间）
const S_ARCH = 1.9, S_GEN = S_ARCH + 0.24, S_CODE = sNear(2, -0.27), S_CHECK = sNear(2, -2.0), S_FINISH = sNear(2, -2.72);
// 某一点的位置和前进方向（水平）
const pathDir = s => pathAt(Math.min(LEN, s + 0.05), V3()).sub(pathAt(Math.max(0, s - 0.05), V3())).setY(0).normalize();
const hitboxes = [];
function hitbox(kind, w, h, d, x, y, z, parent = world) {
  const m = new THREE.Mesh(new THREE.BoxGeometry(w, h, d)); m.visible = false;
  m.position.set(x, y, z); m.userData.station = kind; parent.add(m); hitboxes.push(m); return m;
}
hitbox('in', 1, 0.6, 1, 0, 0.3, 2.55);

// ① 生成：一道拱
// ① 拱门横跨在 S_GEN 处，拱的“厚度”方向顺着传送带
const gen = new THREE.Group(); world.add(gen);
{ const p = pathAt(S_ARCH, V3()), t = pathDir(S_ARCH); gen.position.set(p.x, 0, p.z); gen.rotation.y = Math.atan2(t.x, t.z) - 0.12; }   // 往镜头这边转一点（再多内侧腿就压到传送带）
let archGlass, archClay, archMotes, archFeet, archPool;
/* 玻璃里的发光颗粒：沿拱的中心线（左腿往上 → 过顶 → 右腿往下）慢慢游，截面里各自绕着小圈漂。
   位置全在顶点着色器里算，CPU 不用管。放在“不透明”那一组最后画（叠加混合、不写深度）：
   这样它们会被拍进玻璃折射用的那张图，透过玻璃看是被折射过的，像真的在玻璃里面。 */
const MOTE_N = 130, MOTE_B = new THREE.Color(THEME === 'mono' ? '#ffffff' : THEME === 'sky' ? '#ffc2ea' : '#ffb59a');
const MOTE = { uTime: { value: 0 }, uGlow: { value: 0 }, uBright: { value: 1 }, uColA: { value: new THREE.Color(THEME === 'mono' ? '#ffffff' : THEME === 'sky' ? '#bff4ff' : '#ffe1a8') }, uColB: { value: new THREE.Color(THEME === 'mono' ? '#b4bcd0' : THEME === 'sky' ? '#ffc2ea' : '#ffb59a') }, uHot: { value: new THREE.Color('#ffffff') }, uPx: { value: 1 } };
function buildMotes(RM, YC) {
  const seed = new Float32Array(MOTE_N * 4), sp = new Float32Array(MOTE_N), pos = new Float32Array(MOTE_N * 3);
  for (let i = 0; i < MOTE_N; i++) {
    seed.set([Math.random(), rand(-1, 1), rand(-1, 1), Math.random() * 6.283], i * 4);
    sp[i] = rand(0.035, 0.085) * (Math.random() < 0.85 ? 1 : -1);   // 大多数顺着一个方向游，少数逆着
  }
  const g = new THREE.BufferGeometry();
  g.setAttribute('position', new THREE.BufferAttribute(pos, 3));
  g.setAttribute('aSeed', new THREE.BufferAttribute(seed, 4));
  g.setAttribute('aSpeed', new THREE.BufferAttribute(sp, 1));
  const L0 = YC - 0.03, LA = Math.PI * RM, LT = 2 * L0 + LA;
  const m = new THREE.ShaderMaterial({
    uniforms: MOTE, transparent: false, depthWrite: false, blending: THREE.AdditiveBlending,
    vertexShader: `uniform float uTime, uGlow, uPx; attribute vec4 aSeed; attribute float aSpeed; varying float vA; varying float vK;
      void main() {
        float u = fract( aSeed.x + uTime * aSpeed );
        float s = u * ${LT.toFixed(4)};
        vec2 c, n;
        if ( s < ${L0.toFixed(4)} ) { c = vec2( -${RM.toFixed(4)}, 0.03 + s ); n = vec2( -1.0, 0.0 ); }
        else if ( s < ${(L0 + LA).toFixed(4)} ) { float a = 3.14159265 - ( s - ${L0.toFixed(4)} ) / ${RM.toFixed(4)}; n = vec2( cos( a ), sin( a ) ); c = vec2( 0.0, ${YC.toFixed(4)} ) + n * ${RM.toFixed(4)}; }
        else { c = vec2( ${RM.toFixed(4)}, ${YC.toFixed(4)} - ( s - ${(L0 + LA).toFixed(4)} ) ); n = vec2( 1.0, 0.0 ); }
        float w = aSeed.w + uTime * ( 1.3 + abs( aSpeed ) * 9.0 );
        float r = aSeed.y * 0.07 + sin( w ) * 0.018, z = aSeed.z * 0.1 + cos( w * 0.8 ) * 0.02;
        vec3 p = vec3( c + n * r, z );
        vK = 0.5 + 0.5 * sin( w * 1.7 + aSeed.x * 20.0 );                  // 一闪一闪
        vA = smoothstep( 0.0, 0.05, u ) * smoothstep( 1.0, 0.95, u );       // 两头淡入淡出，不会突然冒出来
        vec4 mv = modelViewMatrix * vec4( p, 1.0 );
        gl_Position = projectionMatrix * mv;
        gl_PointSize = uPx * ( 1.3 + 1.5 * vK ) * ( 1.0 + 0.55 * uGlow );
      }`,
    fragmentShader: `uniform float uGlow, uBright; uniform vec3 uColA, uColB, uHot; varying float vA; varying float vK;
      void main() {
        float d = length( gl_PointCoord - 0.5 ) * 2.0;
        float a = smoothstep( 1.0, 0.15, d ); a *= a;
        vec3 c = mix( mix( uColA, uColB, vK ), uHot, 0.3 * uGlow );
        gl_FragColor = vec4( c * a * vA * ( 0.5 + 0.5 * vK ) * ( 0.9 + 3.4 * uGlow ) * uBright, 1.0 );
      }`,
  });
  const pts = new THREE.Points(g, m);
  pts.frustumCulled = false; pts.renderOrder = 10; pts.userData.noAO = true;
  return pts;
}
{
  // 厚玻璃拱：倒 U 形截面挤出，真折射 + 一点色散；玻璃里面有一群发光颗粒顺着拱游动
  const RO = 0.86, RI = 0.64, YC = 0.44, RM = (RO + RI) / 2;
  const sh = new THREE.Shape();
  sh.moveTo(-RO, 0); sh.lineTo(-RO, YC); sh.absarc(0, YC, RO, Math.PI, 0, true); sh.lineTo(RO, 0);
  sh.lineTo(RI, 0); sh.lineTo(RI, YC); sh.absarc(0, YC, RI, 0, Math.PI, false); sh.lineTo(-RI, 0); sh.closePath();
  const ag = new THREE.ExtrudeGeometry(sh, { depth: 0.3, bevelEnabled: true, bevelThickness: 0.045, bevelSize: 0.04, bevelSegments: 5, curveSegments: 56 });
  ag.translate(0, 0, -0.15);
  archGlass = mesh(ag, M.glass, gen, { cast: false, receive: false }); archGlass.userData.noAO = true;
  archClay = mesh(ag, M.clay, gen); archClay.visible = false;
  archMotes = buildMotes(RM, YC);
  gen.add(archMotes);
  // 两条腿底下各一块不透明的底座，拱门“站”在地上；底座会投影子、也进烘焙 AO，地面上有接触阴影
  archFeet = [-1, 1].map(sd => { const f = mesh(rbox(0.3, 0.08, 0.42, 0.03), M.stand, gen); f.position.set(sd * RM, 0.04, 0); f.userData.look = 'stand'; return f; });
  // 拱门亮起来时，地上被它照亮的一片（叠加混合的光斑，跟着拱的颜色）
  archPool = new THREE.Mesh(new THREE.PlaneGeometry(2.3, 1.1).rotateX(-Math.PI / 2), new THREE.MeshBasicMaterial({ map: canvasTex(128, 64, (g, w, h) => {
    const gr = g.createRadialGradient(w / 2, h / 2, 0, w / 2, h / 2, w / 2); gr.addColorStop(0, 'rgba(255,255,255,1)'); gr.addColorStop(0.45, 'rgba(255,255,255,.45)'); gr.addColorStop(1, 'rgba(255,255,255,0)');
    g.setTransform(1, 0, 0, 0.5, 0, h / 4); g.fillStyle = gr; g.fillRect(0, 0, w, h * 2); }), transparent: true, opacity: 0, depthWrite: false, blending: THREE.AdditiveBlending, color: new THREE.Color(PAL.neon) }));
  archPool.position.y = 0.004; archPool.userData.noAO = true; archPool.renderOrder = 2; gen.add(archPool);
}
frameObjs.push(gen);
hitbox('gen', 1.7, 1.25, 0.4, 0, 0.62, 0, gen);

// ② 写代码：一台机械臂（立柱 + 转台 + 大臂 + 小臂 + 手腕上的小压头），站在传送带后面。
//    写代码的小人站在传送带前面，在笔记本上敲代码；它头顶的气泡里代码逐字出来，写完一行，机械臂就伸过去往商品上加一样东西：
//    第一行 → 花字，第二行 → 贴纸，第三行 → 价格签。三样都加完，商品才往下走。
const codeLinesShort = () => [
  [['shot.', 'v'], ['text', 'f'], ['(', 'p'], [`"${STR[LANG].word}"`, 's'], [')', 'p']],
  [['shot.', 'v'], ['sticker', 'f'], ['(', 'p'], ['"flower"', 's'], [')', 'p']],
  [['shot.', 'v'], ['price', 'f'], ['(product.price)', 'p']],
];
// 机械臂在传送带后面（离镜头远的一侧），隔着传送带伸过来；写代码的小人在传送带前面（靠镜头这侧）
// ② 停靠点：机械臂放在传送带离镜头远的一侧（这里是第二个弯的内侧），写代码的小人在靠镜头的一侧
const P2 = pathAt(S_CODE, V3()), T2 = pathDir(S_CODE), N2 = V3(-T2.z, 0, T2.x);
if (N2.dot(V3(Math.sin(AZ), 0, Math.cos(AZ))) > 0) N2.negate();   // N2 指向离镜头远的一侧
const ARM = { base: V3(P2.x + N2.x * 0.95, 0, P2.z + N2.z * 0.95), L1: 0.7, L2: 0.62, LT: 0.13, SH: 0.6, restYaw: 0 };
ARM.restYaw = Math.atan2(P2.x - ARM.base.x, P2.z - ARM.base.z);
M.armA = mat(PAL.gateCode, { roughness: 0.3 });   // 臂杆：原来“写代码”门的颜色
M.armJ = mat(PAL.body, { roughness: 0.3 });       // 关节和转台的圈：白
const toolGlow = new THREE.MeshBasicMaterial({ color: new THREE.Color(PAL.neon) });
const arm = { g: new THREE.Group(), yaw: ARM.restYaw, a1: 0.32, a2: 1.45, q: [], job: null, ph: 'rest', t: 0, from: null, flash: 0 };
let armPedestal;
{
  const G = arm.g; G.position.copy(ARM.base); world.add(G);
  armPedestal = mesh(new THREE.CylinderGeometry(0.15, 0.19, 0.46, 36), M.stand, G); armPedestal.position.y = 0.23; armPedestal.userData.look = 'stand';
  mesh(new THREE.CylinderGeometry(0.175, 0.175, 0.04, 36), M.armJ, G).position.y = 0.47;
  arm.turret = new THREE.Group(); arm.turret.position.y = 0.49; G.add(arm.turret);
  mesh(new THREE.CylinderGeometry(0.135, 0.15, 0.1, 32), M.armA, arm.turret).position.y = 0.05;
  arm.sh = new THREE.Group(); arm.sh.position.y = ARM.SH - 0.49; arm.turret.add(arm.sh);
  mesh(new THREE.CylinderGeometry(0.075, 0.075, 0.2, 24), M.armJ, arm.sh).rotation.z = Math.PI / 2;
  const up = mesh(rbox(0.1, ARM.L1, 0.1, 0.045), M.armA, arm.sh); up.position.y = ARM.L1 / 2;
  arm.el = new THREE.Group(); arm.el.position.y = ARM.L1; arm.sh.add(arm.el);
  mesh(new THREE.CylinderGeometry(0.062, 0.062, 0.17, 24), M.armJ, arm.el).rotation.z = Math.PI / 2;
  const fo = mesh(rbox(0.082, ARM.L2, 0.082, 0.038), M.armA, arm.el); fo.position.y = ARM.L2 / 2;
  arm.wr = new THREE.Group(); arm.wr.position.y = ARM.L2; arm.el.add(arm.wr);
  mesh(new THREE.SphereGeometry(0.05, 20, 14), M.armJ, arm.wr);
  mesh(new THREE.CylinderGeometry(0.05, 0.058, 0.06, 24), M.endCol, arm.wr).position.y = 0.04;
  for (const x of [-1, 1]) mesh(rbox(0.022, 0.06, 0.04, 0.008), M.eye, arm.wr).position.set(x * 0.028, 0.095, 0);
  arm.tip = mesh(new THREE.TorusGeometry(0.03, 0.008, 8, 24), toolGlow, arm.wr, { cast: false }); arm.tip.rotation.x = Math.PI / 2; arm.tip.position.y = ARM.LT - 0.005;
}
frameObjs.push(arm.g);
hitbox('code', 0.7, 1.5, 0.7, ARM.base.x, 0.75, ARM.base.z);

// 两节臂的反解：转台朝向目标，大臂、小臂在竖直平面里（肘部朝上），压头始终竖直朝下
function armIK(P) {
  const dx = P.x - ARM.base.x, dz = P.z - ARM.base.z, L1 = ARM.L1, L2 = ARM.L2;
  const d = Math.hypot(dx, dz), h = P.y + ARM.LT - ARM.SH;
  const r = Math.min(Math.hypot(d, h), L1 + L2 - 0.01), al = Math.atan2(d, h);
  const be = Math.acos(clamp((L1 * L1 + r * r - L2 * L2) / (2 * L1 * r), -1, 1));
  const a1 = al - be, ez = L1 * Math.sin(a1), ey = L1 * Math.cos(a1);
  return { yaw: Math.atan2(dx, dz), a1, a2: Math.atan2(r * Math.sin(al) - ez, r * Math.cos(al) - ey) - a1 };
}
const armRest = time => ({ yaw: ARM.restYaw + Math.sin(time * 0.6) * 0.07, a1: 0.32 + Math.sin(time * 1.1) * 0.03, a2: 1.45 + Math.sin(time * 0.9) * 0.04 });   // 歇着时微微前倾、压低，顶不到上面的标题
const lerpPose = (a, b, e) => ({ yaw: a.yaw + angDiff(a.yaw, b.yaw) * e, a1: lerp(a.a1, b.a1, e), a2: lerp(a.a2, b.a2, e) });
const _armP = V3();
// 排一个活：get() 给出要去的点（拿不到了就取消），到了调 onReach()
function armJob(get, onReach) { arm.q.push({ get, onReach }); }
function updateArm(dt, time) {
  if (!arm.job && arm.q.length) { arm.job = arm.q.shift(); arm.ph = 'reach'; arm.t = 0; arm.from = { yaw: arm.yaw, a1: arm.a1, a2: arm.a2 }; }
  let pose;
  if (arm.job) {
    const P = arm.job.get();
    if (!P) { arm.job = null; arm.ph = 'back'; arm.t = 0; arm.from = { yaw: arm.yaw, a1: arm.a1, a2: arm.a2 }; pose = arm.from; }
    else if (arm.ph === 'reach') {
      arm.t = Math.min(1, arm.t + dt / 0.3);
      pose = lerpPose(arm.from, armIK(P), smooth(arm.t));
      if (arm.t >= 1) { arm.ph = 'hold'; arm.t = 0; arm.flash = 1; arm.job.onReach?.(); }
    } else {
      arm.t = Math.min(1, arm.t + dt / 0.14);
      _armP.copy(P); _armP.y -= Math.sin(arm.t * Math.PI) * 0.035;      // 往下压一下
      pose = armIK(_armP);
      if (arm.t >= 1) { arm.job = null; arm.ph = 'back'; arm.t = 0; arm.from = pose; }
    }
  } else if (arm.ph === 'back') {
    arm.t = Math.min(1, arm.t + dt / 0.36);
    pose = lerpPose(arm.from, armRest(time), smooth(arm.t));
    if (arm.t >= 1) arm.ph = 'rest';
  } else pose = armRest(time);
  arm.yaw = pose.yaw; arm.a1 = pose.a1; arm.a2 = pose.a2;
  arm.turret.rotation.y = arm.yaw; arm.sh.rotation.x = arm.a1; arm.el.rotation.x = arm.a2; arm.wr.rotation.x = Math.PI - arm.a1 - arm.a2;
  arm.flash = Math.max(0, arm.flash - dt * 3);
  toolGlow.color.set(PAL.neon).multiplyScalar(1 + arm.flash * 3);
}

// 敲代码：气泡里逐字出代码；写完一行就给机械臂排一个活
const CODE_CPS = () => TUNE.typeCps;
const CODE_ELS = ['text', 'sticker', 'tag'];
const code = { it: null, line: 0, chars: 0, pause: 0, show: 0, key: '' };
const lineText = i => codeLinesShort()[i].map(([x]) => x).join('');
function elementPos(it, k) {
  if (!items.includes(it) || it.state !== 'belt' || it.stop !== 1) return null;
  return (k === 'tag' ? it.tagPlane : it[k]).getWorldPosition(_armP);
}
function placeElement(it, k, i) {
  if (!items.includes(it) || it.state !== 'belt' || it.stop !== 1) return;
  it.pop(k); it.stage = Math.max(it.stage, i + 2);
  burst(_armP.copy(elementPos(it, k) || it.g.position).add(V3(0, -0.25, 0)), KINDS[it.kind], 6);
  if (i === 2) it.wait = Math.min(it.wait, 0.45);   // 三样都加好了，稍停一下就走
}
function updateCode(dt) {
  const it = atStop(1);
  if (it !== code.it) {
    code.it = it;
    if (it) { code.line = clamp(it.stage - 1, 0, 3); code.chars = 0; code.pause = 0.15; }
  }
  if (code.it && code.line < 3) {
    if (code.pause > 0) code.pause -= dt * beltRun;
    else {
      code.chars += CODE_CPS() * dt * beltRun;
      if (code.chars >= lineText(code.line).length) {
        const item = code.it, i = code.line, k = CODE_ELS[i];
        armJob(() => elementPos(item, k), () => placeElement(item, k, i));
        code.line++; code.chars = 0; code.pause = 0.12;
      }
    }
  }
  code.show = damp(code.show, code.it ? 1 : 0, code.it ? 10 : 3, dt);
}

// ③ 检查：细门框 + 顶上一颗小警灯。
//    灯罩是真折射的玻璃，里面看得到一个转着的反光碗和灯芯；亮起来时整个灯罩从里往外透光，
//    两束光很短，只在灯旁边扫（不再往地上打大光斑）
const AMBER = new THREE.Color(THEME === 'mono' ? '#ffffff' : '#ffa726'), GREEN = new THREE.Color(THEME === 'mono' ? '#8a8f98' : '#2fe383');
const domeMat = Object.assign(new THREE.MeshPhysicalMaterial({
  color: '#ffffff', roughness: 0.03, metalness: 0, transmission: 1, thickness: 0.08, ior: 1.4,
  attenuationColor: new THREE.Color('#ffe2b8'), attenuationDistance: 0.5, emissive: AMBER.clone(), emissiveIntensity: 0.05,
}), { userData: { glass: true, rim: 0.7 } });
const bulbMat = new THREE.MeshBasicMaterial({ color: AMBER.clone() });
const reflMat = mat('#f4f1ff', { roughness: 0.12, side: THREE.DoubleSide, emissive: new THREE.Color('#ffa726'), emissiveIntensity: 0 });   // 反光碗：亮灯时被灯芯照亮（用自发光表示，不放点光，免得近处爆白）
const beamMat = new THREE.MeshBasicMaterial({ color: '#ffb02e', transparent: true, opacity: 0, depthWrite: false, side: THREE.DoubleSide, blending: THREE.AdditiveBlending,
  map: canvasTex(8, 128, (g, w, h) => { const gr = g.createLinearGradient(0, 0, 0, h); gr.addColorStop(0, 'rgba(255,255,255,1)'); gr.addColorStop(0.5, 'rgba(255,255,255,.35)'); gr.addColorStop(1, 'rgba(255,255,255,0)'); g.fillStyle = gr; g.fillRect(0, 0, w, h); }) });
const beacon = { on: 0, spin: 0, hold: 0, col: AMBER.clone(), rot: null };
const checkGate = new THREE.Group(); world.add(checkGate); checkGate.position.set(2, 0, -2.0);
{
  for (const x of [-0.6, 0.6]) { const p = mesh(rbox(0.08, 1.06, 0.08, 0.03), M.gateCheck, checkGate); p.position.set(x, 0.53, 0); p.userData.look = 'gateCheck'; }
  const bar = mesh(rbox(1.28, 0.08, 0.08, 0.03), M.gateCheck, checkGate); bar.position.y = 1.06; bar.userData.look = 'gateCheck';
  const B = new THREE.Group(); B.position.y = 1.1; B.scale.setScalar(1.3); checkGate.add(B);
  mesh(new THREE.CylinderGeometry(0.105, 0.12, 0.05, 32), M.armJ, B).position.y = 0.025;
  // 里面：灯座、灯芯，和一个转着的反光碗（半个圆筒 + 背板），都是不透明的，会被拍进玻璃的折射图里
  mesh(new THREE.CylinderGeometry(0.03, 0.04, 0.04, 16), M.eye, B).position.y = 0.07;
  const bulb = mesh(new THREE.SphereGeometry(0.026, 16, 12), bulbMat, B, { cast: false }); bulb.position.y = 0.105; beacon.bulb = bulb; beacon.beams = [];
  beacon.rot = new THREE.Group(); beacon.rot.position.y = 0.105; B.add(beacon.rot);
  const cup = mesh(new THREE.CylinderGeometry(0.058, 0.058, 0.075, 24, 1, true, -Math.PI / 2, Math.PI), reflMat, beacon.rot, { cast: false }); cup.position.x = -0.012;
  mesh(new THREE.BoxGeometry(0.008, 0.075, 0.116), reflMat, beacon.rot, { cast: false }).position.x = -0.07;
  // 两束光（从灯里往外约 0.8，越远越淡），一束顺着反光碗的开口，一束弱一点在背面；不再往地上打光斑
  const beamGeo = new THREE.ConeGeometry(0.16, 0.62, 28, 1, true); beamGeo.translate(0, -0.31, 0); beamGeo.rotateZ(Math.PI / 2);
  for (const sgn of [1, -1]) { const b = mesh(beamGeo, beamMat, beacon.rot, { cast: false, receive: false }); b.rotation.y = sgn > 0 ? 0 : Math.PI; b.scale.setScalar(sgn > 0 ? 1 : 0.7); b.userData.noAO = true; beacon.beams.push(b); }
  // 玻璃灯罩：一段直筒 + 半球，比原来小一圈
  mesh(new THREE.CylinderGeometry(0.085, 0.085, 0.08, 36, 1, true), domeMat, B, { cast: false, receive: false }).position.y = 0.09;
  const cap = mesh(new THREE.SphereGeometry(0.085, 36, 18, 0, Math.PI * 2, 0, Math.PI / 2), domeMat, B, { cast: false, receive: false }); cap.position.y = 0.13;
}
frameObjs.push(checkGate);
hitbox('check', 1.4, 1.3, 0.3, 2, 0.65, -2.0);

// ───────────────────────── 成片屏 ─────────────────────────
const KINDS = {
  teapot: { prod: '#2a8a78', sub: '#2a8a78', floor: '#ffd9c4', wallTop: '#fff3eb', wallBot: '#ffbf9b', accent: '#ff5a1f', priceNum: 59, fmt: 'v', bg: '#ffe7d8' },
  perfume: { prod: '#e2557f', sub: '#d9b45b', floor: '#e7ddff', wallTop: '#f7f3ff', wallBot: '#c2adff', accent: '#7a4dff', priceNum: 129, fmt: 'v', bg: '#eee6ff' },
  phones: { prod: '#2f5bff', sub: '#2a2a2e', floor: '#cdf2e2', wallTop: '#f0fcf6', wallBot: '#8fdcbd', accent: '#0f9d6e', priceNum: 399, fmt: 'h', bg: '#ddf6eb' },
};
// 成片的出口：终点砖上一个长圆角胶囊形的口子（和砖撞色），外面一圈接近色的凸边。屏幕像吐司一样从口子里弹出来（见“成片屏”）
const OUT = { x: 2.5, z: -3.88, L: 1.66, W: 0.26 };
M.slot = mat(PAL.slot, { roughness: 0.55 }); M.slotRim = mat(PAL.slotRim, { roughness: 0.35 });
{
  const cap = (l, w) => { const sh = new THREE.Shape(), r = w / 2, a = l / 2 - r; sh.moveTo(-a, -r); sh.lineTo(a, -r); sh.absarc(a, 0, r, -Math.PI / 2, Math.PI / 2, false); sh.lineTo(-a, r); sh.absarc(-a, 0, r, Math.PI / 2, Math.PI * 1.5, false); return sh; };
  const rim = cap(OUT.L + 0.16, OUT.W + 0.16); rim.holes.push(cap(OUT.L, OUT.W));
  const rimG = new THREE.ExtrudeGeometry(rim, { depth: 0.03, bevelEnabled: true, bevelThickness: 0.012, bevelSize: 0.012, bevelSegments: 2, curveSegments: 18 }); rimG.rotateX(-Math.PI / 2);
  const r = mesh(rimG, M.slotRim, world, { cast: false }); r.position.set(OUT.x, TILE_H, OUT.z); r.userData.noAO = true;
  const inG = new THREE.ShapeGeometry(cap(OUT.L, OUT.W), 18); inG.rotateX(-Math.PI / 2);
  const inn = mesh(inG, M.slot, world, { cast: false }); inn.position.set(OUT.x, TILE_H + 0.002, OUT.z); inn.userData.noAO = true;
}
function roundedPlane(w, h, r) {
  const s = new THREE.Shape();
  s.moveTo(-w / 2 + r, -h / 2); s.lineTo(w / 2 - r, -h / 2); s.quadraticCurveTo(w / 2, -h / 2, w / 2, -h / 2 + r);
  s.lineTo(w / 2, h / 2 - r); s.quadraticCurveTo(w / 2, h / 2, w / 2 - r, h / 2); s.lineTo(-w / 2 + r, h / 2);
  s.quadraticCurveTo(-w / 2, h / 2, -w / 2, h / 2 - r); s.lineTo(-w / 2, -h / 2 + r); s.quadraticCurveTo(-w / 2, -h / 2, -w / 2 + r, -h / 2);
  const g = new THREE.ShapeGeometry(s, 8), p = g.attributes.position, uv = g.attributes.uv;
  for (let i = 0; i < p.count; i++) uv.setXY(i, p.getX(i) / w + 0.5, p.getY(i) / h + 0.5);
  return g;
}
// 屏幕最大会占的地方：挡路、取景都用它（屏幕本身会动）
const outFrame = new THREE.Mesh(new THREE.BoxGeometry(2.5, 2.45, 0.3)); outFrame.visible = false;
outFrame.position.set(OUT.x, TILE_H + 1.2, OUT.z); world.add(outFrame);
hitbox('out', 2.5, 2.5, 0.5, OUT.x, TILE_H + 1.25, OUT.z);

// ───────────────────────── 商品 ─────────────────────────
const teapotGeo = (() => {
  const g = new TeapotGeometry(1, 8); g.computeBoundingBox(); const b = g.boundingBox, s = 0.17 / (b.max.y - b.min.y);
  g.translate(-(b.min.x + b.max.x) / 2, -b.min.y, -(b.min.z + b.max.z) / 2); g.scale(s, s, s); return g;
})();
function buildProduct(kind, main, sub) {
  const g = new THREE.Group();
  if (kind === 'teapot') { const m = mesh(teapotGeo, main, g); m.rotation.y = AZ - 0.9; }
  if (kind === 'perfume') {
    const b = mesh(rbox(0.13, 0.16, 0.085, 0.03, 3), main, g); b.position.y = 0.08;
    const n = mesh(new THREE.CylinderGeometry(0.02, 0.022, 0.03, 12), main, g); n.position.y = 0.175;
    const c = mesh(rbox(0.07, 0.06, 0.07, 0.015), sub, g); c.position.y = 0.215;
    g.rotation.y = AZ;
  }
  if (kind === 'phones') {
    const base = mesh(new THREE.CylinderGeometry(0.06, 0.07, 0.015, 18), sub, g); base.position.y = 0.008;
    const pole = mesh(new THREE.CylinderGeometry(0.008, 0.008, 0.2, 8), sub, g); pole.position.y = 0.1;
    const band = mesh(new THREE.TorusGeometry(0.078, 0.014, 8, 28, Math.PI), main, g); band.position.y = 0.17;
    for (const s of [-1, 1]) {
      const cup = mesh(new THREE.CylinderGeometry(0.042, 0.042, 0.036, 20), main, g); cup.rotation.z = Math.PI / 2; cup.position.set(s * 0.082, 0.155, 0);
      const pad = mesh(new THREE.CylinderGeometry(0.036, 0.036, 0.012, 18), sub, g); pad.rotation.z = Math.PI / 2; pad.position.set(s * 0.06, 0.155, 0);
    }
    g.rotation.y = AZ;
  }
  g.scale.setScalar(1.25);
  return g;
}
const BASE = 0.5, WALL_H = 0.44, WALL_T = 0.028;
const IG = {
  base: (() => { const g = rbox(BASE, 0.05, BASE, 0.016); g.translate(0, 0.025, 0); return g; })(),
  wallB: new THREE.BoxGeometry(BASE, WALL_H, WALL_T).translate(0, WALL_H / 2, 0),
  wallL: new THREE.BoxGeometry(WALL_T, WALL_H, BASE - WALL_T).translate(0, WALL_H / 2, 0),
  text: new THREE.PlaneGeometry(0.4, 0.165),
  sticker: new THREE.CircleGeometry(0.08, 28),
  tag: new THREE.PlaneGeometry(0.18, 0.1),
  stick: new THREE.CylinderGeometry(0.006, 0.006, 0.14, 6).translate(0, 0.07, 0),
};
const texCache = {};
function wallTex(kind) {
  return texCache['w' + kind] ||= canvasTex(32, 256, (g, w, h) => {
    const K = KINDS[kind], gr = g.createLinearGradient(0, 0, 0, h);
    gr.addColorStop(0, K.wallTop); gr.addColorStop(1, K.wallBot); g.fillStyle = gr; g.fillRect(0, 0, w, h);
  });
}
function wordTex() {
  return texCache['word' + LANG] ||= canvasTex(512, 210, (g, w, h) => {
    const word = STR[LANG].word;
    g.font = `900 ${LANG === 'zh' ? 150 : 140}px ${SANS}`; g.textAlign = 'center'; g.textBaseline = 'middle'; g.lineJoin = 'round';
    g.lineWidth = 34; g.strokeStyle = '#1d1d1f'; g.strokeText(word, w / 2 + 8, h / 2 + 10);
    g.lineWidth = 26; g.strokeStyle = '#ff5a1f'; g.strokeText(word, w / 2, h / 2);
    g.fillStyle = '#fffbe6'; g.fillText(word, w / 2, h / 2);
  });
}
function stickerTex() {
  return texCache.sticker ||= canvasTex(256, 256, (g, w, h) => {
    const cx = w / 2, cy = h / 2;
    g.fillStyle = '#ffffff'; g.beginPath(); g.arc(cx, cy, 124, 0, 7); g.fill();
    for (let i = 0; i < 6; i++) { const a = i / 6 * Math.PI * 2; g.fillStyle = '#ffc93f'; g.beginPath(); g.arc(cx + Math.cos(a) * 58, cy + Math.sin(a) * 58, 48, 0, 7); g.fill(); }
    g.fillStyle = '#ff7a3c'; g.beginPath(); g.arc(cx, cy, 44, 0, 7); g.fill();
  });
}
function priceTex(kind) {
  return texCache['p' + kind] ||= canvasTex(340, 190, (g, w, h) => {
    g.fillStyle = '#e5484d'; rr(g, 6, 6, w - 12, h - 12, 34); g.fill();
    g.fillStyle = '#fff'; g.beginPath(); g.arc(46, h / 2, 14, 0, 7); g.fill();
    g.font = `800 92px ${SANS}`; g.textAlign = 'center'; g.textBaseline = 'middle'; g.fillStyle = '#fff';
    g.fillText('¥' + KINDS[kind].priceNum, w / 2 + 26, h / 2 + 4);
  });
}
const items = [];
class Item {
  constructor(kind) {
    this.kind = kind; this.s = 0; this.stage = 0; this.state = 'rise'; this.yOff = -0.6; this.t = 0;
    this.stop = 0; this.wait = 0; this.waitT = 0; this.dep = 0; this.genT = 1; this.lift = 0;
    this.g = new THREE.Group(); this.g.userData.item = this; this.g.scale.setScalar(ITEM_S); world.add(this.g);
    this.mFloor = mat(PAL.body);
    this.mMain = mat(PAL.body, { roughness: 0.82 });
    this.mSub = mat(PAL.body, { roughness: 0.82 });
    this.mWall = new THREE.MeshStandardMaterial({ map: wallTex(kind), roughness: 0.9 });
    // 底座：刚升上来的白模商品没有底座，到 ① 生成时和两面墙一起长出来
    this.base = mesh(IG.base, this.mFloor, this.g); this.base.visible = false; this.base.scale.set(0.001, 1, 0.001); this.baseK = 0;
    this.wB = mesh(IG.wallB, this.mWall, this.g); this.wB.position.set(0, 0.05, -BASE / 2 + WALL_T / 2);
    this.wL = mesh(IG.wallL, this.mWall, this.g); this.wL.position.set(-BASE / 2 + WALL_T / 2, 0.05, WALL_T / 2);
    this.wB.scale.y = this.wL.scale.y = 0.001; this.wB.visible = this.wL.visible = false;
    this.prod = buildProduct(kind, this.mMain, this.mSub); this.prod.position.set(0.04, 0, 0.04); this.g.add(this.prod);
    const dm = tx => new THREE.MeshStandardMaterial({ map: tx, transparent: true, roughness: 0.6, side: THREE.DoubleSide, alphaTest: 0.02 });
    this.text = mesh(IG.text, dm(wordTex()), this.g, { cast: false }); this.text.position.set(0.03, 0.05 + 0.32, -BASE / 2 + WALL_T + 0.003); this.text.rotation.z = -0.07;
    this.sticker = mesh(IG.sticker, dm(stickerTex()), this.g, { cast: false }); this.sticker.position.set(-BASE / 2 + WALL_T + 0.003, 0.05 + 0.23, 0.08); this.sticker.rotation.y = Math.PI / 2;
    this.tag = new THREE.Group(); this.tag.position.set(0.16, 0.05, 0.17); this.g.add(this.tag);
    mesh(IG.stick, M.clay, this.tag);
    this.tagPlane = mesh(IG.tag, dm(priceTex(kind)), this.tag); this.tagPlane.position.y = 0.18; this.tagPlane.rotation.y = AZ;
    this.pops = { text: -1, sticker: -1, tag: -1 };
    for (const k of ['text', 'sticker', 'tag']) { this[k].visible = false; this[k].scale.setScalar(0.001); }
    items.push(this);
  }
  setKind(kind) {
    this.kind = kind;
    this.g.remove(this.prod); this.prod = buildProduct(kind, this.mMain, this.mSub); this.prod.position.set(0.04, 0.05 * this.baseK, 0.04); this.g.add(this.prod);
    this.mWall.map = wallTex(kind); this.mWall.needsUpdate = true;
    this.tagPlane.material.map = priceTex(kind); this.tagPlane.material.needsUpdate = true;
  }
  // 底座从中间往四周长出来，商品跟着被托高一点
  setBase(k) {
    this.baseK = clamp(k, 0, 1.2); this.base.visible = k > 0.002;
    this.base.scale.set(Math.max(0.001, k), Math.min(1, Math.max(0.001, k)), Math.max(0.001, k));
    this.prod.position.y = 0.05 * Math.min(1, this.baseK);
  }
  startGen(regen = false) {
    if (!regen) this.stage = Math.max(this.stage, 1);
    this.genT = 0; this.regen = regen; this.wB.visible = this.wL.visible = true;
    burst(this.g.position, KINDS[this.kind], regen ? 12 : 18);
  }
  applyColors(e) {
    const K = KINDS[this.kind];
    this.mFloor.color.copy(CLAY).lerp(new THREE.Color(K.floor), e);
    this.mMain.color.copy(CLAY).lerp(new THREE.Color(K.prod), e);
    this.mSub.color.copy(CLAY).lerp(new THREE.Color(K.sub), e);
    this.mMain.roughness = this.mSub.roughness = lerp(0.82, 0.32, e);
  }
  pop(k) { this.pops[k] = 0; this[k].visible = true; }
  setStageInstant(n) {
    this.stage = n;
    if (n >= 1) { this.wB.visible = this.wL.visible = true; this.wB.scale.y = this.wL.scale.y = 1; this.applyColors(1); this.genT = 1; this.setBase(1); }
    if (n >= 2) { this.text.visible = true; this.text.scale.setScalar(1); this.pops.text = 1; }
    if (n >= 3) { this.sticker.visible = true; this.sticker.scale.setScalar(1); this.pops.sticker = 1; }
    if (n >= 4) { this.tag.visible = true; this.tag.scale.setScalar(1); this.pops.tag = 1; }
  }
  refreshLang() { this.text.material.map = wordTex(); this.text.material.needsUpdate = true; }
  animate(dt) {
    if (this.genT < 1) {
      this.genT = Math.min(1, this.genT + dt / (this.regen ? 0.8 : 0.9));
      const g = this.genT;
      if (!this.regen) { this.setBase(backOut(g / 0.45)); this.wB.scale.y = this.wL.scale.y = Math.max(0.001, backOut((g - 0.12) / 0.75)); this.applyColors(smooth(g * 1.2)); }
      else this.applyColors(g < 0.3 ? 1 - g / 0.3 : smooth((g - 0.3) / 0.7));
    }
    for (const k of ['text', 'sticker', 'tag']) {
      const p = this.pops[k];
      if (p >= 0 && p < 1) { this.pops[k] = Math.min(1, p + dt / 0.42); this[k].scale.setScalar(Math.max(0.001, backOut(this.pops[k]))); }
    }
  }
  dispose() { world.remove(this.g); const i = items.indexOf(this); if (i >= 0) items.splice(i, 1); }
}

// 生成时的火花
const SPARK_N = 60;
const sparks = new THREE.InstancedMesh(new THREE.SphereGeometry(0.026, 8, 6), new THREE.MeshStandardMaterial({ color: '#ffffff', emissive: '#ffffff', emissiveIntensity: 0.25, roughness: 0.4 }), SPARK_N);
sparks.castShadow = false; sparks.frustumCulled = false; world.add(sparks);
const sparkData = Array.from({ length: SPARK_N }, () => ({ life: 0, p: V3(), v: V3(), c: new THREE.Color() }));
let sparkIdx = 0;
const _m4 = new THREE.Matrix4(), _q = new THREE.Quaternion(), _sc = V3();
function burst(pos, K, n) {
  const cols = [K.prod, K.wallBot, K.accent, '#ffd23f', '#ffffff'];
  for (let i = 0; i < n; i++) {
    const d = sparkData[sparkIdx++ % SPARK_N];
    d.life = 1; d.p.copy(pos).add(V3(rand(-0.3, 0.3), rand(0.15, 0.55), rand(-0.15, 0.15)));
    d.v.set(rand(-0.7, 0.7), rand(0.6, 1.4), rand(-0.4, 0.4)); d.c.set(cols[i % cols.length]);
  }
}
function updateSparks(dt) {
  for (let i = 0; i < SPARK_N; i++) {
    const d = sparkData[i];
    if (d.life > 0) { d.life -= dt * 1.1; d.v.y -= 2.2 * dt; d.p.addScaledVector(d.v, dt); }
    const s = Math.max(0.0001, d.life > 0 ? Math.min(1, d.life * 2) : 0);
    _m4.compose(d.p, _q, _sc.set(s, s, s)); sparks.setMatrixAt(i, _m4); sparks.setColorAt(i, d.c);
  }
  sparks.instanceMatrix.needsUpdate = true; if (sparks.instanceColor) sparks.instanceColor.needsUpdate = true;
}

// ───────────────────────── 碰撞：小人和被拖的商品不许穿过装置 ─────────────────────────
/* 装置都近似成世界坐标里的盒子（门柱、门梁、屏、警灯、拱门的腿和顶、手机、起终点砖），传送带当成 0.31 高的地板。
   身体 = 竖直的一段：脚下 below、头上 above，水平方向半径 r。上一帧在盒子上面的，盒子就是地板；在盒子下面的，就是天花板；
   否则是墙，水平推出去。小人跳过去时，弧线高到能越过路上所有东西。 */
const COLL = [];
function buildColliders() {
  COLL.length = 0;
  const add = o => { o.updateWorldMatrix(true, true); const b = new THREE.Box3().setFromObject(o, true); if (!b.isEmpty()) COLL.push(b); };
  add(startTile); add(endTile);
  add(armPedestal);   // 机械臂只有立柱挡路；臂在头顶上
  archFeet.forEach(add);
  checkGate.traverse(o => { if (o.isMesh && !o.userData.noAO && o.parent !== beacon.rot) add(o); });
  // 拱门：按竖条切成几块盒子，中间的门洞留空（商品要从里面过）
  gen.updateWorldMatrix(true, false);
  const RO = 0.9, RI = 0.6, YC = 0.44, Z = 0.2;
  for (let i = 0; i < 36; i++) {
    const x0 = -RO + i * 0.05, x1 = x0 + 0.05, xs = [x0, (x0 + x1) / 2, x1];
    const yIn = Math.min(...xs.map(x => Math.abs(x) >= RI ? 0 : YC + Math.sqrt(RI * RI - x * x)));
    const yOut = Math.max(...xs.map(x => YC + Math.sqrt(Math.max(0, RO * RO - x * x))));
    COLL.push(new THREE.Box3(V3(x0, yIn, -Z), V3(x1, yOut, Z)).applyMatrix4(gen.matrixWorld));
  }
  add(outFrame);
}
function distToPath(x, z) {
  let best = 1e9;
  for (let i = 1; i < P.length; i++) {
    const a = P[i - 1], b = P[i], dx = b.x - a.x, dz = b.z - a.z;
    const u = clamp(((x - a.x) * dx + (z - a.z) * dz) / (dx * dx + dz * dz || 1), 0, 1);
    best = Math.min(best, Math.hypot(x - a.x - dx * u, z - a.z - dz * u));
  }
  return best;
}
const overlaps = (b, x, z, r) => x > b.min.x - r && x < b.max.x + r && z > b.min.z - r && z < b.max.z + r;
// 这一块地方最高的东西有多高（跳过去要跳多高）
function topAt(x, z, r) {
  let h = distToPath(x, z) < TRACK_W / 2 + r ? TILE_H : 0;
  for (const b of COLL) if (overlaps(b, x, z, r)) h = Math.max(h, b.max.y);
  return h;
}
function resolveBody(pos, r, below, above, prevY) {
  const E = 0.02;
  let lo = (distToPath(pos.x, pos.z) < TRACK_W / 2 + r ? TILE_H : 0) + below + 0.004, hi = Infinity;
  for (let it = 0; it < 3; it++) {
    let pushed = false;
    for (const b of COLL) {
      if (!overlaps(b, pos.x, pos.z, r)) continue;
      if (prevY - below >= b.max.y - E) { lo = Math.max(lo, b.max.y + below + 0.004); continue; }   // 在它上面：地板
      if (prevY + above <= b.min.y + E && b.min.y - above >= lo) { hi = Math.min(hi, b.min.y - above - 0.004); continue; } // 在它下面钻：天花板
      const ex = [(b.max.x + r) - pos.x, pos.x - (b.min.x - r), (b.max.z + r) - pos.z, pos.z - (b.min.z - r)];
      const m = Math.min(...ex), k = ex.indexOf(m);
      if (k === 0) pos.x += m + 0.002; else if (k === 1) pos.x -= m + 0.002; else if (k === 2) pos.z += m + 0.002; else pos.z -= m + 0.002;
      pushed = true;
    }
    if (!pushed) break;
    lo = Math.max(lo, (distToPath(pos.x, pos.z) < TRACK_W / 2 + r ? TILE_H : 0) + below + 0.004);
  }
  pos.y = Math.max(lo, Math.min(pos.y, hi));
  // 兜底：推了三轮还卡在哪个盒子里，就直接抬到它上面（宁可跳一下也不穿模）
  for (const b of COLL) if (overlaps(b, pos.x, pos.z, r * 0.9) && pos.y - below < b.max.y - 0.01 && pos.y + above > b.min.y + 0.01 && !(pos.y + above <= b.min.y + 0.03)) pos.y = b.max.y + below + 0.004;
  return pos;
}
const CH_R = 0.24, CH_TOP = 0.76;   // 小人身体的半径、连帽子的高度（已乘缩放）
/* ── 走路：地面上的可走网格 + A* 寻路 ──
   10cm 一格；地面、传送带、起终点砖（都不高于 0.36）能走，跨上传送带就是一小步；门柱、拱门、手机这些走不过去。
   规划时再把别的小人、线上的商品周围临时堵上。走传送带比走地面贵一些，能绕就绕着走。 */
const NAV = { x0: -3.5, z0: -6.5, cs: 0.1, nx: 110, nz: 130, h: null };
const STEP = 0.36;
function buildNav() {
  const { x0, z0, cs, nx, nz } = NAV;
  NAV.h = new Float32Array(nx * nz);
  for (let j = 0; j < nz; j++) for (let i = 0; i < nx; i++) {
    const t = topAt(x0 + (i + 0.5) * cs, z0 + (j + 0.5) * cs, CH_R + 0.04);
    NAV.h[j * nx + i] = t <= STEP ? t : -1;
  }
}
const cellOf = (x, z) => [clamp(Math.floor((x - NAV.x0) / NAV.cs), 0, NAV.nx - 1), clamp(Math.floor((z - NAV.z0) / NAV.cs), 0, NAV.nz - 1)];
const cellPos = (i, j) => V3(NAV.x0 + (i + 0.5) * NAV.cs, 0, NAV.z0 + (j + 0.5) * NAV.cs);
function navBlock(self) {
  // 临时障碍：别的小人、线上的商品
  const b = new Uint8Array(NAV.nx * NAV.nz), mark = (x, z, r) => {
    const [i0, j0] = cellOf(x - r, z - r), [i1, j1] = cellOf(x + r, z + r);
    for (let j = j0; j <= j1; j++) for (let i = i0; i <= i1; i++) { const p = cellPos(i, j); if (Math.hypot(p.x - x, p.z - z) < r) b[j * NAV.nx + i] = 1; }
  };
  for (const c of chars) if (c !== self) mark(c.pos.x, c.pos.z, 0.46);
  for (const it of items) if (it.state === 'belt' || it.state === 'rise') mark(it.g.position.x, it.g.position.z, 0.5);
  return b;
}
const walkable = (k, blk) => NAV.h[k] >= 0 && !blk[k];
function nearestWalkable(i, j, blk, maxR = 14) {
  if (walkable(j * NAV.nx + i, blk)) return [i, j];
  for (let r = 1; r <= maxR; r++) {
    let best = null, bd = 1e9;
    for (let dj = -r; dj <= r; dj++) for (let di = -r; di <= r; di++) {
      if (Math.max(Math.abs(di), Math.abs(dj)) !== r) continue;
      const a = i + di, c = j + dj;
      if (a < 0 || c < 0 || a >= NAV.nx || c >= NAV.nz || !walkable(c * NAV.nx + a, blk)) continue;
      const d = di * di + dj * dj; if (d < bd) { bd = d; best = [a, c]; }
    }
    if (best) return best;
  }
  return null;
}
function findPath(from, to, self) {
  const { nx, nz } = NAV, blk = navBlock(self);
  let [si, sj] = cellOf(from.x, from.z), [gi, gj] = cellOf(to.x, to.z);
  const s0 = nearestWalkable(si, sj, blk), g0 = nearestWalkable(gi, gj, blk);
  if (!s0 || !g0) return null;
  [si, sj] = s0; [gi, gj] = g0;
  const N = nx * nz, g = new Float32Array(N).fill(Infinity), came = new Int32Array(N).fill(-1), closed = new Uint8Array(N);
  const heap = [], push = (f, k) => { heap.push([f, k]); let n = heap.length - 1; while (n > 0) { const p = (n - 1) >> 1; if (heap[p][0] <= heap[n][0]) break; [heap[p], heap[n]] = [heap[n], heap[p]]; n = p; } };
  const pop = () => { const top = heap[0], last = heap.pop(); if (heap.length) { heap[0] = last; let n = 0; for (;;) { const l = 2 * n + 1, r = l + 1; let m = n; if (l < heap.length && heap[l][0] < heap[m][0]) m = l; if (r < heap.length && heap[r][0] < heap[m][0]) m = r; if (m === n) break; [heap[m], heap[n]] = [heap[n], heap[m]]; n = m; } } return top; };
  const sk = sj * nx + si, gk = gj * nx + gi, hh = (i, j) => Math.hypot(i - gi, j - gj);
  g[sk] = 0; push(hh(si, sj), sk);
  const D = [[1, 0, 1], [-1, 0, 1], [0, 1, 1], [0, -1, 1], [1, 1, 1.414], [1, -1, 1.414], [-1, 1, 1.414], [-1, -1, 1.414]];
  let found = false, guard = 0;
  while (heap.length && guard++ < 40000) {
    const [, k] = pop(); if (closed[k]) continue; closed[k] = 1;
    if (k === gk) { found = true; break; }
    const i = k % nx, j = (k / nx) | 0;
    for (const [di, dj, w] of D) {
      const a = i + di, c = j + dj; if (a < 0 || c < 0 || a >= nx || c >= nz) continue;
      const k2 = c * nx + a; if (closed[k2] || !walkable(k2, blk)) continue;
      if (di && dj && (!walkable(j * nx + a, blk) || !walkable(c * nx + i, blk))) continue;   // 不切墙角
      const ng = g[k] + w * (NAV.h[k2] > 0.2 ? 2.4 : 1) + (Math.abs(NAV.h[k2] - NAV.h[k]) > 0.1 ? 1.5 : 0);
      if (ng < g[k2]) { g[k2] = ng; came[k2] = k; push(ng + hh(a, c), k2); }
    }
  }
  if (!found) return null;
  const cells = []; for (let k = gk; k >= 0; k = came[k]) cells.push(k); cells.reverse();
  const pts = cells.map(k => cellPos(k % nx, (k / nx) | 0));
  // 拉直：能直接走过去（中间每一格都能走、地面高低一样）就跳过中间的点
  const clear = (a, b) => {
    const n = Math.ceil(a.distanceTo(b) / 0.04), h0 = NAV.h[cellOf(a.x, a.z)[1] * nx + cellOf(a.x, a.z)[0]];
    for (let q = 1; q < n; q++) { const [i, j] = cellOf(lerp(a.x, b.x, q / n), lerp(a.z, b.z, q / n)), k = j * nx + i; if (!walkable(k, blk) || Math.abs(NAV.h[k] - h0) > 0.1) return false; }
    return true;
  };
  const out = [pts[0]];
  for (let a = 0; a < pts.length - 1;) { let b = pts.length - 1; while (b > a + 1 && !clear(pts[a], pts[b])) b--; out.push(pts[b]); a = b; }
  return out;
}
// 这一点脚下的高度（地面 0、传送带/砖 0.31），超出可走高度的不算
function groundAt(x, z, r = CH_R) { const t = topAt(x, z, r); return t <= STEP + 0.01 ? t : 0; }

// 两点之间的直线上最高的东西（去掉起点终点附近一小段）
function pathTop(a, b) {
  let h = 0;
  for (let k = 1; k < 20; k++) { const u = k / 20; h = Math.max(h, topAt(lerp(a.x, b.x, u), lerp(a.z, b.z, u), CH_R)); }
  return h;
}
// 回家路上有高东西时，找一个中转的空地：从中点往两侧、从起点往四周试几个点，挑“最高障碍 + 路程”最小的
function detour(a, b) {
  const direct = pathTop(a, b);
  if (direct <= TILE_H + 0.02) return null;
  const dx = b.x - a.x, dz = b.z - a.z, L = Math.hypot(dx, dz) || 1, nx = -dz / L, nz = dx / L;
  const cands = [];
  for (const d of [0.7, 1.1, 1.6]) for (const sg of [1, -1]) {
    cands.push(V3((a.x + b.x) / 2 + nx * d * sg, 0, (a.z + b.z) / 2 + nz * d * sg));
    cands.push(V3(a.x + nx * d * sg - dx / L * 0.3, 0, a.z + nz * d * sg - dz / L * 0.3));
  }
  let best = null, bc = direct * 3 + L * 0.4;
  for (const w of cands) {
    if (topAt(w.x, w.z, CH_R + 0.05) > 0.001) continue;      // 中转点要落在空地上
    const c = Math.max(pathTop(a, w), pathTop(w, b)) * 3 + (a.distanceTo(w) + w.distanceTo(b)) * 0.4;
    if (c < bc) { bc = c; best = w; }
  }
  return best;
}

// ───────────────────────── 小人（三个，纯几何） ─────────────────────────
const CAP_GEO = new THREE.CapsuleGeometry(0.15, 0.2, 8, 22);
const EYE_GEO = new THREE.CapsuleGeometry(0.016, 0.026, 4, 10);
// 参考 mesq 的白鸽：手臂换成贴着身子的扁翅膀，嘴换成圆润的短鸟嘴
// 翅膀：扁的水滴，上头圆、往下变窄，尖儿朝后下方
const WING_GEO = (() => {
  const g = new THREE.SphereGeometry(1, 22, 16), p = g.attributes.position;
  for (let i = 0; i < p.count; i++) {
    let x = p.getX(i), y = p.getY(i), z = p.getZ(i);
    const d = Math.max(0, -y);
    z = z * (1 - 0.36 * d * d) - 0.3 * d * d; x *= 1 - 0.3 * d;
    p.setXYZ(i, x * 0.036, y * 0.092, z * 0.07);
  }
  g.computeVertexNormals(); return g;
})();
// 鸟嘴：压扁的圆，往前收尖、尖头微微下垂
const BEAK_GEO = (() => {
  const g = new THREE.SphereGeometry(1, 28, 18), p = g.attributes.position;
  for (let i = 0; i < p.count; i++) {
    let x = p.getX(i), y = p.getY(i), z = p.getZ(i);
    if (z > 0) { const t = z * z; x *= 1 - 0.42 * t; y = y * (1 - 0.34 * t) - 0.22 * t; z *= 1.22; }
    p.setXYZ(i, x * 0.056, y * 0.034, z * 0.048);
  }
  g.computeVertexNormals(); return g;
})();
const FOOT_GEO = new THREE.SphereGeometry(0.045, 12, 8);
const BLUSH_GEO = new THREE.SphereGeometry(1, 16, 8);
M.hatLilac.side = THREE.DoubleSide;
// 各戴一件亮色的东西（参考 mesq 的白鸟：墨镜、渔夫帽、鸭舌帽）：生成工橙色安全帽，质检员墨镜，摸鱼的淡紫渔夫帽
function dress(c) {
  const R = c.rig, put = (geo, k, x, y, z) => { const m = mesh(geo, M[k], R); m.position.set(x, y, z); m.userData.look = k; return m; };
  if (c.role === 'worker') {
    put(new THREE.SphereGeometry(0.155, 32, 14, 0, Math.PI * 2, 0, Math.PI / 2), 'hatOrange', 0, 0.395, 0).scale.set(1, 0.78, 1);
    put(new THREE.CylinderGeometry(0.168, 0.168, 0.012, 40), 'hatOrange', 0, 0.398, 0.03).scale.set(1, 1, 1.1);
    put(rbox(0.03, 0.026, 0.2, 0.01), 'hatOrange', 0, 0.5, 0);
  }
  if (c.role === 'inspector') {
    c.eyes.visible = false;
    for (const x of [-1, 1]) {
      const l = put(rbox(0.085, 0.056, 0.02, 0.022, 3), 'shades', x * 0.053, 0.37, 0.147); l.rotation.y = x * 0.36;
      put(rbox(0.008, 0.01, 0.14, 0.004), 'shades', x * 0.146, 0.378, 0.06);
    }
    put(rbox(0.035, 0.011, 0.011, 0.004), 'shades', 0, 0.38, 0.152);
  }
  if (c.role === 'slacker') {
    // 笔记本：抱在胸前，屏幕朝着它自己；从镜头这边看到的是带一个圆标的盖子
    const L = new THREE.Group(); L.position.set(0, 0.2, 0.235); L.rotation.x = -0.08; R.add(L); c.laptop = L;
    const lp = (geo, m, x, y, z) => { const o = mesh(geo, m, L, { cast: false }); o.position.set(x, y, z); return o; };
    lp(rbox(0.25, 0.016, 0.16, 0.006), M.armJ, 0, 0, 0);
    const lid = new THREE.Group(); lid.position.set(0, 0.008, 0.078); lid.rotation.x = 0.28; L.add(lid);   // 铰链在远离它的那一边，盖子微微往外仰
    const lo = (geo, m, x, y, z) => { const o = mesh(geo, m, lid, { cast: false }); o.position.set(x, y, z); return o; };
    lo(rbox(0.25, 0.165, 0.012, 0.006), M.startCol, 0, 0.0825, 0);
    lo(new THREE.CircleGeometry(0.022, 20), M.armJ, 0, 0.09, 0.0068);                       // 盖子背面的圆标（朝镜头）
    lo(new THREE.PlaneGeometry(0.225, 0.14), new THREE.MeshBasicMaterial({ color: new THREE.Color('#bfe0ff').multiplyScalar(1.2) }), 0, 0.0825, -0.0068).rotation.y = Math.PI;   // 屏幕朝着它自己
    // 帽子单独一组：身体前后倾的时候往回扳一点
    c.hat = new THREE.Group(); c.hat.position.y = 0.414; R.add(c.hat);
    const hp = (geo, y) => { const m = mesh(geo, M.hatLilac, c.hat); m.position.y = y; m.userData.look = 'hatLilac'; return m; };
    hp(new THREE.CylinderGeometry(0.112, 0.146, 0.1, 32), 0.066);
    hp(new THREE.CylinderGeometry(0.146, 0.215, 0.032, 40, 1, true), 0).rotation.x = 0.06;
  }
  for (const x of [-1, 1]) {
    const b = mesh(BLUSH_GEO, M.blush, R, { cast: false }); b.userData.look = 'blush';
    b.position.set(x * 0.091, 0.322, 0.116); b.rotation.y = x * 0.66; b.scale.set(0.03, 0.019, 0.01);
  }
}
// 贴地的软影子：小人脚下一块淡紫的圆，跳起来时变淡变小（烘焙 AO 只管不动的东西）
const blobTex = canvasTex(128, 128, (g, w, h) => { const gr = g.createRadialGradient(64, 64, 0, 64, 64, 64); gr.addColorStop(0, 'rgba(255,255,255,1)'); gr.addColorStop(0.5, 'rgba(255,255,255,.5)'); gr.addColorStop(1, 'rgba(255,255,255,0)'); g.fillStyle = gr; g.fillRect(0, 0, w, h); });
const blobGeo = new THREE.PlaneGeometry(0.66, 0.6).rotateX(-Math.PI / 2);
// 翅膀上取一圈点（下半截为主，隔 3 个取 1 个），查翅膀有没有进到装置、传送带或地面里
const WING_PTS = (() => { const P = WING_GEO.attributes.position, out = []; for (let i = 0; i < P.count; i += 3) { const v = V3().fromBufferAttribute(P, i); if (v.y < 0.03) out.push(v); } return out; })();
const _wv = V3();
function wingHit(w, near, belt) {
  for (const p of WING_PTS) {
    const v = _wv.copy(p).applyMatrix4(w.matrixWorld);
    if (v.y < -0.004) return true;
    if (belt && v.y < TILE_H - 0.004 && distToPath(v.x, v.z) < TRACK_W / 2) return true;
    for (const b of near) if (v.x > b.min.x && v.x < b.max.x && v.y > b.min.y && v.y < b.max.y && v.z > b.min.z && v.z < b.max.z) return true;
  }
  return false;
}
const chars = [];
const CH_S = 1.35, HANG = 0.56, RUN_V = 3.6;   // 跑过去的最高速度（原来 2.2）
class Char {
  constructor(role, home, yaw) {
    this.role = role; this.home = home.clone(); this.homeYaw = yaw; this.pos = home.clone(); this.yaw = yaw;
    this.state = 'idle'; this.phase = Math.random() * 6; this.blinkT = rand(1, 4); this.blinking = 0; this.cool = 0; this.wake = 0; this.nod = 0; this.busy = 0;
    this.root = new THREE.Group(); this.root.userData.char = this; this.root.scale.setScalar(CH_S); world.add(this.root);
    this.rig = new THREE.Group(); this.root.add(this.rig);
    this.body = mesh(CAP_GEO, M.char, this.rig); this.body.position.y = 0.25; this.body.userData.look = 'felt';
    this.eyes = new THREE.Group(); this.eyes.position.set(0, 0.365, 0.134); this.rig.add(this.eyes);
    for (const x of [-0.05, 0.05]) { const e = mesh(EYE_GEO, M.eye, this.eyes, { cast: false }); e.position.x = x; }
    // 嘴在两眼中间偏下，一半埋进脸里
    this.beak = mesh(BEAK_GEO, M.beak, this.rig); this.beak.position.set(0, 0.316, 0.142); this.beak.userData.look = 'beak';
    // 翅膀（仍叫 arm，挂在肩上，动作沿用原来的手臂）：翅根稍往外，一半贴进身子
    // 收拢时翅膀外沿正好在身体的碰撞半径上；张开时由 fitWings() 管着不碰东西
    const arm = side => { const p = new THREE.Group(); p.position.set(side * 0.146, 0.275, -0.005); this.rig.add(p); const a = mesh(WING_GEO, M.char, p); a.position.y = -0.078; p.rotation.z = side * 0.12; return p; };
    this.armL = arm(-1); this.armR = arm(1);
    this.feet = [-1, 1].map(s => { const f = mesh(FOOT_GEO, M.char, this.root); f.scale.set(1, 0.6, 1.3); f.position.set(s * 0.07, 0.022, 0.03); f.userData.look = 'felt'; return f; });
    this.armL.children[0].userData.look = 'felt'; this.armR.children[0].userData.look = 'felt';
    dress(this);
    this.blob = new THREE.Mesh(blobGeo, new THREE.MeshBasicMaterial({ map: blobTex, color: TH.blob, transparent: true, opacity: 0.32, depthWrite: false }));
    this.blob.userData.noAO = true; this.blob.renderOrder = 1; scene.add(this.blob);
    chars.push(this);
  }
  say(text, cls = '', dur = 1.8) { bubble(this, text, cls, dur); }
  leapTo(get, dur, done, H0 = 0.75) {
    const p0 = this.pos.clone(), p1 = get(), L = { p0, get, t: 0, dur, done, H: H0, a0: 0, a1: 0, ex: 1 };
    const at = u => topAt(lerp(p0.x, p1.x, u), lerp(p0.z, p1.z, u), CH_R) - lerp(p0.y, p1.y, u);
    for (let k = 0; k <= 4; k++) { if (at(k * 0.05) > 0.35) L.a0 = 0.2; if (at(1 - k * 0.05) > 0.35) L.a1 = 0.2; }
    for (let k = 1; k < 20; k++) if (at(k / 20) > 0.6) L.ex = 0.6;
    this.state = 'leap'; this.L = L;
  }
  goHome(delay = 0) { this.state = 'wait'; this.waitT = delay; }
  hopHome() {
    const done = () => { this.pos.copy(this.home); this.state = 'idle'; };
    const walkHome = () => this.runTo(() => this.home, done, 0.06);
    // 还在半空（刚从商品上松手）：先落到正下方能站的地方，再走回家
    const [i, j] = cellOf(this.pos.x, this.pos.z), c = nearestWalkable(i, j, navBlock(this));
    const land = c ? cellPos(c[0], c[1]) : this.home.clone();
    land.y = groundAt(land.x, land.z);
    if (this.pos.y > land.y + 0.05 || land.distanceTo(V3(this.pos.x, land.y, this.pos.z)) > 0.08) this.leapTo(() => land, 0.3, walkHome, 0.12);
    else walkHome();
  }
  // 沿地面快步走到 get() 给的位置（会动的目标会隔一会儿重新找路）；找不到路就退回跳过去
  runTo(get, done, arrive = 0.3, vmax = TUNE.runSpeed) {
    this.state = 'run'; this.R = { get, done, arrive, vmax, path: null, wi: 1, replanT: 0, goal: V3(), v: 0, ph: 0 };
  }
  update(dt, time) {
    const st = this.state;
    this.rig.rotation.set(0, 0, 0); this.rig.position.set(0, 0, 0); this.rig.scale.set(1, 1, 1);
    this.armL.rotation.set(0, 0, -0.12); this.armR.rotation.set(0, 0, 0.12); this.feet.forEach(f => { f.rotation.x = 0; f.position.y = 0.022; f.position.z = 0.03; });
    if (st === 'leap') {
      const L = this.L, p1 = L.get();
      // 沿起点到落点的直线取样：路上有多高的东西，弧线就至少跳多高（只增不减，免得抖）
      const uOf = tt => smooth(clamp((tt - L.a0) / (1 - L.a0 - L.a1), 0, 1)), arc = tt => Math.pow(Math.sin(Math.PI * tt), L.ex);
      for (let k = 1; k < 20; k++) {
        const tt = k / 20, u = uOf(tt);
        const need = topAt(lerp(L.p0.x, p1.x, u), lerp(L.p0.z, p1.z, u), CH_R) + 0.05 - lerp(L.p0.y, p1.y, u);
        if (need > 0) L.H = Math.min(2.4, Math.max(L.H, need / Math.max(0.35, arc(tt))));
      }
      L.t = Math.min(1, L.t + dt / (L.dur * (1 + 0.2 * Math.max(0, L.H - 0.75))));
      this.pos.lerpVectors(L.p0, p1, uOf(L.t)); this.pos.y += arc(L.t) * L.H;
      if (L.t < 0.86) this.pos.y = Math.max(this.pos.y, topAt(this.pos.x, this.pos.z, CH_R) + 0.01);
      const dx = p1.x - L.p0.x, dz = p1.z - L.p0.z;
      if (dx * dx + dz * dz > 0.01) this.yaw = angDamp(this.yaw, Math.atan2(dx, dz), 10, dt);
      this.rig.rotation.x = -0.3; this.armL.rotation.x = this.armR.rotation.x = -2.7; this.feet.forEach(f => (f.rotation.x = 0.6));
      const fl = 0.3 + 0.3 * Math.sin(time * 34); this.armL.rotation.z = -fl; this.armR.rotation.z = fl;   // 跳起来扑扇翅膀
      if (L.t >= 1) { const d = L.done; this.L = null; this.state = 'idle'; d && d(); }
    } else if (st === 'run') {
      const R = this.R, tgt = R.get();
      if (!tgt) { this.R = null; this.state = 'idle'; this.goHome(0.1); }
      else {
        R.replanT -= dt;
        if (!R.path || (R.replanT <= 0 && V3(tgt.x, 0, tgt.z).distanceTo(R.goal) > 0.2)) {
          R.replanT = 0.3; R.goal.set(tgt.x, 0, tgt.z);
          R.path = findPath(this.pos, R.goal, this); R.wi = 1;
          if (!R.path) { const d = R.done; this.R = null; this.state = 'idle'; this.leapTo(R.get, 0.6, d); return this.update(0, time); }
        }
        // 沿路点快步走
        const wp = R.path[Math.min(R.wi, R.path.length - 1)];
        const dx = wp.x - this.pos.x, dz = wp.z - this.pos.z, dist = Math.hypot(dx, dz);
        const left = Math.hypot(tgt.x - this.pos.x, tgt.z - this.pos.z);
        R.v = Math.min(R.vmax, R.v + dt * 26) * (left < 0.45 ? clamp(left / 0.45, 0.45, 1) : 1);
        const stepLen = Math.min(dist, R.v * dt);
        if (dist > 1e-4) {
          this.pos.x += dx / dist * stepLen; this.pos.z += dz / dist * stepLen;
          this.yaw = angDamp(this.yaw, Math.atan2(dx, dz), 16, dt);
        }
        if (dist < 0.05 && R.wi < R.path.length - 1) R.wi++;
        // 高度：跟着脚下的地面（跨上传送带是一小步），往前多看一点提前抬脚，绝不低于脚下实际的高度
        const ax = dist > 1e-4 ? dx / dist * 0.18 : 0, az = dist > 1e-4 ? dz / dist * 0.18 : 0;
        const gNow = groundAt(this.pos.x, this.pos.z), gAhead = Math.max(gNow, groundAt(this.pos.x + ax, this.pos.z + az));
        this.pos.y = Math.max(damp(this.pos.y, gAhead, 22, dt), gNow);
        // 快步走的样子：前倾、迈腿、一颠一颠，翅膀张开一点、一步扑两下
        R.ph += stepLen * 9;
        const sw = Math.sin(R.ph), flap = 0.32 + 0.38 * (0.5 + 0.5 * Math.sin(R.ph * 2));
        this.rig.rotation.x = 0.24; this.rig.position.y = Math.abs(Math.cos(R.ph)) * 0.03;
        this.armL.rotation.x = sw * 0.4; this.armR.rotation.x = -sw * 0.4;
        this.armL.rotation.z = -flap; this.armR.rotation.z = flap;
        this.feet[0].position.z = 0.03 + sw * 0.07; this.feet[1].position.z = 0.03 - sw * 0.07;
        this.feet[0].position.y = 0.022 + Math.max(0, Math.cos(R.ph)) * 0.035; this.feet[1].position.y = 0.022 + Math.max(0, -Math.cos(R.ph)) * 0.035;
        if (left < R.arrive || (R.wi >= R.path.length - 1 && dist < 0.04)) { const d = R.done; this.R = null; this.state = 'idle'; d && d(); }
      }
    } else if (st === 'wait') {
      this.waitT -= dt; this.roleIdle(dt, time);
      if (this.waitT <= 0) this.hopHome();
    } else if (st === 'tug' || st === 'ride') {
      const it = st === 'tug' ? drag?.item : this.rideItem;
      if (!it) this.goHome(0.2);
      else {
        const ip = it.g.position, slot = st === 'tug' ? drag.slot : it.ret?.to || ip;
        const dir = V3(slot.x - ip.x, 0, slot.z - ip.z); const len = dir.length();
        if (len > 0.001) dir.divideScalar(len); else dir.set(-Math.sin(this.yaw), 0, -Math.cos(this.yaw));
        this.pos.set(ip.x + dir.x * 0.22, ip.y - HANG + Math.sin(time * 17) * 0.025, ip.z + dir.z * 0.22);
        resolveBody(this.pos, CH_R, 0, CH_TOP, this.prevY ?? this.pos.y);
        this.yaw = angDamp(this.yaw, Math.atan2(-dir.x, -dir.z), 12, dt);
        this.rig.rotation.x = 0.32 + Math.sin(time * 15) * 0.07;
        this.armL.rotation.x = -2.75 + Math.sin(time * 17) * 0.1; this.armR.rotation.x = -2.75 - Math.sin(time * 17) * 0.1;
        const fl = 0.14 + 0.16 * Math.abs(Math.sin(time * 22)); this.armL.rotation.z = -fl; this.armR.rotation.z = fl;
        this.feet[0].rotation.x = Math.sin(time * 20) * 0.9; this.feet[1].rotation.x = -Math.sin(time * 20) * 0.9;
      }
    } else this.roleIdle(dt, time);
    this.blinkT -= dt;
    if (this.blinkT < 0) { this.blinkT = rand(2, 5); this.blinking = 0.13; }
    if (this.blinking > 0) this.blinking -= dt;
    this.eyes.scale.y = this.blinking > 0 ? 0.15 : 1;
    const tilt = 1 - Math.cos(this.rig.rotation.x);
    this.rig.position.y += 0.15 * tilt + 0.012 * Math.min(1, Math.abs(this.rig.rotation.x) * 4);
    if (this.hat) this.hat.rotation.x = -this.rig.rotation.x * 0.45;
    this.prevY = this.pos.y;
    this.root.position.copy(this.pos); this.root.rotation.y = this.yaw;
    this.fitWings();
  }
  // 翅膀张开时比身子宽：附近有装置或传送带，就量一下翅膀上的点，碰到了就把翅膀往身子收（最多收四次）
  fitWings() {
    if (this.state === 'idle') return;   // 在家待着的姿势都是量过的，不用每帧查
    const x = this.pos.x, z = this.pos.z;
    const near = COLL.filter(b => overlaps(b, x, z, 0.6)), belt = distToPath(x, z) < TRACK_W / 2 + 0.6;
    if (!near.length && !belt && this.role !== 'slacker') return;
    this.root.updateMatrixWorld(true);
    for (const arm of [this.armL, this.armR]) {
      for (let k = 0; k < 4 && wingHit(arm.children[0], near, belt); k++) {
        arm.rotation.z *= 0.45;
        if (Math.abs(arm.rotation.x) < 1.5) arm.rotation.x *= 0.5;
        arm.updateMatrixWorld(true);
      }
    }
  }
  roleIdle(dt, time) {
    const ph = time * 2.2 + this.phase;
    let want = this.homeYaw, bob = Math.sin(ph) * 0.01;
    const tgt = drag ? drag.item.g.position : ptr.inScene ? ptr.world : null;
    const lw = drag ? 1 : lookW;
    if (tgt && lw > 0.01 && this.role !== 'slacker') want = this.homeYaw + angDiff(this.homeYaw, Math.atan2(tgt.x - this.pos.x, tgt.z - this.pos.z)) * lw * 0.85;
    const R = this.rig;
    if (this.role === 'worker') {
      // 有活的时候举手“施法”，没活时看着线上那一件
      const b = this.busy;
      this.armL.rotation.x = this.armR.rotation.x = -0.3 - b * 1.9 + Math.sin(time * 12) * 0.12 * b;
      this.armL.rotation.z = -0.12 - b * 0.4; this.armR.rotation.z = 0.12 + b * 0.4;
      bob += b * Math.abs(Math.sin(time * 9)) * 0.03;
      const f = headingTo(0);
      if (lw < 0.3 && f) want = Math.atan2(f.g.position.x - this.pos.x, f.g.position.z - this.pos.z) * 0.6 + this.homeYaw * 0.4;
    }
    if (this.role === 'inspector') {
      this.armL.rotation.x = -0.95; this.armR.rotation.x = -0.2 + Math.sin(ph) * 0.08;
      const f = headingTo(2);
      if (lw < 0.5 && f && f.state === 'belt') want = Math.atan2(f.g.position.x - this.pos.x, f.g.position.z - this.pos.z);
      R.rotation.x = -this.nod * 0.35;
    }
    if (this.role === 'slacker') {
      // 写代码的：站着抱着笔记本，低头看屏幕，两只翅膀在键盘上敲；有代码在写时敲得飞快
      this.typeK = damp(this.typeK || 0, code.it && code.line < 3 ? 1 : 0, 6, dt);
      const f = lerp(5, 19, this.typeK), amp = 0.05 + 0.13 * this.typeK;
      R.rotation.x = 0.06 + Math.sin(time * f * 0.5) * 0.012 * this.typeK;
      this.armL.rotation.x = -1.02 + Math.max(0, Math.sin(time * f)) * amp;
      this.armR.rotation.x = -1.02 + Math.max(0, Math.sin(time * f + 1.9)) * amp;
      this.armL.rotation.z = -0.3; this.armR.rotation.z = 0.3;
      bob += Math.abs(Math.sin(time * f * 0.5)) * 0.005 * this.typeK;
      want = this.homeYaw;
    }
    this.busy = Math.max(0, this.busy - dt * 1.5);
    this.nod = Math.max(0, this.nod - dt * 2.5);
    this.cool = Math.max(0, this.cool - dt);
    this.yaw = angDamp(this.yaw, want, 6, dt);
    R.position.y = bob;
  }
}
const worker = new Char('worker', V3(-0.45, 0, 0.7), 1.2);   // 在拱门旁边（传送带另一侧）守着
const inspector = new Char('inspector', V3(3.15, 0, -1.75), -1.15);
// 写代码的：站在传送带前面（靠镜头这侧）、弯道出口旁边，面朝镜头，稍微侧向机械臂和商品
const slacker = new Char('slacker', V3(P2.x - N2.x * 0.92, 0, P2.z - N2.z * 0.92), AZ - 0.3);
worker.root.userData.tipKey = 'ch.worker'; inspector.root.userData.tipKey = 'ch.inspector'; slacker.root.userData.tipKey = 'ch.slacker';
frameObjs.push(worker.root);

function updateBlobs() {
  for (const c of chars) {
    const k = clamp(1 - c.pos.y / 0.9, 0, 1);
    c.blob.position.set(c.pos.x, 0.004, c.pos.z); c.blob.scale.setScalar(0.6 + 0.4 * k); c.blob.material.opacity = 0.3 * k * (c.rv ? c.rv.y : 1);
    c.blob.visible = k > 0.02;
  }
}

/* ── 烘焙地面 AO：启动时从正上方拍一张高度图（只拍不动的东西），再算每一点四周被挡住多少。
   只做一次，之后地面多读一张小贴图。代替每帧都要算的屏幕空间 AO ── */
function bakeGroundAO() {
  const N = 512, HALF = 6.5, cx = 1.5, cz = -0.5;
  const cam = new THREE.OrthographicCamera(-HALF, HALF, HALF, -HALF, 0.1, 60);
  cam.position.set(cx, 30, cz); cam.up.set(0, 0, -1); cam.lookAt(cx, 0, cz); cam.updateMatrixWorld(); cam.updateProjectionMatrix();
  const hRT = new THREE.WebGLRenderTarget(N, N, { type: THREE.HalfFloatType, minFilter: THREE.NearestFilter, magFilter: THREE.NearestFilter, depthBuffer: true });
  const aoRT = new THREE.WebGLRenderTarget(N, N, { type: THREE.UnsignedByteType, depthBuffer: false });
  const hMat = new THREE.ShaderMaterial({
    side: THREE.DoubleSide,
    vertexShader: 'varying float vY; void main() { vec4 w = modelMatrix * vec4(position, 1.0); vY = w.y; gl_Position = projectionMatrix * viewMatrix * w; }',
    fragmentShader: 'varying float vY; void main() { gl_FragColor = vec4(vY, 0.0, 0.0, 1.0); }',
  });
  const hidden = [];
  const hide = o => { if (o.visible) { o.visible = false; hidden.push(o); } };
  scene.traverse(o => { if (o.userData.noAO || o.userData.char || o.isInstancedMesh || o.isLight || (WIREFRAME && o.isLineSegments)) hide(o); });   // 线框只是轮廓，不该在地面上烘出一整块暗的
  items.forEach(i => hide(i.g)); hide(ground);
  const bg = scene.background, cc = renderer.getClearColor(new THREE.Color()), ca = renderer.getClearAlpha();
  scene.background = null; scene.overrideMaterial = hMat;
  renderer.setClearColor(0x000000, 1);
  renderer.setRenderTarget(hRT); renderer.clear(); renderer.render(scene, cam);
  scene.overrideMaterial = null; scene.background = bg; hidden.forEach(o => (o.visible = true));
  const quad = new FullScreenQuad(new THREE.ShaderMaterial({
    uniforms: { hTex: { value: hRT.texture } },
    vertexShader: 'varying vec2 vUv; void main() { vUv = uv; gl_Position = vec4(position.xy, 0.0, 1.0); }',
    fragmentShader: `uniform sampler2D hTex; varying vec2 vUv;
      void main() {
        float h0 = texture2D(hTex, vUv).r;
        if (h0 > 0.02) { gl_FragColor = vec4(vec3(0.35), 1.0); return; }   // 被盖住的地方看不见，给暗值免得边上漏白
        float occ = 0.0;
        for (int d = 0; d < 20; d++) {
          float a = (float(d) + 0.5) * 6.2831853 / 20.0;
          vec2 dir = vec2(cos(a), sin(a));
          float best = 0.0;
          for (int s = 1; s <= 14; s++) {
            float r = 0.012 + 0.68 * pow(float(s) / 14.0, 1.8);
            float h = texture2D(hTex, vUv + dir * r / ${(HALF * 2).toFixed(1)}).r;
            best = max(best, h / sqrt(h * h + r * r) * (1.0 - r / 0.72));
          }
          occ += best;
        }
        gl_FragColor = vec4(vec3(clamp(1.0 - 1.05 * occ / 20.0, 0.0, 1.0)), 1.0);
      }`,
  }));
  renderer.setRenderTarget(aoRT); quad.render(renderer);
  renderer.setRenderTarget(null); renderer.setClearColor(cc, ca);
  quad.material.dispose(); quad.dispose(); hMat.dispose(); hRT.dispose();
  AO_BAKE.tex = aoRT.texture;
  AO_BAKE.vp.multiplyMatrices(cam.projectionMatrix, cam.matrixWorldInverse);
}

// ───────────────────────── 成片信息流 ─────────────────────────
const studio = {
  scene: new THREE.Scene(), cam: new THREE.PerspectiveCamera(30, 9 / 16, 0.05, 50),
  rt: new THREE.WebGLRenderTarget(540, 960, { samples: 4, type: THREE.HalfFloatType }),
  list: [], cur: 0, camY: 0, fmt: 'v', bg: new THREE.Color('#ffe7d8'), shownAt: 0, flash: 0, wheelLock: 0,
};
studio.scene.background = studio.bg;
{ const d = new THREE.DirectionalLight('#fff3e2', 1.7); d.position.set(-1.0, 2.4, 2.2); studio.scene.add(d); }
const ovV = canvasTex(540, 960, () => {}), ovH = canvasTex(960, 540, () => {});

// ───────────────────────── 成片屏：吐司机式弹出 ─────────────────────────
// 每件成品对应一块新屏幕（竖屏商品是手机，横屏商品是显示器），两块轮流用。
// 商品过终点线：上一块往上升，同时从上往下被网点擦掉；新的一块从口子里弹出来（先冲过头一点再回弹），
// 屏幕先是流动的渐变色和几张贴纸；商品飞进屏幕后，渐变淡出、换成成片视频，贴纸收起来。
const DEV = { v: { w: 1.3, h: 2.31, lift: -0.06, r: 0.13 }, h: { w: 2.5, h: 1.41, lift: 0.55, r: 0.06 } };   // 显示器和以前一样大
const SLOT_FIT = (OUT.L - 0.06) / DEV.h.w;   // 显示器比口子宽：穿过口子时先收窄，出来后再撑开
const SCREEN_T = { value: 0 }, GRAD_C = PAL.grad.map(c => new THREE.Color(c));
const SCREEN_VS = 'varying vec2 vUv; varying float vWY; void main() { vUv = uv; vec4 w = modelMatrix * vec4( position, 1.0 ); vWY = w.y; gl_Position = projectionMatrix * viewMatrix * w; }';
function screenMat(U) {
  return new THREE.ShaderMaterial({
    uniforms: { uTex: { value: studio.rt.texture }, uMix: U.mix, uTime: SCREEN_T, uC: { value: GRAD_C }, uWipe: U.wipe, uWY0: U.y0, uWY1: U.y1, uWCell: HT.htCell },
    vertexShader: SCREEN_VS,
    fragmentShader: `uniform sampler2D uTex; uniform float uMix, uTime, uWipe, uWY0, uWY1, uWCell; uniform vec3 uC[ 4 ]; varying vec2 vUv; varying float vWY;
      vec3 pal( float x ) { x = fract( x ) * 4.0; float f = smoothstep( 0.0, 1.0, fract( x ) );
        if ( x < 1.0 ) return mix( uC[ 0 ], uC[ 1 ], f ); if ( x < 2.0 ) return mix( uC[ 1 ], uC[ 2 ], f ); if ( x < 3.0 ) return mix( uC[ 2 ], uC[ 3 ], f ); return mix( uC[ 3 ], uC[ 0 ], f ); }
      void main() {
        ${WIPE_GLSL('vWY')}
        float t = uTime * 0.22;
        float g = vUv.y * 0.75 + vUv.x * 0.3 + 0.12 * sin( vUv.x * 6.0 + t * 7.0 ) + 0.08 * sin( vUv.y * 9.0 - t * 5.0 ) + t;
        vec3 grad = pal( g ) + 0.22 * smoothstep( 0.55, 0.0, length( vUv - vec2( 0.5 + 0.28 * sin( t * 3.1 ), 0.55 + 0.25 * cos( t * 2.3 ) ) ) );
        gl_FragColor = vec4( mix( grad, texture2D( uTex, vUv ).rgb, uMix ), 1.0 );
      }`,
  });
}
function overlayMat(U, tex) {
  return new THREE.ShaderMaterial({
    uniforms: { uTex: { value: tex }, uA: U.mix, uWipe: U.wipe, uWY0: U.y0, uWY1: U.y1, uWCell: HT.htCell }, transparent: true, depthWrite: false,
    vertexShader: SCREEN_VS,
    fragmentShader: `uniform sampler2D uTex; uniform float uA, uWipe, uWY0, uWY1, uWCell; varying vec2 vUv; varying float vWY;
      void main() { ${WIPE_GLSL('vWY')} vec4 c = texture2D( uTex, vUv ); gl_FragColor = vec4( c.rgb, c.a * uA ); }`,
  });
}
// 贴纸（参考 mesq 那种白边贴纸）：星星、爱心、笑脸、NEW
const STICK_TEX = ['star', 'heart', 'smile', 'new'].map(kind => canvasTex(160, 160, (g, w, h) => {
  const cx = w / 2, cy = h / 2;
  const star = r => { g.beginPath(); for (let i = 0; i < 10; i++) { const a = -Math.PI / 2 + i * Math.PI / 5, rr = i % 2 ? r * 0.45 : r; g.lineTo(cx + Math.cos(a) * rr, cy + Math.sin(a) * rr); } g.closePath(); };
  const heart = r => { g.beginPath(); g.moveTo(cx, cy + r * 0.85); g.bezierCurveTo(cx - r * 1.3, cy + r * 0.05, cx - r * 0.7, cy - r * 1.0, cx, cy - r * 0.35); g.bezierCurveTo(cx + r * 0.7, cy - r * 1.0, cx + r * 1.3, cy + r * 0.05, cx, cy + r * 0.85); g.closePath(); };
  const shape = r => kind === 'star' ? star(r) : kind === 'heart' ? heart(r) : kind === 'smile' ? (g.beginPath(), g.arc(cx, cy, r, 0, 7)) : (g.beginPath(), g.roundRect(cx - r * 1.15, cy - r * 0.6, r * 2.3, r * 1.2, r * 0.6));
  g.lineJoin = 'round';
  shape(58); g.lineWidth = 22; g.strokeStyle = '#ffffff'; g.stroke(); g.fillStyle = '#ffffff'; g.fill();
  shape(52); g.fillStyle = { star: '#ffd23f', heart: '#ff4f8b', smile: '#ff8a3d', new: '#8d6bff' }[kind]; g.fill();
  g.fillStyle = '#1d1d1f';
  if (kind === 'smile') { g.beginPath(); g.arc(cx - 16, cy - 10, 6, 0, 7); g.arc(cx + 16, cy - 10, 6, 0, 7); g.fill(); g.lineWidth = 7; g.strokeStyle = '#1d1d1f'; g.beginPath(); g.arc(cx, cy + 2, 22, 0.15 * Math.PI, 0.85 * Math.PI); g.stroke(); }
  if (kind === 'new') { g.fillStyle = '#ffffff'; g.font = `900 40px ${SANS}`; g.textAlign = 'center'; g.textBaseline = 'middle'; g.fillText('NEW!', cx, cy + 2); }
}));
function makeDevice() {
  const U = { wipe: { value: 0 }, y0: { value: 0 }, y1: { value: 1 }, mix: { value: 0 } };
  const g = new THREE.Group(); g.position.set(OUT.x, TILE_H, OUT.z); g.visible = false; world.add(g);
  const inner = new THREE.Group(); g.add(inner);
  const bodyMat = M.phone.clone(); bodyMat.userData = { wipe: U, rv: [2, 1, 0] }; bodyMat.customProgramCacheKey = () => 'toon-wipe';
  const d = { g, inner, U, fmt: 'v', state: 'off', t: 0, filled: false, top: 1, bottom: 0 };
  d.body = mesh(new THREE.BufferGeometry(), bodyMat, inner);
  // 显示器的支杆：细圆杆 + 顶上一个小托块（不再是一块粗板）
  d.neck = new THREE.Group(); inner.add(d.neck);
  d.stem = mesh(new THREE.CylinderGeometry(0.032, 0.036, 1, 20), bodyMat, d.neck); d.collar = mesh(rbox(0.34, 0.07, 0.07, 0.03), bodyMat, d.neck);
  d.screen = mesh(new THREE.BufferGeometry(), screenMat(U), inner, { cast: false, receive: false });
  d.ovMat = { v: overlayMat(U, ovV), h: overlayMat(U, ovH) };
  d.overlay = mesh(new THREE.BufferGeometry(), d.ovMat.v, inner, { cast: false, receive: false });
  d.stickers = STICK_TEX.map(tx => { const m = mesh(new THREE.PlaneGeometry(0.34, 0.34), new THREE.MeshBasicMaterial({ map: tx, transparent: true, depthWrite: false }), inner, { cast: false, receive: false }); m.visible = false; return m; });
  [d.body, d.stem, d.collar, d.screen, d.overlay, ...d.stickers].forEach(m => (m.userData.noAO = true));
  return d;
}
function shapeDevice(d, fmt) {
  const D = DEV[fmt], cy = D.lift + D.h / 2, sw = D.w - 0.08, sh = D.h - 0.08, r = Math.max(0.02, D.r - 0.04);
  d.fmt = fmt;
  d.body.geometry.dispose(); d.body.geometry = rbox(D.w, D.h, 0.1, D.r, 4); d.body.position.set(0, cy, 0);
  d.screen.geometry.dispose(); d.screen.geometry = roundedPlane(sw, sh, r); d.screen.position.set(0, cy, 0.052);
  d.overlay.geometry.dispose(); d.overlay.geometry = roundedPlane(sw, sh, r); d.overlay.position.set(0, cy, 0.054); d.overlay.material = d.ovMat[fmt];
  d.neck.visible = fmt === 'h';
  d.stem.scale.set(1, D.lift + 0.16, 1); d.stem.position.set(0, (D.lift - 0.16) / 2, -0.01); d.collar.position.set(0, D.lift + 0.02, -0.03);
  d.top = D.lift + D.h; d.bottom = Math.min(-0.12, D.lift);
  // 贴纸：散在屏幕四周，一张一张蹦出来
  const spots = fmt === 'v' ? [[-0.3, 0.72], [0.32, 0.38], [-0.28, -0.3], [0.3, -0.7]] : [[-0.36, 0.26], [0.36, 0.22], [-0.14, -0.26], [0.2, -0.28]];
  d.stickers.forEach((m, i) => { m.position.set(spots[i][0] * sw, cy + spots[i][1] * sh * (fmt === 'v' ? 0.5 : 0.9), 0.06 + i * 0.002); m.userData.size = fmt === 'v' ? 1 : 1.25; m.rotation.z = rand(-0.4, 0.4); m.userData.delay = 0.25 + i * 0.12 + rand(0, 0.08); m.scale.setScalar(0.001); m.visible = false; });
}
const devs = [makeDevice(), makeDevice()];
let devCur = 0;
// 开场：第一块直接立着，放的是已经做好的那条
function devShow(fmt) { const d = devs[devCur]; shapeDevice(d, fmt); d.g.visible = true; d.state = 'up'; d.t = 9; d.filled = true; d.U.mix.value = 1; d.U.wipe.value = 0; d.inner.position.y = 0; }
// 商品过终点线：旧的升走、新的弹出来
function outputNext(fmt) {
  const old = devs[devCur];
  devCur ^= 1;
  if (old.state !== 'off') { old.state = 'push'; old.t = 0; old.pusher = devs[devCur]; old.y0 = old.inner.position.y; old.body.castShadow = false; }
  const d = devs[devCur]; shapeDevice(d, fmt);
  d.g.visible = true; d.state = 'pop'; d.t = 0; d.filled = false; d.U.mix.value = 0; d.U.wipe.value = 0; d.body.castShadow = true;
  d.inner.position.y = -(d.top + 0.1);
}
// 商品飞进屏幕：换成视频
function devFill() { devs[devCur].filled = true; }
const _scr = V3();
function screenCenter() { const d = devs[devCur], D = DEV[d.fmt]; return _scr.set(OUT.x, TILE_H + d.inner.position.y + D.lift + D.h * 0.5, OUT.z + 0.12); }
function updateDevices(dt, time) {
  SCREEN_T.value = time;
  for (const d of devs) {
    if (d.state === 'off') continue;
    d.t += dt;
    if (d.state === 'pop') {
      // 从口子里升上来（0.7 秒，先快后慢），到位后小幅回弹几下，带一点压扁拉长；
      // 显示器比口子宽，穿口子时先收窄，底边出了口子再弹着撑开
      const PT = TUNE.popTime, A = d.top + 0.1, e = 1 - Math.pow(1 - Math.min(1, d.t / PT), 3), tw = Math.max(0, d.t - PT * 0.89), wob = Math.exp(-6.5 * tw) * Math.sin(16 * tw) * TUNE.popBounce;
      d.inner.position.y = -A * (1 - e) + (d.t > PT * 0.89 ? 0.08 * wob : 0);
      let wx = 1;
      if (d.fmt === 'h') { const out = (d.inner.position.y + DEV.h.lift + 0.02) / 0.3; wx = lerp(SLOT_FIT, 1, out <= 0 ? 0 : backOut(Math.min(1, out))); }
      d.inner.scale.set(wx * (1 - 0.035 * wob), 1 + 0.06 * wob, 1);
      if (d.t > TUNE.popTime + 1.2) { d.state = 'up'; d.inner.position.y = 0; d.inner.scale.set(1, 1, 1); }
    } else if (d.state === 'push') {
      // 被下面新弹出来的那块顶着往上走：底边始终贴着新屏幕的顶边（两块不重叠），一边走一边从上往下被网点擦掉
      const p = d.pusher, k = Math.min(1, d.t / TUNE.wipeTime);
      d.inner.position.y = Math.max(d.y0, p.inner.position.y + p.top * p.inner.scale.y - d.bottom + 0.004);
      d.U.wipe.value = Math.min(1, k * 1.08);
      if (k >= 1) { d.state = 'off'; d.g.visible = false; }
    }
    d.U.mix.value = damp(d.U.mix.value, d.filled ? 1 : 0, 6, dt);
    const sGone = d.U.mix.value;   // 视频出来，贴纸就收掉
    d.stickers.forEach(m => { const k = d.filled ? 1 - smooth(sGone * 1.4) : backOut((d.t - m.userData.delay) / 0.35); m.visible = k > 0.01 && d.state !== 'push'; m.scale.setScalar(Math.max(0.001, k * m.userData.size)); });
    const sy = d.inner.scale.y;
    d.U.y0.value = TILE_H + d.inner.position.y + d.bottom * sy; d.U.y1.value = TILE_H + d.inner.position.y + d.top * sy;
  }
}
const FEED_GAP = 1.6;
let feedSerial = 0, simTime = 0;
function pushFeed(item) {
  const ud = item.g.userData; item.g.userData = {};
  const obj = item.g.clone(true); item.g.userData = ud;
  obj.position.set(0, -feedSerial * FEED_GAP, 0); obj.scale.setScalar(1); obj.rotation.set(0, 0, 0);
  obj.traverse(o => { if (o.isMesh) { o.castShadow = false; o.receiveShadow = false; } });
  studio.scene.add(obj);
  studio.list.push({ obj, kind: item.kind, y: -feedSerial * FEED_GAP, likes: Math.floor(rand(800, 30000)) });
  feedSerial++;
  while (studio.list.length > 6) { const old = studio.list.shift(); studio.scene.remove(old.obj); }
  studio.cur = studio.list.length - 1; studio.shownAt = simTime; studio.flash = 0; studio.camY = studio.list[studio.cur].y;
}
function updateStudio(dt, time) {
  const ent = studio.list[studio.cur];
  if (!ent) return;
  studio.camY = damp(studio.camY, ent.y, 7, dt);
  studio.bg.lerp(new THREE.Color(KINDS[ent.kind].bg), 1 - Math.exp(-5 * dt));
  const age = time - studio.shownAt, h = studio.fmt === 'h';
  const yaw = 0.78 + Math.sin(age * 0.45) * 0.22, pitch = h ? 0.2 : 0.26;
  const d = h ? lerp(1.35, 1.1, smooth(age / 7)) : lerp(2.15, 1.6, smooth(age / 7));
  const tg = V3(0.02, studio.camY + 0.22, 0.02);
  studio.cam.position.set(tg.x + Math.sin(yaw) * Math.cos(pitch) * d, tg.y + Math.sin(pitch) * d, tg.z + Math.cos(yaw) * Math.cos(pitch) * d);
  studio.cam.lookAt(tg);
}
function drawOverlay(time) {
  const h = studio.fmt === 'h', tx = h ? ovH : ovV, g = tx.userData.ctx, W = tx.image.width, H = tx.image.height;
  const ent = studio.list[studio.cur];
  g.clearRect(0, 0, W, H);
  const age = time - studio.shownAt, dur = 9, prog = (age % dur) / dur;
  g.save(); g.shadowColor = 'rgba(0,0,0,.28)'; g.shadowBlur = 8;
  if (!h) {
    let gr = g.createLinearGradient(0, 0, 0, 170); gr.addColorStop(0, 'rgba(0,0,0,.22)'); gr.addColorStop(1, 'rgba(0,0,0,0)'); g.fillStyle = gr; g.fillRect(0, 0, W, 170);
    gr = g.createLinearGradient(0, H * 0.6, 0, H); gr.addColorStop(0, 'rgba(0,0,0,0)'); gr.addColorStop(1, 'rgba(0,0,0,.42)'); g.fillStyle = gr; g.fillRect(0, H * 0.6, W, H * 0.4);
    g.fillStyle = '#fff'; g.font = `600 22px ${SANS}`; g.textBaseline = 'middle'; g.textAlign = 'left'; g.fillText('9:41', 40, 38);
    g.strokeStyle = '#fff'; g.lineWidth = 2; rr(g, W - 84, 28, 40, 20, 5); g.stroke(); g.fillStyle = '#fff'; rr(g, W - 81, 31, 28, 14, 3); g.fill();
    g.font = `600 25px ${SANS}`; g.textAlign = 'center';
    g.fillStyle = 'rgba(255,255,255,.72)'; g.fillText(t('feed.follow'), W / 2 - 64, 96);
    g.fillStyle = '#fff'; g.fillText(t('feed.foryou'), W / 2 + 64, 96); g.fillRect(W / 2 + 64 - 18, 116, 36, 4);
    const rx = W - 58; let ry = H * 0.47;
    g.fillStyle = '#fff'; g.beginPath(); g.arc(rx, ry, 31, 0, 7); g.fill();
    g.fillStyle = '#1d1d1f'; g.font = `800 28px ${SANS}`; g.fillText('A', rx, ry + 1);
    ry += 104;
    g.fillStyle = ent && (age % dur) > 2.2 ? '#ff3b5c' : '#fff';
    g.beginPath(); g.moveTo(rx, ry + 16); g.bezierCurveTo(rx - 34, ry - 6, rx - 18, ry - 30, rx, ry - 12); g.bezierCurveTo(rx + 18, ry - 30, rx + 34, ry - 6, rx, ry + 16); g.fill();
    g.fillStyle = '#fff'; g.font = `600 19px ${SANS}`;
    const L = STR[LANG].likes;
    g.fillText(ent ? (LANG === 'zh' ? (ent.likes / 10000).toFixed(1) + '万' : (ent.likes / 1000).toFixed(1) + 'K') : L[0], rx, ry + 42);
    ry += 96; rr(g, rx - 24, ry - 20, 48, 36, 16); g.fill(); g.beginPath(); g.moveTo(rx - 8, ry + 14); g.lineTo(rx - 14, ry + 26); g.lineTo(rx + 4, ry + 14); g.fill();
    g.fillText(L[1], rx, ry + 44);
    ry += 96; g.beginPath(); g.moveTo(rx + 22, ry - 4); g.lineTo(rx, ry - 24); g.lineTo(rx, ry - 13); g.bezierCurveTo(rx - 22, ry - 12, rx - 26, ry + 6, rx - 22, ry + 18); g.bezierCurveTo(rx - 16, ry + 4, rx - 8, ry + 4, rx, ry + 4); g.lineTo(rx, ry + 16); g.closePath(); g.fill();
    g.fillText(L[2], rx, ry + 44);
    g.textAlign = 'left'; g.fillStyle = '#fff';
    g.font = `700 27px ${SANS}`; g.fillText('@admuse', 32, H - 168);
    g.font = `400 24px ${SANS}`; g.fillText(ent ? t('cap.' + ent.kind) : '', 32, H - 126);
    g.font = `600 22px ${SANS}`; g.fillText('#VideoAsCode  #' + (ent ? t('p.' + ent.kind) : ''), 32, H - 90);
    g.font = `400 20px ${SANS}`; g.fillText('♪ ' + t('feed.music'), 32, H - 52);
    g.shadowBlur = 0;
    g.fillStyle = 'rgba(255,255,255,.3)'; g.fillRect(0, H - 7, W, 7); g.fillStyle = '#fff'; g.fillRect(0, H - 7, W * prog, 7);
  } else {
    let gr = g.createLinearGradient(0, H * 0.7, 0, H); gr.addColorStop(0, 'rgba(0,0,0,0)'); gr.addColorStop(1, 'rgba(0,0,0,.45)'); g.fillStyle = gr; g.fillRect(0, H * 0.7, W, H * 0.3);
    gr = g.createLinearGradient(0, 0, 0, 90); gr.addColorStop(0, 'rgba(0,0,0,.25)'); gr.addColorStop(1, 'rgba(0,0,0,0)'); g.fillStyle = gr; g.fillRect(0, 0, W, 90);
    g.fillStyle = '#fff'; g.textBaseline = 'middle'; g.textAlign = 'left';
    g.font = `700 24px ${SANS}`; g.fillText(`Admuse · ${ent ? t('p.' + ent.kind) : ''} · 15s`, 28, 40);
    g.font = `400 20px ${SANS}`; g.fillText(ent ? t('cap.' + ent.kind) : '', 28, 70);
    g.shadowBlur = 0;
    g.fillStyle = 'rgba(255,255,255,.35)'; rr(g, 90, H - 40, W - 290, 6, 3); g.fill();
    g.fillStyle = '#ff5a1f'; rr(g, 90, H - 40, (W - 290) * prog, 6, 3); g.fill();
    g.fillStyle = '#fff'; g.beginPath(); g.arc(90 + (W - 290) * prog, H - 37, 9, 0, 7); g.fill();
    g.beginPath(); g.moveTo(34, H - 52); g.lineTo(34, H - 22); g.lineTo(60, H - 37); g.closePath(); g.fill();
    g.font = `500 19px ${MONO}`; g.textAlign = 'right'; g.fillText(`0:${String(Math.floor(prog * 15)).padStart(2, '0')} / 0:15`, W - 92, H - 37);
    g.strokeStyle = '#fff'; g.lineWidth = 2; rr(g, W - 78, H - 52, 54, 30, 6); g.stroke(); g.font = `700 15px ${SANS}`; g.textAlign = 'center'; g.fillText('4K', W - 51, H - 36);
  }
  g.restore();
  if (studio.flash > 0) { g.fillStyle = `rgba(255,255,255,${studio.flash * 0.85})`; g.fillRect(0, 0, W, H); }
  tx.needsUpdate = true;
}
function setFormat(fmt) {
  if (studio.fmt === fmt) return;
  studio.fmt = fmt;
  if (fmt === 'h') { studio.rt.setSize(960, 540); studio.cam.aspect = 16 / 9; }
  else { studio.rt.setSize(540, 960); studio.cam.aspect = 9 / 16; }
  studio.cam.updateProjectionMatrix();
}

// ───────────────────────── DOM：标签、气泡、提示 ─────────────────────────
const hero = ROOT, labelsEl = $('#labels'), tipEl = $('#tip'), toastEl = $('#toast');
const LABELS = [
  { key: 'st.in', n: '', at: V3(-0.72, 0.5, 2.85) },
  { key: 'st.gen', n: '1', at: V3(gen.position.x, 1.38, gen.position.z) },
  { key: 'st.code', n: '2', at: V3(ARM.base.x + Math.cos(AZ) * 0.42, 1.05, ARM.base.z - Math.sin(AZ) * 0.42) },
  { key: 'st.check', n: '3', at: V3(2.95, 1.25, -2.0) },
  { key: 'st.out', n: '', out: true },
].map(L => {
  const el = document.createElement('div'); el.className = 'lbl' + (L.out ? ' out' : '');
  el.innerHTML = (L.n ? `<b>${L.n}</b>` : L.out ? '<b>▶</b>' : '<b>·</b>') + '<span></span>';
  labelsEl.appendChild(el); return { ...L, el };
});
const bubbles = new Map();
let CW = 1, CH = 1;
const _p = V3();
function toScreen(v) { _p.copy(v).project(camera); return { x: (_p.x + 1) / 2 * CW, y: (1 - _p.y) / 2 * CH }; }
function anchorOf(owner) { if (owner instanceof Char) { const a = V3(); owner.eyes.getWorldPosition(a); return a.add(V3(0, 0.46, 0)); } return owner; }
function bubble(owner, text, cls = '', dur = 1.8) {
  let b = bubbles.get(owner);
  if (!b) { const el = document.createElement('div'); el.className = 'bubble hide'; hero.appendChild(el); b = { el, t: 0 }; bubbles.set(owner, b); }
  b.el.textContent = text; b.el.className = 'bubble ' + cls; b.t = dur;
  const p = toScreen(anchorOf(owner)); b.el.style.transform = `translate(${p.x}px,${p.y}px) translate(-50%,-100%) translateY(-10px)`;
}
let toastT = 0;
function toast(text) { toastEl.textContent = text; toastEl.classList.add('on'); toastT = 3.2; }
// 写代码的头顶的代码气泡：逐字出现，正在写的那行末尾有光标；机械臂加好的那行打勾
const codeBub = document.createElement('div'); codeBub.className = 'codebub'; hero.appendChild(codeBub);
function renderCodeBubble() {
  const lines = codeLinesShort(), it = code.it;
  let html = '';
  for (let i = 0; i < 3; i++) {
    const full = !it ? i < code.line : i < code.line, cur = it && i === code.line;
    let n = full ? Infinity : cur ? Math.floor(code.chars) : 0, out = '';
    for (const [txt, k] of lines[i]) { if (n <= 0) break; const part = txt.slice(0, n); n -= part.length; out += `<span class="${k}">${esc(part)}</span>`; }
    const ok = it && it.stage >= i + 2;
    html += `<div class="cl${cur ? ' now' : ''}${ok ? ' ok' : ''}"><i>${i + 1}</i><span>${out}${cur ? '<b class="caret"></b>' : ''}</span></div>`;
  }
  const key = html + LANG;
  if (key !== code.key) { code.key = key; codeBub.innerHTML = `<div class="hd"><span></span>shot.py</div>${html}`; }
}
function updateDom(dt) {
  for (const L of LABELS) {
    const at = L.out ? V3(OUT.x, TILE_H + devs[devCur].inner.position.y + devs[devCur].top + 0.22, OUT.z) : L.at;
    const p = toScreen(at);
    L.el.style.transform = `translate(${p.x}px,${p.y}px) translate(-50%,-100%)`;
    if (L.txt !== t(L.key)) { L.txt = t(L.key); L.el.lastChild.textContent = L.txt; }
    L.el.classList.toggle('flash', (L.flashT || 0) > 0); L.flashT = Math.max(0, (L.flashT || 0) - dt);
    L.el.style.opacity = drag ? 0.12 : 1;
    L.el.style.display = SHOW_LABELS ? '' : 'none';
  }
  for (const [owner, b] of bubbles) {
    b.t -= dt;
    if (b.t <= 0) { b.el.classList.add('hide'); continue; }
    const p = toScreen(anchorOf(owner));
    b.el.style.transform = `translate(${p.x}px,${p.y}px) translate(-50%,-100%) translateY(-10px)`;
  }
  if (toastT > 0) { toastT -= dt; if (toastT <= 0) toastEl.classList.remove('on'); }
  { const a = V3(); slacker.eyes.getWorldPosition(a); a.y -= 0.05; const p = toScreen(a);
    // 默认在它右边；右边放不下（窄屏）就挪到头顶上，尖角朝下
    const bw = codeBub.offsetWidth || 240, above = p.x + 34 + bw > CW - 10;
    codeBub.classList.toggle('above', above);
    const x = above ? clamp(p.x - bw * 0.5, 10, CW - bw - 10) : p.x + 34, y = above ? p.y - 46 : p.y;
    if (above) codeBub.style.setProperty('--tail', (p.x - x) + 'px');
    codeBub.style.transform = `translate(${x}px,${y}px) translateY(${above ? -100 : -30}%) scale(${0.92 + 0.08 * code.show})`; codeBub.style.opacity = code.show; }
}
function esc(s) { return s.replace(/[&<>"]/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' }[c])); }
function codeLinesFull(kind) {
  const K = KINDS[kind];
  return [
    [['product', 'v'], [' = ', 'p'], ['Product', 'f'], ['(', 'p'], [`"${kind}"`, 's'], [', price=', 'p'], [String(K.priceNum), 'n'], [')', 'p']],
    [['shot', 'v'], [' = ', 'p'], ['Shot', 'f'], ['(product).', 'p'], ['generate', 'f'], ['(', 'p'], ['"studio"', 's'], [')', 'p']],
    ...codeLinesShort(),
    [['check', 'f'], ['(shot)', 'p'], ['   # 62 rules', 'c']],
  ];
}
function codeCardHTML(item, grabbed) {
  const cls = { v: '', p: '', f: 'f', s: 's', n: 's', c: 'c' };
  const html = codeLinesFull(item.kind).map((ln, i) => {
    const done = i === 0 || item.stage >= i, now = !done && item.stage === i - 1;
    return `<span class="ln ${done ? 'done' : now ? 'now' : ''}">${ln.map(([tx, k]) => cls[k] ? `<span class="${cls[k]}">${esc(tx)}</span>` : esc(tx)).join('')}</span>`;
  }).join('');
  return `<div class="hd"><span>${t(grabbed ? 'code.grab' : 'code.hd')}</span><span>${t('stages')[item.stage]}</span></div><pre>${html}</pre>${grabbed ? `<div class="ft">${t('code.ft')}</div>` : ''}`;
}
let tipFor = null;
function showTip(html, x, y, key) {
  if (tipFor !== key) { tipEl.innerHTML = html; tipFor = key; }
  const r = hero.getBoundingClientRect(), w = tipEl.offsetWidth, h = tipEl.offsetHeight;
  let tx = x + 18, ty = y + 18;
  if (key.startsWith('grab')) { tx = x - w - 70; ty = y - h - 50; if (tx < 8) tx = x + 90; }
  if (tx + w > r.width - 12) tx = x - w - 18;
  if (ty + h > r.height - 12) ty = y - h - 18;
  tipEl.style.transform = `translate(${Math.max(8, tx)}px,${Math.max(8, ty)}px)`;
  tipEl.classList.add('on');
}
function hideTip() { tipEl.classList.remove('on'); tipFor = null; }

// ───────────────────────── 交互 ─────────────────────────
const clock = { last: performance.now(), elapsedTime: 0, getDelta() { const n = performance.now(), d = (n - this.last) / 1000; this.last = n; this.elapsedTime += d; return d; } };
const ray = new THREE.Raycaster();
const ptr = { ndc: new THREE.Vector2(), x: 0, y: 0, world: V3(), inScene: false, moved: -10 };
let lookW = 0, drag = null, hoverChar = null, hoverItem = null;
const lookPlane = new THREE.Plane(V3(0, 1, 0), -0.5);
let slot = { x: 0, y: 0, w: 1, h: 1 }, sceneBottom = 0;
function setPtr(e) {
  const r = canvas.getBoundingClientRect();
  ptr.x = e.clientX - r.left; ptr.y = e.clientY - r.top;
  ptr.ndc.set(ptr.x / r.width * 2 - 1, -(ptr.y / r.height) * 2 + 1);
  ray.setFromCamera(ptr.ndc, camera);
  ray.ray.intersectPlane(lookPlane, ptr.world);
  ptr.inScene = ptr.x > slot.x - 40 && ptr.y > slot.y - 40;
  ptr.moved = clock.elapsedTime;
}
function pick() {
  ray.setFromCamera(ptr.ndc, camera);
  const hits = ray.intersectObjects([...items.map(i => i.g), ...chars.map(c => c.root), ...hitboxes], true);
  // 商品优先：停在门下、拱门里的那件也能直接抓起来（站点的感应盒比它大，会先被射线碰到）
  for (const h of hits) { let o = h.object; while (o) { if (o.userData.item) return { item: o.userData.item }; o = o.parent; } }
  for (const h of hits) {
    let o = h.object;
    while (o) {
      if (o.userData.item) return { item: o.userData.item };
      if (o.userData.char) return { char: o.userData.char };
      if (o.userData.station) return { station: o.userData.station };
      o = o.parent;
    }
  }
  return null;
}
canvas.addEventListener('pointermove', e => {
  setPtr(e);
  if (drag) {
    const pl = new THREE.Plane(V3(0, 1, 0), -drag.y), p = V3();
    if (ray.ray.intersectPlane(pl, p)) drag.target.copy(p);
    hideTip();   // 拖着商品时不显示提示卡
    return;
  }
  const hit = pick();
  canvas.className = hit?.item ? 'grab' : hit?.char || hit?.station === 'out' ? 'point' : '';
  if (hit?.item) hideTip();   // 指着商品时也不显示提示卡（只有小人和站点有）
  else if (hit?.char) showTip(`<div style="max-width:240px">${t(hit.char.root.userData.tipKey)}</div>`, ptr.x, ptr.y, 'char' + hit.char.role);
  else if (hit?.station) showTip(`<div style="max-width:280px">${t('tip.' + hit.station)}</div>`, ptr.x, ptr.y, 'st' + hit.station);
  else hideTip();
  hoverItem = hit?.item || null;
  const c = hit?.char || null;
  if (c && c !== hoverChar) hoverReact(c);
  hoverChar = c;

});
canvas.addEventListener('pointerleave', () => { ptr.inScene = false; hideTip(); hoverChar = null; hoverItem = null; });
function hoverReact(c) {
  if (c.cool > 0 || c.state !== 'idle') return;
  c.cool = 3.5;
  if (c.role === 'slacker') c.say(t('b.busy'), 'light', 1.5);
  else c.say(t('b.hi'), 'light', 1.3);
}
canvas.addEventListener('pointerdown', e => {
  setPtr(e);
  const hit = pick();
  if (hit?.item && hit.item.state === 'belt') { startDrag(hit.item); canvas.setPointerCapture(e.pointerId); canvas.className = 'grabbing'; e.preventDefault(); }
  else if (hit?.char) { hit.char.cool = 0; hoverReact(hit.char); }
});
canvas.addEventListener('pointerup', e => { if (drag) endDrag(false); try { canvas.releasePointerCapture(e.pointerId); } catch (_) { } });
canvas.addEventListener('wheel', e => {
  setPtr(e);
  if (pick()?.station !== 'out' || !studio.list.length) return;
  e.preventDefault();
  if (studio.wheelLock > 0) return;
  studio.cur = clamp(studio.cur + (e.deltaY > 0 ? 1 : -1), 0, studio.list.length - 1);
  studio.shownAt = simTime; studio.wheelLock = 0.35;
}, { passive: false });
function startDrag(item) {
  item.state = 'drag';
  const p = item.g.position.clone();
  drag = { item, slot: p.clone(), target: p.clone().add(V3(0, 0.6, 0)), y: p.y + 0.6, tug: 0, char: null };
  const cands = [worker, inspector].filter(c => c.state === 'idle').sort((a, b) => a.pos.distanceTo(p) - b.pos.distanceTo(p));
  const c = cands[0];
  if (c) {
    drag.char = c;
    c.say(Math.random() < 0.5 ? t('b.hey') : t('b.hey2'), 'acc', 1.6);
    c._tgt = V3(p.x, p.y - HANG, p.z);
    const live = () => drag && drag.item === item;
    // 先沿地面快步走到商品底下，再一小跳抓住
    c.runTo(() => (live() ? item.g.position : null), () => {
      if (!live()) return c.goHome(0.1);
      c.leapTo(() => { if (live()) c._tgt.set(item.g.position.x, item.g.position.y - HANG, item.g.position.z); return c._tgt; }, 0.24, () => {
        if (live()) c.state = 'tug'; else c.goHome(0.15);
      }, 0.18);
    }, 0.3);
  }
}
function endDrag(forced) {
  if (!drag) return;
  const { item, char } = drag;
  item.state = 'return';
  item.ret = { from: item.g.position.clone(), to: drag.slot.clone(), t: 0 };
  if (char) {
    if (char.state === 'tug') { char.state = 'ride'; char.rideItem = item; char.say(forced ? t('b.got') : t('b.thanks'), forced ? 'ok' : 'light', 1.6); }
    else if (!forced) char.say(t('b.thanks'), 'light', 1.4);
  }
  drag = null; hideTip(); canvas.className = '';
}
// 商品随机上线，下一件一定和上一件不同；下面那排商品标签只显示“正在生成的是哪一件”
let lastKind = 'teapot', genKind = 'teapot', regenT = 0;
function nextKind() {
  const ks = Object.keys(KINDS).filter(k => k !== lastKind);
  return (lastKind = ks[Math.floor(Math.random() * ks.length)]);
}
function markChip(kind) {
  genKind = kind;
  ROOT.querySelectorAll('.chips button').forEach(b => b.setAttribute('aria-pressed', String(b.dataset.kind === kind)));
}

// ───────────────────────── 布局与取景 ─────────────────────────
let layoutMode = (params.get('layout') || ROOT.dataset.layout) === 'stack' ? 'stack' : 'split';
const framePts = [];
function collectFramePts() {
  framePts.length = 0;
  const add = o => {
    o.updateWorldMatrix(true, true);
    o.traverse(m => {
      if (!m.isMesh || !m.geometry) return;
      if (!m.geometry.boundingBox) m.geometry.computeBoundingBox();
      const b = m.geometry.boundingBox;
      for (let i = 0; i < 8; i++) framePts.push(V3(i & 1 ? b.max.x : b.min.x, i & 2 ? b.max.y : b.min.y, i & 4 ? b.max.z : b.min.z).applyMatrix4(m.matrixWorld));
    });
  };
  frameObjs.forEach(add);
  add(outFrame);
}
function fitCamera() {
  camera.updateMatrixWorld();
  const inv = camera.matrixWorldInverse, v = V3();
  let x0 = Infinity, x1 = -Infinity, y0 = Infinity, y1 = -Infinity;
  for (const p of framePts) { v.copy(p).applyMatrix4(inv); x0 = Math.min(x0, v.x); x1 = Math.max(x1, v.x); y0 = Math.min(y0, v.y); y1 = Math.max(y1, v.y); }
  const mob = !EMBED && CW < 640;   // 嵌入模式整条线都要看得见，不做首屏那种裁切
  const s = mob ? Math.min(slot.w * 1.25 / (x1 - x0), slot.h / (y1 - y0)) : Math.min(slot.w / (x1 - x0), slot.h / (y1 - y0));
  const cx = (x0 + x1) / 2 + (mob ? (x1 - x0) * 0.08 : 0), cy = (y0 + y1) / 2, rcx = slot.x + slot.w / 2, rcy = slot.y + slot.h / 2;
  camera.left = cx - rcx / s; camera.right = camera.left + CW / s;
  camera.top = cy + rcy / s; camera.bottom = camera.top - CH / s;
  camera.updateProjectionMatrix();
  sceneBottom = rcy + (y1 - y0) * s / 2;
  sceneBox = { l: rcx - (x1 - x0) * s / 2 - (mob ? (x1 - x0) * 0.08 * s : 0), t: rcy - (y1 - y0) * s / 2, w: (x1 - x0) * s, h: (y1 - y0) * s, aspect: (x1 - x0) / (y1 - y0) };
}
let sceneBox = { l: 0, t: 0, w: 1, h: 1, aspect: 1.45 };
function sizeTo(W, H) {
  const dpr = dprNow();
  renderer.setPixelRatio(dpr); renderer.setSize(W, H, false);
  composer.setPixelRatio(dpr); composer.setSize(W, H);
  HT.htCell.value = TUNE.dotCell * dpr; MOTE.uPx.value = dpr; ifxPts.material.uniforms.uPx.value = dpr;
  finishPass.uniforms.uDpr.value = dpr; finishPass.uniforms.uPx.value.set(1 / (W * dpr), 1 / (H * dpr));
}
function placePool(W, H) {
  // 光池跟着场景走：中心在场景偏下，椭圆比场景略大；把地面点投到屏幕用的就是这台相机
  TOON.uPool.value.set((slot.x + slot.w * 0.5) / W, (slot.y + slot.h * 0.58) / H, slot.w * 0.62 / W, slot.h * 0.6 / H);
  camera.updateMatrixWorld();
  TOON.uPoolVP.value.multiplyMatrices(camera.projectionMatrix, camera.matrixWorldInverse);
}
function layout() {
  if (EMBED) {   // 嵌入：宽高由根元素决定，整条线居中铺满，四周留一点边
  const W = Math.max(1, ROOT.clientWidth), H = Math.max(1, ROOT.clientHeight);
  CW = W; CH = H;
  sizeTo(W, H);
  slot = { x: W * 0.025, y: H * 0.03, w: W * 0.95, h: H * 0.94 }; fitCamera();
  placePool(W, H);
  return;
  }
  const W = window.innerWidth, stacked = layoutMode === 'stack' || W < 860;
  ROOT.classList.toggle('is-stacked', stacked);
  const copy = $('#copy');
  if (stacked) copy.style.cssText = '';
  // 首屏至少铺满一屏。上下布局像AdMuse：文案在上，场景在下面压着渐变，场景给足高度（宽屏约 600px），首屏放不下就往下延伸
  const copyTop = 92, H = stacked ? Math.max(window.innerHeight, copyTop + copy.offsetHeight + clamp(W * 0.42, 380, 600) + 70) : Math.max(window.innerHeight, 680);
  hero.style.height = H + 'px';
  CW = W; CH = H;
  sizeTo(W, H);
  if (stacked) { const top = copyTop + copy.offsetHeight + 14; slot = { x: W * 0.04, y: top, w: W * 0.92, h: H - top - 70 }; fitCamera(); }
  else {
    // 左右布局：线放右边，标题在左边、差不多垂直居中（略偏上）；线的左上角是空的，标题可以伸进场景框一点，整组在屏幕里居中。
    // 比例跟着屏宽走：大屏（≥1600）文案栏宽、线占可用高度的 82%；小屏（≤1100）文案栏收窄、标题小一号、边距小，线占到 92%，看得更清楚
    const k = smooth((W - 1100) / 500);
    const top = 112, bot = 48, side = lerp(clamp(W * 0.025, 20, 40), clamp(W * 0.05, 24, 96), k), OV = lerp(0.2, 0.12, k);
    fitCamera();   // 先量一次场景框的宽高比
    const cw = lerp(clamp(W * 0.33, 320, 460), clamp(W * 0.42, 340, 600), k);
    let hs = (H - top - bot) * lerp(0.92, 0.82, k), ws = hs * sceneBox.aspect;
    const avail = W - 2 * side - cw;
    if (ws * (1 - OV) > avail) { ws = avail / (1 - OV); hs = ws / sceneBox.aspect; }
    const gw = cw + ws * (1 - OV), gx = (W - gw) / 2;
    slot = { x: gx + gw - ws, y: top + (H - top - bot - hs) * 0.55, w: ws, h: hs };
    fitCamera();
    // 标题字号：按屏幕高度定，但一行的宽度不超过文案栏再加上能伸进场景空地的那一截
    const fs = clamp(Math.min(H * 0.076, (cw + ws * OV * 0.9) / 10.8), 36, 92);
    copy.classList.toggle('compact', cw < 560);   // 栏窄时命令行和按钮收紧，尽量一行
    copy.style.cssText = `left:${gx}px;top:0px;width:${cw}px;transform:none;--h1:${fs}px`;
    const hc = copy.offsetHeight;
    copy.style.top = Math.max(100, H * lerp(0.44, 0.47, k) - hc / 2) + 'px';
  }
  placePool(W, H);
  const ui = $('#sceneUi'); if (!ui) return;   // 流水线下面的商品标签和说明已经去掉
  if (stacked) { ui.style.left = (slot.x + slot.w / 2) + 'px'; ui.style.top = Math.min(H - 84, sceneBottom + 22) + 'px'; }
  else { ui.style.left = (sceneBox.l + sceneBox.w * 0.52) + 'px'; ui.style.top = Math.min(H - 76, sceneBox.t + sceneBox.h + 6) + 'px'; }   // 线的正下方
}

// ───────────────────────── 控件 ─────────────────────────
function applyLang() {
  // 文案、命令行和复制按钮由官网的 React 组件负责；这里只换场景里的字（商品、标签、代码气泡）
  items.forEach(i => i.refreshLang()); code.key = ''; layout();
}
let paused = false;
// 场景读数（帧率等），不再挂可视化参数面板
const PANE = { theme: THEME, layout: layoutMode, labels: SHOW_LABELS, paused: false, dots: DOTS, fps: '—' };
function setDots(on) {
  DOTS = on; HT.htAmt.value = on ? 1 : 0;
}
function setLook() {   // v1 只有彩色一档（卡通渲染），没有白模
  if (WIREFRAME) { startTile.material = endTile.material = WIRE_LINE; }   // 线框版：起终点砖保持线框材质
  else { startTile.material = M.startCol; endTile.material = M.endCol; }
  finish.visible = true;
  archGlass.visible = true; archClay.visible = false;
  world.traverse(o => { const k = o.userData.look; if (k && o.isMesh && M[k]) o.material = M[k]; });
}
function syncDemoPill() {}   // 旧的原型控制条已换成参数面板

// ───────────────────────── 模拟：走走停停，前一件走到一半下一件就上线 ─────────────────────────
const VMAX = () => TUNE.beltSpeed;
const STOPS = [
  { s: S_GEN, dwell: 1.1, act: 'gen' },
  { s: S_CODE, dwell: 3.4, act: 'code' },   // 最多停这么久；三样加完就提前走（见 placeElement）
  { s: S_CHECK, dwell: 1.5, act: 'check' },
];
let beltT = 0, beltRun = 1, nextSpawn = 0.2, gateFlash = 0, lastSpawned = null;
const SPAWN_AT = LEN * 0.5;   // 上一件走过一半，下一件升起
const GAP = 0.95;             // 两件之间最少隔这么远，前面停着，后面的就排队
const fx = { code: 0, scan: 0 };
const _v = V3();
function spawn(kind = nextKind()) {
  const it = new Item(kind); it.s = 0; it.t = -0.32; pathAt(0, _v); it.g.position.set(_v.x, _v.y + it.yOff, _v.z);   // 先等光圈打开
  lastSpawned = it; return it;
}
const atStop = k => items.find(i => i.state === 'belt' && i.stop === k && i.wait > 0) || null;
const headingTo = k => items.find(i => (i.state === 'belt' || i.state === 'rise') && i.stop === k) || null;
function arrive(it, st) {
  if (st.act === 'gen') { it.startGen(); markChip(it.kind); worker.busy = 1.4; if (Math.random() < 0.3) worker.say(t('b.go'), 'light', 1); }
  if (st.act === 'check') { /* 灯在 dwell 中途亮 */ }
}
function during(it, st, t0, t1) {
  const at = x => t0 < x && t1 >= x;
  if (st.act === 'gen') { worker.busy = Math.max(worker.busy, 1); }
  if (st.act === 'check' && at(0.95)) { it.stage = 5; gateFlash = 1; inspector.nod = 1; if (Math.random() < 0.35) inspector.say(t('b.ok'), 'ok', 1); }
}
function step(dt, time) {
  const holding = !!drag || items.some(i => i.state === 'return');
  beltRun = damp(beltRun, holding || INTRO.t < INTRO.sim ? 0 : 1, holding ? 9 : 3, dt);
  const rdt = dt * beltRun;
  // 传送带一节一节往前：每 0.75 秒挪一节，挪的时候先快后慢；拖着东西时带子停
  beltT += rdt; { const ph = beltT / TUNE.slatPeriod; BELT.uBeltOff.value = (Math.floor(ph) + smooth(clamp((ph % 1) / 0.45, 0, 1))) * SLAT; }
  const lastAlive = lastSpawned && items.includes(lastSpawned) && lastSpawned.state !== 'enter';
  if (!holding && INTRO.t >= INTRO.sim && (!lastAlive || (lastSpawned.state === 'belt' && lastSpawned.s >= SPAWN_AT))) { nextSpawn -= dt; if (nextSpawn <= 0) { spawn(); nextSpawn = 0.3; } }
  // 线上的件按位置排好，每件只能跟到前一件后面 GAP 远的地方
  const line = items.filter(i => i.state !== 'enter').sort((a, b) => b.s - a.s);
  for (const it of [...items]) {
    if (it.state === 'rise') {
      it.t += dt; const k = clamp(it.t / 0.7, 0, 1);
      it.yOff = lerp(-0.6, 0, backOut(k));
      if (it.t > 1.0) { it.state = 'belt'; it.yOff = 0; it.dep = 0; }
      pathAt(it.s, _v); it.g.position.set(_v.x, _v.y + it.yOff, _v.z);
    } else if (it.state === 'belt') {
      const st = STOPS[it.stop];
      if (it.wait > 0) {
        const t0 = it.waitT; it.waitT += rdt; it.wait -= rdt;
        during(it, st, t0, it.waitT);
        if (it.wait <= 0) { it.stop++; it.dep = 0; }
      } else {
        const next = st ? st.s : LEN;
        const ahead = line[line.indexOf(it) - 1];
        const goal = ahead ? Math.min(next, ahead.s - GAP) : next;
        const d = goal - it.s;
        if (goal < next && d < 0.02) it.dep = 0; // 排队等前面那件
        it.dep += rdt;
        const v = VMAX() * clamp(0.16 + d / 0.45, 0, 1) * clamp(0.2 + it.dep * 2.2, 0, 1);
        it.s = Math.max(it.s, Math.min(goal, it.s + v * rdt));
        if (!it.fin && it.s >= S_FINISH) { it.fin = true; outputNext(KINDS[it.kind].fmt); }   // 过终点线：换屏幕
        if (goal === next && next - it.s < 0.003) {
          it.s = next;
          if (st) { it.wait = st.dwell; it.waitT = 0; arrive(it, st); }
          else { it.state = 'enter'; it.enter = { from: it.g.position.clone(), t: -0.15 }; }
        }
      }
      pathAt(it.s, _v);
      it.lift = damp(it.lift, hoverItem === it ? 0.06 : 0, 14, dt);
      it.g.position.set(_v.x, _v.y + it.lift, _v.z);
    } else if (it.state === 'drag') {
      const d = drag;
      let pull = 0;
      if (d.char && d.char.state === 'tug') {
        d.tug += dt;
        pull = clamp(0.1 + d.tug * 0.17, 0, 0.62) + Math.sin(time * 15) * 0.03;
        if (d.tug > 2.4) { endDrag(true); continue; }
      }
      _v.copy(d.target).lerp(d.slot, pull); _v.y = Math.max(_v.y, d.slot.y + 0.15);
      const py = it.g.position.y, hang = d.char && d.char.state === 'tug';
      it.g.position.lerp(_v, 1 - Math.exp(-16 * dt));
      // 不穿过装置；有小人吊着时，连小人一起算
      resolveBody(it.g.position, hang ? 0.48 : 0.32, hang ? HANG + 0.02 : 0, 0.6, py);
      it.g.rotation.z = Math.sin(time * 13) * (d.char?.state === 'tug' ? 0.12 : 0.04);
    } else if (it.state === 'return') {
      const r = it.ret; r.t = Math.min(1, r.t + dt / 0.55);
      const py = it.g.position.y;
      it.g.position.lerpVectors(r.from, r.to, smooth(r.t)); it.g.position.y += Math.sin(Math.PI * r.t) * 0.45;
      if (r.t < 1) resolveBody(it.g.position, 0.32, 0, 0.6, py);
      if (r.t > 0.5) for (const c of chars) if (c.state === 'ride' && c.rideItem === it) { c.rideItem = null; c.goHome(0); }
      it.g.rotation.z = damp(it.g.rotation.z, 0, 10, dt);
      if (r.t >= 1) {
        it.state = 'belt'; it.g.rotation.z = 0; it.g.position.copy(r.to); it.dep = 0;
        for (const c of chars) if (c.state === 'ride' && c.rideItem === it) { c.rideItem = null; c.goHome(0.25); }
      }
    } else if (it.state === 'enter') {
      // 等新屏幕冒出来一点再飞（e.t 从负数开始），飞进屏幕中间、越飞越小；到了就换成视频
      const e = it.enter; e.t = Math.min(1, e.t + dt / 0.6); const k = clamp(e.t, 0, 1);
      const to = screenCenter();
      it.g.position.lerpVectors(e.from, to, smooth(k)); it.g.position.y += Math.sin(Math.PI * k) * 0.35;
      it.g.scale.setScalar(ITEM_S * Math.max(0.001, 1 - Math.pow(k, 1.6) * 0.95));
      if (e.t >= 1) { setFormat(KINDS[it.kind].fmt); pushFeed(it); devFill(); it.dispose(); }
    }
    it.animate(dt);
  }
  // 站点
  const genIt = atStop(0), codeIt = atStop(1), chkIt = atStop(2);
  const genOn = genIt || FORCE_GLOW || TUNE.forceGlow || items.some(i => (i.state === 'belt' || i.state === 'rise') && Math.abs(i.s - S_ARCH) < 0.4) ? 1 : 0;   // 穿过拱门时、停在门前生成时都亮
  const pulse = regenT > 0 ? 0.5 + 0.5 * Math.sin(time * 14) : 0;
  regenT = Math.max(0, regenT - dt);
  // 商品停在拱门下：整道玻璃拱发光（颜色跟着这件商品），里面的颗粒变大变亮、偏白
  const acc = KINDS[(headingTo(0) || genIt)?.kind || genKind].accent;
  M.glass.emissive.set(acc);
  M.glass.userData.v = damp(M.glass.userData.v || 0, genOn, genOn ? 7 : 2.2, dt);
  // 平时整道拱也带一点自己的光；商品经过时整道拱亮起来、颗粒更大更亮，地上被照亮一片
  M.glass.emissiveIntensity = (0.035 + M.glass.userData.v * 0.26 + pulse * 0.08) * TUNE.archGlow;
  MOTE.uGlow.value = M.glass.userData.v + pulse * 0.4;
  archPool.material.color.set(acc); archPool.material.opacity = 0.08 + M.glass.userData.v * 0.42;
  MOTE.uTime.value = time; MOTE.uBright.value = TUNE.moteBright;
  MOTE.uColB.value.set(acc).lerp(MOTE_B, 1 - M.glass.userData.v);
  gateFlash = Math.max(0, gateFlash - dt * 0.9);
  // ② 写代码：逐字敲，写完一行机械臂去加一样东西
  updateCode(dt);
  updateArm(dt, time);
  // ③ 警灯：检查时琥珀色旋转，过了变绿，离开后再转一会儿
  const chkOn = !!chkIt;
  if (chkOn) beacon.hold = 0.9;
  beacon.hold -= dt;
  const bOn = chkOn || beacon.hold > 0;
  beacon.on = damp(beacon.on, bOn ? 1 : 0, bOn ? 10 : 4, dt);
  beacon.spin = damp(beacon.spin, bOn ? 9 : 0.6, 3, dt);
  beacon.rot.rotation.y += beacon.spin * dt;
  if (chkOn) beacon.col.lerp(chkIt.stage >= 5 ? GREEN : AMBER, 1 - Math.exp(-14 * dt));
  else if (!bOn) beacon.col.lerp(AMBER, 1 - Math.exp(-3 * dt));
  // 灯罩从里往外透：玻璃本身微微发光，灯芯很亮（交给辉光），两束短光扫一圈，点光只照到旁边
  // 亮度压住：灯芯只比辉光门槛高一点点，光晕就只在灯罩周围一小圈，转着的反光碗看得清
  beamMat.color.copy(beacon.col); beamMat.opacity = beacon.on * TUNE.beamOpacity;
  domeMat.emissive.copy(beacon.col); domeMat.emissiveIntensity = (0.08 + beacon.on * 1.25) * TUNE.beaconBright;   // 灯罩整个透着光（比 v1 弱）
  bulbMat.color.copy(beacon.col).multiplyScalar(1 + beacon.on * 3.2 * TUNE.beaconBright);
  reflMat.emissive.copy(beacon.col); reflMat.emissiveIntensity = beacon.on * 0.9;
  updateDevices(dt, time);
  updateIris(dt);
  studio.flash = Math.max(0, studio.flash - dt * 2.2);
  studio.wheelLock = Math.max(0, studio.wheelLock - dt);
  lookW = damp(lookW, ptr.inScene && clock.elapsedTime - ptr.moved < 1.8 ? 1 : 0, 3, dt);
  for (const c of chars) c.update(dt, time);
  updateSparks(dt);
  renderCodeBubble();
}
function warmStart() {
  // 屏幕里先放一条，线上已经有一件在走
  const done = new Item('teapot'); done.setStageInstant(5); pushFeed(done); done.dispose();
  if (INTRO.skip) devShow('v'); else INTRO.devPending = true;   // 出场时屏幕最后从口子里弹出来
  studio.flash = 0;
  const place = (it, s, stop, stage) => { it.state = 'belt'; it.yOff = 0; it.s = s; it.stop = stop; if (stage) it.setStageInstant(stage); pathAt(s, _v); it.g.position.copy(_v); };
  const a = spawn(); place(a, S_CODE - 0.75, 1, 1); markChip(a.kind);
  place(spawn(), S_GEN - 1.0, 0, 0);
}

// ───────────────────────── 主循环 ─────────────────────────

let fpsAcc = 0, fpsN = 0, ovFrame = 0, visible = !EMBED, frameNo = 0;   // 嵌入时等观察器说看得见再开始跑（出场动画要让人看到）
/* 帧率守门：连续 2 秒低于 50 帧就降一档分辨率；连续 6 秒满帧再试着升一档。
   升上去又掉下来，就停在低的那档不再试。最低档还不够，就关掉辉光 */
const gov = { slow: 0, good: 0, locked: false, lastUp: -1 };
function governor(fps) {
  if (!GOVERN || clock.elapsedTime < 2.5) return;
  if (fps < 50) { gov.slow++; gov.good = 0; } else if (fps >= 57) { gov.good++; gov.slow = 0; } else { gov.slow = 0; gov.good = 0; }
  if (gov.slow >= 2) {
    gov.slow = 0;
    if (gov.lastUp >= 0 && clock.elapsedTime - gov.lastUp < 10) gov.locked = true;
    if (dprTier < DPR_TIERS.length - 1) { dprTier++; layout(); }
    else bloom.enabled = false;
  } else if (gov.good >= 6 && !gov.locked && dprTier > 0 && DPR_TIERS[dprTier - 1] <= dprCap() + 0.01) {
    gov.good = 0; dprTier--; gov.lastUp = clock.elapsedTime; layout();
  }
}
new IntersectionObserver(es => { visible = es[0].isIntersecting; }, { threshold: EMBED ? 0.2 : 0 }).observe(hero);
function sampleBg() {
  try {
    const c = document.createElement('canvas'); c.width = c.height = 1; const g = c.getContext('2d');
    g.drawImage(renderer.domElement, renderer.domElement.width * 0.06, renderer.domElement.height * 0.95, 1, 1, 0, 0, 1, 1);
    const [r, gg, b] = g.getImageData(0, 0, 1, 1).data; if (r + gg + b > 300) ROOT.style.setProperty('--bg', `rgb(${r},${gg},${b})`);
  } catch (_) { }
}
// ───────────────────────── 出场 ─────────────────────────
// 文字和按钮的出场在 CSS 里（.intro）。场景：0.35 秒起部件沿着线依次从地下冒出来（网点长出来），传送带从起点长到终点；
// 三个小人从画面外三个方向走进来、网点淡入；最后成片屏从口子里弹出来。出场时流水线先不动，2.8 秒后开始跑
// introspeed 只给慢机器截图用（把出场放慢）
const INTRO = { t: 0, sim: 2.8, end: 4.2, speed: +(params.get('introspeed') || 1), skip: params.get('intro') === '0' || !!window.matchMedia?.('(prefers-reduced-motion: reduce)').matches, devPending: false };
if (INTRO.skip) { INTRO.t = 99; INTRO_U.uIntroT.value = 99; ROOT.classList.remove('intro'); }
const revAt = (x, z) => { const t = clamp((x * 2.5 + (z - 2.55) * -6.43) / (2.5 * 2.5 + 6.43 * 6.43), 0, 1); return clamp((INTRO.t - (0.35 + t * 1.5)) / 0.75, 0, 1); };
const INTRO_BASIC = [[IRIS.glow, 0, 2.55], [beacon.bulb, 2, -2], ...beacon.beams.map(b => [b, 2, -2]), [arm.tip, ARM.base.x, ARM.base.z], [archPool, gen.position.x, gen.position.z], [archMotes, gen.position.x, gen.position.z]];
const CHAR_IN = [[worker, V3(-3.2, 0, 1.7), 1.0], [inspector, V3(6.4, 0, -3.0), 1.25], [slacker, V3(6.0, 0, 2.6), 1.45]];
function setupIntro() {
  // 每个小人的材质各复制一份，好单独控制它的网点淡入
  for (const [c, from, at] of CHAR_IN) {
    c.rv = new THREE.Vector3(2, INTRO.skip ? 1 : 0, 0); c.intro = { from, at, started: INTRO.skip }; c.basics = []; c.meshes = [];
    const cache = new Map();
    c.root.traverse(o => {
      if (!o.isMesh && !o.isLineSegments) return;
      if (o.material.isMeshStandardMaterial) {
        let m = cache.get(o.material);
        if (!m) { m = o.material.clone(); m.userData = { ...o.material.userData, rv: c.rv }; cache.set(o.material, m); }
        o.material = m; c.meshes.push([o, o.castShadow]); if (!INTRO.skip) o.castShadow = false;
      } else { c.basics.push(o); if (!INTRO.skip) o.visible = false; }
    });
    if (!INTRO.skip) { c.pos.copy(from); c.yaw = Math.atan2(c.home.x - from.x, c.home.z - from.z); }
  }
}
function updateIntro(rawDt) {
  if (INTRO.t > INTRO.end + 1) return;
  INTRO.t += Math.min(rawDt, 0.5) * INTRO.speed;
  INTRO_U.uIntroT.value = INTRO.t;
  for (const [o, x, z] of INTRO_BASIC) o.visible = revAt(x, z) > 0.4;
  for (const [c] of CHAR_IN) {
    const I = c.intro;
    if (!I.started && INTRO.t >= I.at) { I.started = true; c.runTo(() => c.home, () => { c.state = 'idle'; }, 0.06, 1.8); }
    const k = clamp((INTRO.t - I.at) / 0.9, 0, 1); c.rv.y = k;
    c.basics.forEach(o => (o.visible = k > 0.5));
    if (k > 0.6 && !I.shadow) { I.shadow = true; c.meshes.forEach(([o, cs]) => (o.castShadow = cs)); }
  }
  if (INTRO.devPending && INTRO.t >= 1.9) {
    INTRO.devPending = false;
    const d = devs[devCur]; shapeDevice(d, 'v');
    d.g.visible = true; d.state = 'pop'; d.t = 0; d.filled = true; d.U.mix.value = 1; d.U.wipe.value = 0; d.inner.position.y = -(d.top + 0.1);
  }
}
function replayIntro() {
  INTRO.skip = false; INTRO.t = 0; INTRO_U.uIntroT.value = 0; INTRO.devPending = true;
  ROOT.classList.remove('intro'); void ROOT.offsetWidth; ROOT.classList.add('intro');
  for (const [c, from] of CHAR_IN) {
    Object.assign(c.intro, { started: false, shadow: false }); c.rv.y = 0; c.R = c.L = null; c.state = 'idle';
    c.pos.copy(from); c.yaw = Math.atan2(c.home.x - from.x, c.home.z - from.z);
    c.meshes.forEach(([o]) => (o.castShadow = false)); c.basics.forEach(o => (o.visible = false));
  }
  for (const d of devs) { d.state = 'off'; d.g.visible = false; }
}
// 鼠标在首屏里：记下它在屏幕上的位置（-1..1）；出了首屏就慢慢回到默认
const REDUCED = window.matchMedia?.('(prefers-reduced-motion: reduce)').matches;
window.addEventListener('pointermove', e => {
  if (REDUCED || !TUNE.follow) { SUN.tx = SUN.ty = 0; return; }
  const r = hero.getBoundingClientRect(), inside = e.clientY >= r.top && e.clientY <= r.bottom;
  SUN.tx = inside ? clamp((e.clientX - r.left) / r.width * 2 - 1, -1, 1) : 0;
  SUN.ty = inside ? clamp((e.clientY - r.top) / r.height * 2 - 1, -1, 1) : 0;
}, { passive: true });
document.addEventListener('pointerleave', () => { SUN.tx = SUN.ty = 0; });
function frame() {
  requestAnimationFrame(frame);
  const rawDt = clock.getDelta();
  if (!visible) return;
  { const k = 1 - Math.exp(-2.4 * Math.min(rawDt, 0.1)); SUN.x += (SUN.tx - SUN.x) * k; SUN.y += (SUN.ty - SUN.y) * k; placeSun(); }
  updateIntro(rawDt);
  const dt = paused ? 0 : Math.min(rawDt, MAX_DT);
  simTime += dt;
  step(dt, simTime);
  updateStudio(dt, simTime);
  if ((ovFrame++ & 1) === 0) drawOverlay(simTime);
  // 成片屏里的小画面隔一帧画一次，慢推镜头看不出来
  if ((frameNo & 1) === 0) { TOON.uPoolAmt.value = 0; renderer.setRenderTarget(studio.rt); renderer.render(studio.scene, studio.cam); renderer.setRenderTarget(null); TOON.uPoolAmt.value = 1; }
  updateBlobs();
  composer.render();
  updateDom(rawDt);
  ++frameNo;
  fpsAcc += rawDt; fpsN++;
  if (fpsAcc > 1) {
    const fps = fpsN / fpsAcc;
    governor(fps);
    PANE.fps = Math.round(fps) + ' fps · ' + dprNow().toFixed(2).replace(/0$/, '') + 'x';
    fpsAcc = 0; fpsN = 0;
  }
}

collectFramePts();
buildColliders();
buildNav();
warmStart();
syncDemoPill();
setLook(LOOK);
setupIntro();
setDots(DOTS);
bakeGroundAO();
applyLang();
window.addEventListener('resize', layout);
if (EMBED && window.ResizeObserver) new ResizeObserver(() => { if (ROOT.clientWidth) layout(); }).observe(ROOT);   // 容器变宽变窄（不只是窗口）也要重新取景
document.fonts?.ready.then(() => layout());
frame();
window.__demo = { items, chars, atStop, COLL, topAt, distToPath, get drag() { return drag; }, camera, devs, studio, beacon, arm, code, outputNext, devFill, IRIS, introT: () => INTRO.t, tune: TUNE };   // 后几个是调试用的
mounted = { setLang(l) { const n = l === 'en' ? 'en' : 'zh'; if (n !== LANG) { LANG = n; applyLang(); } } };
return mounted;
}
