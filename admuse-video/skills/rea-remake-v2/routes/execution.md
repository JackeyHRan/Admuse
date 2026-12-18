# 执行契约：单元 → 目标脚本 → 任务 → 实际交回 → 组装

原片观察与路由在 `rea/routes.json`，目标内容在 `rea/orchestration.json`；执行记录只登记单元、编排绑定和实际交回。视频时间、选段、合并条件及切镜验收统一按 `routes/timeline.md`，这里给命令与接线。

## 1. 单元与任务

所有命令在工作区根运行，`${JOB_DIR}`、`${JOB_NAME}` 取会话分配目录与号：

```bash
python3 "$SKILL_DIR/scripts/execution.py" draft ${JOB_DIR}/rea/routes.json \
  --canvas ${JOB_DIR}/${JOB_NAME}.py -o ${JOB_DIR}/rea/execution.json
```

`execution.json.units` 只组织主时间轴，例如 `{"id":"S01","members":["S01","S02"],"carrier":false}`：
- id 取首个原片镜头号；按原片顺序一次且仅一次保留全部成员，不重划拆解边界。
- 合并条件见 timeline 插槽。code 主画面按同页连续镜头合并；有旁白或与其他底片混合覆盖时登记 `carrier:true`，否则是独立静音单元（`voice=silent`）。carrier 只提供时间轴与声音，不能代替代码产物。
- 页面覆盖共享实际 Shot 时，在编排前回 routes.json 合页并运行路由 check/table，不改变路由与局部动效档位。

合并、合页完成后执行 `routes/orchestration.md`。执行记录格式为 `rea-remake-v2.execution/4`，绑定的编排必须完成且输入一致，再派生任务：

```bash
python3 "$SKILL_DIR/scripts/execution.py" plan ${JOB_DIR}/rea/execution.json \
  -o ${JOB_DIR}/rea/tasks.json
```

派生任务不可手改：
- `gen:<Shot id>`：replica/生成承载镜头；`edit:<Shot id>`：ref；`material:<Shot id>`、`code:<page>`、`bgm:<配乐 id>`。
- 视频任务含成片 `spec` 和 `timing`；ref 另含原片路径、原窗口、替换范围与单个实际模型；code 页含全部成员、动效组、档位和完整覆盖。
- 编排绑定 script、实际共享 assets、目标 dialogue/voices、全片 audio；原片说话人观察随任务给 `reference_voices`。任务的 `channel` 是路由表这镜的人声通道，画布 `Shot.voice` 要照它写，`check` 逐任务核对。执行器将目标脚本转换成自己的提示词/代码，不重新创作目标内容。脚本不调用模型。

## 2. 视频路由执行与交回

按主技能依赖顺序执行各路由。replica 与承载镜头先写生成意图，按对应插槽检查后调用 `submit_job(mode="generate", data_file="${JOB_DIR}/${JOB_NAME}.py")`。没有生成任务不调用 generate。生成后用 `vk takes <画布> <Shot id>` 取得实际原始文件。

逐成员完成 timeline 插槽的观察和选段记录，再原速裁切：

```bash
python3 "$SKILL_DIR/scripts/execution.py" conform ${JOB_DIR}/rea/execution.json \
  --task gen:S01 --selection ${JOB_DIR}/rea/S01-selection.json \
  --out ${JOB_DIR}/assets/conformed/S01.mp4
```

ref 将 task 换为 `edit:S04`，选段 source 取执行器实际映射裁回/拼接结果，maps 按 timeline 插槽填写。material 等需要归一时同样使用其任务 id。代码视频或页面 Fx 未产出前不写假文件占位。

把裁切文件设为原 Shot 的 source，保留生成 action/cuts/refs 和 id；实际成员映射不改。逐项登记：

```bash
python3 "$SKILL_DIR/scripts/execution.py" receive ${JOB_DIR}/rea/execution.json \
  --task gen:S01 --file ${JOB_DIR}/assets/conformed/S01.mp4
python3 "$SKILL_DIR/scripts/execution.py" receive ${JOB_DIR}/rea/execution.json \
  --task edit:S04 --file ${JOB_DIR}/assets/conformed/S04.mp4
python3 "$SKILL_DIR/scripts/execution.py" receive ${JOB_DIR}/rea/execution.json \
  --task material:S08 --file ${JOB_DIR}/assets/material/S08.mp4
```

叠层使用派生 Shot id，Fx 用同 id、`data.shot` 指向该 Shot 并挂到派生 host，取用长度按任务预算。图形叠层与主镜分工不互相替代。

交回记录绑定任务签名、产物指纹，生成/ref 绑定选段记录；生成任务另绑定生成意图。剩余视觉偏差可附 `--issue`，缺失机位、动作不完整、时长不合格不是可接收偏差。失败记录见第 4 节。

## 3. 代码页与配乐

有底片的页面在依赖任务交回且 source 已采用后运行：

```bash
python3 "$SKILL_DIR/scripts/execution.py" background ${JOB_DIR}/rea/execution.json --task code:C01
vk asr ${JOB_DIR}/assets/code/C01/bg.mp4 -o ${JOB_DIR}/assets/code/C01/bg.asr.json
```

无台词省略 ASR。命令串接完整原速底片，保留声音，写 `assets/code/C01/inputs.json`；页面时间与词/动作事件按 code 插槽。独立静音页不准备 background。输入改变时把本页旧 bg.mp4、inputs.json、bg.asr.json 移入本作业归档，再重做底片、词时间与页面。

按计算档位逐页实现全部组，预览后按 `routes/code.md`「渲染」逐页出片，HTML 与无音轨视频一起交回：

```bash
python3 "$SKILL_DIR/scripts/execution.py" receive ${JOB_DIR}/rea/execution.json \
  --task code:C01 --entry ${JOB_DIR}/assets/code/C01/index.html --file ${JOB_DIR}/assets/code/C01.mp4
```

精修页 entry 取实际 page.html；本页拆解与同帧对照按 `routes/code-precise.md`「交回」准备，登记时一并校验。页面采用方式按 code 插槽，覆盖首末完整实际 Shot。

配乐按 bgm 插槽生成与交回，不走 conform：生成参数、实测记录与画布写法都在 `routes/bgm.md`。

## 4. 失败与组装

未交回或失败不组装，不能以备注代替完成：

```bash
python3 "$SKILL_DIR/scripts/execution.py" fail ${JOB_DIR}/rea/execution.json \
  --task gen:S01 --reason '<具体失败原因>'
```

所有产物采用后，字幕、人声、BGM 和规格按主技能组装要求。在最后一次画布修改后执行：

```bash
python3 "$SKILL_DIR/scripts/execution.py" check ${JOB_DIR}/rea/execution.json
vk check ${JOB_DIR}/${JOB_NAME}.py
```

check 核对全部任务完成、编排与目标台词、产物/证据/源码未变、最终采用关系、主时间轴帧预算、整页覆盖和字幕开关，不识别真实身份或判断创意质量。更改任务内容、生成意图、source 或页面输入后，仅重做受影响任务及依赖；路由/单元改变按主技能授权与重编排规则处理。

全部通过后 `submit_job(mode="full", data_file="${JOB_DIR}/${JOB_NAME}.py")`，复用已登记 source 完成渲染交付。返回成片即结束。
