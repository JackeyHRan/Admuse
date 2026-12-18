# 语音转写（ASR）

转写已有音视频的对白、旁白或采访，给字幕、复刻和跟词动效提供时间戳。先复用与当前音轨匹配的转写结果，再使用会话里已可调用且能满足精度要求的转写工具。需要 VideoKit 的转写 JSON 时，可使用已配置的 `vk asr` 服务。

## 转写文件或画布镜头

```bash
vk asr ./source.mp4 -o ./source.asr.json
vk asr ./canvas.py S01
```

| 输入 | 默认行为 |
|---|---|
| 本地音频或视频 | 输出到源文件同目录，如 `source.asr.json`。用 `-o` 指定其他位置。 |
| 公共 HTTP(S) 音视频 URL | 下载并提取音轨，输出到缓存目录。要留在工单里时用 `-o` 指定路径。 |
| Python 画布 | 点名镜头时转写指定镜头，省略镜头号时处理画布中的口播镜头。结果随直引镜头的工作目录或当前 take 保存，以命令打印的路径为准。 |

文件或 URL 模式用 `-o`，画布模式用镜头号。多语言画布在 `Project.lang` 选口播语种。Studio 的录音转写使用服务进程选定的 ASR 后端。

## 选择转写服务

单次命令用 `--provider` 指定服务，CLI 和 Studio 进程可用 `VK_ASR_PROVIDER` 设置默认服务。两者均未指定时，显式启用的 BYO RPC 使用 `qwen3`，其他情况下 VideoKit CLI 默认使用 `tokenhub`。普通 vendor BYO 的图片、视频配置与 ASR 选择各自生效。用 `vk capabilities` 和 `vk providers check` 查看本地配置。

| 服务 | 时间戳和说话人 | 配置 |
|---|---|---|
| `tokenhub`（混元 `hy-asr-3.0-preview`） | 服务返回句级时间戳，VideoKit 在句内估算逐字时间。说话人字段不可用。 | [按需配置 TokenHub](tokenhub.md#tokenhub-语音识别) |
| `tencent`（腾讯云录音文件识别极速版） | 可使用服务返回的词级时间。中文引擎 `16k_zh` / `16k_zh_large` 支持用 `--speaker-mode on` 请求说话人分组。 | [BYO 通道配置](byo-providers.md) |
| `qwen3`（BYO Source RPC） | 使用网关返回的句级和词级时间。说话人字段不可用。 | [BYO RPC 配置](byo-providers.md) |

已配置腾讯极速版并需要中文说话人分组时，可用 `vk asr ./source.mp4 --provider tencent --speaker-mode on`。分组编号用于区分声音，人物身份和逐句归属以回听、回看确认。

## 使用转写结果

- 通读对白或生成分句字幕用 `text` 和 `sentences`。跟词高亮、花字和卡点用 `segments`。句子和词的 `start` / `end` 单位为秒。混元的估算时间标为 `timing_granularity: estimated_character`，需要更精确的逐词落点时优先用真实词级时间。
- 复刻时用参考片转写拆对白和节奏。对齐新镜头字幕或 `word('S01', '关键词')` 时，使用新镜头实际音轨的时间戳。原位字幕检测只使用与输入文件同一时间轴的结果，片段从 0 秒开始。见[画布](canvas.md#时间与声音)和[字幕处理](subtitles.md)。
- 宿主工具的结果另存到本单，核对文本和时间轴。需要给画布采纳时，将字段整理为 VideoKit 可读的 `text`、`sentences` 与 `segments`。用 `vk adopt` 导入 `source.mp4` 时，会一并采纳同目录的 `source.asr.json`。只有全文的转写可用于校对和拆解，精确跟词还需要时间戳。

## 复用与排查

- `vk asr` 默认复用已有输出。音轨变了、需要换服务或要重新分组时，文件模式可换输出路径，或用 `--force` 重新识别。重新识别会调用选定服务。
- 没有音轨但确实需要转写时，换成带声版本。时间对不上时，核对转写对应的是原片、已裁片段还是换过的音轨。遇到大小限制时先截取要处理的区间。
- 识别与文案不一致时回听确认，重点核对人名、产品名、价格和单位。配音已合成时保留音频，只补做转写核验。配音选项见[单次生成](raw-generation.md#配音)。
