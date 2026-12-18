# 代码生成 · 精修档 → video-breakdown

**执行器**：video-breakdown 技能。页面只要含一个精修组，就整页交此执行器；普通组仍保留局部标准判断，但不另派执行器或另交视频。先读它的 `$VIDEO_BREAKDOWN_DIR/SKILL.md` 和 `references/rebuild.md`。元素拆解、测量和页面实现按它的 SOP；分组依据、完整镜头覆盖、时间链和声音归属按 `routes/code.md`，交接如下。

## 交给它

| 交给它 | 怎么准备 |
|---|---|
| 输入视频：页面覆盖的完整原片镜头范围 | `ffmpeg -n -ss <范围起> -to <范围止> -i ${JOB_DIR}/assets/reference/source.mp4 -c:v libx264 -crf 16 ${JOB_DIR}/rea/vb/<page>/window.mp4` |
| 工作目录 `OUT` | `${JOB_DIR}/rea/vb/<page>`，拆解产物留在这里 |
| 要做的元素与动作 | 派生任务里这一页的全部成员、动效组、子动画和连续帧依据，加编排 script/components 的目标内容、dialogue 与共享 assets；目标内容不照抄原片，动效测量不改档位 |
| 底片和词时间（有的话） | `${JOB_DIR}/assets/code/<page>/bg.mp4`、`bg.asr.json`，按 `routes/code.md`「两档共用」准备 |
| 规格与真实输入 | 路由表 spec；编排确认的目标共享输入及成员 inputs 所要求的真实性依据 |

`window.mp4` 是原片测量依据，帧号从 0 开始。页面采用另一条局部时间轴，按 `routes/code.md`「两档共用」执行。

## 执行与交接

- **Step 1–6 拆解**：对 `window.mp4` 完整跑，测量仍记录原片参数。
- **Step 7 交付**：`breakdown.json` 和 `timeline.html` 留在 `OUT/`，不单独回复用户。
- **Step 8 复刻**：按 `rebuild.md` 写页面，以下环节按本作业分工交接。

| rebuild.md 里的环节 | 本作业由谁做 | 交接做法 |
|---|---|---|
| Step 0 footage 图层、Step 2 生成底片 | 主画面路由 | 已有主画面直接用共用规则准备的 `bg.mp4`，derived 素材从它截取；独立整屏页用真实输入或代码画面 |
| Step 0 voice / music / sfx / transcript；Step 3 第 5 条 `DEMO.audio` | 画布 | 页面声音按 `routes/code.md`「规格、输入与声音」 |
| Step 3 尺寸与时间参数 | 代码页共用规则 | 尺寸、时长、词时间、动作时刻及关键帧映射按 `routes/code.md`「两档共用」 |
| Step 4 对照 | 本插槽 | 按下面「对照」检查对应状态；事件时机以共用规则规定的依据为准 |
| Step 5 页面渲染 | 本插槽；全片由画布出片 | 按 `routes/code.md`「渲染」提交与取用；页面不跟着整片走 full 提交 |

**页面位置**：模板导出到 `${JOB_DIR}/assets/code/<page>/`，页面写成同目录的 `page.html`。

## 对照

按分发清单逐组覆盖全部子动画，针对入场、中间、退场和关键动作，分别取原片与页面的同一时刻。取帧和拼对用 `rebuild.md` Step 4 的 `pair.py`（内部用 `vk preview --at t --dur 0` 出页面原尺寸帧），每次运行落 `OUT/check`，位置和尺寸按画幅比例对照：

```bash
python3 "$VIDEO_BREAKDOWN_DIR/scripts/pair.py" <OUT>/window.mp4 ${JOB_DIR}/assets/code/<page>/page.html --at <帧号,帧号,…> -o <OUT>/check
（`--at` 填原片帧号，脚本按原片帧率换算成秒去截页面帧）
```

按 `rebuild.md` 的几何和样式要求逐场景对照修；动效起止、词和动作的对应关系按同一张对照图看，时间误差不超过页面的一帧；时刻依据及动效映射见 `routes/code.md`「页面时间轴」。

## 交回

- `${JOB_DIR}/assets/code/<page>.mp4`，按 `routes/code.md`「交回」装入画布；
- `OUT/breakdown.json`、`OUT/timeline.html` 留档；
- 符合对照要求后，用 `execution.py receive` 同时登记页面 HTML 与实际视频；底片取景造成的剩余偏差用 `--issue` 写入已完成的交回记录，交付时列为已知问题。未执行或渲染失败用 `fail` 记录，不能作为偏差完成交回。

登记精修页时按 `OUT/` 核对这项证据，缺任一项不能登记：`breakdown.json` 有场景和效果事件、`timeline.html` 已渲染、`check/` 里有 `pair.py` 出的同帧对照图。证据与指纹随交回记录保存，组装前复核；改拆解或重出页面后重新交回本页。
