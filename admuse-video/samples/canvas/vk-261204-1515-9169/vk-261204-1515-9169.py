# 跑法：① vk submit/collect 生成素材 → ② python3 admuse-video/samples/tools/prepare_sample.py 本画布 → ③ vk render code/*/index.html -o assets/code/*.mp4 逐页渲底片 → ④ vk render 本画布（跑法见 admuse-video/samples/HOWTO.md）
"""粉丝抽奖公告——桃色撕纸模板动效（一页代码版式，静音）。

整条是一条连续的平面模板动效：撕纸从右上扫入并落定（版式一：标题条 + 拍立得 + 手绘爱心 + 三行说明），
停留后整组逆时针旋缩成漩涡、露出青绿底，短暂空场后第二片纸转入并落定（版式二：白圆徽章 + 散落爱心），
最后旋出、留下纯青绿底。全片由 code/C01/index.html 逐帧渲染，画面与文字全部重做。
"""

# 页面读取的素材（仓库不含，需自备或生成后落盘；用下面的 PAGE_MEDIA 声明可自动落盘）：
#   code/C01/../../assets/persona/polaroid_portrait.png
# PAGE_MEDIA = {'code/C01/bg.mp4': 'S01'}   # 键=页面路径，值=镜头号或图片槽名


from videokit.model import Project, RenderPlan, Shot, ImageSpec

# 页面路径 → 画布对象：跑完 vk collect 后由 samples/tools/prepare_sample.py 落盘
PAGE_MEDIA = {
    'assets/persona/polaroid_portrait.png': 'POLAROID',
}

IMAGES = [
    ImageSpec(name='POLAROID', kind='persona', size='1024x1024',
              prompt=('拍立得风格人像：年轻东亚女性，正面半身，微笑自然，柔和偏暖的日常光，浅色简洁背景，轻微胶片质感，画面里没有文字和边框，无水印。'),
              note='为 assets/persona/polaroid_portrait.png 生成素材'),
]

PROJECT = Project(
    images=IMAGES,
    title='粉丝抽奖公告',
    shots=[
        {
            'id': 'S01',
            'source': 'code/C01.mp4',
            'voice': 'silent',
            'duration': 15.0,
        },
    ],
    render=RenderPlan(width=720, height=1280, fps=24),
)
