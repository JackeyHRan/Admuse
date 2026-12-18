<p align="center">
  <a href="https://tencent.github.io/Admuse/"><img src="../admuse.svg" width="270" alt="AdMuse"></a>
</p>

<h3 align="center">用 WorkBuddy、Claude Code 或 Codex，把商品图变成跑量广告。</h3>

<p align="center">
  <a href="../wechat.png"><img height="20" alt="AdMuse 微信群" src="https://img.shields.io/badge/WeChat-079E59?style=flat-square&amp;logo=wechat&amp;logoColor=white"></a>
  <a href="../../LICENSE"><img height="20" alt="代码基于 Apache 2.0 许可" src="https://img.shields.io/badge/Code-Apache--2.0-2878BA?style=flat-square"></a>
  <a href="https://huggingface.co/rakowang089/AdMuse-Video"><img height="20" alt="Hugging Face 上的 AdMuse Video" src="https://img.shields.io/badge/Hugging_Face-24292F?style=flat-square&amp;logo=huggingface&amp;logoColor=FFD21E"></a>
  <a href="../../admuse-video/SKILL.md"><img height="20" alt="Agent 技能" src="https://img.shields.io/badge/Agent-Skill-8455DC?style=flat-square&amp;logo=github&amp;logoColor=white"></a>
  <a href="https://tencent.github.io/Admuse/assets/downloads/main.pdf"><img height="20" alt="AdMuse 论文（PDF）" src="https://img.shields.io/badge/Paper-PDF-B31B1B?style=flat-square"></a>
</p>

<p align="center">
  <strong><a href="https://tencent.github.io/Admuse/?lang=zh">官网</a> · <a href="../../ASSETS.md">素材</a> · <a href="#快速开始">快速开始</a> · <a href="#演示画廊">演示</a> · <a href="https://tencent.github.io/Admuse/assets/downloads/main.pdf">技术报告</a></strong>
</p>

<p align="center">
  <a href="../../ASSETS.md">
    <picture>
      <source media="(prefers-reduced-motion: reduce)" srcset="../asset-overview.webp">
      <img src="../ad-library.webp" width="960" alt="浏览 AdMuse 素材库。产品广告、出镜口播、字幕和特效分三行滚动展示。">
    </picture>
  </a>
</p>

<p align="center">
  <a href="../../admuse-video/samples/CATALOG.md"><b>123&nbsp;个样例</b></a> ·
  <a href="../../assets/personas/README.md"><b>119&nbsp;个角色</b></a> ·
  <a href="../../ASSETS.md#ad-skills"><b>10&nbsp;个技能</b></a> ·
  <a href="../../ASSETS.md#effects"><b>80+&nbsp;种特效</b></a> ·
  <a href="../../ASSETS.md#captions"><b>6&nbsp;种字幕样式</b></a>
</p>

**AdMuse Video** 把爆款广告转化为开源技能和样例。挑一个使用，或者带上你的参考广告。你的 Agent 会交付广告视频和一份可编辑的工程。

## 快速开始

让你的 Agent（例如 **Codex** 或 **WorkBuddy**）安装 `tencent/admuse`，然后附上你的产品照片：

```sh
npx skills add tencent/admuse
# create a beauty creator’s shoppable video
```

如果需要新的素材镜头，使用你 Agent 的生成工具，或[接入一个提供方](../../admuse-video/docs/byo-providers.md)。只提供产品图和 codex，就可以尝试制作动态图形广告。

[本地配置](../../admuse-video/docs/first-start.md) · [运行 Studio](../../studio/README.md) · [文档](../../admuse-video/docs/index.md) · [AdMuse 平台](https://admuse.qq.com/#/index)

## 工作原理

**换掉产品，保留演员阵容。**[在线试试替换](https://tencent.github.io/Admuse/?lang=zh#parameters)，在浏览器里修改标题或字幕。

<p align="center">
  <a href="https://tencent.github.io/Admuse/?lang=zh#parameters"><img src="../canvas.gif" width="720" alt="在网站演示中编辑画布。产品从纸巾变成吹风机，标题上移并变为紫白配色，字幕逐词高亮。"></a>
</p>

| 起点 | 用你的 Agent 试试这样写 |
| --- | --- |
| [手持测评](../../admuse-video/samples/canvas/vk-261201-1652-35b6/vk-261201-1652-35b6.py) | 保留车内场景和镜头角度。前三秒展示我的产品。 |
| [奢华揭晓](../../admuse-video/skills/product-montage/SKILL.md) | 从一滴精华开始。镜头后拉，露出瓶身。 |
| [参考广告](../../admuse-video/skills/rea-remake-v2/SKILL.md) | 对齐剪辑节奏和运镜。替换产品并重写优惠信息。 |

⭐ **Star AdMuse**，收藏[素材库](../../ASSETS.md)。

## 演示画廊

[浏览完整视频画廊 ↗](https://tencent.github.io/Admuse/?lang=zh)

### 代码生成视频

使用前沿模型（例如 *GPT-6.3 Astra*）搭配 AdMuse Video，为产品发布和品牌营销制作动态图形。

<table>
<tr>
<td width="50%" valign="top"><video src="https://github.com/user-attachments/assets/30c6bbf4-80e8-4ac9-8d1d-e4b51d67336a" controls muted></video></td>
<td width="50%" valign="top"><video src="https://github.com/user-attachments/assets/281e327b-a81e-4670-b3eb-ab48faad2dc6" controls muted></video></td>
</tr>
</table>

<details>
<summary>更多代码生成视频演示</summary>

<table>
<tr>
<td width="50%" valign="top"><video src="https://github.com/user-attachments/assets/77d2e961-6047-46ed-8be0-732a3b755100" controls muted></video></td>
<td width="50%" valign="top"><video src="https://github.com/user-attachments/assets/9cb6d47e-fc4b-488c-afbd-46acf3b67519" controls muted></video></td>
</tr>
<tr>
<td width="50%" valign="top"><video src="https://github.com/user-attachments/assets/e23402bb-ae3c-46f1-96dc-b84beeca9616" controls muted></video></td>
<td width="50%" valign="top"><video src="https://github.com/user-attachments/assets/b2c403df-e766-4e35-9a54-9f0ff2a1b926" controls muted></video></td>
</tr>
</table>

</details>

### 技能/样例引导的广告

<table>
<tr>
<td width="50%" valign="top"><video src="https://github.com/user-attachments/assets/ff759417-1a12-4cd6-9ec3-f6b5a322dc02" controls muted></video></td>
<td width="50%" valign="top"><video src="https://github.com/user-attachments/assets/559e4e97-b247-4293-ab28-e1ba535fac1b" controls muted></video></td>
</tr>
</table>

<table>
<tr>
<td width="33%" valign="top"><video src="https://github.com/user-attachments/assets/4ad8ff91-1344-4926-8d2c-1db1635f2a90" controls muted></video></td>
<td width="33%" valign="top"><video src="https://github.com/user-attachments/assets/8afa5a5e-045c-4e8e-ab04-6d8e33c6db3a" controls muted></video></td>
<td width="33%" valign="top"><video src="https://github.com/user-attachments/assets/87180af7-8845-434b-af9c-7c9791f5c902" controls muted></video></td>
</tr>
</table>

### 参考广告与翻拍

左侧为参考广告，右侧为 AdMuse 翻拍版本。在我们针对翻拍与参考广告贴合度的对比研究中，AdMuse 获得 **62.3%** 的票数，HeyGen HyperFrames 获得 **37.7%**。

#### 青提软糖

<table>
<tr>
<td width="50%" valign="top"><video src="https://github.com/user-attachments/assets/f9348c8f-aacf-4d70-aa7e-849da5944d59" controls muted></video></td>
<td width="50%" valign="top"><video src="https://github.com/user-attachments/assets/f0bc5554-a828-4308-a002-469b7a1019bd" controls muted></video></td>
</tr>
</table>

#### 头戴式降噪耳机

<table>
<tr>
<td width="50%" valign="top"><video src="https://github.com/user-attachments/assets/4babe1ae-35e6-4068-a496-5898686c7e5d" controls muted></video></td>
<td width="50%" valign="top"><video src="https://github.com/user-attachments/assets/0d79c0c0-7ef6-45d1-8001-e7fc71a97c59" controls muted></video></td>
</tr>
</table>

#### 云川气泡矿泉水

<table>
<tr>
<td width="50%" valign="top"><video src="https://github.com/user-attachments/assets/95b2c06a-e360-4634-a3dd-056caa38c6d4" controls muted></video></td>
<td width="50%" valign="top"><video src="https://github.com/user-attachments/assets/f1ee2946-638f-4707-a73f-588df6334910" controls muted></video></td>
</tr>
</table>

#### 青语青提气泡水

<table>
<tr>
<td width="50%" valign="top"><video src="https://github.com/user-attachments/assets/3fcd30a4-fe9c-42f7-ad71-a99fd36b9783" controls muted></video></td>
<td width="50%" valign="top"><video src="https://github.com/user-attachments/assets/0ff7b757-9646-4e51-ad95-c2bdcdef547e" controls muted></video></td>
</tr>
</table>

#### SEROVAL Tideline 腕表

<table>
<tr>
<td width="50%" valign="top"><video src="https://github.com/user-attachments/assets/77db6fea-316d-4d3a-80dc-8e062328c38c" controls muted></video></td>
<td width="50%" valign="top"><video src="https://github.com/user-attachments/assets/dbd2e413-723b-4b92-904f-570126abdbcb" controls muted></video></td>
</tr>
</table>

#### 概念车品牌短片

<table>
<tr>
<td width="50%" valign="top"><video src="https://github.com/user-attachments/assets/f6ac73ed-533f-454e-bdfd-1a5c62f26138" controls muted></video></td>
<td width="50%" valign="top"><video src="https://github.com/user-attachments/assets/71d6336e-c405-4b3d-8f43-d47260c3c961" controls muted></video></td>
</tr>
</table>

#### 旅游广告 113

<table>
<tr>
<td width="50%" valign="top"><video src="https://github.com/user-attachments/assets/8d3a42ee-5dae-49b6-954b-c9ab29b081e8" controls muted></video></td>
<td width="50%" valign="top"><video src="https://github.com/user-attachments/assets/b4be9a24-69ad-4d73-86a6-11f769b60884" controls muted></video></td>
</tr>
</table>

## 即将推出

我们计划再开源两个用于广告创作的项目。

- **AdMuse Image** — 用于生成产品图片和广告视觉的 Agent。

  <a href="https://github.com/user-attachments/assets/786794ea-c161-4280-a7ea-000711d3f159"><img src="https://github.com/user-attachments/assets/786794ea-c161-4280-a7ea-000711d3f159" width="70%" alt="AdMuse Image 展示两组九宫格广告：一组讲述喂猫的故事，另一组突出毛绒企鹅挂件。"></a>

<table>
<tr>
<td><video src="https://github.com/user-attachments/assets/1aa0845a-8b9c-49b5-9ac5-678a88624601" controls muted></video></td>
</tr>
</table>

- **Playable Ads** — 用于广告投放的互动游戏试玩。

<table>
<tr>
<td><video src="https://github.com/user-attachments/assets/4b008ba1-e466-4cbe-89fd-f85f673eb7bc" controls muted></video></td>
</tr>
</table>

## 我能制作什么？

| 形式 | 示例 | 创意手法 |
| --- | --- | --- |
| 达人主导广告 | [护肤 vlog](../../admuse-video/samples/canvas/vk-260924-0014-e021/vk-260924-0014-e021.py) | 以护肤困扰开场，并在限时优惠卡片中展示产品。 |
| 短剧 | [经期喜剧](../../admuse-video/samples/canvas/vk-261012-1909-3efc/vk-261012-1909-3efc.py) | 让洁面产品成为角色困境的解决之道。 |
| 动态图形 | [代码生成视频](#代码生成视频) | 用代码在本地为字体、版式和转场制作动画。 |
| 3D 产品演示 | [耳机](#头戴式降噪耳机) | 将耳机拆解，展示其工作原理。 |
| 社交广告 | [青提软糖](#青提软糖) | 让视觉特效与产品揭晓同步。 |
| 纪录片 | [矿泉水](#云川气泡矿泉水) | 用风景镜头和旁白追溯水源。 |
| 微距产品广告 | [气泡水](#青语青提气泡水) | 用水果和气泡特写暗示口味。 |
| 奢华广告 | [Tideline 腕表](#seroval-tideline-腕表) | 配合音乐节奏，缓缓揭晓腕表。 |
| 品牌短片 | [概念车](#概念车品牌短片) | 将生成的素材镜头与代码渲染的图形结合。 |
| 旅游广告 | [旅游广告 #113](#旅游广告-113) | 将参考短片的剪辑节奏套用到新的演员和产品上。 |

## 如何制作第二个版本？

[画布](../../admuse-video/docs/canvas.md)将演员阵容、镜头、台词、特效和音频提示保存在一起。让你的 Agent 保留你满意的镜头，只重新生成有改动的镜头。

> 保留素材镜头和音乐。修改开场台词，把标题移到产品上方，然后导出第二个版本。

## 项目链接

[官网](https://tencent.github.io/Admuse/) · [Hugging Face](https://huggingface.co/rakowang089/AdMuse-Video) · [微信](../wechat.png)

<p>
  <a href="../wechat.png"><img src="../wechat.png" width="224" alt="AdMuse 微信群二维码"></a><br>
  扫码加入 AdMuse 微信群
</p>

## Star 历史

<a href="https://www.star-history.com/?repos=Tencent%2FAdMuse&type=date&legend=top-left">
 <picture>
   <source media="(prefers-color-scheme: dark)" srcset="https://api.star-history.com/chart?repos=Tencent/Admuse&type=date&theme=dark&legend=top-left" />
   <source media="(prefers-color-scheme: light)" srcset="https://api.star-history.com/chart?repos=Tencent/Admuse&type=date&legend=top-left" />
   <img width="640" alt="Star 历史图表" src="https://api.star-history.com/chart?repos=Tencent/Admuse&type=date&legend=top-left" />
 </picture>
</a>

---

代码基于 [Apache 2.0](../../LICENSE) · [素材](../../ASSETS.md) · [第三方声明](../../admuse-video/NOTICE)
