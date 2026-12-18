# 跑法：① vk submit/collect 生成素材 → ② python3 admuse-video/samples/tools/prepare_sample.py 本画布 → ③ vk render 本画布（跑法见 admuse-video/samples/HOWTO.md）
"""🏠 AI爆改我的家 · 15.042s 720×1280 竖屏。单镜头画布。

可以使用已有素材渲染，也可以按画布提示词生成镜头。
"""
from videokit.model import Project, RenderPlan, Seconds, Shot, SubtitlePolicy

SHOT = Shot(id='S01', kind='broll', voice='silent', subs=False)

PROJECT = Project(
    title='vk-261204-1226-8e3d',
    shots=[SHOT],
    render=RenderPlan(width=720, height=1280, fps=24),
    subtitle=SubtitlePolicy(enabled=False),
)

# >>> regen (REGEN 指定按提示词生成的镜头)
REGEN = {'S01'}

GEN_SPECS = {
    'S01': dict(
        action=(
        '视觉描述：'
        '竖版（9:16）室内空间，以真实住宅房间为主体，同一户型内多个连续功能角落。墙面为奶油白/米白色，地面为浅色橡木/米色材质，窗边配百叶帘或棉麻窗帘，自然光从窗户斜射入，整体色调温暖、干净、偏复古中古风（Mid-Century Modern）原木美学。开头呈现毛坯/空旷角落（水泥灰墙、裸地、管线外露），随后以「首尾帧循环」方式快速布置完成：单人沙发、抱枕、圆形地毯、小圆几、绿植、木质置物架、书架、收纳柜、书桌、藤编椅、壁灯与装饰画等软装依次落位；再切到另一处毛坯角落，快速组合成带灯带的木质收纳柜与桌面工作区；接着展示收纳柜放置之前的毛坯角落，安装上白色嵌入式收纳柜打开并被生活用品填满；最后切到卧室床区的毛坯角落，快速粉刷装修完善，柜体、窗帘、床品、灯具和植物依次出现，完成全屋爆改。空间始终保持真实家居尺度与不变的房屋结构，仅改变装修前后状态，不出现人物正脸讲解，不固化具体品牌标识。'
        ''
        '动态指令：'
        '【主体与场景事实】'
        'A. 主体为同一住宅内多个连续功能角落（客厅休闲角、餐厨/工作收纳角、嵌入式储物区、卧室床区），无固定出镜人物，核心叙事是「毛坯空房间被快速爆改布置完成」。'
        'B. 场景按客厅、餐厨/工作角、嵌入式储物、卧室依次推进；四个空间共用同一户型，门窗位置与层高结构保持一致，观众始终感到是「同一套房子被爆改」。'
        'C. 每个场景均为一组「首尾帧循环」：每一组都先展示毛坯/未完成状态，再展示精装布置完成状态；保持房屋结构不变，只是改变装修前后状态。'
        '【逐镜时间线】（总时长15秒，每段约3.75秒，卡BGM重拍切换）'
        'A. 0–3.75秒，客厅窗边空角落中近景，百叶窗与奶油白墙先出现，随后橡木地板从左至右生长铺设、墙面变为奶油白，棕色单人沙发、绿色抱枕、圆形地毯、黑色小圆几、绿植和木质置物架快速落位，窗帘由百叶切换为白纱，光线转柔，隐藏灯带亮起，完成中古客厅。'
        'B. 3.75–7.5秒，硬切到空调下方/白墙工作收纳角，木质搁板、相框、装饰卡片、带灯带收纳柜、书桌、笔记本电脑、藤编椅、香薰蜡烛、绿植连续出现，组合成完整工作与用餐角落。'
        'C. 7.5–11.25秒，硬切到拱形门洞旁的白色嵌入式柜体，柜门依次打开，内部收纳箱、梯子、清洁工具、纸巾、衣架快速填充，展示储物完成状态。'
        'D. 11.25–15秒，硬切到卧室空床区，悬浮木床、床品、枕头、床头装饰画、吊灯、床边植物、书籍和地毯依次出现，完成温馨卧室布置'
        '【拍摄与镜头】'
        'A. 以固定或轻微推进的室内机位为主，机位、角度、焦距、构图在单个场景内完全锁死，场景之间用快速硬切衔接，转场干净。'
        'B. 家具和软装采用「凭空出现/快速组合/生长式落位」的动画效果，节奏紧凑，变换流畅如加速施工延时摄影。'
        'C. 每段内部节拍统一：毛坯定格约0.4秒 → 变换约3秒 → 成品定格约0.35秒，切换点精准对齐音乐节拍。'
        '【音效设计】'
        'A. 使用轻快、有节奏感的家居改造类背景音乐（Funk / Lo-fi / 电子，BPM约128，每3.75秒一个段落重拍）。'
        'B. 每次家具落位配合轻微「咔嗒」「摆放」类拟音，强化变身爽感，落位动作精准踩在重拍上。'
        '【输出要求】'
        'A. 保留至少4个空间段落的快速改造顺序（客厅 → 餐厨/工作角 → 嵌入式储物 → 卧室）。'
        'B. 每个段落都要先展示毛坯/空旷未完成状态，再展示精装布置完成状态；保持房屋结构不变，只是改变装修前后状态。'
        'C. 画幅9:16竖屏，总时长15秒以内，首尾帧无缝循环。'
        'D. 所有画面区域不生成文字、数字、标题、字幕或水印。'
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
