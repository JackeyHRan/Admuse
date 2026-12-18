"""Product montage typography faithful to the supplied reference films."""
from ..registry import FxSpec, category, register, _s

category('montage', '商品蒙太奇', '原片钩子条、刷条、逐字标签、阶梯字和青条；撞色时仅增强柔光或切字色变体', group='text', tags=('商品蒙太奇', '带货'))

register(FxSpec('pmbanner', 'overlay', tsx='fx/vk/pmkit::TopBanner', schema=_s(
        text=(str, True, '钩子文案'),
        bg=(str, False, '条底色，默认 #576F46（原片绿）'),
        color=(str, False, '字色，默认 #FFFFFF；与条底对比 <3 自动换黑/白'),
        lx=(int, False, '左 x'),
        top=(int, False, '顶 y'),
        w=(int, False, '条宽'),
        h=(int, False, '条高'),
        fontSize=(int, False, '字号'),
        letterSpacing=(int, False, '字距'),
        font=(str, False, '字体名（RenderPlan fonts 键），默认 HeiB'),
        adaptive=(bool, False, '默认自动背景采样；false 保留原片样式，不适配')), doc='顶部钩子条'+'；横版默认照参考 8ad1，竖版按 720×1280 常用位；坐标为成片像素', demo={'text': '顶部钩子条'}), 'montage')

register(FxSpec('pmgrab', 'overlay', tsx='fx/vk/pmkit::GrabBand', schema=_s(
        text=(str, True, '刷条文案'),
        fill=(str, False, '刷条色，默认 #799E62（原片橄榄绿）'),
        color=(str, False, '字色，默认 #FFFFFF'),
        lx=(int, False, '左 x'),
        top=(int, False, '顶 y'),
        fontSize=(int, False, '字号'),
        letterSpacing=(int, False, '字距'),
        font=(str, False, '字体名（RenderPlan fonts 键），默认 HeiB'),
        adaptive=(bool, False, '默认自动背景采样；false 保留原片样式，不适配')), doc='手绘刷条'+'；横版默认照参考 8ad1，竖版按 720×1280 常用位；坐标为成片像素', demo={'text': '手绘刷条'}), 'montage')

register(FxSpec('pmlabel', 'overlay', tsx='fx/vk/pmkit::LeftLabel', schema=_s(
        text=(str, True, '卖点标签'),
        style=(str, False, 'green（默认深色字）/ white（白字变体）'),
        color=(str, False, '字色（默认 #0A5A38 / 白字变体 #FFFFFF）'),
        alt=(str, False, '对比不足时比较另一变体色（缺省=同色相自动加深/提亮）'),
        wavy=(bool, False, '下方波浪线'),
        wavyColor=(str, False, '波浪线色，默认 #A6DC2E'),
        lx=(int, False, '左 x'),
        top=(int, False, '顶 y'),
        fontSize=(int, False, '字号'),
        letterSpacing=(int, False, '字距'),
        font=(str, False, '字体名（RenderPlan fonts 键），默认 HeiB'),
        backing=(bool, False, '浅色半透明圆角衬底（true=米白 rgba(247,242,232,.78)），深色背景上提升可读性'),
        underline=(bool, False, '文字下方白色直线下划线（默认 rgba(255,255,255,.92)）'),
        underlineColor=(str, False, '下划线颜色'),
        underlineHeight=(int, False, '下划线厚度，默认 4px'),
        adaptive=(bool, False, '默认自动背景采样；false 保留原片样式，不适配')), doc='逐字卖点标签与波浪线'+'；横版默认照参考 8ad1，竖版按 720×1280 常用位；坐标为成片像素', demo={'text': '天然植萃', 'wavy': True}), 'montage')

register(FxSpec('pmstack', 'overlay', tsx='fx/vk/pmkit::Stack', schema=_s(
        lines=(list, True, '行文本数组（建议 3 行）'),
        color=(str, False, '字色，默认 #0A5A38'),
        alt=(str, False, '另一变体色；按各行最差对比统一选色，三行不分开变色'),
        lx=(int, False, '首行左 x'),
        top=(int, False, '首行顶 y'),
        gap=(int, False, '行距，默认 78'),
        indent=(int, False, '逐行右移，默认 44'),
        fontSize=(int, False, '字号'),
        letterSpacing=(int, False, '字距'),
        font=(str, False, '字体名（RenderPlan fonts 键），默认 HeiB'),
        adaptive=(bool, False, '默认自动背景采样；false 保留原片样式，不适配')), doc='三行阶梯字'+'；横版默认照参考 8ad1，竖版按 720×1280 常用位；坐标为成片像素', demo={'lines': ['滋 养', '补 水', '保 湿']}), 'montage')

register(FxSpec('pmendtitle', 'overlay', tsx='fx/vk/pmkit::EndTitle', schema=_s(
        line1=(str, True, '第一行（品牌）'),
        line2=(str, True, '第二行（促销语）'),
        color1=(str, False, '行1色，默认 #151515'),
        color2=(str, False, '行2色，默认 #448574'),
        alt1=(str, False, '行1另一变体色'),
        alt2=(str, False, '行2另一变体色'),
        top1=(int, False, '行1顶 y'),
        top2=(int, False, '行2顶 y'),
        fontSize1=(int, False, '行1字号，默认 56'),
        fontSize2=(int, False, '行2字号，默认 44'),
        letterSpacing1=(int, False, '行1字距，默认 3'),
        letterSpacing2=(int, False, '行2字距，默认 12'),
        font1=(str, False, '行1字体名，默认 VKSans'),
        font2=(str, False, '行2字体名，默认 HeiB'),
        adaptive=(bool, False, '默认自动背景采样；false 保留原片样式，不适配')), doc='居中双行尾卡'+'；横版默认照参考 8ad1，竖版按 720×1280 常用位；坐标为成片像素', demo={'line1': '品牌主张', 'line2': '清爽每一天'}), 'montage')

register(FxSpec('pmname', 'overlay', tsx='fx/vk/pmkit::PName', schema=_s(
        text=(str, True, '品名'),
        color=(str, False, '字色，默认 #5E9E8C'),
        alt=(str, False, '对比不足时优先比较另一变体色，再加低强度字形柔光'),
        top=(int, False, '顶 y'),
        fontSize=(int, False, '字号'),
        letterSpacing=(int, False, '字距'),
        font=(str, False, '字体名（RenderPlan fonts 键），默认 HeiB'),
        adaptive=(bool, False, '默认自动背景采样；false 保留原片样式，不适配')), doc='上方品名文字（不是底部品名条）'+'；横版默认照参考 8ad1，竖版按 720×1280 常用位；坐标为成片像素', demo={'text': '清爽修护面膜'}), 'montage')

register(FxSpec('pmglass', 'overlay', tsx='fx/vk/pmkit::GlassPanel', schema=_s(
        text=(str, True, '玻璃条文案'),
        font=(str, False, '字体名（RenderPlan fonts 键），默认 HeiB'),
        color=(str, False, '字色，默认 #2E5C4A'),
        tint=(str, False, '玻璃底色，默认 #FFF9F0'),
        alpha=(float, False, '玻璃底不透明度，默认 0.55'),
        blur=(int, False, '背景模糊半径 px，默认 16'),
        radius=(int, False, '圆角 px，默认 20'),
        lx=(int, False, '左 x'),
        top=(int, False, '顶 y'),
        w=(int, False, '条宽'),
        h=(int, False, '条高'),
        fontSize=(int, False, '字号'),
        letterSpacing=(int, False, '字距')), doc='半透明毛玻璃底块（真实背景模糊）'+'；横版默认照参考 8ad1，竖版按 720×1280 常用位；坐标为成片像素', demo={'text': '银耳多糖 × 秋葵精华'}), 'montage')

COMMON = _s(adaptive=(bool, False, '默认自动背景采样；false 保留原片样式'),
            fin=(float, False, '淡入秒；0 硬上'), fout=(float, False, '淡出秒；0 保持到窗尾'),
            off=(float, False, '局部秒数到点硬关'), color=(str, False, '原片字色'),
            alt=(str, False, '原片另一字色变体'))
register(FxSpec('pmtext', 'overlay', tsx='fx/vk/pmcyan::CyanText', schema={**COMMON, **_s(
    text=(str, True, '单行文案'), parts=(list, False, '局部双色 [{text,color}]'),
    lx=(int, False, '左 x，默认 132'), right=(int, False, '右对齐时距右缘；设置后左边自动释放'),
    top=(int, False, '顶 y，默认 414'), fontSize=(int, False, '字号，默认 44'),
    letterSpacing=(int, False, '字距，默认 3'), weight=(int, False, '字重，默认 800'),
    font=(str, False, '字体名，默认 VKSans'), shadow=(str, False, '原片柔光'))},
    doc='青条参考的单行/局部双色花字；几何为成片像素，淡入淡出按秒', demo={'text':'清爽修护'}), 'montage')
register(FxSpec('pmbar', 'overlay', tsx='fx/vk/pmcyan::CyanBar', schema={**COMMON, **_s(
    text=(str, True, '青条文案'), fill=(str, False, '底色，默认 #7EB3B6'),
    alpha=(float, False, '原片底条透明度，默认 0.55；撞色/杂背景时仅增强透明度与柔光'),
    lx=(int, False, '左 x，默认 680'), top=(int, False, '顶 y，默认 136'),
    w=(int, False, '宽，默认 560'), h=(int, False, '高，默认 58'),
    fontSize=(int, False, '字号，默认 36'), letterSpacing=(int, False, '字距，默认 4'),
    weight=(int, False, '字重，默认 700'))}, doc='原片半透明青条白字，不替换为黑白实底卡',
    demo={'text':'清透冰凉 舒缓红敏','lx':80,'top':260}), 'montage')
register(FxSpec('pmcard', 'overlay', tsx='fx/vk/pmcyan::CyanCard', schema={**COMMON, **_s(
    line1=(str, True, '品牌行'), line2=(str, True, '副行'), top1=(int, False, '行1顶，默认310'),
    top2=(int, False, '行2顶，默认374'), fontSize1=(int, False, '行1字号，默认62'),
    fontSize2=(int, False, '行2字号，默认38'), letterSpacing1=(int, False, '行1字距，默认6'),
    letterSpacing2=(int, False, '行2字距，默认5'))}, doc='青条参考片尾纯白双行品牌卡，无新增描边或位移动效',
    demo={'line1':'品牌主张','line2':'清爽每一天'}), 'montage')
register(FxSpec('pmintro', 'full', tsx='fx/vk/pmcyan::Intro', needs_assets=('img',),
    schema=_s(img=(str, True, '本单片头图片'), fin=(float, False, '淡入秒，建议0'),
              fout=(float, False, '淡出秒，建议0'), off=(float, False, '内容硬关秒')),
    doc='本单片头整帧卡图，图片来自本单资产，不引用客户原片'), 'montage')
