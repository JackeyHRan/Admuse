# 公共字幕处理：检测、擦除、原位回贴

任何技能、画布都可调用；不依赖短剧、N/U 命名、外部去字幕工程或业务数据库。
只有调用方明确选择的本地片段会被处理，不自动擦除整片。已有原声段要保留烧录字幕时，不调用擦除即可。
这组能力不修改 videokit 的默认音色。

## 确定流程

命令在工作区根执行，输入与输出都放本单 assets。**先完成切段、音轨替换、转码，再对最终要擦除的同一文件检测**。
需要对白时间窗时，按[语音转写](asr.md)处理同一文件。

```bash
# 输入是已切好的纯解说窗口时，显式确认整个窗口：
vk subtitle detect <job-dir>/assets/narration.mp4 --whole-clip -o <job-dir>/assets/narration-subtitle.json
# 如已有该片段的 ASR（时间从该片段 0 秒起），加 --asr <job-dir>/assets/narration.asr.json
vk subtitle erase <job-dir>/assets/narration.mp4 --plan <job-dir>/assets/narration-subtitle.json -o <job-dir>/assets/narration-clean.mp4
vk subtitle region --plan <job-dir>/assets/narration-subtitle.json
```

- detect（≥0.5.7）：低配默认每秒 1 帧、识别宽 512、OCR/解码均单线程串行，总OCR样本默认封顶120；复用包内RapidOCR热引擎，不逐帧OCR。先用采样确认字幕行与字形，再只对可信局部行带（宽≤512）做锚点提取和逐帧字形跟踪；每轮一个解码器，只留模板与时间段，不缓存全片。
- `--max-samples` 限总识别帧数，长片超过预算自动降低采样密度，实际采样点写入计划；`--ocr-width` 只缩识别图，不改变输出原画幅。
- 只识别下方 45%–100% ROI。两个不同解说区间独立分类，不能把不同区间各自的静态标题误当动态字幕。
- 无 ASR 时：要求居中、稳定下方行带、多次取样与真实文字变化；静态标题、水印和不确定文字保留。
- 有 ASR 时：用当前片段的句子时间窗 + 文字匹配提高可信度；ASR 不是擦除模型。
- 风险提示、免责声明、AI/剧情标识优先保留。与它们重叠的字幕行带不擦。
- 检测退出码0表示有可信框，3表示不确定/无可信框；计划仍会写出。`temporal_refinement`逐行记录`tracked`（同位置同字形已逐帧跟踪）或`sampling_only`（不能可靠跟踪，保留粗采样窗并显示提示）。0不等于所有字幕都擦净。
- 输出已有时拒绝覆盖；没有可信框拒绝擦除；计划绑定原文件 SHA256，换文件/换床垫后必须重新检测。
- erase：仅在计划时间与局部矩形内，取四条外边缘按距离向中心填充，**不调用神经网络擦除、不裁掉底部、不放大画面**。保持画幅、帧数和 CFR 时长，复制全部原音轨（包含已准备好的床垫）。旋转/VFR 素材先归一化再检测。

## 混合整片：只处理其中的解说区间

例如原片 0–10 秒原声、10–18 秒解说、18–40 秒原声、40–52 秒解说。写 `assets/subtitle-ranges.json`：

```json
[[10,18],[40,52]]
```

```bash
vk subtitle detect <job-dir>/assets/mixed.mp4 --ranges <job-dir>/assets/subtitle-ranges.json -o <job-dir>/assets/mixed-subtitle.json
vk subtitle erase <job-dir>/assets/mixed.mp4 --plan <job-dir>/assets/mixed-subtitle.json -o <job-dir>/assets/mixed-clean.mp4
vk subtitle region --plan <job-dir>/assets/mixed-subtitle.json --span 10 18
```

区间是当前输入文件的秒数，半开 `[start,end)`，必须互不重叠；没有范围参数就拒绝检测。
检测采样、擦除窗外扩均不得越过所选区间边界；其余原声区间不进入 OCR，也不做像素填充，原音轨完整保留。
输出整片要重新编码，所以区间外仍可能有普通编码损失，但不运行擦除算法。
回贴时仍将解说/原声组织成各自镜头：在画布外用region命令`--span 10 18`取该段位置，将四个数字填入镜头；也可在准备脚本中调用`region_from_plan(plan, span=(10,18))`。原声镜头`subs=False`，纯数据画布内不读取计划、不执行Python字幕函数。
不会因为原位区域配置而给整片原声配上解说字幕。切段优先用单段方案，避免整片解码的成本。

## 回贴新旁白字幕：使用公共字幕轨

不在技能中写字幕绘制器或工单专属组件。把检测位置赋给对应镜头，台词、分块、配音 ASR、字幕时间仍走现有 videokit 链路：

```python
from videokit.model import Project, Shot, Voice, EditPlan, RenderPlan

ASSETS = '<job-dir>/assets'
# 下面区域仅示例；替换为vk subtitle region命令返回的四个数字。
N_REGION = [.15, .67, .85, .725]
# voice_type 使用当前技能/用户明确选定的实际音色 ID；这里只给调用占位，不设全局音色。
PROJECT = Project(
    title='原位旁白字幕',
    shots=[
        Shot(id='narration', kind='broll', source=f'{ASSETS}/narration-clean.mp4',
             voice='tts_broll', speaker='narr', mute=True,
             text='这里写新的解说，字幕按配音实测时间生成。',
             subtitle_region=N_REGION),
        Shot(id='original', kind='broll', source=f'{ASSETS}/original.mp4',
             mute=False, subs=False),
    ],
    voices=[Voice(key='narr', voice_type='<当前选定的实际音色 ID>')],
    edit=EditPlan(trim_edges=False, trim_breath=False, tail_policy='source'),
    render=RenderPlan(width=720, height=1280, fps=24),
)
```

已经有去人声床垫时，检测/擦除输入选床垫版片段，该镜头用 `mute=False`。
保持原声的镜头不检测、不擦除，`subs=False` 只关闭后期字幕，不去掉原字幕。
前贴字幕仍用普通全局位置；单镜 `subtitle_region` 不改其他镜头。

`Shot.subtitle_region=[left, top, right, bottom]` 是 0–1 的**原片**矩形边界。
渲染先按居中铺满裁切几何映射到成片，再按文字长度与区域高度缩字号；只在侵入安全边或警示语保留带时平移避让并记提示。
竖版最下 196/1280 高度不放新字幕。没有侵入时保留原位置。
多行带/位置跳变的检测计划没有单一回贴区域，region 命令会拒绝；拆成位置稳定的小片段重新检测，或提供人工确认的归一化区域。

后续 `vk check` → `vk submit` / `vk render submit` 照常，不绕过字幕/版式检查。

## Python 公共接口

```python
from videokit.subtitles import detect, erase, region_from_plan
plan = detect(source, ranges=[(10,18),(40,52)], output=plan_file, asr=clip_asr)
# 输入已是纯解说小片段：detect(source, whole_clip=True, output=plan_file)
clean = erase(source, plan, output=clean_file)
region = region_from_plan(plan)  # 仅在画布外调用，再将数字列表写入Shot.subtitle_region
```

检测计划是带版本的 JSON：画幅、时长、源文件摘要、采样文字/像素框、可信时间段/框、回贴归一化区域与保留原因。
调用方可以保存并复用计划；框导出低层接口是 `videokit.render.ocr.ocr_boxes`。
RapidOCR/ONNXRuntime 已是 muse-videokit 的安装依赖，不要求另装旁边项目。

## 逐帧跟踪与低配验证口径

旧采样窗口仅覆盖每个识别点前后半个周期，字幕实际停留更长就会在首尾闪现。新检测从OCR可信行带提取亮色低饱和字芯及暗描边，逐帧双向匹配同位置同字形，允许1像素压缩抖动；只补同一字形两侧都证实的单帧漏匹配，不跨句、跨处理区间填充。框外增加小幅描边余量，避免文字描边留在填充边缘。
该跟踪不运行识别/擦除模型，也不把整个底部持续填充；只匹配已识别的锚点字形。非亮色描边、渐隐/变色/移动字体或没有OCR锚点的短字幕可能仍漏掉，不能假称逐帧处理成功。

本单14秒、1080×1920片段实测：2帧/秒OCR共28次，12个可信锚点均可跟踪，实际跟踪200个字幕帧；检测约12.6秒，峰值约400MiB。新增局部解码/字形匹配比旧版更慢，但没有把每帧升级成OCR。
此前仅粗OCR实测：1帧/秒约5.8秒、峰值约331MiB。
这是当前机器测量，不是低配机器的速度承诺；更弱 CPU 会更慢，OCR 仍需几百 MiB 内存。
更省算力可设 `--sample-fps 0.5`，但该样例低采样只命中两个字幕时刻，不足以可信定位，工具返回「不确定」而不是强行擦除。
优先只给解说小片段；不要为找两个窗口而解码/擦除整集。无可靠识别资源时保留原字幕，不假称已擦干净。

## 已知边界

- 低频OCR仍可能完全漏掉短于采样周期的新一句。可跟踪行带按实际帧边界输出；无法跟踪的行带仍用半个实际采样周期的粗窗，不能声称帧级准确。必要时提高`--sample-fps`（0.2–10）及`--max-samples`（1–2000），但低配机器更慢。
- 旧版检测计划仍可读取，擦除时提示未做逐帧跟踪；**升级不会自动改变旧计划**，必须对同一输入重新detect写新计划，再擦除到新文件。
- 边界填充不是恢复被遮挡的真实背景；复杂纹理、人脸或移动物体被字幕挡住时，局部可能出现平滑或接缝。它不会借用上下镜头或模型编造背景。
- 视频需要重新编码，框外也可能存在编码损失；像素级局部算法本身只改框内。
- 检测无法可靠判定的文字保留；不以全底部抹除、神经擦除或裁切放大兜底。
- 本能力不自动选业务窗口、不重新合成旁白音轨，也不改 TTS 默认；选片、声音与文案由调用方负责。
