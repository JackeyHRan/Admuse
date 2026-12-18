# 字体

VideoKit 字体清单（`fonts/manifest.json`）登记了 18 款可再分发的开源字体：17 款 OFL-1.1、1 款 Apache-2.0。
字体二进制不随 Git 仓库分发，按需从 COS 下载到当前工作区；每款字体都带许可证原文，清单记录上游许可证地址。
默认字幕为思源黑体 Heavy；普通中文用 Noto Sans SC，花字用 Noto Sans SC Bold。

## 安装

在项目根运行：

```bash
# 渲染必需的 5 款：NotoSansSC、NotoSansSC-Bold、SourceHanSansSC-Heavy、
# SourceHanSerifSC-Bold、MaShanZheng-Regular（约 79 MB）
vk fonts install

# 清单里的全部 18 款（另含站酷、龙藏、得意黑、Inter、TikTok Sans 等）
vk fonts install --all
```

默认安装到 `<工作区>/runtime/fonts`。命令按清单里的 `bytes` 与 `sha256` 逐个校验，并把对应的
`LICENSE-*.txt` 一并复制到同目录；已存在且校验通过的文件会跳过；
校验不通过时不会静默覆盖，需确认后加 `--force`。`--dest` 可换安装目录；渲染默认只查
`<工作区>/runtime/fonts`，装到自定义目录时需在画布 `RenderPlan.fonts` 写实际路径。`--json` 供 agent 读取结果。

字体只在安装时下载，渲染时不再联网。COS 地址写在 `fonts/manifest.json` 的 `base_url`；换镜像时可用
`--base-url` 或环境变量 `VK_FONT_BASE_URL` 覆盖。已有字体库或内网环境可直接从本地目录复制：

```bash
vk fonts install --source /path/to/fonts
# 或
VK_FONT_SOURCE_DIR=/path/to/fonts vk fonts install --all
```

本地源同样按清单校验，不会把同名的其他版本字体带进渲染。离线环境也可以手动下载清单中的字体文件，
确认 `file` 显示为字体文件后放进实际工作区的 `runtime/fonts/`。

## 渲染前检查

```bash
vk doctor
vk lookup font --json
```

`vk doctor` 的“中文字体”项会逐一检查渲染实际需要的 5 款字体；缺哪款、装到哪个目录、用什么命令补，都在提示里。
`vk lookup font` 返回当前环境实际可读的文件，画布可直接写文件名：

```python
RenderPlan(fonts={
    'VKSans': 'SourceHanSansSC-Heavy.otf',
    'HeiB': 'NotoSansSC-Bold.otf',
})
```

不指定 `fonts` 时使用默认中文字体，默认字幕独立使用 Heavy。
公共 TSX 特效仍用 `staticFile('fonts/<文件名>')`，引擎统一映射实际文件。
Python/PIL 使用 `vk lookup font` 返回的实际路径；不要猜安装位置或系统字体目录。

原生 HTML 把查询结果中的实际字体文件复制到本单 `assets/fonts/`，并用相对路径加载：

```css
@font-face {
  font-family: SubtitleHeavy;
  src: url(assets/fonts/SourceHanSansSC-Heavy.otf);
  font-weight: 900;
}
```

这样页面的预览与离线渲染都只引用本单资源。
Canvas2D/WebGL 画字前必须 `await document.fonts.load('900 48px SubtitleHeavy')`。

## 清单中的字体

| 用途 | 文件 |
|---|---|
| 中文、字幕、粗黑大字 | `NotoSansSC.ttf`、`NotoSansSC-Bold.otf`、`SourceHanSansSC-Heavy.otf` |
| 宋体标题 | `SourceHanSerifSC-Bold.otf` |
| 手写、展示字 | `MaShanZheng-Regular.ttf`、`LongCang-Regular.ttf`、`SmileySans-Oblique.ttf` |
| 站酷展示字 | `ZCOOLKuaiLe-Regular.ttf`、`ZCOOLQingKeHuangYou-Regular.ttf`、`ZCOOLXiaoWei-Regular.ttf` |
| 拉丁、海外字幕 | `Inter-VF.ttf`、`TikTokSans-VF.ttf`、`Montserrat-VF.ttf`、`Anton-Regular.ttf`、`LuckiestGuy-Regular.ttf` |
| 日韩标题、Emoji | `DelaGothicOne-Regular.ttf`、`BlackHanSans-Regular.ttf`、`NotoColorEmoji.ttf` |

阿里普惠体不随包分发：免费商用许可不等于第三方软件再分发许可。
有相应授权的部署可通过 `runtime/fonts/` 提供，不影响清单里的其他字体。

## 再分发与许可

这 18 款字体都按原文件分发，未做字形修改；许可证允许随软件再分发。仓库保留每款字体的许可证原文：

- 17 款为 SIL Open Font License 1.1：允许使用、修改和再分发；再分发时保留版权声明与许可证，修改版不得使用保留字体名（如 Source）。
- `LuckiestGuy-Regular.ttf` 为 Apache-2.0：再分发时保留许可证与声明。

清单里的 `license_file` 指向仓库中的许可证原文，`license_source` 指向上游许可证地址。
字体包在 COS 上同时提供 `LICENSE-*.txt`，手动下载字体时可一并取用。

## 资源位置

- Git 只保留 `fonts/manifest.json` 与许可证，不跟踪字体二进制。
- 外部字体源：当前工作区的 `runtime/fonts/`，由 `vk fonts install` 下载、复制或手工放入。
- 发布包位置：VideoKit 包根的 `fonts/`；wheel 不再要求内置字体二进制，安装后按需下载。
- wheel 安装后：`videokit.host.resource_root() / 'fonts'`，由引擎解析，不手写 `site-packages` 路径。
- 解析顺序是画布显式路径、工作区同名覆盖、随包或已安装的标准字体。
- 旧画布的 `runtime/fonts/<文件名>` 写法继续兼容：按文件名解析到工作区或随包的标准字体。
  此兼容用于既有技能与画布，不需迁移生产工单；新画布只写文件名或查询返回路径。

扩展字体须是目录内的真实文件；目录本身可链接到受信字体库，不通过单个文件软链暴露库外文件。
