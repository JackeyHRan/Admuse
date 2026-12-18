# 跑法：① vk submit/collect 生成素材 → ② python3 admuse-video/samples/tools/prepare_sample.py 本画布 → ③ vk render 本画布（跑法见 admuse-video/samples/HOWTO.md）
"""👔 晾晒模特 · 10.042s 834×1112 竖屏。单镜头画布。

可以使用已有素材渲染，也可以按画布提示词生成镜头。
"""
from videokit.model import Project, RenderPlan, Seconds, Shot, SubtitlePolicy

SHOT = Shot(id='S01', kind='broll', voice='silent', subs=False)

PROJECT = Project(
    title='vk-261204-1222-a8ac',
    shots=[SHOT],
    render=RenderPlan(width=720, height=1280, fps=24),
    subtitle=SubtitlePolicy(enabled=False),
)

# >>> regen (REGEN 指定按提示词生成的镜头)
REGEN = {'S01'}

GEN_SPECS = {
    'S01': dict(
        action=(
        '图片：竖版 3:4 超现实时尚创意广告摄影，中国北方城市郊野的空旷干涸平地。 淡蓝色晴朗天空占据画面约 60%，地平线处是雾霭中朦胧的中国现代城市天际线剪影（高楼群轮廓，低饱和灰蓝色），前景是空旷平整的浅土黄色干涸硬土地面，占画面下部约 25%。 一条细麻绳晾衣绳从画面左侧横贯到右侧，位于画面上部约 25-35% 高度处，绳索微微下垂。两个比真人还大的巨型原木色木衣夹夹在绳子上，衣夹带金属弹簧结构，木纹清晰。 左侧模特：25 岁左右中国男性，黑色短卷发，背对镜头，被巨型木衣夹夹住肩膀悬挂在空中，双脚离地约一人高。身穿奶油黄色长袖衬衫（袖口挽至小臂）、浅粉色高腰阔腿西裤、酒红色细皮带，脚穿黑色皮鞋。右手拎一只黑白宽条纹帆布托特包，身体垂直静止。 右侧模特：25 岁左右中国男性，黑色中长微卷头发被风吹起，身体从腰部大幅向后仰约 45 度、头部朝上仰起，被另一个巨型木衣夹夹住躯干侧面悬挂。身穿深炭黑色廓形长款西装大衣、内搭白衬衫与深色领带、深黑色垂坠阔腿西裤，脚穿黑色皮鞋。右手拎一只大号黑色皮质托特包，大衣下摆与裤腿被风吹得向后飘动。 构图：平视略仰拍视角，左侧模特位于画面左 1/3 处，右侧倾斜模特位于画面中央偏右，一静一动形成对比。 摄影参数：50mm 标准镜头，f/8，正午偏下午的强烈自然阳光，硬朗投影投在地面上，色调自然克制、低饱和胶片质感，真实皮肤与毛呢面料质感，超写实商业时尚摄影，8K 超高清，锐利对焦。 画面中绝对没有任何文字、字母、logo、水印、品牌标识、招牌。'
        ''
        '视频：以这张图片为首帧，镜头完全固定（三脚架架设，不是手持镜头，无推拉摇移、无变焦、无运镜）。 一阵开阔旷野上的微风缓缓吹过： 两名被巨型木衣夹悬挂在晾衣绳上的中国男性模特，身体以衣夹为支点轻轻晃动——摆动幅度非常小，前后左右各约 3-5 度，节奏缓慢，两人晃动相位错开、不同步。 左侧背对镜头的模特：保持背对姿态不变，奶油黄色衬衫下摆被风轻轻掀起飘动，粉色阔腿裤裤腿微微向后摆动，黑色卷发几缕碎发被风吹动，右手拎着的黑白条纹帆布托特包像钟摆一样小幅轻轻摇摆。 右侧后仰的模特：保持 45 度后仰姿势和仰头角度不变，只在原位轻微晃动；深炭色长大衣的敞开衣襟和下摆被风向后掀起飘动，露出内里的衬里，黑色垂坠裤腿随风轻摆，黑色卷发被风吹起飘动，右手拎着的大号黑色皮质托特包小幅钟摆式摇摆，白色衬衫领口和领带被风拂动。 晾衣绳本身随两人的晃动产生细微的弹性颤动，两个巨型木衣夹在绳上保持稳固夹紧、位置不变。 环境动态：地面干燥的浮土被风卷起少量细微尘土贴地飘过；远处雾中的城市天际线剪影保持完全静止；地面上两人的影子随身体晃动同步轻微摇摆。 整体氛围：空旷、安静、超现实的时尚大片感，夏日午后光线恒定不变，动态幅度克制轻微，真实拍摄质感。'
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
