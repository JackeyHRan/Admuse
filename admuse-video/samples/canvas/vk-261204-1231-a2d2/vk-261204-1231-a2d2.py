# 跑法：① vk submit/collect 生成素材 → ② python3 admuse-video/samples/tools/prepare_sample.py 本画布 → ③ vk render 本画布（跑法见 admuse-video/samples/HOWTO.md）
"""🗃️ Y2K实物拼贴微缩玩偶盒 OOTD · 15.042s 720×1280 竖屏。单镜头画布。

可以使用已有素材渲染，也可以按画布提示词生成镜头。
"""
from videokit.model import Project, RenderPlan, Seconds, Shot, SubtitlePolicy

SHOT = Shot(id='S01', kind='broll', voice='silent', subs=False)

PROJECT = Project(
    title='vk-261204-1231-a2d2',
    shots=[SHOT],
    render=RenderPlan(width=720, height=1280, fps=24),
    subtitle=SubtitlePolicy(enabled=False),
)

# >>> regen (REGEN 指定按提示词生成的镜头)
REGEN = {'S01'}

GEN_SPECS = {
    'S01': dict(
        action=(
        '固定正面全景机位，9:16竖屏，约16秒，Y2K实物拼贴微缩玩偶盒风格。全程保持粉色格纹布料背景、居中的棕色敞口牛皮纸盒、盒内左上方粉色花形纽扣与右上方黄色星形纽扣、盒内右下角复古粉色翻盖手机、盒外左下方黄色带粉点星形布艺装饰。右上角悬挂手写风格纸质挂标【双11】，整体布局保持不变。'
        ''
        '第一段｜片头展示'
        '静止固定构图，参考新版片头图的整体布局与纸盒透视角度。纸盒内部保持空置，盒底中央手写便签区域逐渐显现中文主题文字【双十一 热门穿搭】，右上角【双11】挂标清晰可见。画面明亮粉嫩，保留Y2K实物拼贴质感，配轻快弹拨音效。'
        ''
        '第二段｜针织通勤'
        '剪辑切换。涂有鲜艳红色指甲油的巨型真人手从画面正上方伸入，用手指捏住缩小时尚亚洲女模特的肩膀，将她稳稳放入纸盒中央。'
        ''
        '模特穿米白色修身高领针织衫、卡其色高腰西装阔腿裤、黑色皮质乐福鞋，手拎棕色皮质通勤托特包。完整全身入画，正面面向镜头，单手叉腰、自信微笑，头部微歪，展示活泼气质。纸盒底部便签显现【针织通勤·周一打卡】。'
        ''
        '随后巨手再次从上方伸入，捏住模特肩膀，准备向上提起，衔接换装转场。配轻快节奏音效。'
        ''
        '第三段｜卫衣休闲'
        '剪辑切换。巨手将换好装的模特放入纸盒中央。模特穿灰色连帽抽绳宽松卫衣、深灰色运动束脚裤、复古老爹运动鞋，斜挎荧光色尼龙小包。'
        ''
        '模特轻快律动，身体侧身约四分之三角度朝向镜头侧后方，略微转身展示卫衣背部与侧面剪裁，头部回望镜头，神情轻快活泼。纸盒底部标签切换为【卫衣休闲·周末出游】。'
        ''
        '随后巨手从画面顶部伸入，捏住模特背部衣领，将她向上拎出纸盒完成转场，保持巨手与微缩人物的夸张比例关系。配动感流行舞曲节奏音效。'
        ''
        '第四段｜毛呢约会'
        '剪辑切换。巨手将模特稳稳放入纸盒中央。模特穿燕麦色双排扣毛呢短大衣，内搭咖啡色圆领打底衫、浅驼色百褶短裙，搭配棕色膝下高筒长靴与精致皮质腋下包。'
        ''
        '模特正面面向镜头展示毛呢大衣与长靴，双臂交叉抱于胸前，单腿微抬、膝盖略弯，配合轻盈甩发动作定格，发丝略有飘动，神情自信。纸盒底部标签切换为【毛呢约会·心动之选】。'
        ''
        '画面在正面全身玩偶盒固定构图中静止收尾，完整呈现Y2K实物拼贴质感。'
        ''
        '全片固定正面机位，无推拉移动。无水印、无独立字幕、无旁白、无对白，不出现任何折扣或价格文字。不生成背景音乐，背景音乐后期单独添加。'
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
