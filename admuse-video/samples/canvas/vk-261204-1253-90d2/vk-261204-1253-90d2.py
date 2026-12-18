# 跑法：① vk submit/collect 生成素材 → ② python3 admuse-video/samples/tools/prepare_sample.py 本画布 → ③ vk render 本画布（跑法见 admuse-video/samples/HOWTO.md）
"""🍹 视频饮料特色视频 · 15.042s 720×1280 竖屏。单镜头画布。

可以使用已有素材渲染，也可以按画布提示词生成镜头。
"""
from videokit.model import Project, RenderPlan, Seconds, Shot, SubtitlePolicy

SHOT = Shot(id='S01', kind='broll', voice='silent', subs=False)

PROJECT = Project(
    title='vk-261204-1253-90d2',
    shots=[SHOT],
    render=RenderPlan(width=720, height=1280, fps=24),
    subtitle=SubtitlePolicy(enabled=False),
)

# >>> regen (REGEN 指定按提示词生成的镜头)
REGEN = {'S01'}

GEN_SPECS = {
    'S01': dict(
        action=(
        '[图片]以所提供的橙汁产品图作为唯一视觉参考，生成一支 15 秒、9:16 竖屏、电影级写实风格的高端冷压橙汁广告。必须全程准确保持原产品的透明玻璃瓶造型、瓶身比例、金橙色果汁、米白色长方形标签、黑色品类文字“橙汁”及“100% COLD-PRESSED ORANGE JUICE”说明，包装不可变形，文字不可改变或乱码，产品始终是画面主角。'
        ''
        '0–3 秒：纯净的象牙白摄影棚中，橙汁瓶立于带有轻微倒影的台面上。温暖的清晨阳光从侧后方穿过玻璃瓶，照亮通透浓郁的金橙色果汁。镜头缓慢向前推进，瓶身布满细腻、真实的冷凝水珠，品牌标签正对镜头并清晰可见。'
        ''
        '3–6 秒：切换至超微距高速摄影。冷凝水珠沿玻璃瓶缓缓滑落，一颗新鲜橙子在瓶身旁被切开，橙皮精油、水雾和微小汁液瞬间迸发。橙子切片以慢动作优雅旋转，经过产品周围，但绝不遮挡标签。'
        ''
        '6–10 秒：MUSE 橙汁从瓶中顺滑倒入透明水晶杯，浓郁的金橙色液体形成漂亮流线。冰块落入杯中，激起真实、受控的果汁飞溅；微小果肉、杯壁水珠与光线穿过果汁的细节清晰可见。使用 120fps 超慢动作、极近距离特写和自然的液体物理效果。'
        ''
        '10–13 秒：镜头围绕瓶身进行流畅的 180° 环绕运动，鲜橙切片、细腻水雾和金色液体飞溅在空中形成优雅弧线。瓶身保持稳定、完整、清晰，MUSE 标签始终朝向镜头，不出现跳动或形变。'
        ''
        '13–15 秒：最终产品英雄镜头。完整的 橙汁瓶与盛满橙汁的透明玻璃杯位于画面中央，周围点缀切开的新鲜橙子、少量绿叶、冰块和凝固的金橙色飞溅。背景为柔和的象牙白渐变，温暖金色逆光勾勒瓶身轮廓。镜头轻微推进后稳定定格，以清晰的正面品牌标签结束。'
        ''
        '整体风格：超写实高端饮料商业广告，精品生活方式品牌质感，清新、自然、纯净、明亮、克制；象牙白、鲜橙色与琥珀金配色；电影级灯光，柔和逆光，浅景深，真实玻璃折射，精确高光，细腻冷凝水珠，符合物理规律的液体运动，丝滑连贯的镜头衔接，4K 商业广告质感。'
        ''
        '音效：轻柔清晨氛围声、鲜橙切开声、细腻水雾声、冰块清脆碰撞声、顺滑倒汁声和高级液体 ASMR；搭配轻盈、现代、极简的品牌音乐，结尾以清脆冰块声收束。'
        ''
        '负面要求：不得更换或重新设计包装，不得改变瓶型、产品比例、果汁颜色和标签版式；不得生成错误品牌名、乱码、模糊文字、多余文字、多余瓶子、多瓶口、多瓶盖、塑料瓶、易拉罐、手部、人物、吸管或其他品牌；避免标签被遮挡、瓶身闪烁、画面跳变、物体穿模、液体倒流、不自然飞溅、玻璃结构错误、廉价感、卡通感、过度饱和、过度曝光、杂乱背景和生硬转场。'
    ),
        duration=15.0,
    ),
}

REGEN_BACKEND = 'h3'
REGEN_RESOLUTION = '720p'
REGEN_SECONDS = 15.0

if REGEN:
    from videokit.model import GenPlan as _GenPlan
    from videokit.model import Seconds as _Seconds
    PROJECT.gen = _GenPlan(backend=REGEN_BACKEND, resolution=REGEN_RESOLUTION,
                           duration_default=_Seconds(REGEN_SECONDS))
    _shots = []
    for _s in PROJECT.shots:
        if _s.id in REGEN:
            _sp = GEN_SPECS.get(_s.id, {})
            if _sp.get('action'):
                _s.action = _sp['action']
            if _sp.get('duration'):
                _s.duration = _Seconds(_sp['duration'])
            _s.source = None
        _shots.append(_s)
    PROJECT.shots = tuple(_shots)
# <<< regen
