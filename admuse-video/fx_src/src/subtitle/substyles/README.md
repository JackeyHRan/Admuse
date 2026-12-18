# 字幕样式（substyles）

一个样式一个文件，**文件名就是样式 id**，也就是画布里 `SubtitlePolicy(style=…)` 填的值。
文件里只写样子（`STYLE`）；名单、说明、排版参数与展示范围在 `videokit/substyles.py` 的 `STYLES` 表，
和特效注册表同一套 `expose` 口径（`both` 界面+Agent / `agent` 只在文档 / `user` 只在界面 / `none` 都不列）。
Python 校验、Studio 下拉与画布文档的样式表都按那张表，不另存一份。

## 加一个样式

1. 复制一个相近的样式文件，改名为新 id（小写蛇形，如 `yellow_title`），只保留 `import` 和 `STYLE`
2. 在 `index.ts` 加一行 `import * as yellowTitle from './yellow_title';`，并往 `MODULES` 里加一对
   `['yellow_title', yellowTitle]`
3. 在 `videokit/substyles.py` 的 `STYLES` 表加一行：

   ```python
   {'id': 'yellow_title', 'label': '黄字标题', 'family': '信息流', 'expose': 'both',
    'doc': '一句话说明样子', 'hl': '强调字怎么画',
    'params': {'pop': 1.0, 'karaoke': False}, 'order': 25},
   ```

   - `expose` 决定给谁看；`none` 只下线入口，工单里写了照样渲染
   - `params.pop` 强调字放大倍率、`params.karaoke` 是否逐字点亮
   - `order` 展示顺序

两边对不上（文件没登记 / 登记了没文件）会直接报错；`tests/test_substyles.py` 也会拦。

## 约定

- 样式文件只引 `./base`（和 `../../j0411/J0411Extras` 取色），不要互相引用，避免循环 import
- `base.ts` 只被样式文件引用，本身不 import 任何样式
- 别名样式（如 `stroke` 与 `stroke_shadow` 同视觉）各占一个文件，保证登记表里没有看不见的样式
