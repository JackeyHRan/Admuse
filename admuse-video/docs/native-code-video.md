# 原生代码视频

VK 可以直接把一个 HTML 页面逐帧渲染成成片。画面、镜头、字幕全由页面代码决定，不写画布。公共特效库是画布专用的动画组件，原生页面里用不了，视觉部分要在页面里自己写。

## 起手样例

先以当前分发包实际包含的模板为准。源码检出可直接使用 `native-code`。`<job-dir>` 优先直接使用会话已绑定目录，不额外建单或查询；未绑定时取 `vk new` 返回画布文件的所在目录，查其他任务才用 `vk lookup job`。原样使用，不改真实目录名。

| 样例 | 适合 | 内容 |
|---|---|---|
| `vk template native-code --output "<job-dir>"` | DOM/CSS/SVG/Canvas2D 动态图形，或把生成的视频当网页组件摆放 | `index.html`、`anim.js`、`media.js` |
| `vk template native-three --output "<job-dir>"`（仅含该模板的分发包） | 3D、体素、粒子、自写 GLSL 着色器、后期辉光 | `index.html`、`anim.js`、`vendor/three/`（Three.js r170 + addons） |

```bash
vk template native-code --output "<job-dir>"
vk beats <BGM编号> --duration 60 --js "<job-dir>/assets/beats.js"   # 有配乐卡点时
vk preview "<job-dir>/index.html" --sheet 12 -o "<job-dir>/sheet.png"
vk render submit "<job-dir>/index.html"
```

若 `native-three` 返回「模板不在当前包内」，从 `native-code` 起步并随工单提供自己的 3D 依赖，或换用已包含 `native-three` 的分发包。

模板写入空目录。渲染默认前台；指定 `--background` 时，用 `vk render wait "<job-dir>/index.html" 600` 等待成片。

也可用 `vk lookup sample --json` 找现有广告页面。根据返回的 `code` 定位样本目录，在本单复用页面、脚本与素材路径。[首次启动](first-start.md#安装并检索广告样本)有商品图的复用示例。

## 页面契约

```js
window.DEMO = {width:1280, height:720, fps:30, duration:6};
window.__ready = false;
window.renderAt = async t => {
  // t 单位秒；同一个 t 必须得到同一画面，不依赖上一帧。
};
(async () => {
  await document.fonts.ready;     // 准备字体、图片、媒体
  await renderAt(0);
  window.__ready = true;
})().catch(error => {window.__error = String(error)});
```

- 宽高为正偶数，fps 为正整数，duration 是正秒数，向上取整到完整帧；帧从 0 开始，不渲染 duration 端点。
- 素材用本单相对路径，页面文件位置保持不变；不要引用外部 CDN。
- 导出时多个 Chrome 交错渲染各帧（默认按容器核数与内存自动，上限 6；`--workers N` 只能调低，超出预算会被夹紧），所以每一帧只能由 `t` 算出来：
  - 不用墙钟、`requestAnimationFrame`、自动播放，不在 `renderAt` 里累加状态；粒子、物理这类模拟按 `t` 从头算。
  - CSS/Web Animations 在每帧调用 `renderAt` 前已按秒定位并暂停。
  - `Math.random()` 由渲染器固定种子：初始化时随机生成的粒子、星空在所有 Chrome 里一样；每帧 `renderAt` 前按帧号重新播种，帧内的随机抖动也可复现。`vk preview` 与成片一致。
  - 渲染开工前会自检：先画第 0 帧，跳到中间某帧再回来重画第 0 帧，两次画面不一致就直接停下，并说明怎么改。
- JS 报错、着色器编译失败、`window.__error` 和就绪超时都会直接报出根因。

## 时间轴工具 anim.js

`native-code` 自带 `anim.js`（`<script src="anim.js">`，模块脚本里同样用 `window.VKAnim`）。所有函数都是 `t` 的纯函数，可在任何一帧单独调用：

| 函数 | 用途 |
|---|---|
| `seg(t, a, b)` | `t` 在 `[a, b]` 内的进度 0..1，之前 0、之后 1；配合缓动做每个动作 |
| `ease.inOut / in / out / smooth / outBack / outElastic / outBounce` | 缓动曲线，输入输出都是 0..1 |
| `keys([[0, v0], [2, v1, 'outBack'], …])` | 关键帧插值，值可以是数字或数组（位置、颜色）；第三项是进入该帧的缓动 |
| `keys(list, {smooth: true})` | 数组值走平滑曲线穿过各关键帧，适合一镜到底的相机路径，经过关键帧时不急停 |
| `beat(t, beats).pulse` | 节拍脉冲：拍点上为 1，随后衰减；`.index` 是第几拍。`beats` 用 `vk beats` 的结果 |
| `level(t, VK_BEATS)` | 当前帧的音乐电平 0..1，画波形、做呼吸缩放 |
| `type(text, t, start, cps)` | 打字机效果，返回此刻已打出的文字（中文按字计） |
| `rand(n)` | 按编号取稳定的伪随机数，不受调用顺序影响 |
| `clamp / lerp / mix` | 基础数学；`mix` 支持数组 |

```js
const {seg, ease, keys, beat} = VKAnim;
const cam = keys([[0, [0, 2, 9]], [3, [4, 2, 6]], [6, [0, 3, 5]]], {smooth: true});
window.renderAt = async t => {
  const pop = ease.outBack(seg(t, 1.0, 1.4));            // 1.0–1.4 秒弹出
  const bounce = beat(t, VK_BEATS.beats).pulse;          // 每拍跳一下
  // …用 pop、bounce、cam(t) 设置画面
};
```

## 3D 与着色器（Three.js）

`native-three` 样例已经验证过 WebGL 渲染、自写 GLSL、`EffectComposer` + `UnrealBloomPass` 后期、中文标题贴图和节拍驱动，可以照着改：

- **加载**：页面用 importmap 把 `three` 指向 `./vendor/three/three.module.min.js`，`three/addons/` 指向 `./vendor/three/addons/`，脚本写 `<script type="module">`，用法与官方示例一致（`import {GLTFLoader} from 'three/addons/loaders/GLTFLoader.js'`）。不要换 CDN 或别的版本。
- **GLSL**：不需要额外打包。`ShaderMaterial` / `RawShaderMaterial` 里直接写着色器字符串，时间只从 uniform 传入（`uniforms.uT.value = t`）；`three/addons/shaders/` 里有现成的后期着色器。
- **时间**：不用 `THREE.Clock`、`getDelta()` 或 `renderer.setAnimationLoop`。相机、物体、uniform 都在 `renderAt(t)` 里按 `t` 直接设置；骨骼/关键帧动画用 `mixer.setTime(t)`。
- **中文文字**：把字画到 2D canvas，再用 `CanvasTexture` 贴到平面上（样例里的标题就是这样做的）。画字前先 `await document.fonts.load(g.font, 文字)`，见「字体」。
- **贴图颜色**：图片、视频、canvas 贴图设 `texture.colorSpace = THREE.SRGBColorSpace`，否则颜色发灰。
- **模型与贴图**：`.glb`、`.gltf`、`.bin`、`.ktx2` 和图片放本单 `assets/`，在初始化阶段加载完，再设置 `__ready`。addons 里没有带 Draco/Basis/Rhino3dm/Ammo 的 wasm 解码器，用普通（未压缩）的 glTF。
- **性能**：WebGL 由 Chrome 的 SwiftShader 在 CPU 上软件渲染。`setPixelRatio(1)`，先用 `--sheet` 看构图，满意后再整片导出。
- **远处细纹**：逐窗户、细格纹这类高频图案在远处会变成闪烁的噪点。按离镜头的距离把它淡成平均色，或者用 `fwidth()` 做抗锯齿。
- **雾、云和辉光**：这三样叠在一起很容易整屏发白、盖住主体。拼板里先看最亮和最雾的几帧，云层不要挡住镜头的正前方。
- **镜头穿模**：相机路径贴近楼体、地形时，在拼板里挑最贴近的那几个时刻加看，给路径留出足够宽的通道。

## 字体

VideoKit 提供标准字体（首次使用运行 `vk fonts install`），`vk lookup font --json` 返回当前实际文件；完整约定见 `vk doc fonts`。
将要用的字体复制到本单 `assets/fonts/`，用 `@font-face` 相对路径引用，保证预览与渲染都能加载；
缺少所需字体时明确报错，不指定另一宿主的系统字体路径。

- DOM 文字：VK 开拍前会等页面上的 `@font-face` 全部加载完，直接用即可。
- Canvas2D / WebGL 贴图里的文字：`@font-face` 只声明不使用时不会自动加载，`document.fonts.ready` 也不会等它，初始化阶段直接 `fillText` 会悄悄退回默认字体。画字前先加载：

```js
g.font = '120px KuaiLe';
await document.fonts.load(g.font, '要画的文字');
g.fillText('要画的文字', x, y);
```

## 预览

```bash
vk preview "<job-dir>/index.html" --at 2.5 -o "<job-dir>/preview.png"            # 单帧
vk preview "<job-dir>/index.html" --at 0.5,6,12.5 -o "<job-dir>/keyframes.png"   # 指定时刻拼板
vk preview "<job-dir>/index.html" --sheet 16 -o "<job-dir>/sheet.png"           # 全片均匀抽 16 帧拼板（最多 48）
```

拼板在同一个 Chrome 里截，每格左上角标注时刻。不用自己并行开多个 `vk preview` 或用 ffmpeg 拼图。

## 声音与卡点

逐帧截图不录网页里播放的声音。成片声音有两种给法，二选一。

**页面声音清单（推荐）**：在 `DEMO.audio` 里列出每段声音，渲染时 VK 负责排轴、混音和响度收口，不用自己写混音脚本：

配乐可写本单音频文件的相对路径、公共 URL，或本地曲库 `vk lookup bgm` 返回的编号。

```js
window.DEMO = {width:1920, height:1080, fps:30, duration:60, audio: [
  {src: 'bgm_mysql_fde9727a-…', from: 7.6, rate: 0.96, fadeOut: 1.5},   // BGM 直接写编号
  {src: '<vk lookup sfx --get 返回的 path>', at: 2.0, align: 'peak'},
  {src: 'assets/voice.wav', at: 6.0},
]};
```

| 字段 | 含义 | 默认 |
|---|---|---|
| `src` | `vk lookup bgm` 的 BGM 编号、音效库返回的绝对路径、本单相对路径或远程地址（远程素材渲染时临时下载，不落本地库） | 必填 |
| `at` | 在成片第几秒响起 | 0 |
| `from` | 从素材第几秒开始取 | 0 |
| `dur` | 在成片里占多长（秒）；不写取到素材结尾，超出成片的部分截掉 | 素材剩余长度 |
| `loop` | 素材不够长时循环填满 `dur`（需写 `dur`；素材本身要首尾能接上） | false |
| `volume` | 线性音量倍数 | 1 |
| `fadeIn` / `fadeOut` | 渐入/渐出秒数；渐出作用在实际听到的结尾（含被片尾截断的情况） | 0 |
| `rate` | 变速不变调，如把 125 BPM 的曲子调到 120 BPM 写 `120/125` | 1 |
| `align` | `start`：素材开头对齐 `at`；`peak`：素材最响的一下对齐 `at`（踢、敲、落地类音效用这个卡点） | start |

成片响度默认与画布一致（-8 LUFS），可用 `DEMO.loudness` 改，如 `-14`。字段写错、素材找不到时，`vk preview` 会提示，渲染会直接报错。

**卡点**：`vk beats` 分析配乐，时间口径和 `DEMO.audio` 完全相同（`--at/--from/--dur/--rate` 同名同义），输出的拍点已经换算成成片秒数：

```bash
vk beats bgm_mysql_fde9727a-… --from 7.6 --rate 0.96 --duration 60 --js "<job-dir>/assets/beats.js"
```

页面 `<script src="assets/beats.js">` 后读 `window.VK_BEATS`：`bpm`、`beats`（每拍时刻）、`downbeats`（每小节第一拍）、`strength`（每拍强度 0..1）、`level`（逐帧电平 0..1）。动作落在 `beats` 上，用 `VKAnim.beat` 做弹跳，用 `level` 画波形。拍点按底鼓对齐，误差在 1/3 帧以内。想卡整数速度，先不带 `--rate` 看 BPM，再把同一个 `rate` 写进 `DEMO.audio` 和 `vk beats`（命令行可写分数，如 `--rate 120/125`）。

**整条音轨**：可用 `vk render submit "<job-dir>/index.html" --audio "<job-dir>/assets/audio.wav"`；不足补静音，过长截到画面长度。
通过会话任务工具交付时，把完整音轨写入 `DEMO.audio`。

## 生成素材作为组件

`native-code` 样例附带 `media.js`，可把生成的视频当普通 `<video>` 组件摆进页面：

```html
<video id="clip" src="assets/generated.mp4" muted playsinline preload="auto"></video>
<script src="media.js"></script>
```

```js
await VKMedia.readyVideo(clip);
// 每一帧的 renderAt 中：
await VKMedia.seekVideo(clip, t, {fps:DEMO.fps, loop:true});
```

helper 会等视频解码和 seek 完成，报错里带素材地址。没有启用的 video 占位节点不会阻塞导出。生成视频也可以作为 `THREE.VideoTexture` 的来源：页面里同时引入 `media.js`，seek 之后设 `texture.needsUpdate = true`。将当前会话已挂载的工具生成的素材保存到本单 `assets/`，再用相对路径引用。使用已配置的 VideoKit 供应商时，也可用 `vk raw` 生成。

## 导出与交付

导出复用 VK 的 Chrome、帧序与背压、ffmpeg 编码和后台任务；会校验尺寸、帧数、音画等长，整片解码通过后才替换目标成片，失败时保留原交付物。页面在规范工单目录内时发布版本与交付清单；目录外的页面只导出到 `-o` 指定位置。

原生页面不套用画布的广告排版、口播、词锚和特效重叠检查，布局靠作者自己看拼板和成片检查。
