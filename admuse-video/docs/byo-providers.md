# 自带供应商（BYO）接入

本指南适用于通过 VideoKit 调用自有供应商账号或兼容网关。会话已挂载的生成工具可以直接产出本地文件，交给 VideoKit 使用。只渲染本地素材无需供应商凭据。
本页说明供应商配置、Source RPC 适配器的适用范围，以及扩展供应商时的开发约定。
选择 TokenHub 时见[按需配置 TokenHub](tokenhub.md)，画布参数见[生成参数](generation-params.md)，裸生成见[单次生成](raw-generation.md)。

## 1. 选择模式与 provider

### Source RPC 适配器

必须同时选择 BYO 模式和 RPC provider；仅配置 URL/token 不会切换生成通道：

```bash
export VK_PROVIDER_MODE=byo
export VK_BYO_PROVIDER=rpc
export VK_RPC_URL='https://rpc.example.invalid'  # 替换为你有权访问的网关
read -r -s -p 'Enter RPC credential ' VK_RPC_TOKEN; printf '\n'
export VK_RPC_TOKEN
vk providers check
```

`rpc.example.invalid` 是不可连接的文档占位域名。RPC base URL 不带用户名、密码、query 或 fragment；token 独立传入，不能写进 URL。
此适配器要求网关实现 Source RPC 协议；仅兼容 OpenAI API 的网关不适用。

也可以使用 TOML（两种配置方式等价）：

```toml
mode = 'byo'

[byo]
provider = 'rpc'

[rpc]
base_url = 'https://rpc.example.invalid'
vk_rpc_token = 'your-rpc-token'
```

配置读取顺序是 **环境变量 → 用户 TOML → 内置默认值**。默认位置为 `$XDG_CONFIG_HOME/admuse-video/providers.toml`，未设 `XDG_CONFIG_HOME` 时为 `~/.config/admuse-video/providers.toml`；`VK_PROVIDERS_FILE` 可指定另一份用户文件。
可从[安全配置示例](<providers.example.toml>)复制后替换占位值：

```bash
mkdir -p "$HOME/.config/admuse-video"
cp admuse-video/docs/providers.example.toml "$HOME/.config/admuse-video/providers.toml"
chmod 600 "$HOME/.config/admuse-video/providers.toml"
# 编辑用户文件，填入自己的 URL/token；不要修改或提交仓库示例中的真实凭证。
```

有密钥的用户文件必须 `chmod 600`，不要提交到 Git、复制到样本或发给 agent 的公共日志。RPC 支持 TOML 的 `vk_rpc_token`（或 `VK_RPC_TOKEN`）键；TokenHub 的 `TOKENHUB_API_KEY_PERSONAL` **只读环境变量**，不接受 TOML 密钥。
环境变量会覆盖文件，切换配置前检查并清理旧的 `VK_PROVIDER_MODE`、`VK_BYO_PROVIDER` 和模型覆盖变量。

### Studio 的 RPC 桥接（可选）

在启动 Studio 的宿主 shell 中设置相同的 `VK_PROVIDER_MODE=byo`、`VK_BYO_PROVIDER=rpc`，并提供用户 TOML 或 `VK_RPC_URL` / `VK_RPC_TOKEN` 即可复用 BYO 配置。没有单独的 Studio RPC 配置时，宿主桥接通过通用 `bridge_connection()` 获取连接；无需再重复配置 `STUDIO_RPC_URL` / `STUDIO_RPC_TOKEN`。已有单独 Studio RPC 配置时优先使用它；不要混留不完整或指向另一网关的旧配置。

从仓库根安装 Unix socket 桥接的可选依赖：

```bash
pip install -e './admuse-video[rpc]'
```

**纯 CLI HTTP(S) RPC 直连不需要 `rpc` extra**；只有经 Studio Unix socket 桥接时需要 `requests-unixsocket`。Studio 启动本身仍按[项目 README](<../../README.md>)准备服务器与前端依赖。

沙箱 worker 只接收 provider 选择、默认模型与逻辑 RPC URL 等非密钥配置；RPC token 留在宿主，由宿主桥转发请求，不复制进 worker 环境或沙箱内的用户 TOML。worker 的本地 `vk providers check` 可识别 `VK_SERVICE_SOCKET` 并显示 `studio-rpc-bridge` 已配置；这只说明本地桥接配置存在，不保证 socket 可连、远端可达或服务授权有效，仍需分层验收。不要手工伪造该变量来绕过缺失配置检查。

### 内置 vendor BYO（不选 bundle）

使用 `VK_PROVIDER_MODE=byo`，**不设置 `VK_BYO_PROVIDER`，并删除 TOML 的 `[byo] provider`**，即可直接用内置供应商通道。各通道独立配置，未配置的通道不可用。

| 通道 | 必需环境变量（TOML 可用同名小写键） | 选择方式 |
|---|---|---|
| OpenAI 兼容图片 | `OPENAI_API_KEY`；可选 `OPENAI_BASE_URL`、`OPENAI_IMAGE_MODEL` | 默认 `gpt-image-1`；`vk raw image --model gpt-image-1` |
| Seedance / 火山方舟视频 | `ARK_API_KEY`；可选 `ARK_BASE_URL`、`ARK_SEEDANCE_MODEL`、`ARK_SEEDANCE_FAST_MODEL` | 默认 `sd25`；可显式 `--backend sd25` / `sd20-fast` |
| 可灵图片 | `KLING_ACCESS_KEY`、`KLING_SECRET_KEY`；可选 `KLING_BASE_URL` | `--model kling-v2-1` |
| 火山 TTS | `VOLC_TTS_APPID`、`VOLC_TTS_TOKEN`；可选 `VOLC_TTS_URL`、`VOLC_TTS_CLUSTER` | 显式 `vk tts --engine volcano --voice-type <音色ID>` |
| 腾讯极速 ASR | `TENCENTCLOUD_SECRET_ID`、`TENCENTCLOUD_SECRET_KEY`、`TENCENT_ASR_APPID`；可选 `TENCENT_ASR_URL` | 显式 `vk asr --provider tencent <媒体>` |

非密钥 URL 的 TOML 键统一为对应通道的 `base_url`；模型及其他配置键见[示例](<providers.example.toml>)。
火山 TTS 可用 `--engine volcano` 或 `VK_TTS_ENGINE=volcano` 选择。ASR 按[语音转写](asr.md#选择转写服务)选择服务。
显式选择 TokenHub 模型仍要求 TokenHub key，这是主动选通道，不是失败后的自动 fallback。

## 2. RPC 默认模型与 Qwen3 限制

在 `VK_PROVIDER_MODE=byo` 且 `VK_BYO_PROVIDER=rpc` 下，没有额外覆盖时：

| 功能 | 默认 / 显式选择 | Source RPC discovery 名称 |
|---|---|---|
| 图片 | `GPT-Image-2.5-Flare` | `nextoken` |
| 视频 | `h3`（MiniMax H3） | `h3` |
| ASR | `qwen3`，用法见[语音转写](asr.md) | `qwen3asr` |
| TTS | **必须显式 `--engine qwen3 --ref local.wav --ref-text '逐字稿'`** | `qwen3tts` |

Flare 接受大小写别名（如 `gpt-image-2.5-flare`），RPC 图片 adapter 提交时统一规范为 `GPT-Image-2.5-Flare`。
画布省略 `ImageSpec.model` / `GenPlan.backend` 与裸生成省略模型参数时，都沿用当前部署的图片/视频默认值；vendor BYO 为 `gpt-image-1` / `sd25`，RPC 为 `GPT-Image-2.5-Flare` / `h3`。
`VK_DEFAULT_IMAGE_MODEL` / `VK_DEFAULT_VIDEO_MODEL` 可覆盖图片/视频默认值，TOML 对应当前模式的 `[byo]` 或 `[tokenhub]` 下 `default_image_model` / `default_video_model`。用 `vk capabilities` 查看当前模型和能力。

**Qwen3 TTS 当前仅支持裸 TTS，以及 Studio 中执行相同裸命令、读取本地参考音频的用法。**

- 推荐提供有权使用的本地参考音频 `--ref local.wav` 与准确逐字稿 `--ref-text`。省略逐字稿时只读取参考音频同名 `.txt`，不会隐式调用 ASR。
- **不支持画布 `Voice(engine='qwen3')`，不支持 `--voice` 人设库自动查找/复刻。** 人设参考应先导出为本地文件，再用 `--ref`；Studio 中路径必须是执行环境可读的本地文件，不是浏览器电脑上的路径。
- 不支持引擎内 `--speed`（必须保持默认 1）；需要调整输出速度使用 `--atempo`，范围 `0.8–1.25`，由本地 FFmpeg 后处理。
- 默认合成后会调用 Qwen3 ASR 回读。独立验收 TTS 时加 `--no-verify`，需要补做回读时按[语音转写](asr.md)处理现有音频。

## 3. 分层验收：本地检查、非计费查询、真实烟测

### 本地检查（零网络）

```bash
vk providers check
vk capabilities
vk raw image --dry-run --prompt 'A red ceramic cup on a white table.'
vk raw video --dry-run --seconds 3 --prompt 'A red ceramic cup on a white table, static camera.'
```

`vk providers check` **只读取环境变量/TOML，零网络、零计费**；显示 configured 仅说明必需配置存在，不保证网关可达、token 有效、实例空闲或服务已开通。`--dry-run` 不创建生成任务。

### Health / discovery（联网，但不提交计费生成）

以下是网关 GET 查询，不是 `vk providers check` 的行为。配置 TOML 的用户需另为当前 shell 设置 `VK_RPC_URL` / `VK_RPC_TOKEN` 才能直接执行这些 curl 命令；不要把真实 token 粘进命令或截图。

```bash
curl --fail --silent --show-error --max-time 30 \
  -H "Authorization: Bearer ${VK_RPC_TOKEN:?set VK_RPC_TOKEN}" \
  "${VK_RPC_URL:?set VK_RPC_URL}/health"
for provider in h3 nextoken qwen3asr qwen3tts; do
  curl --fail --silent --show-error --max-time 30 \
    -H "Authorization: Bearer ${VK_RPC_TOKEN:?set VK_RPC_TOKEN}" \
    "${VK_RPC_URL:?set VK_RPC_URL}/v1/providers/$provider"
done
```

Health 仅确认网关状态；discovery 应返回对应 provider 的非空 `endpoints`。这些 health/discovery 查询不提交模型生成、不是付费烟测；仍需网关自身允许访问。

### 四模型真实 CLI 烟测（事先确认预算）

以下会真实提交图片、视频、TTS 与 ASR 请求，可能计费。先完成配置与非计费检查，使用新的输出目录；不要自动批量循环或反复 `--force`。

```bash
mkdir -p ./byo-smoke
vk raw image --model GPT-Image-2.5-Flare --size 1024x1024 \
  --prompt 'A red ceramic cup on a white table.' -o ./byo-smoke/flare.png
vk raw video --backend h3 --seconds 3 --aspect 9:16 \
  --prompt 'A red ceramic cup on a white table, static camera, soft daylight.' \
  -o ./byo-smoke/h3.mp4
# local.wav 是你准备的本地参考音频，逐字稿必须与其内容一致。
vk tts --engine qwen3 --ref ./local.wav --ref-text '这是参考音频的准确逐字稿。' \
  --text '您好，欢迎体验我们的新品。' --no-verify -o ./byo-smoke/qwen3.wav
vk asr ./byo-smoke/qwen3.wav --provider qwen3 -o ./byo-smoke/qwen3.asr.json
```

验收实际图片、视频、WAV 与转写，不以退出码或发现列表代替成品检查。ASR 输出含句/词时间戳；核对转写文本、时长和时间戳顺序。
失败按错误修配置/服务，**不会静默切到另一个付费 provider**。POST 超时、连接断开或 5xx 可能意味着已接单：结果未知时不自动重发，不能为“试一下”盲重下单。明确忙碌拒绝与结果未知是两种情况。
H3 提交后保存 task id 和 endpoint；状态查询与内容下载必须使用**同一 endpoint**，不能重新 discovery 后把原 task id 发到其他实例。优先保留并使用本地任务台账/提交回执定位原任务。

## 4. 开发新的可选 provider

注册入口是[BYO registry](<../videokit/providers/byo.py>) 的 `BUNDLES`（名称 → 独立 adapter 模块路径）。[RPC adapter](<../videokit/providers/rpc.py>) 是当前例子；协议和服务专属细节留在 adapter，不塞进核心 pipeline。

1. 新建独立 adapter，提供静态 metadata：`CHANNEL`（可构造 `ChannelSpec` 的 name/label/key_envs/url_env 等）、`DEFAULTS`、`IMAGE_MODELS`、`VIDEO_MODELS`；音频功能提供 `ASR_NAMES` / `TTS_NAMES`，能力声明提供 `CAPABILITIES`。无相关模型时用空集合/序列；`DEFAULTS` 不必强设未实现的功能。
2. 按功能提供 hooks：`image_backend(model, **kwargs)` / `video_backend(model, **kwargs)`，不处理的 model 返回 `None`；ASR 提供 `asr_segments(...)`；裸 TTS 提供 `tts_cli(args)`。后端遵循已有 submit/status/fetch 与 `Job` 契约，提交返回可持久化 task/endpoint，区分 `BackendBusy`、`BackendError`、`SubmissionUnknown`。
3. 在 `BUNDLES` 注册一次。通用层通过 `selected()`、`default()`、`backend()`、`catalog()`、`asr_adapter()`、`tts_cli()`、`capabilities()` 接入；`channels()` 将 metadata 注册到配置。CLI 的 ASR/TTS 可选名称由 registry 汇集。
4. 可选本地/宿主 transport hooks：`channel_status()` 返回本地检查 metadata（如 `missing`、`base_url`），不得做远程探测；`worker_environment()` 返回可安全传给 worker 的非密钥设置；`bridge_connection()` 仅在宿主调用，必要时返回 `(URL, token)`，**不得把返回值透传进 worker**。通用 registry 和 Studio 已消费这些 hooks，不需要为 RPC 在核心写分支。
5. 后端可提供 `receipt_context()`，把 bundle / 逻辑网关等非密钥身份纳入提交缓存与回执，避免换网关时错误复用旧结果或任务。RPC 使用 bundle 与逻辑 base URL；经过 socket 时仍保留逻辑 URL 身份，不以临时 socket 路径代替。不要把 token 放进回执/缓存身份。
6. 导入必须无网络、无凭证读取或依赖环境的默认值计算。地址和密钥由用户配置；不要嵌入真实服务地址、内部 SDK、凭证或自动付费 fallback。加独立 adapter 测试与公开示例，验证本地 check 零网络、密钥不传 worker 和未知 POST 不重发。

当前视频公共入口仍限定 `h3` / `sd25` / `sd20-fast`；新视频别名如需扩大 CLI/画布支持，应做通用契约扩展，不能只在 metadata 声明后就声称任意名称可用。当前音频 hooks 不等于任意画布 `Voice` 引擎扩展，需明确支持范围。

### 移除临时 RPC provider

取消 `BUNDLES` 的 `rpc` 注册，删除独立 RPC adapter，并同步删除/修订本页、[TOML 示例](<providers.example.toml>)、相应交叉链接与 RPC 专属测试。用户清理自己的 `[byo] provider='rpc'` / `[rpc]` 与环境变量。
核心配置、默认值、registry 调用和 pipeline 无需 RPC-specific 改动；不要残留指向已删除 provider 的默认设置或文档承诺。
用户任务回执与媒体是历史资产，移除 adapter 不应顺带删除它们。

返回[文档目录](<index.md>)。
