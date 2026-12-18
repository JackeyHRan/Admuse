# 声音来源模式

声音来源是逐镜属性，一部片可以混用原声、配音、对口型与静音。台词只写 `Shot.text` / `Cut.text`。
画布的配音与识别沿用当前环境配置。
预置音色从当前环境音色目录取真实 ID，声音描述与人设编号不能代替音色 ID。

## 四种模式

| `voice` | 人声来源 | 时间轴 | 用途 |
|---|---|---|---|
| `native` | 视频模型生成 | 视频实测时长 | 人物原声口播 |
| `tts_broll` | 独立合成配音 | 配音实测时长 | 空镜、动画加旁白 |
| `tts_ref` | 配音作为视频生成参考，成片用生成视频音轨 | 视频实测时长 | 仅数字人 |
| `silent` | 无人声 | 视频时长 | 空镜或叠窗素材 |

口播不写 `voice` 默认 `native`；无台词的 B-roll、空镜默认 `silent`。
新单旁白写 `tts_broll`，不写片级声音默认值。是否显示人物与是否有旁白是独立配置。

```python
from videokit.model import Project, Shot, Voice

PROJECT = Project(title='一个好主意',
    voices=[Voice(key='host', voice_type='<当前音色目录的实际ID>')],
    shots=[
        Shot(id='A', text='<text>', action='The host speaks to camera.', voice='native'),
        Shot(id='B', kind='broll', voice='tts_broll', text='再看看这个细节。',
             prompt='A close-up of an open notebook on a desk.'),
        Shot(id='C', text='<text>', action='The host smiles to camera.', voice='tts_ref'),
    ])
```

`Voice.key` 对应说话人；多人时用 `Cut.speaker`，只有一个音色时可省略。
合成的台词、音色与参考必须一致，不能仅凭素材有参考音就推断音色克隆已开放。

## 对口型

仅在数字人类视频时采用 `tts_ref` 先合成台词音频，再作为音频参考生成视频；成片保留生成视频音轨，不另叠一遍配音。

歌曲对口型按完整乐句分成不超过 15 秒的段落，在画布里用 `AudioRef(asset=..., start=..., end=...)` 引用音频窗口。

## 配音与排轴

- `tts_broll` 的画面静音，台词不进入视频提示词，由配音时长决定窗口。
- 有多个 `cuts` 时逐句合成与测量；音色、台词、速度和响度参数未变则复用。
- 台词、音色或速度变化后重新提交同一画布，受影响配音会更新；字幕高亮不重合成。
- 不删 WAV、不改句子编号或手工增益来刷新结果。
- 配音成品可单独回听。识别回读未完成或文案有差异时，保留音频，按[语音转写](asr.md#复用与排查)核验。

## 同期声与响度

原声与对口型镜头使用视频音轨。素材自带音轨的取舍按画面来源分两类：

- **直引的外部素材**（客户原片、实拍片、网址或本单视频文件）：跟这一镜的 `mute` 走，
  不写就保留原声，写 `mute=True` 才丢——引用了原片就带着它的原声，这是默认行为；
- **模型生成的画面**（空镜、B-roll）：默认静音，要现场环境声、动作声时写
  `AudioPlan(keep_source_audio=True)`，电平由 `source_audio_dbfs` 控制。

`AudioPlan(keep_source_audio=False)` 是显式全关：连外部素材的原声也不要（把对标/竞品素材
当无声画面用时写它，或逐镜写 `mute=True`）。静态图片没有同期声。
渲染日志与 `vk check -v` 会点名哪几镜带原声、哪几镜被静音以及原因，不再默默丢声。

全片人声与最终响度由工具统一处理，默认不手动推电平。
需改变人声目标用 `AudioPlan.voice_target_dbfs`；改变整片响度用 `loudnorm_i` / `loudnorm_tp`，
不逐段复制后处理命令。原声情绪在提示词里的音色、表演与标点中表达，不靠提高 BGM 音量。

## 裁剪与整轨

有台词的 `native` / `tts_ref` 段用 `EditPlan(trim_edges=True, tail_policy='silence')` 剪掉段首静音、按出声结束裁尾（逐段生效，没有原声台词的段原长保留）；
旁白按音频窗口排轴，静音镜头原长保留，不按口播静音规则压短。
识别与剪辑检查指出吞字时修裁剪窗口，不改识别时间戳迁就。

预混音轨可用 `AudioPlan(master='assets/final.wav')`，会跳过常规混音，必须与画面等长。
素材使用本单相对路径或实际可读引用，不写其他环境的绝对目录；改歌或画布时同步调整长度。
