# 插槽：bgm 配乐生成 → vk bgmgen（ACE-Step 1.5）

**什么时候判它**：拆解测到本片有配乐（`breakdown.json → audio.music.present`）。原片没有配乐就没有音乐段，也不加原片没有的音乐。

## 一条铺满整片

复刻只做**一首曲子从头铺到尾**：不按检测窗口切、不拼接、不在原片换曲处换曲。成片里 BGM 只有一条轨，中途不打断、不留空。

- 拆解给的是 `audio.music.segments`：一条 `[首, 尾]`，口播与音效造成的 4 秒以内停顿已经合并。**它只用来判「有没有铺底」，不作铺设的起点**：原片从第几秒起有音乐、在哪结束，都不影响这条 BGM 从片头铺到片尾。
- `audio.music.present` 的判据是**伴奏有没有贯穿全片**（首尾覆盖过半），不是逐帧点亮率：逐帧点亮率会把编曲稀疏的段落算成没音乐，把整条片子判成无配乐。判到没有就不铺（原片只是零星音效或片头一句，不铺底）。
- 原片中途换了曲子的，仍按一条铺，风格取占时长最多的那首。按原片换曲点切段会让成片在同一位置突然断，听感像换台。
- `route_table.py draft` 把它搬成一条 `M01`：窗口固定 `[0, 片长]`、成员是全部镜头，同时算出这条 BGM 的交付电平与成片响度目标（见下）。
- `shots` 列全部镜头，`check` 会核对：一条 BGM 铺满整片，没有段外镜头。
- **速度与调性照 `measured` 写**；`sections` 是拆解量到的段落变化按片长切出的分段，只用来写 `style` 里的段落进法，不产生新的段。

## style 与 why

`style` 写英文：曲风、编制（主奏乐器）、节奏型、段落进法、开头直接起拍。

- 例：`sparse synth pop, muted guitar plucks over a four-on-the-floor kick, 126 BPM, C major, bass from 0s, drums from bar 4, instrumental`。
- **音色不写进 `style`**：ACE-Step 不吃「dark / low-end / 少高频」这类形容词，写了更亮。音色差距在交付里说明，不当生成目标。
- 一首要能从头铺到尾：写成平稳、可循环、没有突兀收尾的一首，不写「最后四秒淡出」。
- 踩拍率明显高于随机（`measured.cuts_on_beat_ratio` 对 `cuts_on_beat_chance`，或 `beat_synced_edit=true`）时，把关键段落对上：`sparse first 4 seconds, full drums from 4 seconds, second lift at 11 seconds`；依据取 `sections`。

`why` 写依据：哪几秒连续配乐、测到的 BPM 与踩拍率、原片伴奏的响度、画面与品类给的调性。

## 电平与响度：都照原片量出来的值

两个数都在 `draft` 里算好，不在这里拍：

- `music.segments[0].level_dbfs`：这条 BGM 在成片里的电平。`draft` 用拆解量到的**原片伴奏中位电平**（`measured.accompaniment_dbfs`）扣掉链上增益（`CHAIN_GAIN_DB`，6.5 dB）得到，并压进 -34～-18 dBFS。
  - 为什么要扣：BGM 轨先按 `level_dbfs` 归一，成片还会被人声目标（-10 dBFS）和片级响度归一抬起来；15 条 -20 档复刻实测这段增益 6.6 dB，1 条 -27.7 档复核 6.4 dB。
  - 精度：混音上量，与分离出的伴奏轨相比 5 条复核差 ≤2.6 dB、无系统偏移；`CHAIN_GAIN_DB` 由 15 条 -20 档实测（6.6 dB）与 1 条 -27.7 档复核（6.4 dB）给出。成片里这条 BGM 与原片伴奏的实际电平差在 3 dB 以内，偏差一律偏轻，宁可轻一点不压口播。
- `loudness.target`：成片响度，等于原片实测 LUFS（限 -24～-9）。画布写 `AudioPlan(loudnorm_i=loudness.target)`。
  - 渲染链默认把成片推到 -7.5 LUFS，同批原片只有 -15 LUFS 左右——不写这个值，整片比原片响 7–8 dB，BGM 铺满时最冲；只调 `level_dbfs` 补不回来。
  - 原片没有音轨时 `loudness.has_audio=false`、目标留空，成片也不该有声音。

## 生成

```bash
vk bgmgen --style "<style>" --instrumental --duration <派生任务的 duration> --model acestep \
          --out-dir ${JOB_DIR}/assets/music
```

- 只生成**一条**（`M01`）。`--duration` 用派生任务的 `duration`（`min(段长, 90) × 1.5 + 2`）；成片比这一曲长时由 BGM 轨循环铺满。
- ACE-Step 在尾部留一段静音，占 7%–22% 且不可预测：请求 15/33/37/51 秒，音乐分别到 11.6/30.5/31.1/46.4 秒就停了，所以要 1.5 倍。
- 一次只出一首；参数不变重跑同一条会接着等原任务，不会重复下单。
- 半分钟以内出片，等命令返回，不用 sleep 轮询。
- 原片这段有唱词的，一律按纯器乐重做，不生成仿唱。
- 落盘后在 `assets/music/` 命名为 `M01.meta.json`；`vk bgmgen` 只写元数据，音频要自己下：`vk fetch <远程地址> -o ${JOB_DIR}/assets/music/M01.mp3`。实测与交回都用这两个文件。

## 实测与重试

```bash
vk beats <生成的远程地址> --json
python3 "$SKILL_DIR/scripts/music_measure.py" --execution ${JOB_DIR}/rea/execution.json \
  --task bgm:M01 --file ${JOB_DIR}/assets/music/M01.mp3 --bpm <vk beats 实测的速度>
```

`music_measure.py` 写出 `M01.measure.json`：任务签名、速度、段长、下单时长、有效音乐长度、交付电平、质心、低频占比、峰值因子、段落能量升降。

- **有效音乐长度 ≥ min(段长, 90s)**：短了循环时接缝会落在没声音的地方，按更长的 `duration` 重生成。
- **速度差 ≤5**：`vk beats` 会把 3/4 拍判成 4/3 倍（要 126 测出 167.98），差这么多就先按听感核对再决定重生成。
- **`no_beat`（拆解测到持续音、没有节拍）**：不做速度验收，不传 `--bpm`（记录里为 null），`style` 改成铺底持续音加进出描述。
- 重生成最多 2 次，速度与有效长度共用这 2 次。有足够有效长度的结果中，速度仍有偏差可用 `--issue` 记实际数值，交付时说明；全部结果的有效长度都不足时记录 fail 并停止组装，不以偏差备注代替覆盖。不为凑数字改段、改速度或换模型。

## 交回

```bash
python3 "$SKILL_DIR/scripts/execution.py" receive ${JOB_DIR}/rea/execution.json \
  --task bgm:M01 --file ${JOB_DIR}/assets/music/M01.meta.json \
  --url <生成的远程地址> --measure ${JOB_DIR}/assets/music/M01.measure.json
```

平台渲染只认远程地址或已登记编号，本地 mp3 写进画布会在检查阶段被拦。`--file` 留生成元数据核对模型与时长，`--measure` 是上一步量出的记录；少了实测记录或有效长度不足，交回不通过。

## 进成片

起止就是片头与片尾，用派生任务 `anchor` 给出的镜头锚点：

```python
AudioPlan(loudnorm_i=-15.3, bgm=[            # loudnorm_i = routes.json → loudness.target
    BgmCue(asset='<交回的远程地址>',
           start=shot_at('S01', 'start', 0.0),
           end=shot_at('S52', 'end', 0.0),
           level_dbfs=-33.3,                     # 照 routes.json → music.segments[0].level_dbfs
           crossfade=Seconds(0.6),
           fade_in=Seconds(0.25), fade_out=Seconds(1.5)),
])
```

- **一条到底**：全片只写这一条 `BgmCue`，中间不打断、不留空。`check` 核起止是否片头到片尾、`loop` 是否打开、`level_dbfs` 是否等于路由表的值、地址是否是交回的那个。
- `fade_in` 显式写 0.25 秒：段头不在片头时 `BgmCue` 默认按 `2 × crossfade`（1.2 秒）渐入，比原片的起法慢，片头会闷一秒半；`fade_out` 片尾 1.5 秒。
- 生成有长度上限（一次最多 90 秒），成片通常比这一曲长：`loop` 必须开着，由 BGM 轨循环铺满，接缝靠 0.6 秒交叉淡化，不硬切。
- 不加速、不跳素材内起点：`BgmCue` 永远原速、永远从素材 0 秒开始，所以 `style` 必须要求开头直接起拍。
- 原片音轨不进成片：配乐只能是本作业生成的音频。

## 边界

- 铺不铺由拆解测量决定，`check` 会核对窗口是否覆盖整片；觉得判错就回到拆解复核，不在路由表里挪边界。
- 混音路径上（没有分轨）配乐判定对「鼓重 + 口播密集」的片子会偏保守，可能判成无配乐；这类片子按 `rea-video` 的分轨入口拆（`--vocals/--music`），配乐与电平在伴奏轨上量。
- 不做音色整形（EQ、低通）：整形后的文件进不了画布（画布只认远程地址或已登记编号，本作业没有音频入库通道）。音色差距写进 `--issue`，交付时说明。
- 生成被平台拒绝或服务不可用：`fail` 记录原因并告知，不改用原片音轨、不擅自换模型。
