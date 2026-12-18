# 跑法：① vk submit/collect 生成素材 → ② python3 admuse-video/samples/tools/prepare_sample.py 本画布 → ③ vk render 本画布（跑法见 admuse-video/samples/HOWTO.md）
"""🎄 圣诞撕开揭幕 · 9.042s 720×1280 竖屏。单镜头画布。

可以使用已有素材渲染，也可以按画布提示词生成镜头。
"""
from videokit.model import Project, RenderPlan, Seconds, Shot, SubtitlePolicy

SHOT = Shot(id='S01', kind='broll', voice='silent', subs=False)

PROJECT = Project(
    title='vk-261204-1202-dccf',
    shots=[SHOT],
    render=RenderPlan(width=720, height=1280, fps=24),
    subtitle=SubtitlePolicy(enabled=False),
)

# >>> regen (REGEN 指定按提示词生成的镜头)
REGEN = {'S01'}

GEN_SPECS = {
    'S01': dict(
        action=(
        '竖屏 9:16 静物短广告，实拍质感，一镜到底。'
        ''
        '摄影机全程固定在桌面正上方，垂直俯拍，中近景完整容纳双手操作范围、酒红纸面和桌面中央的卡片；全程不移动、不推拉、不切镜，画面中只出现一双手，不出现人物面孔与身体。'
        ''
        '画面铺一张厚实的酒红色哑光美术纸，表面有细微纤维纹理和柔和缎面反光，光线均匀柔和、没有生硬阴影。纸面中央下方压着一张米白色邀请函，卡片边缘为精致镂空花边，卡面印品牌“【品牌名】”，下方是主体文字“【主题文案】”，字体清晰、居中排版、四周留白干净。'
        ''
        '一双手从画面上缘进入：象牙白色缎面歌剧长手套，手腕与前臂有密集横向褶皱，手套贴手、指尖略呈弧形，手套上缘露出浅色小臂皮肤；画面左手无名指戴一枚祖母绿切割的绿色宝石戒指，戒圈镶一圈细密小石，戒指全程清晰可见。手套的褶皱走向、光泽、左右位置与戒指始终保持一致。'
        ''
        '双手落在纸面中央，掌心向下按住纸张，纸面受力微微下陷；随后指尖捏住纸面中央，缓慢向下、再向左右两侧同时撕开。厚纸撕裂边缘呈纤维状、毛糙起伏，纸边随拉力向外翻卷、露出薄薄的白色纸芯；裂口由细缝逐渐扩张成不规则的星形开口，纸面在撕裂处轻微鼓起又回弹，纸屑极少、没有碎渣飞溅。双手继续把上、下、左、右四片纸翼依次向外翻折并压平，动作从容、速度均匀、有控制感，直到卡片完全露出。最后双手停在上方两侧，指尖按住翻折的纸翼，画面稳定停留，卡片居中完整呈现，镜头保持这一构图结束。'
        ''
        '始终保持手套、戒指、左右方位、纸面位置、卡片角度和光线一致；画面里只有两只手，纸张保持完整平整，卡片文字全程稳定、只保留现有品牌字样与日期。'
        ''
        '按压时出现轻微的<纸张被按压的摩擦声>，撕开时出现连续的<厚纸纤维撕裂声>，翻折时出现<纸张弯折的窸窣声>，声音贴合动作，结尾渐安静。(silent scene: only quiet ambient room tone)'
    ),
        duration=9.042,
    ),
}

REGEN_BACKEND = 'h3'
REGEN_RESOLUTION = '720p'
REGEN_SECONDS = 9.042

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
