# 视频与音频参考

参考素材用于生成新镜头，不等于直接把客户原片拼入成片。
使用用户提供或当前检索返回的可访问文件，优先放本单 `assets/`。
视频使用默认 H3，不切换模型或环境配置。

## 参考视频

每次最多 3 段，每段 2-15 秒，总长不超过 15 秒；单文件不超过 50MB，
MP4/MOV、H.264/H.265，长宽比 0.4-2.5。
工具在提交前裁窗、调整宽高到 32 的倍数、统一帧率与编码，不自行预转。
视频参考不能与首/末帧锚同镜；只有身份或首帧需求时优先用图片。

```bash
vk raw video --prompt-file "<job-dir>/assets/prompt.txt" \
  --refs "<job-dir>/assets/host.png" --video-ref "<job-dir>/assets/reference.mp4" \
  --seconds 8 --strip-video-ref-audio -o "<job-dir>/assets/referenced.mp4"
```

裸视频默认保留参考片音轨，不需要原声就加 `--strip-video-ref-audio`。
提示词按全参考指南写，见 `vk raw guide`。

## 画布

```python
from videokit.model import Shot, VideoRef

Shot(id='S01', action='The referenced woman in a grey sweater, medium close-up in a study.',
     refs=('persona:HOST',),
     video_refs=(VideoRef(asset='assets/reference.mp4', start=2, end=10,
                         role='reference', keep_audio=False),))
```

`HOST` 须在本单 `images` 中声明；路径按实际本单素材填写，不按其他工单编号猜目录。

| 字段 | 共用写法 |
|---|---|
| `asset` | 实际参考视频文件 |
| `start` / `end` | 截取窗口，不足 2 秒要加长；单段不超过 15 秒 |
| `role` | `reference`，参考动作、运镜与节奏 |
| `description` | 这段视频提供什么参考的英文说明 |
| `retention` | 默认 `fully_preserved`，不随意改语义 |
| `keep_audio` | 画布默认 `False`；明确需要参考原声时才写 `True` |

改参考素材、窗口或音轨设置后，同一画布的受影响镜头会重新生成。
保留参考原声时不要再挂其他 `audio_ref` / `tts_ref`，人声来源必须唯一。

## 动作与身份

- 动作迁移：`action` 只写人物、服装、场景与构图，把动作交参考视频，不逐拍写另一套动作。
- 复刻运镜：说明视频只提供机位、切点和节奏，新画面内容写在 `action`。
- 换人物或商品：在 `refs` 提供实际身份图、商品图，不能仅靠视频参考猜新身份。
- 只挂视频不挂图片时，人物、服装和构图可能沿用参考片，不能声称已换人。
- 窗口选完整动作单元；出片设计时长与参考窗口不是同一个参数。

## 音频参考

每段 2-15 秒，每次最多 3 段、总长不超过 15 秒，工具自动归一化音频。
对口型或对唱写 `AudioRef(asset='assets/song.wav', start=0, end=12)`。
不要同时叠参考音、对口型配音和另一条人声；音频参考不证明参考音色克隆已开放。
完整声音配置见 `vk doc voice-modes`。

## 常见问题

| 现象 | 怎么改 |
|---|---|
| 窗口不足 2 秒 | 选完整且更长的动作片段 |
| 画面变化了但声音还是原片 | 画布 `keep_audio=False`，裸命令剥掉参考音轨 |
| 动作像按文字重演 | 删除逐拍动作描述，只保留参考关系和新身份、场景 |
| 人物仍是原片的人 | 给 `refs` 加本单实际人物图 |
| 首帧和参考视频冲突 | 二选一，不混参考模式 |
| 素材审核未完成或访问失败 | 保留素材与原参数，按返回原因恢复，不改访问方式、不另存一份素材 |
