# 工单级自定义特效（job-local jsx）

对标素材里的特效（一根红虚线箭头 / 一张电商订单卡 / 一个半透明遮罩条）不在公共库里，
又不值得注册进全局资产——**写在画布文件同目录的 `.jsx`，画布文件里 `tsx=` 绑一下，完事**。
不查源码、不动 `fx/categories`、不动舞台入口。


## 一分钟上手（两个文件）

**① 特效文件** `<工单名>_fx.jsx`（与 `<工单名>.py` 画布文件同目录，文件名去后缀 = tsx 的 module 名）：

```jsx
import React from 'react';
import {useCurrentFrame, interpolate, AbsoluteFill} from 'vk-fx';

// 组件契约：收到扁平事件 e = {...data, id, kind, start, end}
// 当前帧 = useCurrentFrame()（Sequence 局部帧域：0 = 这个事件窗口的第一帧，不是全片帧）
export function RedArrow({e}) {
  const f = useCurrentFrame();
  const o = interpolate(f, [0, 6, e.end - 1, e.end - 7], [0, 1, 1, 0]);  // 淡入淡出
  return (
    <AbsoluteFill pointerEvents="none">
      {/* e.x/e.y/e.color = 画布文件 data 里写的字段；e.src = 图（已 URI 化，直接 <img src>） */}
      <svg x={e.x * 720} y={e.y * 1280} width="120" height="160" viewBox="0 0 120 160" opacity={o}>
        <line x1="8" y1="8" x2="112" y2="152" stroke={e.color || '#FF4D4D'}
              strokeWidth="7" strokeDasharray="18 12" strokeLinecap="round" />
        <path d="M96 128 L112 152 L86 150 Z" fill={e.color || '#FF4D4D'} />
      </svg>
    </AbsoluteFill>
  );
}

// 可选①：字段契约——写了就有静态校验（vk check 期），报错自带字段表（没写 = 不校验，组件自渲染）
export const SCHEMAS = {
  RedArrow: {
    x: ['float', true, '箭头锚点 x（0-1 画面比例）'],
    y: ['float', true, '箭头锚点 y（0-1 画面比例）'],
    color: ['str', false, '线色，默认 #FF4D4D'],
  },
};

// 可选②：调度元信息——full:true = 全屏件（classic 舞台压暗跟随它）；没写 = 普通叠层
export const META = {RedArrow: {full: false}};
```

**② 画布文件** `<工单名>.py`：

```python
Fx(id='arrow1', kind='redarrow', tsx='<工单名>_fx::RedArrow', # ← module::Export
   start=word('S04', '肩带'), duration=1.2,                    # 时机 = 词锚（同公共件）
   data={'x': 0.22, 'y': 0.46, 'color': '#FF4D4D'}),
```

就这两处。`vk check` / `vk submit` / `vk render` 全自动：
guard 查文件与 export 存在、bundle 期 esbuild 把 jsx 打进去（jsx 一改自动重建）、
舞台组件表自动合并——**画布文件与全局特效库零侵入**。

## 组件契约（与公共库同一口径）

| 项 | 说明 |
|----|------|
| 入参 | 扁平事件 `e = {...data, id, kind, start, end}`；`start/end` = 事件窗口**全片帧**（一般不用，用局部帧） |
| 当前帧 | `useCurrentFrame()`，**Sequence 局部帧域**：0 = 窗口第一帧，窗口长 = `e.end - e.start` |
| import | `from 'vk-fx'` 照写（interpolate/spring/AbsoluteFill/Sequence/useCurrentFrame 都可用，走内置 fxlayer 运行时垫片，不依赖外部动画库） |
| 图片 | `data` 里写 `'img:图名'`（vault 图）或相对路径（如 `'assets/cert.png'`）→ compile 期自动 URI 化 → 组件直接 `<img src={e.src}/>`（**别用 staticFile**） |
| 布局 | 根节点 `<AbsoluteFill>`（透明），坐标按 720×1280 画幅；百分比用 `* 720` / `* 1280` 换算 |
| 层级 | `Fx(layer='overlay')` 缺省；`'float'` = 最上层（后画）；`'full'` 配 META full 才压暗 |
| 锚点 | `word()/shot_at()/cut_at()` 同公共件（cut_at = 机内切实测位）；`beats=` 内部节拍同公共件（具名元素跟说出点） |

## 前景重叠检查

`vk check` 的几何检查是设计估算，不推测自定义 JSX 的布局。编译与渲染前的 `FX.overlap` 使用真实 Chrome DOM，检查不同事件同时出现时的每一帧：文字、SVG 文字、图片与显式前景。报错包含事件 ID/kind、文字、实际坐标、秒数和帧号；同位置同字号的两个标题也会报错。

普通 CSS 背景色、底板、容器留白不参与前景碰撞，因此白卡承托文字可以正常使用。图片位于文字下方也自动允许；普通媒体相互合成或交叉淡入不作为文字碰撞。媒体盖在文字上方时才检查遮挡，品牌角标仍只提醒。复杂背景图片、SVG 遮罩可明确标记；纯图形或 canvas 的可见内容无法从 DOM 自动识别，给实际图形范围加前景标记：

```jsx
<img data-vk-collision="background" src={e.background} />
<svg data-vk-collision="foreground" width="120" height="80">…</svg>
```

`background` 排除该节点及其子树，所以不要把承载标题文字的整张卡标成背景；标记独立的底板节点即可。`foreground` 将该节点范围作为一个整体，不重复计算其内部文字；同一个事件内部的构图由组件作者负责。

交叉淡入、描边副本等有意叠放，只给相关前景节点相同的 `data-vk-overlap-group="title-crossfade"`。同组相互叠放允许，与其他组或未标记文字仍会检查；不要给全片所有节点使用同一组来消除报错。品牌角标碰撞保留 WARN，普通前景碰撞为 ERROR。透明/隐藏节点、被 overflow 裁掉的区域不参与。

这是 DOM 几何检查，不是像素遮挡分析：非矩形图形、透明图片边缘、复杂遮罩可能需要更精确的前景范围标记和人工预览。

**自己先量一遍再提交**：`vk check` 只跑静态项，`FX.overlap / FX.brief / EVENT.window` 在 `vk compile`
（与渲染同一套 guard，不渲染）才跑。**时机是 `vk collect` 收货之后、提渲染之前**：compile 要把每镜的 take
排成时间轴，生成前跑只会报「Shot(S01) 没有 source」。收货后改完画布跑 `vk compile <画布.py>`，退出码 1 就不要提渲染。

**三个高频碰撞源（照做就不用反复返工）**：

1. **底带件 × 字幕带**：`rushpop / whitepill / tinysub / banner / prodbanner / productbar / streetcard`
   的默认弹出位就落在字幕带里。720×1280 的字幕带 y ∈ [H−subtitle.bottom−h, H−subtitle.bottom]
   （默认 ≈ 887–953）；底带件要么该镜 `Shot(subs=False)`，要么花字文案与字幕行**逐字相同**
   （compile 的花字同屏去重会压掉字幕行——「到手432片」≠「拍2盒到手432片」就不会触发）。
2. **背靠背同组件**：两个同 kind（或同 tsx）卡片首尾相接、锚点落在同一词上时会重叠 1–2 帧，
   单帧也判 ERROR。后一张的 `start` 至少让出 2 帧（24fps = 0.084s）。
3. **段尾板**：`FX.brief` 要求 ≥0.6s，而段尾锚窗按帧取整，设计值必须留余量——
   段尾板设计 **≥0.8s**（`offset` 至少往前提 0.25s），否则裁尾/帧桶一变就掉到 0.58s 被拦。

Chrome 起不来（沙箱抖动）时这几条 DOM 实测降级为 WARN「未实测」，不再当生产失败；
渲染阶段仍会再跑一次，真有问题照样拦。

`FX.edge` 自动检查可见前景：画幅内或 bbox 恰好贴边直接通过，不要求额外声明和安全边距；局部 overflow 裁切按实际可见范围计算。完全退到屏外的动画不参与；跨满画幅的普通图形自动按出血背景处理，显式 foreground 仍受检查。只有可见前景越出画幅才报 ERROR。背景底板不参与，同一组件的问题合并报告。

## 模块解析（找不到文件时 guard 会告诉你找过哪三个位置）

1. `<画布文件目录>/<module>.jsx` ← 默认形态（工单级）
2. `<画布文件目录>/<module>.tsx`
3. 引擎维护的全局组件库（通过 `vk explain fx <kind>` 查；未注册 kind 不能挂上舞台，不直接引用内部源码路径）

## SCHEMAS / META（可选，都不必填）

- **SCHEMAS**：`{Export名: {字段: [类型名, 必填, 说明]}}`，类型名 `str/int/float/bool/list/dict`。
  `vk check` 期按它校验 data（缺必填/类型错/未声明字段都报错，报错附完整字段表）。
  **解析失败只 WARN 不挡渲染**（契约是辅助不是硬闸）。
- **META**：`{Export名: {full: bool}}`。`full: true` = 全屏件（classic 引擎压暗跟随；
  VK 引擎不做压暗，忽略）。
- 都不写 = 不校验 + 普通叠层，组件按 undefined 渲染（预览时看得见哪里空了）。

## 对标复刻：特效像素对齐工作流

复刻类工单（验收 = 对标片特效对齐）按这个顺序做，**对齐在渲染前**，不是渲完目测：

1. `ffprobe` 对标片（fps/时长）→ 逐事件抽帧（`ffmpeg -ss T -i 对标.mp4 -frames:v 1 f.jpg`）看几何/动效；
2. 把每个特效事件抄成 `orig_fx.json`（id/kind/窗口秒/data）——**对账真源**；
3. 在 `jNNN.py` 写同名 Fx（词锚/段锚落同一时机）+ `jNNN_fx.jsx` 写组件（首版 = 从对标帧逆向的坐标/曲线）;
4. `vk render` 后跑 PSNR 对账（见下），逐事件看分镜 PSNR，**低分镜 = 改 jsx 坐标/曲线重渲**，
   循环到每个事件过线再交付。

**PSNR 对账脚本模板**（工单目录 `psnr_align.py`，纯 PIL + ffmpeg，无外部动画库依赖）：

```python
# 思路：两边同帧号抽图比 PSNR。FX 事件只占小区域 → 整片 PSNR 会被无特效帧稀释，
# 所以**按事件窗口采样**（每事件均匀 N 帧）算「事件内 PSNR」+「全片 PSNR」两个口径。
# 对标侧抽 对标片 帧；复刻侧抽 成片 帧；逐帧 PSNR（scipy 没有就用手写 MSE → 10log10(255²/MSE)）。
```

## 常见坑（全部是 guard 会拦的，拦不住的才列这）

- **组件里别用 `staticFile()`**——scene 通道没有 public 目录概念，图一律走 data 字段 URI。
- **SVG mask 描画生长的双重变换坑（dashmark 冒烟实锤）**：`maskUnits="userSpaceOnUse"` 的
  mask **内容**坐标在「引用元素的用户空间」（即 `<g transform=…>` 内部已变换空间）解释——
  mask 里的白笔触 path 再带一遍同款 transform 会双重变换，白笔触移位，可见路径被全遮没
  （整段静默不可见，DOM 看着都对）。修法：mask 内容 = 与可见路径同局部坐标、零 transform，
  region 留描边边距（x/y 负 margin）。同种坑的静默症状 = 帧全透明但 seek 不报错。
- **kind 命名别撞公共资产**（`popword/headline/…` 公共库 + 注册表全部 kind，`vk explain fx` 实时全集）——撞了 = 语义混淆；
  同 kind 绑两个不同 jsx 组件 = guard 报错（舞台表按 kind 键控）。
- **`e.start/e.end` 是全片帧、`useCurrentFrame()` 是局部帧**——混用 = 动效时机错。
- jsx 里 **SCHEMAS 是 JS 对象字面量**（未加引号键/单引号/尾逗号都行），但**别写 JSX 语法进去**
  （解析器只吃对象字面量；写错 = WARN + 跳过校验，不是报错）。
- 组件渲染抛异常 = 整帧白屏（与公共件一致）——先在 `vk preview --fx 你的id` 单件看。
- **`interpolate` 的 inputRange 端点不能相等**（与参考实现同校验，抛 `inputRange must be in ascending order`）：
  自写 fade 辅助里 `fout=0`（或 `fin=0`）会产生 `[t1, t1]` 退化区间——**且抛错的不是这个组件，而是整段
  窗内全部 fx 一起消失**（VKStage 无 error boundary，`<Sequence>` 窗内挂载即抛 = 全树崩，合规字/AI 角标/
  同窗其他事件全没）。症状定位法：某段起「全片级元素」（合规小字/角标）突然消失 = 该段窗内某个
  组件抛错，逐组件查退化区间/undefined。修法：`fout>0 ? interpolate(…) : 1`
  （实锤：尾卡 `fade(f, 4.19, 5.6, 0.3, 0)` 退化区间）。

## 什么时候**不**用 job-local

- **标注/圈选/打勾/多行大字类先查公共件**（口径）：红色手绘椭圆圈选=`dashmark shape=ellipse`（几何全走数据，像素级对齐改 x/y/w/h 不改组件）、
  虚线勾形标注=`dashmark`、承诺逐项打勾卡=`checkcard`、可调色环脉冲=`ringpulse color=`、多行大字卡=`pointcard rows=`（+ 逐行填充 fill/描边系数 strokeW，带货两行描边花字不用写 jsx）。
  先 `vk explain fx <kind>`，别默认写 job-local；job-local 留给**真正需要自定义曲线/几何且只此一单**的对标复刻件。
- 第二个工单也要用这个特效 → 升级成公共资产（`fx/categories` 注册 + `src/fx/` 组件），
  届时把 jsx 内容平移过去，画布文件删掉 `tsx=` 即可（kind 不变）。
- 特效要读全片状态（跨事件）→ job-local 组件只见本事件扁平数据；跨事件逻辑走 `extra` 合成
  （`fxlayer/classic.tsx` 的 extra 表，需要时扩展，一行的事）。
