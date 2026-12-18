# c210 ·「旅行主题动感幻灯片」拆解复刻
# 原片：15.137s / 640x360 / 23.981fps / 无音轨。本片 1920x1080@24fps，全静音，无字幕、无 BGM、无音效。
# 五个静音代码页按原片切点分组，每页渲成一段 mp4（50/70/74/105/64 帧 = 363 帧 ≈ 15.125s），画布只做顺序拼接。
# 跑法：① vk submit/collect 生成素材 → ② python3 admuse-video/samples/tools/prepare_sample.py 本画布 → ③ vk render code/*/index.html -o assets/code/*.mp4 逐页渲底片 → ④ vk render 本画布（跑法见 admuse-video/samples/HOWTO.md）

from videokit.model import Project, RenderPlan, SubtitlePolicy, AudioPlan

SHOTS = [
    # C01 · 0.000–2.083s（原 S01–S04）：海岸悬崖航拍，金色巨字「去旅行」顶入—条纹—描边，奶白字行落位
    {'id': 'S01', 'source': 'code/C01.mp4', 'duration': 50 / 24,
     'action': 'Aerial shot of a rocky coastline with turquoise water, a huge gold CJK display type sliding '
               'across the frame through solid, stripe-filled and outline states, with a small cream letter-spaced line.',
     'text': ''},
    # C02 · 2.083–5.000s（原 S05–S09）：同一段航拍上把巨字的四种填充状态过一遍，再接平涂金底与奶白块
    {'id': 'S05', 'source': 'code/C02.mp4', 'duration': 70 / 24,
     'action': 'The same coastline: an oversized gold type grows to full frame, turns into 45-degree stripes, '
               'then into a thin outline, followed by a photo-filled type on flat gold and a cream panel wipe.',
     'text': ''},
    # C03 · 5.000–8.083s（原 S10–S12）：平涂金底三行文案，泻湖航拍顶入，条纹巨字与照片填字
    {'id': 'S10', 'source': 'code/C03.mp4', 'duration': 74 / 24,
     'action': 'Flat gold field with three stacked cream lines, then an aerial lagoon image rises into frame '
               'while a stripe-filled type crosses it and a photo-filled type closes the page.',
     'text': ''},
    # C04 · 8.083–12.458s（原 S13–S14）：沙丘落日与女旅人背影
    {'id': 'S13', 'source': 'code/C04.mp4', 'duration': 105 / 24,
     'action': 'Desert dunes at sunset with a lone woman standing on the ridge; an oversized gold type crosses '
               'the frame, then the shot cuts to her back overlooking a green bay, slowly pushing in.',
     'text': ''},
    # C05 · 12.458–15.125s（原 S15–S19）：徽标落版
    {'id': 'S15', 'source': 'code/C05.mp4', 'duration': 64 / 24,
     'action': 'Aerial lagoon with 45-degree gold stripes sweeping away, a cream circular badge growing in the '
               'centre and holding to the end over a slow push-in.',
     'text': ''},
]

PROJECT = Project(
    title='旅行字效片-c210复刻',
    shots=SHOTS,
    render=RenderPlan(width=1920, height=1080, fps=24),
    # 原片无音轨：全片静音，不加字幕、配乐、音效
    audio=AudioPlan(keep_source_audio=False),
    subtitle=SubtitlePolicy(enabled=False),
)
