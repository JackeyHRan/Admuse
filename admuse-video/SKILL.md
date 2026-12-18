---
name: admuse-video
description: 视频生产工具包（vk 命令）：生成图片、视频或配音，用 Python 画布或 HTML 制作成片，支持参考视频拆片复刻和修改已有工单。
---

# Admuse Video

用户同时说「安装」和「生成」时，读完本技能就继续完成生成。安装方式和美妆样本的复用流程见[首次启动](docs/first-start.md)（安装后可用 `vk doc first-start`）。

## 先看当前会话能做什么

1. 查看会话已挂载的技能和工具，按需使用其中已可调用的生图、生视频能力。优先用用户给的素材。宿主工具直接在会话中调用，拿到可读文件后放入本单 `assets/`。用 HTML 引用相对路径，或把文件放进画布的图片及镜头槽位（`vk adopt`）。
2. 视频生成可用且适合任务时，用它做需要生成的镜头，再用 VideoKit 编排和导出。视频生成不可用、调用失败或需要额外开通时，直接用现有图片做代码视频。缺图时调用已挂载的生图工具。TokenHub 和其他供应商配置留给用户主动选择的场景。
3. 「生成一个美妆广告」这类未指定商品的请求，用宿主生图（例如 Codex）打样虚构商品，呈现摄影级包装、材质反光和细节。走代码视频时，用 `vk lookup sample --tag "时尚促销" --json` 找到适合的样本，在本单复用 HTML 的排版和动画。两处画面可以用同一张商品图的不同构图，具体跑法见[首次启动](docs/first-start.md)。
4. 先看关键帧预览，再渲染并交付可播放 MP4 和可编辑入口（HTML 及其相对路径素材，或 Python 画布及素材）。

| 任务 | 文档 |
|---|---|
| 多镜头广告、口播、剧情、字幕或特效 | `vk doc canvas` |
| HTML 动画、3D 或自由版式 | `vk doc native-code-video` |
| 单张图、单段视频或一句配音 | `vk doc raw-generation` |
| 下载或检索素材 | `vk doc asset-search` |
| 语音转写、词级时间戳或说话人分组 | `vk doc asr` |

按任务只读对应子技能：

- 拆片复刻 → [clip-replica](skills/clip-replica/SKILL.md)
- 拆解复刻（多路由编排） → [rea-remake-v2](skills/rea-remake-v2/SKILL.md)
- 桥段式信息流广告 → [bridge-information-ad](skills/bridge-information-ad/SKILL.md)
- 疯抢前贴接硬广 → [crowd-frenzy-preroll-hardad-v1](skills/crowd-frenzy-preroll-hardad-v1/SKILL.md)
- 商品蒙太奇、奢侈品广告风 → [product-montage](skills/product-montage/SKILL.md)
- 手机手持 UGC → [phone-ugc-ad](skills/phone-ugc-ad/SKILL.md)
- 科普表情包带货 → [science-meme-ad](skills/science-meme-ad/SKILL.md)
- 音乐混剪 → [music-remix-ad-v2-fast](skills/music-remix-ad-v2-fast/SKILL.md)
- 游戏剧情前贴 → [preroll-remix-game](skills/preroll-remix-game/SKILL.md)

有会话工单就继续使用它。需要新工单时运行 `vk new`，用返回路径放源码和素材。终端操作 Studio 工单时，将 `VK_WORKSPACE_ROOT` 设为 Studio 的工作区绝对路径。用户提供成片墙标签时，用 `vk lookup sample --get "手持种草" --json`，将示例标签替换为用户给出的标签或完整样本名。读取 `code` 指向的源码，在本单替换素材。对用户使用名称或标签。若用户要求参考相近拍法，只借鉴结构，以用户的制作需求为准。

Python 画布用 `vk check <画布>` 修正必改项。原生 HTML 用 `vk preview <入口> --sheet 6` 检查构图、裁切和字幕。按项目需要检查字体，画布缺字体时用 `vk fonts install`。通过 VK 提交生成任务后用 `vk collect --wait`。渲染默认前台，失败时查 `vk render status <入口> --verbose`。修改镜头时复用已有素材。换版和恢复见 `vk doc canvas`。

交付时报告最终 MP4 的位置、改动和已知问题。需要 Studio 工单版本时，再核对交付清单。识别与文案不一致时，按 `vk doc asr` 核对实际音轨。

用 `vk doc index` 找更多文档，用 `vk explain data <类名>` 或 `vk explain fx <特效名>` 查字段。
