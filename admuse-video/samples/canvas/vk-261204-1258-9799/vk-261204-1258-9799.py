# 跑法：① vk submit/collect 生成素材 → ② python3 admuse-video/samples/tools/prepare_sample.py 本画布 → ③ vk render 本画布（跑法见 admuse-video/samples/HOWTO.md）
"""🎬 斯皮尔伯格运镜 · 15.042s 1280×720 横屏。单镜头画布。

可以使用已有素材渲染，也可以按画布提示词生成镜头。
"""
from videokit.model import Project, RenderPlan, Seconds, Shot, SubtitlePolicy

SHOT = Shot(id='S01', kind='broll', voice='silent', subs=False)

PROJECT = Project(
    title='vk-261204-1258-9799',
    shots=[SHOT],
    render=RenderPlan(width=1280, height=720, fps=24),
    subtitle=SubtitlePolicy(enabled=False),
)

# >>> regen (REGEN 指定按提示词生成的镜头)
REGEN = {'S01'}

GEN_SPECS = {
    'S01': dict(
        action=(
        '角色定妆＋群像揭晓 |CG短片完整提示'
        '词'
        '画幅：16:9，8K，UE5渲染，PBR材质，电影级CG，冷调工业硬光，低饱和暗调，细腻皮肤质感，环境氛围感强，无水印，写实人像，画面干净'
        '场景：高端酒店宴会厅，背景柔和暗金色环境光，空旷大气，深色大理石地面，远处隐约可见宴会桌椅，整体静谧，悬疑氛围感'
        '运镜：缓慢平稳推拉镜头，无剧烈晃动，迈克尔贝风格柔和运镜分镜三段式：'
        '镜头1（3s）：特写角色A半身定妆，面部光影层次强，眼神沉稳，站姿端正，镜头缓慢微推，单人镜头，聚焦人物情绪'
        '镜头2（6s）：依次切镜，角色B、C、D单人半身定妆，逐个入画，每个角色停留约2秒，光影统一，保持同一场景不变，人物神态各有张力，镜头小幅平移切换'
        '镜头3（6s）：镜头缓缓拉远，五人完整同框站在宴会厅中央，错落站位，全员定妆亮相，整体构图均衡，冷调光影笼罩全体，静态群像，轻微呼吸感运镜，悬疑权力感，不夸张动作约束：人物五官稳定，不扭曲变形；使用原创形象；画面保持干净；保持统一色调与场景；人物动作幅度小，优先静态定妆展示；15秒短片，电影质感。'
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
