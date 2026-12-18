# 按需配置 TokenHub

适用于用户已选择通过 TokenHub 调用 VideoKit 媒体生成、ASR 或 Studio 对话的场景。按当前任务选择服务，已有可用服务可直接复用。本地渲染见[首次启动](first-start.md)。

| 用途 | 服务 ID |
|---|---|
| Studio 对话 | `deepseek-v4.1-flash` |
| 生图 | `hy-image-v3.5-preview` |
| 生视频 | `minimax-video-h3` |
| 配音 | `minimax-speech-2.8-hd` |
| 语音识别 | `hy-asr-3.0-preview` |

1. 需要用 CLI 管理 TokenHub 服务时，运行 `npm install -g tencent-tokenhub-cli`。
2. 用 `thcli auth status --site cn --region ap-guangzhou` 查看登录状态。未登录时运行 `thcli auth login --site cn --region ap-guangzhou`，由用户在浏览器页面授权。用 `thcli endpoint list --site cn --region ap-guangzhou` 查看所需服务的状态。
3. 所需服务已显示 `ACTIVE / TOKEN / on` 时直接使用。服务尚未开通时，用下列命令预演，将 `<服务 ID>` 换成上表中的相应值。开通后按量计费，经用户确认后再去掉 `--dry-run` 执行，并按 CLI 提示操作。

   ```sh
   thcli endpoint postpaid on --site cn --region ap-guangzhou --endpoint '<服务 ID>' --dry-run
   ```

4. 在启动 VideoKit 或 Studio 的环境中设置同站点且有相应模型访问权限的 `TOKENHUB_API_KEY_PERSONAL`。使用表中的混元生图模型时设置 `TOKENHUB_IMAGE_MODEL=hy-image-v3.5-preview`。运行 `vk providers check` 检查本地配置。收到 402 时，查看报错对应的服务状态。[TokenHub API Key 管理](https://console.cloud.tencent.com/tokenhub/apikey?regionId=1)

媒体生成测试见[单次生成](raw-generation.md)。

## TokenHub 语音识别

选择 TokenHub 转写时，按上面的流程启用 `hy-asr-3.0-preview` 并配置 `TOKENHUB_API_KEY_PERSONAL`。转写会将提取后的音频发送到服务端。命令、句级时间和其他后端的选择见[语音转写](asr.md)。
