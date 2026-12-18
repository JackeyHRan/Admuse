---
name: clip-replica
description: 将参考视频拆为镜头、对白、字幕和特效，再用 VideoKit 重建为可编辑画布并渲染。适用于拆片、参考片改编和逐镜复刻。
---

# 拆片复刻

把一条参考片拆成镜头、声音和后期层，再重建为可渲染、可继续修改的 VideoKit 画布。使用会话绑定的工单，或运行 `vk new` 建单。以下命令从工作区根执行，`source` 是用户提供的本地参考片，`job_dir` 是实际工单目录。

## 拆解参考片

先运行 `mkdir -p "$job_dir/assets/reference"`。有对白时按 `vk doc asr` 复用已有转写或调用当前会话可用的工具，再对照原片核对文本和说话人。使用已配置的 VideoKit 转写服务时，可运行：

```sh
vk asr "$source" -o "$job_dir/assets/reference/source.asr.json"
```

用 FFmpeg 提取开头帧和候选切点，按日志中的 `pts_time` 回看原片，确认每镜的入点、出点、主体动作、构图、声音和叠加层。快速运动、闪白和渐变要回看片段确认。

```sh
ffmpeg -hide_banner -nostdin -n -i "$source" -an \
  -vf "select='eq(n,0)+gt(scene,0.30)',showinfo,scale=480:-2" -fps_mode vfr \
  "$job_dir/assets/reference/candidate-%04d.jpg" \
  2>"$job_dir/assets/reference/scene-candidates.log"
```

## 重建和验收

1. 用 `vk lookup sample` 找相近结构，再参考 `vk doc canvas` 按拆解结果建画布。把底片、字幕、花字、插片、BGM 和音效分开写，方便下一版单独调整。
2. 按确认的切点排 `Cut.duration`，将短镜合并成 4–15 秒的生成段。按用户指定的规格交付，未指定时沿用原片画幅。需要核对商品外观时，可从用户提供且可复用的原片提取商品参考图。其他参考图按需要准备。
3. 跟对白走的字幕和效果用新素材的 ASR 时间戳绑定，例如 `word('S01', '关键词')`。纯视觉事件用 `shot_at('S01', 'start')` 等镜头锚点。原片 ASR 提供台词和节奏参考，新素材 ASR 决定成片里实际触发的时间。
4. 按 `vk doc canvas` 的「从建单到交付」检查、生成和渲染。仅改后期时复用已有镜头。用编译摘要对照参考片时长，交付画布、素材和 MP4。要从这版继续做新视频，可在 Studio 成片卡使用「添加至样本」。
