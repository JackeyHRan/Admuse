# videokit 文档目录

用 `vk doc <名称>` 阅读当前版本的工具文档，`vk doc --list` 列出可读名称。
首次安装和渲染从项目 README 开始。`<job-dir>` 指 `vk new` 返回的画布文件所在目录。

## 文档

| 命令 | 内容 | 什么时候读 |
|---|---|---|
| `vk doc first-start` | 安装、使用宿主工具和渲染首条美妆广告 | 第一次使用 |
| `vk doc tokenhub` | 按需配置 TokenHub 生成、Studio 对话和 ASR | 已选择 TokenHub 时 |
| `vk doc canvas` | 最小画布、分镜、提示词、声音、字幕、特效与完整交付流程 | 第一次写或运行画布，只读这一篇 |
| `vk doc generation-params` | [供应商参数、图片尺寸、音频对口型](<generation-params.md>) | 调整生成设置时 |
| `vk doc byo-providers` | [vendor BYO / 临时 RPC 配置、Qwen3 边界、验收与 adapter 开发](<byo-providers.md>)；[TOML 示例](<providers.example.toml>) | 自带供应商或新增/移除 provider 时 |
| `vk doc asset-search` | 素材检索、公共素材下载/截取 | 找素材、人设、样本时 |
| `vk doc asr` | 语音转写、服务选择、时间戳、说话人分组与已有结果复用 | 转写音视频、拆对白或对齐字幕时 |
| `vk doc fonts` | 包内字体、查询与画布/HTML 引用 | 需要固定字形或自定义字体时 |
| `vk doc personas` | 人设查询与图片引用 | 选人时 |
| `vk doc video-reference` | 现成视频当参考的用法和排障 | 动作迁移、复刻运镜 |
| `vk doc voice-modes` | 每段声音来源：原声 / 配音 / 对口型 / 静音 | 拿不准某段声音怎么来时 |
| `vk doc subtitles` | 低配 OCR、指定时间段局部非神经擦除、单镜原位回贴 | 解说/原声混合素材需要换字幕时 |
| `vk doc custom-fx` | 在本单写自己的特效组件、像素级复刻流程 | 公共特效库覆盖不了时 |
| `vk doc fx-layout` | 画幅安全边、字幕区预留 | 新样片开发或没有现成模板的新视频 |
| `vk doc native-code-video` | HTML 页面直接渲染成片、`vk beats` 卡点 | 代码演示、动态图形、3D/着色器、自由版式 |
| `vk doc raw-generation` | `vk raw` 单次生成图/视频、`vk tts` 单句配音，不建画布 | 试提示词、单镜验证、单句配音 |
| `vk doc h3/VIDEO_PROMPT_WRITING_GUIDE_base_en.md`、`vk doc h3/VIDEO_PROMPT_WRITING_GUIDE_ref_en.md` | MiniMax H3 提示词指南 | `vk raw guide` 的摘要不够用时，只读对应一篇 |

特效清单和画布字段不在文档里，实时查：`vk explain fx [kind]`、`vk explain data [类名]`；每镜最终提示词：`vk explain prompt <画布.py> --shot <镜头id>`。
