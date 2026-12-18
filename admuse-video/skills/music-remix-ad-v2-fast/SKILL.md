---
name: music-remix-ad-v2-fast
description: 音乐混剪快速版。用授权的商品原片和外部生成的原创歌曲，按实际演唱空档插入原片整句口播，可交付混音 MP3 或继续排片出视频。
---

# 音乐混剪 · 快速版

先读 [Admuse Video](../../SKILL.md)。用 `vk lookup sample --get 对口型 --json` 查看样本的画布及特效源码。使用用户提供或通过当前宿主已获授权的工具获得的素材、参考文案和歌曲。`vk asr` 会调用当前配置的转写服务；素材不能送外部服务时，使用本地提供的时间轴。

## 1. 盘点素材和参考

`J` 为本单绝对路径（用会话工单或 `vk new`），`S` 为本技能的 `scripts/` 绝对路径。从工作区根运行命令。准备 FFmpeg、已安装的 VideoKit 与 `vk fonts install` 的字体；只有准备插入口播时才需要 Demucs (`demucs` 命令、`htdemucs` 模型) 和原片转写，亦可在 `assets/src` 预放已核验的 `.asr.json` 与 `stems/htdemucs/<原片名>/vocals.wav`。

将同一商品、同一广告主的授权原片放在 `$J/assets/src/o1.mp4`、`o2.mp4` 等。不生成新人物/商品画面，不加主图卡或虚构包装。逐镜核对当前包装，剔除混淆优惠和不合规片段；负面词只能搭已核实的痛点/中性镜头。

```bash
python3 "$S/prepare.py" "$J"
python3 "$S/refpick.py" "$J" --candidates-json /path/to/authorized-references.json
python3 "$S/style.py" list
```

纯音乐版可给 `prepare.py` 加 `--no-voice`，并在 recipe 设置 `voice_mode: "off"`。盘点产物见 `assets/inv`，原片时间以镜头和口播核验记录为准。参考清单是 JSON 数组（或含 `candidates` 的对象），每项含唯一 `md5`（可用本地参考 ID）、`asr_text`，可选 `asset_name`、`advertiser_name`。只参考有权使用的表达；自己写钩子、卖点与行动号召，不照搬他人文案或本品未核实事实。

## 2. 写结构与 recipe，导出出歌输入

从 `assets/ref/candidates.md` 选结构，用对应 ID 在 `assets/ref/structure.json` 写 `{"md5":"参考ID","beats":[{"role":"hook","ref":"授权参考句"},…]}`。按原参考顺序标记 `hook / ask / pain / turn / benefit / proof / price / core / cta`。`ref` 与歌词的段落作用、证据和竞品词一起校验。

在 `assets/recipe.json` 写：

| 字段 | 内容 |
|---|---|
| `product`, `core`, `style_id` | 商品名、4–8 字核心句（原文回唱 2–3 次）、实际曲风 ID；用 `style.py pick <品类> <商品信息或歌词>` 取建议。 |
| `music_duration`, `voice_mode`, `break_targets` | 歌曲目标 62–90 秒（默认 78），裁前奏后成片 60–90 秒。`on` 插整句、`off` 不插、`auto` 按工单稳定随机。非 `off` 时可指定 2–4 处间奏目标秒数；实际长度看出歌结果。 |
| `size`, `band` | 输出竖版 `[宽,高]`（默认 `[1080,1920]`）；无原字幕时的歌词横带 `[上沿,下沿]`，默认 `[0.68,0.84]`。 |
| `approved`, `filler_shots` | 经核验的镜头 ID → `{"tag":"prod","current_packaging":true,"promo":false,"interaction":false}`，`tag` 可用 `prod/pain/neutral`。补位镜头只能来自批准列表。 |
| `facts`, `offer` | 事实 ID → `{text,evidence:[{src,a:[起秒,止秒]}],shots:[镜头ID]}`。事实用原片可核实的文字。价格或活动可选 `{text,amount,evidence_text,evidence:[{src,a}],source}`，必须是当前证据；没有就不写。 |
| `voice_pool` | 5–8 个已确认完整原句及其画面的候选 `{id,reason,claims_verified:true}`；`off` 时不用。最多取 5 句，不截、变速或重排语序。 |
| `lyrics` | 有序 `{section,text,fact,role,ref,hl}`，18–28 行、共 150–195 字、每行 5–10 字。每行挂事实，`ref` 可填参考 beats 的零基序号。末行是自然行动号召，不写无证据的优惠、效果和数字。 |

段落标签：`Verse 1 - Female Vocal - Ask`（正面钩子）或 `Verse 1 - Female Vocal`（痛点钩子）、`Pre-Chorus - Female Vocal`（转折）、`Verse 2 - Male Vocal`（事实）、`Hook - Female and Male`（核心口号、事实、可选的已核验价格、CTA）。

```bash
python3 "$S/song_build.py" "$J" --prepare
```

通过检查后，从 `assets/music/lyrics.txt` 与 `style.txt` 取出歌输入。用已授权的音乐生成工具按这份歌词出 1–2 版，或接入完全匹配该歌词的授权歌曲。歌词不含待插入口播。建议第一拍开唱、短句有节奏、给自然间奏；不为了押韵改事实。

## 3. 选歌、插口播并交付 MP3

将原始 MP3 放到 `assets/music/native/`，例如 `v1.mp3`，原文件不会改。脚本用 `vk asr` 的真实词级时间做歌词对齐；如果当前 ASR 不支持词级时间，提供实际听校的同名 `v1.plan.json`：`{"duration":78,"lines":[{"words":[{"text":"…","start":0.2,"end":0.8}]}]}`。时间单位为秒，需覆盖实际歌曲的全部演唱，不用估算时间凑空档。也可使用已核验的 `v1.asr.json`（含 `segments`）。

```bash
python3 "$S/song_build.py" "$J"
```

脚本只在实测间奏里放能装下的整句（说完留 0.06 秒），口播时压低音乐并保留原速。只裁开头前奏、不循环或拉伸凑长度。`assets/music` 下的 `song.mp3` 是裁前奏版，`mix.mp3` 是交付混音，`lines.json`、`build-report.json` 记录对齐、裁点、空档和选句。听查对齐、起唱和切入位置；没有合适整句就如实交付无插播版，不把歌词与口播互相盖住。用户只要音频，到此结束。

## 4. 可选：排片出视频

先核对将要使用的原片是否已有烧录口播字幕。无口播字幕的原片登记为 `no_subtitles`；有字幕的用获授权的无字幕同版或按 [VideoKit 字幕处理](../../docs/subtitles.md) 清理明确的解说区间，再逐段复核。保留原警示语、水印和来源标识。净版放 `assets/src/desub/<同名>.mp4`，保持画幅、帧率、帧数和原时间轴不变。在 `assets/src/desub/index.json` 登记，例如：

```json
{"o1":{"status":"no_subtitles"},"o2":{"status":"cleaned","sub_band":[0.69,0.73],"dirty":[[2.3,3.1]]}}
```

`sub_band` 可选，为原字幕位置的相对上下沿；无法核准位置则用设计带。`dirty` 可选，为复核确认仍有字幕的源片秒数区间；排片命中会报错，重新做镜头选择，不遮住不确定文字。净版几何与帧数通过脚本校验，内容时间轴仍需人工确认。

```bash
python3 "$S/finish.py" "$J"
P="$J/$(basename "$J").html"
vk preview "$P" --sheet 16 -o "$J/assets/probe/preflight.png"
vk render submit "$P" -o "$J/final.mp4"
```

按 [原生代码视频](../../docs/native-code-video.md) 检查画面、字幕位置、音轨、歌词与事实镜头，再交付 MP4 和可编辑 HTML 及相对路径素材。脚本回归：`python3 -m unittest discover -s "$S/../tests" -v`。
