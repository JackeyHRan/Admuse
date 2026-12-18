# 代码生成 · 标准档 → 本作业 agent 自行规划

页面内全部动效组的子动画均为标准结构时，由本作业 agent 对着原片和编排后的页面 script/components 实现；目标内容已由编排决定，不另创故事或改变页面归属。档位取分发清单的计算结果；元素、动效组、完整镜头覆盖和时间链按 `routes/code.md`，页面契约按 `vk doc native-video`，渲染与交回按 `routes/code.md`「渲染」「交回」。

- **一页一个目录**：`vk template native-code --output ${JOB_DIR}/assets/code/<page>`。页面要用的图都放在这个目录里：商品图、logo 用 `inputs` 里的真实文件，无字照片用 `vk raw image` 重画一张。
- **有底片时**：`bg.mp4` 放在页面最底层，用模板自带的 `media.js` 逐帧对齐（`VKMedia.seekVideo`），叠层写在它上面。叠层的位置和透视按底片里承托它的东西摆（桌面、屏幕、墙面），不能悬空。
- **对照原片**：按分发清单逐组实现全部元素与子动画，版式、配色、字号和动效形态用组内连续帧依据；元素时机和页面时间轴按 `routes/code.md`「两档共用」。
- **渲染前预览**：按各组入场、内部变化/停留、退场的对应状态运行 `vk preview <页面> --at <页面局部秒数> --dur 0 -o ${JOB_DIR}/assets/code/<page>/check_<组与状态>.png`。时刻取共用时间链，不用整页均匀四帧代替局部检查。

## 渲染

按 `routes/code.md`「渲染」提交并取用产物，交回 `assets/code/<page>.mp4`；写进画布的方式见 `routes/code.md`「交回」。
