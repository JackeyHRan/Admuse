# 画布（分镜脚本）：写法与交付

画布是工单目录中的 Python 文件，统一描述镜头、台词、素材和后期。HTML 动画与自由版式用 `vk doc native-code-video`。

## 先排镜头，再写画布

一次视频生成需要 **4–15 秒**。参考片的短切点可以合在同一次生成中，用 `cuts` 标记换机位；已有素材用 `source` 直引，按实测时长剪辑。连续口播尽量合并生成，换说话人或需要独立调度时再拆段。

```python
from videokit.model import Project

PROJECT = Project(title='一段演示', shots=[
    {'id': 'intro', 'cuts': [
        {'action': 'A woman speaks to camera in a bright study.',
         'text': '今天分享一个好主意。', 'duration': 3},
        {'action': 'Closer frontal view, she smiles.',
         'text': '先试试这样。', 'duration': 2},
    ]},
    {'id': 'detail', 'source': 'assets/notebook.mp4'},
])
```

镜头 ID 全片唯一，插入镜头时给新 ID。用 `action` 写人物、机位与动作，台词放 `text`，空镜省略台词。单画面直接写 `Shot` 字段，机内切用 `Cut` 字段，字典和数据类等价。参考图片用 `refs`，参考视频用 `video_refs`。相对素材路径依次从 `assets_root`、工作区根、画布目录查找。

用 `vk explain data Project` 查看角色、声音、字幕与剪辑配置；`vk explain data Shot --full` 和 `vk explain data Cut --full` 查逐镜字段。B-roll 插片在镜头列表登记，用 `Fx(kind='broll', data={'shot': 'BR1'})` 覆盖主画面，叠加窗口须短于素材时长。

## 从建单到交付

1. 用现有工单，或运行 `vk new`，在返回的路径写画布。查其他工单用 `vk lookup job`。
2. 用 `vk lookup sample --json` 找相近结构，复用 `code` 指向的源码，素材引用换成本单文件。
3. 在工作区根运行 `vk check <canvas.py>`，修正必改项。生成前用 `vk providers check` 检查配置。复用 Studio 工单时，`VK_WORKSPACE_ROOT` 指向 Studio 的工作区。
4. 依次执行下列命令。只剪现成素材时直接渲染；需要先看时间轴和时长时，在渲染前运行 `vk compile <canvas.py>`。

```bash
vk submit <canvas.py>
vk collect <canvas.py> --wait 1800
vk render submit <canvas.py> -o "<job-dir>/final.mp4"
```

`collect` 超时后用相同参数继续等待。渲染默认前台；指定 `--background` 时，用 `vk render wait <canvas.py> 600` 等待。渲染失败用 `vk render status <canvas.py> --verbose` 查看日志。工单交付以本次版本的交付清单为准，目录外可以只导出 MP4。并行渲染使用各自的输出路径。成片返回后报告位置、时长、尺寸与已知问题，结束本轮。

### 修改与换版

- 常规修改后重新提交，系统复用未变素材和在途任务。台词、参考或提示词变化会更新受影响的镜头；字幕高亮改动只需渲染。
- 用户明确要求换版时，用 `--shots S01,S05` 或 `--images SCENE` 点名；整单换版用 `--force --shots all --images all`。提交中断后先用 `vk jobs` 核对记录。
- 只生成图片时，填写 `ImageSpec` 后用 `vk submit <canvas.py> --images BOTTLE --images-only`，再用 `vk collect <canvas.py> --wait 600` 取回。镜头里用 `refs=('prop:BOTTLE',)` 引用对应的 `kind='prop'` 图片。

## 图片与人物参考

先 `vk lookup persona` 按外观、场景、性别、年龄和职业查人物，使用实际返回的图片或引用，不拼编号猜路径。
没有合适档案时使用用户提供的图片；本单生成图不等于已入库的人设。
已有图用 `ImageSpec(file=...)`，不重复生成；新图省略 `model`，使用环境默认图片模型：

```python
from videokit.model import ImageSpec

ImageSpec(name='ROOM', kind='scene', file='assets/room.png')
ImageSpec(name='ROOM_NEW', kind='scene',
          prompt='A single wide-angle view of a bright study.', size='768x1376')
```

场景提示词区分单张空景与多视角拼版：默认 `view='plate'` 是一张广角图；
六视角、九宫格 location sheet 用 `view='sheet'`，只借布局、陈设与光线。
商品只展示参考图中已有的包装与形态，不凭空补内容物或内包装。

## 提示词

- 默认每镜写 `action`，引擎补参考声明、台词标签和声音描述；精确手写可用 `Shot(prompt=...)`。
- `vk explain prompt <canvas.py> --shot S01` 查看最终提示词，只拼装不生成。
- 人物/场景用 `{sub:角色key}` / `{sub:scene}`，图片用 `{pic:图名}`，不手写 `<Subject N>` 编号。
- `refs` 按说话顺序排，场景图放最后；本镜没有某角色的参考图就不能用 `{sub:key}`。
- 没有参考图的角色用自包含的英文外貌、妆造与声音描述；已在 `Cast.timbre` 写过的音色不重复堆叠。
- 正向写画面里有什么，不堆 `no text` / `without people` 等否定句；声音约束如 `Nobody speaks` 按实际意图写。
- 一致性问题先核对本镜最终提示词与参考素材是否完整、是否互相矛盾，再改画布，不用多抽挑卡代替修提示词。
- 手机朝向人物时只描述可见外观；屏幕转向镜头时才写界面内容。
- 画外音、内心独白用 `Cut(speaker='角色key', vo=True)`；不写 `vo` 默认出镜开口。
- 原声情绪靠 `Cast.timbre`、逐 cut 表演和关键句标点共同表达，生成前写足，不依赖背景声提升人声情绪。

### 多人同段

每个 cut 用 `present=('角色key', ...)` 列出实际出镜的人，虚化背景也算，画外角色不算；空镜写 `present=()`。
一个 cut 写了就全段都写，出镜角色必须挂图，画外音用 `vo=True`。普通原声生成镜头可通过 `speaker` 复用 `Cast.look_ref`。
挂参考图的角色至少出现一次，`{sub:key}` 只能用于当前 cut 的出镜角色；单角色镜头不用写。

## 时间与声音

不手写帧号，用语义锚点：

| 写法 | 含义 |
|---|---|
| `word('S01', '关键词')` | 语音识别定位的说出时刻，换版后自动跟随 |
| `shot_at('S01', 'start')` / `'end'` | 镜头开头 / 结尾 |
| `cut_at('S01', 3)` | 第四个机位的实测切点 |
| `Seconds(n)` | 秒数 |

生成时优先用 `Cut.duration` 排切点，或用 `Cut.cps` 按台词语速估算；单镜可用 `Shot.duration_hint` 或 `Shot.cps`，二选一。中文口播通常按每秒 4.5–5.5 字设计，给句尾留余量。素材就绪后用 `EditPlan.speed_target={'S01': 秒数}` 收紧单镜，用 `EditPlan(duration_target=30)` 在编译时对照全片目标。

声音逐段选择：`native` 是视频模型原声；`tts_broll` 是静音画面加配音；
`tts_ref` 是配音作为视频模型的对口型参考；`silent` 不出人声。
台词只写 `Shot.text` / `Cut.text`，不复制到多个声轨。完整声音配置见 `vk doc voice-modes`。
已有音视频的对白和跟词时间戳见[语音转写](asr.md)。
预置音色从当前环境的音色目录选真实 ID，省略服务选择参数；人物的声音描述不是可直接填写的音色编号。

## 字幕与版式

台词里用成对 `【】` 标记强调，可标关键词或整句，不嵌套；只影响字幕，不触发重新生成。每句标 0-1 处，标价格、件数、卖点核心词，不标虚词。

字幕样式用预设 `SubtitlePolicy(style=…)`，全片统一；一个预设同时定字形、配色、强调画法和动效。
样式定义在 `fx_src/src/subtitle/substyles/<id>.ts`（一个样式一个文件，`id` 就是填写值），
名单、说明与排版参数在 `videokit/substyles.py` 的 `STYLES` 表；下表与那张表一致：

| 预设 | 样子 | 强调字（`【】`） |
|---|---|---|
| `stroke_shadow` | 白字细黑描边柔影（默认） | 暖黄 |
| `feed` | 白字黑描边硬投影（在投素材最常见） | 金色渐变（亮黄→橙）黑描边，略放大、说到时弹一下 |
| `feed_yellow` | 暖黄字黑描边硬投影 | 焰色渐变（橙→朱红），白内描边 + 深外描边 |
| `karaoke_glow` | 逐字点亮：未读灰白 → 已读白 → 在读纯白微放大，墨绿细描边薄荷柔光 | 琥珀 |
| `neon_green` | 黑字 + 荧光泛光：泛光沿行由两端荧光绿过渡到中段白，近字浓、远处散 | 纯白 |

其余样式（不在下拉里，需要时直接写）：`stroke`、`stroke_hard`、`plate`、`pill`、`gold`、`plain`、`feed_burst`、`feed_burst_flame`、`pill_yellow`、`karaoke_soft`。
`pill_white` 已下线入口（不进下拉与文档可选值），旧画布里写了仍照常渲染。

`emphasis_sfx` 写 `vk lookup sfx --cat emphasis` 的 ID：说到强调词时自动放音效，相邻至少隔 1.2 秒，与画布里手写的 `Sfx` 自动错开。

字幕位置、字号、每行字数按下表规范，不改；强调字放大时整行字号自动收小，不出字幕区。

竖版默认按 720x1280 设计稿：

| 区域 | 默认位置与字号 |
|---|---|
| 标题 | 顶部 154、宽 627、高 160；主标题 80、副标题 70 |
| 花字 | 下边距 552、宽 627、高 160；花字 50 |
| 字幕 | 下边距 400、宽 627、高 120；字号 42，每行最多 12 字 |
| 底部预留 | 最下 196 留给信息流平台 UI（头像、文案、按钮），自己的字不占用 |

这些默认值由引擎按画幅换算，画布不自行乘比例；默认字幕位置无需重复填写。
VideoKit 提供标准字体（首次使用运行 `vk fonts install`），默认字幕使用思源黑体 Heavy。需要固定字形时写
`RenderPlan.fonts={'VKSans': 'SourceHanSansSC-Heavy.otf'}`；文件名由引擎解析。
其他字体先 `vk lookup font`，完整约定见 `vk doc fonts`，不猜系统字体路径。
横版、安全边与警示语预留见 `vk doc fx-layout`。警示语由工程后处理添加，不在画布重复绘制，
不生成与其重合的底部品名条；`ai_banner_muse` 与“剧情演绎”标识按技能要求保留。

需要坐标时直接取：

```python
from videokit.packaging import zones

PZ = zones(render.width, render.height)
PZ.title_box
PZ.flower_box
PZ.subtitle_box
```

## 特效

先 `vk explain fx --list` 看类别，再 `vk explain fx <kind>` 查真实字段和示例，按画面用途选，不盲目沿用上一单。
公共件直接写 `kind` 与 `data`；商品蒙太奇组件用 `vk explain fx --cat montage` 查，不复制组件实现。
文案只用本次已核实的信息，样本与历史 ASR 不证明当前优惠、赠送、时限或库存。
公共库覆盖不了的一次性组件见 `vk doc custom-fx`。
