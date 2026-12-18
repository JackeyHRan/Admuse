// 字幕样式汇总：id → STYLE。样式名单、说明与展示范围在 videokit/substyles.py 的 STYLES 表，
// 这里只做「id ↔ 样式文件」的配对，两边对不上会由 tests 与 vk doc 的加载校验当场报错。
// 新增样式：在 substyles/ 下新建 <id>.ts（导出 STYLE），这里加一行 import 和一对配对。
import type {SubStyle} from './base';
import * as feed from './feed';
import * as feedYellow from './feed_yellow';
import * as feedBurst from './feed_burst';
import * as feedBurstFlame from './feed_burst_flame';
import * as pillWhite from './pill_white';
import * as pillYellow from './pill_yellow';
import * as karaokeGlow from './karaoke_glow';
import * as karaokeSoft from './karaoke_soft';
import * as neonGreen from './neon_green';
import * as strokeShadow from './stroke_shadow';
import * as stroke from './stroke';
import * as strokeHard from './stroke_hard';
import * as plate from './plate';
import * as pill from './pill';
import * as gold from './gold';
import * as plain from './plain';

const MODULES:[string, {STYLE:SubStyle}][]=[
  ['feed', feed], ['feed_yellow', feedYellow], ['feed_burst', feedBurst],
  ['feed_burst_flame', feedBurstFlame], ['pill_white', pillWhite], ['pill_yellow', pillYellow],
  ['karaoke_glow', karaokeGlow], ['karaoke_soft', karaokeSoft], ['neon_green', neonGreen],
  ['stroke_shadow', strokeShadow], ['stroke', stroke], ['stroke_hard', strokeHard],
  ['plate', plate], ['pill', pill], ['gold', gold], ['plain', plain]];

export const STYLES:Record<string,SubStyle>=Object.fromEntries(
  MODULES.map(([id, m])=>[id, m.STYLE]));
