---
name: rea-remake-v2
description: 拆解复刻 v2：先用 rea-video 逆向参考视频，给每镜主画面和每块叠层各定一条复刻路由；完成镜头合并和代码合页后，把用户换商品、换人、改剧情等需求编排成每个执行单元的目标脚本，再交给对应的复刻能力，按它自己的 SOP 跑完——拆解复刻（clip-replica）、1:1 复刻（ad-viral-replicate-v2 原片驱动替换，换人物/商品/场景；默认 H3，用户点名 sd2.5 走 Seedance 2.5，3D 刚体运动与视角材质同样进入生成路由）、代码生成（逐动效组分析，页面取最高要求：标准档由 agent 自行规划，精修档交 video-breakdown）、真实素材；最后装进同一个画布出片。路由入口与执行说明用注册表和插槽文件组织。当用户给出参考视频（文件、抖音/TikTok/B站链接），说「拆解复刻」「按路由复刻」「拆完直接出片」时使用；只问「这条怎么做的」不出片时用 rea-video。
---

# rea-remake v2：逆向 → 正式路由与镜头合并 → 脚本编排 → 路由执行 → 实际交回 → 组装出片

本技能负责：
1. 用 rea-video 逆向，确定主画面与叠层路由，完成镜头合并和代码合页；
2. 将用户初始需求编排为整体目标故事与每个合并任务的脚本；
3. 把结构任务、目标脚本和共享输入交给对应能力，实际产物与最终画布逐项对应后出片。

各路由具体怎么做，写在它自己的插槽文件里，本文件不重复。视频的时间、生成单元组织、短镜选段和实际切镜验收统一以 `routes/timeline.md` 为准；各插槽引用它，执行前完整读。

- 所有命令在工作区根跑。`${JOB_DIR}` 指会话分配的工单目录。
- 逆向产物放 `${JOB_DIR}/rea/`，素材放 `${JOB_DIR}/assets/`，画布是 `${JOB_DIR}/${JOB_NAME}.py`。

## 0. 配置

技能不假设安装位置。先在当前 shell 设置路径；没有设置的可选依赖，对应路由不要执行。

```bash
# 本技能目录（包含 SKILL.md）
export SKILL_DIR="/absolute/path/to/rea-remake-v2"

# 依赖技能目录；只跑 material 时可以留空
export CLIP_REPLICA_DIR="/absolute/path/to/clip-replica"
export REA_VIDEO_DIR="/absolute/path/to/rea-video"
export AD_VIRAL_REPLICATE_DIR="/absolute/path/to/ad-viral-replicate-v2"
export VIDEO_BREAKDOWN_DIR="/absolute/path/to/video-breakdown"

# vk 工作区根；工单目录取 vk new 的返回值；JOB_NAME 是画布文件名，不含 .py
export WORK_DIR="/absolute/path/to/workspace"
export JOB_DIR="/absolute/path/to/job"
export JOB_NAME="my-ad"
cd "$WORK_DIR"

if [ ! -f "$SKILL_DIR/SKILL.md" ]; then echo "SKILL_DIR 不对"; exit 1; fi
if [ ! -d "$WORK_DIR" ]; then echo "WORK_DIR 不对"; exit 1; fi
for d in "$CLIP_REPLICA_DIR" "$REA_VIDEO_DIR" "$AD_VIRAL_REPLICATE_DIR" "$VIDEO_BREAKDOWN_DIR"; do
  [ -z "$d" ] || [ -f "$d/SKILL.md" ] || echo "缺少依赖技能：$d"
done
command -v python3 vk ffmpeg ffprobe
python3 --version
python3 -c "import videokit" || echo "未安装 VideoKit Python 包"
```

本技能依赖 VideoKit 运行环境（`vk` 命令与 `videokit` Python 包）；未安装时先按项目 README 安装。

| 变量 | 用在哪 | 缺失时 |
|---|---|---|
| `CLIP_REPLICA_DIR` | `replica` 拆解复刻 | 不能走 `replica` |
| `REA_VIDEO_DIR` | 原片逆向与看图复核 | 不能完成第 2 步，也无法生成 `breakdown.json` |
| `AD_VIRAL_REPLICATE_DIR` | `ref` 原片驱动替换 | 不能走 `ref` |
| `VIDEO_BREAKDOWN_DIR` | `code` 精修页 | 精修页不能执行；标准页仍由 agent 自行规划 |

依赖技能都不随本技能打包。模型与服务凭据按 `vk doc first-start` 配置；本技能只固定流程，不绑定供应商。

## 执行边界

3D 刚体运动与视角材质镜头进入视频生成路由，按原片信号与可编辑性分为 replica / ref，具体见 `routes/cg3d.md`。保留真实观察，不改写判据迁就方法；生成不等于精确几何或物理模拟。已经定下的路由在执行时遇到模型/服务不可用，记录失败并告知用户，不自行切换模型或方法。

## 路由插槽

| 路由 | 交给谁 | 插槽说明 |
|---|---|---|
| `replica` 拆解复刻 | clip-replica | `routes/replica.md` |
| `ref` 1:1 复刻 | ad-viral-replicate-v2（原片驱动替换；默认 h3，用户点名 sd2.5 用 sd25） | `routes/ref.md` |
| `code` 代码生成 | 逐组分析，页面取最高要求：标准页 → 本作业 agent；精修页 → video-breakdown | `routes/code.md`（分组与汇总）、`code-standard.md`、`code-precise.md` |
| `bgm` 配乐生成 | vk bgmgen（ACE-Step 1.5，`--model acestep`） | `routes/bgm.md` |
| `material` 真实素材 | 本技能三步 | `routes/material.md` |

注册表是 `routes/registry.json`，列路由入口、执行器、交回物、能否用于主画面（`main`）和叠层（`overlay`），`needs: edit_lock` 表示路由表 `edit_models` 要填本作业 1:1 复刻用的模型。插槽说明负责执行与交接；代码成员、动效组、镜头覆盖和时间链由路由表脚本校验。新增能力要同时接入路由表与执行脚本。

同一 `group` 的生成路由互为二选一：`requires_any` 为空的是默认项，其他项须由手填 `signals` 命中判据；镜头里没有可替换的对象（`no_replace`）时 `ref` 不可选。`group=generate` 交给视频模型，有字有界面的画面不能进。代码 `tiers` 的 `rank` 表示要求高低，`requires_any` 对应子动画的运动结构；代码档位由子动画逐级汇总，不手填 `signals` 或 `tier`。

被路由的技能（clip-replica、ad-viral-replicate-v2、video-breakdown、rea-video）按它们自己的 SOP 用；和本作业分工不一致的地方，写在本技能的插槽说明里做交接。

## 1. 备料

原片放到 `${JOB_DIR}/assets/reference/source.mp4`：抖音/TikTok 链接先用可用的下载工具（如 yt-dlp；需要登录态时由用户提供 cookies）落成 mp4，公共直链用 `vk fetch <url> -o …`，本地文件直接拷过去。

## 2. 逆向（rea-video）

```bash
"$REA_VIDEO_DIR/bin/rea-video" decompose ${JOB_DIR}/assets/reference/source.mp4 -o ${JOB_DIR}/rea --lang zh
"$REA_VIDEO_DIR/bin/rea-video" review ${JOB_DIR}/rea            # 逐镜看图，填 review_answers.json
"$REA_VIDEO_DIR/bin/rea-video" apply-review ${JOB_DIR}/rea --by <你的名字>
"$REA_VIDEO_DIR/bin/rea-video" summary ${JOB_DIR}/rea/breakdown.json
```

- 看图复核按 rea-video 技能 1.1 节做；1.1 触发补看的连续帧留在 `rea/look/`，第 3 步判路由、动效组时直接复用，不另抽。
- 先读 `rea/VIDEO.md`，再读 `rea/video/timeline.md`，要核实某一镜时再读 `rea/video/shots/<编号>.md`。不读 `breakdown.json` 原文。
- 只做 rea-video 的拆解和看图复核，不做它 1.2 节的独立报告（叠层归属与建议路由）。

## 3. 路由表

```bash
python3 "$SKILL_DIR/scripts/route_table.py" draft ${JOB_DIR}/rea/breakdown.json -o ${JOB_DIR}/rea/routes.json
#   1:1 复刻模型默认 h3（edit_models=["h3"]）；用户点名 sd2.5 时 draft 加 --ref-model sd25
#   对着 rea/shots/shot_XXX.jpg 逐镜填 routes.json（字段见下）
python3 "$SKILL_DIR/scripts/route_table.py" check ${JOB_DIR}/rea/routes.json                       # 到 0 错误为止
python3 "$SKILL_DIR/scripts/route_table.py" table ${JOB_DIR}/rea/routes.json > ${JOB_DIR}/rea/route-plan.md
```

每镜要填五样。覆盖全部镜头、叠层与转场；短转场、漏光、闪白、片尾黑场都要分配路由，生成请求与成片预算按 timeline 插槽分开处理。每镜主画面和每块叠层都必须有一条路由，路由里没有「不做／删除」这一类。

1. **`main` 主画面路由**：只描述主画面。按顺序问，命中就停：
   1. 有真实素材 → 先填 `real_kind`，再按下面「真实素材」那张表定路由。
   2. 主画面整屏是字、界面、数据，或一张图在推拉 → `code`。
   3. 3D 渲染画面 → 按 `routes/cg3d.md` 填 `cg3d` 判据，在 code / 生成里定；落到生成的再按下一条分 replica / ref。
   4. 其余画面（生成类，见 `routes/replica.md`）：按 `routes/ref.md`「判档」先看这一镜里有没有可替换的对象（人、商品、场景，且按需求要换掉）；没有 → `replica`，写 `"no_replace": true`。有再对照信号：命中且可编辑 → `ref`，填 `replace`；没命中、拿不准或不可编辑 → `replica`。两种都要写 `why` 和 `signals`。
      判档顺序是先看人物的动作、运镜、调度，再看商品：商品只作道具时，人碰到它不算商品演示（判据见下）。

   人在画面里说话、字和界面只盖在上面时，主画面判 `replica` / `ref`，字和界面写进 `overlays`。

   商品出镜按项目默认只做静态展示或稳定手持。`product_action` 只回答一个问题：**这一镜的主语是不是商品本身**——商品被打开、按压、涂抹、吞服、旋转展示、倒出、穿戴、装填，演示的是它的功能或用处，才写 `"product_action": true`。
   商品只是道具、支点或背景、主语是人（人借它攀爬、倚靠、绕行，或围着它走位）时写 `false`，不管人碰到它多少——这类镜要看的是人物动作，`signals` 命中就判 `ref`。
   自检：把商品换成一块同体积的空白道具，这一镜还成立吗？成立说明商品不是主语，写 `false`。
   写了 `true` 的镜：`signals` 必须为 `[]`、`replace` 留空，判 `replica`，重写时把演示动作改成静态展示或稳定手持，`why` 写明去掉的是哪一个动作。

   3D 商品镜头同样遵守上述展示限制：保留 `cg3d` 与 `product_action` 的原片观察，以商品演示为主语的镜头走 replica 并在目标脚本里明确替换为静态展示或稳定手持；商品只作道具、人物在它周围调度的镜头按信号正常判 `ref`（判据见 `routes/ref.md`）。不因转入生成路由自动放开交互。真实外观、包装和品牌仍只用本作业真实输入。
2. **`candidates` 叠层候选**：工具认出来的嵌入素材和画面文字，每条填 `verdict`，三选一：`overlay` 盖上去的、`picture` 画面里拍到的、`caption` 台词字幕。和前后 1 秒台词对得上的文字，草稿已预判为 `caption` 并按画面位置填了 `group`；看图后改正：商品包装上的字判 `picture`，同一位置里样式不同的拆成新组。
3. **`overlays` 叠层**：工具漏掉的也要自己补。每条写 `id / from / what / label / window / route / why`，代码叠层再写 `page`、`elements`；走 replica 的叠层和主画面一样写 `signals`（ref 只用于主画面）。叠层窗口包含真实完整生命周期，不能漏掉入场或退出。
4. **`real_kind` + `inputs`**：有真实素材的主画面或叠层都要填。
5. **`voice` 人声通道**：按句判「这句台词的时刻，画面里有没有人在说它」，再落到镜级一档——`native` 画内开口（视频模型出声）、`tts_broll` 画外旁白（配音合成、画面静音）、`silent` 无人声。
   - 结论只能来自看图：**每句有台词的句子都先抽 3 帧**（句首 0.2 秒后、句中、句尾前 0.2 秒），有人脸裁到人脸、没有人脸抽整帧，落 `${JOB_DIR}/rea/voice/<镜 id>-<句序>.jpg`，路径记进 `voice_evidence`；`check` 逐句核对。
   - 3 帧里至少 2 帧看到说话的那个人嘴张开 → 画内开口；否则旁白。旁白也要带着这 3 帧，`why` 写看的结果（如“三帧都是侧脸、嘴没张”）——**「还没看」不是结论**，有台词缺抽帧 `check` 不过。
   - 唯一的快速通道：镜内没有人脸（拆解实测人脸占比为 0）时，台词只可能是画外旁白，抽整帧 3 张即可，不用裁脸。
   - 一镜里既有开口句又有旁白句时，镜级按主要来源定一档，`why` 写明例外句（一个生成镜头只有一条人声通道）。
   - `draft` 只按拆解能给的（有没有台词、有没有脸）先起草成旁白，最终结论必须来自抽帧。静音镜带着测到的台词、或有人声的镜没有台词、有台词缺抽帧，校验都会拦下。

code 主画面与叠层都在 `elements` 登记可辨认组件的唯一 id、描述和完整原片窗口；顶层 `motion_groups` 按组件/必要动画依赖记录子动画及连续帧依据。`pages` 只按页登记空对象 `{}`。子动画 → 动效组 → 页面取最高要求；合页范围不改变局部分档。字段、分组和判断按 `routes/code.md`，路由表版本为 `rea-remake-v2.routes/8`。

生成路由和代码路由都先看原片：replica / ref 对照生成信号，代码逐组识别运动结构。

### 看原片

按 rea-video `SKILL.md`「看原片：先粗后细」出图，`A / B` 取要观察的完整原片生命周期，`ID` 填动效组与阶段号或镜头号，图放 `${JOB_DIR}/rea/look/`。
- 代码逐动效组粗看完整生命周期，再细看每段入场、内部变化/停留、退场，保留连续帧拼图与可见结构说明。疑似漏掉边界就扩回真实生命周期；结构拿不准先补看，不默认标准。
- 生成类镜头先看拆解出的每镜截图 `rea/shots/shot_XXX.jpg`，只有疑似动作多、运镜复杂的才粗看。
- 3D 渲染镜头先看清主体是什么、是否在动、材质是不是看点，再对照 `routes/cg3d.md` 填 `cg3d`。
- 已覆盖所需时刻的图直接复用；没覆盖生命周期或看不清运动结构时补抽连续帧。

顶层还要定三件事。

**`captions.groups` 台词字幕组**：一个原片里常有几种台词字幕（底部整句、画面正中宽字距淡入、胶囊底框逐词弹出），每种一组，各走各的路由。草稿按位置分好组、列出测到的样式和入场；看图后拆分或合并，每组填 `route` 和 `why`（看到的位置、字号字距、底框、入场）：
- `platform`：底部整句、没有底框的普通字幕，用画布默认字幕。全片最多一组。
- `code`：其他位置、宽字距、底框、逐词弹出、变色高亮、特殊入场，属于特效。用 `caption: "<组 id>"` 的代码叠层做出来，叠层窗口覆盖这一组的每一句。

**`speakers` 说话人**：拆解按声纹把每句台词分到候选簇（`V1`、`V2`…），见 `rea/video/speakers.md`。
- `voices` 登记原片说话人：`{"<key>": {"what": "谁、音色、音高、语速", "why": "依据"}}`。它同时是配音音色的来源：编排为每个人从这里挑一句台词作克隆参考，取法见编排插槽。目标人物、Cast key 与目标台词在编排层确定。
- `map` 把每个声纹簇映射到一个人。混音上测时，同一人在不同配乐下可能被分成两簇：簇间相似度高、音高相近、字幕样式相同的映射到同一个人。
- `turns` 里标了 `uncertain` 的短句声纹判不准，逐条填 `voice`：看它的字幕在哪一组、上下文是谁在说。比如一个人说「比如」引出另一个人的长句，「比如」跟着底部字幕归前一个人。
- 检查会把每组字幕的说话人列出来；同一组字幕里混了别人的句子会提示核实。换人常常伴随换字幕样式，两边要对上。

**`music` 配乐**：拆解已经测过配乐（`audio.music`），`draft` 搬成**一条从片头铺到片尾**的 `M01`，带窗口、全部镜头、BPM、调性、段落变化、交付电平，并在 `loudness` 里给成片响度目标；测到有配乐必须登记这一条，测到没有就不登记，原片没有的配乐不许加。
- 补 `style` 与 `why`：写法、电平怎么用、`check` 核哪几项见 `routes/bgm.md`。
- 执行方式只有一种：ACE-Step 生成一条纯器乐，整片循环铺满（同上插槽）。

**真实素材**：素材的形态交给代码或 AI 重建，必须是真的那部分用真实输入喂进去，不让模型编。

| real_kind | 是什么 | 路由 | 真实输入 |
|---|---|---|---|
| `ui` `logo` `data` | 界面截图 / 录屏、品牌标识、图表价目 | code | 目标品名价格取 `vk lookup prod`，logo/数据用用户资料或可核验来源，不沿用原片品牌事实 |
| `product` | 商品图 / 包装图 | code（整帧或小窗）、replica / ref（静态展示或稳定手持，ref 时 `replace` 含 `product`；只有商品是这一镜的主语、在演示功能时才走 replica 重写，商品只作道具照常判 ref） | `vk lookup prod --asset-id <id> --save-images ${JOB_DIR}/assets/product`，不用 AI 编商品图 |
| `photo` | 无字、非商品的照片 | code（用 `vk raw image --model qwen-image-2.1` 重画后推拉） | — |
| `footage` | 实拍人物、场景、生活镜 | replica / ref，换成本作业人设与场景 | — |
| `proof` `person` | 证明类（订单、成交记录、聊天好评、检测报告、资质证书）；必须本人出镜（创始人、代言人、真实用户证言、作为真店证明的门店） | material；缺原文件就停下来向用户要，不重做、不删这一镜 | 用户原文件 |

用户给了原文件并明确要求原样用时，任何一类都可以走 material，原文件写进 `inputs`；做法见 `routes/material.md`。

`table` 会输出三部分：
- 路由表：每镜一行主画面，下面挂它的叠层；
- 分发清单：按路由分组，code 按计算所得的页面档位分组，列出局部动效组、子动画和依据；
- 真实输入清单。

**清单里有目标片所需且只有用户才有的东西缺失时**（证明类原件、授权、无法核验的 logo/数据、商品 id），把缺项发给用户，停下来等。不缺就继续；原片里的品牌/数据只是观察，不因它出现就向用户索要原品牌素材。

## 4. 镜头合并与代码合页

按 `routes/execution.md` 的单元映射步骤运行 `execution.py draft`，只在 `units` 落实生成组织与 code 承载镜头；合并条件和保留成员/机位的方法按 timeline 插槽。是否需要 code 承载镜头，先依据用户已有的声音要求和页面覆盖确定，正式编排不再改变单元。

按实际单元落实代码页覆盖；若需合页，只更新路由成员的 `page` 和 `pages`，再跑 route_table 的 `check`、`table`。这是执行前的页面组织，不改主/叠层路由或局部动效判定。镜头合并、合页完成以后，才进入编排。

## 5. 脚本编排

完整执行 `routes/orchestration.md`：读用户初始要求与逆向阅读材料，在已定路由和合并单元上写目标故事、人物/商品/场景替换、共享输入与实际台词，再给每个派生任务写目标脚本。同一角色/场景共用同一份定义，replica 与 ref 复用；成片规格取正式 `spec`。

产出 `rea/orchestration.json` 与 `rea/script-plan.md`。重新连读全部脚本，核对需求是否落实、跨路由衔接、事实与声音一致、内容与执行边界有无冲突；再运行编排 `check`、`table` 和 `execution.py plan` 得到带目标脚本的 `tasks.json`。空草稿不能分发。

`routes.json` 决定原片分析和内容路由；`orchestration.json` 决定目标内容；`execution.json` 登记单元、编排绑定与实际交回；`tasks.json` 由脚本派生，不手写。编排和执行都不自行改路由或降级。无法满足需求时说明具体阻塞，未经用户明确同意不换方法。

## 6. 路由执行与实际交回

分发与执行契约见 `routes/execution.md`。按派生任务连同目标脚本、共享输入、目标台词交给对应插槽，按其 SOP 完整跑。用户点名的视频模型只影响生成任务，不把 code 或 material 改成视频生成；点名 sd2.5 时 ref 用 sd25（路由 draft 已定下）。承载镜头只提供时间轴与人声，不能代替代码产物。

按依赖顺序做：
1. `bgm:` 任务按 `routes/bgm.md` 生成一条曲子、实测后交回远程地址与实测记录；它不依赖其他插槽，可与生成并行。
2. `material` 文件到位；`edit:` 任务交 ad-viral-replicate-v2 完成编辑和映射裁回（`routes/ref.md`），生成/ref 的最终取段与登记见下一步；`replica` 和 code 承载镜头按任务写进同一画布。先 `vk check`；有生成任务时调用 `submit_job(mode="generate", data_file="${JOB_DIR}/${JOB_NAME}.py")`。
3. 对生成镜头用 `vk takes` 取得原始文件；生成/ref 按 timeline 插槽逐成员核对、记录选段并运行 conform，把结果采用为同一 Shot.source，保留生成意图与成员映射，再逐项 receive。其他视频路由按同一预算交回；叠层写独立 Shot，用派生 id 挂到承托镜头。
4. 有底片的代码页跑 `execution.py background` 准备已交回 source 的完整原速底片；有台词时再 `vk asr` 取本页词时间。声音、词/动作事件与页面局部时间按 code 插槽。
5. `code`：逐页按派生的档位做完，渲成 mp4。标准页按 `routes/code-standard.md`，精修页按 `routes/code-precise.md`，全部组一起交回，不混合分派。逐页 `receive` 登记实际 HTML 与视频；失败用 `fail` 记录并停止，不把未执行写成已知偏差。

确定命令与参数见 `routes/execution.md`。

## 7. 组装出片

所有路由交回的产出装进同一个画布 `${JOB_DIR}/${JOB_NAME}.py`。字段写法用 `vk explain data <类>` / `vk explain fx broll` 查。

- **镜头顺序**：`shots` 按原片镜头顺序排，路由只决定每个镜头的画面从哪来。叠层的覆盖范围和定位按对应插槽的「交回」写法。
- **人声**：每镜的 `voice` 照路由表写，画布不另判。`native` 写 Cast 与逐句 Cut.speaker，人声随画面由视频模型出声；`tts_broll` 用 `Cut(vo=True)`，画面静默、台词交给配音；`silent` 不写台词。画面里开不开口按编排 `beats` 的 action 落。配音音色取编排里该人物的 `voice`：用 `python3 "$SKILL_DIR/scripts/voice_ref.py" cut --source <原片音频或这个人的人声分离轨> --window <编排 clone.window> --out ${JOB_DIR}/assets/voice/<人物>_ref.wav` 切参考音频，`Voice(key=…, engine='qwen3', ref_audio=…)` **只给音频、不写 ref_text、不写同名 txt**。
  参考音频是逐字稿的唯一真源：脚本把窗口两端吸附到原片词边界和停顿（不切半个字、不截断半句话），逐字稿交给配音工具对切出来的这段音频自己识别。手抄原片整句、抄整句识别结果，或窗口短于那句时把整句写进 `ref_text`，都会让模型把参考音频里没念到的字当成没说完的话，**每句合成结果开头把它补一遍**（句首重复就是这样产生的），一句都别手写。`audio.speech=silent` 时全片不写台词、关人声和台词字幕。
- **BGM**：`routes.json` 的 `music.segments` 只有一条：全片写一条 `BgmCue` 从片头铺到片尾、`loop` 打开，地址取 `bgm:` 任务交回的远程地址，`level_dbfs` 照 `segments[0].level_dbfs`（原片伴奏的实测响度），写法与淡入淡出按 `routes/bgm.md` 的「进成片」。原片没有配乐就不写，也不添加；用户要求无配乐时不添加。
- **字幕**：有目标台词且正式字幕组走 `platform` 时启用全片字幕，全部 Shot 显式 `subs=True`；目标台词里走 code 或不需要字幕的句子写进 `SubtitlePolicy.suppress`，底部不重复。无人声或没有 platform 组时全片字幕关闭且全部 Shot `subs=False`。code 图形任务仍须完成，内容取目标脚本。
- **规格与时间**：画布取正式 spec，source 播放与帧预算按 timeline 插槽。
- **响度**：`AudioPlan(loudnorm_i=<routes.json → loudness.target>)` 按原片实测响度归一（默认 -7.5 LUFS 比原片响 7–8 dB，BGM 会显得冲）；检查会比对原片实测值。
- **原片**：原片画面不进成片，原片原声不混进成片音轨。ref 镜头以原片为驱动、原片只当编辑输入；配音音色允许拿原片里该说话人的一句台词作克隆参考，产出是新合成的音轨；其余路由不拿原片帧当生成参考图。

在最后一次画布修改后跑：

```bash
python3 "$SKILL_DIR/scripts/execution.py" check ${JOB_DIR}/rea/execution.json
vk check ${JOB_DIR}/${JOB_NAME}.py
```

执行核对验证任务完成、素材/选段证据/源码未变、实际采用关系、主时间轴逐单元及全片帧预算、代码完整覆盖与字幕一致；不是自动视觉审核，不能代替 timeline 插槽的逐成员观察。任一缺失或失败都停在组装前。经用户同意改动路由/合并后先更新编排；改动目标脚本、生成意图、采用 source 或页面输入后，重新交回受影响的产物。

全部通过后：`submit_job(mode="full", data_file="${JOB_DIR}/${JOB_NAME}.py")`。此时全部视频均为已登记 source，工具不再生成。

- 非带货单加 `skip_text_gate=true`，带货单不加。
- 渲染失败时按报错改画布，再同样调用一次；已生成的镜头会复用，不重新生成。

交付只说这几项：成片位置、时长和尺寸、各路由各几段（代码段分标准档、精修档各几页，配乐一条及其实测速度、音色差距与成片响度，取自交回记录与路由表）、路由表与目标脚本位置（`rea/route-plan.md`、`rea/script-plan.md`）、已知问题（仅实际完成产物的交回记录中的 `issue`，不含未执行或失败任务）。交付后不再抽帧、不重渲。

## 不要做的事

- 不擅自加原片没有的花字、音效、配乐；配乐只有一条，铺不铺由拆解测量决定。警示语由工程链路统一加。
- 不手写配音参考音频的逐字稿（`ref_text` 和同名 `.txt` 都不写），也不手工 ffmpeg 切参考音频：窗口一律走 `voice_ref.py cut`——它按词边界取段、两端各留 0.2 秒静音（硬切的参考音频会让合成结果**每句开头先冒一段启动噪声**），逐字稿由配音工具对切出来的音频识别。
