# 单次生成

单张图、单段视频或单句配音用 `vk raw` / `vk tts`，不必建画布。
提示词原样提交。下方每条生成命令都是独立的计费请求。
视频和图片使用当前环境默认模型（TokenHub 默认 H3；vendor BYO 默认视频 `sd25`、图片 `gpt-image-1`；显式 RPC bundle 默认视频 `h3`、图片 `GPT-Image-2.5-Flare`），可省略模型参数；
要确认实际用的是哪个模型，看 `vk capabilities` 或 `vk raw image --dry-run`。
作品与素材写本单 `assets/`；`<job-dir>` 使用当前会话绑定目录，未绑定时由 `vk new` 创建。

## 图片

```bash
vk raw image --prompt "A clear bottle with a yellow lid and red strap." -o "<job-dir>/assets/bottle.png"
vk raw image --refs "<job-dir>/assets/bottle.png" --size 1024x1024 \
  --prompt "Keep the bottle and change the background to blue." -o "<job-dir>/assets/bottle-blue.png"
```

`--refs` 给编辑参考图，默认请求尺寸是 `768x1376`，其他比例见 `vk doc generation-params`。
实际输出规格由默认模型决定；不擅自提高预算，不根据另一环境的示例换型号。
已有图直接引用，不重新生成。

## 视频

```bash
vk raw video --seconds 5 --prompt "A clear bottle turning slowly on a white stand." \
  -o "<job-dir>/assets/bottle-text.mp4"
vk raw video --seconds 5 --refs "<job-dir>/assets/bottle.png" \
  --prompt "The bottle in <Picture 1> turns slowly on a white stand." -o "<job-dir>/assets/bottle-ref.mp4"
vk raw video --prompt-file "<job-dir>/assets/video-prompt.txt" --seconds 8 \
  --first-frame "<job-dir>/assets/first.png" -o "<job-dir>/assets/first-frame.mp4"
vk raw video --prompt-file "<job-dir>/assets/video-prompt.txt" --seconds 8 \
  --video-ref "<job-dir>/assets/reference.mp4" --strip-video-ref-audio \
  -o "<job-dir>/assets/referenced.mp4"
```

- `--seconds` 不超过 15 秒，`--aspect` 默认 9:16。
- 视频默认值按 provider 配置：TokenHub 为 `h3`，内置 vendor BYO 为 `sd25`，显式 RPC bundle 为 RPC `h3`。方舟可显式 `--backend sd25` / `--backend sd20-fast`；接入与覆盖变量见[BYO 指南](<byo-providers.md>)。
- 文本可用 `--prompt` 或 `--prompt-file`，后者适合完整多段提示词。
- 图片参考用 `--refs`，首/末帧用 `--first-frame` / `--last-frame`，视频参考用 `--video-ref`。
- `--refs` 提供主体外观等参考，模型仍可能改变商品比例和细节。要以指定图片起镜，用 `--first-frame`，并实际核对首帧和后续镜头。首/末帧模式与普通参考模式各自下单。视频参考的窗口与规格见 `vk doc video-reference`。
- 裸视频参考默认保留音轨；不需要原声加 `--strip-video-ref-audio`，避免原声覆盖新台词。
- 音频参考用 `--audio-ref`，明确它提供台词、音色或节奏，不叠相互冲突的人声来源。
- `--dry-run` 只打印提示词、解析出的模型与参数，不创建生成任务。
- 命令同步等待，`--max-wait` 控制等待时限；中断或结果未知先查询原任务，不换参数盲重下单。

## 配音

默认走 TokenHub 的 MiniMax 语音（`--engine minimax`，音色 ID 用 MiniMax 的 voice_id，如 `female-shaonv`）；
自带火山密钥时用 `--engine volcano` 配火山音色 ID：

```bash
vk tts --voice-type "<MiniMax voice_id>" --text "您好，欢迎体验我们的新品。" \
  -o "<job-dir>/assets/voice.wav"
vk tts --engine volcano --voice-type "<火山音色ID>" --text "您好，欢迎体验我们的新品。" \
  -o "<job-dir>/assets/voice.wav"
```

用现有火山语音配置时显式指定 `--engine volcano`，或设置 `VK_TTS_ENGINE=volcano`。显式 RPC bundle 的 Qwen3 配音可用本地参考音频与准确逐字稿：

```bash
vk tts --engine qwen3 --ref ./local.wav --ref-text "参考音频的准确逐字稿。" \
  --text "您好，欢迎体验我们的新品。" --no-verify -o "<job-dir>/assets/qwen3.wav"
```

Qwen3 **仅支持裸 TTS / Studio 中同样命令的本地 `--ref` 文件**，不支持画布 `Voice(engine='qwen3')`、`--voice` 人设库查找。逐字稿可用 `--ref-text` 或参考音频同名 `.txt`，不隐式转写参考音频；不支持 `--speed`，需要变速用 `--atempo`（0.8–1.25）。RPC 配置、非计费 health/discovery 与四模型真实烟测见[BYO 指南](byo-providers.md)。

配置了 ASR 时默认回读核对。单独验收配音可加 `--no-verify`，需要核验现有音频时见[语音转写](asr.md)。
RPC 失败不会静默付费 fallback；POST 结果未知不自动重发，H3 查询和下载保持原任务的同一 endpoint。

## 提示词

写视频提示词前读 `vk raw guide`。摘要不够时只读对应一篇：

- 文本、首帧或首尾帧：`vk doc h3/VIDEO_PROMPT_WRITING_GUIDE_base_en.md`。
- 多媒体全参考：`vk doc h3/VIDEO_PROMPT_WRITING_GUIDE_ref_en.md`。

用英文描述画面、人物与声音，台词按指南写在 `<d>[Chinese] ...</d>`；
正向写画面里有什么，不堆否定词。全参考中图片、视频、音频编号各自一致，不混用。
单次素材不包含正式画布的字幕、混音与特效编排；要交付完整作品回 `vk doc canvas`。
