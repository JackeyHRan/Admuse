# 插槽：material 真实素材

**什么时候判它**：见 SKILL.md 第 3 步「真实素材」表。证明类重做一张就是伪造证据：拿不到原文件就停下来向用户要，不重做，也不把这一镜删掉，并改掉依赖它的台词。

**执行器**：暂时没有单独技能，接收编排后的 material 任务、script 与共享 assets；按目标脚本指定的内容、取用区间、构图和声音处理做下面三步，不自行换文件或重写依赖台词。

1. **取得文件**：放进 `${JOB_DIR}/assets/material/`。缺文件时，按 SKILL.md 第 3 步的「真实输入清单」向用户要，不用生成内容补位。
2. **确认授权**：本人出镜和第三方截图要有授权，不清楚就问用户。
3. **按任务取用**：视频按目标脚本选授权文件中的局部区间，用 timeline/execution 插槽的 conform 原速取段与归一；图片 `ffmpeg -loop 1 -i <图片> -vf 'scale=<宽>:<高>:force_original_aspect_ratio=increase,crop=<宽>:<高>,setsar=1' -r <任务 fps> -frames:v <预算帧数> -an -c:v libx264 -pix_fmt yuv420p ${JOB_DIR}/assets/material/<id>.mp4`。规格与预算取任务，不从原片全局帧号直接剪授权素材。

## 交回

- 主画面：`Shot(id='<派生任务的 shot id>', source='assets/material/<id>.mp4')`，使用原片首镜号，不另编 M 编号。
- 叠层：写成 `Shot(id='<叠层 id>', source='assets/material/<id>.mp4')`，再用 `Fx(id='<叠层 id>', kind='broll', start=word('<派生承托 Shot id>', '…'), duration=…, data={'shot': '<叠层 id>'})`，让实际素材与稳定成员一一对应。
- 实际素材用 `execution.py receive` 登记；输入缺失或授权未确认就停止。
