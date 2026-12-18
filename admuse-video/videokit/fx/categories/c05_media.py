"""特效类·图文/贴片 —— 静图插入、方图池、B-roll 叠加窗、活体小窗。"""
from __future__ import annotations

from ..registry import FxSpec, _s, category, register

category('media', '图文/贴片', '静图插入、方图池、B-roll 叠加窗、活体小窗', group='media', tags=('图文',))

register(FxSpec('broll', 'full', tsx='j048/screens_ch8::Broll48',
                schema=_s(src=(str, False, '叠加视频素材键（staticFile 语义，填啥组件就查啥，零转换；静态素材；'
                                   '与 shot 二选一，必填其一）'),
                   shot=(str, False, 'SHOTS 里生成的 broll 镜头 id：compile 派生素材键 <job>/<shot>.mp4'
                                     '并映射到当前 take（抽卡换片不改数据），'
                                     '且该镜头移出主时间轴——叠在口播上、画面换人声继续；与 src 二选一'),
                   title=(str, False, '顶部标题条'),
                   sub=(str, False, '副题'),
                   note=(str, False, '图注'),
                   offset=(int, False, '视频起播帧偏移')),
                beats=('titleAt', 'noteAt'),
                doc='B-roll 叠加窗：盖在口播上，画面换人声继续，不占主时间轴；'
                    '视频一律 ffmpeg insert 帧确定性合成（DOM <video> 在 CDP 截图流里'
                    '逐帧 seek 会确定性掉帧）；组件只画标题/图注，TSX 侧不挂视频',
                fullscreen=True),
          'media')
register(FxSpec('bigimg', 'overlay', tsx='fx/vk/bigimg::Bigimg',
                schema=_s(img=(str, True, '图路径或 vault 图引用（img:图名/persona:/scene:/prop:，compile 自动转 file:// URI）'),
                   w=(int, False, '显示宽 px，默认 440（≈768 宽的 57%）'),
                   h=(int, False, '显示高 px，默认 w*4/3（3:4 契约）'),
                   x=(int, False, '图中心 x px，默认按 side 贴边（左 0.30W/右 0.70W）'),
                   y=(int, False, '图中心 y px，默认 0.42H'),
                   side=(str, False, "贴边侧 'left'|'right'，默认 left（默认位与滑入方向随它）"),
                   enter=(str, False, "入场 'slide'(8f 侧滑入)|'pop'(spring 弹入)|'cut'，默认 slide"),
                   exit=(str, False, "离场 'slide'(6f 滑出)|'cut'(随窗硬切)，默认 slide"),
                   rot=(int, False, '倾角（度），默认 0'),
                   shadow=(bool, False, '投影，默认开')),
                doc='3:4 静态大图插入：大竖图滑入/弹入→静止驻留→滑出；'
                    '图用 ImageSpec(size=\'1008x1344\') 生成 3:4 竖图，data.img 写 img:图名 直引 vault',
                needs_assets=('img',)),
          'media')
register(FxSpec('poolimg', 'overlay', tsx='fx/vk/poolimg::Poolimg',
                schema=_s(img=(str, True, '图路径（自动转 file:// URI）'),
                   w=(int, False, '宽 px，默认 320'),
                   x=(int, False, '水平偏移 px'),
                   y=(int, False, '垂直偏移 px')),
                doc='右侧方图池硬切贴片：入场/离场都是硬切（无淡入无 Ken Burns）；每对象一张',
                needs_assets=('img',)),
          'media')
register(FxSpec('pip', 'overlay', tsx='fx/vk/pip::Pip',
                schema=_s(shape=(str, False, "'circle'|'rounded'（默认 rounded）"),
                   size=(int, False, '圆窗直径 px'),
                   h=(int, False, '方窗高 px'),
                   x=(int, False, '窗左上 x px（组件/ffmpeg 同口径；默认=水平居中）'),
                   y=(int, False, '窗左上 y px（默认 540）'),
                   radius=(int, False, '圆角 px，默认 26'),
                   corners=(bool, False, 'True=四角描边角标（默认出；可关）'),
                   breathe=(bool, False, 'True=呼吸缩放（默认出）'),
                   outline_px=(int, False, '圈环粗细 px，默认 4'),
                   outline_color=(str, False, '圈环颜色，默认 rgba(243,236,221,0.88)'),
                   glow=(bool, False, 'True=金晕呼吸（默认出；克制口径可关）'),
                   fade=(bool, False, 'True=10-26f 入场淡入（默认出；硬切入场口径可关）'),
                   shadow=(str, False, 'box-shadow 覆盖（CSS 值；缺省=黑影+金晕）'),
                   geom=((dict, str), False, '段跟人脸几何 {shot:{cx,cy,w,h}}；或 "auto"（编译期对取片实测人脸，重抽自动跟新 take）'),
                   fit=(float, False, '裁切缩放'),
                   anchor=(float, False, '裁切锚点（默认 0.45）')),
                doc='活体小窗：ffmpeg 侧 insert（段跟，渲染器按绝对帧算所属 shot；禁预裁循环）。'
                    'TSX 通道工单的段跟窗走组件内 DOM 视频（DocCard 活脸方框 / HookPip / BrollPip，'
                    '人脸几何经 tl.segments[].face 注入）',
                expose='none'),   #入口下线（expose='none'）：近 30 天仅 1 单用（25 天前），人脸小窗需求走 pipface
          'media')

# ──扩库：网友评论气泡（社会认同装置，图文/贴片类原只有静图与视频窗）──
register(FxSpec('chatbubble', 'overlay', group='card', tags=('评论',), tsx='fx/vk/chatbubble::Chatbubble',
                schema=_s(items=(list, True, '评论列表 items=[{name,text}]（2-4 条为宜，逐条错峰上浮）'),
                          top=(int, False, '堆叠顶距顶 px @1080 基准（默认 700）'),
                          side=(str, False, "'left'（默认）|'right' 靠哪侧（right=头像在右）"),
                          w=(int, False, '气泡区总宽 px @1080（默认 620）'),
                          stagger=(int, False, '每条入场间隔帧（默认 8）'),
                          avatarColors=(list, False, '头像底色列表（缺省=内置 6 色轮换）')),
                doc='网友评论气泡：圆形头像（名字首字）+白色圆角气泡逐条错峰上浮弹入——'
                    '用第三方口吻制造社会认同，比旁白软、比字卡像真实互动；'
                    '⚠ 合规：评论文案只写主观体验，禁写销量/功效/极限词'
                    '（数据宣称需来源、功效宣称需资质）'),
          'media')
