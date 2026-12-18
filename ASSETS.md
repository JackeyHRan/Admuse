# AdMuse asset library

[123 ad samples](admuse-video/samples/CATALOG.md) · [119 personas](assets/personas/README.md) · [10 skills](#ad-skills) · [80+ effects](#effects) · [6 caption styles](#captions)

Pick a sample for its shots and timing, a persona for the presenter, and a skill for the creative direction. Give your agent those links and your product photo.

## Ad samples

Select a style to open its source or watch a finished example.

<a href="admuse-video/samples/CATALOG.md">
  <picture>
    <source media="(max-width: 640px)" srcset="assets/readme/asset-overview-mobile.webp">
    <img src="assets/readme/asset-overview.webp" width="960" alt="Ad samples, presenter portraits and typography examples">
  </picture>
</a>

| Style | What to reuse | Video |
| --- | --- | --- |
| [Handheld UGC](admuse-video/samples/canvas/vk-261201-1652-35b6/vk-261201-1652-35b6.py) | A conversational opening in a parked car | [Watch](https://videomaker-30171.sz.gfp.tencent-cloud.com/muse-open/site-media/v1/k-ugc.mp4) |
| [3D product reveal](admuse-video/samples/canvas/vk-261201-1729-8a95/vk-261201-1729-8a95.py) | An exploded view of a pair of headphones | [Watch](https://videomaker-30171.sz.gfp.tencent-cloud.com/muse-open/site-media/v1/k-headphones.mp4) |
| [Luxury haircare](admuse-video/samples/canvas/vk-261201-2104-830c/vk-261201-2104-830c.py) | Macro shots that delay the full product reveal | [Watch](https://videomaker-30171.sz.gfp.tencent-cloud.com/muse-open/site-media/v1/k-luxury.mp4) |
| [Beauty](admuse-video/samples/canvas/vk-261204-1241-2f65/vk-261204-1241-2f65.py) | A foundation bottle emerging from an oil painting | [Watch](https://videomaker-30171.sz.gfp.tencent-cloud.com/muse-open/site-media/v1/v-monet.mp4) |
| [Food](admuse-video/samples/canvas/vk-261204-1253-9bdd/vk-261204-1253-9bdd.py) | A potato slicing sequence in slow motion | [Watch](https://videomaker-30171.sz.gfp.tencent-cloud.com/muse-open/site-media/v1/v-food.mp4) |
| [One take](admuse-video/samples/canvas/vk-261204-1236-bdec/index.html) | A continuous camera move through a fantasy scene | [Watch](https://videomaker-30171.sz.gfp.tencent-cloud.com/muse-open/site-media/v1/v-one-shot.mp4) |

[Browse all 123 samples by format →](admuse-video/samples/CATALOG.md) The projects include editable source. Use your own media or generate the shots the project needs.

## Ad personas

[![Presenter portraits for beauty, fashion and everyday products](assets/personas/beauty-and-lifestyle.webp)](assets/personas/README.md#beauty-and-lifestyle)

[Browse 119 personas](assets/personas/README.md) · [Get the CSV](assets/personas/personas.csv) · [Use a reference in a canvas](admuse-video/docs/personas.md#画布引用)

The CSV includes the original Chinese character briefs, usage notes and direct media links. Each persona has a portrait and three scenes. Start with a portrait for appearance and a scene for lighting or framing. These fictional roles do not imply endorsements.

## Ad skills

Install [AdMuse Video](README.md#quickstart) once. It includes the main production skill and nine specialized skills.

| Skill | What to ask for |
| --- | --- |
| [AdMuse Video](admuse-video/SKILL.md) | Turn my brief into an MP4 and an editable project. |
| [Phone UGC](admuse-video/skills/phone-ugc-ad/SKILL.md) | Introduce my product in a conversation filmed on a phone. |
| [Product montage](admuse-video/skills/product-montage/SKILL.md) | Start with a close-up of the texture. Save the full reveal for the last shot. |
| [Clip replica](admuse-video/skills/clip-replica/SKILL.md) | Follow the shot order and pacing of this reference with my product. |
| [Reference remake](admuse-video/skills/rea-remake-v2/SKILL.md) | Rebuild the shots and overlays separately so I can change the offer later. |
| [Story to pitch](admuse-video/skills/bridge-information-ad/SKILL.md) | Open with a familiar problem, then cut to a product demonstration. |
| [Crowd opening](admuse-video/skills/crowd-frenzy-preroll-hardad-v1/SKILL.md) | Open on a crowd, then cut to a close-up of the item. |
| [Science memes](admuse-video/skills/science-meme-ad/SKILL.md) | Open with a misconception and explain it with reaction cards. |
| [Music remix](admuse-video/skills/music-remix-ad-v2-fast/SKILL.md) | Time the product reveals to the beat of my track. |
| [Game pre-roll](admuse-video/skills/preroll-remix-game/SKILL.md) | Use a short story to lead into gameplay. |

## Effects

![Eight effects rendered by VideoKit, including headlines, a price tag and a call to action](assets/readme/styles/effects.webp)

Ask your agent to add a named effect, for example “Use `boldword` for the opening line and `tkcta` for the final Shop Now button.” Run `vk explain fx boldword` for its fields and examples.

<details>
<summary>Browse all 83 effects by category</summary>

| Category | Component source |
| --- | --- |
| Titles and chapters | [`ephook`](admuse-video/fx_src/src/fx/vk/ephook.tsx) · [`emphhook`](admuse-video/fx_src/src/fx/vk/emphhook.tsx) · [`barwipe`](admuse-video/fx_src/src/fx/vk/barwipe.tsx) · [`cornerstack`](admuse-video/fx_src/src/fx/vk/cornerstack.tsx) · [`epnext`](admuse-video/fx_src/src/fx/vk/epnext.tsx) |
| Text emphasis | [`popword`](admuse-video/fx_src/src/j048/screens_ch6.tsx) · [`checkcard`](admuse-video/fx_src/src/fx/vk/checkcard.tsx) · [`notecard`](admuse-video/fx_src/src/fx/vk/notecard.tsx) · [`blockhook`](admuse-video/fx_src/src/fx/vk/blockhook.tsx) · [`epbanner`](admuse-video/fx_src/src/fx/vk/epbanner.tsx) · [`epaside`](admuse-video/fx_src/src/fx/vk/epaside.tsx) · [`kinetic`](admuse-video/fx_src/src/fx/vk/kinetic.tsx) |
|  | [`neonword`](admuse-video/fx_src/src/fx/vk/neonword.tsx) · [`varietyword`](admuse-video/fx_src/src/fx/vk/varietyword.tsx) · [`stampword`](admuse-video/fx_src/src/fx/vk/stampword.tsx) · [`promofire`](admuse-video/fx_src/src/fx/vk/promofire.tsx) |
| Media overlays | [`broll`](admuse-video/fx_src/src/j048/screens_ch8.tsx) · [`bigimg`](admuse-video/fx_src/src/fx/vk/bigimg.tsx) · [`poolimg`](admuse-video/fx_src/src/fx/vk/poolimg.tsx) · [`chatbubble`](admuse-video/fx_src/src/fx/vk/chatbubble.tsx) |
| Labels and stickers | [`floatcard`](admuse-video/fx_src/src/cards/FloatCard.tsx) · [`taglabel`](admuse-video/fx_src/src/fx/vk/taglabel.tsx) · [`stickernote`](admuse-video/fx_src/src/fx/vk/stickernote.tsx) · [`verttag`](admuse-video/fx_src/src/fx/vk/verttag.tsx) |
| Motion accents | [`glitchflash`](admuse-video/fx_src/src/j048/overlays.tsx) · [`speedline`](admuse-video/fx_src/src/fx/vk/speedline.tsx) |
| Persistent overlays | [`subtitle`](admuse-video/fx_src/src/subtitle/CaptionTrack.tsx) · [`watermark`](admuse-video/fx_src/src/j048/Hud48.tsx) · [`ai_banner_muse`](admuse-video/fx_src/src/j048/Hud48.tsx) |
| Promotional graphics | [`topcard`](admuse-video/fx_src/src/fx/vk/hardadkit.tsx) · [`vertlabel`](admuse-video/fx_src/src/fx/vk/hardadkit.tsx) · [`banner`](admuse-video/fx_src/src/fx/vk/hardadkit.tsx) · [`rushpop`](admuse-video/fx_src/src/fx/vk/hardadkit.tsx) · [`tinysub`](admuse-video/fx_src/src/fx/vk/hardadkit.tsx) · [`timecard`](admuse-video/fx_src/src/fx/vk/hardadkit.tsx) · [`pipface`](admuse-video/fx_src/src/fx/vk/hardadkit.tsx) |
|  | [`topclaim`](admuse-video/fx_src/src/fx/vk/hardadkit.tsx) · [`nameplate`](admuse-video/fx_src/src/fx/vk/hardadkit.tsx) · [`yellowbar`](admuse-video/fx_src/src/fx/vk/hardadkit.tsx) · [`yellowsun`](admuse-video/fx_src/src/fx/vk/hardadkit.tsx) · [`whitepill`](admuse-video/fx_src/src/fx/vk/hardadkit.tsx) · [`prodbanner`](admuse-video/fx_src/src/fx/vk/hardadkit.tsx) · [`jtext`](admuse-video/fx_src/src/fx/vk/hardadkit.tsx) |
|  | [`jribbon`](admuse-video/fx_src/src/fx/vk/hardadkit.tsx) · [`jdisc`](admuse-video/fx_src/src/fx/vk/hardadkit.tsx) · [`hotcorner`](admuse-video/fx_src/src/fx/vk/adpack.tsx) · [`yellowtop`](admuse-video/fx_src/src/fx/vk/adpack.tsx) · [`hookline`](admuse-video/fx_src/src/fx/vk/adpack.tsx) · [`idplate`](admuse-video/fx_src/src/fx/vk/adpack.tsx) · [`prodcorner`](admuse-video/fx_src/src/fx/vk/adpack.tsx) |
|  | [`feedtitle`](admuse-video/fx_src/src/fx/vk/feedkit.tsx) · [`feedpill`](admuse-video/fx_src/src/fx/vk/feedkit.tsx) · [`feedtape`](admuse-video/fx_src/src/fx/vk/feedkit.tsx) · [`feedbeads`](admuse-video/fx_src/src/fx/vk/feedkit.tsx) · [`feedpanel`](admuse-video/fx_src/src/fx/vk/feedkit.tsx) · [`feedbadge`](admuse-video/fx_src/src/fx/vk/feedkit.tsx) |
| Social video | [`tktext`](admuse-video/fx_src/src/fx/vk/tktext.tsx) · [`tkcaption`](admuse-video/fx_src/src/fx/vk/tkcaption.tsx) · [`boldword`](admuse-video/fx_src/src/fx/vk/boldword.tsx) · [`tkreply`](admuse-video/fx_src/src/fx/vk/tkreply.tsx) · [`tkcta`](admuse-video/fx_src/src/fx/vk/tkcta.tsx) · [`tkfeed`](admuse-video/fx_src/src/fx/vk/tkfeed.tsx) · [`tkbadge`](admuse-video/fx_src/src/fx/vk/tkbadge.tsx) |
|  | [`tkrank`](admuse-video/fx_src/src/fx/vk/tkrank.tsx) · [`tkprice`](admuse-video/fx_src/src/fx/vk/tkprice.tsx) · [`tkcart`](admuse-video/fx_src/src/fx/vk/tkcart.tsx) |
| Product montage | [`pmbanner`](admuse-video/fx_src/src/fx/vk/pmkit.tsx) · [`pmgrab`](admuse-video/fx_src/src/fx/vk/pmkit.tsx) · [`pmlabel`](admuse-video/fx_src/src/fx/vk/pmkit.tsx) · [`pmstack`](admuse-video/fx_src/src/fx/vk/pmkit.tsx) · [`pmendtitle`](admuse-video/fx_src/src/fx/vk/pmkit.tsx) · [`pmname`](admuse-video/fx_src/src/fx/vk/pmkit.tsx) · [`pmglass`](admuse-video/fx_src/src/fx/vk/pmkit.tsx) |
|  | [`pmtext`](admuse-video/fx_src/src/fx/vk/pmcyan.tsx) · [`pmbar`](admuse-video/fx_src/src/fx/vk/pmcyan.tsx) · [`pmcard`](admuse-video/fx_src/src/fx/vk/pmcyan.tsx) · [`pmintro`](admuse-video/fx_src/src/fx/vk/pmcyan.tsx) |
| Short drama | [`drtitle`](admuse-video/fx_src/src/fx/vk/drama.tsx) · [`drname`](admuse-video/fx_src/src/fx/vk/drama.tsx) · [`drtime`](admuse-video/fx_src/src/fx/vk/drama.tsx) · [`drnext`](admuse-video/fx_src/src/fx/vk/drama.tsx) · [`drmark`](admuse-video/fx_src/src/fx/vk/drama.tsx) · [`drcorner`](admuse-video/fx_src/src/fx/vk/drama.tsx) |

</details>

[Effect placement](admuse-video/docs/fx-layout.md) · [Build a custom effect](admuse-video/docs/custom-fx.md)

## Captions

<picture>
  <source media="(prefers-reduced-motion: reduce)" srcset="assets/readme/styles/captions-still.webp">
  <img src="assets/readme/styles/captions.webp" width="960" alt="Four caption examples. A purple box follows each word in tkcaption, feed_yellow accents the discount, karaoke_glow lights up each spoken word, and neon_green glows across the whole line.">
</picture>

Use `tkcaption` for short phrases timed to a presenter’s voice. Add it as an `Fx` with `kind="tkcaption"` and set `data={"shot": "G1", "mode": "box"}` to follow the word timings of shot `G1`.

For captions throughout the ad, choose one of the five `SubtitlePolicy` presets. Try `SubtitlePolicy(style="feed_yellow")` with `Save 【50%】 today`. Leave the text unmarked for karaoke timing or a continuous neon glow.

| Style | Treatment |
| --- | --- |
| [`tkcaption`](admuse-video/fx_src/src/fx/vk/tkcaption.tsx) | A colored box follows the current word in each phrase (FX) |
| [`feed_yellow`](admuse-video/fx_src/src/subtitle/substyles/feed_yellow.ts) | Yellow text with an orange accent on a chosen word |
| [`karaoke_glow`](admuse-video/fx_src/src/subtitle/substyles/karaoke_glow.ts) | Words brighten as the speaker says them |
| [`neon_green`](admuse-video/fx_src/src/subtitle/substyles/neon_green.ts) | Dark lettering with a continuous green glow |
| [`stroke_shadow`](admuse-video/fx_src/src/subtitle/substyles/stroke_shadow.ts) | White text with a dark outline and shadow |
| [`feed`](admuse-video/fx_src/src/subtitle/substyles/feed.ts) | White text with a gold accent |

[Caption settings](admuse-video/docs/canvas.md#字幕与版式) · [Back to the quickstart](README.md#quickstart)

## Media and code

The [Apache 2.0 license](LICENSE) covers the code. The sample videos, product imagery and persona references are linked separately. Check the terms for the media and models you use before publishing a campaign.
