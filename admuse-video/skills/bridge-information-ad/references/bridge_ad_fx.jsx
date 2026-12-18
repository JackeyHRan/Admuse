import React, {useEffect, useLayoutEffect, useRef, useState} from 'react';
import {staticFile, useCurrentFrame, useVideoConfig} from 'vk-fx';
import {Assets, autoDetectRenderer, Container, FillGradient, Graphics, Matrix, Sprite, Text, TextStyle, Texture} from 'pixi.js';

// VideoKit owns the frame clock and the component lifecycle. Each effect owns its Pixi scene.
class EffectBase {
  async init() {}
  dispose() {}
}

const readStr = (params, key) => String(params[key] ?? '');
const readNum = (params, key) => typeof params[key] === 'number' ? params[key] : 0;
const glyphPaddingFor = (size) => Math.ceil(size * 0.2);
const withFontFallback = (family) => `${family}, system-ui, sans-serif`;
const EXCLAIM_MARKS = {id: 'promo-exclaim'};
const textureUrls = {
  "promo-flame": 'data:image/png;base64,' +
    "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" +
    "duzQ+J7n9D/ZyEUUeJ9sQAAAAABJRU5ErkJggg==",
  "promo-exclaim": 'data:image/png;base64,' +
    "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" +
    "AABJRU5ErkJggg==",
};
const textures = new Map();
let resources;
const fontLoads = new Map();

function getBundledTexture({id}) {
  return textures.get(id);
}

function loadFont(family, url) {
  if (!url || fontLoads.has(family)) return fontLoads.get(family);
  const load = new FontFace(family, `url("${url}")`, {weight: '100 900'}).load()
    .then(font => document.fonts.add(font));
  fontLoads.set(family, load);
  return load;
}

function loadResources() {
  resources ??= Promise.all([
    new FontFace('BridgeHeavy', `url("${staticFile('fonts/SourceHanSansSC-Heavy.otf')}")`, {weight: '900'}).load()
      .then(font => document.fonts.add(font))
      .catch(() => console.warn('Bridge ad effects are using the system font.')),
    ...Object.entries(textureUrls).map(async ([id, url]) => {
      textures.set(id, await Assets.load({src: url, parser: 'loadTextures'}));
    }),
  ]);
  return resources;
}

function timeInEffect(time, length, duration) {
  if (duration.mode === 'static') return 0;
  const enter = duration.in ?? 0;
  const exit = duration.out ?? 0;
  const shrink = enter + exit > length ? length / (enter + exit) : 1;
  if (time < enter * shrink) return time / shrink;
  const middle = duration.middle?.base ?? 0;
  const exitAt = length - exit * shrink;
  if (exit && time >= exitAt) return enter + middle + (time - exitAt) / shrink;
  return enter + (middle ? (time - enter * shrink) % middle : 0);
}

function measureText(layout, {text, fontFamily, fontSize}) {
  const ctx = document.createElement('canvas').getContext('2d');
  ctx.font = `900 ${fontSize}px ${fontFamily}`;
  const lines = String(text).split('\n');
  const metrics = lines.map(line => ctx.measureText(line || '字'));
  const width = Math.max(...metrics.map(m => m.width));
  const height = lines.length * Math.max(...metrics.map(m => Math.max(
    m.actualBoundingBoxAscent + m.actualBoundingBoxDescent,
    m.fontBoundingBoxAscent + m.fontBoundingBoxDescent,
  )));
  const {left = layout.padding?.x ?? 0, right = layout.padding?.x ?? 0,
    top = layout.padding?.y ?? 0, bottom = layout.padding?.y ?? 0} = layout.padding ?? {};
  return {x: (layout.width - width) / 2 - left, y: (layout.height - height) / 2 - top,
    width: width + left + right, height: height + top + bottom};
}

function position(layout, effect, params, width, height) {
  const {w, x = width / 2, y = height / 2, rotate = 0, anchor = [0.5, 0.5]} = params;
  const base = measureText(layout, {...layout.defaults, text: layout.designText, fontFamily: params.fontFamily});
  const measured = measureText(layout, params);
  const rect = effect.measureContent?.(params) ?? measured;
  const vp = layout.visualPadding ?? {};
  const visualWidth = measured.width + (vp.left ?? vp.x ?? 0) + (vp.right ?? vp.x ?? 0);
  const preferred = layout.scale * Math.min(layout.width / base.width, layout.height / base.height);
  const scale = w ? w / rect.width : Math.min(preferred, width * 0.88 / visualWidth);
  const centerX = rect.x + rect.width * anchor[0];
  const centerY = rect.y + rect.height * anchor[1];
  const angle = rotate * Math.PI / 180;
  const a = scale * Math.cos(angle);
  const b = scale * Math.sin(angle);
  return new Matrix(a, b, -b, a, x - centerX * a + centerY * b, y - centerX * b - centerY * a);
}

function makeEffect(Effect, layout) {
  return function BridgeEffect({e}) {
    const frame = useCurrentFrame();
    const {fps, width, height} = useVideoConfig();
    const canvas = useRef(null);
    const instance = useRef(null);
    const [ready, setReady] = useState(false);

    useEffect(() => {
      let active = true;
      setReady(false);
      let renderer;
      let effect;
      window.__vkfxPending = (window.__vkfxPending || 0) + 1;
      async function init() {
        try {
          await loadResources();
          if (e.fontSrc && e.fontFamily) await loadFont(e.fontFamily, e.fontSrc);
          renderer = await autoDetectRenderer({
            width, height, preference: 'webgl', backgroundAlpha: 0, antialias: true,
          });
          effect = new Effect();
          await effect.init();
          if (!active) {
            effect.dispose();
            renderer.destroy();
            return;
          }
          instance.current = {renderer, effect, params: null, transform: null};
          setReady(true);
        } catch (error) {
          effect?.dispose();
          renderer?.destroy();
          console.error('Bridge ad effect could not initialize', error);
        } finally {
          window.__vkfxPending -= 1;
        }
      }
      init();
      return () => {
        active = false;
        instance.current?.effect.dispose();
        instance.current?.renderer.destroy();
        instance.current = null;
      };
    }, [width, height, e.fontSrc, e.fontFamily]);

    useLayoutEffect(() => {
      const current = instance.current;
      if (!ready || !current || !canvas.current) return;
      const {renderer, effect} = current;
      if (current.params !== e) {
        current.params = e;
        current.resolved = {...layout.defaults, ...e};
        current.transform = position(layout, effect, current.resolved, width, height);
      }
      const length = Math.max(1, e.end - e.start) / fps;
      const time = Math.max(0, (e.start < 0 ? -e.start : frame) / fps);
      effect.render({
        renderer, width: layout.width, height: layout.height,
        timeSec: timeInEffect(time, length, layout.duration),
        params: current.resolved, transform: current.transform,
      });
      const ctx = canvas.current.getContext('2d');
      ctx.clearRect(0, 0, width, height);
      ctx.drawImage(renderer.canvas, 0, 0);
    }, [ready, frame, e, fps, width, height]);

    return <canvas ref={canvas} width={width} height={height}
      style={{position: 'absolute', inset: 0, pointerEvents: 'none'}} />;
  };
}


// bao-kuan-re-mai
export const BaoKuanReMai = (() => {
  const INTRINSIC_W = 1280;
  const INTRINSIC_H = 720;
  const BASE_FONT_SIZE = 200;
  const PREVIEW_TEXT = "热卖爆款";
  const BAO_KUAN_FLAME = { id: 'promo-flame' };
  const DEFAULT_FLAME_WIDTH_RATIO = 2.7;
  const DEFAULT_FLAME_SCALE = 0.45;
  const DEFAULT_FLAME_PULSE_SCALE = 1.16;
  const DEFAULT_FLAME_OFFSET_X = 0;
  const DEFAULT_FLAME_OFFSET_Y = -60;
  const DEFAULT_FONT_WEIGHT = "900";
  const DEFAULT_ITALIC_ANGLE = 0;
  const DEFAULT_TILT_ANGLE = -2;
  const DEFAULT_OFFSET_X = 4;
  const DEFAULT_OFFSET_Y = 8;
  const DEFAULT_OUTER_STROKE_WIDTH = 41;
  const DEFAULT_INNER_STROKE_WIDTH = 10;
  const DEFAULT_SCHEME = "charming-orange-yellow";
  const FALLBACK_SCHEME = {
      label: "魅力橙黄",
      offsetColor: "#ff990a",
      offsetX: DEFAULT_OFFSET_X,
      offsetY: DEFAULT_OFFSET_Y,
      outerStrokeColor: "#fffae5",
      outerStrokeWidth: DEFAULT_OUTER_STROKE_WIDTH,
      innerStrokeColor: "#ff1a1a",
      innerStrokeWidth: DEFAULT_INNER_STROKE_WIDTH,
      fillTopColor: "#FFE817",
      fillBottomColor: "#FF3300",
  };
  const COLOR_SCHEMES = {
      [DEFAULT_SCHEME]: FALLBACK_SCHEME,
      "classic-red-yellow": {
          label: "经典红黄",
          offsetColor: "#ff990a",
          offsetX: DEFAULT_OFFSET_X,
          offsetY: DEFAULT_OFFSET_Y,
          outerStrokeColor: "#fffae5",
          outerStrokeWidth: DEFAULT_OUTER_STROKE_WIDTH,
          innerStrokeColor: "#ff1a1a",
          innerStrokeWidth: DEFAULT_INNER_STROKE_WIDTH,
          fillTopColor: "#ffee38",
          fillBottomColor: "#ff8800",
      },
  };
  function num(params, key, fallback) {
      const v = params[key];
      return typeof v === "number" && Number.isFinite(v) ? v : fallback;
  }
  function str(params, key, fallback) {
      const v = params[key];
      return typeof v === "string" ? v : fallback;
  }
  function scheme(params) {
      const key = str(params, "colorScheme", DEFAULT_SCHEME);
      return COLOR_SCHEMES[key] ?? FALLBACK_SCHEME;
  }
  const DEFAULT_CONTENT_OFFSET_X = 0;
  const DEFAULT_CONTENT_OFFSET_Y = 57;
  const DEFAULT_PULSE_SCALE = 1.1;
  const DEFAULT_ENTRANCE_DURATION = 0.6;
  const DEFAULT_STAMP_STAGGER = 0.25;
  const DEFAULT_LETTER_SPACING_RATIO = -0.26;
  function easeInQuad(t) {
      return t * t;
  }
  function easeOutCubic(t) {
      return 1 - Math.pow(1 - t, 3);
  }
  function backOut(t, amount = 2.5) {
      const r = t - 1;
      return 1 + (amount + 1) * r * r * r + amount * r * r;
  }
  const SCALE_FROM = 3.0;
  const SCALE_OVERSHOOT = 0.85;
  const PHASE1_RATIO = 0.533;
  function charStamp(t) {
      const ct = Math.max(0, Math.min(1, t));
      let scale;
      if (ct <= PHASE1_RATIO) {
          const p = ct / PHASE1_RATIO;
          scale = SCALE_FROM + (SCALE_OVERSHOOT - SCALE_FROM) * easeInQuad(p);
      }
      else {
          const p = (ct - PHASE1_RATIO) / (1 - PHASE1_RATIO);
          scale = SCALE_OVERSHOOT + (1 - SCALE_OVERSHOOT) * backOut(p);
      }
      const alpha = easeOutCubic(ct);
      return { scale, alpha };
  }
  const LOOP_BASE = 1.2;
  class BaoKuanReMaiEffect extends EffectBase {
      container = null;
      content = null;
      charGroups = [];
      charBaseXs = [];
      boundsMinX = 0;
      boundsMaxX = 0;
      boundsMinY = 0;
      boundsMaxY = 0;
      measureText = null;
      lastSig = "";
      flameSprite = null;
      flameBaseX = 0;
      flameBaseY = 0;
      flameHasEntered = false;
      flameBaseScale = 1;
      lastTimeSec = -1;
      async init() {
          this.container = new Container();
          this.content = new Container();
          this.container.addChild(this.content);
          this.flameSprite = new Sprite(getBundledTexture(BAO_KUAN_FLAME));
          this.flameSprite.anchor.set(0.5, 1);
          this.flameSprite.alpha = 0;
          this.content.addChild(this.flameSprite);
          this.measureText = new Text({ text: "", style: new TextStyle({}) });
          this.measureText.anchor.set(0.5);
      }
      disposeChars() {
          for (const cg of this.charGroups)
              cg.destroy({ children: true });
          this.charGroups = [];
          this.charBaseXs = [];
      }
      styleSignature(params) {
          const textVal = readStr(params, "text");
          const fontFamily = withFontFallback(readStr(params, "fontFamily"));
          const fontSize = readNum(params, "fontSize");
          const schemeKey = str(params, "colorScheme", DEFAULT_SCHEME);
          const italicAngle = num(params, "italicAngle", DEFAULT_ITALIC_ANGLE);
          const tiltAngle = num(params, "tiltAngle", DEFAULT_TILT_ANGLE);
          const letterSpacingRatio = num(params, "letterSpacingRatio", DEFAULT_LETTER_SPACING_RATIO);
          const flameWidthRatio = num(params, "flameWidthRatio", DEFAULT_FLAME_WIDTH_RATIO);
          const flameScale = num(params, "flameScale", DEFAULT_FLAME_SCALE);
          const flameOffsetX = num(params, "flameOffsetX", DEFAULT_FLAME_OFFSET_X);
          const flameOffsetY = num(params, "flameOffsetY", DEFAULT_FLAME_OFFSET_Y);
          const flamePulseScale = num(params, "flamePulseScale", DEFAULT_FLAME_PULSE_SCALE);
          return (`${textVal}|${fontFamily}|${fontSize}|${schemeKey}|` +
              `${italicAngle}|${tiltAngle}|${letterSpacingRatio}|` +
              `${flameWidthRatio}|${flameScale}|${flameOffsetX}|${flameOffsetY}|` +
              `${flamePulseScale}`);
      }
      rebuildChars(params) {
          this.disposeChars();
          this.flameHasEntered = false;
          if (!this.content)
              return;
          const text = readStr(params, "text");
          if (!text)
              return;
          const fontFamily = withFontFallback(readStr(params, "fontFamily"));
          const fontSize = readNum(params, "fontSize");
          const colors = scheme(params);
          const italicAngle = num(params, "italicAngle", DEFAULT_ITALIC_ANGLE);
          const tiltAngle = num(params, "tiltAngle", DEFAULT_TILT_ANGLE);
          const letterSpacingRatio = num(params, "letterSpacingRatio", DEFAULT_LETTER_SPACING_RATIO);
          const offsetColor = colors.offsetColor;
          const fontScale = fontSize / BASE_FONT_SIZE;
          const offsetX = colors.offsetX * fontScale;
          const offsetY = colors.offsetY * fontScale;
          const outerStrokeColor = colors.outerStrokeColor;
          const outerStrokeWidth = colors.outerStrokeWidth * fontScale;
          const innerStrokeColor = colors.innerStrokeColor;
          const innerStrokeWidth = colors.innerStrokeWidth * fontScale;
          const fillTopColor = colors.fillTopColor;
          const fillBottomColor = colors.fillBottomColor;
          const offsetStrokeWidth = Math.max(outerStrokeWidth, innerStrokeWidth);
          const skewX = -italicAngle * (Math.PI / 180);
          const glyphPadding = glyphPaddingFor(fontSize) + Math.ceil(Math.max(outerStrokeWidth, innerStrokeWidth, offsetStrokeWidth) / 2);
          const letterSpacing = Math.round(fontSize * letterSpacingRatio);
          const sharedOpts = {
              fontFamily,
              fontSize,
              fontWeight: DEFAULT_FONT_WEIGHT,
              fontStyle: "italic",
              align: "center",
              padding: glyphPadding,
          };
          const chars = Array.from(text);
          const charWidths = [];
          let totalW = 0;
          let maxCharH = 0;
          for (const ch of chars) {
              const t = new Text({
                  text: ch,
                  style: new TextStyle({
                      ...sharedOpts,
                      fill: outerStrokeColor,
                      stroke: { color: outerStrokeColor, width: outerStrokeWidth, join: "round" },
                  }),
              });
              t.anchor.set(0.5);
              const w = t.width;
              charWidths.push(w);
              totalW += w;
              maxCharH = Math.max(maxCharH, t.height);
              t.destroy();
          }
          totalW += letterSpacing * Math.max(0, chars.length - 1);
          const leftEdge = -totalW / 2;
          let cursorX = leftEdge;
          for (let i = 0; i < chars.length; i++) {
              const ch = chars[i];
              const cw = charWidths[i];
              const baseX = cursorX + cw / 2;
              this.charBaseXs.push(baseX);
              const cg = new Container();
              cg.label = `char-${i}`;
              const offsetText = new Text({
                  text: ch,
                  style: new TextStyle({
                      ...sharedOpts,
                      fill: offsetColor,
                      stroke: { color: offsetColor, width: offsetStrokeWidth, join: "round" },
                  }),
              });
              offsetText.anchor.set(0.5);
              offsetText.position.set(offsetX, offsetY);
              offsetText.skew.x = skewX;
              const outerStrokeText = new Text({
                  text: ch,
                  style: new TextStyle({
                      ...sharedOpts,
                      fill: "transparent",
                      stroke: { color: outerStrokeColor, width: outerStrokeWidth, join: "round" },
                  }),
              });
              outerStrokeText.anchor.set(0.5);
              outerStrokeText.position.set(0, 0);
              outerStrokeText.skew.x = skewX;
              const innerStrokeText = new Text({
                  text: ch,
                  style: new TextStyle({
                      ...sharedOpts,
                      fill: "transparent",
                      stroke: { color: innerStrokeColor, width: innerStrokeWidth, join: "round" },
                  }),
              });
              innerStrokeText.anchor.set(0.5);
              innerStrokeText.position.set(0, 0);
              innerStrokeText.skew.x = skewX;
              const frontText = new Text({
                  text: ch,
                  style: new TextStyle({
                      ...sharedOpts,
                      fill: new FillGradient({
                          type: "linear",
                          start: { x: 0, y: 0 },
                          end: { x: 0, y: 1 },
                          colorStops: [
                              { offset: 0, color: fillTopColor },
                              { offset: 1, color: fillBottomColor },
                          ],
                          textureSpace: "local",
                      }),
                  }),
              });
              frontText.anchor.set(0.5);
              frontText.position.set(0, 0);
              frontText.skew.x = skewX;
              cg.addChild(offsetText, outerStrokeText, innerStrokeText, frontText);
              cg.position.set(baseX, 0);
              this.charGroups.push(cg);
              this.content.addChild(cg);
              cursorX += cw + letterSpacing;
          }
          const halfW = totalW / 2 + Math.max(offsetX, 0);
          const halfH = maxCharH / 2 + Math.max(offsetY, 0);
          const xPad = Math.max(outerStrokeWidth, innerStrokeWidth, offsetStrokeWidth) / 2;
          const yPad = xPad;
          this.boundsMinX = -halfW - xPad;
          this.boundsMaxX = halfW + xPad;
          this.boundsMinY = -halfH - yPad;
          this.boundsMaxY = halfH + yPad;
          const flameWidthRatio = num(params, "flameWidthRatio", DEFAULT_FLAME_WIDTH_RATIO);
          const flameScale = num(params, "flameScale", DEFAULT_FLAME_SCALE);
          const flameOffsetX = num(params, "flameOffsetX", DEFAULT_FLAME_OFFSET_X);
          const flameOffsetY = num(params, "flameOffsetY", DEFAULT_FLAME_OFFSET_Y);
          const flameWidth = fontSize * flameWidthRatio * flameScale;
          const flameScaleByFont = fontSize / BASE_FONT_SIZE;
          const baseFlameX = flameOffsetX * flameScaleByFont;
          const baseFlameY = flameOffsetY * flameScaleByFont;
          if (this.flameSprite) {
              const texW = this.flameSprite.texture.width;
              this.flameBaseScale = texW > 0 ? flameWidth / texW : 1;
              this.flameSprite.scale.set(this.flameBaseScale);
              this.flameBaseX = baseFlameX;
              this.flameBaseY = baseFlameY;
              this.flameSprite.position.set(this.flameBaseX, this.flameBaseY);
          }
      }
      render(input) {
          const renderer = input.renderer;
          if (!renderer || !this.container || !this.content)
              return;
          const { params, timeSec: timeSecRaw } = input;
          const timeSec = timeSecRaw ?? 0;
          const fontSize = readNum(params, "fontSize");
          const sig = this.styleSignature(params);
          if (sig !== this.lastSig) {
              this.lastSig = sig;
              this.rebuildChars(params);
          }
          if (this.lastTimeSec >= 0 && timeSec < this.lastTimeSec) {
              const entranceDur = num(params, "entranceDuration", DEFAULT_ENTRANCE_DURATION);
              if (timeSec < entranceDur) {
                  this.flameHasEntered = false;
              }
              this.lastTimeSec = timeSec;
          }
          else {
              this.lastTimeSec = timeSec;
          }
          const pulseScale = num(params, "pulseScale", DEFAULT_PULSE_SCALE);
          const entranceDuration = num(params, "entranceDuration", DEFAULT_ENTRANCE_DURATION);
          const stampStagger = num(params, "stampStagger", DEFAULT_STAMP_STAGGER);
          const tiltAngle = num(params, "tiltAngle", DEFAULT_TILT_ANGLE);
          const flamePulseScale = num(params, "flamePulseScale", DEFAULT_FLAME_PULSE_SCALE);
          const contentOffsetX = num(params, "contentOffsetX", DEFAULT_CONTENT_OFFSET_X) * fontSize / BASE_FONT_SIZE;
          const contentOffsetY = num(params, "contentOffsetY", DEFAULT_CONTENT_OFFSET_Y) * fontSize / BASE_FONT_SIZE;
          this.content.position.set(INTRINSIC_W / 2 + contentOffsetX, INTRINSIC_H / 2 + contentOffsetY);
          this.content.rotation = tiltAngle * (Math.PI / 180);
          const n = this.charGroups.length;
          const inEntrance = timeSec < entranceDuration;
          let pulse = 0;
          if (timeSec >= entranceDuration && n > 0) {
              const loopTime = timeSec - entranceDuration;
              const cycle = LOOP_BASE - entranceDuration;
              const phase = ((loopTime % cycle) + cycle) % cycle;
              pulse = Math.sin((phase / cycle) * Math.PI);
          }
          if (n > 0 && inEntrance) {
              const staggerSec = (entranceDuration * stampStagger) / Math.max(n - 1, 1);
              const perCharTotal = entranceDuration * 0.7;
              for (let i = 0; i < n; i++) {
                  const cg = this.charGroups[i];
                  if (!cg)
                      continue;
                  const charStart = i * staggerSec;
                  const localT = (timeSec - charStart) / perCharTotal;
                  const { scale, alpha } = charStamp(localT);
                  cg.scale.set(scale);
                  cg.alpha = alpha;
              }
              this.content.scale.set(1);
          }
          else {
              for (const cg of this.charGroups) {
                  cg.scale.set(1);
                  cg.alpha = 1;
              }
              this.content.alpha = 1;
              this.content.scale.set(1 + (pulseScale - 1) * pulse);
          }
          if (this.flameSprite) {
              const bs = this.flameBaseScale;
              this.flameSprite.rotation = 0;
              this.flameSprite.position.set(this.flameBaseX, this.flameBaseY);
              if (!this.flameHasEntered && timeSec < entranceDuration) {
                  this.flameSprite.alpha = 0;
                  this.flameSprite.scale.set(bs);
              }
              else if (!this.flameHasEntered) {
                  const loopT = timeSec - entranceDuration;
                  const fadeInDur = 0.35;
                  const tIn = Math.max(0, Math.min(1, loopT / fadeInDur));
                  const eIn = easeOutCubic(tIn);
                  this.flameSprite.alpha = eIn;
                  this.flameSprite.scale.set((2 - eIn) * bs * (1 + (flamePulseScale - 1) * pulse));
                  if (tIn >= 1)
                      this.flameHasEntered = true;
              }
              else {
                  this.flameSprite.alpha = 1;
                  this.flameSprite.scale.set(bs * (1 + (flamePulseScale - 1) * pulse));
              }
          }
          renderer.render({
              container: this.container,
              transform: input.transform ?? undefined,
              clear: true,
          });
      }
      measureContent = (params) => {
          const sig = this.styleSignature(params);
          if (sig !== this.lastSig) {
              this.lastSig = sig;
              this.rebuildChars(params);
          }
          let flameMinX = 0;
          let flameMaxX = 0;
          let flameMinY = 0;
          let flameMaxY = 0;
          if (this.flameSprite) {
              const fw = this.flameSprite.width;
              const fh = this.flameSprite.height;
              flameMinX = this.flameBaseX - fw / 2;
              flameMaxX = this.flameBaseX + fw / 2;
              flameMinY = this.flameBaseY - fh;
              flameMaxY = this.flameBaseY;
          }
          const minX = Math.min(this.boundsMinX, flameMinX);
          const maxX = Math.max(this.boundsMaxX, flameMaxX);
          const minY = Math.min(this.boundsMinY, flameMinY);
          const maxY = Math.max(this.boundsMaxY, flameMaxY);
          const w = maxX - minX;
          const h = maxY - minY;
          if (w <= 0 || h <= 0)
              return null;
          return {
              x: INTRINSIC_W / 2 + minX,
              y: INTRINSIC_H / 2 + minY,
              width: w,
              height: h,
          };
      };
      dispose() {
          this.disposeChars();
          this.flameSprite = null;
          this.measureText?.destroy();
          this.measureText = null;
          this.content?.destroy({ children: true });
          this.content = null;
          this.container?.destroy({ children: true });
          this.container = null;
          this.lastSig = "";
          this.lastTimeSec = -1;
          this.flameHasEntered = false;
      }
  }
  return makeEffect(BaoKuanReMaiEffect, {
      "width": 1280,
      "height": 720,
      "scale": 0.42,
      "duration": {
          "mode": "triphase",
          "in": 0.6,
          "middle": {
              "mode": "loop",
              "base": 0.6
          },
          "out": 0,
          "defaultDuration": 1.2
      },
      "padding": {
          "x": 24,
          "y": 24
      },
      "visualPadding": {
          "x": 60,
          "y": 60
      },
      "designText": "字字字字",
      "defaults": {
          "text": "到手六大袋",
          "fontFamily": "BridgeHeavy",
          "fontSize": 200,
          "colorScheme": "charming-orange-yellow"
      }
  });
})();

// static-text-9
export const StaticText9 = (() => {
  const INTRINSIC_W = 1280;
  const INTRINSIC_H = 720;
  function str(params, key, fallback) {
      const v = params[key];
      return typeof v === "string" ? v : fallback;
  }
  function num(params, key, fallback) {
      const v = params[key];
      return typeof v === "number" ? v : fallback;
  }
  function hash1(i) {
      const s = Math.sin(i * 12.9898 + 78.233) * 43758.5453;
      return s - Math.floor(s);
  }
  class CharBlock extends Container {
      back = new Graphics();
      front = new Graphics();
      offsetText;
      text;
      constructor() {
          super();
          this.text = new Text({ text: "", style: new TextStyle({}) });
          this.text.anchor.set(0.5);
          this.offsetText = new Text({ text: "", style: new TextStyle({}) });
          this.offsetText.anchor.set(0.5);
          this.addChild(this.back, this.front, this.offsetText, this.text);
      }
  }
  class BlockBackgroundEffect extends EffectBase {
      container = null;
      content = null;
      blocks = [];
      measureText = null;
      lastSig = "";
      async init() {
          this.container = new Container();
          this.content = new Container();
          this.measureText = new Text({ text: "", style: new TextStyle({}) });
          for (let i = 0; i < 12; i++) {
              const b = new CharBlock();
              this.content.addChild(b);
              this.blocks.push(b);
          }
          this.container.addChild(this.content);
      }
      onParamsChange(params) {
          this.applyParams(params);
      }
      applyParams(params) {
          const sig = [
              readStr(params, "text"),
              withFontFallback(readStr(params, "fontFamily")),
              readNum(params, "fontSize"),
              str(params, "frontColor", "#ffdd00"),
              str(params, "backColor", "#2c6ce2"),
              str(params, "textColor", "#000000"),
              num(params, "blockOffset", 11),
              num(params, "blockPadding", 10),
              num(params, "blockJitter", 6),
              num(params, "textOffset", 6),
              str(params, "textOffsetColor", "#f08c00"),
              num(params, "textStrokeWidth", 5),
          ].join("|");
          if (sig === this.lastSig)
              return;
          this.lastSig = sig;
          this.layout(params);
      }
      layout(params) {
          if (!this.content || !this.measureText)
              return;
          const text = readStr(params, "text").replace(/\n/g, "");
          const fontFamily = withFontFallback(readStr(params, "fontFamily"));
          const fontSize = readNum(params, "fontSize");
          const frontColor = str(params, "frontColor", "#ffdd00");
          const backColor = str(params, "backColor", "#2c6ce2");
          const textColor = str(params, "textColor", "#000000");
          const sizeScale = fontSize / 148;
          const blockOffset = num(params, "blockOffset", 11) * sizeScale;
          const blockPadding = num(params, "blockPadding", 10) * sizeScale;
          const blockJitter = num(params, "blockJitter", 6) * sizeScale;
          const textOffset = num(params, "textOffset", 6) * sizeScale;
          const blockRadius = 6 * sizeScale;
          const textOffsetColor = str(params, "textOffsetColor", "#f08c00");
          const textStrokeWidth = fontSize * num(params, "textStrokeWidth", 5) / 220;
          const chars = Array.from(text);
          if (chars.length === 0) {
              for (const b of this.blocks)
                  b.visible = false;
              return;
          }
          const fullStyle = new TextStyle({
              fontFamily,
              fontSize,
              fontWeight: "900",
              fill: textColor,
              letterSpacing: 0,
              align: "left",
          });
          this.measureText.text = text;
          this.measureText.style = fullStyle;
          const charWidths = [];
          for (const ch of chars) {
              const t = new Text({
                  text: ch,
                  style: new TextStyle({
                      fontFamily,
                      fontSize,
                      fontWeight: "900",
                      fill: textColor,
                      letterSpacing: 0,
                      align: "left",
                  }),
              });
              charWidths.push(t.width);
              t.destroy();
          }
          const charHeight = this.measureText.height;
          const lineHeight = charHeight;
          const wordWidth = charWidths.reduce((a, b) => a + b, 0);
          const wordLeft = -wordWidth / 2;
          const wordCenterY = 0;
          while (this.blocks.length < chars.length) {
              const b = new CharBlock();
              this.content.addChild(b);
              this.blocks.push(b);
          }
          let cursor = wordLeft;
          for (let i = 0; i < chars.length; i++) {
              const b = this.blocks[i];
              const w = charWidths[i];
              const centerX = cursor + w / 2;
              cursor += w;
              b.text.text = chars[i];
              b.text.style = new TextStyle({
                  fontFamily,
                  fontSize,
                  fontWeight: "900",
                  fill: textColor,
                  stroke: { color: textColor, width: textStrokeWidth },
                  padding: glyphPaddingFor(fontSize),
              });
              b.offsetText.text = chars[i];
              b.offsetText.style = new TextStyle({
                  fontFamily,
                  fontSize,
                  fontWeight: "900",
                  fill: textOffsetColor,
                  stroke: { color: textOffsetColor, width: textStrokeWidth },
                  padding: glyphPaddingFor(fontSize),
              });
              const visualBounds = b.text.getLocalBounds();
              const visualCenterY = visualBounds.height > 0
                  ? visualBounds.y + visualBounds.height / 2
                  : 0;
              const bw = w + blockPadding * 2;
              const bh = lineHeight + blockPadding * 2;
              const r1 = hash1(i + 1000);
              const r2 = hash1(i + 2000);
              const r3 = hash1(i + 3000);
              const r4 = hash1(i + 4000);
              const rotation = (r1 - 0.5) * 2 * (blockJitter * 0.3) * (Math.PI / 180);
              const jx = (r2 - 0.5) * 2 * blockJitter;
              const jy = (r3 - 0.5) * 2 * blockJitter;
              b.back.clear();
              b.back
                  .roundRect(-bw / 2 + blockOffset, -bh / 2 + blockOffset, bw, bh, blockRadius)
                  .fill({ color: backColor });
              b.front.clear();
              b.front
                  .roundRect(-bw / 2, -bh / 2, bw, bh, blockRadius)
                  .fill({ color: frontColor });
              b.position.set(centerX + jx, wordCenterY + jy);
              b.rotation = rotation;
              b.text.position.set(0, -visualCenterY);
              b.offsetText.position.set(textOffset, textOffset - visualCenterY);
              b.visible = true;
          }
          for (let i = chars.length; i < this.blocks.length; i++) {
              this.blocks[i].visible = false;
          }
      }
      render(input) {
          const renderer = input.renderer;
          if (!renderer || !this.container || !this.content)
              return;
          this.applyParams(input.params);
          this.content.position.set(input.width / 2, input.height / 2);
          renderer.render({
              container: this.container,
              transform: input.transform ?? undefined,
              clear: true,
          });
      }
      dispose() {
          this.container?.destroy({ children: true });
          this.measureText?.destroy();
          this.container = null;
          this.content = null;
          this.blocks = [];
          this.measureText = null;
          this.lastSig = "";
      }
  }
  return makeEffect(BlockBackgroundEffect, {
      "width": 1280,
      "height": 720,
      "scale": 0.35,
      "duration": {
          "mode": "static"
      },
      "padding": {
          "x": 36,
          "y": 36
      },
      "designText": "字字字字",
      "defaults": {
          "text": "到手六大袋",
          "fontFamily": "BridgeHeavy",
          "fontSize": 148
      }
  });
})();

// golden-badge-tag
export const GoldenBadgeTag = (() => {
  const W = 1280;
  const H = 720;
  const IN = 0.55;
  const LOOP = 1.4;
  const OUT = 0.6;
  const FADE_OUT = 0.34;
  const SWEEP_FROM = 0.5;
  const SWEEP_TO = 1.4;
  const FADE_IN = 0.5;
  const BASE = 100;
  const PILL_H = 1.72;
  const PAD_X = 1.05;
  const RADIUS = 0.23;
  const DROP = 0.075;
  const TEXT_STROKE = 0.032;
  const SS = 3;
  const clamp01 = (v) => Math.min(1, Math.max(0, v));
  const easeOutBack = (t) => {
      const c1 = 1.70158;
      const c3 = c1 + 1;
      return 1 + c3 * (t - 1) ** 3 + c1 * (t - 1) ** 2;
  };
  const easeInOut = (t) => (t < 0.5 ? 2 * t * t : 1 - (-2 * t + 2) ** 2 / 2);
  function toRgb(hex) {
      const n = parseInt(hex.replace("#", "").slice(0, 6), 16);
      return [(n >> 16) & 255, (n >> 8) & 255, n & 255];
  }
  function mixColor(a, b, t) {
      const [r1, g1, b1] = toRgb(a);
      const [r2, g2, b2] = toRgb(b);
      const mix = (x, y) => Math.round(x + (y - x) * t);
      return (mix(r1, r2) << 16) | (mix(g1, g2) << 8) | mix(b1, b2);
  }
  let noisePattern = null;
  function getNoisePattern(ctx) {
      if (noisePattern)
          return noisePattern;
      const tile = document.createElement("canvas");
      tile.width = 128;
      tile.height = 128;
      const nctx = tile.getContext("2d");
      if (!nctx)
          return null;
      const img = nctx.createImageData(128, 128);
      let seed = 20261111;
      const rnd = () => {
          seed = (seed * 1103515245 + 12345) & 0x7fffffff;
          return seed / 0x7fffffff;
      };
      for (let i = 0; i < img.data.length; i += 4) {
          const v = Math.round(128 + (rnd() - 0.5) * 170);
          img.data[i] = v;
          img.data[i + 1] = v;
          img.data[i + 2] = v;
          img.data[i + 3] = 255;
      }
      nctx.putImageData(img, 0, 0);
      noisePattern = ctx.createPattern(tile, "repeat");
      return noisePattern;
  }
  function bakeSoftBand() {
      const cv = document.createElement("canvas");
      cv.width = 256;
      cv.height = 8;
      const ctx = cv.getContext("2d");
      if (ctx) {
          const grad = ctx.createLinearGradient(0, 0, 256, 0);
          grad.addColorStop(0, "rgba(255,255,255,0)");
          grad.addColorStop(0.5, "rgba(255,255,255,1)");
          grad.addColorStop(1, "rgba(255,255,255,0)");
          ctx.fillStyle = grad;
          ctx.fillRect(0, 0, 256, 8);
      }
      return Texture.from(cv);
  }
  class GoldenBadgeTag extends EffectBase {
      root = null;
      stage = null;
      pillShadow = new Graphics();
      pill = null;
      pillTex = null;
      textShadow = null;
      text = null;
      shine = null;
      shineMask = new Graphics();
      band = null;
      bandTex = null;
      sig = "";
      travel = { from: 0, to: 0 };
      async init() {
          this.root = new Container();
          this.stage = new Container();
          this.stage.pivot.set(W / 2, H / 2);
          this.stage.position.set(W / 2, H / 2);
          this.root.addChild(this.stage);
          const make = () => {
              const t = new Text({ text: "", style: new TextStyle({}) });
              t.anchor.set(0.5);
              t.position.set(W / 2, H / 2);
              return t;
          };
          this.bandTex = bakeSoftBand();
          this.pill = new Sprite();
          this.pill.anchor.set(0.5);
          this.pill.position.set(W / 2, H / 2);
          this.textShadow = make();
          this.text = make();
          this.band = new Sprite(this.bandTex);
          this.band.anchor.set(0.5);
          this.shine = new Container();
          this.shine.addChild(this.band);
          this.shine.mask = this.shineMask;
          this.stage.addChild(this.pillShadow, this.pill, this.textShadow, this.text, this.shine, this.shineMask);
      }
      layout(text, fontFamily, fontSize, pillColor, textColor) {
          if (!this.text || !this.textShadow || !this.pill)
              return;
          const sig = [text, fontFamily, fontSize, pillColor, textColor].join("|");
          if (sig === this.sig)
              return;
          this.sig = sig;
          const family = `${fontFamily}, system-ui, sans-serif`;
          const padding = Math.ceil(fontSize * 0.25);
          const base = { fontFamily: family, fontSize, fontWeight: "900", padding };
          this.text.text = text;
          this.text.style = new TextStyle({
              ...base,
              fill: textColor,
              stroke: { color: mixColor(pillColor, "#C4520C", 0.6), width: Math.max(1, fontSize * TEXT_STROKE), join: "round" },
          });
          const probe = document.createElement("canvas").getContext("2d");
          if (!probe)
              return;
          probe.font = `900 ${fontSize}px ${family}`;
          probe.textBaseline = "alphabetic";
          const tm = probe.measureText(text || " ");
          const inkAsc = tm.actualBoundingBoxAscent ?? fontSize * 0.72;
          const inkDesc = tm.actualBoundingBoxDescent ?? fontSize * 0.02;
          const emAsc = tm.fontBoundingBoxAscent ?? fontSize * 0.88;
          const emDesc = tm.fontBoundingBoxDescent ?? fontSize * 0.12;
          const inkShift = ((inkAsc - inkDesc) - (emAsc - emDesc)) / 2 + fontSize * 0.015;
          const h = fontSize * PILL_H;
          const w = Math.max(tm.width + fontSize * PAD_X * 2, h * 1.4);
          const x = W / 2 - w / 2;
          const y = H / 2 - h / 2;
          const r = h * RADIUS;
          const drop = fontSize * DROP;
          this.pillShadow
              .clear()
              .roundRect(x, y + drop, w, h, r)
              .fill({ color: mixColor(pillColor, "#3A1400", 0.55), alpha: 0.45 });
          this.pillTex?.destroy(true);
          const cv = document.createElement("canvas");
          cv.width = Math.ceil(w * SS);
          cv.height = Math.ceil(h * SS);
          const ctx = cv.getContext("2d");
          if (ctx) {
              ctx.scale(SS, SS);
              const path = () => {
                  ctx.beginPath();
                  ctx.roundRect(0, 0, w, h, r);
              };
              path();
              const grad = ctx.createLinearGradient(0, 0, 0, h);
              grad.addColorStop(0, `#${mixColor(pillColor, "#FFFFFF", 0.06).toString(16).padStart(6, "0")}`);
              grad.addColorStop(0.3, `#${mixColor(pillColor, "#FFFFFF", 0.34).toString(16).padStart(6, "0")}`);
              grad.addColorStop(0.62, `#${mixColor(pillColor, "#000000", 0.04).toString(16).padStart(6, "0")}`);
              grad.addColorStop(1, `#${mixColor(pillColor, "#7A2600", 0.32).toString(16).padStart(6, "0")}`);
              ctx.fillStyle = grad;
              ctx.fill();
              const gloss = ctx.createLinearGradient(0, 0, 0, h * 0.5);
              gloss.addColorStop(0, "rgba(255,255,255,0.30)");
              gloss.addColorStop(1, "rgba(255,255,255,0)");
              path();
              ctx.fillStyle = gloss;
              ctx.fill();
              const noise = getNoisePattern(ctx);
              if (noise) {
                  path();
                  ctx.globalCompositeOperation = "source-atop";
                  ctx.globalAlpha = 0.05;
                  ctx.fillStyle = noise;
                  ctx.fill();
                  ctx.globalAlpha = 1;
                  ctx.globalCompositeOperation = "source-over";
              }
          }
          this.pillTex = Texture.from(cv);
          this.pill.texture = this.pillTex;
          this.pill.width = w;
          this.pill.height = h;
          this.pill.position.set(W / 2, H / 2);
          this.textShadow.text = text;
          this.textShadow.style = new TextStyle({
              ...base,
              fill: mixColor(pillColor, "#3A1400", 0.5),
              stroke: { color: mixColor(pillColor, "#3A1400", 0.5), width: Math.max(1, fontSize * TEXT_STROKE), join: "round" },
          });
          this.textShadow.position.set(W / 2, H / 2 + inkShift + drop * 0.6);
          this.text.position.set(W / 2, H / 2 + inkShift);
          this.shineMask.clear().roundRect(x, y, w, h, r).fill({ color: 0xffffff });
          const bandW = h * 1.1;
          if (this.band) {
              this.band.width = bandW;
              this.band.height = h * 1.4;
              this.band.alpha = 0.55;
              this.band.rotation = -0.35;
              this.band.y = H / 2;
          }
          this.travel = { from: x - bandW, to: x + w + bandW };
      }
      render(input) {
          const renderer = input.renderer;
          if (!this.root || !this.stage || !renderer)
              return;
          const p = input.params;
          this.layout(readStr(p, "text"), readStr(p, "fontFamily"), readNum(p, "fontSize"), readStr(p, "pillColor"), readStr(p, "textColor"));
          const t = input.timeSec;
          const enter = clamp01(t / IN);
          const leave = clamp01((t - IN - LOOP) / FADE_OUT);
          const pop = 0.2 + 0.8 * easeOutBack(enter);
          this.stage.scale.set(pop * (1 + 0.06 * leave));
          const fadeIn = clamp01(t / FADE_IN);
          const aIn = fadeIn * fadeIn * (3 - 2 * fadeIn);
          const aOut = 1 - leave * leave * (3 - 2 * leave);
          this.stage.alpha = aIn * aOut;
          const phase = t <= IN ? 0 : (t - IN) % LOOP;
          const sweep = clamp01((phase - SWEEP_FROM) / (SWEEP_TO - SWEEP_FROM));
          if (this.shine && this.band) {
              const { from, to } = this.travel;
              this.band.x = from + (to - from) * easeInOut(sweep);
              this.shine.visible = sweep > 0 && sweep < 1;
          }
          renderer.render({
              container: this.root,
              transform: input.transform ?? undefined,
              clear: true,
          });
      }
      dispose() {
          this.pillTex?.destroy(true);
          this.bandTex?.destroy(true);
          this.pillTex = null;
          this.bandTex = null;
          this.root?.destroy({ children: true });
          this.root = null;
          this.stage = null;
          this.pill = null;
          this.text = null;
          this.textShadow = null;
          this.shine = null;
          this.band = null;
          this.sig = "";
      }
  }
  return makeEffect(GoldenBadgeTag, {
      "width": 1280,
      "height": 720,
      "scale": 0.62,
      "duration": {
          "mode": "triphase",
          "in": 0.55,
          "middle": {
              "mode": "loop",
              "base": 1.4
          },
          "out": 0.6,
          "defaultDuration": 3.2
      },
      "padding": {
          "x": 105,
          "y": 23
      },
      "visualPadding": {
          "left": 8,
          "right": 8,
          "top": 6,
          "bottom": 14
      },
      "designText": "11.11 字字字字",
      "defaults": {
          "text": "到手六大袋",
          "fontFamily": "BridgeHeavy",
          "fontSize": 100,
          "pillColor": "#FFAB3C",
          "textColor": "#FFFFFF"
      }
  });
})();

// static-text-26
export const StaticText26 = (() => {
  const INTRINSIC_W = 1280;
  const INTRINSIC_H = 720;
  function str(params, key, fallback) {
      const v = params[key];
      return typeof v === "string" ? v : fallback;
  }
  function num(params, key, fallback) {
      const v = params[key];
      return typeof v === "number" ? v : fallback;
  }
  function hash1(i) {
      const s = Math.sin(i * 12.9898 + 78.233) * 43758.5453;
      return s - Math.floor(s);
  }
  class CharBlock {
      blockContainer = new Container();
      textContainer = new Container();
      back = new Graphics();
      front = new Graphics();
      text;
      bottomText;
      bottomMask;
      constructor() {
          this.bottomMask = new Graphics();
          this.text = new Text({ text: "", style: new TextStyle({}) });
          this.text.anchor.set(0.5);
          this.bottomText = new Text({ text: "", style: new TextStyle({}) });
          this.bottomText.anchor.set(0.5);
          this.blockContainer.addChild(this.bottomMask, this.back, this.front);
          this.textContainer.addChild(this.text, this.bottomText);
          this.bottomText.mask = this.bottomMask;
      }
  }
  class BlockBackgroundEffect extends EffectBase {
      container = null;
      content = null;
      blockLayer = null;
      textLayer = null;
      rowStroke = null;
      blocks = [];
      measureText = null;
      lastSig = "";
      async init() {
          this.container = new Container();
          this.content = new Container();
          this.blockLayer = new Container();
          this.textLayer = new Container();
          this.rowStroke = new Graphics();
          this.measureText = new Text({ text: "", style: new TextStyle({}) });
          this.content.addChild(this.blockLayer, this.rowStroke, this.textLayer);
          for (let i = 0; i < 12; i++) {
              const b = new CharBlock();
              this.blockLayer.addChild(b.blockContainer);
              this.textLayer.addChild(b.textContainer);
              this.blocks.push(b);
          }
          this.container.addChild(this.content);
      }
      onParamsChange(params) {
          this.applyParams(params);
      }
      applyParams(params) {
          const sig = [
              readStr(params, "text"),
              withFontFallback(readStr(params, "fontFamily")),
              readNum(params, "fontSize"),
              str(params, "frontColor", "#2d58cb"),
              str(params, "backColor", "#001ba3"),
              str(params, "textColor", "#ffffff"),
              str(params, "textBottomColor", "#f8f54e"),
              num(params, "bottomFillRatio", 0.333),
              num(params, "bottomFillJitter", 0.15),
              num(params, "blockOffset", 11),
              num(params, "blockPadding", 7),
              num(params, "blockJitter", 0),
              num(params, "textStrokeWidth", 14),
              str(params, "blockStrokeColor", "#369ad4"),
              num(params, "blockStrokeWidth", 4),
          ].join("|");
          if (sig === this.lastSig)
              return;
          this.lastSig = sig;
          this.layout(params);
      }
      layout(params) {
          if (!this.content || !this.measureText)
              return;
          const text = readStr(params, "text").replace(/\n/g, "");
          const fontFamily = withFontFallback(readStr(params, "fontFamily"));
          const fontSize = readNum(params, "fontSize");
          const frontColor = str(params, "frontColor", "#2d58cb");
          const backColor = str(params, "backColor", "#001ba3");
          const textColor = str(params, "textColor", "#ffffff");
          const textBottomColor = str(params, "textBottomColor", "#f8f54e");
          const bottomFillRatio = num(params, "bottomFillRatio", 0.333);
          const bottomFillJitter = num(params, "bottomFillJitter", 0.15);
          const sizeScale = fontSize / 148;
          const blockOffset = num(params, "blockOffset", 11) * sizeScale;
          const blockPadding = num(params, "blockPadding", 7) * sizeScale;
          const blockJitter = num(params, "blockJitter", 0) * sizeScale;
          const textStrokeWidth = fontSize * num(params, "textStrokeWidth", 14) / 220;
          const blockStrokeColor = str(params, "blockStrokeColor", "#369ad4");
          const blockStrokeWidth = fontSize * num(params, "blockStrokeWidth", 4) / 220;
          const chars = Array.from(text);
          if (chars.length === 0) {
              for (const b of this.blocks) {
                  b.blockContainer.visible = false;
                  b.textContainer.visible = false;
              }
              this.rowStroke?.clear();
              return;
          }
          const fullStyle = new TextStyle({
              fontFamily,
              fontSize,
              fontWeight: "900",
              fill: textColor,
              letterSpacing: 0,
              align: "left",
          });
          this.measureText.text = text;
          this.measureText.style = fullStyle;
          const charWidths = [];
          for (const ch of chars) {
              const t = new Text({
                  text: ch,
                  style: new TextStyle({
                      fontFamily,
                      fontSize,
                      fontWeight: "900",
                      fill: textColor,
                      letterSpacing: 0,
                      align: "left",
                  }),
              });
              charWidths.push(t.width);
              t.destroy();
          }
          const charHeight = this.measureText.height;
          const lineHeight = charHeight;
          const wordWidth = charWidths.reduce((a, b) => a + b, 0);
          const wordLeft = -wordWidth / 2;
          const wordCenterY = 0;
          while (this.blocks.length < chars.length) {
              const b = new CharBlock();
              this.blockLayer.addChild(b.blockContainer);
              this.textLayer.addChild(b.textContainer);
              this.blocks.push(b);
          }
          let cursor = wordLeft;
          const firstBlockSlant = 18 * sizeScale;
          const r = 6 * sizeScale;
          const rowBh = lineHeight + blockPadding * 2;
          let firstLeftX = 0;
          let lastRightX = 0;
          for (let i = 0; i < chars.length; i++) {
              const b = this.blocks[i];
              const w = charWidths[i];
              const centerX = cursor + w / 2;
              cursor += w;
              b.text.text = chars[i];
              b.text.style = new TextStyle({
                  fontFamily,
                  fontSize,
                  fontWeight: "900",
                  fill: textColor,
                  stroke: { color: "#000000", width: textStrokeWidth, join: "round", miterLimit: 2 },
                  padding: glyphPaddingFor(fontSize) + Math.ceil(textStrokeWidth / 2),
              });
              b.bottomText.text = chars[i];
              b.bottomText.style = new TextStyle({
                  fontFamily,
                  fontSize,
                  fontWeight: "900",
                  fill: textBottomColor,
                  stroke: { color: "#000000", width: textStrokeWidth, join: "round", miterLimit: 2 },
                  padding: glyphPaddingFor(fontSize) + Math.ceil(textStrokeWidth / 2),
              });
              const bw = w + blockPadding * 2;
              const bh = lineHeight + blockPadding * 2;
              const jL = (hash1(i + 5000) - 0.5) * 2 * bottomFillJitter * lineHeight;
              const jR = (hash1(i + 6000) - 0.5) * 2 * bottomFillJitter * lineHeight;
              const yLeft = lineHeight * (0.5 - bottomFillRatio) + jL;
              const yRight = lineHeight * (0.5 - bottomFillRatio) + jR;
              b.bottomMask.clear();
              b.bottomMask
                  .moveTo(-w / 2, yLeft)
                  .lineTo(w / 2, yRight)
                  .lineTo(w / 2, lineHeight / 2)
                  .lineTo(-w / 2, lineHeight / 2)
                  .closePath()
                  .fill({ color: 0xffffff });
              const r1 = hash1(i + 1000);
              const r2 = hash1(i + 2000);
              const r3 = hash1(i + 3000);
              const rotation = (r1 - 0.5) * 2 * (blockJitter * 0.3) * (Math.PI / 180);
              const jx = (r2 - 0.5) * 2 * blockJitter;
              const jy = (r3 - 0.5) * 2 * blockJitter;
              const isFirstBlock = i === 0;
              if (i === 0)
                  firstLeftX = centerX - bw / 2;
              if (i === chars.length - 1)
                  lastRightX = centerX + bw / 2;
              b.back.clear();
              b.front.clear();
              if (isFirstBlock) {
                  b.back
                      .moveTo(-bw / 2 - firstBlockSlant + blockOffset, -bh / 2 + blockOffset)
                      .lineTo(bw / 2 - r + blockOffset, -bh / 2 + blockOffset)
                      .arcTo(bw / 2 + blockOffset, -bh / 2 + blockOffset, bw / 2 + blockOffset, -bh / 2 + r + blockOffset, r)
                      .lineTo(bw / 2 + blockOffset, bh / 2 - r + blockOffset)
                      .arcTo(bw / 2 + blockOffset, bh / 2 + blockOffset, bw / 2 - r + blockOffset, bh / 2 + blockOffset, r)
                      .lineTo(-bw / 2 + blockOffset, bh / 2 + blockOffset)
                      .closePath()
                      .fill({ color: backColor });
                  b.front
                      .moveTo(-bw / 2 - firstBlockSlant, -bh / 2)
                      .lineTo(bw / 2 - r, -bh / 2)
                      .arcTo(bw / 2, -bh / 2, bw / 2, -bh / 2 + r, r)
                      .lineTo(bw / 2, bh / 2 - r)
                      .arcTo(bw / 2, bh / 2, bw / 2 - r, bh / 2, r)
                      .lineTo(-bw / 2, bh / 2)
                      .closePath()
                      .fill({ color: frontColor });
              }
              else {
                  b.back
                      .roundRect(-bw / 2 + blockOffset, -bh / 2 + blockOffset, bw, bh, r)
                      .fill({ color: backColor });
                  b.front
                      .roundRect(-bw / 2, -bh / 2, bw, bh, r)
                      .fill({ color: frontColor });
              }
              b.blockContainer.position.set(centerX + jx, wordCenterY + jy);
              b.blockContainer.rotation = rotation;
              b.textContainer.position.set(centerX + jx, wordCenterY + jy);
              b.textContainer.rotation = rotation;
              b.blockContainer.visible = true;
              b.textContainer.visible = true;
          }
          for (let i = chars.length; i < this.blocks.length; i++) {
              this.blocks[i].blockContainer.visible = false;
              this.blocks[i].textContainer.visible = false;
          }
          if (this.rowStroke) {
              this.rowStroke.clear();
              const top = -rowBh / 2;
              const bot = rowBh / 2;
              this.rowStroke
                  .moveTo(firstLeftX - firstBlockSlant, top)
                  .lineTo(lastRightX - r, top)
                  .arcTo(lastRightX, top, lastRightX, top + r, r)
                  .lineTo(lastRightX, bot - r)
                  .arcTo(lastRightX, bot, lastRightX - r, bot, r)
                  .lineTo(firstLeftX, bot)
                  .closePath()
                  .stroke({
                  color: blockStrokeColor,
                  width: blockStrokeWidth,
                  join: "round",
              });
          }
      }
      render(input) {
          const renderer = input.renderer;
          if (!renderer || !this.container || !this.content)
              return;
          this.applyParams(input.params);
          this.content.position.set(input.width / 2, input.height / 2);
          renderer.render({
              container: this.container,
              transform: input.transform ?? undefined,
              clear: true,
          });
      }
      dispose() {
          this.container?.destroy({ children: true });
          this.measureText?.destroy();
          this.container = null;
          this.content = null;
          this.blockLayer = null;
          this.textLayer = null;
          this.rowStroke = null;
          this.blocks = [];
          this.measureText = null;
          this.lastSig = "";
      }
  }
  return makeEffect(BlockBackgroundEffect, {
      "width": 1280,
      "height": 720,
      "scale": 0.35,
      "duration": {
          "mode": "static"
      },
      "padding": {
          "x": 32,
          "y": 24
      },
      "visualPadding": {
          "x": 60,
          "y": 60
      },
      "designText": "字字字字",
      "defaults": {
          "text": "到手六大袋",
          "fontFamily": "BridgeHeavy",
          "fontSize": 148
      }
  });
})();

// jiang-jia-la
export const JiangJiaLa = (() => {
  const INTRINSIC_W = 1280;
  const INTRINSIC_H = 720;
  const BASE_FONT_SIZE = 220;
  const DEFAULT_SCHEME = "charm-blue";
  const FALLBACK_SCHEME = {
      label: "魅力蓝",
      mainFill: "#FFFFFF",
      innerStrokeColor: "#0B88E8",
      outerStrokeColor: "#FFB112",
  };
  const COLOR_SCHEMES = {
      [DEFAULT_SCHEME]: FALLBACK_SCHEME,
      "classic-yellow": {
          label: "经典黄",
          mainFill: "#FFFFFF",
          innerStrokeColor: "#910bea",
          outerStrokeColor: "#ffe014",
      },
  };
  function colorSchemeOf(params) {
      const key = readStr(params, "colorScheme");
      return COLOR_SCHEMES[key] ?? FALLBACK_SCHEME;
  }
  const HIDDEN_FONT_WEIGHT = "400";
  const HIDDEN_OUTER_STROKE_WIDTH = 52;
  const HIDDEN_INNER_STROKE_WIDTH = 11.3;
  const HIDDEN_EXCLAIM_SCALE = 1;
  const HIDDEN_EXCLAIM_OFFSET_X = -0.5;
  const HIDDEN_EXCLAIM_OFFSET_Y = -0.55;
  const HIDDEN_STAGGER = 0.25;
  const HIDDEN_FREQUENCY = 8;
  const HIDDEN_AMPLITUDE = 3;
  const SCALE_FROM = 3.0;
  const SCALE_OVERSHOOT = 0.85;
  const PHASE1_RATIO = 0.533;
  const BACK_AMOUNT = 2.5;
  const STAMP_DURATION = 0.6;
  const VIBRATION_WAVES = [
      { freqMul: 1.0, phase: 0.0, weight: 0.8 },
      { freqMul: 1.7, phase: 0.5, weight: 0.5 },
      { freqMul: 2.3, phase: 1.2, weight: 0.3 },
      { freqMul: 3.1, phase: 0.8, weight: 0.15 },
  ];
  const LOOP_START = STAMP_DURATION;
  const SHAKE_PERIOD = 10 / HIDDEN_FREQUENCY;
  const LOOP_END = LOOP_START + 3 * SHAKE_PERIOD;
  const BASE_DURATION = LOOP_END;
  function easeInQuad(t) {
      return t * t;
  }
  function easeOutCubic(t) {
      return 1 - Math.pow(1 - t, 3);
  }
  function backOut(t, amount = BACK_AMOUNT) {
      const r = t - 1;
      return 1 + (amount + 1) * r * r * r + amount * r * r;
  }
  function charStamp(t) {
      const ct = Math.max(0, Math.min(1, t));
      let scale;
      if (ct <= PHASE1_RATIO) {
          const p = ct / PHASE1_RATIO;
          scale = SCALE_FROM + (SCALE_OVERSHOOT - SCALE_FROM) * easeInQuad(p);
      }
      else {
          const p = (ct - PHASE1_RATIO) / (1 - PHASE1_RATIO);
          scale = SCALE_OVERSHOOT + (1 - SCALE_OVERSHOOT) * backOut(p);
      }
      const alpha = easeOutCubic(ct);
      return { scale, alpha };
  }
  class JiangJiaLaEffect extends EffectBase {
      container = null;
      allCharsGroup = null;
      charContainers = [];
      outerStrokeTexts = [];
      innerStrokeTexts = [];
      mainTexts = [];
      exclaimSprite = null;
      measureTextNode = null;
      measureCtx = null;
      lastStyleKey = "";
      async init() {
          this.container = new Container();
          this.allCharsGroup = new Container();
          this.container.addChild(this.allCharsGroup);
          const exTex = getBundledTexture(EXCLAIM_MARKS);
          this.exclaimSprite = new Sprite(exTex);
          this.exclaimSprite.anchor.set(0.5);
          this.exclaimSprite.visible = false;
          this.allCharsGroup.addChild(this.exclaimSprite);
          this.measureTextNode = new Text({ text: "", style: new TextStyle({}) });
          this.measureTextNode.anchor.set(0.5);
      }
      disposeChars() {
          for (const c of this.charContainers)
              c.destroy({ children: true });
          this.charContainers = [];
          this.outerStrokeTexts = [];
          this.innerStrokeTexts = [];
          this.mainTexts = [];
      }
      measureCharWidth(ch, fontFamily, fontSize, fontWeight) {
          if (typeof document === "undefined")
              return fontSize;
          if (!this.measureCtx) {
              const canvas = document.createElement("canvas");
              this.measureCtx = canvas.getContext("2d");
          }
          if (!this.measureCtx)
              return fontSize;
          this.measureCtx.font = `${fontWeight} ${fontSize}px ${fontFamily}`;
          const w = this.measureCtx.measureText(ch).width;
          return w > 0 ? w : fontSize;
      }
      syncStyles(params) {
          if (!this.allCharsGroup || !this.measureTextNode)
              return;
          const text = readStr(params, "text");
          const fontSize = readNum(params, "fontSize");
          const fontFamily = withFontFallback(readStr(params, "fontFamily"));
          const fontWeight = HIDDEN_FONT_WEIGHT;
          const outerStrokeW = (fontSize * HIDDEN_OUTER_STROKE_WIDTH) / BASE_FONT_SIZE;
          const innerStrokeW = (fontSize * HIDDEN_INNER_STROKE_WIDTH) / BASE_FONT_SIZE;
          const schemeKey = readStr(params, "colorScheme");
          const scheme = colorSchemeOf(params);
          const mainFill = scheme.mainFill;
          const innerStrokeColor = scheme.innerStrokeColor;
          const outerStrokeColor = scheme.outerStrokeColor;
          const padding = glyphPaddingFor(fontSize);
          const styleKey = `${text}|${fontFamily}|${fontSize}|${fontWeight}|` +
              `${schemeKey}|${outerStrokeW}|${innerStrokeW}|${padding}|` +
              `${mainFill}|${innerStrokeColor}|${outerStrokeColor}`;
          if (styleKey === this.lastStyleKey)
              return;
          this.lastStyleKey = styleKey;
          this.disposeChars();
          const chars = Array.from(text);
          for (const ch of chars) {
              const cc = new Container();
              const outer = new Text({
                  text: ch,
                  style: new TextStyle({
                      fontFamily,
                      fontSize,
                      fontWeight,
                      stroke: {
                          color: outerStrokeColor,
                          width: outerStrokeW,
                          join: "round",
                      },
                      align: "center",
                      padding,
                  }),
              });
              outer.anchor.set(0.5);
              const inner = new Text({
                  text: ch,
                  style: new TextStyle({
                      fontFamily,
                      fontSize,
                      fontWeight,
                      stroke: {
                          color: innerStrokeColor,
                          width: innerStrokeW,
                          join: "round",
                      },
                      align: "center",
                      padding,
                  }),
              });
              inner.anchor.set(0.5);
              const main = new Text({
                  text: ch,
                  style: new TextStyle({
                      fontFamily,
                      fontSize,
                      fontWeight,
                      fill: mainFill,
                      align: "center",
                      padding,
                  }),
              });
              main.anchor.set(0.5);
              cc.addChild(outer, inner, main);
              this.charContainers.push(cc);
              this.outerStrokeTexts.push(outer);
              this.innerStrokeTexts.push(inner);
              this.mainTexts.push(main);
              this.allCharsGroup.addChild(cc);
          }
          this.measureTextNode.text = text;
          this.measureTextNode.style = new TextStyle({
              fontFamily,
              fontSize,
              fontWeight,
              stroke: { color: innerStrokeColor, width: innerStrokeW, join: "round" },
              align: "center",
              padding,
          });
      }
      render(input) {
          const renderer = input.renderer;
          if (!renderer || !this.container || !this.allCharsGroup)
              return;
          const { params, width, height, timeSec } = input;
          const cx = width / 2;
          const cy = height / 2;
          this.syncStyles(params);
          const fontSize = readNum(params, "fontSize");
          const fontFamilyForMeasure = withFontFallback(readStr(params, "fontFamily"));
          const fontWeight = HIDDEN_FONT_WEIGHT;
          const n = this.mainTexts.length;
          const frequency = HIDDEN_FREQUENCY;
          const amplitude = HIDDEN_AMPLITUDE;
          const amplitudePx = amplitude * (fontSize / BASE_FONT_SIZE);
          const shakeT = timeSec * frequency * Math.PI * 2;
          let shakeX = 0;
          let shakeY = 0;
          for (const wave of VIBRATION_WAVES) {
              shakeX +=
                  Math.sin(shakeT * wave.freqMul + wave.phase) *
                      amplitudePx *
                      wave.weight;
              shakeY +=
                  Math.cos(shakeT * wave.freqMul + wave.phase + 0.3) *
                      amplitudePx *
                      wave.weight *
                      0.9;
          }
          this.allCharsGroup.position.set(shakeX, shakeY);
          const widths = new Array(n);
          for (let i = 0; i < n; i++) {
              const t = this.mainTexts[i];
              if (!t) {
                  widths[i] = fontSize;
                  continue;
              }
              const pw = t.width;
              widths[i] =
                  pw > 0 ? pw : this.measureCharWidth(t.text, fontFamilyForMeasure, fontSize, fontWeight);
          }
          let sumWidth = 0;
          for (const w of widths)
              sumWidth += w;
          const staggerWeight = HIDDEN_STAGGER;
          const perCharSpan = 1 / (1 + (n - 1) * staggerWeight);
          const perCharDur = perCharSpan * STAMP_DURATION;
          let x = cx - sumWidth / 2;
          for (let i = 0; i < n; i++) {
              const w = widths[i] ?? fontSize;
              const center = x + w / 2;
              const cc = this.charContainers[i];
              if (cc) {
                  cc.x = center;
                  cc.y = cy;
                  const charStart = i * staggerWeight * perCharDur;
                  const localT = (timeSec - charStart) / perCharDur;
                  const { scale, alpha } = charStamp(localT);
                  cc.scale.set(scale);
                  cc.alpha = alpha;
              }
              x += w;
          }
          if (this.exclaimSprite && n > 0) {
              const exclaimScale = HIDDEN_EXCLAIM_SCALE;
              const exclaimOffsetX = HIDDEN_EXCLAIM_OFFSET_X;
              const exclaimOffsetY = HIDDEN_EXCLAIM_OFFSET_Y;
              const baseScale = (fontSize * 0.85 * exclaimScale) / 96;
              const leftEdge = cx - sumWidth / 2;
              this.exclaimSprite.position.set(leftEdge + fontSize * exclaimOffsetX, cy + fontSize * exclaimOffsetY);
              const localT0 = timeSec / perCharDur;
              const { scale: stampScale, alpha: stampAlpha } = charStamp(localT0);
              let pulse = 1;
              if (timeSec >= LOOP_START) {
                  const tLoop = timeSec - LOOP_START;
                  pulse = 1 + 0.06 * Math.sin(tLoop * 2 * Math.PI * 1.5);
              }
              this.exclaimSprite.scale.set(baseScale * stampScale * pulse);
              this.exclaimSprite.alpha = stampAlpha;
              this.exclaimSprite.visible = stampAlpha > 0;
              this.exclaimSprite.rotation = -0.10;
          }
          renderer.render({
              container: this.container,
              transform: input.transform ?? undefined,
              clear: true,
          });
      }
      dispose() {
          this.disposeChars();
          this.exclaimSprite?.destroy();
          this.exclaimSprite = null;
          this.container?.destroy({ children: true });
          this.container = null;
          this.allCharsGroup = null;
          this.measureTextNode?.destroy();
          this.measureTextNode = null;
          this.measureCtx = null;
          this.lastStyleKey = "";
      }
  }
  return makeEffect(JiangJiaLaEffect, {
      "width": 1280,
      "height": 720,
      "scale": 0.34,
      "duration": {
          "mode": "triphase",
          "in": 0.6,
          "middle": {
              "mode": "loop",
              "base": 3.7499999999999996
          },
          "out": 0,
          "defaultDuration": 4.35
      },
      "padding": {
          "left": 80,
          "right": 36,
          "top": 24,
          "bottom": 24
      },
      "visualPadding": {
          "x": 200,
          "y": 180
      },
      "designText": "字字字",
      "defaults": {
          "text": "到手六大袋",
          "fontFamily": "BridgeHeavy",
          "fontSize": 220,
          "colorScheme": "charm-blue"
      }
  });
})();

// circle-line
export const CircleLine = (() => {
  const INTRINSIC_W = 1280;
  const INTRINSIC_H = 720;
  const DEFAULT_FONT = 'XiHei';
  const CIRCLE_COLOR = '#E8813E';
  const CIRCLE_RIM = '#C8722A';
  const CHAR_COLOR = '#FFFFFF';
  const clamp01 = (n) => Math.max(0, Math.min(1, n));
  const easeOutBack = (t) => {
      const c1 = 1.70158;
      const c3 = c1 + 1;
      return 1 + c3 * (t - 1) ** 3 + c1 * (t - 1) ** 2;
  };
  function hash1(i) {
      const s = Math.sin(i * 12.9898 + 78.233) * 43758.5453;
      return s - Math.floor(s);
  }
  function wobblyCircle(g, r, seed) {
      const steps = 26;
      for (let i = 0; i <= steps; i += 1) {
          const a = (i / steps) * Math.PI * 2;
          const wob = 1 + (hash1(seed * 17 + Math.floor((i / steps) * 8)) - 0.5) * 0.06;
          const x = Math.cos(a) * r * wob;
          const y = Math.sin(a) * r * wob;
          if (i === 0)
              g.moveTo(x, y);
          else
              g.lineTo(x, y);
      }
      g.closePath();
  }
  function drawStar4(g, r) {
      for (let i = 0; i < 8; i += 1) {
          const a = (i / 8) * Math.PI * 2 - Math.PI / 2;
          const rr = i % 2 === 0 ? r : r * 0.38;
          const x = Math.cos(a) * rr;
          const y = Math.sin(a) * rr;
          if (i === 0)
              g.moveTo(x, y);
          else
              g.lineTo(x, y);
      }
      g.closePath();
  }
  function drawSquiggle(g, len) {
      g.moveTo(-len / 2, 0);
      g.quadraticCurveTo(-len / 6, -len * 0.28, 0, 0);
      g.quadraticCurveTo(len / 6, len * 0.28, len / 2, 0);
  }
  class CircleLineEffect extends EffectBase {
      container = null;
      block = null;
      cells = [];
      baseTilts = [];
      prevT = -1;
      cycles = 0;
      confetti = null;
      lastSig = '';
      async init() {
          this.container = new Container();
          this.block = new Container();
          this.container.addChild(this.block);
      }
      build(text, fontFamily, fontSize) {
          if (!this.block || !this.container)
              return;
          this.block.removeChildren();
          this.confetti?.destroy({ children: true });
          this.confetti = null;
          this.cells = [];
          this.baseTilts = [];
          const chars = Array.from(text.replace(/\n/g, ''));
          if (chars.length === 0)
              return;
          const labels = chars.map((ch) => {
              const label = new Text({
                  text: ch,
                  style: new TextStyle({
                      fontFamily: `${fontFamily}, sans-serif`,
                      fontSize: fontSize * 0.92,
                      fontWeight: '900',
                      fill: CHAR_COLOR,
                      letterSpacing: 0,
                  }),
              });
              label.anchor.set(0.5);
              return label;
          });
          const textW = labels.reduce((sum, l) => sum + l.width, 0);
          const glyphH = labels.reduce((max, l) => Math.max(max, l.height), 1);
          const D = Math.max(textW / (0.95 * chars.length + 0.05), glyphH * 1.06);
          const spacing = D * 0.95;
          const totalW = spacing * (chars.length - 1) + D;
          const startX = (INTRINSIC_W - totalW) / 2 + D / 2;
          const cy = INTRINSIC_H / 2;
          chars.forEach((ch, i) => {
              const cell = new Container();
              const disc = new Graphics();
              disc.beginFill(CIRCLE_COLOR);
              wobblyCircle(disc, D / 2, i + 3);
              disc.endFill();
              disc.beginFill(CIRCLE_RIM, 0.28);
              wobblyCircle(disc, D / 2 * 0.82, i + 40);
              disc.endFill();
              disc.beginFill(CIRCLE_COLOR);
              wobblyCircle(disc, D / 2 * 0.66, i + 77);
              disc.endFill();
              const label = labels[i];
              cell.addChild(disc, label);
              const tilt = (hash1(i * 31 + 7) - 0.5) * 12;
              this.baseTilts.push((tilt * Math.PI) / 180);
              cell.rotation = this.baseTilts[i];
              cell.position.set(startX + i * spacing, cy + (hash1(i * 53 + 11) - 0.5) * fontSize * 0.08);
              this.block?.addChild(cell);
              this.cells.push(cell);
          });
          const confetti = new Container();
          const baseY = cy + D * 0.80;
          const spots = [
              [startX - D * 0.12, cy + D * 0.66, 0],
              [startX + D * 0.10, baseY - D * 0.34, 1],
              [startX + D * 0.42, baseY + D * 0.02, 2],
              [startX + totalW - D * 0.35, cy - D * 0.60, 3],
              [startX + totalW - D * 0.85, cy - D * 0.46, 4],
              [startX + totalW - D * 1.17, cy - D * 0.82, 5],
          ];
          spots.forEach(([x, y, kind]) => {
              const g = new Graphics();
              if (kind === 0 || kind === 3) {
                  g.setStrokeStyle({ width: D * 0.05, color: '#D95B43', cap: 'round', join: 'round' });
                  drawSquiggle(g, D * 0.52);
                  g.stroke();
                  g.rotation = kind === 0 ? -0.32 : 0.32;
              }
              else if (kind === 1 || kind === 4) {
                  g.beginFill('#F6E27A');
                  drawStar4(g, D * 0.085);
                  g.endFill();
              }
              else {
                  g.beginFill('#FAE29B');
                  g.circle(0, 0, D * 0.042);
                  g.endFill();
              }
              g.position.set(x, y);
              confetti.addChild(g);
          });
          this.container.addChild(confetti);
          this.confetti = confetti;
      }
      syncStyles(params) {
          if (!this.block)
              return;
          const text = readStr(params, 'text') || '';
          const fontFamily = readStr(params, 'fontFamily') || DEFAULT_FONT;
          const fontSize = readNum(params, 'fontSize') || 130;
          const sig = [text, fontFamily, fontSize].join('|');
          if (sig === this.lastSig)
              return;
          this.lastSig = sig;
          this.build(text, fontFamily, fontSize);
      }
      render(input) {
          if (!input.renderer || !this.container || !this.block)
              return;
          this.syncStyles(input.params);
          const t0 = input.timeSec ?? 0;
          if (this.prevT >= 0 && t0 < this.prevT - 0.5)
              this.cycles += 1;
          this.prevT = t0;
          const t = t0 + this.cycles * 1.6;
          this.cells.forEach((cell, i) => {
              const start = i * 0.08;
              const pop = clamp01((t - start) / 0.26);
              cell.scale.set(Math.max(0.001, easeOutBack(pop)));
              cell.alpha = clamp01(pop * 2.2);
              const sway = t > 0.5 ? Math.sin(((t - 0.5) / 1.6) * Math.PI * 2 + i * 0.9) * (4 * Math.PI / 180) : 0;
              cell.rotation = (this.baseTilts[i] ?? 0) + sway;
          });
          if (this.confetti)
              this.confetti.alpha = clamp01((t - 0.25) / 0.3);
          input.renderer.render({ container: this.container, transform: input.transform ?? undefined, clear: true });
      }
      dispose() {
          this.container?.destroy({ children: true });
          this.container = null;
          this.block = null;
          this.confetti = null;
          this.cells = [];
          this.lastSig = '';
      }
  }
  return makeEffect(CircleLineEffect, {
      "width": 1280,
      "height": 720,
      "scale": 0.5,
      "duration": {
          "mode": "triphase",
          "in": 0.5,
          "middle": {
              "mode": "loop",
              "base": 1.6
          },
          "out": 0,
          "defaultDuration": 5
      },
      "padding": {
          "left": 40,
          "right": 40,
          "top": 30,
          "bottom": 30
      },
      "visualPadding": {
          "left": 55,
          "right": 95,
          "top": 12,
          "bottom": 18
      },
      "designText": "字字字字字字字",
      "defaults": {
          "text": "到手六大袋",
          "fontFamily": "BridgeHeavy",
          "fontSize": 130
      }
  });
})();

// duo-line
export const DuoLine = (() => {
  const INTRINSIC_W = 1280;
  const INTRINSIC_H = 720;
  const DEFAULT_FONT = 'XiHei';
  const FACE_COLOR = '#FFF6E8';
  const BACK_COLOR = '#B7502A';
  const clamp01 = (n) => Math.max(0, Math.min(1, n));
  const easeOutBack = (t) => {
      const c1 = 1.70158;
      const c3 = c1 + 1;
      return 1 + c3 * (t - 1) ** 3 + c1 * (t - 1) ** 2;
  };
  class DuoLineEffect extends EffectBase {
      container = null;
      block = null;
      backText = null;
      frontText = null;
      lastSig = '';
      async init() {
          this.container = new Container();
          this.block = new Container();
          this.backText = new Text({ text: '', style: new TextStyle({}) });
          this.frontText = new Text({ text: '', style: new TextStyle({}) });
          this.backText.anchor.set(0.5);
          this.frontText.anchor.set(0.5);
          this.backText.position.set(INTRINSIC_W / 2 + 8, INTRINSIC_H / 2 + 12);
          this.frontText.position.set(INTRINSIC_W / 2, INTRINSIC_H / 2);
          this.block.addChild(this.backText, this.frontText);
          this.container.addChild(this.block);
      }
      syncStyles(params) {
          if (!this.backText || !this.frontText)
              return;
          const text = readStr(params, 'text') || '';
          const fontFamily = readStr(params, 'fontFamily') || DEFAULT_FONT;
          const fontSize = readNum(params, 'fontSize') || 150;
          const faceColor = readStr(params, 'faceColor') || FACE_COLOR;
          const backColor = readStr(params, 'backColor') || BACK_COLOR;
          const sig = [text, fontFamily, fontSize, faceColor, backColor].join('|');
          if (sig === this.lastSig)
              return;
          this.lastSig = sig;
          const common = {
              fontFamily: `${fontFamily}, sans-serif`,
              fontSize,
              fontWeight: '900',
              letterSpacing: fontSize * 0.03,
          };
          this.backText.text = text;
          this.backText.style = new TextStyle({ ...common, fill: backColor });
          this.frontText.text = text;
          this.frontText.style = new TextStyle({ ...common, fill: faceColor });
          const dx = fontSize * 0.055;
          const dy = fontSize * 0.085;
          this.backText.position.set(INTRINSIC_W / 2 + dx, INTRINSIC_H / 2 + dy);
          this.frontText.position.set(INTRINSIC_W / 2, INTRINSIC_H / 2);
      }
      render(input) {
          if (!input.renderer || !this.container || !this.block)
              return;
          this.syncStyles(input.params);
          const t = input.timeSec ?? 0;
          const p = clamp01(t / 0.32);
          this.block.scale.set(Math.max(0.001, 0.6 + 0.4 * easeOutBack(p)));
          this.block.alpha = clamp01(p * 2.5);
          input.renderer.render({ container: this.container, transform: input.transform ?? undefined, clear: true });
      }
      dispose() {
          this.container?.destroy({ children: true });
          this.container = null;
          this.block = null;
          this.backText = null;
          this.frontText = null;
          this.lastSig = '';
      }
  }
  return makeEffect(DuoLineEffect, {
      "width": 1280,
      "height": 720,
      "scale": 0.5,
      "duration": {
          "mode": "triphase",
          "in": 0.32,
          "middle": {
              "mode": "loop",
              "base": 1.6
          },
          "out": 0,
          "defaultDuration": 5
      },
      "padding": {
          "left": 28,
          "right": 34,
          "top": 10,
          "bottom": 12
      },
      "visualPadding": {
          "left": 20,
          "right": 20,
          "top": 20,
          "bottom": 20
      },
      "designText": "字字字字字字",
      "defaults": {
          "text": "到手六大袋",
          "fontFamily": "BridgeHeavy",
          "fontSize": 150,
          "faceColor": "#FFF6E8",
          "backColor": "#B7502A"
      }
  });
})();

// block-quote-line
export const BlockQuoteLine = (() => {
  const INTRINSIC_W = 1280;
  const INTRINSIC_H = 720;
  const DEFAULT_FONT = 'XiHei';
  const BLOCK_COLOR = '#F7CD6B';
  const TEXT_COLOR = '#C1582F';
  const MARK_COLOR = '#FAF4EF';
  const clamp01 = (n) => Math.max(0, Math.min(1, n));
  const easeOutBack = (t) => {
      const c1 = 1.70158;
      const c3 = c1 + 1;
      return 1 + c3 * (t - 1) ** 3 + c1 * (t - 1) ** 2;
  };
  const easeOutCubic = (x) => 1 - Math.pow(1 - x, 3);
  class BlockQuoteLineEffect extends EffectBase {
      container = null;
      block = null;
      label = null;
      markL = null;
      markR = null;
      fullText = '';
      prevT = -1;
      anim = 0;
      lastSig = '';
      inner = null;
      maskG = null;
      maskC = null;
      feather = null;
      charRow = null;
      charNodes = [];
      charShadows = [];
      entrance = 0;
      entranceDur = 1.5;
      bw = 0;
      fs = 60;
      async init() {
          this.container = new Container();
          this.block = new Graphics();
          this.label = new Text({ text: '', style: new TextStyle({}) });
          this.label.anchor.set(0, 0.5);
          this.markL = new Graphics();
          this.markR = new Graphics();
          this.inner = new Container();
          this.maskG = new Graphics();
          this.maskC = new Container();
          this.maskC.addChild(this.maskG);
          try {
              const cv = document.createElement('canvas');
              cv.width = 256;
              cv.height = 2;
              const cx = cv.getContext('2d');
              if (cx) {
                  const gr = cx.createLinearGradient(0, 0, 256, 0);
                  gr.addColorStop(0, 'rgba(255,255,255,1)');
                  gr.addColorStop(1, 'rgba(255,255,255,0)');
                  cx.fillStyle = gr;
                  cx.fillRect(0, 0, 256, 2);
                  this.feather = new Sprite(Texture.from(cv));
              }
          }
          catch { }
          if (this.feather)
              this.maskC.addChild(this.feather);
          this.charRow = new Container();
          this.container.addChild(this.maskC, this.inner);
          this.inner.addChild(this.block, this.label, this.charRow, this.markL, this.markR);
          this.inner.mask = this.maskC;
          this.inner.pivot.set(INTRINSIC_W / 2, INTRINSIC_H / 2);
          this.inner.position.set(INTRINSIC_W / 2, INTRINSIC_H / 2);
      }
      syncStyles(params) {
          if (!this.block || !this.label || !this.markL || !this.markR)
              return;
          const text = readStr(params, 'text') || '';
          const fontFamily = readStr(params, 'fontFamily') || DEFAULT_FONT;
          const fontSize = readNum(params, 'fontSize') || 90;
          const blockColor = readStr(params, 'blockColor') || BLOCK_COLOR;
          const textColor = readStr(params, 'textColor') || TEXT_COLOR;
          const mark = readStr(params, 'mark') || 'left';
          const markColor = readStr(params, 'markColor') || MARK_COLOR;
          const blockless = Math.round(readNum(params, 'blockless') || 0);
          const lightColor = readStr(params, 'lightColor') || '#FEEBC4';
          const shadowColor = readStr(params, 'shadowColor') || '#5A3D29';
          const effText = blockless ? lightColor : textColor;
          const entrance = Math.max(0, Math.min(3, Math.round(readNum(params, 'entrance') || 0)));
          const scaleDur = Math.max(0.3, Math.min(3, readNum(params, 'scaleDur') || 1.5));
          const sig = [text, fontFamily, fontSize, blockColor, textColor, mark, markColor, entrance, scaleDur, blockless, lightColor, shadowColor].join('|');
          if (sig === this.lastSig)
              return;
          this.lastSig = sig;
          this.label.text = text;
          this.fullText = text;
          this.label.style = new TextStyle({
              fontFamily: `${fontFamily}, sans-serif`,
              fontSize,
              fontWeight: '900',
              fill: effText,
              letterSpacing: fontSize * 0.04,
          });
          const bw = this.label.width + fontSize * 1.1;
          this.bw = bw;
          this.fs = fontSize;
          this.entrance = entrance;
          this.entranceDur = scaleDur;
          this.label.alpha = 0;
          if (this.charRow) {
              this.charRow.removeChildren().forEach((c) => c.destroy({ children: true }));
              this.charNodes = [];
              this.charShadows = [];
              const inkLeft = INTRINSIC_W / 2 - this.label.width / 2;
              let cursor = inkLeft;
              for (const ch of Array.from(text)) {
                  if (blockless) {
                      const sh = new Text({
                          text: ch,
                          style: new TextStyle({
                              fontFamily: `${fontFamily}, sans-serif`,
                              fontSize,
                              fontWeight: '900',
                              fill: shadowColor,
                              letterSpacing: fontSize * 0.04,
                          }),
                      });
                      sh.anchor.set(0, 0.5);
                      sh.position.set(cursor + fontSize * 0.075, INTRINSIC_H / 2 + fontSize * 0.075);
                      sh.alpha = 0;
                      this.charRow.addChild(sh);
                      this.charShadows.push(sh);
                  }
                  const node = new Text({
                      text: ch,
                      style: new TextStyle({
                          fontFamily: `${fontFamily}, sans-serif`,
                          fontSize,
                          fontWeight: '900',
                          fill: effText,
                          letterSpacing: fontSize * 0.04,
                      }),
                  });
                  node.anchor.set(0, 0.5);
                  node.position.set(cursor, INTRINSIC_H / 2);
                  node.alpha = 0;
                  this.charRow.addChild(node);
                  this.charNodes.push(node);
                  cursor += node.width + fontSize * 0.04;
              }
          }
          const bh = fontSize * 2.0;
          this.block.clear();
          if (!blockless) {
              this.block.rect(-bw / 2, -bh / 2, bw, bh);
              this.block.fill({ color: blockColor });
          }
          this.block.position.set(INTRINSIC_W / 2, INTRINSIC_H / 2);
          this.label.position.set(INTRINSIC_W / 2 - this.label.width / 2, INTRINSIC_H / 2);
          this.markL.clear();
          this.markR.clear();
          const slabW = fontSize * 0.22;
          const slabH = fontSize * 0.58;
          const slabGap = fontSize * 0.10;
          if (mark === 'left' || mark === 'right') {
              const g = mark === 'left' ? this.markL : this.markR;
              const edgeHalf = blockless ? this.label.width / 2 + fontSize * 0.30 : bw / 2 + fontSize * 0.22;
              const pairRight = mark === 'left' ? INTRINSIC_W / 2 - edgeHalf : 0;
              const pairLeft = mark === 'right' ? INTRINSIC_W / 2 + edgeHalf : 0;
              const x0 = mark === 'left' ? pairRight - 2 * slabW - slabGap : pairLeft;
              const markTop = INTRINSIC_H / 2 - fontSize * 0.42;
              for (let k = 0; k < 2; k += 1) {
                  g.rect(x0 + k * (slabW + slabGap), markTop, slabW, slabH);
              }
              g.fill({ color: markColor });
              this.markL.visible = mark === 'left';
              this.markR.visible = mark === 'right';
          }
          else {
              this.markL.visible = false;
              this.markR.visible = false;
          }
      }
      render(input) {
          if (!input.renderer || !this.container)
              return;
          this.syncStyles(input.params);
          const t0 = input.timeSec ?? 0;
          const dt = this.prevT >= 0 ? Math.max(0, Math.min(t0 - this.prevT, 0.2)) : 0;
          this.prevT = t0;
          this.anim += dt;
          const t = this.anim;
          let markT = 0.6;
          if (this.entrance === 0) {
              const e = easeOutCubic(clamp01(t / 0.45));
              const fW = this.feather ? Math.min(this.bw * 0.3, 200) : 0;
              const left0 = INTRINSIC_W / 2 - this.bw / 2 - this.fs * 0.9;
              const edge = left0 + (INTRINSIC_W - left0 + fW) * e;
              if (this.maskG) {
                  this.maskG.clear();
                  this.maskG.rect(left0, 0, Math.max(0, edge - fW - left0), INTRINSIC_H);
                  this.maskG.fill({ color: 0xffffff });
              }
              if (this.feather) {
                  this.feather.position.set(Math.max(left0, edge - fW), 0);
                  this.feather.width = fW;
                  this.feather.height = INTRINSIC_H;
              }
              if (this.inner) {
                  this.inner.position.set(INTRINSIC_W / 2, INTRINSIC_H / 2);
                  this.inner.alpha = 1;
                  this.inner.rotation = 0;
                  this.inner.scale.set(1);
              }
              this.charNodes.forEach((node, i) => {
                  node.alpha = clamp01((t - (0.5 + i * 0.05)) / 0.08);
              });
              markT = 0.5 + this.charNodes.length * 0.05 + 0.06;
          }
          else if (this.entrance === 1) {
              const e = easeOutCubic(clamp01(t / 0.55));
              if (this.maskG) {
                  this.maskG.clear();
                  this.maskG.rect(0, 0, INTRINSIC_W, INTRINSIC_H);
                  this.maskG.fill({ color: 0xffffff });
              }
              if (this.feather)
                  this.feather.width = 0;
              if (this.inner) {
                  this.inner.position.set(INTRINSIC_W / 2, INTRINSIC_H / 2 + 26 * (1 - e));
                  this.inner.alpha = e;
                  this.inner.rotation = 0;
              }
              this.charNodes.forEach((node) => { node.alpha = 1; });
              markT = 0.62;
          }
          else if (this.entrance === 2) {
              const steps = 5;
              const stepDur = 0.1;
              const step = Math.max(1, Math.min(steps, Math.floor(t / stepDur) + 1));
              const cardL = INTRINSIC_W / 2 - this.bw / 2 - this.fs * 0.9;
              const cardW = this.bw + this.fs * 1.8;
              if (this.maskG) {
                  this.maskG.clear();
                  this.maskG.rect(cardL, 0, Math.max(0, cardW * (step / steps)), INTRINSIC_H);
                  this.maskG.fill({ color: 0xffffff });
              }
              if (this.feather)
                  this.feather.width = 0;
              if (this.inner) {
                  const active = step < steps ? 1 : 0;
                  this.inner.position.set(INTRINSIC_W / 2 + (step % 2 === 0 ? 2.5 : -2) * active, INTRINSIC_H / 2 + (step % 2 === 0 ? -2 : 1.5) * active);
                  this.inner.rotation = (step % 2 === 0 ? 0.01 : -0.008) * active;
                  this.inner.alpha = 1;
              }
              this.charNodes.forEach((node) => { node.alpha = 1; });
              markT = 0;
          }
          else {
              const sd = this.entranceDur || 1.5;
              const p = clamp01(t / sd);
              const es = p >= 1 ? 1 : 1 - Math.pow(1 - p, 3);
              if (this.maskG) {
                  this.maskG.clear();
                  this.maskG.rect(0, 0, INTRINSIC_W, INTRINSIC_H);
                  this.maskG.fill({ color: 0xffffff });
              }
              if (this.feather)
                  this.feather.width = 0;
              if (this.inner) {
                  this.inner.scale.set(Math.max(0.001, 0.62 + 0.38 * es));
                  this.inner.alpha = clamp01(t / (sd * 0.35));
                  this.inner.position.set(INTRINSIC_W / 2, INTRINSIC_H / 2);
                  this.inner.rotation = 0;
              }
              this.charNodes.forEach((node) => { node.alpha = 1; });
              markT = 0;
          }
          const ma = clamp01((t - markT) / (this.entrance === 2 ? 0.06 : 0.3));
          this.charShadows.forEach((sh, i) => { sh.alpha = this.charNodes[i] ? this.charNodes[i].alpha : 1; });
          if (this.markL)
              this.markL.alpha = ma;
          if (this.markR)
              this.markR.alpha = ma;
          input.renderer.render({ container: this.container, transform: input.transform ?? undefined, clear: true });
      }
      dispose() {
          this.container?.destroy({ children: true });
          this.container = null;
          this.block = null;
          this.label = null;
          this.inner = null;
          this.maskG = null;
          this.maskC = null;
          this.feather = null;
          this.charRow = null;
          this.charNodes = [];
          this.markL = null;
          this.markR = null;
          this.lastSig = '';
      }
  }
  return makeEffect(BlockQuoteLineEffect, {
      "width": 1280,
      "height": 720,
      "scale": 0.5,
      "duration": {
          "mode": "triphase",
          "in": 0.3,
          "middle": {
              "mode": "loop",
              "base": 1.6
          },
          "out": 0,
          "defaultDuration": 5
      },
      "padding": {
          "left": 130,
          "right": 130,
          "top": 20,
          "bottom": 20
      },
      "visualPadding": {
          "left": 20,
          "right": 20,
          "top": 20,
          "bottom": 20
      },
      "designText": "字字字字字字字",
      "defaults": {
          "text": "到手六大袋",
          "fontFamily": "BridgeHeavy",
          "fontSize": 90,
          "blockColor": "#F7CD6B",
          "blockless": 0,
          "lightColor": "#FEEBC4",
          "shadowColor": "#5A3D29",
          "textColor": "#C1582F",
          "mark": "left",
          "entrance": 0,
          "scaleDur": 1.5,
          "markColor": "#FAF4EF"
      }
  });
})();

// dialog-card
export const DialogCard = (() => {
  const INTRINSIC_W = 1280;
  const INTRINSIC_H = 720;
  const DEFAULT_FONT = 'XiHei';
  const BUBBLE_FILL = '#F7CD6B';
  const BUBBLE_TEXT = '#C1582E';
  const FACE_COLOR = '#FCEDC2';
  const BACK_COLOR = '#CB733E';
  const QUOTE_COLOR = '#DD9A54';
  const clamp01 = (n) => Math.max(0, Math.min(1, n));
  const easeOutBack = (t) => {
      const c1 = 1.70158;
      const c3 = c1 + 1;
      return 1 + c3 * (t - 1) ** 3 + c1 * (t - 1) ** 2;
  };
  function hash1(i) {
      const s = Math.sin(i * 12.9898 + 78.233) * 43758.5453;
      return s - Math.floor(s);
  }
  function wobblyRoundRect(g, w, h, seed) {
      const rx = w / 2;
      const ry = h / 2;
      const steps = 48;
      const exp = 2 / 4.5;
      for (let i = 0; i <= steps; i += 1) {
          const a = (i / steps) * Math.PI * 2;
          const cx = Math.cos(a);
          const cy = Math.sin(a);
          const wob = 1 + (hash1(seed * 23 + Math.floor((i / steps) * 10)) - 0.5) * 0.05;
          const x = Math.sign(cx) * rx * Math.pow(Math.abs(cx), exp) * wob;
          const y = Math.sign(cy) * ry * Math.pow(Math.abs(cy), exp) * (wob * 0.5 + 0.5);
          if (i === 0)
              g.moveTo(x, y);
          else
              g.lineTo(x, y);
      }
      g.closePath();
  }
  class DialogCardEffect extends EffectBase {
      container = null;
      bubble = null;
      bubbleBlob = null;
      bubbleText = null;
      mainRow = null;
      backText = null;
      frontText = null;
      quoteL = null;
      quoteR = null;
      lastSig = '';
      async init() {
          this.container = new Container();
          this.bubble = new Container();
          this.bubbleBlob = new Graphics();
          this.bubbleText = new Text({ text: '', style: new TextStyle({}) });
          this.bubbleText.anchor.set(0.5);
          this.bubble.addChild(this.bubbleBlob, this.bubbleText);
          this.mainRow = new Container();
          this.backText = new Text({ text: '', style: new TextStyle({}) });
          this.frontText = new Text({ text: '', style: new TextStyle({}) });
          this.backText.anchor.set(0.5);
          this.frontText.anchor.set(0.5);
          this.quoteL = new Text({ text: '\u201C', style: new TextStyle({}) });
          this.quoteR = new Text({ text: '\u201D', style: new TextStyle({}) });
          this.quoteL.anchor.set(0.5);
          this.quoteR.anchor.set(0.5);
          this.mainRow.addChild(this.backText, this.frontText, this.quoteL, this.quoteR);
          this.container.addChild(this.mainRow, this.bubble);
      }
      build(text, bubble, fontFamily, fontSize, faceColor, backColor) {
          if (!this.container || !this.mainRow || !this.bubble || !this.bubbleBlob || !this.bubbleText
              || !this.backText || !this.frontText || !this.quoteL || !this.quoteR)
              return;
          const mainCommon = {
              fontFamily: `${fontFamily}, sans-serif`,
              fontSize,
              fontWeight: '900',
              letterSpacing: fontSize * 0.02,
          };
          this.backText.text = text;
          this.backText.style = new TextStyle({ ...mainCommon, fill: backColor });
          this.frontText.text = text;
          this.frontText.style = new TextStyle({ ...mainCommon, fill: faceColor });
          const dx = fontSize * 0.05;
          const dy = fontSize * 0.075;
          this.backText.position.set(dx, dy);
          this.frontText.position.set(0, 0);
          const quoteSize = fontSize * 0.72;
          const quoteStyle = new TextStyle({
              fontFamily: `${fontFamily}, sans-serif`,
              fontSize: quoteSize,
              fontWeight: '900',
              fill: QUOTE_COLOR,
          });
          this.quoteL.style = quoteStyle;
          this.quoteR.style = quoteStyle;
          const mainW = this.frontText.width;
          const mainH = fontSize * 1.18;
          const quoteGap = fontSize * 0.18;
          this.quoteL.position.set(-mainW / 2 - quoteGap - this.quoteL.width / 2, -fontSize * 0.22);
          this.quoteR.position.set(mainW / 2 + quoteGap + this.quoteR.width / 2, -fontSize * 0.22);
          this.mainRow.position.set(INTRINSIC_W / 2, INTRINSIC_H / 2 + mainH * 0.42);
          const bubbleFontSize = Math.max(34, fontSize * 0.44);
          this.bubbleText.text = bubble;
          this.bubbleText.style = new TextStyle({
              fontFamily: `${fontFamily}, sans-serif`,
              fontSize: bubbleFontSize,
              fontWeight: '900',
              fill: BUBBLE_TEXT,
              letterSpacing: bubbleFontSize * 0.04,
          });
          const padX = bubbleFontSize * 0.8;
          const bw = this.bubbleText.width + padX * 2;
          const bh = bubbleFontSize * 1.58;
          this.bubbleBlob.clear();
          this.bubbleBlob.beginFill(BUBBLE_FILL);
          this.bubbleBlob.roundRect(-bw / 2, -bh / 2, bw, bh, bh * 0.32);
          this.bubbleBlob.endFill();
          this.bubbleText.position.set(0, bubbleFontSize * 0.07);
          const mainTop = INTRINSIC_H / 2 + mainH * 0.42 - mainH / 2;
          this.bubble.position.set(INTRINSIC_W / 2 - mainW / 2 + bw * 0.44, mainTop - bh / 2 - fontSize * 0.14);
      }
      syncStyles(params) {
          const text = readStr(params, 'text') || '';
          const bubble = readStr(params, 'bubble') || '';
          const fontFamily = readStr(params, 'fontFamily') || DEFAULT_FONT;
          const fontSize = readNum(params, 'fontSize') || 120;
          const faceColor = readStr(params, 'faceColor') || FACE_COLOR;
          const backColor = readStr(params, 'backColor') || BACK_COLOR;
          const sig = [text, bubble, fontFamily, fontSize, faceColor, backColor].join('|');
          if (sig === this.lastSig)
              return;
          this.lastSig = sig;
          this.build(text, bubble, fontFamily, fontSize, faceColor, backColor);
      }
      render(input) {
          if (!input.renderer || !this.container || !this.mainRow || !this.bubble)
              return;
          this.syncStyles(input.params);
          const t = input.timeSec ?? 0;
          const pm = clamp01((t - 0.20) / 0.28);
          this.mainRow.scale.set(Math.max(0.001, 0.55 + 0.45 * easeOutBack(pm)));
          this.mainRow.alpha = clamp01(pm * 2.2);
          if (this.quoteL && this.quoteR) {
              const pq = clamp01((t - 0.30) / 0.24);
              this.quoteL.alpha = pq;
              this.quoteR.alpha = pq;
          }
          if (t > 0.6) {
              const cyc = (t - 0.6) % 2;
              const b1 = Math.exp(-Math.pow((cyc - 0.4) / 0.15, 2));
              const b2 = Math.exp(-Math.pow((cyc - 0.95) / 0.15, 2));
              this.bubble.rotation = Math.sin(cyc * Math.PI * 6) * (b1 + b2) * (1.4 * Math.PI / 180);
          }
          input.renderer.render({ container: this.container, transform: input.transform ?? undefined, clear: true });
      }
      dispose() {
          this.container?.destroy({ children: true });
          this.container = null;
          this.mainRow = null;
          this.bubble = null;
          this.lastSig = '';
      }
  }
  return makeEffect(DialogCardEffect, {
      "width": 1280,
      "height": 720,
      "scale": 0.5,
      "duration": {
          "mode": "triphase",
          "in": 0.55,
          "middle": {
              "mode": "loop",
              "base": 1.6
          },
          "out": 0,
          "defaultDuration": 5
      },
      "padding": {
          "left": 120,
          "right": 120,
          "top": 170,
          "bottom": 20
      },
      "visualPadding": {
          "left": 12,
          "right": 12,
          "top": 12,
          "bottom": 42
      },
      "designText": "字字字字字字字",
      "defaults": {
          "text": "示例卖点",
          "bubble": "使用体验",
          "fontFamily": "BridgeHeavy",
          "fontSize": 120,
          "faceColor": "#FCEDC2",
          "backColor": "#CB733E"
      }
  });
})();

// interview-tag
export const InterviewTag = (() => {
  const INTRINSIC_W = 1280;
  const INTRINSIC_H = 720;
  const DEFAULT_FONT = 'XiHei';
  const FILL_COLOR = '#FFD75E';
  const TEXT_COLOR = '#E8833A';
  const clamp01 = (n) => Math.max(0, Math.min(1, n));
  const easeOutBack = (t) => {
      const c1 = 1.70158;
      const c3 = c1 + 1;
      return 1 + c3 * (t - 1) ** 3 + c1 * (t - 1) ** 2;
  };
  function hash1(i) {
      const s = Math.sin(i * 12.9898 + 78.233) * 43758.5453;
      return s - Math.floor(s);
  }
  function wobblyRoundRect(g, w, h, seed) {
      const rx = w / 2;
      const ry = h / 2;
      const steps = 48;
      const exp = 2 / 4.5;
      for (let i = 0; i <= steps; i += 1) {
          const a = (i / steps) * Math.PI * 2;
          const cx = Math.cos(a);
          const cy = Math.sin(a);
          const wob = 1 + (hash1(seed * 23 + Math.floor((i / steps) * 10)) - 0.5) * 0.05;
          const x = Math.sign(cx) * rx * Math.pow(Math.abs(cx), exp) * wob;
          const y = Math.sign(cy) * ry * Math.pow(Math.abs(cy), exp) * (wob * 0.5 + 0.5);
          if (i === 0)
              g.moveTo(x, y);
          else
              g.lineTo(x, y);
      }
      g.closePath();
  }
  class InterviewTagEffect extends EffectBase {
      container = null;
      blob = null;
      label = null;
      lastSig = '';
      async init() {
          this.container = new Container();
          this.blob = new Graphics();
          this.label = new Text({ text: '', style: new TextStyle({}) });
          this.label.anchor.set(0.5);
          this.container.addChild(this.blob, this.label);
      }
      syncStyles(params) {
          if (!this.blob || !this.label)
              return;
          const text = readStr(params, 'text') || '';
          const fontFamily = readStr(params, 'fontFamily') || DEFAULT_FONT;
          const fontSize = readNum(params, 'fontSize') || 48;
          const fill = readStr(params, 'fill') || FILL_COLOR;
          const textColor = readStr(params, 'textColor') || TEXT_COLOR;
          const sig = [text, fontFamily, fontSize, fill, textColor].join('|');
          if (sig === this.lastSig)
              return;
          this.lastSig = sig;
          this.label.text = text;
          this.label.style = new TextStyle({
              fontFamily: `${fontFamily}, sans-serif`,
              fontSize,
              fontWeight: '900',
              fill: textColor,
              letterSpacing: fontSize * 0.04,
          });
          const padX = fontSize * 0.55;
          const bw = this.label.width + padX * 2;
          const bh = fontSize * 1.55;
          this.blob.clear();
          this.blob.roundRect(-bw / 2, -bh / 2, bw, bh, bh * 0.34);
          this.blob.fill({ color: fill });
          this.blob.position.set(INTRINSIC_W / 2, INTRINSIC_H / 2 - fontSize * 0.08);
          this.label.position.set(INTRINSIC_W / 2, INTRINSIC_H / 2);
      }
      render(input) {
          if (!input.renderer || !this.container)
              return;
          this.syncStyles(input.params);
          const t = input.timeSec ?? 0;
          const p = clamp01(t / 0.28);
          this.container.scale.set(Math.max(0.001, 0.4 + 0.6 * easeOutBack(p)));
          this.container.alpha = clamp01(p * 2.2);
          if (t > 0.5) {
              const phase = ((t - 0.5) % 1.6) / 1.6;
              this.container.rotation = Math.sin(phase * Math.PI * 2) * (1.2 * Math.PI / 180);
          }
          input.renderer.render({ container: this.container, transform: input.transform ?? undefined, clear: true });
      }
      dispose() {
          this.container?.destroy({ children: true });
          this.container = null;
          this.blob = null;
          this.label = null;
          this.lastSig = '';
      }
  }
  return makeEffect(InterviewTagEffect, {
      "width": 1280,
      "height": 720,
      "scale": 0.5,
      "duration": {
          "mode": "triphase",
          "in": 0.3,
          "middle": {
              "mode": "loop",
              "base": 1.6
          },
          "out": 0,
          "defaultDuration": 5
      },
      "padding": {
          "left": 18,
          "right": 18,
          "top": 0,
          "bottom": 0
      },
      "visualPadding": {
          "left": 40,
          "right": 40,
          "top": 30,
          "bottom": 15
      },
      "designText": "字字字字",
      "defaults": {
          "text": "演示标签",
          "fontFamily": "BridgeHeavy",
          "fontSize": 48,
          "fill": "#FFD75E",
          "textColor": "#E8833A"
      }
  });
})();

// interview-quote
export const InterviewQuote = (() => {
  const INTRINSIC_W = 1280;
  const INTRINSIC_H = 720;
  const DEFAULT_FONT = 'XiHei';
  const FILL_COLOR = '#C1582F';
  const TEXT_COLOR = '#FEFAED';
  const clamp01 = (n) => Math.max(0, Math.min(1, n));
  const easeOutBack = (t) => {
      const c1 = 1.70158;
      const c3 = c1 + 1;
      return 1 + c3 * (t - 1) ** 3 + c1 * (t - 1) ** 2;
  };
  class InterviewQuoteEffect extends EffectBase {
      container = null;
      back = null;
      front = null;
      markL = null;
      markR = null;
      lastSig = '';
      async init() {
          this.container = new Container();
          this.back = new Text({ text: '', style: new TextStyle({}) });
          this.front = new Text({ text: '', style: new TextStyle({}) });
          this.markL = new Graphics();
          this.markR = new Graphics();
          this.back.anchor.set(0.5);
          this.front.anchor.set(0.5);
          this.container.addChild(this.back, this.front, this.markL, this.markR);
      }
      syncStyles(params) {
          if (!this.back || !this.front || !this.markL || !this.markR)
              return;
          const text = readStr(params, 'text') || '';
          const fontFamily = readStr(params, 'fontFamily') || DEFAULT_FONT;
          const fontSize = readNum(params, 'fontSize') || 68;
          const fillColor = readStr(params, 'fillColor') || FILL_COLOR;
          const textColor = readStr(params, 'textColor') || TEXT_COLOR;
          const showMark = (readNum(params, 'quoteMark') || 0) > 0;
          const sig = [text, fontFamily, fontSize, fillColor, textColor, showMark ? 1 : 0].join('|');
          if (sig === this.lastSig)
              return;
          this.lastSig = sig;
          const common = {
              fontFamily: `${fontFamily}, sans-serif`,
              fontSize,
              fontWeight: '900',
              letterSpacing: fontSize * 0.02,
          };
          this.back.text = text;
          this.back.style = new TextStyle({ ...common, fill: fillColor });
          this.front.text = text;
          this.front.style = new TextStyle({ ...common, fill: textColor });
          const off = fontSize * 0.065;
          this.back.position.set(INTRINSIC_W / 2 + off, INTRINSIC_H / 2 + off);
          this.front.position.set(INTRINSIC_W / 2, INTRINSIC_H / 2);
          const tw = this.back.width;
          const pillW = fontSize * 0.16;
          const pillH = fontSize * 0.42;
          const gap = fontSize * 0.10;
          const topY = INTRINSIC_H / 2 - fontSize * 0.40;
          this.markL.clear();
          this.markR.clear();
          if (showMark && text) {
              const lRight = INTRINSIC_W / 2 - tw / 2 - fontSize * 0.22;
              const rLeft = INTRINSIC_W / 2 + tw / 2 + fontSize * 0.22;
              for (let k = 0; k < 2; k += 1) {
                  this.markL.rect(lRight - (k + 1) * pillW - k * gap + off, topY + off, pillW, pillH);
                  this.markR.rect(rLeft + k * (pillW + gap) + off, topY + off, pillW, pillH);
              }
              this.markL.fill({ color: fillColor });
              this.markR.fill({ color: fillColor });
              for (let k = 0; k < 2; k += 1) {
                  this.markL.rect(lRight - (k + 1) * pillW - k * gap, topY, pillW, pillH);
                  this.markR.rect(rLeft + k * (pillW + gap), topY, pillW, pillH);
              }
              this.markL.fill({ color: textColor });
              this.markR.fill({ color: textColor });
              this.markL.visible = true;
              this.markR.visible = true;
          }
          else {
              this.markL.visible = false;
              this.markR.visible = false;
          }
      }
      render(input) {
          if (!input.renderer || !this.container)
              return;
          this.syncStyles(input.params);
          const t = input.timeSec ?? 0;
          const p = clamp01(t / 0.30);
          this.container.scale.set(Math.max(0.001, 0.4 + 0.6 * easeOutBack(p)));
          this.container.alpha = clamp01(p * 2.2);
          if (t > 0.5) {
              const phase = ((t - 0.5) % 1.6) / 1.6;
              this.container.scale.set(1 + Math.sin(phase * Math.PI * 2) * 0.012);
          }
          input.renderer.render({ container: this.container, transform: input.transform ?? undefined, clear: true });
      }
      dispose() {
          this.container?.destroy({ children: true });
          this.container = null;
          this.back = null;
          this.front = null;
          this.markL = null;
          this.markR = null;
          this.lastSig = '';
      }
  }
  return makeEffect(InterviewQuoteEffect, {
      "width": 1280,
      "height": 720,
      "scale": 0.5,
      "duration": {
          "mode": "triphase",
          "in": 0.32,
          "middle": {
              "mode": "loop",
              "base": 1.6
          },
          "out": 0,
          "defaultDuration": 5
      },
      "padding": {
          "left": 92,
          "right": 92,
          "top": 0,
          "bottom": 0
      },
      "visualPadding": {
          "left": 20,
          "right": 20,
          "top": 20,
          "bottom": 20
      },
      "designText": "字字字字字字字",
      "defaults": {
          "text": "到手六大袋",
          "fontFamily": "BridgeHeavy",
          "fontSize": 68,
          "fillColor": "#C1582F",
          "textColor": "#FEFAED",
          "quoteMark": 0
      }
  });
})();

// debut-title
export const DebutTitle = (() => {
  const INTRINSIC_W = 1280;
  const INTRINSIC_H = 720;
  const DEFAULT_FONT = 'XiHei';
  const NAME_FILL = '#FEFAED';
  const SHADOW_COLOR = '#C1582F';
  const CHIP_FILL = '#FFD75E';
  const CHIP_TEXT = '#E8571D';
  const SLASH_COLOR = SHADOW_COLOR;
  const clamp01 = (n) => Math.max(0, Math.min(1, n));
  const easeOutBack = (t) => {
      const c1 = 1.70158;
      const c3 = c1 + 1;
      return 1 + c3 * (t - 1) ** 3 + c1 * (t - 1) ** 2;
  };
  function hash1(i) {
      const s = Math.sin(i * 12.9898 + 78.233) * 43758.5453;
      return s - Math.floor(s);
  }
  function wobblyRoundRect(g, w, h, seed) {
      const rx = w / 2;
      const ry = h / 2;
      const steps = 48;
      const exp = 2 / 4.5;
      for (let i = 0; i <= steps; i += 1) {
          const a = (i / steps) * Math.PI * 2;
          const cx = Math.cos(a);
          const cy = Math.sin(a);
          const wob = 1 + (hash1(seed * 23 + Math.floor((i / steps) * 10)) - 0.5) * 0.05;
          const x = Math.sign(cx) * rx * Math.pow(Math.abs(cx), exp) * wob;
          const y = Math.sign(cy) * ry * Math.pow(Math.abs(cy), exp) * (wob * 0.5 + 0.5);
          if (i === 0)
              g.moveTo(x, y);
          else
              g.lineTo(x, y);
      }
      g.closePath();
  }
  class DebutTitleEffect extends EffectBase {
      container = null;
      chipRow = null;
      chips = [];
      nameBack = null;
      nameFront = null;
      slashL = null;
      slashR = null;
      lastSig = '';
      chipBox = null;
      nameBox = null;
      async init() {
          this.container = new Container();
          this.chipRow = new Container();
          this.nameBack = new Text({ text: '', style: new TextStyle({}) });
          this.nameFront = new Text({ text: '', style: new TextStyle({}) });
          this.nameBack.anchor.set(0.5);
          this.nameFront.anchor.set(0.5);
          this.slashL = this.buildSlash();
          this.slashR = this.buildSlash();
          this.container.addChild(this.chipRow, this.nameBack, this.nameFront, this.slashL, this.slashR);
      }
      buildSlash() {
          const g = new Graphics();
          g.rect(-9, -54, 18, 108);
          g.fill({ color: SLASH_COLOR });
          return g;
      }
      syncStyles(params) {
          if (!this.container || !this.chipRow || !this.nameBack || !this.nameFront || !this.slashL || !this.slashR)
              return;
          const tagsRaw = readStr(params, 'tags') || '';
          const text = readStr(params, 'text') || '';
          const fontFamily = readStr(params, 'fontFamily') || DEFAULT_FONT;
          const fontSize = readNum(params, 'fontSize') || 80;
          const chipFontSize = readNum(params, 'chipFontSize') || 62;
          const fillColor = readStr(params, 'fillColor') || SHADOW_COLOR;
          const textColor = readStr(params, 'textColor') || NAME_FILL;
          const chipFill = readStr(params, 'chipFill') || CHIP_FILL;
          const chipText = readStr(params, 'chipText') || CHIP_TEXT;
          const slashColor = readStr(params, 'slashColor') || SLASH_COLOR;
          const sig = [tagsRaw, text, fontFamily, fontSize, chipFontSize, fillColor, textColor, chipFill, chipText, slashColor].join('|');
          if (sig === this.lastSig)
              return;
          this.lastSig = sig;
          this.chipRow.removeChildren().forEach((c) => c.destroy({ children: true }));
          this.chips = [];
          const tags = tagsRaw.split(/\s+/).filter(Boolean);
          const gap = chipFontSize * 0.55;
          const widths = [];
          for (const tag of tags) {
              const label = new Text({
                  text: tag,
                  style: new TextStyle({
                      fontFamily: `${fontFamily}, sans-serif`,
                      fontSize: chipFontSize,
                      fontWeight: '900',
                      fill: chipText,
                      letterSpacing: chipFontSize * 0.03,
                  }),
              });
              label.anchor.set(0.5);
              const bw = label.width + chipFontSize * 0.95;
              const bh = chipFontSize * 1.55;
              const chip = new Container();
              const blob = new Graphics();
              blob.roundRect(-bw / 2, -bh / 2, bw, bh, bh * 0.16);
              blob.fill({ color: chipFill });
              label.position.set(0, bh * 0.036);
              chip.addChild(blob, label);
              this.chipRow.addChild(chip);
              this.chips.push(chip);
              widths.push(bw);
          }
          const total = widths.reduce((a, b) => a + b, 0) + gap * Math.max(0, this.chips.length - 1);
          let cx = INTRINSIC_W / 2 - total / 2;
          const rowY = INTRINSIC_H / 2 - chipFontSize * 1.48;
          this.chips.forEach((chip, i) => {
              chip.position.set(cx + widths[i] / 2, rowY);
              chip.rotation = (i % 2 === 0 ? -1 : 1) * (0.05 + hash1(i * 7 + 3) * 0.03);
              cx += widths[i] + gap;
          });
          this.chipBox = { x: INTRINSIC_W / 2 - total / 2, y: rowY - chipFontSize * 1.55 / 2,
              width: total, height: chipFontSize * 1.55, fontPx: chipFontSize };
          const common = {
              fontFamily: `${fontFamily}, sans-serif`,
              fontSize,
              fontWeight: '900',
              letterSpacing: fontSize * 0.02,
          };
          this.nameBack.text = text;
          this.nameBack.style = new TextStyle({ ...common, fill: fillColor });
          this.nameFront.text = text;
          this.nameFront.style = new TextStyle({ ...common, fill: textColor });
          const nameY = INTRINSIC_H / 2 + fontSize * 0.82;
          const off = fontSize * 0.065;
          this.nameBack.position.set(INTRINSIC_W / 2 + off, nameY + off);
          this.nameFront.position.set(INTRINSIC_W / 2, nameY);
          const nameHalf = this.nameFront.width / 2;
          const slashGap = fontSize * 0.72;
          this.nameBox = { x: INTRINSIC_W / 2 - nameHalf, y: nameY - fontSize * 0.59,
              width: this.nameFront.width, height: fontSize * 1.18, fontPx: fontSize };
          this.slashL.position.set(INTRINSIC_W / 2 - nameHalf - slashGap, nameY);
          this.slashR.position.set(INTRINSIC_W / 2 + nameHalf + slashGap, nameY);
          this.slashL.rotation = -0.42;
          this.slashR.rotation = 0.42;
          const soff = fontSize * 0.065;
          this.slashL.clear();
          this.slashL.rect(-9 + soff, -54 + soff, 18, 108);
          this.slashL.fill({ color: fillColor });
          this.slashL.rect(-9, -54, 18, 108);
          this.slashL.fill({ color: textColor });
          this.slashR.clear();
          this.slashR.rect(-9 + soff, -54 + soff, 18, 108);
          this.slashR.fill({ color: fillColor });
          this.slashR.rect(-9, -54, 18, 108);
          this.slashR.fill({ color: textColor });
      }
      render(input) {
          if (!input.renderer || !this.container)
              return;
          this.syncStyles(input.params);
          const t = input.timeSec ?? 0;
          this.chips.forEach((chip, i) => {
              const p = clamp01((t - 0.08 - i * 0.09) / 0.26);
              const s = Math.max(0.001, 0.3 + 0.7 * easeOutBack(p));
              chip.scale.set(s);
              chip.alpha = clamp01(p * 2.2);
          });
          const pn = clamp01((t - 0.40) / 0.30);
          const ns = Math.max(0.001, 0.4 + 0.6 * easeOutBack(pn));
          this.nameBack?.scale.set(ns);
          this.nameFront?.scale.set(ns);
          this.nameBack && (this.nameBack.alpha = clamp01(pn * 2.2));
          this.nameFront && (this.nameFront.alpha = clamp01(pn * 2.2));
          const ps = clamp01((t - 0.55) / 0.30);
          const es = easeOutBack(ps);
          const baseL = -0.42;
          const baseR = 0.42;
          this.slashL && this.slashL.scale.set(Math.max(0.001, 0.3 + 0.7 * es));
          this.slashR && this.slashR.scale.set(Math.max(0.001, 0.3 + 0.7 * es));
          this.slashL && (this.slashL.rotation = baseL - (1 - es) * 0.55);
          this.slashR && (this.slashR.rotation = baseR + (1 - es) * 0.55);
          this.slashL && (this.slashL.alpha = clamp01(ps * 2.2));
          this.slashR && (this.slashR.alpha = clamp01(ps * 2.2));
          if (t > 0.9) {
              const phase = ((t - 0.9) % 1.6) / 1.6;
              const beat = 1 + Math.sin(phase * Math.PI * 2) * 0.010;
              this.container.scale.set(beat);
              const wig = Math.sin(phase * Math.PI * 2) * 0.05;
              this.slashL && (this.slashL.rotation = baseL - wig);
              this.slashR && (this.slashR.rotation = baseR + wig);
          }
          input.renderer.render({ container: this.container, transform: input.transform ?? undefined, clear: true });
      }
      dispose() {
          this.container?.destroy({ children: true });
          this.container = null;
          this.chipRow = null;
          this.chips = [];
          this.nameBack = null;
          this.nameFront = null;
          this.slashL = null;
          this.slashR = null;
          this.lastSig = '';
      }
  }
  return makeEffect(DebutTitleEffect, {
      "width": 1280,
      "height": 720,
      "scale": 0.5,
      "duration": {
          "mode": "triphase",
          "in": 0.85,
          "middle": {
              "mode": "loop",
              "base": 1.6
          },
          "out": 0,
          "defaultDuration": 5
      },
      "padding": {
          "left": 150,
          "right": 150,
          "top": 170,
          "bottom": 30
      },
      "visualPadding": {
          "left": 5,
          "right": 5,
          "top": 0,
          "bottom": 60
      },
      "designText": "字字字字字字字",
      "defaults": {
          "tags": "轻巧 耐用 易收纳",
          "text": "演示标题",
          "fontFamily": "BridgeHeavy",
          "fontSize": 80,
          "chipFontSize": 62,
          "fillColor": "#C1582F",
          "textColor": "#FEFAED",
          "chipFill": "#FFD75E",
          "chipText": "#E8571D",
          "slashColor": "#C1582F"
      }
  });
})();
