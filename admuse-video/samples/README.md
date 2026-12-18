# Bundled samples

[Browse all 123 samples by ad format](CATALOG.md) or [choose a presenter](../../assets/personas/README.md).

Reference canvases ship with VideoKit. They document structure, timing and the
`Project` API; they are not self-contained media bundles.

## Layout

```
samples/
  index/<id>.json                 # one entry per sample
  canvas/<id>/
    <id>.py                       # the canvas (PROJECT = Project(...))
    <id>_fx.tsx | _fx.jsx         # only when the sample has custom Fx
    code/<page>/                  # native HTML pages (page source, tracked)
    index.html                    # native page drawn straight from the root
    assets/                       # NOT tracked; supply your own files here
```

`assets/` is intentionally absent from git. The canvases reference paths such as
`assets/persona/host.png`, `assets/product/box.png` and `assets/sfx/whoosh.wav`; in a
clean checkout those references are dangling. Put your own media at the referenced paths
(or replace the references) before checking or rendering.

`code/` holds the HTML/JS that renders a page-based sample. It is tracked because it is
the editable source: change the copy inside the page, re-render it, and the canvas picks
up the new `code/<page>.mp4` without any edit. Page media (product photos, plates,
backdrop video, fonts) still lives under `assets/` and is not tracked.

`assets_root=''` is still intentional: `load_project()` pins an empty `assets_root` to the
sample directory, so `assets/…` resolves next to the canvas once you add files. When you
copy a canvas into your own job, replace the `assets/…` files with that job's media; the
job's normal `assets/` directory is used instead.

## Three default states

Every sample is in exactly one of these states. Read `default_state` in the canvas header
comment (or the first line of the file) before running it.

| Default state | How to tell | What a run needs |
| --- | --- | --- |
| **Generate** | `REGEN = {'S01'}` near the end of the canvas | A configured provider and model key. Nothing else. |
| **Re-render** | `REGEN = set()` and shots carry `source=` / takes | The media at the referenced `assets/…` paths, or a previous generation. Flip `REGEN` to the shot ids to generate instead. |
| **Generate from inline prompts** | No `REGEN` block and `cuts=` / `action=` on the shots | A provider and model key. Four samples in this state have no `source=` at all, so `vk compile` stops with “source 为空” until you run `vk submit` first. |

Media never ships. When a sample shows a missing `assets/…` file, that is the slot for your
own footage, not a broken reference.

## Editing a page-based sample

Samples whose picture comes from a native HTML page keep that page under `code/`:

```sh
# 1. change the copy inside the page (headline, product name, price label …)
$EDITOR admuse-video/samples/canvas/<id>/code/C01/index.html

# 2. re-render the page; the canvas keeps pointing at code/C01.mp4
vk render submit admuse-video/samples/canvas/<id>/code/C01/index.html \
  -o admuse-video/samples/canvas/<id>/code/C01.mp4
```

The page declares its own `window.DEMO = {width, height, fps, duration}` and lays out at a
fixed pixel size, so keep replacement copy close to the original length — long strings
overflow the layout. Pages reference page media through `../../assets/…`; supply those
files before rendering.

## What the samples demonstrate

- First sample: a 49s first-person skincare vlog with native voice and product end card.
- Second sample: a 107s science/meme ad with TTS plus native segments and a companion
  `_fx.jsx`; it deliberately generates no images.
- Third sample: a 177s costume-drama product episode with 15 shots; its on-screen
  typography is a set of job-local TSX effects in `<id>_fx.tsx`, rendered through the
  `pixi.js` dependency in `admuse-video/node/package.json`.

The third sample uses a fictional brand; its product claims are illustrative only. No BGM
ships with the samples. Replace the copy, review health claims, and add your own licensed
music/sound if needed.

The two bridge-based ad samples use fictional copy and accept user-supplied product
and character reference images. The crowd frenzy sample shows the full preroll and
hard-ad structure from the bundled no-image-generation template.

| Sample | Reference images |
| --- | --- |
| `双人讲解` | `persona_man_scene.jpg`, `persona_woman_scene.png` |
| `桥段拼接` | `presenter.png`, `product.jpg` |
| `疯抢前贴` | `shopper.png`, `bro.png`, `mom.png`, `aunt.png`, `prod.jpg` |

Put these files in the sample's `assets/` directory or update the canvas to use
your own filenames. The bridge-based ad and crowd frenzy skills each ship a fictional
product image under `references/assets/` that can be used to inspect layout.

## Run

```sh
vk lookup sample
vk lookup sample --tag 'Beauty and personal care'
vk lookup sample --get 'Skincare video diary'
canvas=$(vk lookup sample --get 'Skincare video diary' --json | python3 -c 'import json, sys; print(json.load(sys.stdin)["code"])')
vk check "$canvas"
```

`vk check` will list the missing `assets/…` files until you supply them — including the
custom effect font at `assets/linhai-lishu.ttf` for the third sample. Until it is supplied,
that effect falls back to a system font. `vk lookup sample --get <unique-tag-or-full-name>` reports missing
fixed paths separately from shot sources. In JSON, `media` and `missing` describe only
the fixed-path scan. `shot_media` lists shots without an explicit source or usable active
take (`pending`), unresolved local shot sources (`missing`), and unchecked remote sources
(`remote`). A `null` value means the canvas could not be inspected. Blank shots don't
need source media. This check does not test compilation or other rendering dependencies.

Use `--tag` with an English or Chinese tag from the [catalog](CATALOG.md), or an industry label. Use `--get` with a unique tag or the full sample name. Quote names and tags with spaces. Add `--json` for the source path (`code`) and English metadata (`name_en`, `tags_en`). See [industry labels](../docs/asset-search.md#按行业查样本) (`vk doc asset-search`).

`vk lookup sample` reads `samples/index/` next to this README, which is the skill's
embedded sample library. The paths returned in JSON are absolute; copy the canvas you need into
a job and supply your own assets. Generation still needs a configured provider and a
model key.
