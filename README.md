<p align="center">
  <a href="https://tencent.github.io/Admuse/"><img src="assets/readme/admuse.svg" width="270" alt="AdMuse"></a>
</p>

<h3 align="center">Turn a product image into a high-performing ad with WorkBuddy, Claude Code or Codex.</h3>

<p align="center">
  <a href="assets/readme/wechat.png"><img height="20" alt="AdMuse WeChat user group" src="https://img.shields.io/badge/WeChat-079E59?style=flat-square&amp;logo=wechat&amp;logoColor=white"></a>
  <a href="LICENSE"><img height="20" alt="Code licensed under Apache 2.0" src="https://img.shields.io/badge/Code-Apache--2.0-2878BA?style=flat-square"></a>
  <a href="https://huggingface.co/rakowang089/AdMuse-Video"><img height="20" alt="AdMuse Video on Hugging Face" src="https://img.shields.io/badge/Hugging_Face-24292F?style=flat-square&amp;logo=huggingface&amp;logoColor=FFD21E"></a>
  <a href="admuse-video/SKILL.md"><img height="20" alt="Agent skill" src="https://img.shields.io/badge/Agent-Skill-8455DC?style=flat-square&amp;logo=github&amp;logoColor=white"></a>
  <a href="https://arxiv.org/pdf/2612.28881"><img height="20" alt="Tech report" src="https://img.shields.io/badge/arXiv-2612.28881-B31B1B?style=flat-square&amp;logo=arxiv&amp;logoColor=white"></a>
</p>

<p align="center">
  <strong><a href="https://tencent.github.io/Admuse/?lang=en">Website</a> · <a href="ASSETS.md">Assets</a> · <a href="#quickstart">Quickstart</a> · <a href="#demo-gallery">Demos</a> · <a href="https://tencent.github.io/Admuse/assets/downloads/main.pdf">Technical Report</a> · <a href="assets/readme/README.zh.md">中文</a></strong>
</p>

<p align="center">
  <a href="ASSETS.md">
    <picture>
      <source media="(prefers-reduced-motion: reduce)" srcset="assets/readme/asset-overview.webp">
      <img src="assets/readme/ad-library.webp" width="960" alt="Browse the AdMuse library. Product ads, talking presenters, captions and effects scroll past in three rows.">
    </picture>
  </a>
</p>

<p align="center">
  <a href="admuse-video/samples/CATALOG.md"><b>123&nbsp;samples</b></a> ·
  <a href="assets/personas/README.md"><b>119&nbsp;personas</b></a> ·
  <a href="ASSETS.md#ad-skills"><b>10&nbsp;skills</b></a> ·
  <a href="ASSETS.md#effects"><b>80+&nbsp;effects</b></a> ·
  <a href="ASSETS.md#captions"><b>6&nbsp;caption styles</b></a>
</p>

**AdMuse Video** turns winning ads into open-source skills and samples. Pick one or bring a reference ad. Your agent delivers an ad video and an editable project.

## Quickstart

Ask your agent (such as **Codex** or **WorkBuddy**) to install `tencent/admuse`, then attach your product photo:

```sh
npx skills add tencent/admuse
# create a beauty creator’s shoppable video
```

For new footage, use your agent’s generation tools or [connect a provider](admuse-video/docs/byo-providers.md). With just a product image and codex, try a motion graphics ad.

[Local setup](admuse-video/docs/first-start.md) · [Run Studio](studio/README.md) · [Docs](admuse-video/docs/index.md) · [AdMuse platform](https://admuse.qq.com/#/index)

## How it works

**Swap the product, keep the cast.** [Try the swap](https://tencent.github.io/Admuse/?lang=en#parameters) and change the headline or captions in your browser.

<p align="center">
  <a href="https://tencent.github.io/Admuse/?lang=en#parameters"><img src="assets/readme/canvas.gif" width="720" alt="Editing the canvas in the website demo. The product changes from napkins to a hair dryer, the headline moves up and turns purple and white, and captions highlight one word at a time."></a>
</p>

| Start with | Try this with your agent |
| --- | --- |
| [Handheld review](admuse-video/samples/canvas/vk-261201-1652-35b6/vk-261201-1652-35b6.py) | Keep the car setting and the camera angle. Show my product in the first three seconds. |
| [Luxury reveal](admuse-video/skills/product-montage/SKILL.md) | Start with a drop of serum. Pull back to reveal the bottle. |
| [Reference ad](admuse-video/skills/rea-remake-v2/SKILL.md) | Match the cuts and camera moves. Replace the product and rewrite the offer. |

⭐ **Star AdMuse** to save the [asset library](ASSETS.md).

## Demo gallery

[Explore the full video gallery ↗](https://tencent.github.io/Admuse/?lang=en)

### Code to video

Use a frontier model such as *GPT-6.3 Astra* with AdMuse Video to create motion graphics for product launches and brand campaigns.

<table>
<tr>
<td width="50%" valign="top"><video src="https://github.com/user-attachments/assets/30c6bbf4-80e8-4ac9-8d1d-e4b51d67336a" controls muted></video></td>
<td width="50%" valign="top"><video src="https://github.com/user-attachments/assets/281e327b-a81e-4670-b3eb-ab48faad2dc6" controls muted></video></td>
</tr>
</table>

<details>
<summary>More code-to-video demos</summary>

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

### Skill/sample-guided ads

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

### Reference ads and remakes

The reference ad is on the left; the AdMuse remake is on the right. In our head-to-head study of how closely the remakes followed the reference, AdMuse received **62.3%** of votes and HeyGen HyperFrames received **37.7%**.

#### Green grape gummies

<table>
<tr>
<td width="50%" valign="top"><video src="https://github.com/user-attachments/assets/f9348c8f-aacf-4d70-aa7e-849da5944d59" controls muted></video></td>
<td width="50%" valign="top"><video src="https://github.com/user-attachments/assets/f0bc5554-a828-4308-a002-469b7a1019bd" controls muted></video></td>
</tr>
</table>

#### Over-ear noise-cancelling headphones

<table>
<tr>
<td width="50%" valign="top"><video src="https://github.com/user-attachments/assets/4babe1ae-35e6-4068-a496-5898686c7e5d" controls muted></video></td>
<td width="50%" valign="top"><video src="https://github.com/user-attachments/assets/0d79c0c0-7ef6-45d1-8001-e7fc71a97c59" controls muted></video></td>
</tr>
</table>

#### Yunchuan sparkling mineral water

<table>
<tr>
<td width="50%" valign="top"><video src="https://github.com/user-attachments/assets/95b2c06a-e360-4634-a3dd-056caa38c6d4" controls muted></video></td>
<td width="50%" valign="top"><video src="https://github.com/user-attachments/assets/f1ee2946-638f-4707-a73f-588df6334910" controls muted></video></td>
</tr>
</table>

#### Qingyu green grape sparkling water

<table>
<tr>
<td width="50%" valign="top"><video src="https://github.com/user-attachments/assets/3fcd30a4-fe9c-42f7-ad71-a99fd36b9783" controls muted></video></td>
<td width="50%" valign="top"><video src="https://github.com/user-attachments/assets/0ff7b757-9646-4e51-ad95-c2bdcdef547e" controls muted></video></td>
</tr>
</table>

#### SEROVAL Tideline watch

<table>
<tr>
<td width="50%" valign="top"><video src="https://github.com/user-attachments/assets/77db6fea-316d-4d3a-80dc-8e062328c38c" controls muted></video></td>
<td width="50%" valign="top"><video src="https://github.com/user-attachments/assets/dbd2e413-723b-4b92-904f-570126abdbcb" controls muted></video></td>
</tr>
</table>

#### Concept car brand film

<table>
<tr>
<td width="50%" valign="top"><video src="https://github.com/user-attachments/assets/f6ac73ed-533f-454e-bdfd-1a5c62f26138" controls muted></video></td>
<td width="50%" valign="top"><video src="https://github.com/user-attachments/assets/71d6336e-c405-4b3d-8f43-d47260c3c961" controls muted></video></td>
</tr>
</table>

#### Travel spot 113

<table>
<tr>
<td width="50%" valign="top"><video src="https://github.com/user-attachments/assets/8d3a42ee-5dae-49b6-954b-c9ab29b081e8" controls muted></video></td>
<td width="50%" valign="top"><video src="https://github.com/user-attachments/assets/b4be9a24-69ad-4d73-86a6-11f769b60884" controls muted></video></td>
</tr>
</table>

## Coming soon

We plan to open-source two more projects for ad creation.

- **AdMuse Image** — An agent for creating product images and ad visuals.

  <a href="https://github.com/user-attachments/assets/786794ea-c161-4280-a7ea-000711d3f159"><img src="https://github.com/user-attachments/assets/786794ea-c161-4280-a7ea-000711d3f159" width="70%" alt="AdMuse Image shows two nine-panel ads, one telling a story about feeding a cat and the other highlighting a plush penguin charm."></a>

<table>
<tr>
<td><video src="https://github.com/user-attachments/assets/1aa0845a-8b9c-49b5-9ac5-678a88624601" controls muted></video></td>
</tr>
</table>

- **Playable Ads** — Interactive game tryouts for ad campaigns.

<table>
<tr>
<td><video src="https://github.com/user-attachments/assets/4b008ba1-e466-4cbe-89fd-f85f673eb7bc" controls muted></video></td>
</tr>
</table>

## What can I make?

| Format | Example | Creative approach |
| --- | --- | --- |
| Creator-led ad | [Skincare vlog](admuse-video/samples/canvas/vk-260924-0014-e021/vk-260924-0014-e021.py) | Open with a skincare concern and show the product in a timed offer card. |
| Short drama | [Period comedy](admuse-video/samples/canvas/vk-261012-1909-3efc/vk-261012-1909-3efc.py) | Make a cleanser the solution to a character’s predicament. |
| Motion graphics | [Code to video](#code-to-video) | Animate type, layouts and transitions locally with code. |
| 3D product demo | [Headphones](#over-ear-noise-cancelling-headphones) | Pull the headphones apart to show how they work. |
| Social ad | [Grape gummies](#green-grape-gummies) | Time visual effects to the product reveal. |
| Documentary | [Mineral water](#yunchuan-sparkling-mineral-water) | Trace the water back to its source with landscape shots and narration. |
| Macro product ad | [Sparkling water](#qingyu-green-grape-sparkling-water) | Use close-ups of fruit and bubbles to suggest flavour. |
| Luxury ad | [Tideline watch](#seroval-tideline-watch) | Reveal the watch slowly, in time with the music. |
| Brand film | [Concept car](#concept-car-brand-film) | Combine generated footage with graphics rendered in code. |
| Travel spot | [Travel spot #113](#travel-spot-113) | Adapt a reference film’s cuts to a new cast and product. |

## How do I make a second version?

A [canvas](admuse-video/docs/canvas.md) keeps the cast, shots, dialogue, effects and audio cues together. Ask your agent to keep the takes you like and regenerate only the shots that changed.

> Keep the footage and music. Change the opening line, move the headline above the product and export a second cut.

## Project links

[Website](https://tencent.github.io/Admuse/) · [Hugging Face](https://huggingface.co/rakowang089/AdMuse-Video) · [WeChat](assets/readme/wechat.png)

<p>
  <a href="assets/readme/wechat.png"><img src="assets/readme/wechat.png" width="224" alt="QR code for the AdMuse WeChat user group"></a><br>
  Scan to join the AdMuse WeChat user group
</p>

## Star History

<a href="https://www.star-history.com/?repos=Tencent%2FAdMuse&type=date&legend=top-left">
 <picture>
   <source media="(prefers-color-scheme: dark)" srcset="https://api.star-history.com/chart?repos=Tencent/Admuse&type=date&theme=dark&legend=top-left" />
   <source media="(prefers-color-scheme: light)" srcset="https://api.star-history.com/chart?repos=Tencent/Admuse&type=date&legend=top-left" />
   <img width="640" alt="Star History Chart" src="https://api.star-history.com/chart?repos=Tencent/Admuse&type=date&legend=top-left" />
 </picture>
</a>

---

Code under [Apache 2.0](LICENSE) · [Assets](ASSETS.md) · [Third-party notices](admuse-video/NOTICE)
