import React, {useEffect, useLayoutEffect, useRef, useState} from 'react';
import {staticFile, useCurrentFrame, useVideoConfig} from 'vk-fx';
import {autoDetectRenderer, CanvasTextGenerator, Container, FillGradient, Graphics, Matrix, Text, TextStyle, type Renderer} from 'pixi.js';

const IW = 1280;
const IH = 720;

type RenderInput = any;

class EffectBase {
  protected ctx: any;
  constructor(ctx: any) { this.ctx = ctx; }
  async init(): Promise<void> {}
  onParamsChange(_params: any): void {}
  render(_input: any): void {}
  resize(_width: number, _height: number): void {}
  dispose(): void {}
}

const readNum = (params: any, key: string): number => {
  const value = params?.[key];
  if (typeof value === 'number' && Number.isFinite(value)) return value;
  if (typeof value === 'string' && value.trim() !== '' && Number.isFinite(Number(value))) return Number(value);
  return 0;
};
const readStr = (params: any, key: string): string => {
  const value = params?.[key];
  return value == null ? '' : String(value);
};
const readBool = (params: any, key: string): boolean => {
  const value = params?.[key];
  if (typeof value === 'boolean') return value;
  if (typeof value === 'number') return value !== 0;
  if (typeof value === 'string') return !['', '0', 'false', 'no', 'off'].includes(value.toLowerCase());
  return false;
};
const FONT_URL = staticFile('assets/linhai-lishu.ttf');

let fontPromise: Promise<void> | null = null;
function loadFont(): Promise<void> {
  if (fontPromise) return fontPromise;
  fontPromise = (async () => {
    try {
      const face = new FontFace('LinhaiLishu', `url("${FONT_URL}")`);
      await face.load();
      document.fonts.add(face);
      await document.fonts.ready;
    } catch (err) {
      // assets/ 不随仓库分发；字体缺失时退回系统字体，效果仍可预览。
      console.warn('[custom-fx] 字体 assets/linhai-lishu.ttf 未就绪，退回系统字体', err);
    }
  })();
  return fontPromise;
}

let strokePatched = false;
function patchStroke(): void {
  if (strokePatched) return;
  strokePatched = true;
  const gen: any = CanvasTextGenerator;
  const original = gen._drawLetterSpacing;
  gen._drawLetterSpacing = function (text: string, style: any, canvasAndContext: any, x: number, y: number, isStroke = false, wordSpacing = 0) {
    if (!isStroke || !style?._stroke?.width) return original.call(this, text, style, canvasAndContext, x, y, isStroke, wordSpacing);
    const s = style._stroke;
    const ctx = canvasAndContext.context;
    const orig = ctx.strokeText;
    ctx.strokeText = (t: string, px: number, py: number, maxWidth?: number) => {
      ctx.lineWidth = s.width; ctx.lineJoin = s.join; ctx.lineCap = s.cap; ctx.miterLimit = s.miterLimit; ctx.setLineDash([]);
      return orig.call(ctx, t, px, py, maxWidth);
    };
    try { return original.call(this, text, style, canvasAndContext, x, y, isStroke, wordSpacing); }
    finally { ctx.strokeText = orig; }
  };
}

type Measured = (effect: any) => number;

function toEffectTime(t: number, inSec: number, outSec: number, playSec: number): number {
  const k = inSec + outSec > playSec && inSec + outSec > 0 ? playSec / (inSec + outSec) : 1;
  const ic = inSec * k;
  const oc = outSec * k;
  if (t < ic) return t / k;
  const outAt = playSec - oc;
  if (t >= outAt && outSec > 0) return inSec + (t - outAt) / k;
  return inSec;
}

function makeFx(EffectClass: any, measure: Measured, defaults: any, inSec: number, outSec: number) {
  return function Fx({e}: {e: any}) {
    const frame = useCurrentFrame();
    const {fps} = useVideoConfig();
    const holder = useRef<HTMLDivElement | null>(null);
    const inst = useRef<any>(null);
    const [, force] = useState(0);

    useEffect(() => {
      let alive = true;
      (window as any).__vkfxPending = ((window as any).__vkfxPending || 0) + 1;
      (async () => {
        await loadFont();
        patchStroke();
        const renderer = await autoDetectRenderer({preference: 'webgl', width: 1, height: 1, backgroundAlpha: 0, antialias: true});
        renderer.resize(720, 1280, 1);
        const canvas = document.createElement('canvas');
        canvas.width = 720; canvas.height = 1280;
        const ctx = canvas.getContext('2d')!;
        const effect = new EffectClass({} as any);
        await effect.init();
        if (!alive) { effect.dispose(); renderer.destroy(); return; }
        const params = {...defaults, ...e};
        params.__multiline = String(params.text ?? '').includes('\n');
        effect.render({timeSec: 1.0, params, renderer, transform: new Matrix()});
        const contentW = measure(effect) || 0;
        const targetW = Number(e.w ?? defaults.w ?? 0) || contentW;
        // 单行卡与多行下集卡的取景比例不同；按行数校正。
        const widthScale = params.__multiline ? 0.8667 : 1;
        const scale = contentW > 0 ? (targetW * widthScale) / contentW : 1;
        inst.current = {renderer, effect, canvas, ctx, scale};
        holder.current?.appendChild(canvas);
        force((v) => v + 1);
        (window as any).__vkfxPending = Math.max(0, ((window as any).__vkfxPending || 0) - 1);
      })().catch((err) => {
        console.error('[custom-fx]', err);
        (window as any).__vkfxPending = Math.max(0, ((window as any).__vkfxPending || 0) - 1);
      });
      return () => {
        alive = false;
        const r = inst.current; inst.current = null;
        try { r?.effect?.dispose(); } catch {}
        try { r?.renderer?.destroy(); } catch {}
        try { r?.canvas?.remove(); } catch {}
      };
    }, []);

    useLayoutEffect(() => {
      const r = inst.current;
      if (!r) return;
      const params = {...defaults, ...e};
      params.__multiline = String(params.text ?? '').includes('\n');
      const s = r.scale || 1;
      r.effect.render({
        // 预览把时间窗平移到 0：start 为负，负值即当前点相对特效起点的帧；
        // 正式渲染时 Sequence 内 frame 已是局部帧，start>=0，直接取 frame。
        timeSec: toEffectTime(Math.max(0, (e.start < 0 ? -e.start : frame) / fps), inSec, outSec, ((e.end ?? 0) - (e.start ?? 0)) / fps),
        params,
        renderer: r.renderer,
        transform: new Matrix(s, 0, 0, s, Number(params.x ?? 360) - (IW / 2) * s, (Number(params.y ?? 210) + Number(params.dy ?? 0) + (params.__multiline ? 4 : 0)) - (IH / 2) * s),
      });
      r.ctx.clearRect(0, 0, 720, 1280);
      r.ctx.drawImage(r.renderer.canvas, 0, 0, 720, 1280);
    }, [frame, e, inst.current]);

    return <div ref={holder} style={{position: 'absolute', left: 0, top: 0, width: 720, height: 1280, pointerEvents: 'none'}} />;
  };
}

// ── gufeng-title ──────────────────────────────────────────────
const { GufengTitleEffect, measure: measureGufeng } = (() => {
// gufeng-title —— 雅致双行标题（照参考录屏：奶油白首行 + 铜金次行，两侧细线云纹，逐字横向展开）
//
// 静态外观（自下而上）：
//   1. 装饰线：首行左侧一条带小结云的细横线；次行右下一条圆角双细线（像包住字的直角框）
//   2. 首行字：奶油白竖向渐变，极细深墨绿描边 + 柔和投影，字面有轻微立体感
//   3. 次行字：铜金渐变（顶部提亮、底部压深），细赭红描边 + 柔和投影
// 动效（逐字横向展开，triphase）：
//   入场 1.2s：每个字从「一条竖线」横向展开到正常宽度（scaleX 0.08→1，末端微过冲）并淡入，
//   首行先起、次行随后；装饰线比字稍晚一点浮现
//   中段静止；出场 0.4s 整组淡出 + 轻微上浮

const IW = 1280;
const IH = 720;
const IN_SEC = 1.2;
const OUT_SEC = 0.4;

const FONT = {
  kind: "font" as const,
  family: "LinhaiLishu",
  label: "临海隶书",
};

const clamp01 = (v: number) => (v < 0 ? 0 : v > 1 ? 1 : v);
const easeOutCubic = (t: number) => 1 - Math.pow(1 - t, 3);
/** 横向展开用：到尾端轻微过冲再收住 */
const easeOutBackSoft = (t: number) => {
  const c1 = 1.1;
  const c3 = c1 + 1;
  return 1 + c3 * Math.pow(t - 1, 3) + c1 * Math.pow(t - 1, 2);
};

type Glyph = { node: Container; x: number; y: number; delay: number };

class GufengTitleEffect extends EffectBase {
  private root: Container | null = null;
  private inner: Container | null = null;
  private deco: Graphics | null = null;
  private line1Box: Container | null = null;
  private line2Box: Container | null = null;
  private glyphs: Glyph[] = [];
  private decoBox = { x0: 0, x1: 0, y0: 0, y1: 0 };
  private builtKey = "";

  async init() {
    this.root = new Container();
    this.inner = new Container();
    this.inner.position.set(IW / 2, IH / 2);
    this.root.addChild(this.inner);
    this.deco = new Graphics();
    this.line1Box = new Container();
    this.line2Box = new Container();
    this.inner.addChild(this.deco, this.line1Box, this.line2Box);
  }

  private styles(fs: number) {
    const family = `${FONT.family}, system-ui, sans-serif`;
    const base = {
      fontFamily: family,
      fontSize: fs,
      fontWeight: "900" as const,
      align: "center" as const,
      padding: Math.ceil(fs * 0.3),
    };
    // 奶油白：整体调浅，靠渐变保留顶部高光层次
    const cream = new FillGradient({
      type: "linear",
      start: { x: 0, y: 0 },
      end: { x: 0, y: 1 },
      colorStops: [
        { offset: 0.0, color: "#FFFFFF" },
        { offset: 0.4, color: "#FDFAF0" },
        { offset: 0.78, color: "#F6EFDA" },
        { offset: 1.0, color: "#EEE4C8" },
      ],
      textureSpace: "local",
    });
    const head = new TextStyle({
      ...base,
      fill: cream,
      stroke: { color: "#4A3B29", width: fs * 0.02, join: "round" },
    });
    // 实色投影层：同色系偏重的棕，硬边不虚
    const headShadow = new TextStyle({
      ...base,
      fill: "#5A4330",
      stroke: { color: "#5A4330", width: fs * 0.024, join: "round" },
    });
    // 铜金：同样调浅，顶部更亮，底部只到浅赭
    const copper = new FillGradient({
      type: "linear",
      start: { x: 0, y: 0 },
      end: { x: 0, y: 1 },
      colorStops: [
        { offset: 0.0, color: "#FFF1DA" },
        { offset: 0.28, color: "#FBD4AD" },
        { offset: 0.6, color: "#EFAF88" },
        { offset: 1.0, color: "#DA8D64" },
      ],
      textureSpace: "local",
    });
    const tail = new TextStyle({
      ...base,
      fill: copper,
      stroke: { color: "#8A4023", width: fs * 0.02, join: "round" },
    });
    const tailShadow = new TextStyle({
      ...base,
      fill: "#7A2E1E",
      stroke: { color: "#7A2E1E", width: fs * 0.024, join: "round" },
    });
    return { head, tail, headShadow, tailShadow };
  }

  /** 逐字排版（每字一个 Text，方便单独做横向展开） */
  private build(params: Record<string, unknown>) {
    if (!this.line1Box || !this.line2Box || !this.deco) return;
    const fs = readNum(params, "fontSize");
    const gap = readNum(params, "lineGap");
    const t1 = readStr(params, "text");
    const t2 = readStr(params, "text2");
    const key = `${t1}|${t2}|${fs}|${gap}`;
    if (key === this.builtKey) return;
    this.builtKey = key;

    for (const g of this.glyphs) g.node.destroy();
    this.glyphs = [];
    this.line1Box.removeChildren();
    this.line2Box.removeChildren();

    const family = `${FONT.family}, system-ui, sans-serif`;
    const { head, tail, headShadow, tailShadow } = this.styles(fs);
    const tracking = fs * 0.055;

    const layout = (
      text: string,
      box: Container,
      y: number,
      style: TextStyle,
      delay0: number,
      stagger: number,
      shadowStyle: TextStyle,
    ) => {
      const chars = Array.from(text);
      const widths = chars.map((ch) => {
        const probe = new Text({ text: ch, style: new TextStyle({ fontFamily: family, fontSize: fs, fontWeight: "900" }) });
        const w = probe.width;
        probe.destroy();
        return w;
      });
      const total = widths.reduce((a, b) => a + b, 0) + tracking * Math.max(0, chars.length - 1);
      let cursor = -total / 2;
      chars.forEach((ch, i) => {
        const w = widths[i];
        const cx = cursor + w / 2;
        cursor += w + tracking;
        const wrap = new Container();
        const shadow = new Text({ text: ch, style: shadowStyle });
        shadow.anchor.set(0.5);
        shadow.position.set(fs * 0.055, fs * 0.075);
        const node = new Text({ text: ch, style });
        node.anchor.set(0.5);
        wrap.addChild(shadow, node);
        wrap.position.set(cx, y);
        box.addChild(wrap);
        this.glyphs.push({ node: wrap, x: cx, y, delay: delay0 + i * stagger });
      });
      return total;
    };

    const lineBox = fs * 1.05;
    const offset = (lineBox + gap) / 2;
    // 次行整体略往右带一点，呼应参考里两行错开的排布
    const shift2 = fs * 0.28;
    this.line1Box.position.set(-fs * 0.2, 0);
    this.line2Box.position.set(shift2, 0);
    const w1 = layout(t1, this.line1Box, -offset, head, 0.0, 0.062, headShadow);
    const w2 = layout(t2, this.line2Box, offset, tail, 0.3, 0.055, tailShadow);

    // 装饰：首行左侧细横线 + 小结云；次行右下圆角双细线
    const g = this.deco;
    const lw = Math.max(1.6, fs * 0.022);
    const lineColor = 0x9C8768;
    const y1 = -offset + fs * 0.06;
    const x0 = this.line1Box.position.x - w1 / 2 + fs * 0.02;
    g.clear();
    // 一道细线，端头圆角
    g.moveTo(x0 - fs * 1.5, y1).lineTo(x0 - fs * 0.16, y1).stroke({ width: lw, color: lineColor, alpha: 0.9, cap: "round" });
    // 端头小云卷：两段弧
    g.moveTo(x0 - fs * 1.62, y1 + fs * 0.02)
      .bezierCurveTo(x0 - fs * 1.78, y1 - fs * 0.1, x0 - fs * 1.5, y1 - fs * 0.16, x0 - fs * 1.42, y1 - fs * 0.04)
      .stroke({ width: lw, color: lineColor, alpha: 0.85, cap: "round" });
    g.moveTo(x0 - fs * 1.36, y1 + fs * 0.05)
      .bezierCurveTo(x0 - fs * 1.5, y1 + fs * 0.16, x0 - fs * 1.7, y1 + fs * 0.1, x0 - fs * 1.72, y1 + fs * 0.0)
      .stroke({ width: lw * 0.9, color: lineColor, alpha: 0.7, cap: "round" });

    const x1 = this.line2Box.position.x + w2 / 2 - fs * 0.04;
    const y2 = offset + fs * 0.42;
    const y3 = offset + fs * 0.02;
    // 外侧：从字右侧绕下来，带圆角
    g.moveTo(x1 + fs * 0.95, y3 - fs * 0.28)
      .lineTo(x1 + fs * 0.95, y2 - fs * 0.12)
      .quadraticCurveTo(x1 + fs * 0.95, y2, x1 + fs * 0.78, y2)
      .lineTo(x1 - fs * 0.6, y2)
      .stroke({ width: lw, color: lineColor, alpha: 0.9, cap: "round", join: "round" });
    // 内侧平行细线，短一截
    g.moveTo(x1 + fs * 0.6, y3 - fs * 0.1)
      .lineTo(x1 + fs * 0.6, y2 + fs * 0.14)
      .quadraticCurveTo(x1 + fs * 0.6, y2 + fs * 0.22, x1 + fs * 0.5, y2 + fs * 0.22)
      .lineTo(x1 - fs * 0.4, y2 + fs * 0.22)
      .stroke({ width: lw * 0.85, color: lineColor, alpha: 0.65, cap: "round", join: "round" });

    this.decoBox = { x0: x0 - fs * 1.8, x1: x1 + fs, y0: y1 - fs * 0.2, y1: y2 + fs * 0.3 };
  }

  render(input: RenderInput) {
    const r = input.renderer as Renderer | undefined;
    if (!r || !this.root || !this.inner || !this.deco) return;
    const p = input.params as Record<string, unknown>;
    const fs = readNum(p, "fontSize");
    this.build(p);

    const t = input.timeSec;
    const outP = clamp01((t - IN_SEC) / OUT_SEC);
    this.inner.alpha = 1 - outP;
    this.inner.position.set(IW / 2, IH / 2 - fs * 0.1 * outP);

    // 装饰线：比首行字晚一点点浮现
    const dk = easeOutCubic(clamp01((t - 0.35) / 0.5));
    this.deco.alpha = dk * 0.95;
    this.deco.scale.set(0.94 + 0.06 * dk, 1);

    // 逐字横向展开：从一条竖线拉到正常宽度，尾端微过冲
    for (const g of this.glyphs) {
      const k = clamp01((t - g.delay) / 0.22);
      const e = easeOutBackSoft(k);
      g.node.scale.set(Math.max(0.02, e), 1);
      g.node.alpha = clamp01(k * 2.2);
    }

    r.render({ container: this.root, transform: input.transform as Matrix, clear: true });
  }

  dispose() {
    this.root?.destroy({ children: true });
    this.root = null;
    this.inner = null;
    this.deco = null;
    this.line1Box = null;
    this.line2Box = null;
    this.glyphs = [];
    this.builtKey = "";
  }
}

function measureContent(effect: any) {
  const b = effect?.line1Box?.getBounds?.();
  return b && b.width > 0 ? b.width + 80 : 0;
}

return { GufengTitleEffect, measure: measureContent };
})();

// ── metal-name ──────────────────────────────────────────────
const { MetalNameEffect, measure: measureMetal } = (() => {
// metal-name —— 雅致单行品名（照参考录屏：奶油白 / 铜金两色，细描边 + 柔和投影，逐字横向展开）
//
// 静态外观（自下而上）：
//   1. 左侧装饰：一条细横线 + 端点小云卷（和标题同款，浅暖灰）
//   2. 品名字：奶油白（默认）或铜金（warm 打开）竖向渐变，极细深色描边 + 柔和投影
// 动效（逐字横向展开，triphase）：
//   入场 0.8s：每个字从「一条竖线」横向展开到正常宽度（scaleX 0.08→1，末端微过冲）并淡入，
//   字间错开 0.055s；装饰线比字稍晚浮现
//   中段静止；出场 0.3s 淡出 + 轻微放大

const IW = 1280;
const IH = 720;
const IN_SEC = 0.8;
const OUT_SEC = 0.3;

const FONT = {
  kind: "font" as const,
  family: "LinhaiLishu",
  label: "临海隶书",
};

const clamp01 = (v: number) => (v < 0 ? 0 : v > 1 ? 1 : v);
const easeOutCubic = (t: number) => 1 - Math.pow(1 - t, 3);
const easeOutBackSoft = (t: number) => {
  const c1 = 1.1;
  const c3 = c1 + 1;
  return 1 + c3 * Math.pow(t - 1, 3) + c1 * Math.pow(t - 1, 2);
};

type Glyph = { node: Container; x: number; y: number; delay: number };

class MetalNameEffect extends EffectBase {
  private root: Container | null = null;
  private inner: Container | null = null;
  private deco: Graphics | null = null;
  private box: Container | null = null;
  private glyphs: Glyph[] = [];
  private builtKey = "";

  async init() {
    this.root = new Container();
    this.inner = new Container();
    this.inner.position.set(IW / 2, IH / 2);
    this.root.addChild(this.inner);
    this.deco = new Graphics();
    this.box = new Container();
    this.inner.addChild(this.deco, this.box);
  }

  private build(params: Record<string, unknown>) {
    if (!this.box || !this.deco) return;
    const fs = readNum(params, "fontSize");
    const text = readStr(params, "text");
    const warm = readBool(params, "warm");
    const key = `${text}|${fs}|${warm}`;
    if (key === this.builtKey) return;
    this.builtKey = key;

    for (const g of this.glyphs) g.node.destroy();
    this.glyphs = [];
    this.box.removeChildren();

    const family = `${FONT.family}, system-ui, sans-serif`;
    const base = {
      fontFamily: family,
      fontSize: fs,
      fontWeight: "900" as const,
      align: "center" as const,
      padding: Math.ceil(fs * 0.3),
    };
    const creamFill = new FillGradient({
      type: "linear",
      start: { x: 0, y: 0 },
      end: { x: 0, y: 1 },
      colorStops: [
        { offset: 0.0, color: "#FFFFFF" },
        { offset: 0.4, color: "#FDFAF0" },
        { offset: 0.78, color: "#F6EFDA" },
        { offset: 1.0, color: "#EEE4C8" },
      ],
      textureSpace: "local",
    });
    const copperFill = new FillGradient({
      type: "linear",
      start: { x: 0, y: 0 },
      end: { x: 0, y: 1 },
      colorStops: [
        { offset: 0.0, color: "#FFF1DA" },
        { offset: 0.28, color: "#FBD4AD" },
        { offset: 0.6, color: "#EFAF88" },
        { offset: 1.0, color: "#DA8D64" },
      ],
      textureSpace: "local",
    });
    const style = new TextStyle({
      ...base,
      fill: warm ? copperFill : creamFill,
      stroke: { color: warm ? "#8A4023" : "#4A3B29", width: fs * 0.02, join: "round" },
    });
    // 实色投影层：同色系偏重的棕 / 棕红，硬边
    const shadowStyle = new TextStyle({
      ...base,
      fill: warm ? "#7A2E1E" : "#5A4330",
      stroke: { color: warm ? "#7A2E1E" : "#5A4330", width: fs * 0.024, join: "round" },
    });

    const chars = Array.from(text);
    const tracking = fs * 0.055;
    const widths = chars.map((ch) => {
      const probe = new Text({ text: ch, style: new TextStyle({ fontFamily: family, fontSize: fs, fontWeight: "900" }) });
      const w = probe.width;
      probe.destroy();
      return w;
    });
    const total = widths.reduce((a, b) => a + b, 0) + tracking * Math.max(0, chars.length - 1);

    let cursor = -total / 2;
    chars.forEach((ch, i) => {
      const w = widths[i];
      const cx = cursor + w / 2;
      cursor += w + tracking;
      const wrap = new Container();
      const shadow = new Text({ text: ch, style: shadowStyle });
      shadow.anchor.set(0.5);
      shadow.position.set(fs * 0.055, fs * 0.075);
      const node = new Text({ text: ch, style });
      node.anchor.set(0.5);
      wrap.addChild(shadow, node);
      wrap.position.set(cx, 0);
      this.box.addChild(wrap);
      this.glyphs.push({ node: wrap, x: cx, y: 0, delay: i * 0.055 });
    });

    // 左侧细线 + 小云卷
    const g = this.deco;
    const lw = Math.max(1.6, fs * 0.022);
    const lineColor = 0x9C8768;
    const y = fs * 0.04;
    const x0 = -total / 2 + fs * 0.02;
    g.clear();
    g.moveTo(x0 - fs * 1.35, y).lineTo(x0 - fs * 0.16, y).stroke({ width: lw, color: lineColor, alpha: 0.9, cap: "round" });
    g.moveTo(x0 - fs * 1.46, y + fs * 0.02)
      .bezierCurveTo(x0 - fs * 1.62, y - fs * 0.1, x0 - fs * 1.34, y - fs * 0.16, x0 - fs * 1.26, y - fs * 0.04)
      .stroke({ width: lw, color: lineColor, alpha: 0.85, cap: "round" });
    g.moveTo(x0 - fs * 1.2, y + fs * 0.05)
      .bezierCurveTo(x0 - fs * 1.34, y + fs * 0.16, x0 - fs * 1.54, y + fs * 0.1, x0 - fs * 1.56, y + fs * 0)
      .stroke({ width: lw * 0.9, color: lineColor, alpha: 0.7, cap: "round" });
  }

  render(input: RenderInput) {
    const r = input.renderer as Renderer | undefined;
    if (!r || !this.root || !this.inner || !this.deco) return;
    const p = input.params as Record<string, unknown>;
    this.build(p);

    const t = input.timeSec;
    const outP = clamp01((t - IN_SEC) / OUT_SEC);
    this.inner.alpha = 1 - outP;
    this.inner.scale.set(1 + 0.03 * outP);

    // 装饰线稍晚浮现，和字一起收尾
    const dk = easeOutCubic(clamp01((t - 0.28) / 0.45));
    this.deco.alpha = dk * 0.95;
    this.deco.scale.set(0.94 + 0.06 * dk, 1);

    // 逐字横向展开
    for (const g of this.glyphs) {
      const k = clamp01((t - g.delay) / 0.22);
      const e = easeOutBackSoft(k);
      g.node.scale.set(Math.max(0.02, e), 1);
      g.node.alpha = clamp01(k * 2.2);
    }

    r.render({ container: this.root, transform: input.transform as Matrix, clear: true });
  }

  dispose() {
    this.root?.destroy({ children: true });
    this.root = null;
    this.inner = null;
    this.deco = null;
    this.box = null;
    this.glyphs = [];
    this.builtKey = "";
  }
}

function measureContent(effect: any) {
  const b = effect?.box?.getBounds?.();
  return b && b.width > 0 ? b.width + 72 : 0;
}

return { MetalNameEffect, measure: measureContent };
})();

// ── block-sellpoint ──────────────────────────────────────────────
const { BlockSellpointEffect, measure: measureBlock } = (() => {
// block-sellpoint —— 卖点字块（照参考图：每个字一块错位底纹方块 + 描金边 + 浮云装饰，逐字弹出）
//
// 静态外观（每个字一组）：
//   1. 朱红错位块：比主块大一圈、右下偏移、微微反向倾斜（贴纸厚度感）
//   2. 主块：米黄竖向渐变方块 + 斜向底纹短线（自绘，无贴图）+ 描金边
//   3. 字：临海隶书，墨色字面 + 细金描边 + 极淡投影
// 组外装饰：两朵描金祥云（左上、右下），入场后浮现并轻微呼吸
// 动效：0.16s 一字，逐字从 60% 缩放、-9° 旋正、过冲回弹到位；四字出完 0.5s 后浮云淡入

const IW = 1280;
const IH = 720;
const IN_SEC = 1.2;
const OUT_SEC = 0.3;
const STAGGER = 0.16;
const CHAR_IN = 0.42;

const FONT = {
  kind: "font" as const,
  family: "LinhaiLishu",
  label: "临海隶书",
};

const clamp01 = (v: number) => (v < 0 ? 0 : v > 1 ? 1 : v);
const easeOutCubic = (t: number) => 1 - Math.pow(1 - t, 3);
const easeOutBack = (t: number) => {
  const c1 = 1.9;
  const c3 = c1 + 1;
  return 1 + c3 * Math.pow(t - 1, 3) + c1 * Math.pow(t - 1, 2);
};
const hash1 = (i: number) => {
  const s = Math.sin(i * 17.31 + 91.7) * 43758.5453;
  return s - Math.floor(s);
};

type Chunk = { node: Container; block: Graphics; mark: Graphics; text: Text; blockW: number };

/** 描金祥云：外轮廓 + 内收一圈的细线 + 两处云卷 + 云尾，线条细、层次多 */
function drawCloud(
  g: Graphics,
  cx: number,
  cy: number,
  s: number,
  color: number,
  alpha: number,
  width: number,
  fillColor = color,
  fillAlpha = 0.3,
) {
  const contour = (k: number) => {
    const r = s * k;
    g.moveTo(cx - r, cy + r * 0.24);
    g.bezierCurveTo(cx - r * 1.22, cy - r * 0.32, cx - r * 0.46, cy - r * 0.58, cx - r * 0.02, cy - r * 0.2);
    g.bezierCurveTo(cx + r * 0.2, cy - r * 0.64, cx + r * 0.96, cy - r * 0.5, cx + r * 0.94, cy + r * 0.06);
    g.bezierCurveTo(cx + r * 1.26, cy + r * 0.16, cx + r * 1.18, cy + r * 0.5, cx + r * 0.72, cy + r * 0.44);
    g.bezierCurveTo(cx + r * 0.4, cy + r * 0.64, cx - r * 0.55, cy + r * 0.62, cx - r, cy + r * 0.24);
    g.closePath();
  };
  // 外轮廓：淡金填充 + 细描边
  contour(1);
  if (fillAlpha > 0) g.fill({ color: fillColor, alpha: fillAlpha });
  g.stroke({ width, color, alpha, join: "round", cap: "round" });
  // 内收一圈的细线：双线云，比单线精致
  contour(0.68);
  g.stroke({ width: width * 0.5, color, alpha: alpha * 0.5, join: "round", cap: "round" });
  // 右侧主云卷
  g.moveTo(cx + s * 0.6, cy + s * 0.3);
  g.bezierCurveTo(cx + s * 0.64, cy - s * 0.16, cx + s * 0.16, cy - s * 0.24, cx + s * 0.12, cy + s * 0.08);
  g.bezierCurveTo(cx + s * 0.1, cy + s * 0.3, cx + s * 0.36, cy + s * 0.34, cx + s * 0.42, cy + s * 0.14);
  g.stroke({ width: width * 0.55, color, alpha: alpha * 0.7, join: "round", cap: "round" });
  // 左侧小云卷
  g.moveTo(cx - s * 0.56, cy + s * 0.26);
  g.bezierCurveTo(cx - s * 0.6, cy - s * 0.04, cx - s * 0.26, cy - s * 0.12, cx - s * 0.2, cy + s * 0.08);
  g.stroke({ width: width * 0.45, color, alpha: alpha * 0.6, join: "round", cap: "round" });
  // 云尾：向左拖一条渐细的短线
  g.moveTo(cx - s * 1.0, cy + s * 0.24);
  g.bezierCurveTo(cx - s * 1.3, cy + s * 0.22, cx - s * 1.45, cy + s * 0.1, cx - s * 1.62, cy + s * 0.08);
  g.stroke({ width: width * 0.4, color, alpha: alpha * 0.5, cap: "round" });
}

class BlockSellpointEffect extends EffectBase {
  private root: Container | null = null;
  private inner: Container | null = null;
  private chunks: Chunk[] = [];
  private deco: Container | null = null;
  private builtKey = "";

  async init() {
    // root 恒等；inner 落在画面中心，内容以画面中心为原点绘制
    this.root = new Container();
    this.inner = new Container();
    this.inner.position.set(IW / 2, IH / 2);
    this.root.addChild(this.inner);
    this.deco = new Container();
    this.inner.addChild(this.deco);
  }

  private clearChunks() {
    for (const c of this.chunks) c.node.destroy({ children: true });
    this.chunks = [];
  }

  private build(params: Record<string, unknown>) {
    if (!this.root || !this.inner || !this.deco) return;
    const fs = readNum(params, "fontSize");
    const text = readStr(params, "text");
    const family = `${FONT.family}, system-ui, sans-serif`;
    const key = `${text}|${fs}`;
    if (key === this.builtKey) return;
    this.builtKey = key;

    const chars = Array.from(text);
    if (this.chunks.length !== chars.length) {
      this.clearChunks();
      for (const _ch of chars) {
        const node = new Container();
        const mark = new Graphics();
        const block = new Graphics();
        const t = new Text({ text: "", style: new TextStyle({}) });
        t.anchor.set(0.5);
        node.addChild(mark, block, t);
        this.inner.addChild(node);
        this.chunks.push({ node, block, mark, text: t, blockW: 0 });
      }
    }

    // 字面：暖棕渐变，顶部留一道高光、底部略沉，比纯黑柔和
    const inkFill = new FillGradient({
      type: "linear",
      start: { x: 0, y: 0 },
      end: { x: 0, y: 1 },
      colorStops: [
        { offset: 0.0, color: "#FFF6DE" },
        { offset: 0.18, color: "#EECB94" },
        { offset: 0.55, color: "#D2A96E" },
        { offset: 1.0, color: "#A87E4C" },
      ],
      textureSpace: "local",
    });
    const charStyle = new TextStyle({
      fontFamily: family,
      fontSize: fs,
      fontWeight: "900",
      fill: inkFill,
      stroke: { color: "#9C7242", width: fs * 0.012, join: "round" },
      dropShadow: { color: 0xFFF6E2, alpha: 0.45, blur: fs * 0.045, distance: -fs * 0.018, angle: 90 },
      align: "center",
      padding: Math.ceil(fs * 0.24),
    });

    // 逐字量宽 → 算方块尺寸与位置
    const widths: number[] = [];
    for (const ch of chars) {
      const probe = new Text({ text: ch, style: new TextStyle({ fontFamily: family, fontSize: fs, fontWeight: "900" }) });
      widths.push(probe.width);
      probe.destroy();
    }
    const gap = fs * 0.19;
    const blockW = Math.max(fs * 1.1, 1);
    const sizes = widths.map((w) => Math.max(blockW, w + fs * 0.32));
    const total = sizes.reduce((a, b) => a + b, 0) + gap * Math.max(0, chars.length - 1);

    let cursor = -total / 2;
    const blockH = fs * 1.16;
    const blockFill = (alt: boolean) =>
      new FillGradient({
        type: "linear",
        start: { x: 0, y: 0 },
        end: { x: 0.28, y: 1 },
        colorStops: alt
          ? [
              { offset: 0, color: "#FBF1D6" },
              { offset: 0.55, color: "#F3E2B4" },
              { offset: 1, color: "#E3CB91" },
            ]
          : [
              { offset: 0, color: "#FDFAF0" },
              { offset: 0.55, color: "#F7EDD6" },
              { offset: 1, color: "#EBDCB8" },
            ],
        textureSpace: "local",
      });

    chars.forEach((ch, i) => {
      const c = this.chunks[i];
      const w = sizes[i];
      const cx = cursor + w / 2;
      cursor += w + gap;
      c.blockW = w;
      c.node.position.set(cx, 0);
      c.text.text = ch;
      c.text.style = charStyle;

      const tilt = i % 2 === 0 ? -0.035 : 0.03;
      c.block.rotation = tilt;
      c.mark.rotation = tilt * 0.7;

      // 朱红错位块
      c.mark.clear();
      c.mark
        .roundRect(-w / 2 + fs * 0.05, -blockH / 2 + fs * 0.08, w, blockH, fs * 0.1)
        .fill({ color: 0x9C3226, alpha: 0.92 });

      // 主块：米黄渐变 + 描金边 + 斜向底纹
      c.block.clear();
      c.block.roundRect(-w / 2, -blockH / 2, w, blockH, fs * 0.1).fill(blockFill(i % 2 === 1));
      c.block.roundRect(-w / 2, -blockH / 2, w, blockH, fs * 0.1).stroke({
        width: Math.max(1.5, fs * 0.022),
        color: 0xC08B3C,
        alpha: 0.9,
        join: "round",
      });
      // 底纹：块内确定性斜短线（避开块边缘）
      const inner = { x0: -w / 2 + fs * 0.1, x1: w / 2 - fs * 0.1, y0: -blockH / 2 + fs * 0.1, y1: blockH / 2 - fs * 0.1 };
      const rows = 9;
      for (let r = 0; r < rows; r++) {
        const y = inner.y0 + ((inner.y1 - inner.y0) * (r + 0.5)) / rows;
        for (let k = 0; k < 4; k++) {
          const x = inner.x0 + ((inner.x1 - inner.x0) * (k + 0.15 + 0.6 * hash1(i * 31 + r * 7 + k))) / 4;
          const len = fs * (0.08 + 0.1 * hash1(i * 13 + r * 3 + k * 5));
          c.block
            .moveTo(x, y)
            .lineTo(x + len, y - len * 0.55)
            .stroke({ width: Math.max(1, fs * 0.014), color: 0xC39A55, alpha: 0.5, cap: "round" });
        }
      }

      // 字面：隶书上紧下松，往上提一点才是视觉居中
      c.text.position.set(0, -fs * 0.02);
    });

    // 浮云装饰
    this.deco.removeChildren().forEach((n) => n.destroy({ children: true }));
    const s = fs * 0.54;
    const left = new Graphics();
    drawCloud(left, -total / 2 - s * 0.9, -blockH * 0.62, s, 0xD8A94F, 0.95, Math.max(2, fs * 0.028), 0xE9C377, 0.34);
    const right = new Graphics();
    drawCloud(right, total / 2 + s * 0.85, blockH * 0.6, s * 0.85, 0xD8A94F, 0.95, Math.max(2, fs * 0.026), 0xE9C377, 0.3);
    const small = new Graphics();
    drawCloud(small, total / 2 - s * 1.2, -blockH * 0.78, s * 0.5, 0xC08B3C, 0.7, Math.max(1.5, fs * 0.02), 0xDDB166, 0.26);
    this.deco.addChild(left, right, small);
  }

  render(input: RenderInput) {
    const r = input.renderer as Renderer | undefined;
    if (!r || !this.root || !this.inner || !this.deco) return;
    const p = input.params as Record<string, unknown>;
    this.build(p);

    const t = input.timeSec;
    const outP = clamp01((t - IN_SEC) / OUT_SEC);
    const fs = readNum(p, "fontSize");

    this.chunks.forEach((c, i) => {
      const k = clamp01((t - i * STAGGER) / CHAR_IN);
      const e = easeOutBack(k);
      const scale = 0.6 + 0.4 * e;
      c.node.scale.set(scale);
      c.node.rotation = (1 - easeOutCubic(k)) * -0.16;
      c.node.alpha = clamp01(k / 0.45);
      // 逐字到位后极轻微上下错落（静态相位，避免出场跳变）
      c.node.y = (1 - easeOutCubic(k)) * fs * 0.22 + (i % 2 === 0 ? 0 : fs * 0.03);
    });

    const decoK = easeOutCubic(clamp01((t - (this.chunks.length * STAGGER + 0.2)) / 0.55));
    this.deco.alpha = decoK * 0.95;
    this.deco.scale.set(0.92 + 0.08 * decoK);

    this.inner.alpha = 1 - outP;
    this.inner.scale.set(1 + 0.03 * outP);

    r.render({ container: this.root, transform: input.transform as Matrix, clear: true });
  }

  dispose() {
    this.root?.destroy({ children: true });
    this.root = null;
    this.inner = null;
    this.deco = null;
    this.chunks = [];
    this.builtKey = "";
  }
}

function measureContent(effect: any) {
  if (!effect?.chunks?.length) return 0;
  let minX = Infinity, maxX = -Infinity;
  for (const c of effect.chunks) {
    const b = c.node.getBounds();
    minX = Math.min(minX, b.x); maxX = Math.max(maxX, b.x + b.width);
  }
  return maxX > minX ? (maxX - minX) * 0.77 : 0;
}

return { BlockSellpointEffect, measure: measureContent };
})();

// ── seal-card ──────────────────────────────────────────────
const { SealCardEffect, measure: measureSeal } = (() => {
// seal-card —— 印章卡片框（照参考图：暗墨卡面 + 描金双框 + 四角回纹 + 朱红印章 + 隶书金字）
//
// 静态外观（自下而上）：
//   1. 卡面：暗墨竖向渐变圆角矩形（94% 不透明），四角压淡金祥云水印
//   2. 外框：金渐变描边；内框：内缩一圈的细金线（印章双框）
//   3. 四角回纹（L 形描金）+ 上下边中点小菱形
//   4. 朱红印章：左上角压框、微斜的圆角方章，白色隶书章文
//   5. 正文：临海隶书金渐变字 + 深褐描边（多行居中）
// 动效：卡面 0.5s 由 92% 弹到位并淡入 → 边框随之显现 → 0.38s 印章放大砸下（1.5→1）→ 正文 0.25s 起淡入上浮

const IW = 1280;
const IH = 720;
const IN_SEC = 1.0;
const OUT_SEC = 0.35;

const FONT = {
  kind: "font" as const,
  family: "LinhaiLishu",
  label: "临海隶书",
};

const clamp01 = (v: number) => (v < 0 ? 0 : v > 1 ? 1 : v);
const easeOutCubic = (t: number) => 1 - Math.pow(1 - t, 3);
const easeOutBack = (t: number) => {
  const c1 = 1.4;
  const c3 = c1 + 1;
  return 1 + c3 * Math.pow(t - 1, 3) + c1 * Math.pow(t - 1, 2);
};

/** 祥云水印：外轮廓 + 内收细线 + 云卷 + 云尾，淡色填充打底，藏在卡面里当暗纹 */
function drawCloud(
  g: Graphics,
  cx: number,
  cy: number,
  s: number,
  color: number,
  alpha: number,
  width: number,
  fillColor = color,
  fillAlpha = 0.22,
) {
  const contour = (k: number) => {
    const r = s * k;
    g.moveTo(cx - r, cy + r * 0.24);
    g.bezierCurveTo(cx - r * 1.22, cy - r * 0.32, cx - r * 0.46, cy - r * 0.58, cx - r * 0.02, cy - r * 0.2);
    g.bezierCurveTo(cx + r * 0.2, cy - r * 0.64, cx + r * 0.96, cy - r * 0.5, cx + r * 0.94, cy + r * 0.06);
    g.bezierCurveTo(cx + r * 1.26, cy + r * 0.16, cx + r * 1.18, cy + r * 0.5, cx + r * 0.72, cy + r * 0.44);
    g.bezierCurveTo(cx + r * 0.4, cy + r * 0.64, cx - r * 0.55, cy + r * 0.62, cx - r, cy + r * 0.24);
    g.closePath();
  };
  contour(1);
  if (fillAlpha > 0) g.fill({ color: fillColor, alpha: fillAlpha });
  g.stroke({ width, color, alpha, join: "round", cap: "round" });
  contour(0.66);
  g.stroke({ width: width * 0.5, color, alpha: alpha * 0.5, join: "round", cap: "round" });
  g.moveTo(cx + s * 0.6, cy + s * 0.3);
  g.bezierCurveTo(cx + s * 0.64, cy - s * 0.16, cx + s * 0.16, cy - s * 0.24, cx + s * 0.12, cy + s * 0.08);
  g.bezierCurveTo(cx + s * 0.1, cy + s * 0.3, cx + s * 0.36, cy + s * 0.34, cx + s * 0.42, cy + s * 0.14);
  g.stroke({ width: width * 0.55, color, alpha: alpha * 0.7, join: "round", cap: "round" });
  g.moveTo(cx - s * 0.56, cy + s * 0.26);
  g.bezierCurveTo(cx - s * 0.6, cy - s * 0.04, cx - s * 0.26, cy - s * 0.12, cx - s * 0.2, cy + s * 0.08);
  g.stroke({ width: width * 0.45, color, alpha: alpha * 0.6, join: "round", cap: "round" });
}

class SealCardEffect extends EffectBase {
  private root: Container | null = null;
  private inner: Container | null = null;
  private panel: Graphics | null = null;
  private frame: Graphics | null = null;
  private seal: Container | null = null;
  private sealShape: Graphics | null = null;
  private sealTexts: Container | null = null;
  private sealChars: Text[] = [];
  private body: Text | null = null;
  private panelBox = { w: 0, h: 0 };
  private builtKey = "";

  async init() {
    // root 恒等；inner 落在画面中心，内容以画面中心为原点绘制
    this.root = new Container();
    this.inner = new Container();
    this.inner.position.set(IW / 2, IH / 2);
    this.root.addChild(this.inner);
    this.panel = new Graphics();
    this.frame = new Graphics();
    this.seal = new Container();
    this.sealShape = new Graphics();
    this.sealTexts = new Container();
    this.seal.addChild(this.sealShape, this.sealTexts);
    this.body = new Text({ text: "", style: new TextStyle({}) });
    this.body.anchor.set(0.5);
    this.inner.addChild(this.panel, this.frame, this.seal, this.body);
  }

  private build(params: Record<string, unknown>) {
    if (!this.panel || !this.frame || !this.body || !this.seal || !this.sealTexts || !this.sealShape) return;
    const fs = readNum(params, "fontSize");
    const text = readStr(params, "text");
    const family = `${FONT.family}, system-ui, sans-serif`;
    const sealOn = readBool(params, "showSeal");
    const sealLine = readStr(params, "sealText");
    const key = `${text}|${fs}|${sealOn}|${sealLine}`;
    if (key === this.builtKey) return;
    this.builtKey = key;

    // 正文金渐变：上亮下暗，和卡面金框呼应
    const bodyGold = new FillGradient({
      type: "linear",
      start: { x: 0, y: 0 },
      end: { x: 0, y: 1 },
      colorStops: [
        { offset: 0, color: "#FFFBE8" },
        { offset: 0.38, color: "#FFE9B4" },
        { offset: 0.62, color: "#F5D084" },
        { offset: 0.86, color: "#FFF0C6" },
        { offset: 1, color: "#E7B96A" },
      ],
      textureSpace: "local",
    });
    const bodyStyle = new TextStyle({
      fontFamily: family,
      fontSize: fs,
      fontWeight: "900",
      align: "center",
      lineHeight: fs * 1.32,
      fill: bodyGold,
      stroke: { color: "#E0B166", width: fs * 0.02, join: "round" },
      padding: Math.ceil(fs * 0.3),
      dropShadow: { color: 0x4E1A12, alpha: 0.85, blur: fs * 0.012, distance: fs * 0.028, angle: 70 },
    });
    this.body.text = text;
    this.body.style = bodyStyle;

    // 金渐变字面（叠在描边字之上，做出金属感）
    const tw = this.body.width - Math.ceil(fs * 0.6);
    const th = this.body.height - Math.ceil(fs * 0.6);

    const nl = text.split("\n").length;
    // 多行卡左上有印章，左右留白加大，避免压字
    const padX = nl > 1 ? fs * 1.9 : fs * 1.15;
    const padY = fs * 0.46 + (nl > 1 ? fs * 0.24 : 0);
    const w = Math.max(fs * 3.4, tw + padX * 2);
    const h = Math.max(fs * 1.5, th + padY * 2);
    this.panelBox = { w, h };

    const goldStroke = (width: number) =>
      new FillGradient({
        type: "linear",
        start: { x: -w / 2, y: -h / 2 },
        end: { x: w / 2, y: h / 2 },
        colorStops: [
          { offset: 0, color: "#B98A3C" },
          { offset: 0.28, color: "#FFEAB4" },
          { offset: 0.5, color: "#D9A24A" },
          { offset: 0.72, color: "#FFF3CE" },
          { offset: 1, color: "#B07A2C" },
        ],
        textureSpace: "local",
      });

    // 卡面
    this.panel.clear();
    const panelFill = new FillGradient({
      type: "linear",
      start: { x: 0, y: -h / 2 },
      end: { x: 0, y: h / 2 },
      colorStops: [
        { offset: 0, color: "#A65340" },
        { offset: 0.45, color: "#8E3A2C" },
        { offset: 0.78, color: "#7A2E23" },
        { offset: 1, color: "#63241B" },
      ],
      textureSpace: "local",
    });
    this.panel.roundRect(-w / 2, -h / 2, w, h, fs * 0.16).fill({ fill: panelFill, alpha: 0.96 });
    // 角部松石绿祥云：多行卡文字占满，云缩小并退到角上
    const cs = Math.min(w, h) * 0.42 * (nl > 1 ? 0.62 : 1);
    const jade = 0x5FB79A;
    const jadeLine = 0x9FE0C6;
    drawCloud(this.panel, w / 2 - cs * 0.85, -h / 2 + cs * 0.72, cs * 0.85, jadeLine, 0.8, Math.max(1.4, fs * 0.016), jade, 0.7);
    drawCloud(this.panel, -w / 2 + cs * 0.8, h / 2 - cs * 0.6, cs * 0.6, jadeLine, 0.68, Math.max(1.2, fs * 0.014), jade, 0.58);
    if (nl <= 1) {
      drawCloud(this.panel, -w / 2 + cs * 1.55, -h / 2 + cs * 0.45, cs * 0.36, jadeLine, 0.55, Math.max(1, fs * 0.012), jade, 0.46);
    }

    // 双框 + 四角回纹 + 边中菱形
    this.frame.clear();
    const outer = Math.max(2, fs * 0.032);
    const inner = Math.max(1.2, fs * 0.014);
    this.frame.roundRect(-w / 2, -h / 2, w, h, fs * 0.16).stroke({ width: outer, fill: goldStroke(outer), alpha: 0.95 });
    const inset = fs * 0.2;
    this.frame
      .roundRect(-w / 2 + inset, -h / 2 + inset, w - inset * 2, h - inset * 2, fs * 0.1)
      .stroke({ width: inner, fill: goldStroke(inner), alpha: 0.75 });

    const cLen = Math.min(w, h) * 0.19;
    const corners = [
      { x: -w / 2 + inset * 0.75, y: -h / 2 + inset * 0.75, sx: 1, sy: 1 },
      { x: w / 2 - inset * 0.75, y: -h / 2 + inset * 0.75, sx: -1, sy: 1 },
      { x: -w / 2 + inset * 0.75, y: h / 2 - inset * 0.75, sx: 1, sy: -1 },
      { x: w / 2 - inset * 0.75, y: h / 2 - inset * 0.75, sx: -1, sy: -1 },
    ];
    const clw = Math.max(1.6, fs * 0.028);
    for (const c of corners) {
      // 主 L 形描金角
      this.frame
        .moveTo(c.x + c.sx * cLen, c.y)
        .lineTo(c.x, c.y)
        .lineTo(c.x, c.y + c.sy * cLen)
        .stroke({ width: clw, fill: goldStroke(clw), alpha: 0.95, join: "round", cap: "round" });
      // 内层回纹 L（短一截、往里退一点）
      const dx = c.sx * inset * 0.62;
      const dy = c.sy * inset * 0.62;
      this.frame
        .moveTo(c.x + dx + c.sx * cLen * 0.62, c.y + dy)
        .lineTo(c.x + dx, c.y + dy)
        .lineTo(c.x + dx, c.y + dy + c.sy * cLen * 0.62)
        .stroke({ width: clw * 0.8, fill: goldStroke(clw), alpha: 0.7, join: "round", cap: "round" });
      // 两条臂端头的小菱形，回纹的收口
      const d = cLen * 0.15;
      for (const [ax, ay] of [
        [c.x + c.sx * cLen, c.y],
        [c.x, c.y + c.sy * cLen],
      ]) {
        this.frame
          .moveTo(ax, ay - d)
          .lineTo(ax + d, ay)
          .lineTo(ax, ay + d)
          .lineTo(ax - d, ay)
          .closePath()
          .fill({ color: 0xF3D795, alpha: 0.9 });
      }
    }
    for (const [mx, my] of [
      [0, -h / 2],
      [0, h / 2],
    ]) {
      const d = fs * 0.09;
      this.frame.moveTo(mx, my - d).lineTo(mx + d, my).lineTo(mx, my + d).lineTo(mx - d, my).closePath().fill({ color: 0xF0D08A, alpha: 0.85 });
    }

    // 印章：竖排方章，字数决定章面高度，逐字单独成行（单行字不会被裁）
    this.seal.visible = sealOn;
    const sealChars = Array.from(sealLine).filter((ch) => ch.trim().length > 0);
    const charSize = Math.max(fs * 0.34, 26);
    const stampW = charSize * 1.62;
    const stampH = charSize * (sealChars.length + 0.62);
    while (this.sealChars.length < sealChars.length) {
      const t = new Text({ text: "", style: new TextStyle({}) });
      t.anchor.set(0.5);
      this.sealTexts.addChild(t);
      this.sealChars.push(t);
    }
    this.sealChars.forEach((t, i) => {
      const ch = sealChars[i];
      t.visible = !!ch;
      if (!ch) return;
      t.text = ch;
      t.style = new TextStyle({
        fontFamily: family,
        fontSize: charSize,
        fontWeight: "900",
        fill: "#FDF0DC",
        align: "center",
        padding: Math.ceil(charSize * 0.16),
      });
      t.position.set(0, (i - (sealChars.length - 1) / 2) * charSize * 1.02);
    });
    this.sealShape.clear();
    this.sealShape
      .roundRect(-stampW / 2, -stampH / 2, stampW, stampH, charSize * 0.34)
      .fill({ color: 0x8E1F16, alpha: 0.97 });
    this.sealShape
      .roundRect(-stampW / 2 + charSize * 0.2, -stampH / 2 + charSize * 0.2, stampW - charSize * 0.4, stampH - charSize * 0.4, charSize * 0.2)
      .stroke({ width: Math.max(1, charSize * 0.08), color: 0xF6E0C0, alpha: 0.55 });
    this.seal.position.set(-w / 2 + stampW * 0.78, -h / 2 + stampH * 0.72);
    this.seal.rotation = -0.06;

    // 金色字面：叠一层渐变字，做出金属反光
    this.body.style = bodyStyle;
  }

  render(input: RenderInput) {
    const r = input.renderer as Renderer | undefined;
    if (!r || !this.root || !this.inner || !this.panel || !this.frame || !this.body || !this.seal) return;
    const p = input.params as Record<string, unknown>;
    this.build(p);

    const t = input.timeSec;
    const outP = clamp01((t - IN_SEC) / OUT_SEC);
    const fs = readNum(p, "fontSize");
    const { w, h } = this.panelBox;

    // 卡面：淡入 + 轻微弹到位
    const k = clamp01(t / 0.5);
    const e = 0.92 + 0.08 * easeOutBack(k);
    this.inner.scale.set(e * (1 + 0.03 * outP));
    this.inner.alpha = clamp01(k / 0.55) * (1 - outP);

    // 边框稍晚浮现
    const fk = easeOutCubic(clamp01((t - 0.12) / 0.5));
    this.frame.alpha = fk;
    this.frame.scale.set(0.97 + 0.03 * fk);

    // 印章砸下
    const sk = clamp01((t - 0.34) / 0.26);
    this.seal.alpha = clamp01(sk / 0.5);
    const ss = 1.5 - 0.5 * easeOutBack(sk);
    this.seal.scale.set(ss);

    // 正文上浮淡入
    const bk = easeOutCubic(clamp01((t - 0.24) / 0.6));
    this.body.alpha = bk;
    this.body.y = (1 - bk) * fs * 0.22;

    // 垂直居中：隶书字面相距基线不对称，整体上提一点才在中线上
    this.body.x = 0;
    this.body.y -= fs * 0.012;

    r.render({ container: this.root, transform: input.transform as Matrix, clear: true });
  }

  dispose() {
    this.root?.destroy({ children: true });
    this.root = null;
    this.inner = null;
    this.panel = null;
    this.frame = null;
    this.seal = null;
    this.sealShape = null;
    this.sealTexts = null;
    this.sealChars = [];
    this.body = null;
    this.builtKey = "";
  }
}

function measureContent(effect: any) {
  const b = effect?.panel?.getBounds?.();
  return b && b.width > 0 ? (b.width + 82) * (300 / 383) : 0;
}

return { SealCardEffect, measure: measureContent };
})();

export const GufengTitleCustom = makeFx(GufengTitleEffect, measureGufeng, {fontSize: 64, lineGap: 26, x: 360, y: 210, w: 555}, 1.2, 0.4);
export const MetalNameCustom = makeFx(MetalNameEffect, measureMetal, {fontSize: 80, x: 405, y: 176, w: 524}, 0.8, 0.3);
export const BlockSellpointCustom = makeFx(BlockSellpointEffect, measureBlock, {fontSize: 104, x: 368, y: 240, w: 385}, 1.2, 0.3);
export const SealCardCustom = makeFx(SealCardEffect, measureSeal, {fontSize: 104, x: 360, y: 202, w: 300, dy: 9, sealText: '本集', showSeal: true}, 1.0, 0.35);
