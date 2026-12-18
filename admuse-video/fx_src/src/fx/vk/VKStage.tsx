// src/fx/vk/VKStage.tsx —— videokit「vk 引擎」舞台（JS 通道 runtime/20_stage.js 的 TSX 移植，VK-CH1）。
//
// 语义逐条对位 20_stage.js（行为零变化）：
//   · 事件排序 = LAYER_ORDER（bg<full<overlay<float<hud），同层按 start（稳定排序）；
//   · 每事件一层绝对定位容器 zIndex = 1000 + layer*10（zIndex 定层级，DOM 序定同层先后）；
//   · 事件窗 [start,end) 外不渲染（Sequence = 原版挂载/卸载语义，无跨窗状态）；
//   · 舞台根：fontFamily 'VKSans, sans-serif'、color C.text；**无** J061 式压暗/氛围/尾淡
//     （JS 通道全屏件自画底色，压暗语义在组件内）。
// 双通道 4 件落 TSX 侧原版组件（数据驱动形）：
//   broll→Broll48 / progressrail→ProgressRail48 / subtitle→CaptionTrack / watermark→Watermark48；
//   视频本体仍由 ffmpeg insert（Broll48 DOM 视频与 insert 同源对齐，VKFX_NO_VIDEO=1 时透明占位）。
import React from 'react';
import {AbsoluteFill, Sequence, staticFile} from 'vk-fx';
import {C} from './tokens';
import {Bigimg} from './bigimg';
import {Emphhook} from './emphhook';
import {Tierlist} from './tierlist';
import {Goldencard} from './goldencard';
import {Productbar} from './productbar';
import {Taglabel} from './taglabel';
import {Pip} from './pip';
import {Poolimg} from './poolimg';
import {Infoscreen} from './infoscreen';
import {Dashmark} from './dashmark';
import {Checkcard} from './checkcard';
// 剧集卡族（vk-2015-6ffa 私有 jsx 转正）：hook 卡/时空横幅/旁白小字/下集卡
import {EpHook} from './ephook';
import {EpBanner} from './epbanner';
import {EpAside} from './epaside';
import {EpNext} from './epnext';
import {Broll48} from '../../j048/screens_ch8';
import {ProgressRail48} from '../../j048/overlays';
import {CaptionTrack} from '../../subtitle/CaptionTrack';
import {Watermark48, AiBannerMuse48} from '../../j048/Hud48';
import {WordPop48} from '../../j048/screens_ch6';
import {GlitchFlash48} from '../../j048/InfoScreens48';
import {HookTitle48} from '../../j048/overlays';
//扩库（10 件）：花字四形态 + 版式/装置六件（见 fx/categories/ 注册处分工注释）
import {Kinetic} from './kinetic';
import {Neonword} from './neonword';
import {Varietyword} from './varietyword';
import {Stampword} from './stampword';
import {Cornerstack} from './cornerstack';
import {Chatbubble} from './chatbubble';
import {Speedline} from './speedline';
import {Barwipe} from './barwipe';
import {Stickernote} from './stickernote';
import {Notecard} from './notecard';
import {Blockhook} from './blockhook';
import {Pricetag} from './pricetag';
import {Verttag} from './verttag';
//火焰描边促销大字+品牌角标（短剧带货长片 job-local 转正，带货口播段主打句卡）
import {Promofire} from './promofire';
//信息流口播广告包装件（热卖角标/顶部黄条/钩子黄字/身份竖牌/商品卡）
import {Hotcorner, Yellowtop, Hookline, Idplate, Prodcorner} from './adpack';
//信息流在投素材花字（顶部大标题行样式/红胶囊/撕纸胶带/红圆字/灰底板/红徽章）
import {Feedtitle, Feedpill, Feedtape, Feedbeads, Feedpanel, Feedbadge} from './feedkit';
//硬广大字卡后期套（18 件，261004 标准化：硬广样例/批次不再用 job-local jsx；见 fx/vk/hardadkit.tsx）
import {Topcard, Vertlabel, Banner, Rushpop, Tinysub, Timecard, Pipface,
        Topclaim, Nameplate, Yellowbar, Yellowsun, Whitepill, Softpatch, Prodbanner,
        Jtext, Jbar, Jribbon, Jdisc} from './hardadkit';
import {FloatCard} from '../../cards/FloatCard';
import {HaloChips} from '../../cards/DataHalo';
//滤镜叠层件（vk-261010-1641-4b6f 升公共库：34 款调色滤镜双件套的叠层端；烘色真源 assets/filters/apply_filter.py）
import {Overlay} from '../../vkfilters';
//TikTok/海外族（c11_tiktok；双舞台同挂）
import {Tktext} from './tktext';
import {Tkcaption} from './tkcaption';
import {Boldword} from './boldword';
import {Tkreply} from './tkreply';
import {Tkcta} from './tkcta';
import {Tkfeed} from './tkfeed';
import {Tkbadge} from './tkbadge';
import {Tkrank} from './tkrank';
import {Tkprice} from './tkprice';
import {Tkcart} from './tkcart';
import {TopBanner, GrabBand, LeftLabel, Stack, EndTitle, PName, GlassPanel} from './pmkit';
import {CyanText, CyanBar, CyanCard, Intro} from './pmcyan';
//短剧包装族（c13_drama；双舞台同挂）
import {DrTitle, DrName, DrTime, DrNext, DrMark, DrCorner} from './drama';

/** LAYER_ORDER（model.LAYER_ORDER 同口径）。 */
export const LAYER_ORDER: Record<string, number> = {bg: 0, full: 10, overlay: 20, float: 30, hud: 40};

/** vk 引擎组件注册表（一种件一文件，文件名=kind；C 类字节移植逐批就位）。
 *  A 类复用（：TSX 有同类件不移植，直接切原版件）：
 *    popword→WordPop48 / headline→HookTitle48（text/small 同名直通）、floatcard→FloatCard（数据映射见 renderEv）。 */
export const VK_ASSETS: Record<string, React.ComponentType<any>> = {
  bigimg: Bigimg,
  emphhook: Emphhook,         //由 pointcard 改名（旧名 ALIASES 兼容）
  pointcard: Emphhook,        // 旧名兼容：旧工单/样本 kind='pointcard' 事件仍落本表
  tierlist: Tierlist,
  goldencard: Goldencard,
  productbar: Productbar,
  taglabel: Taglabel,
  pip: Pip,
  poolimg: Poolimg,
  infoscreen: Infoscreen,
  //标注装置件：dashmark（虚线/手绘描画标注，ellipse=红圈手绘）/ checkcard（承诺逐项打勾卡）
  dashmark: Dashmark,
  checkcard: Checkcard,
  popword: WordPop48,
  //vk-0256-aef8 实锤：glitchflash 原只挂 legacy 舞台且不在 VK_STAGE_KINDS，
  // 与 popword/taglabel/goldencard/ephook 混用整片降 legacy、四件静默丢弃（J212/J226 同类）。
  // A 类复用：组件自包含（只读 e.start/e.end + 当前帧，mixBlendMode screen 无外部数据依赖）。
  glitchflash: GlitchFlash48,
  //扩库 10 件（两舞台都挂，防 J212/J226 式混合工单静默丢弃）
  kinetic: Kinetic,
  neonword: Neonword,
  varietyword: Varietyword,
  stampword: Stampword,
  cornerstack: Cornerstack,
  chatbubble: Chatbubble,
  speedline: Speedline,
  barwipe: Barwipe,
  stickernote: Stickernote,
  notecard: Notecard,
  blockhook: Blockhook,
  pricetag: Pricetag,
  //标准件：竖排红金双条背书签（条高随字数自适应；vk explain fx verttag）
  verttag: Verttag,
  //硬广大字卡后期套（18 件；硬广样例画布已切公共库，job-local 退役）
  topcard: Topcard,
  vertlabel: Vertlabel,
  banner: Banner,
  rushpop: Rushpop,
  tinysub: Tinysub,
  timecard: Timecard,
  pipface: Pipface,
  topclaim: Topclaim,
  nameplate: Nameplate,
  yellowbar: Yellowbar,
  yellowsun: Yellowsun,
  whitepill: Whitepill,
  softpatch: Softpatch,
  prodbanner: Prodbanner,
  jtext: Jtext,
  jbar: Jbar,
  jribbon: Jribbon,
  jdisc: Jdisc,
  // A 类复用（J226 实锤）：wordpop → 同组件 WordPop48（registry 双通道同目标，数据形一致）
  wordpop: WordPop48,
  headline: HookTitle48,
  floatcard: FloatCard,
  // A 类复用（J212 实锤）：halochips→原版 HaloChips；item 形状 {t,icon,at}
  halochips: HaloChips,
  // 剧集卡族（私有 jsx 转正，几何口径见各文件头注）
  ephook: EpHook,
  epbanner: EpBanner,
  epaside: EpAside,
  epnext: EpNext,
  // 双通道 4 件：TSX 原版（数据在 VKStage 内适配，见 renderEv）
  broll: Broll48,
  progressrail: ProgressRail48,
  subtitle: CaptionTrack,
  watermark: Watermark48,
  //资产开发：左下 MUSE「AI生成」logo（自包含：只读扁平事件 data，无需 tl 适配）
  ai_banner_muse: AiBannerMuse48,
  //滤镜叠层件：kind=filter（c10_filter 类；自包含组件只读扁平事件，style=vhs/crt/glitch/lightleak/dust/fog/vig）
  filter: Overlay,
  tktext: Tktext,
  tkcaption: Tkcaption,
  boldword: Boldword,
  tkreply: Tkreply,
  tkcta: Tkcta,
  tkfeed: Tkfeed,
  tkbadge: Tkbadge,
  tkrank: Tkrank,
  tkprice: Tkprice,
  tkcart: Tkcart,
  pmbanner: TopBanner, pmgrab: GrabBand, pmlabel: LeftLabel, pmstack: Stack,
  pmendtitle: EndTitle, pmname: PName, pmglass: GlassPanel,
  pmtext: CyanText, pmbar: CyanBar, pmcard: CyanCard, pmintro: Intro,
  drtitle: DrTitle, drname: DrName, drtime: DrTime, drnext: DrNext, drmark: DrMark, drcorner: DrCorner,
  //带货口播段火焰促销大字（c02_word；schema 与舞台表同步）
  promofire: Promofire,
  hotcorner: Hotcorner, yellowtop: Yellowtop, hookline: Hookline, idplate: Idplate, prodcorner: Prodcorner,
  feedtitle: Feedtitle, feedpill: Feedpill, feedtape: Feedtape, feedbeads: Feedbeads, feedpanel: Feedpanel, feedbadge: Feedbadge,
};

/** VKSans 字体（JS 通道 scene 的 @font-face 同款：compile 映射 fonts/VKSans → RenderPlan/default 字体文件）。 */
const VKFont = () => (
  <style>{`@font-face{font-family:VKSans;src:url('${staticFile('fonts/VKSans')}')}`}</style>
);

export const VKStage: React.FC<{
  tl: any;
  jobFx?: Record<string, React.ComponentType<any>>;   // 工单级自定义特效（vk-job-fx alias）
}> = ({tl, jobFx}) => {
  // 组件表 = 公共库 + 工单级（job-local 件画布文件同目录 .jsx，两引擎都能渲）
  const assets: Record<string, React.ComponentType<any>> = {...VK_ASSETS, ...(jobFx || {})};
  const evs: any[] = [...(tl.events || [])].sort((a, b) => {
    const la = LAYER_ORDER[a.layer] ?? 20;
    const lb = LAYER_ORDER[b.layer] ?? 20;
    return la - lb || a.start - b.start;
  });
  // 水印 fallback（与 ClassicFX 口径对齐，根源修复）：无显式 watermark/ai_banner_muse 事件时
  // 自动落 AiBannerMuse48（左下 MUSE「AI生成」logo，默认 left 26 / bottom 40 宽 112）——AI 标识不依赖画布手写，
  // 也不依赖 Branding48 的 manifest 回退（j061 品牌字泄漏口）；
  // 画布写了 watermark 事件即受控模式，自动 logo 让位。
  const hasWm = evs.some((e: any) => e.kind === 'watermark' || e.kind === 'ai_banner_muse');

  const renderEv = (e: any) => {
    // 组件契约：扁平事件 {...data, id, kind, start, end}（与既有 20 件 TSX 资产同口径）
    const flat = {...e, ...(e.data || {})};
    const Comp = assets[e.kind];
    if (!Comp) throw new Error(`fx kind 未注册（vk 引擎）: ${e.kind}（检查 fx/registry.py 与 src/fx/vk/）`);
    let node: React.ReactNode = <Comp e={flat} />;
    if (e.kind === 'progressrail') {
      // JS 侧数据形 {chapters:[{at,label}]}（帧）→ 原版 {f0,id,label}
      const chaps = (e.data?.chapters || []).map((c: any, i: number) =>
        ({f0: c.at, id: String(i), label: c.label ?? ''}));
      node = <ProgressRail48 chaps={chaps} />;
    } else if (e.kind === 'watermark') {
      // JS 侧数据在事件 data（brand/ai_banner/brand_top/brand_right）→ 原版读 tl
      node = <Watermark48 tl={{...tl, brand: e.data?.brand ?? '',
        aiBanner: e.data?.ai_banner ?? '', brandTop: e.data?.brand_top,
        brandRight: e.data?.brand_right}} />;
    } else if (e.kind === 'floatcard') {
      // A 类复用：floatcard → FloatCard 数据映射（；行形 k/v→ik/t，beats r1..r5→行 at）
      const rows = (e.data?.rows || []).map((r: any, i: number) =>
        ({ik: r?.k, t: r?.v ?? '', at: e.data?.[`r${i + 1}`] ?? 6 + i * 12}));
      node = <FloatCard e={{...flat, label: e.data?.tag, rows,
        foot: e.data?.footer, w: e.data?.width}} />;
    } else if (e.kind === 'subtitle') {
      // JS 侧数据形 {lines:[{text,start,end,font_size}], bottom, margin, style, highlight, suppress}
      // → 原版 CaptionTrack 数据驱动形（hideIn=suppress 同帧窗口语义）
      node = <CaptionTrack lines={e.data?.lines || []} bottom={e.data?.bottom}
        margin={e.data?.margin} vkStyle={e.data?.style} highlight={e.data?.highlight}
        hideIn={e.data?.suppress} />;
    }
    const zIndex = 1000 + (LAYER_ORDER[e.layer] ?? 20) * 10;
    return (
      <Sequence key={e.id} from={e.start} durationInFrames={e.end - e.start} name={e.id}>
        <div style={{position: 'absolute', inset: 0, pointerEvents: 'none', zIndex: String(zIndex)}}>
          {node}
        </div>
      </Sequence>
    );
  };

  return (
    <AbsoluteFill style={{fontFamily: 'VKSans, sans-serif', color: C.text}}>
      <VKFont />
      {!hasWm && <AiBannerMuse48 />}
      {evs.map(renderEv)}
    </AbsoluteFill>
  );
};
