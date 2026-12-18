# 样本怎么跑成片

每个样本是一条完整工单：`canvas/<样本号>/<样本号>.py` 是画布（要生成什么、怎么剪、怎么排版），
`canvas/<样本号>/code/` 是页面源码（有的话）。仓库不带任何图片、视频、音频文件——
所有素材要么按画布里的 `prompt=` 现生成，要么你自己放进去。

## 一、纯生成片（大多数样本）

```bash
vk submit canvas/<样本号>/<样本号>.py      # 提交生成：图片先出，再出镜头
vk collect canvas/<样本号>/<样本号>.py --wait 900   # 收货
vk render canvas/<样本号>/<样本号>.py      # 渲染成片
```

声音：画内口播由视频模型随画面直出（画布写 `voice='native'`）；没有 TTS、没有外部音频依赖。
需要 BGM 的样本默认留空，你在画布 `audio=AudioPlan(bgm=[...])` 里填本地音频即可。

## 二、要裁片长 / 要落页面底片的样本（70 条）

这些画布里有 `CONFORMED`（按帧裁到指定长度）或 `PAGE_MEDIA`（页面要读的底片从哪个镜头来）。
生成收货后，先跑一次准备脚本把结果落回画布要的路径：

```bash
python3 admuse-video/samples/tools/prepare_sample.py canvas/<样本号>/<样本号>.py
```

它做三件事：把镜头成片规整成 `assets/conformed/<镜头>.mp4`；把页面要的底片放到 `PAGE_MEDIA` 写的位置；
把画布用到的字体补到样本目录。加 `--dry-run` 只看计划，`--refresh-clips` 重生成页面专用底片。

## 三、带原生页面的样本（80 个页面目录）

`canvas/<样本号>/code/Cxx/` 目录是页面（`index.html` + `media.js`），画布用一个 `broll` 特效把它当图层叠上去
（`data={'src': 'assets/code/Cxx.mp4'}`）。

**仓库里始终只有页面源码，没有任何渲染好的碎片视频**：`assets/code/Cxx.mp4` 是跑片时在本机临时生成的中间产物
（`.gitignore` 已排除 `code/**/*.mp4` 和 `assets/`），不要预先渲好存进仓库。

要改画面就改页面源码，然后重跑这两步：

```bash
vk render canvas/<样本号>/code/Cxx/index.html -o assets/code/Cxx.mp4   # 每个页面各来一次
vk render canvas/<样本号>/<样本号>.py                                  # 再渲总成片
```

页面要读的媒体（底片/人像/商品图）在画布顶部 `PAGE_MEDIA` 里声明，跑了第二部分的准备脚本就会落好。

## 四、图片槽怎么来的

画布里的图片槽要么有 `prompt=`（现生成，默认就这么用），要么有 `file=`（要用现成图，仓库里没有，
需要你放进去或给这个槽补一句外观描述改成 `prompt=`）。当前所有样本的图片槽都已配好 `prompt=`，
可以直接生成；`NEEDS_MEDIA.md` 列出仍需要外部文件的槽（当前为 0 个）。

## 五、还没准备好的样本（48 条）

`vk check` 会拦下它们，报「镜头 Sxx 的素材（source）找不到文件」，分两种：

- **页面底片类（29 条）**：镜头用的是页面渲出来的那段中间产物（`assets/code/Cxx.mp4`）。按上面第三节在本机把每个页面渲一次就好（渲完即用即弃，不进仓库）。
- **原片裁切类（14 条）**：镜头写的是从原片裁的片段（`assets/conformed/Sxx.mp4`），仓库不带原片。
  两种做法：把你手里的原片放到 `assets/reference/` 并跑 `tools/prepare_sample.py`；
  或者把画布里的 `REGEN` 填上这些镜头号（`REGEN = {'S01'}`），让它们按提示词重新生成。

其余 74 条已经可以直接跑通。
