# 页面样本 · 页面素材对照表

由样本改造脚本生成，供人/Agent 查「这个页面缺哪些素材、能映射到画布里的什么」。
约定：`PAGE_MEDIA = {页面路径: 镜头号 / 图片槽名 / 镜头号列表}`，跑完 `vk collect` 后由 `admuse-video/samples/tools/prepare_sample.py` 落盘；
值必须是能生成的东西（镜头要自带提示词、图片槽要有 prompt），落的是新生成的成片，不引用仓库里已有文件。
页面内部专用、不进成片时间线的底片写在 `PAGE_CLIPS` 里，由同一个工具按提示词生成。

## 录屏促销
- 页面：code/C01
- 缺素材：`code/C01/../../assets/plate/plate.png`, `code/C01/../../assets/product/accent.png`, `code/C01/../../assets/product/hero.png`, `code/C01/../../assets/product/life.png`
- 画布图片槽：PLATE(有提示词), HERO(有提示词), LIFE(有提示词), ACCENT(有提示词)
- 镜头：S01, S03
- 已声明 PAGE_MEDIA：是

## 夏促文字
- 页面：code/C01
- 缺素材：`code/C01/../../assets/photo/person.png`
- 画布图片槽：PERSON(有提示词)
- 镜头：S01
- 已声明 PAGE_MEDIA：是

## 多图快拍
- 页面：code/C01
- 缺素材：`code/C01/media/card_a.png`, `code/C01/media/card_b.png`, `code/C01/media/card_c.png`
- 画布图片槽：CARD_A(有提示词), CARD_B(有提示词), CARD_C(有提示词)
- 镜头：S01
- 已声明 PAGE_MEDIA：是

## 粗字片头
- 页面：code/C01
- 缺素材：`code/C01/bg.mp4`
- 画布图片槽：PERSON_W(有提示词), COACH(有提示词), BOXER_A(有提示词), BOXER_B(有提示词), S01_GYM(有提示词), S02_RING(有提示词)
- 镜头：S01, S02
- 已声明 PAGE_MEDIA：是

## 照片变立体
- 页面：code/C01
- 缺素材：`code/C01/bg.mp4`
- 画布图片槽：NP000299(有提示词)
- 镜头：S01
- 已声明 PAGE_MEDIA：是

## 草原时装
- 页面：code/C01, code/C02
- 缺素材：`code/C01/figure.png`, `code/C01/plate.png`, `code/C02/figure.png`, `code/C02/plate.png`
- 画布图片槽：WOMAN(有提示词), TEE(有提示词), RIDGE(有提示词), GRASS(有提示词)
- 镜头：S03, S04, S01, S05, S02
- 已声明 PAGE_MEDIA：是

## 日杂封面
- 页面：code/C01
- 缺素材：`code/C01/bg.mp4`
- 画布图片槽：STAR(有提示词), STAR_SCENE(有提示词), COVER_PLATE(有提示词)
- 镜头：S01
- 已声明 PAGE_MEDIA：是

## 日式海报
- 页面：code/C01
- 缺素材：`code/C01/bg.mp4`
- 画布图片槽：PERSON(有提示词)
- 镜头：S01
- 已声明 PAGE_MEDIA：是

## 美漫广告
- 页面：code/C01
- 缺素材：`code/C01/bg.mp4`
- 画布图片槽：WOMAN(有提示词), MAN(有提示词)
- 镜头：S01
- 已声明 PAGE_MEDIA：是

## 几何封面
- 页面：code/C05, code/C01, code/C04, code/C06, code/C02, code/C03
- 缺素材：`code/C01/bg.mp4`, `code/C02/bg.mp4`, `code/C04/bg.mp4`
- 画布图片槽：NP000917(有提示词), NP000863(有提示词)
- 镜头：S01, S02, S04, S03, S05, S06
- 已声明 PAGE_MEDIA：是

## 品牌大促
- 页面：code/C01
- 缺素材：`code/C01/bg.mp4`
- 画布图片槽：NP000856(有提示词), S1_HALL(有提示词), S2_STREET(有提示词)
- 镜头：S01, S03
- 已声明 PAGE_MEDIA：是

## 社媒快拍
- 页面：code/C01, code/C01
- 缺素材：`code/C01/assets/generated.mp4`, `code/C01/photoA_raw.png`, `code/C01/photoB_raw.png`
- 画布图片槽：PHOTO_A(有提示词), PHOTO_B(有提示词)
- 镜头：S01
- 已声明 PAGE_MEDIA：是

## 潮鞋快拍
- 页面：code/C01
- 缺素材：`code/C01/sneakers.png`
- 画布图片槽：SNEAKERS(有提示词)
- 镜头：S01
- 已声明 PAGE_MEDIA：是

## 趣味大促
- 页面：code/C01, code/C01
- 缺素材：`code/C01/assets/generated.mp4`, `code/C01/portrait.png`
- 画布图片槽：PORTRAIT(有提示词)
- 镜头：S01
- 已声明 PAGE_MEDIA：是

## 极简概览
- 页面：code/C01
- 缺素材：`code/C01/portrait_a.png`, `code/C01/portrait_b.png`, `code/C01/portrait_c.png`
- 画布图片槽：PORTRAIT_A(有提示词), PORTRAIT_B(有提示词), PORTRAIT_C(有提示词)
- 镜头：S01
- 已声明 PAGE_MEDIA：是

## 图形转场
- 页面：code/C01
- 缺素材：`code/C01/../../assets/img/body.png`, `code/C01/../../assets/img/face.png`
- 画布图片槽：FACE(有提示词), BODY(有提示词)
- 镜头：S01
- 已声明 PAGE_MEDIA：是

## 促销幻灯
- 页面：code/C01, code/C04, code/C02, code/C03
- 缺素材：`code/C01/bg.mp4`, `code/C02/bg.mp4`, `code/C03/bg.mp4`, `code/C04/bg.mp4`
- 画布图片槽：LEFT_W(有提示词), RIGHT_W(有提示词), MAN(有提示词), COAST(有提示词), DARKROOM(有提示词), BRIGHTROOM(有提示词), STREET(有提示词)
- 镜头：S01, S03, S05, S06
- 已声明 PAGE_MEDIA：是

## 几何幻灯
- 页面：code/P1
- 缺素材：`code/P1/bg.mp4`
- 画布图片槽：A(有提示词), B(有提示词), C(有提示词), D(有提示词)
- 镜头：S01, S02, S03, S04
- 已声明 PAGE_MEDIA：是

## 音乐活动
- 页面：code/C01
- 缺素材：`code/C01/img/portrait.png`
- 画布图片槽：PORTRAIT(有提示词)
- 镜头：S01
- 已声明 PAGE_MEDIA：是

## 大赛促销
- 页面：.
- 缺素材：`assets/conformed/S01.mp4`, `assets/conformed/S02.mp4`
- 画布图片槽：RUNNER_A(有提示词), RUNNER_B(有提示词), TRACK(有提示词), FIELD(有提示词)
- 镜头：S01, S02
- 已声明 PAGE_MEDIA：是

## 极简文字
- 页面：code/C05, code/C01, code/C04, code/C08, code/C06, code/C09, code/C02, code/C03, code/C07
- 缺素材：`code/C02/bg.mp4`, `code/C04/bg.mp4`, `code/C06/bg.mp4`, `code/C08/bg.mp4`
- 画布图片槽：MAN(有提示词), DANCER_A(有提示词), DANCER_B(有提示词), STUDIO(有提示词), STUDIO_DARK(有提示词)
- 镜头：S02, S07, S09, S14, S01, S06, S08, S10, S18
- 已声明 PAGE_MEDIA：是

## 目录动字
- 页面：code/C05, code/C01, code/C04, code/C02, code/C03
- 缺素材：`code/C01/../../assets/img/wall.png`, `code/C02/../../assets/img/wall.png`, `code/C02/bg.mp4`, `code/C03/../../assets/img/cardL.png`, `code/C03/../../assets/img/cardR2.png`, `code/C04/../../assets/img/cardR2.png`, `code/C04/../../assets/img/wall.png`
- 画布图片槽：MAN(有提示词), WOMAN(有提示词), WALL(有提示词)
- 镜头：S03, S01, S04, S11, S13
- 已声明 PAGE_MEDIA：是

## 抽奖公告
- 页面：code/C01
- 缺素材：`code/C01/../../assets/persona/polaroid_portrait.png`
- 画布图片槽：POLAROID(有提示词)
- 镜头：无
- 已声明 PAGE_MEDIA：是

## 服装大促
- 页面：code/C01, code/C02
- 缺素材：`code/C01/bg.mp4`
- 画布图片槽：MAYA(有提示词), STUDIO(有提示词)
- 镜头：S01, S03
- 已声明 PAGE_MEDIA：是

## 音乐推广
- 页面：code/C01, code/C00
- 缺素材：`code/C00/bg.mp4`
- 画布图片槽：NIGHT(有提示词)
- 镜头：S01, S02, S03
- 已声明 PAGE_MEDIA：是

## 黑五目录
- 页面：code/C01, code/C01
- 缺素材：`code/C01/product.png`
- 画布图片槽：PRODUCT(有提示词)
- 镜头：S01
- 已声明 PAGE_MEDIA：是

## 黑五闪光
- 页面：code/C01
- 缺素材：`code/C01/../../assets/images/light_room.png`
- 画布图片槽：LIGHT_ROOM(有提示词)
- 镜头：S01
- 已声明 PAGE_MEDIA：是

## 时尚目录
- 页面：code/P1, code/P3, code/P2
- 缺素材：已齐
- 画布图片槽：LOOK_B(有提示词), LOOK_C(有提示词)
- 镜头：S01, S02, S03
- 已声明 PAGE_MEDIA：是；另有 PAGE_CLIPS（页面专用底片，按提示词现场生成）

## 服装概览
- 页面：code/C05, code/C01, code/C04, code/C02, code/C03
- 缺素材：`code/C01/photo_edge.jpg`, `code/C02/bg.mp4`, `code/C03/prev_edge.jpg`, `code/C04/bg.mp4`
- 画布图片槽：MAYA(有提示词), TEE(有提示词), CAFE(有提示词), STUDIO(有提示词)
- 镜头：S02, S04, S01, S03, S05
- 已声明 PAGE_MEDIA：是

## 滑字视频
- 页面：code/C01
- 缺素材：`code/C01/../../assets/plate/plate_a.png`, `code/C01/../../assets/plate/plate_b.png`, `code/C01/../../assets/plate/plate_c.png`, `code/C01/../../assets/plate/plate_d.png`
- 画布图片槽：PLATE_A(有提示词), PLATE_B(有提示词), PLATE_C(有提示词), PLATE_D(有提示词)
- 镜头：S01
- 已声明 PAGE_MEDIA：是

## 附：仍缺提示词的图片槽（需要给素材或写一句外观）

下面这些槽只有 `file=` 没有 `prompt=`，生成不了；补一句外观/场景描述即可改成提示词槽。

- `vk-261125-0040-d0a1`：'DH'、'PROD'
- `vk-261201-2104-830c`：'PROD'、'MODEL'
- `vk-261202-1010-f001`：'SHOPPER'、'BRO'、'MOM'、'AUNT'、'PROD'
- `vk-261203-0111-e0f0`：'DRIVER'、'AUNTY'、'ELDER'、'PROD'
- `vk-261204-1332-16b2`：'HERO'、'PROD'

合计 15 个槽。
