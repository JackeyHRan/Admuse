// classic.tsx —— 原版经典舞台入口（资产化去 J061 命名；videokit TSX 通道 / 离线基线共用）。
//
// 资产 = 原版组件库（src/j048, src/cards —— 单一真源）；组合策略 = J061FullEdit 的组合级逻辑
// （FULL 压暗 / 浮卡最后 / HUD / 尾淡），去掉 <Host/>（a-roll 走引擎侧 base）与 <Audio/>（mix 走引擎侧）。
// 保留的差异：章卡 8 帧淡入（stage chapterFadeIn）；glitchflash×8 与 doc 论文首页浮图
// 由**数据层**删除（画布文件不排 glitchflash 事件；paper_p1.png 名映射到透明 1×1）。
import React from 'react';
import {staticFile} from 'vk-fx';
import {FXStage} from './stage';
import {
  ChapterCard, WordPop48, GlitchFlash48, RingPulse48, HookTitle48, ProgressRail48,
  CameramanCard, ExecPipeline, DualReward, BalancedExposure, ABTable, Takeaways3,
} from '../src/j048/InfoScreens48';
import {PathCards} from '../src/j048/PathCards';
import {Broll48} from '../src/j048/screens_ch8';
import {DocCard} from '../src/cards/DocCard';
import {QuoteCard} from '../src/cards/QuoteCard';
import {DocScroll} from '../src/cards/DocScroll';
import {CatalogCards} from '../src/cards/CatalogCards';
import {FloatCard} from '../src/cards/FloatCard';
import {DataHalo, HaloChips} from '../src/cards/DataHalo';
import {LoopCard48} from '../src/cards/LoopCard48';
import {HookPip48, BrollPip48, Watermark48, AiBannerMuse48} from '../src/j048/Hud48';
import {CaptionTrack} from '../src/subtitle/CaptionTrack';
import {Emphhook} from '../src/fx/vk/emphhook';
import {Dashmark} from '../src/fx/vk/dashmark';
import {Checkcard} from '../src/fx/vk/checkcard';
//扩库 10 件（双舞台都挂，J226 口径：两舞台都支持的 kind 必须都挂，防混合工单静默丢弃）
import {Kinetic} from '../src/fx/vk/kinetic';
import {Neonword} from '../src/fx/vk/neonword';
import {Varietyword} from '../src/fx/vk/varietyword';
import {Stampword} from '../src/fx/vk/stampword';
import {Cornerstack} from '../src/fx/vk/cornerstack';
import {Chatbubble} from '../src/fx/vk/chatbubble';
import {Speedline} from '../src/fx/vk/speedline';
import {Barwipe} from '../src/fx/vk/barwipe';
import {Stickernote} from '../src/fx/vk/stickernote';
import {Notecard} from '../src/fx/vk/notecard';
import {Blockhook} from '../src/fx/vk/blockhook';
import {Pricetag} from '../src/fx/vk/pricetag';
import {Verttag} from '../src/fx/vk/verttag';
import {Hotcorner, Yellowtop, Hookline, Idplate, Prodcorner} from '../src/fx/vk/adpack';
import {Feedtitle, Feedpill, Feedtape, Feedbeads, Feedpanel, Feedbadge} from '../src/fx/vk/feedkit';
//硬广大字卡后期套（18 件，双舞台都挂：同 J212/J226 口径，防混合工单静默丢件）
import {Topcard, Vertlabel, Banner, Rushpop, Tinysub, Timecard, Pipface,
        Topclaim, Nameplate, Yellowbar, Yellowsun, Whitepill, Softpatch, Prodbanner,
        Jtext, Jbar, Jribbon, Jdisc} from '../src/fx/vk/hardadkit';
//滤镜叠层件（vk-261010-1641-4b6f 升公共库：双舞台都挂，J226 口径）
import {Overlay} from '../src/vkfilters';
//TikTok/海外族（c11_tiktok；双舞台同挂）
import {Tktext} from '../src/fx/vk/tktext';
import {Tkcaption} from '../src/fx/vk/tkcaption';
import {Boldword} from '../src/fx/vk/boldword';
import {Tkreply} from '../src/fx/vk/tkreply';
import {Tkcta} from '../src/fx/vk/tkcta';
import {Tkfeed} from '../src/fx/vk/tkfeed';
import {Tkbadge} from '../src/fx/vk/tkbadge';
import {Tkrank} from '../src/fx/vk/tkrank';
import {Tkprice} from '../src/fx/vk/tkprice';
import {Tkcart} from '../src/fx/vk/tkcart';
import {TopBanner, GrabBand, LeftLabel, Stack, EndTitle, PName} from '../src/fx/vk/pmkit';
import {CyanText, CyanBar, CyanCard, Intro} from '../src/fx/vk/pmcyan';
import {DrTitle, DrName, DrTime, DrNext, DrMark, DrCorner} from '../src/fx/vk/drama';

// 与 J061FullEdit 同一 FULL 集合（全屏遮挡 kind）：
const FULL = new Set(['broll', 'chapter', 'doc', 'quote', 'docscroll', 'datahalo', 'pathcards', 'loop',
  'timeline', 'oldpipeline', 'catalog', 'fatigue', 'draftfields', 'exec', 'dualreward', 'feat4',
  'rubric45', 'balanced', 'trainorder', 'abtable', 'takeaways', 'headline', 'goldbevelhook', 'hooktitle']);

// 原版 Font 组件（J0411 = NotoSansSC-Bold.otf —— 特效字体的唯一真源，字体名映射走 VKFX_STATIC）：
const Font = () => <style>{`@font-face{font-family:J0411;src:url('${staticFile('fonts/NotoSansSC-Bold.otf')}')}@font-face{font-family:NotoSansSC;src:url('${staticFile('fonts/NotoSansSC-Bold.otf')}')}*{box-sizing:border-box}`}</style>;

const ASSETS: Record<string, React.ComponentType<any>> = {
  chapter: ChapterCard,
  broll: Broll48,
  wordpop: WordPop48,
  glitchflash: GlitchFlash48,
  filter: Overlay,   //滤镜叠层件（c10_filter 类；自包含组件只读扁平事件）
  ringpulse: RingPulse48,
  goldbevelhook: HookTitle48,   //由 hooktitle 改名（通用名害 agent 误选；样式实为 J048 金 3D bevel）
  hooktitle: HookTitle48,       // 旧名兼容：j061gt/原版 manifest 转换的事件仍用旧名
  doc: DocCard,
  quote: QuoteCard,
  docscroll: DocScroll,
  halochips: HaloChips,
  datahalo: DataHalo,
  cameraman: CameramanCard,
  catalog: CatalogCards,
  float: FloatCard,
  exec: ExecPipeline,
  dualreward: DualReward,
  balanced: BalancedExposure,
  pathcards: PathCards,
  loop: LoopCard48,
  abtable: ABTable,
  takeaways: Takeaways3,
  //双引擎补齐（J226 口径：两舞台都支持的 kind 必须都挂，混合工单防静默丢弃）：
  emphhook: Emphhook,     //由 pointcard 改名（旧名 ALIASES 兼容）；补挂 legacy 舞台（原只挂 VK，混合工单静默丢，J226 同类隐患）
  pointcard: Emphhook,    // 旧名兼容：旧工单/样本 kind='pointcard' 事件仍落本表
  dashmark: Dashmark,
  checkcard: Checkcard,
  //扩库 10 件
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
  verttag: Verttag,
  hotcorner: Hotcorner, yellowtop: Yellowtop, hookline: Hookline, idplate: Idplate, prodcorner: Prodcorner,
  feedtitle: Feedtitle, feedpill: Feedpill, feedtape: Feedtape, feedbeads: Feedbeads, feedpanel: Feedpanel, feedbadge: Feedbadge,
  //硬广大字卡后期套（18 件）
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
  jdisc: Jdisc,   //标准件（与 VK_ASSETS 双舞台同挂）
  //资产开发：左下 MUSE「AI生成」logo（自包含：只读扁平事件 data，两舞台同挂防混合工单丢件）
  ai_banner_muse: AiBannerMuse48,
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
  pmendtitle: EndTitle, pmname: PName,
  pmtext: CyanText, pmbar: CyanBar, pmcard: CyanCard, pmintro: Intro,
  drtitle: DrTitle, drname: DrName, drtime: DrTime, drnext: DrNext, drmark: DrMark, drcorner: DrCorner,
};

export const ClassicFX: React.FC<{
  tl: any;
  jobFx?: Record<string, React.ComponentType<any>>;   // 工单级自定义特效（vk-job-fx alias）
  jobFull?: string[];                                  // 其中全屏件（压暗跟随）
}> = ({tl, jobFx, jobFull}) => (
  <FXStage
    tl={tl}
    assets={{...ASSETS, ...(jobFx || {})}}
    opts={{
      fullKinds: new Set([...FULL, ...(jobFull || [])]),
      fullBg: '#060A13',
      brollBg: '#0B0907',
      ambient: 'linear-gradient(180deg,rgba(6,10,19,.30),transparent 27%,transparent 72%,rgba(6,10,19,.55))',
      chapterFadeIn: tl.chapterFadeIn ?? 8,   //缺省 8 帧；数据层 vkfx_chapterFadeIn 可覆写（legacy/GT 对齐设 0 = 原版硬切）
      tail: {frames: 6, opacity: 0.16, bg: '#060A13'},
      fontNode: <Font />,
      rootStyle: {fontFamily: 'J0411', color: '#F0E9D8'},
    }}
    extra={{
      goldbevelhook: (_e, tl2) => <HookPip48 tl={tl2} />,   // 开场 PIP（Sequence 局部帧域内，同原版）
      hooktitle: (_e, tl2) => <HookPip48 tl={tl2} />,       // 旧名兼容（同上）
    }}
    extraFull={{
      broll: (_e, tl2) => <BrollPip48 tl={tl2} />,      // b-roll 期间人在场（原版 <Host pip/>，HUD 级）
    }}
    hud={{progressrail: ProgressRail48, watermark: Watermark48, subtitle: CaptionTrack}}
  />
);
