"""videokit.packaging —— 竖版（9:16）包装规范：标题标语区 / 文字模版区 / 字幕区 / 底部保留带。

出处：《竖版视频包装规范》三张规范图（标题标语规范 / 文字模版规范 / 字幕规范）。
所有常量都按 **720×1280 设计稿口径** 给；`zones()` 按画幅等比换算成成片像素
（竖版 720×1280 → ×1、1080×1920 → ×1.5），画布与守卫都从这里取数，别各写一套。

| 区 | 点位（720×1280） | 字号 / 细则 |
|---|---|---|
| 标题标语区 | 上边线距顶 154，区高 160，区宽 627 | 主标题 80；副标题 70、行距 10；两行主标题也按 80；带底色块时整体高 ≤160 |
| 文字模版（花字）区 | 下边线距底 552，区高 160，区宽 627 | 文字模版缩放到高 80、花字字号 50；区内垂直居中、水平随机 |
| 字幕区 | 下边线距底 400，区高 120，区宽 627 | 字号 42、白字＋4px 纯黑描边（无底板），每行 ≤12 字 |
| 底部保留带 | 最下 196 | 平台 UI / 后期工程贴警示语，自己的字不要进 |

三个区左右各留 46px（627 + 46×2 ≈ 720）。
"""
from __future__ import annotations

from dataclasses import dataclass

# ── 设计稿基准（720×1280）────────────────────────────────────────
BASE_WIDTH = 720
BASE_HEIGHT = 1280

SIDE_MARGIN = 46            # 三个区左右边距
BAND_WIDTH = 627            # 三个区共用区宽

TITLE_TOP = 154             # 标题标语区上边线距画面顶
TITLE_HEIGHT = 160          # 标题标语区高（带底色块时整体高也不超这个）
TITLE_MAIN_FONT = 80        # 主标题字号（单行 / 两行同一口径）
TITLE_SUB_FONT = 70         # 副标题字号
TITLE_LINE_GAP = 10         # 副标题与主标题行距

FLOWER_BOTTOM = 552         # 文字模版（花字）区下边线距画面底
FLOWER_HEIGHT = 160         # 文字模版区高
FLOWER_TEMPLATE_HEIGHT = 80 # 文字模版（图）缩放后的高度
FLOWER_FONT = 50            # 花字字号

SUBTITLE_BOTTOM = 400       # 字幕区下边线距画面底
SUBTITLE_HEIGHT = 120       # 字幕区高（两行）
SUBTITLE_FONT = 42          # 字幕字号（初版规范图 36 → 40 → 42，2026-10-28 用户确认）
SUBTITLE_MAX_CHARS = 12     # 字幕每行最多字数
SUBTITLE_STROKE = 4         # 字幕描边宽度（px，720 基准；白字＋纯黑字体描边，无底板）
SUBTITLE_FONT_FAMILY = 'NotoSansSC'   # 字体文件由 VideoKit 包内资源提供，不依赖宿主

# 横版字幕（1920×1080 设计稿）：贴底单行窄条；横版不按竖版等比缩放
LANDSCAPE_SUBTITLE_WIDTH = 650
LANDSCAPE_SUBTITLE_HEIGHT = 60
LANDSCAPE_SUBTITLE_BOTTOM = 40
LANDSCAPE_SUBTITLE_FONT = 36
LANDSCAPE_SUBTITLE_MAX_CHARS = 18

BOTTOM_KEEP = 196           # 底部保留带（平台 UI / 警示语）

BANDS = ('title', 'flower', 'subtitle')


@dataclass(frozen=True)
class Zones:
    """某个画幅下的规范点位（成片像素）。

    默认 720×1280；`zones(1080, 1920)` 得到 ×1.5 后的实际像素。
    区盒一律返回 (x0, y0, x1, y1)，原点在画面左上角。
    """

    width: int = BASE_WIDTH
    height: int = BASE_HEIGHT
    scale: float = 1.0

    def px(self, design: float) -> int:
        """设计稿像素 → 成片像素（四舍五入）。"""
        return int(round(design * self.scale))

    # ── 共用几何 ──
    @property
    def side_margin(self) -> int:
        return self.px(SIDE_MARGIN)

    @property
    def band_width(self) -> int:
        return self.px(BAND_WIDTH)

    @property
    def band_x(self) -> tuple[int, int]:
        """区盒左右边界：区宽居中，左右余量平分（720 下≈46）。"""
        x0 = int(round((self.width - BAND_WIDTH * self.scale) / 2))
        return x0, x0 + self.band_width

    # ── 标题标语区 ──
    @property
    def title_box(self) -> tuple[int, int, int, int]:
        x0, x1 = self.band_x
        y0 = self.px(TITLE_TOP)
        return x0, y0, x1, y0 + self.px(TITLE_HEIGHT)

    @property
    def title_main_font(self) -> int:
        return self.px(TITLE_MAIN_FONT)

    @property
    def title_sub_font(self) -> int:
        return self.px(TITLE_SUB_FONT)

    @property
    def title_line_gap(self) -> int:
        return self.px(TITLE_LINE_GAP)

    # ── 文字模版（花字）区 ──
    @property
    def flower_box(self) -> tuple[int, int, int, int]:
        x0, x1 = self.band_x
        y1 = self.height - self.px(FLOWER_BOTTOM)
        return x0, y1 - self.px(FLOWER_HEIGHT), x1, y1

    @property
    def flower_template_height(self) -> int:
        return self.px(FLOWER_TEMPLATE_HEIGHT)

    @property
    def flower_font(self) -> int:
        return self.px(FLOWER_FONT)

    # ── 字幕区 ──
    @property
    def subtitle_box(self) -> tuple[int, int, int, int]:
        x0, x1 = self.band_x
        y1 = self.height - self.px(SUBTITLE_BOTTOM)
        return x0, y1 - self.px(SUBTITLE_HEIGHT), x1, y1

    @property
    def subtitle_font(self) -> int:
        return self.px(SUBTITLE_FONT)

    # ── 底部保留带 ──
    @property
    def bottom_keep_top(self) -> int:
        """保留带上沿 y：自己的字要落在它上面。"""
        return self.height - self.px(BOTTOM_KEEP)

    def box(self, band: str) -> tuple[int, int, int, int]:
        if band == 'title':
            return self.title_box
        if band == 'flower':
            return self.flower_box
        if band == 'subtitle':
            return self.subtitle_box
        raise ValueError(f'未知的包装区 {band!r}（可选：{"/".join(BANDS)}）')

    def describe(self) -> str:
        """一句话报点位（日志 / 守卫提示用）。"""
        t, f, s = self.title_box, self.flower_box, self.subtitle_box
        return (f'标题区 y{t[1]}–{t[3]}、花字区 y{f[1]}–{f[3]}、字幕区 y{s[1]}–{s[3]}'
                f'（{self.width}×{self.height}，×{self.scale:g}）')


def scale_of(width: int, height: int) -> float:
    """画幅 → 规范缩放系数。

    竖版按画面高对 1280 等比（`bottom = 400 × 画面高/1280`，与守卫口径一致）；
    横版不缩放（横版排版走各自的画布坐标，这套规范只管竖版）。
    """
    if width >= height:
        return 1.0
    return height / BASE_HEIGHT


def zones(width: int = BASE_WIDTH, height: int = BASE_HEIGHT) -> Zones:
    """取某个画幅的包装规范点位。"""
    return Zones(width=width, height=height, scale=scale_of(width, height))


PORTRAIT = zones()          # 720×1280 规范原点位，画布可直接用


def title_top(width: int = BASE_WIDTH, height: int = BASE_HEIGHT) -> int:
    """标题标语区上边线 y（画布算坐标时最常用的一条）。"""
    return zones(width, height).title_box[1]


def flower_top(width: int = BASE_WIDTH, height: int = BASE_HEIGHT) -> int:
    """花字区上边线 y。"""
    return zones(width, height).flower_box[1]


def subtitle_top(width: int = BASE_WIDTH, height: int = BASE_HEIGHT) -> int:
    """字幕区上边线 y。"""
    return zones(width, height).subtitle_box[1]


__all__ = ['BASE_WIDTH', 'BASE_HEIGHT', 'SIDE_MARGIN', 'BAND_WIDTH', 'TITLE_TOP', 'TITLE_HEIGHT',
           'TITLE_MAIN_FONT', 'TITLE_SUB_FONT', 'TITLE_LINE_GAP', 'FLOWER_BOTTOM', 'FLOWER_HEIGHT',
           'FLOWER_TEMPLATE_HEIGHT', 'FLOWER_FONT', 'SUBTITLE_BOTTOM', 'SUBTITLE_HEIGHT',
           'SUBTITLE_FONT', 'SUBTITLE_MAX_CHARS', 'SUBTITLE_STROKE', 'SUBTITLE_FONT_FAMILY',
           'LANDSCAPE_SUBTITLE_WIDTH', 'LANDSCAPE_SUBTITLE_HEIGHT', 'LANDSCAPE_SUBTITLE_BOTTOM',
           'LANDSCAPE_SUBTITLE_FONT', 'LANDSCAPE_SUBTITLE_MAX_CHARS', 'BOTTOM_KEEP', 'BANDS', 'Zones', 'zones',
           'scale_of', 'PORTRAIT', 'title_top', 'flower_top', 'subtitle_top']
