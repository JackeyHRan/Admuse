# 首次启动

先看用户的素材和当前会话已挂载的技能、工具。直接使用其中可调用的生图、生视频能力，将输出保存到本单 `assets/`，再交给 VideoKit 编排、渲染与交付。对于需要生成镜头的广告，有合适的视频工具就用它。视频工具不可用时，用用户商品图或宿主生成的商品图做代码视频。

## 安装并检索广告样本

从包含 `admuse-video/` 的目录安装 Python 包。通过 `skills add` 安装时，将下方的 `./admuse-video` 换成已安装的 `SKILL.md` 所在目录。已有 `vk` 时直接制作。在当前工作环境安装 FFmpeg（含 ffprobe 和 libx264）以及 Chrome 或 Chromium，或用 `VK_CHROME` 指向浏览器可执行文件。

```sh
python -m pip install ./admuse-video
vk lookup sample --tag "时尚促销" --json
```

例如，检索结果里的「时尚促销 Instagram 视频」是一个 10 秒方形广告样本。打开返回的源码所在目录，将同名 HTML 和它引用的脚本复制到当前工单。页面用字内透片、旋转商品卡和圆环收尾。按用户商品改写文案，并准备页面引用的素材和字体。

只有静态图时，可以在工单的页面副本中将两个素材槽改成静态图。也可以用 FFmpeg 把同一张图的特写和全貌各渲成一段本地 MP4，填入原页面引用的两个视频槽。已有视频则直接替换素材。用 `vk preview <页面.html> --sheet 6 -o <预览.png>` 检查构图，再用 `vk render submit <页面.html> -o <成片.mp4>` 交付成片与可编辑素材。页面说明见[原生代码视频](native-code-video.md)。

## 本地字体

Python 画布需要 5 款渲染必需字体。运行 `vk doctor`；如果“中文字体”报缺，运行：

```sh
vk fonts install
```

命令从 COS 下载约 79 MB 到当前工作区的 `runtime/fonts`，并按清单校验 `sha256`。已存在且校验通过的文件会跳过。
需要站酷、龙藏、得意黑或海外字体时运行 `vk fonts install --all`；内网或离线环境用
`vk fonts install --source /path/to/fonts` 从本地字体目录复制。字体清单、许可证和手动放置方式见[字体](fonts.md)。

## 可选的供应商配置

用户主动选择通过 VideoKit 调用供应商或部署 Studio 对话时，按所需能力配置相应服务。使用自己已有的供应商或网关见 [BYO](byo-providers.md)，使用 TokenHub 见[按需配置 TokenHub](tokenhub.md)。`vk providers check` 只检查 VideoKit 的本地供应商配置，会话里已挂载的工具由 agent 直接查看。

要从音视频提取对白或字幕时间戳，见[语音转写](asr.md)。
