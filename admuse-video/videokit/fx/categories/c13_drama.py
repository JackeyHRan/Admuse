"""特效类·短剧包装 —— 片名卡 / 人物定格介绍 / 时间地点卡 / 下集预告 / 物件标注 / 剧名角标

六件共用 style 五选一（同一条片子全族同 style）：
  ink 墨韵（古偶/穿越/年代）· gold 鎏金（熟龄正剧/豪门/家族）· bold 爆款（打脸逆袭/高冲突）·
  film 电影感（都市/悬疑/恋综/职场）· warm 烟火（家长里短/生活流/温情）。
几何 1080×1920 设计基准、随画幅等比；默认版位已避开字幕区（1080 基准 y 1140–1320）与底部保留带。
"""
from __future__ import annotations

from ..registry import FxSpec, _s, category, register

category('drama', '短剧包装', '竖屏短剧片名卡、人物定格介绍、时间地点卡、下集预告、物件标注、剧名角标（五套风格）',
         group='text', tags=('短剧', '剧情', '墨韵', '鎏金', '爆款', '电影感', '烟火'))

DRAMA_STYLES = ('ink', 'gold', 'bold', 'film', 'warm')
_STYLE = (str, False, "风格：ink 墨韵（古偶/年代）| gold 鎏金（熟龄正剧/豪门，默认）| bold 爆款（打脸逆袭）"
                      "| film 电影感（都市/悬疑/恋综）| warm 烟火（家长里短/温情）；全片同一个")

register(FxSpec('drtitle', 'overlay', tsx='fx/vk/drama::DrTitle',
                schema=_s(title=(str, True, '剧名（≤8 字为宜，按字数自动缩字号）'),
                          ep=(str, False, "集数，如 '第1集'"),
                          tagline=(str, False, '一句剧情钩子小字（可选，≤14 字）'),
                          style=_STYLE,
                          y=(int, False, '标题块中心 y @1080 基准（默认 960=胸口；人脸偏低时可调到 420–600 放头顶留白处）')),
                doc='短剧片名卡：大字剧名+集数+可选钩子小字，按 style 墨晕/金线光扫/冲击缩放/遮幅/手绘下划线入场；'
                    '放在第一句冲突台词之后（约 3–5s），1.8–2.5s',
                demo={'title': '领子这点事', 'ep': '第1集', 'tagline': '一瓶二十九块九，婆媳翻了脸', 'style': 'gold'}),
         'drama')
register(FxSpec('drname', 'overlay', tsx='fx/vk/drama::DrName',
                schema=_s(name=(str, True, '人物姓名（大字，2–4 字）'),
                          role=(str, False, "身份关系小字（如 '主角母亲'、'婆婆 · 退休挡车工'，≤10 字）"),
                          note=(str, False, '再一列人设小字（可选，≤10 字）'),
                          side=(str, False, "'left'（默认）|'right'：放在人物脸旁的留白侧"),
                          dir=(str, False, "'v'（默认，竖排）|'h'（横排：姓名+细线+身份）"),
                          style=_STYLE,
                          x=(int, False, '离画面左/右边距 @1080 基准（竖排默认 96，横排 72）'),
                          y=(int, False, '顶 y @1080 基准（竖排默认 300=头顶附近起笔；横排默认 860）')),
                doc='人物出场字卡：默认竖排书法人名+细竖线+竖排身份小字，逐字显现，直接压在人物首个特写旁，'
                    '无底色无压暗（真实短剧通行版式）；2–3s，一次一人，放在脸旁留白侧不压脸',
                demo={'name': '周桂兰', 'role': '婆婆 · 退休挡车工', 'style': 'ink'}),
         'drama')
register(FxSpec('drtime', 'overlay', tsx='fx/vk/drama::DrTime',
                schema=_s(text=(str, True, "时间/地点（如 '三天前'、'第二天清晨'）"),
                          sub=(str, False, "补充小字（如 '老周家·厨房'）"),
                          pos=(str, False, "'corner'（默认，左上）|'center'（居中，跳时转场用）"),
                          style=_STYLE,
                          y=(int, False, 'y @1080 基准（corner 默认 250 为顶；center 默认 620 为中心）')),
                doc='时间/地点卡：左上角细线小字或居中两侧细线大字；film 逐字打字机，其余淡入滑入；1.5–2s',
                demo={'text': '三天前', 'sub': '老周家 · 厨房', 'style': 'gold'}),
         'drama')
register(FxSpec('drnext', 'overlay', tsx='fx/vk/drama::DrNext',
                schema=_s(tail=(str, False, "大字（默认 '未完待续'；传 '' 不显示）"),
                          text=(str, False, '悬念小字（可选，\\n 分列/分行，每段 ≤12 字，≤3 段）'),
                          label=(str, False, "横排时的标签（如 '下集预告'；默认不显示）"),
                          dir=(str, False, "'v'（默认，竖排压在画面一侧）|'h'（居中横排）"),
                          side=(str, False, "竖排时 'right'（默认）|'left'"),
                          dim=(bool, False, '加暗角（默认 false；画面不压暗不黑屏）'),
                          style=_STYLE,
                          x=(int, False, '竖排离边距 @1080 基准（默认 90）'),
                          y=(int, False, '竖排顶 y / 横排中心 y @1080 基准（默认 380 / 760）')),
                doc='集尾「未完待续」：默认竖排书法大字逐字显现，压在最后一镜一侧（不黑屏、不压暗），'
                    '可加 1–3 列悬念小字；替代黑屏 epnext；放在最后 2.5–4s',
                demo={'tail': '未完待续', 'text': '亲家母拎来一件黄衬衫', 'style': 'ink'}),
         'drama')
register(FxSpec('drmark', 'overlay', tsx='fx/vk/drama::DrMark',
                schema=_s(text=(str, True, '标注文字（品名或已确认卖点原文，≤8 字）'),
                          sub=(str, False, '补充小字（如规格/价格）'),
                          x=(int, False, '指向点 x @1080 基准（商品所在处，默认 540）'),
                          y=(int, False, '指向点 y @1080 基准（默认 980）'),
                          side=(str, False, "'right'（默认，文字在指向点右上）|'left'"),
                          style=_STYLE),
                doc='物件标注：圆点脉冲+折线指向商品，旁边简短文字；产品段专用，替代黄色贴纸 popword/红价签 taglabel；'
                    '全片 ≤3 处',
                demo={'text': '免洗去渍', 'sub': '200g · 29.9元', 'x': 380, 'y': 1000, 'style': 'gold'}),
         'drama')
register(FxSpec('drcorner', 'overlay', tsx='fx/vk/drama::DrCorner',
                schema=_s(title=(str, True, '剧名'),
                          ep=(str, False, "集数，如 '第1集'"),
                          opacity=(float, False, '整体不透明度（默认 0.9）'),
                          style=_STYLE,
                          y=(int, False, '顶 y @1080 基准（默认 92）')),
                doc='常驻剧名角标：左上小号「剧名 第X集」，片名卡结束后挂到片尾（可选）',
                demo={'title': '领子这点事', 'ep': '第1集', 'style': 'gold'}),
         'drama')
