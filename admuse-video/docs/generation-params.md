# 生成参数

画布里控制图片/视频生成的常用设置，以及生成走哪个供应商。字段细节用 `vk explain data GenPlan` / `AudioRef` 查。
改动这些设置后重新 submit，受影响的镜头会自动重新生成。

## 供应商配置

配置优先级是环境变量 → 用户 TOML → 内置默认值。默认用户文件为 `~/.config/admuse-video/providers.toml`（支持 `XDG_CONFIG_HOME`，`VK_PROVIDERS_FILE` 可改路径）；TokenHub key 只读环境变量，允许文件密钥的 BYO 通道才读取 TOML。
`vk providers check` 列出本地配置是否齐全，**零网络、不计费**，不验证服务可达或账号权限。完整配置、安全要求和分层验收见[BYO 接入指南](<byo-providers.md>)与[TOML 示例](<providers.example.toml>)。

### 默认：腾讯云 TokenHub（`VK_PROVIDER_MODE=tokenhub`）

首次配置和模型开通见[按需配置 TokenHub](tokenhub.md)，也可用 `vk doc tokenhub` 读取。

VideoKit 默认用 `minimax-video-h3` 生视频、`minimax-image-h3` 生图和 `minimax-speech-2.8-hd` 配音。混元 Image 3.5（`hy-image-v3.5-preview`）可通过 `vk raw image --model hy-image-v3.5-preview` 或画布的 `ImageSpec(model="hy-image-v3.5-preview")` 直接调用。用 `TOKENHUB_IMAGE_MODEL` 设置默认生图模型。

视频、内置生图和配音可以分别用 `TOKENHUB_VIDEO_MODEL`、`TOKENHUB_IMAGE_MODEL` 和 `TOKENHUB_TTS_MODEL` 覆盖默认模型。VideoKit 会将生成结果下载到本单。

模型联通和参考图验收用[单次生成](raw-generation.md)。

### 用 Agent 宿主自带的生成工具（Codex、MCP）

不想配任何生成密钥时，可以让宿主自己的工具出图，再交给画布使用：

- **Codex 等自带生图生视频的宿主**：用宿主的生图工具把参考图（人物、场景、商品）存到本单 `assets/`，
  画布里直接写相对路径（`refs=('assets/host.png',)`、`look_ref='assets/host.png'`）。这类图当普通文件引用，不计入生成记录。
- **想让这张图像生成结果一样可回退、可换版**：`vk adopt <画布.py> --images <图片名>=assets/x.png`
  把它采纳为该图片槽位的一个版本，之后 `vk takes` / `vk pick` 照常可用；镜头视频同理（去掉 `--images`，写镜头 id）。
- **MCP 生成服务**：任何能把图片/视频写成本地文件的 MCP 工具都可以这样接入，`vk` 不需要知道它的存在。
  `vk` 本身是普通命令行，也可以被包成 MCP 工具给其他宿主调用（每个子命令对应一个工具，参数原样透传）。

只做渲染（全部素材已在本地，或原生 HTML 页面）不需要任何密钥。

### 自带密钥（BYO）

各通道独立配置。内置 vendor BYO 用 `VK_PROVIDER_MODE=byo`，不设 `VK_BYO_PROVIDER` / `[byo] provider`。默认图片为 OpenAI 兼容 `gpt-image-1`（可由 `OPENAI_IMAGE_MODEL` 覆盖），默认视频为方舟 `sd25`。配音单独选择引擎，已有 TokenHub key 时可显式选择 TokenHub 模型。识别服务见[语音转写](asr.md)。

临时 RPC bundle 需额外设置 `VK_BYO_PROVIDER=rpc`（或 TOML `mode='byo'`、`[byo] provider='rpc'`），并配置 `VK_RPC_URL` / `VK_RPC_TOKEN`（或 `[rpc] base_url` / `vk_rpc_token`）。此时默认图片为 `GPT-Image-2.5-Flare`，视频为 `h3`。Qwen3 配音参数见[单次生成](raw-generation.md#配音)，配置、限制与四模型烟测见[BYO 接入指南](byo-providers.md)。

| 通道 | 环境变量 | 画布/命令里怎么选 |
|---|---|---|
| Seedance 视频（火山方舟） | `ARK_API_KEY`，可选 `ARK_BASE_URL`、`ARK_SEEDANCE_MODEL`、`ARK_SEEDANCE_FAST_MODEL`（填你的接入点或模型 ID） | `GenPlan(backend='sd25')` / `'sd20-fast'`；`vk raw video --backend sd25` |
| 可灵生图 | `KLING_ACCESS_KEY`、`KLING_SECRET_KEY`，可选 `KLING_BASE_URL` | `ImageSpec(model='kling-v2-1')`；`vk raw image --model kling-v2-1` |
| OpenAI 兼容生图 | `OPENAI_API_KEY`，可选 `OPENAI_BASE_URL`、`OPENAI_IMAGE_MODEL`（默认 `gpt-image-1`） | `ImageSpec(model='gpt-image-1')` |
| 火山 TTS | `VOLC_TTS_APPID`、`VOLC_TTS_TOKEN`，可选 `VOLC_TTS_CLUSTER` | `Voice(engine='volcano', voice_type=<火山音色ID>)`，或 `VK_TTS_ENGINE=volcano` |

参考媒体传输取决于 adapter：RPC 的本地图片/视频/音频参考可转成 data URL；方舟视频的音频/视频参考要求公网 HTTP(S) URL，不能一概认为所有通道都接受 base64。

`VK_DEFAULT_IMAGE_MODEL` / `VK_DEFAULT_VIDEO_MODEL` 可改默认图片/视频模型。

## 生成模型

省略模型参数时，画布和裸生成沿用当前环境默认值。用 `vk capabilities` 查看可用模型，用 `vk raw image --dry-run` 或 `vk raw video --dry-run` 检查请求参数。

## 图片尺寸

`ImageSpec.size` 与 `vk raw image --size` 都写 `宽x高`。优先使用下表的尺寸；
`minimax-image-h3` 要求面积不小于 655,360 像素、宽高比在 1:3 到 3:1 之间，太小的尺寸会自动等比放大。

| 比例 | 尺寸 | 典型用途 |
|---|---|---|
| 9:16 | `768x1376` | 竖屏场景图、单人首帧、竖版插画（默认） |
| 16:9 | `1376x768` | 横屏全景、俯视 45° 对位锁图 |
| 1:1 | `1024x1024` | 方图、表情包、商品平铺 |
| 3:4 | `896x1184` | 竖版海报式构图 |
| 4:3 | `1184x896` | 横版插图 |
| 2:3 | `832x1264` | 竖版双拼/多联图 |
| 3:2 | `1264x832` | 横版双联定妆卡（大脸+半身） |
| 4:5 | `912x1152` | 竖版信息流图 |
| 5:4 | `1152x912` | 横版方偏横图 |
| 21:9 | `1568x672` | 电影宽幅 |

- 已有素材用 `ImageSpec(file=...)` 原样复用，不重复生成。
- `quality` 默认 `high`。

## 商品图参考

商品图用 `ImageSpec(kind='prop', file='assets/product.png')` 声明，
只展示参考图中存在的包装与内容物形态。已有图写 `file`，新图的图生图参考写 `refs`。

要统一改所有参考图的缩放，写 `GenPlan.ref_scale=<正数>`（1.0 = 不缩小，大于 1 = 放大）。

## 用音频对口型 / 对唱

把已有音频（歌曲、广告歌片段）交给 H3，模型**原样用这段音频作本段音轨**，人物跟着对口型演唱。仅 H3 支持。

- 整单默认：`GenPlan(audio_ref=AudioRef(asset='assets/song.wav', start=0, end=14.5))`。素材放本单 `assets/`。
- 逐镜覆盖：`Shot(audio_ref=AudioRef(…))`。歌曲按乐句切成不超过 15 秒的段，每镜唱一段；窗口长度要接近本镜时长（差超过 0.6 秒会警告）。
- 用了音频参考的镜头不能再用配音参考（`tts_ref`），也不再挂角色的声音参考——音色以歌曲为准。
- 提示词里的音频声明会自动补上。要完全手写提示词时，用 `PromptBook(declaration='off')` + `Shot(prompt=…)`。

拿现成**视频**当参考见 `vk doc video-reference`。
