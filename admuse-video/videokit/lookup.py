"""videokit.lookup —— 资产库检索（data/library.db 四表）"""
from __future__ import annotations

import heapq
import json
import os
import re
import sqlite3
import time
from contextlib import closing
from datetime import date, timedelta
from functools import cache
from pathlib import Path

# ── 连接与工具 ────────────────────────────────────────────────────────────

def connect(db_path: Path) -> sqlite3.Connection:
    """只读连接（检索工具不该有写权限）。"""
    if not Path(db_path).exists():
        raise SystemExit(f'资产库不存在：{db_path}')
    con = sqlite3.connect(f'file:{Path(db_path).resolve()}?mode=ro', uri=True)
    con.row_factory = sqlite3.Row
    return con


def resolve_path(root: Path, raw: str | None) -> tuple[str, bool | None]:
    """库里的路径（相对/绝对/http URL 混存）→ 可用路径 + 存在性（URL 返 None=远程）。"""
    if not raw:
        return '-', False
    if raw.startswith(('http://', 'https://')):
        return raw, None
    p = Path(raw)
    if not p.is_absolute():
        p = root / p
    p = p.resolve()
    return str(p), p.exists()


def _mark(ok: bool | None, missing: str = '✗缺 ') -> str:
    return '🌐 ' if ok is None else ('  ' if ok else missing)


def _col(r, name, default=None):
    """sqlite3.Row / dict 统一取列（新列在老库上缺失时给默认值）。"""
    try:
        return r[name]
    except (KeyError, IndexError, TypeError):
        return r[name] if name in r.keys() else default


def _infer_image_kind(path: str) -> str:
    """商品图类推断（kind 缺省时兜底）：主图/轮播 → 轮播图（channels_store_primary_imgs 组），
    详情 → 详情图（product_detail_image_urls），其余 → 其他。"""
    base = re.split(r'[\\/]', str(path))[-1]
    if '主图' in base or '轮播' in base:
        return '轮播图'
    return '详情图' if '详情' in base else '其他'


def parse_other_images(raw: str | None) -> list[dict]:
    """products.other_images → [{file, kind}]（kind=轮播图/详情图/其他，商品图按来源分类）。

    项为路径串或 {"file", "kind"} 对象，kind 缺省按文件名推断；非 JSON 时整串当一项。"""
    if not raw:
        return []
    try:
        v = json.loads(raw)
    except Exception:
        v = [raw]
    if not isinstance(v, list):
        v = [v]
    out = []
    for x in v:
        f = str((x.get('file') if isinstance(x, dict) else x) or '').strip()
        if not f:
            continue
        kind = str(x.get('kind') or '').strip() if isinstance(x, dict) else ''
        out.append({'file': f, 'kind': kind or _infer_image_kind(f)})
    return out


def _resolve_others(raw: str | None, root: Path) -> list[dict]:
    return [{'file': resolve_path(root, o['file'])[0], 'kind': o['kind']}
            for o in parse_other_images(raw)]


def _others_brief(others: list[dict], per_kind: int = 2) -> str:
    """其余图按类汇总一行：轮播图 N张: a | b +X张　详情图 M张: …（render_products 用）。"""
    parts, truncated = [], False
    kinds: list[str] = []
    for o in others:
        k = o.get('kind') or '其他'
        if k not in kinds:
            kinds.append(k)
    for kind in kinds:
        grp = [o['file'] for o in others if o.get('kind') == kind]
        if not grp:
            continue
        prev = ' | '.join(clip(f, 56) for f in grp[:per_kind])
        if len(grp) > per_kind:
            prev += f' +{len(grp) - per_kind}张'
            truncated = True
        parts.append(f'{kind}{len(grp)}张: {prev}')
    if not parts:
        return ''
    return '　'.join(parts) + ('　（--get 列全）' if truncated else '')


def clip(text: str | None, n: int) -> str:
    t = re.sub(r'\s+', ' ', (text or '')).strip()
    return t if len(t) <= n else t[:n] + '…'


def _terms_hit(terms: list[str], fields: list[str]) -> int:
    """命中关键词数（多关键词 OR，命中越多越靠前）。"""
    hay = ''.join((f or '').lower() for f in fields)
    return sum(1 for t in terms if t.lower() in hay)


# ── 音效 ─────────────────────────────────────────────────────────────────

SFX_SEARCH_FIELDS = ('name', 'description', 'category', 'tags')


def search_sfx(con, root: Path, terms: list[str], *, category: str | None = None,
               limit: int = 12) -> list[dict]:
    where, args = [], []
    if category:
        where.append('category LIKE ?')
        args.append(f'%{category}%')
    rows = con.execute(
        f"SELECT * FROM sfx_files{' WHERE ' + ' AND '.join(where) if where else ''}", args
    ).fetchall()
    out = []
    for r in rows:
        hit = _terms_hit(terms, [r[f] for f in SFX_SEARCH_FIELDS])
        if terms and not hit:
            continue
        path, ok = resolve_path(root, r['file_path'])
        out.append({'hit': hit, 'sfx_id': r['sfx_id'], 'name': r['name'],
                    'category': r['category'], 'duration': r['duration'],
                    'description': r['description'],
                    'path': path, 'exists': ok, 'db': dict(r)})
    out.sort(key=lambda x: (-x['hit'], x['sfx_id']))
    return out[:limit]


def _sfx_family(name: str) -> str:
    """音效名归族：去掉尾部编号后缀（footstep_carpet_000 → footstep_carpet）。

    599 条音效归并后 ~165 族——清单视图按族展示才有可读性，逐条平铺没人看。
    """
    s = re.sub(r'[\_\-]?\d{1,4}$', '', (name or '').strip())
    return s or name


def sfx_overview(con) -> list[str]:
    """音效清单（无关键词时）：按类归族全量展示——一次调用拿到全库结构。"""
    fams: dict[str, dict[str, int]] = {}
    for r in con.execute('SELECT category, name FROM sfx_files'):
        fams.setdefault(r['category'], {})
        f = _sfx_family(r['name'])
        fams[r['category']][f] = fams[r['category']].get(f, 0) + 1
    lines = ['音效库全量清单（按类归族：族名×变体数；取文件路径用 --get <sfx_id>，'
             '按词搜用 vk lookup sfx <词>）']
    for c, f in sorted(fams.items(), key=lambda x: -sum(x[1].values())):
        body = ' / '.join(f'{k}×{v}' if v > 1 else k for k, v in sorted(f.items()))
        lines.append(f"  {c:<9} {sum(f.values()):>3}条/{len(f):>2}族　{body}")
    return lines


def render_sfx(rows: list[dict]) -> list[str]:
    lines = []
    for r in rows:
        flag = _mark(r['exists'])
        lines.append(f"{flag}{r['sfx_id']:<28} {r['duration'] or 0:>5.1f}s {r['category']:<8}"
                     f" {clip(r['name'], 24):<26} {clip(r['description'], 40)}")
        lines.append(f"    {r['path']}")
    return lines


# ── BGM ──────────────────────────────────────────────────────────────────

BGM_STARTER = Path(__file__).with_name('bgm_starter.json')
BGM_SEARCH_FIELDS = ('name', 'description', 'mood', 'artist', 'tags')


def _has_table(con: sqlite3.Connection | None, name: str) -> bool:
    return con is not None and con.execute(
        "SELECT 1 FROM sqlite_master WHERE name = ? AND type IN ('table', 'view')",
        (name,),
    ).fetchone() is not None


@cache
def _starter_bgm_rows() -> tuple[tuple, ...]:
    entries = json.loads(BGM_STARTER.read_text(encoding='utf-8'))
    return tuple(
        (entry['bgm_id'], entry['name'], entry['mood'], entry['duration'],
         json.dumps(entry['tags'], ensure_ascii=False), entry['source_url'], entry['source_url'])
        for entry in entries
    )


def connect_bgm(root: Path) -> sqlite3.Connection:
    """Open an existing collection or initialize the bundled catalogue in memory."""
    from .host import library_root

    db = library_root(Path(root)) / 'data' / 'library.db'
    if db.is_file():
        con = connect(db)
        try:
            if _has_table(con, 'bgm_files') and con.execute('SELECT 1 FROM bgm_files LIMIT 1').fetchone():
                return con
        except sqlite3.Error:
            con.close()
            raise
        con.close()

    con = sqlite3.connect(':memory:')
    try:
        con.row_factory = sqlite3.Row
        con.execute("""
            CREATE TABLE bgm_files (
                bgm_id TEXT PRIMARY KEY, name TEXT NOT NULL, mood TEXT NOT NULL,
                duration REAL NOT NULL, tags TEXT NOT NULL, source_url TEXT NOT NULL,
                file_path TEXT NOT NULL, description TEXT DEFAULT '', artist TEXT DEFAULT '',
                source TEXT DEFAULT '', license TEXT DEFAULT '',
                gen_model TEXT DEFAULT '', meta_info TEXT DEFAULT ''
            )
        """)
        con.executemany("""
            INSERT INTO bgm_files (bgm_id, name, mood, duration, tags, source_url, file_path)
            VALUES (?, ?, ?, ?, ?, ?, ?)
        """, _starter_bgm_rows())
        con.commit()
        con.execute('PRAGMA query_only = ON')
        return con
    except BaseException:
        con.close()
        raise


def bgm_url(row) -> str | None:
    """The database's remote audio URL is authoritative; local MP3s are not inputs."""
    for field in ('source_url', 'file_path', 'remote_url'):
        value = str(_col(row, field) or '')
        if value.startswith(('http://', 'https://')):
            return value
    return None


def resolve_sfx_id(sfx_id: str, root: Path) -> str | None:
    """音效库登记 ID（vk lookup sfx 返回的 sfx_id）→ 相对仓库根的文件路径；不是登记 ID 返回 None。"""
    db = Path(root) / 'data' / 'library.db'
    if not sfx_id or '/' in sfx_id or '.' in sfx_id or not db.exists():
        return None
    con = connect(db)
    try:
        row = con.execute('SELECT file_path FROM sfx_files WHERE sfx_id = ?', (sfx_id,)).fetchone()
    finally:
        con.close()
    return row['file_path'] if row else None


def resolve_bgm_id(bgm_id: str, root: Path) -> str | None:
    """Resolve a BGM ID or legacy file name with retries for a busy library."""
    last: Exception | None = None
    for _ in range(3):
        try:
            with closing(connect_bgm(root)) as con:
                row = con.execute('SELECT * FROM bgm_files WHERE bgm_id = ?', (bgm_id,)).fetchone()
                if row is None:
                    name = Path(bgm_id).name
                    matches = [item for item in con.execute('SELECT * FROM bgm_files')
                               if str(_col(item, 'file_path') or '') == bgm_id
                               or Path(str(_col(item, 'file_path') or bgm_url(item) or '')).name == name]
                    row = matches[0] if len(matches) == 1 else None
            return bgm_url(row) if row else None
        except (OSError, sqlite3.Error) as e:
            last = e
            time.sleep(0.25)
    raise RuntimeError(f'BGM 资产库暂时不可读（{root}：{last}），请稍后重试')


def search_bgm(con, root: Path, terms: list[str], *, mood: str | None = None,
               min_dur: float | None = None, max_dur: float | None = None,
               limit: int = 12) -> list[dict]:
    where, args = [], []
    if mood:
        where.append('mood LIKE ?')
        args.append(f'%{mood}%')
    if min_dur is not None:
        where.append('duration >= ?')
        args.append(min_dur)
    if max_dur is not None:
        where.append('duration <= ?')
        args.append(max_dur)
    rows = con.execute(
        f"SELECT * FROM bgm_files{' WHERE ' + ' AND '.join(where) if where else ''}", args
    ).fetchall()
    out = []
    for r in rows:
        hit = _terms_hit(terms, [_col(r, field) for field in BGM_SEARCH_FIELDS])
        if terms and not hit:
            continue
        path, ok = resolve_path(root, bgm_url(r))
        out.append({'hit': hit, 'bgm_id': r['bgm_id'], 'name': r['name'], 'mood': r['mood'],
                    'artist': _col(r, 'artist'), 'duration': r['duration'],
                    'description': _col(r, 'description'), 'license': _col(r, 'license'),
                    'path': path, 'exists': ok, 'db': dict(r)})
    out.sort(key=lambda x: (-x['hit'], x['duration'] or 0))
    return out[:limit]


def render_bgm(rows: list[dict]) -> list[str]:
    lines = []
    for r in rows:
        flag = _mark(r['exists'])
        lines.append(f"{flag}{r['bgm_id']:<26} {r['duration'] or 0:>6.1f}s {clip(r['mood'], 20):<22}"
                     f" {clip(r['name'], 24):<26} {clip(r['description'], 34)}")
        # 路径不逐条打：230 条前缀全相同（<root>/assets/bgm/），清单纯浪费；
        # 画布文件写 bgm_id 由 compile 解析，要文件路径走 --get（render_full 全字段）
    return lines


# ── 热点（库 = assets/trends/hotspots.db，采集管线在 assets/trends/pipeline/）──

def hot_db(root: Path) -> Path:
    return root / 'assets' / 'trends' / 'hotspots.db'

TOPIC_SEARCH_FIELDS = ('canonical_title', 'alias_titles', 'description')

PLATFORM_WEIGHT = {
    'douyin': 1.0, 'weibo': 0.97,       # 抖音/微博：商业投放价值最高
    'baidu': 0.95, 'toutiao': 0.95,
    'xiaohongshu': 0.92, 'bilibili': 0.88,
    'zhihu': 0.85, 'hupu': 0.85,
    'tiktok': 0.7,                      # 海外音频榜：面向出海单，不与国内词条争榜
    'douban': 0.5,
    '36kr': 0.7, 'ithome': 0.7, 'sspai': 0.7, 'thepaper': 0.7,   # 资讯类
}
PLATFORM_WEIGHT_ZH = {
    '抖音': 1.0, '微博': 0.97,
    '百度': 0.95, '头条': 0.95,
    '小红书': 0.92, 'B站': 0.88,
    '知乎': 0.85, '虎扑': 0.85,
    'TikTok': 0.7,
    '豆瓣': 0.5,
    '36氪': 0.7, 'IT之家': 0.7, '澎湃': 0.7, '少数派': 0.7,
}
LIVE_HALF_LIFE_DAYS = 1.0   # 实时度半衰期：每隔 1 天未被再次匹配上，权重减半


def _plat_weight(platforms: str | None) -> float:
    """话题的最高平台权重（platforms 形如 抖音/微博；多平台取 max）"""
    ws = []
    for p in filter(None, (platforms or '').split('/')):
        p = p.strip()
        w = PLATFORM_WEIGHT_ZH.get(p)
        if w is None:
            pl = p.lower()
            w = next((v for k, v in PLATFORM_WEIGHT.items()
                      if pl.startswith(k) or k in pl), 0.5)
        ws.append(w)
    return max(ws or [0.5])


def live_score(rec: dict, latest: str | None) -> float:
    """源内位次百分位 × 平台权重 × 时间衰减（半衰期 LIVE_HALF_LIFE_DAYS 天）。"""
    import math
    w = _plat_weight(rec.get('platforms'))
    rec_d = rec.get('collect_date')
    rec_f = 1.0
    if rec_d and latest:
        try:
            days = max((date.fromisoformat(latest) - date.fromisoformat(rec_d)).days, 0)
            rec_f = 0.5 ** (days / LIVE_HALF_LIFE_DAYS)
        except ValueError:
            pass
    hp = rec.get('hot_pct')
    hp = 0.5 if hp is None else max(0.0, min(float(hp), 1.0))
    return round(hp * w * rec_f, 3)


def search_topics(con, root: Path, terms: list[str], *, verdicts: list[str] | None = None,
                  fresh_days: int | None = None, include_blocked: bool = False,
                  platform: str | None = None, tag: str | None = None,
                  entry_type: str | None = None, collect_date: str | None = None,
                  order: str = 'live', limit: int = 12) -> list[dict]:
    where, args = [], []
    if not include_blocked:
        where.append("(blocked_reason IS NULL OR blocked_reason='')")
    if verdicts:
        where.append(f"ad_verdict IN ({','.join('?' * len(verdicts))})")
        args += verdicts
    if fresh_days:
        cutoff = (date.today() - timedelta(days=fresh_days)).isoformat()
        where.append('collect_date >= ?')
        args.append(cutoff)
    if platform:
        where.append('platforms LIKE ?')
        args.append(f'%{platform}%')
    if tag:
        where.append('ad_tags LIKE ?')
        args.append(f'%{tag}%')
    if entry_type:
        where.append('entry_type = ?')
        args.append(entry_type)
    if collect_date:
        where.append('collect_date = ?')
        args.append(collect_date)
    rows = con.execute(
        f"SELECT * FROM topics{' WHERE ' + ' AND '.join(where) if where else ''}", args
    ).fetchall()
    out = []
    for r in rows:
        hit = _terms_hit(terms, [r[f] for f in TOPIC_SEARCH_FIELDS])
        if terms and not hit:
            continue
        out.append({'hit': hit, 'topic_id': r['topic_id'], 'collect_date': r['collect_date'],
                    'title': r['canonical_title'], 'platforms': r['platforms'],
                    'entry_type': r['entry_type'], 'tags': r['ad_tags'],
                    'hot_value': r['max_hot_value'], 'hot_pct': r['hot_percentile'],
                    'resonance': r['resonance_score'], 'ad_score': r['ad_score'],
                    'verdict': r['ad_verdict'],
                    'description': r['description'], 'blocked': r['blocked_reason'],
                    'best_url': r['best_url'], 'db': dict(r)})
    if order == 'live':
        latest = con.execute('SELECT MAX(collect_date) FROM topics').fetchone()[0]
        for x in out:
            x['live'] = live_score(x, latest)
        out.sort(key=lambda x: (-x['hit'], -x['live'], -(x['hot_value'] or 0), -(x['ad_score'] or 0)))
    elif order == 'hot':
        out.sort(key=lambda x: (-x['hit'], -(x['hot_pct'] or 0), -(x['resonance'] or 0)))
    elif order == 'ad':
        out.sort(key=lambda x: (-x['hit'], -(x['ad_score'] or 0), -(x['hot_pct'] or 0)))
    else:   # resonance
        out.sort(key=lambda x: (-x['hit'], -(x['resonance'] or 0), -(x['hot_pct'] or 0)))
    return out[:limit]


def render_topics(rows: list[dict]) -> list[str]:
    lines = []
    for r in rows:
        hv = r['hot_value']
        hv_s = f'{hv / 10000:.0f}万' if isinstance(hv, (int, float)) and hv >= 10000 else \
               (f'{hv:.0f}' if isinstance(hv, (int, float)) else '-')
        live = f" live{r['live']:>5}" if 'live' in r else ''
        lines.append(f"#{r['topic_id']:<5} {r['collect_date'] or '?':<11} {r['verdict'] or '?':<4}"
                     f" 热{(r['hot_pct'] or 0):.2f} 广告{(r['ad_score'] or 0):>5.1f}{live}"
                     f" {hv_s:>7}"
                     f" {(r['platforms'] or '')[:12]:<14} {clip(r['title'], 30)}")
        if r.get('tags'):
            lines.append(f"      标签:{clip(r['tags'], 40)}  类型:{r.get('entry_type') or '-'}")
        if r['blocked']:
            lines.append(f"      屏蔽:{clip(r['blocked'], 40)}")
    return lines


# ── 商品 ─────────────────────────────────────────────────────────────────

def topic_view(r: dict, root: Path | None = None) -> dict:
    """topics 原始行 → 检索视图（--get 单条用；search_topics 内部也走这个形状）。"""
    return {'hit': 1, 'topic_id': r['topic_id'], 'collect_date': r['collect_date'],
            'title': r['canonical_title'], 'alias_titles': r['alias_titles'],
            'platforms': r['platforms'], 'entry_type': r.get('entry_type'),
            'tags': r.get('ad_tags'), 'hook_angle': r.get('hook_angle'),
            'hot_value': r['max_hot_value'],
            'hot_pct': r['hot_percentile'], 'resonance': r['resonance_score'],
            'ad_score': r['ad_score'], 'verdict': r['ad_verdict'],
            'description': r['description'],
            'blocked': r['blocked_reason'], 'best_url': r['best_url']}


def _json_val(raw, default):
    if not raw:
        return default
    try:
        return json.loads(raw)
    except Exception:                                        # noqa: BLE001
        return default


def _curated_view(raw, root: Path) -> list[dict]:
    """products.curated_images → [{file, note?, exists}]（客户精选图，仓库相对路径可直引 ImageSpec）。"""
    items = _json_val(raw, [])
    if isinstance(items, dict):
        items = [items]
    out = []
    for x in items or []:
        f = str((x.get('file') if isinstance(x, dict) else x) or '').strip()
        if not f:
            continue
        exists = None if f.startswith(('http://', 'https://')) else (root / f).exists()
        item = {'file': f, 'exists': exists}
        if isinstance(x, dict) and x.get('note'):
            item['note'] = str(x['note'])
        out.append(item)
    return out


def _target_id_of(r) -> str | None:
    """行→营销对象id（登记主档行的存储键就是营销对象id；tasks 底量池行键是历史导入串，
    无营销对象id，推广产品id 走 marketing_asset_id 列）。"""
    raw = _col(r, 'raw_json')
    if isinstance(raw, str):
        raw = _json_val(raw, {})
    if not isinstance(raw, dict):
        raw = {}
    tid = raw.get('marketing_target_id')
    if tid is None and str(_col(r, 'source') or '') != 'tasks' and str(r['product_id']).isdigit():
        tid = r['product_id']
    return str(tid) if tid else None


PRODUCT_SEARCH_FIELDS = ('product_name', 'ams_first_category_name_v2',
                           'ams_second_category_name_v2', 'ams_third_category_name_v2')


MANUAL_KEY_TYPES = ('marketing_asset_id', 'marketing_target_id')


def _cache_rows(con) -> list:
    """商品缓存行（product_cache 双主键）；读取错误不能当作未命中。"""
    return [dict(r) for r in
            con.execute('SELECT * FROM product_cache ORDER BY updated_at DESC').fetchall()]


def _manual_legacy_schema(con) -> bool:
    """只读识别人工配置键；旧目标单键兼容可在全部库离线迁移后移除。"""
    info = list(con.execute('PRAGMA table_info(product_manual)'))
    columns = {r['name'] for r in info}
    primary_key = {r['name']: r['pk'] for r in info if r['pk']}
    fields = {'extra_images', 'extra_info', 'updated_at'}
    if {'key_type', 'key_id', 'advertiser_name', *fields} <= columns:
        if primary_key == {'key_type': 1, 'key_id': 2}:
            return False
    elif not {'key_type', 'key_id'} & columns and {'marketing_target_id', *fields} <= columns:
        if primary_key == {'marketing_target_id': 1}:
            return True
    raise RuntimeError('商品库 product_manual schema 缺失或不兼容：需要 (key_type, key_id) '
                       '复合主键及 advertiser_name/extra_images/extra_info/updated_at；'
                       '请由库维护者先完成离线 schema 初始化或迁移，vk 查询不会建表或改表。')


def _manual_rows(con) -> dict[tuple[str, str], dict]:
    legacy = _manual_legacy_schema(con)
    out = {}
    for row in con.execute('SELECT * FROM product_manual ORDER BY updated_at DESC'):
        r = dict(row)
        if legacy:
            r['key_type'] = 'marketing_target_id'
            r['key_id'] = r.pop('marketing_target_id')
        if r['key_type'] not in MANUAL_KEY_TYPES or not str(r['key_id'] or '').strip():
            raise RuntimeError('商品库 product_manual 配置键无效，请由库维护者修正后重试。')
        r['key_id'] = str(r['key_id'])
        out[(r['key_type'], r['key_id'])] = r
    return out


def _manual_row(con, target_id='', asset_id='', *, manuals=None) -> dict:
    """按真实 ID 取人工配置：资产配置优先，未登记资产时才取目标配置，不合并两条。"""
    refs = (('marketing_asset_id', asset_id), ('marketing_target_id', target_id))
    if not any(str(ref or '').strip() for _, ref in refs):
        return {}
    if manuals is None:
        manuals = _manual_rows(con)
    for key_type, ref in refs:
        row = manuals.get((key_type, str(ref or '').strip()))
        if row is not None:
            return row
    return {}


def _images_of(r: dict) -> tuple[str, list[dict]]:
    """行 → (主图, 图组)。图组元素 {file,url,source}。"""
    try:
        heads = json.loads(r.get('head_images') or '[]') or []
    except Exception:                                     # noqa: BLE001
        heads = []
    from .fetch import PRODUCT_IMAGE_LIMIT, gallery_image_items
    primary = str(r.get('primary_image') or '')
    return primary, gallery_image_items(heads, primary_file=primary,
                                         primary_url=r.get('primary_image_url'))[:PRODUCT_IMAGE_LIMIT - bool(primary)]


def _extra_of(r: dict) -> tuple[list[dict], str]:
    """行 → (人工图, 额外信息)。人工图元素 {file,note?}。"""
    try:
        imgs = json.loads(r.get('extra_images') or '[]') or []
    except Exception:                                     # noqa: BLE001
        imgs = []
    return [x for x in imgs if isinstance(x, dict) and x.get('file')], str(r.get('extra_info') or '')


def _cached_product(r: dict, root: Path, manual: dict) -> dict:
    img, heads = _images_of(r)
    extra, extra_info = _extra_of(manual)
    return {'catalog_id': r.get('catalog_id'),
            'product_outer_id': r.get('product_outer_id'),
            'marketing_target_id': r.get('marketing_target_id'),
            'marketing_asset_id': r.get('marketing_asset_id'),
            'name': r.get('product_name'),
            'price': r.get('price_yuan'),
            'sale_status': r.get('product_sale_status'),
            'sales_volume': r.get('sales_volume'),
            'cate': ' / '.join(str(r.get(k) or '') for k in
                               ('ams_first_category_name_v2', 'ams_second_category_name_v2',
                                'ams_third_category_name_v2') if r.get(k)),
            'image': img, 'image_exists': (root / img).exists() if img else False,
            'head_images': heads,
            'advertiser_name': manual.get('advertiser_name'),
            'extra_images': extra, 'extra_info': extra_info,
            'queried_at': r.get('queried_at'),
            'db': dict(r)}


def _manual_product(manual: dict, root: Path) -> dict:
    """没有缓存的配置只展示自己的真实键，不推测另一类 ID 或商品身份。"""
    imgs, info = _extra_of(manual)
    return {'catalog_id': None, 'product_outer_id': None,
            'marketing_target_id': manual['key_id'] if manual['key_type'] == 'marketing_target_id' else None,
            'marketing_asset_id': manual['key_id'] if manual['key_type'] == 'marketing_asset_id' else None,
            'name': None, 'price': None, 'sale_status': None, 'sales_volume': None,
            'cate': None, 'image': '', 'image_exists': None, 'head_images': [],
            'advertiser_name': manual.get('advertiser_name'),
            'extra_images': _extra_gallery(imgs, root), 'extra_info': info,
            'queried_at': None}


def search_products(con, root: Path, query: str, *, limit: int = 10) -> list[dict]:
    """ID 精确命中优先；否则搜品名、类目、客户简称与人工备注，也发现无缓存配置。"""
    rows = _cache_rows(con)
    manuals = _manual_rows(con)
    q = str(query or '').strip()
    if not q:
        return []
    linked = {(key_type, str(r.get(key_type) or '')) for r in rows for key_type in MANUAL_KEY_TYPES}
    standalone = sorted((r for key, r in manuals.items() if key not in linked),
                        key=lambda r: MANUAL_KEY_TYPES.index(r['key_type']))
    entries = [(r, _manual_row(con, r.get('marketing_target_id'), r.get('marketing_asset_id'),
                              manuals=manuals)) for r in rows]
    exact = [(r, m) for r, m in entries if q in (
        str(r.get('marketing_asset_id') or ''), str(r.get('marketing_target_id') or ''),
        str(r.get('catalog_id') or ''), str(r.get('product_outer_id') or ''))]
    exact += [(None, m) for m in standalone if q == m['key_id']]
    if exact:
        picked = exact
    else:
        picked = [(r, m) for r, m in entries if q.lower() in ' '.join(
            [str(r.get(k) or '') for k in PRODUCT_SEARCH_FIELDS] +
            [str(m.get(k) or '') for k in ('advertiser_name', 'extra_info')]).lower()]
        picked += [(None, m) for m in standalone if q.lower() in ' '.join(
            str(m.get(k) or '') for k in ('key_id', 'advertiser_name', 'extra_info')).lower()]
    return [_cached_product(r, root, m) if r is not None else _manual_product(m, root)
            for r, m in picked[:limit]]


def _product_ids(r: dict) -> str:
    """商品按来源 ID 两段展示，不拼复合键。"""
    return f"catalog_id:{r.get('catalog_id') or '-'} product_outer_id:{r.get('product_outer_id') or '-'}"


def _extra_gallery(extra: list[dict], root: Path) -> list[dict]:
    out = []
    for x in extra:
        f = str(x.get('file') or '')
        item = {'file': f, 'exists': None if f.startswith(('http://', 'https://')) else (root / f).exists()}
        if x.get('note'):
            item['note'] = str(x['note'])
        out.append(item)
    return out


def render_products(rows: list[dict]) -> list[str]:
    lines = []
    for r in rows:
        flag = _mark(r['image_exists'], missing='✗图缺 ')
        lines.append(f"{flag}{_product_ids(r)}")
        lines.append(f"    名称:{clip(str(r['name'] or ''), 40)}　marketing_target_id:{r.get('marketing_target_id') or '-'}"
                     f"　marketing_asset_id:{r.get('marketing_asset_id') or '-'}")
        lines.append(f"    类目:{clip(r['cate'], 44)}")
        if r.get('advertiser_name'):
            lines.append(f"    客户简称:{clip(r['advertiser_name'], 40)}")
        if r.get('price') not in (None, ''):
            lines.append(f"    价格:{r['price']}元　在架:{r.get('sale_status') or '-'}　销量:{r.get('sales_volume') or '-'}")
        lines.append(f"    主图:{r['image']}")
        heads = r.get('head_images') or []
        if heads:
            lines.append(f"    图组({len(heads)}张，按来源):" + _others_brief(
                [{'file': h.get('file'), 'kind': h.get('source')} for h in heads]))
        if r.get('extra_images'):
            lines.append("    人工图:" + _others_brief(
                [{'file': x.get('file'), 'kind': x.get('note')} for x in r['extra_images']]))
        if r.get('extra_info'):
            lines.append("    额外信息(广告主, 最高优先):" + clip(r['extra_info'], 80))
    return lines


def product_view(r: dict, root: Path) -> dict:
    """商品缓存行（或检索视图）→ --get 单条视图；图路径保持仓库相对路径。"""
    img = str(r.get('image') or '')
    return {'catalog_id': r.get('catalog_id'), 'product_outer_id': r.get('product_outer_id'),
            'marketing_target_id': r.get('marketing_target_id'),
            'marketing_asset_id': r.get('marketing_asset_id'),
            'name': r.get('name'),
            'price': r.get('price'), 'sale_status': r.get('sale_status'),
            'sales_volume': r.get('sales_volume'), 'cate': r.get('cate'),
            'image': img, 'image_exists': (root / img).exists() if img else r.get('image_exists', False),
            'head_images': r.get('head_images') or [],
            'advertiser_name': r.get('advertiser_name'),
            'extra_images': r.get('extra_images') or [], 'extra_info': r.get('extra_info') or '',
            'queried_at': r.get('queried_at')}


def render_product_full(r: dict) -> list[str]:
    """商品 --get 全字段：主图 / 图组（按来源）/ 人工图 / 额外信息。"""
    lines = []
    for k, v in r.items():
        if k in ('image', 'image_exists', 'head_images', 'extra_images', 'extra_info', 'db'):
            continue
        if v in (None, ''):
            continue
        lines.append(f'{k:<22} ' + clip(str(v), 160))
    lines.append('─' * 46)
    flag = '' if r.get('image_exists') is not False else '　✗缺'
    lines.append(f"主图(商品卡/浮卡素材): {r.get('image')}{flag}")
    from .fetch import PRODUCT_IMAGE_LIMIT, gallery_image_items
    heads = gallery_image_items(r.get('head_images'), primary_file=r.get('image'),
                                primary_url=r.get('primary_image_url'))[:PRODUCT_IMAGE_LIMIT - bool(r.get('image'))]
    lines.append(f'图组({len(heads)}张，source=channels_store 轮播 / detail 详情 / request 请求):')
    for h in heads:
        lines.append(f"    [{h.get('source') or '其他'}] {h.get('file')}")
    extra = r.get('extra_images') or []
    if extra:
        lines.append(f'人工上传图({len(extra)}张，最高优先级，视频生成/浮卡优先用这组):')
        for x in extra:
            flag = '' if x.get('exists') is not False else '　✗缺'
            note = f"　（{x['note']}）" if x.get('note') else ''
            lines.append(f"    {x['file']}{flag}{note}")
    if r.get('extra_info'):
        text = '；'.join(s.strip() for s in str(r['extra_info']).splitlines() if s.strip())
        lines.append('额外信息(广告主备注, 最高优先): ' + clip(text, 300))
    return lines


def library_product(root: Path, product_ref: str | int, *, key_type: str = '') -> dict | None:
    """只读商品库：空 key_type 自由搜索；显式类型只精确匹配该类 ID。
    缓存行附资产优先的人工配置；无缓存只取同类型配置，不把资产 ID 当目标 ID。
    库不存在或未命中返回 None，schema/读取错误向调用方报告，不运行 DDL。"""
    if key_type and key_type not in MANUAL_KEY_TYPES:
        raise ValueError(f'商品查询 key_type 只支持 {", ".join(MANUAL_KEY_TYPES)} 或空串')
    root = Path(root)
    ref = str(product_ref).strip()
    db = root / 'data' / 'library.db'
    if not db.exists():
        return None
    con = connect(db)
    try:
        if not key_type:
            rows = search_products(con, root, ref, limit=1)
            return product_view(rows[0], root) if rows else None
        row = con.execute(f'SELECT * FROM product_cache WHERE {key_type}=? '
                          'ORDER BY updated_at DESC LIMIT 1', (ref,)).fetchone()
        if row is not None:
            r = dict(row)
            manual = _manual_row(con, r.get('marketing_target_id'), r.get('marketing_asset_id'))
            return product_view(_cached_product(r, root, manual), root)
        manual = _manual_row(con, target_id=ref if key_type == 'marketing_target_id' else '',
                             asset_id=ref if key_type == 'marketing_asset_id' else '')
        return _manual_product(manual, root) if manual else None
    finally:
        con.close()



def render_library_product(r: dict) -> list[str]:
    """商品库登记行 → 缓存资料段；登记本身不证明推广产品与历史广告的关联。"""
    lines = ['📦 以下是库内商品资料；推广产品 ID 是否匹配、是否有历史广告，以本次核验为准。']
    lines += render_product_full(r)
    return lines


# ── 字体（包内标准字体与工作区扩展，文件型不碰 db） ──

FONT_META: dict[str, tuple[str, str]] = {
    # 文件名: (font-family 别名, 用途) —— 展示字由各工单 tsx 自定 family 常量（如 F_TITLE）
    'NotoSansSC.ttf': ('VKSans', 'VK 通道默认中文字体（doctor 自检对象）'),
    'NotoSansSC-Bold.otf': ('NotoSansSC', '中文特效/花字默认 Bold'),
    'SourceHanSerifSC-Bold.otf': ('SourceHanSerifSC', '思源宋体 Bold（标题/大字）'),
    'SourceHanSansSC-Heavy.otf': ('SourceHanSansSC', '思源黑体 Heavy（默认字幕、大字/数字）'),
    'MaShanZheng-Regular.ttf': ('MaShanZheng', '马善政毛笔楷书（手写感）'),
    'Inter-VF.ttf': ('Inter', 'Studio 前端 UI 字体（拉丁，可变字重）'),
    'NotoColorEmoji.ttf': ('NotoColorEmoji', 'Emoji 彩色字体'),
    'AlibabaPuHuiTi-3-55-RegularL3.ttf': ('工单自定', '阿里普惠体 Regular（展示字）'),
    'AlibabaPuHuiTi-3-85-Bold.ttf': ('工单自定', '阿里普惠体 Bold（展示字）'),
    'ZCOOLQingKeHuangYou-Regular.ttf': ('工单自定', '站酷庆科黄油体（展示字）'),
    'ZCOOLKuaiLe-Regular.ttf': ('工单自定', '站酷快乐体（展示字）'),
    'ZCOOLXiaoWei-Regular.ttf': ('工单自定', '站酷小薇体（展示字）'),
    'LongCang-Regular.ttf': ('工单自定', '龙藏体（手写）'),
    'SmileySans-Oblique.ttf': ('工单自定', '得意黑（展示字）'),
    # TikTok/海外特效族（fx/vk/tkfonts.tsx 按文件存在挂载，缺文件退 VKSans）
    'TikTokSans-VF.ttf': ('TKSans', 'TikTok Sans 可变字重（TikTok 原生文字贴纸/评论回复）'),
    'Montserrat-VF.ttf': ('TKMont', 'Montserrat 可变字重（CapCut 逐词字幕 Black 900）'),
    'Anton-Regular.ttf': ('TKAnton', 'Anton 窄体超粗（爆款大字/价格）'),
    'LuckiestGuy-Regular.ttf': ('TKLucky', 'Luckiest Guy 卡通超粗（爆款大字，Apache-2.0）'),
    'DelaGothicOne-Regular.ttf': ('TKDela', 'Dela Gothic One 日文超粗（日区テロップ）'),
    'BlackHanSans-Regular.ttf': ('TKHan', 'Black Han Sans 韩文超粗（韩区자막）'),
}


def _font_record(f: Path, zone: str) -> dict:
    fam, use = FONT_META.get(f.name, ('工单自定', ''))
    return {'file': f.name, 'family': fam, 'use': use, 'zone': zone,
            'path': str(f), 'size_kb': f.stat().st_size // 1024}


def search_fonts(root: Path, terms: list[str] | None = None) -> list[dict]:
    """List exactly the files used by the renderer, with workspace overrides."""
    from .fonts import bundled_font_dir, font_files
    bundled = bundled_font_dir()
    out = [_font_record(f, 'standard' if f.parent == bundled else 'workspace')
           for f in font_files(root).values()]
    if terms:
        scored = [(r, _terms_hit(terms, [r['file'], r['family'], r['use']]))
                  for r in out]
        scored = [(r, h) for r, h in scored if h]
        scored.sort(key=lambda x: (-x[1], x[0]['file']))
        return [{**r, 'hit': h} for r, h in scored]
    return out


def render_fonts(rows: list[dict]) -> list[str]:
    lines = []
    for r in rows:
        lines.append(f"{r['file']:<42} {clip(r['family'], 22):<24} {clip(r['use'], 44)}")
    return lines


# ── 样本（samples/index/*.json + samples/canvas/<id>/ 源码，git 跟踪） ──
# 样本源码就是参考真源：样本页展示、Agent 参考与重新渲染用的都是这一份。

def search_samples(terms: list[str] | None = None,
                   tag: str | None = None, fx: str | None = None, *,
                   sample_id: str | None = None, name_or_tag: str | None = None) -> list[dict]:
    """skill 内嵌样本库的清单；路径由 vk 包位置解析，不依赖当前工作区。

    fx=特效 kind 时只留画布源码里用到它的样本（特效开发找集成测试用）。"""
    from . import samples as S
    root = S.skill_root()
    out: list[dict] = []
    for entry in S.load_entries(root):
        if sample_id is not None and str(entry.get('id')) != sample_id:
            continue
        tags = entry.get('tags') or []
        if isinstance(tags, str):
            tags = [t.strip() for t in re.split(r'[;；,，/]', tags) if t.strip()]
        tags = [str(t) for t in tags]
        note = str(entry.get('note') or '')
        name_en = str(entry.get('name_en') or '')
        tags_en = entry.get('tags_en') or []
        tag_keys = {t.casefold() for t in [*tags, *tags_en]}
        if name_or_tag is not None and name_or_tag.strip().casefold() not in tag_keys | {note.casefold(), name_en.casefold()}:
            continue
        if tag and tag.strip().casefold() not in tag_keys:
            continue
        info = S.inspect_entry(root, entry)
        code_path = root / info['code']
        r = {
            'id': info['id'],
            'tags': tags,
            'note': note,
            'name_en': name_en,
            'tags_en': tags_en,
            'created': str(entry.get('created') or ''),
            'code': str(code_path),
            'code_exists': info['code_exists'],
            'files': info['files'],
            'media': info['media'],
            'missing': info.get('missing') or [],
            'job': info['job'],
        }
        if terms and not _terms_hit(terms, [r['id'], note, name_en, r['code'], ' '.join([*tags, *tags_en])]):
            continue
        if fx and not _sample_uses_fx(code_path, fx):
            continue
        out.append(r)
    out.sort(key=lambda r: (r['created'], r['id']), reverse=True)
    return out


def _sample_uses_fx(code: Path, kind: str) -> bool:
    pat = re.compile(rf"""['"]{re.escape(kind)}['"]""")
    for f in code.parent.glob('*'):
        if f.suffix in ('.py', '.jsx', '.tsx'):
            try:
                if pat.search(f.read_text(encoding='utf-8')):
                    return True
            except OSError:
                continue
    return False


def render_samples(rows: list[dict]) -> list[str]:
    lines = []
    for r in rows:
        miss = '' if r['code_exists'] else '  ⚠️主画布缺失'
        tags = '/'.join(r['tags']) if r['tags'] else '—'
        name = ' / '.join(filter(None, (r['name_en'], r['note'])))
        lines.append(f"[{tags}] {clip(name, 96)}{miss}")
    return lines


def render_sample_full(r: dict) -> list[str]:
    lines = [f"名称         {r['note']}", f"标签         {'/'.join(r['tags'])}",
             f"日期         {r['created']}"]
    if r['name_en']:
        lines.append(f"Name         {r['name_en']}")
    if r['tags_en']:
        lines.append(f"Tags         {', '.join(r['tags_en'])}")
    missing = r.get('missing') or []
    if not r.get('code_exists'):
        lines.append('media        主画布缺失，无法检查素材。')
    elif missing:
        shown = '、'.join(missing[:5]) + (' 等' if len(missing) > 5 else '')
        lines.append(f'media        固定素材路径缺少本地文件：{shown}')
    else:
        lines.append('media        未发现缺失的固定素材路径。')
    shots = r.get('shot_media')
    if shots is None:
        if r.get('code_exists'):
            lines.append('镜头         未确认镜头素材，请用 vk check 检查画布。')
    else:
        if shots['missing']:
            refs = '、'.join(f'{sid} ({src})' for sid, src in shots['missing'].items())
            lines.append(f'镜头         找不到镜头素材：{refs}。')
        if shots['pending']:
            lines.append(f"镜头         尚无素材：{'、'.join(shots['pending'])}。"
                         '请提供 source，或用 vk submit 生成并用 vk collect 取回。')
        if shots['remote']:
            lines.append(f"镜头         使用远程素材：{'、'.join(shots['remote'])}（未检查可用性）。")
        if not any(shots.values()):
            lines.append('镜头         未发现缺失的镜头素材；尚未验证编译及其他依赖。')
    lines.append('提示        加 --json 读取 code 指向的画布，将素材引用指向本单文件。')
    return lines


# ── 总览 ─────────────────────────────────────────────────────────────────

def stats(con, hot: sqlite3.Connection | None = None, *, bgm: sqlite3.Connection | None = None) -> list[str]:
    """资产库总览"""
    tcon = hot if hot is not None else con
    bcon = bgm if bgm is not None else con
    groups = (
        ('音效', con, 'sfx_files', [('音效按类别（top10）', 'category', 'n DESC LIMIT 10')]),
        ('BGM', bcon, 'bgm_files', [('BGM 按 mood', 'mood', 'n DESC')]),
        ('热点', tcon, 'topics', [('热点按判定', 'ad_verdict', 'n DESC'),
                                 ('热点采集批次（窗口期核对）', 'collect_date', 'label DESC LIMIT 5')]),
        ('商品', con, 'product_cache', [('商品按一级类目（top10）', 'ams_first_category_name_v2', 'n DESC LIMIT 10')]),
    )
    totals, details = [], []
    for asset, db, table, sections in groups:
        if not _has_table(db, table):
            totals.append(f'{asset} 0')
            continue
        count = db.execute(f'SELECT COUNT(*) FROM {table}').fetchone()[0]
        totals.append(f'{asset} {count}')
        for title, column, order in sections:
            details.append(f'── {title} ──')
            for label, n in db.execute(f'SELECT {column} AS label, COUNT(*) n FROM {table} '
                                       f'GROUP BY {column} ORDER BY {order}'):
                details.append(f"  {clip(label or '(空)', 32):<32} {n}")
    return ['资产库总览 ' + ' ｜ '.join(totals), *details]


# ── 会话 / 工单定位（文件系统探测，绝不扫全树）────────────────────────────
#
# 平铺根 + 分组子目录（api/batch…）两层布局：给定 id 只按
# 「平铺根 → 已知分组 → 未知分组」逐个 stat 候选，命中即返回（常态 ≤6 次 stat，
# 毫秒级）。禁止用 find/rg 遍历：每 stat 一次 ~0.5ms，5000 个目录就是秒级起步。

SESSIONS_REL = Path('production') / 'studio' / 'sessions'
JOBS_REL = Path('production') / 'jobs'
GROUP_HINTS = ('api', 'batch')
_SID_RE = re.compile(r'(?:vk-)?\d{6}-\d{4}-[0-9a-f]{4}|(?:\d{6}-\d{4}-)?[0-9a-f]{12}', re.I)
_JOB_RE = re.compile(r'(?:J\d+(?:[.\-]\w+)?|vk-\d{6}-\d{4}-[0-9a-f]{4}(?:-v\d+)?)', re.I)
_TRANSIENT = {'.trash', '.trash', 'node_modules', '__pycache__'}


class EntryKind:
    SESSION = 'session'
    JOB = 'job'

    @staticmethod
    def base(root: Path, kind: str) -> Path:
        from .host import sessions_root, jobs_root
        return sessions_root(root) if kind == EntryKind.SESSION else jobs_root(root)

    @staticmethod
    def name_ok(kind: str, name: str) -> bool:
        return bool((_SID_RE if kind == EntryKind.SESSION else _JOB_RE).fullmatch(name or ''))


_QUOTES = '\'"`“”‘’「」『』《》<>[]()（）【】，,。:：;；'


def clean_ref(raw: str | None) -> str:
    """用户/AI 给过来的 id：去 URL 尾缀、引号、路径分隔符、目录斜杠。"""
    s = str(raw or '').strip().strip(_QUOTES)
    s = re.sub(r'[?#].*$', '', s)
    s = s.rstrip('/').strip().strip(_QUOTES)
    if s and ('/' in s or '\\' in s):
        s = re.split(r'[\\/]', s)[-1]
    return s


def _group_names(base: Path, kind: str) -> list[str]:
    """base 一级子目录里的分组目录名（纯 readdir，不 stat 子项）。

    已知分组排前面；其余非会话/工单名目录一并当分组候选（历史 EXP-*/实验 等
    自建分组也能命中）。"""
    try:
        names = [n for n in os.listdir(base)
                 if not n.startswith('.') and n not in _TRANSIENT]
    except OSError:
        return []
    known = [g for g in GROUP_HINTS if g in names]
    rest = [n for n in names if n not in GROUP_HINTS and not EntryKind.name_ok(kind, n)]
    return known + rest


def _entry_view(root: Path, kind: str, d: Path, *, lite: bool = False) -> dict:
    """目录 → 结果记录（只读这一个目录里的 1~2 个小文件）。

    lite=True 只取标题和路径：按标题粗筛时要读上百个目录，画布名和任务数这些
    次要字段每个目录都要多几次 open，在共享盘上就是几秒的开销。"""
    try:
        rel = d.relative_to(root)
    except ValueError:
        rel = d
    rec = {'kind': kind, 'id': d.name, 'path': str(rel),
           'group': d.parent.name if d.parent != EntryKind.base(root, kind) else 'front'}
    if kind == EntryKind.SESSION:
        meta = {}
        try:
            meta = json.loads((d / 'meta.json').read_text(encoding='utf-8'))
        except Exception:  # noqa: BLE001 —— 缺/坏 meta 不影响定位
            pass
        if isinstance(meta, dict):
            rec['title'] = clip(str(meta.get('title') or ''), 120)
            rec['updated'] = str(meta.get('updated') or meta.get('created') or '')
            rec['created'] = str(meta.get('created') or '')
        if not lite:
            try:
                tasks = json.loads((d / 'tasks.json').read_text(encoding='utf-8'))
                rec['tasks'] = len(tasks) if isinstance(tasks, (list, dict)) else 0
            except Exception:  # noqa: BLE001
                rec['tasks'] = 0
    else:
        if not lite:
            rec['canvas'] = next((p.name for p in (d / f'{d.name}.py', d / f'{d.name.lower()}.py')
                                  if p.is_file()), '')
            if not rec['canvas']:
                rec['canvas'] = next((p.name for p in sorted(d.glob('*.py')) if p.is_file()), '')
        rec['title'] = _design_title(d)
        rec['updated'] = ''
    return rec


def _design_title(d: Path) -> str:
    """工单设计稿首个 # 标题（JOB.md / DESIGN.md；没有就空）。"""
    for name in ('DESIGN.md', 'JOB.md'):
        try:
            with (d / name).open('r', encoding='utf-8', errors='replace') as f:
                for _ in range(20):
                    line = f.readline()
                    if not line:
                        break
                    if line.startswith('# '):
                        return clip(line[2:].strip(), 120)
        except OSError:
            continue
    return ''


def resolve_entry(root: Path, kind: str, raw: str) -> dict | None:
    """id → 会话/工单目录记录。常态 1~4 次 stat；未命中就返回 None。

    大小写不敏感（J268/j268、vk-261009-2039-0031 同）只对平铺根和已知分组做候选
    stat：剩下的写法差异交给调用方的片段清单（list_entries 的 match），
    那里本来就要扫一遍目录名，不必在这里再扫一遍。找不到返回 None。"""
    name = clean_ref(raw)
    if not name:
        return None
    base = EntryKind.base(root, kind)
    if not base.is_dir():
        return None
    low = name.lower()
    cands = [base / name, base / low, *[base / g / n for g in GROUP_HINTS for n in (name, low)]]
    for c in cands:
        if c.is_dir():
            return _entry_view(root, kind, c)
    return None


def _order_key(kind: str, name: str) -> tuple:
    """新→旧（不 stat：会话/预分配工单 id 自带 yymmdd-HHMM 前缀，J 单取数字）。"""
    m = re.match(r'(\d{6})-(\d{4})-', name)
    if m:
        return (2, int(m.group(1)) * 10000 + int(m.group(2)), name)
    m = re.fullmatch(r'J(\d+)(?:[.\-](\w+))?', name)
    if m:
        return (1, int(m.group(1)), name)
    return (0, 0, name)


def list_entries(root: Path, kind: str, *, group: str = '', match: str = '',
                 grep: str = '', limit: int = 20, scan: int = 400,
                 alphabetical: bool = False) -> list[dict]:
    """列会话/jobs（scandir 取名字，不逐项 stat）。

    match=名字片段过滤（在扫描时做掉，不必先攒齐再过滤）；
    grep=标题关键词过滤（只对排序靠前的 scan 条读 meta，有界；`--all` 由调用方把
    scan 放大到全量）。排序用 nlargest/nsmallest 取前 N，不排全表：分组目录里动辄
    几万条，全量排序的成本全花在不会返回的条目上。"""
    base = EntryKind.base(root, kind)
    if not base.is_dir():
        return []
    low = match.lower() if match else ''
    rows: list[tuple[str, str]] = []
    for g in ([group] if group else _group_names(base, kind)):
        try:
            names = os.listdir(base / g)
        except OSError:
            continue
        rows += [(g, n) for n in names
                 if n and not n.startswith('.') and (not low or low in n.lower())
                 and EntryKind.name_ok(kind, n)]
    if not group:
        try:
            rows += [('front', n) for n in os.listdir(base)
                     if n and not n.startswith('.') and (not low or low in n.lower())
                     and EntryKind.name_ok(kind, n)]
        except OSError:
            pass
    rows = list(set(rows))
    key = lambda gn: _order_key(kind, gn[1])
    take = (len(rows) if scan <= 0 else min(scan, len(rows))) if grep else min(limit, len(rows))
    ordered = (heapq.nsmallest(take, rows, key=key) if alphabetical
               else heapq.nlargest(take, rows, key=key))
    if grep:
        want = grep.lower()
        hits = []
        for g, n in ordered:
            rec = _entry_view(root, kind, (base if g == 'front' else base / g) / n, lite=True)
            if want in (rec.get('title') or '').lower() or want in n.lower():
                hits.append(rec)
            if len(hits) >= limit:
                break
        return hits
    return [_entry_view(root, kind, (base if g == 'front' else base / g) / n) for g, n in ordered]


def entry_overview(root: Path, kind: str) -> list[str]:
    """无 id 时的用法说明：id 必填 + 目录组织（平铺根 + 分组子目录，逐组计数）。"""
    session = kind == EntryKind.SESSION
    cmd = 'session' if session else 'job'
    label = '会话' if session else '工单'
    base = EntryKind.base(root, kind)
    rel = base.relative_to(root)
    ref_hint = ('会话 id（可粘 URL/文件名）' if session
                else '工单号（J268 / vk-261009-2039-0031 / EXP-… 都认）')
    lines = [
        f'vk lookup {cmd} <id> —— {label} id 必填：{ref_hint}（大小写与尾缀自动清理）',
        '',
        '用法：',
        f'  vk lookup {cmd} <完整id>       定位目录与元信息（常数次 stat，不扫树）',
        f'  vk lookup {cmd} <id片段>       名字含片段的{label}列清单',
        f'  vk lookup {cmd} --grep 词      按{label}标题找（--all 扫全量，慢）',
        f'  vk lookup {cmd} <id> --json    机器可读输出',
        '',
        f'目录组织（两层布局：平铺根 + 分组子目录；给 id 只按 根→已知分组→其余分组 逐个 stat，'
        f'禁止 find/rg 扫树）：',
    ]
    try:
        front = sum(1 for n in os.listdir(base) if EntryKind.name_ok(kind, n))
    except OSError:
        front = 0
    lines.append(f'  {rel}/' + (f'　平铺根 {front} 条' if front else '　平铺根'))
    groups = _group_names(base, kind)
    if groups:
        # 只列分组名，不当场数每个分组里有多少条：分组动辄上万个子目录，
        # 数一遍的代价比整条命令的其他开销还大，而这里只是用法说明。
        shown = '、'.join(groups[:10])
        more = f' 等 {len(groups)} 个' if len(groups) > 10 else ''
        lines.append(f'  分组：{shown}{more}（各自建{label}目录，id 只按目录名定位）')
    else:
        lines.append(f'  （{rel}/ 下暂无分组子目录）')
    return lines


def render_entries(rows: list[dict], kind: str) -> list[str]:
    """清单行：id + 分组 + 更新时间/画布 + 标题。"""
    lines = []
    for r in rows:
        grp = '' if r.get('group') in ('front', '') else f"[{r['group']}] "
        if kind == EntryKind.SESSION:
            tail = f"{r.get('updated', '')[:16]} · {r.get('tasks', 0)} 任务"
        else:
            tail = '画布✓' if r.get('canvas') else '画布✗'
        title = clip(r.get('title') or '', 60)
        lines.append(f"{r['id']:<26} {grp}{tail}" + (f"  {title}" if title else ''))
    return lines


def render_entry_full(r: dict) -> list[str]:
    """单条详情：目录 + 元信息（直接可粘到 vk 命令里）。"""
    kind = '会话' if r['kind'] == EntryKind.SESSION else '工单'
    lines = [f"[{kind}] {r['id']}　分组 {r.get('group') or 'front'}",
             f"  目录  {r['path']}"]
    if r['kind'] == EntryKind.SESSION:
        lines.append(f"  更新  {r.get('updated') or '-'}　任务 {r.get('tasks', 0)}")
    elif r.get('canvas'):
        lines.append(f"  画布  {r['path']}/{r['canvas']}")
    if r.get('title'):
        lines.append(f"  标题  {r['title']}")
    return lines


# ── 全量单条输出（--get）────────────────────────────────────────────────

def render_full(rec: dict) -> list[str]:
    lines = []
    for k, v in rec.items():
        if k in ('db', 'hit'):
            continue
        s = str(v)
        lines.append(f'{k:<12} ' + (f'<{len(s)} 字符，--json 取>' if k == 'raw_json' else clip(s, 160)))
    return lines
