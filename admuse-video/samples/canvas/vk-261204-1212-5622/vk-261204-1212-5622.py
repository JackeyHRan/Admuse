# 跑法：① vk submit/collect 生成素材 → ② python3 admuse-video/samples/tools/prepare_sample.py 本画布 → ③ vk render 本画布（跑法见 admuse-video/samples/HOWTO.md）
"""👜 奔跑时商品中央固定 · 10.042s 720×1280 竖屏。单镜头画布。

可以使用已有素材渲染，也可以按画布提示词生成镜头。
"""
from videokit.model import Project, RenderPlan, Seconds, Shot, SubtitlePolicy

SHOT = Shot(id='S01', kind='broll', voice='silent', subs=False)

PROJECT = Project(
    title='vk-261204-1212-5622',
    shots=[SHOT],
    render=RenderPlan(width=720, height=1280, fps=24),
    subtitle=SubtitlePolicy(enabled=False),
)

# >>> regen (REGEN 指定按提示词生成的镜头)
REGEN = {'S01'}

GEN_SPECS = {
    'S01': dict(
        action=(
        '竖屏 9:16 商业广告，10 秒。第一铁律：这只酒红色漆皮方形手提包在 10 秒内始终钉在画面正中心——包的最左边缘到画面左边缘的距离，与最右边缘到画面右边缘的距离，在任何一帧都必须完全相等，包占画面宽度的百分之五十五到六十五，包底边缘贴近画面下缘、提手位于画面纵向中心；包的朝向和远近允许变化，但它到画面左右两边的距离永远不变，位置一寸不动、不离中心、不出画。在此铁律之上，包不是静止的正面展示：她右手拎包，包随奔跑步伐自然小幅度摆动，以正面为主，出现轻微的三分之二侧转角度和近大远小的透视变化，摆近时稍大、摆远时稍小，但外观与参考图完全一致：方正硬挺的盒型、亮面漆皮反光、暗压印花纹理、金色金属转锁与金色链条，漆皮表面随动作流淌高光，不旋转翻面、不变形。第二构图规则：女主的身体明确偏向画面左侧三分之一处，头部和躯干都位于画面左半边，与居中的包形成明显错位；她全速冲刺般奔跑，速度感拉满，跨步极大、双腿几乎腾空，发丝狂飞，裙摆狂舞，双臂大幅前后摆动，右手拎着这只包；她背对镜头，全身可见但靠近画面左缘。衣着时尚前卫：黑色短款皮夹克，配一条黑色皮质中长半裙，裙长过膝盖、垂到小腿中部，黑色短靴。镜头是贴地的超广角运动相机视角，带明显鱼眼畸变：画面边缘的建筑、廊柱和街道向外弯曲变形，垂直线条向中心强烈汇聚，仰角加上广角畸变让建筑显得倾斜、高耸、有压迫感，画面有轻微的运动相机手持晃动。背景因全速奔跑产生强烈拖影运动模糊，她摆动的手臂、蹬出的双腿带长拖影，唯独包和她的躯干保持清晰锐利。场景推进优先靠她转弯换路：0–3 秒她在欧式古典商业拱廊长廊全速冲刺，随后她向左拐弯，镜头同步跟着转，转完弯脚下已是狭窄红砖老城小巷（3–6 秒）；6 秒处她再向右拐弯进入现代玻璃幕墙商业街（6–9 秒）；若某个场景变化无法用转弯表达，则允许画面在奔跑中直接切换到新场景，场景切换须发生在她的跨步瞬间，衔接处带运动模糊掩护，不出现剪辑工具式的生硬跳剪。地面始终有鲜红色圆形色块作为视觉锚点。自然日光加橱窗暖光，真实街拍质感。第 9–10 秒画面收为黑场，浮现品牌字"ADMUSE"（洋红色粗体无衬线，字母间距拉开，清晰正向可读无拼写错误）。'
        ''
        ''
        'Negative（独立）\u200b'
        ''
        ''
        '普通手机广角、无畸变、透视平淡、包偏离画面中心、包位移、包在画面一侧、包在人物身侧、包缩小、包占画面比例小、景别拉远、全身远摄小构图、包被甩出画面、包被身体遮挡、包旋转翻面、包变形、人物在画面正中间、人物与包完全重叠居中、裙子太短、迷你裙、步态缓慢、慢动作、升格、走路、匀速慢跑、包被运动模糊糊掉、正面出镜、露脸、包型软化、漆皮变哑光、金色五金变银色、文字错乱、乱码字母、手部畸形、六指、多余手指、卡通感、CG 感'
    ),
        duration=10.042,
    ),
}

REGEN_BACKEND = 'h3'
REGEN_RESOLUTION = '720p'
REGEN_SECONDS = 10.042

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
