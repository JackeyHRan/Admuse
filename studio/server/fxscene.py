"""工单成片的图形层场景（元素级拾取用）。

**做法**：成片画面里的花字/字幕/贴片是渲染时由 videokit 的 TSX 场景页画出来的。要让人在
工单页上"点中某个花字"，就得知道它在某一帧的位置。与其另存一份坐标（会随 vk 版本漂移），
不如**用那次渲染的 timeline.json 在浏览器里重建同一张场景页**：同一份 bundle、同一份字体、
同一组数据，量出来就是成片里的真实位置，且不入侵 videokit。

**在哪跑**：服务端常驻一个 headless Chrome（vk 渲染成片用的是同一个浏览器和同一套参数），
页面从磁盘 file:// 打开，按帧 seek 后读 `[data-fx-id]` 的可见方框。不在用户浏览器里跑，
因此没有跨域、没有沙箱、没有网关——那些只会带来问题，不会带来精度。
"""
from __future__ import annotations

import hashlib
import json
import logging
import queue
import re
import threading
import time
from collections import OrderedDict
from pathlib import Path
from types import SimpleNamespace

from . import common

_log = logging.getLogger('studio.fxscene')

WORK = common.ROOT / 'production' / 'studio' / 'fxscene'
PROBE_JS = Path(__file__).with_name('fxscene_probe.js')

MAX_CACHE = 8                    # 构建缓存（每个工单一份 meta + 场景页路径）
MAX_PAGES = 2                    # 常驻页面上限（一个页面约 200MB 渲染进程，别开太多）
IDLE_SECONDS = 15 * 60           # 没人点选就回收
FRAME_CACHE = 480                # 每个页面按帧缓存盒子

RUN_RE = re.compile(r'[A-Za-z0-9][A-Za-z0-9._-]{0,63}')
_RENDER_HASH = re.compile(r'\[fx\][^\n]*hash ([0-9a-f]{8,32})')

# 图层中文名（事件 role → 人话）：与 videokit 版面口径一致
LAYER_CN = {'overlay': '叠层', 'hud': '常驻 HUD', 'full': '全屏', 'base': '底片'}
KIND_CN = {'subtitle': '字幕', 'broll': '贴片', 'pip': '画中画', 'watermark': '角标',
           'logo': '角标', 'chapter': '章卡'}

_CAT_CACHE: dict[str, str] = {}


def _vk_path() -> None:
    import sys
    vk = str(common.VIDEOKIT_DIR)
    if vk not in sys.path:
        sys.path.insert(0, vk)



def _kind_cn(kind: str) -> str:
    """特效 kind → 人话分类名（特效注册表的一级分类）；查不到就空着，前端退回 kind。"""
    if not kind:
        return ''
    if kind in _CAT_CACHE:
        return _CAT_CACHE[kind]
    name = KIND_CN.get(kind, '')
    if not name:
        try:
            _vk_path()
            from videokit.fx.registry import ALIASES, categories, cat_of
            name = categories().get(cat_of(ALIASES.get(kind, kind)), ('',))[0]
        except Exception:      # noqa: BLE001 - 注册表不可用/未登记的 kind：不显示分类名
            name = ''
    _CAT_CACHE[kind] = name
    return name



# ── run / timeline 定位 ───────────────────────────────────────────────────
def _work_dir(job: str):
    from . import store
    d = store.job_dir(job)
    if not d.is_dir():
        return None, None
    wk = common.vk_work_dir(d, job, common.find_data_file(d))
    return d, wk



def _run_dir(wk: Path, run: str) -> Path | None:
    runs = wk / 'runs'
    name = run.strip() if isinstance(run, str) else ''
    if not name:
        try:
            name = (runs / 'LATEST').read_text(encoding='utf-8').strip()
        except OSError:
            return None
    if not RUN_RE.fullmatch(name):
        return None
    d = runs / name
    return d if (d / 'timeline.json').is_file() else None



def _runs(wk: Path) -> list[dict]:
    """可精确定位的版本（有 timeline.json 的 run，且有成片）。"""
    out = []
    runs = wk / 'runs'
    try:
        entries = sorted((p for p in runs.iterdir() if p.is_dir() and RUN_RE.fullmatch(p.name)),
                         key=lambda p: p.name, reverse=True)
    except OSError:
        return []
    for p in entries[:24]:
        if not (p / 'timeline.json').is_file():
            continue
        info = {'run': p.name}
        try:
            res = json.loads((p / 'render.result.json').read_text(encoding='utf-8'))
            info['ok'] = bool(res.get('ok'))
            info['seconds'] = res.get('seconds')
            out.append(info)
        except (OSError, ValueError):
            out.append(info)
    return out



# ── 场景构建 ──────────────────────────────────────────────────────────────
class SceneError(Exception):
    def __init__(self, reason: str):
        super().__init__(reason)
        self.reason = reason


_CACHE: dict[str, dict] = {}
_CACHE_LOCK = threading.Lock()
_BUILD_LOCKS: dict[str, threading.Lock] = {}



def _font_map(job_dir: Path) -> dict[str, str] | None:
    from . import store
    try:
        project = store._job_project(job_dir)
        fonts = getattr(getattr(project, 'render', None), 'fonts', None)
        return dict(fonts) if fonts else None
    except Exception:      # noqa: BLE001 - 画布执行失败不该挡住元素定位
        return None



def _bundle(job: str, timeline: dict) -> tuple[Path, str]:
    from . import fxpreview
    job_fx: list[dict] = []
    try:
        from videokit.fx.jobfx import job_fx_of_timeline
        job_fx = job_fx_of_timeline(SimpleNamespace(vkfx=timeline.get('vkfx') or {}))
    except Exception:      # noqa: BLE001 - 老包没有 job_fx：按公共 bundle 走
        job_fx = list((timeline.get('vkfx') or {}).get('job_fx') or [])
    if not job_fx:
        return fxpreview.ensure_bundle()
    digest = hashlib.sha256(json.dumps(job_fx, ensure_ascii=False, sort_keys=True).encode('utf-8')).hexdigest()[:12]
    work = WORK / 'jobfx' / f'{job}-{digest}'
    work.mkdir(parents=True, exist_ok=True)
    from videokit.fx.tsx.build import build_fx_bundle
    p = build_fx_bundle(common.ROOT, work, job_fx=job_fx, log=lambda *_: None)
    stamp = work / 'fx_bundle.hash'
    return p, (stamp.read_text().strip() if stamp.exists() else digest)





def _render_bundle_hash(run_dir: Path) -> str:
    """渲染这一版时用的特效组件包哈希（render.log 里记账的那行）。

    场景页是用**现在**的组件源码重建的；组件改过之后，同一个 timeline 画出来的位置
    可能已经和成片不一样了（例如花字从字幕上方挪到画面上沿）。所以拿渲染时的哈希
    比一下，不一致就别再声称"框就是成片里的位置"。"""
    try:
        text = (run_dir / 'render.log').read_text(encoding='utf-8', errors='replace')
    except OSError:
        return ''
    found = _RENDER_HASH.findall(text)
    return found[-1] if found else ''



def _graphics_only(timeline: dict) -> dict:
    """只看图形层：视频用透明占位（no_video=1），免去为对齐坐标而下载整片镜头。"""
    out = dict(timeline)
    vk = dict(timeline.get('vkfx') or {})
    vk['no_video'] = 1
    out['vkfx'] = vk
    return out


def _events_meta(timeline: dict) -> list[dict]:
    fps = float(timeline.get('fps') or 24)
    out = []
    for e in timeline.get('events') or []:
        data = e.get('data') if isinstance(e.get('data'), dict) else {}
        text = ''
        for key in ('text', 'title', 'word', 'head', 'label'):
            val = data.get(key)
            if isinstance(val, str) and val.strip():
                text = val.strip()[:60]
                break
        out.append({
            'id': str(e.get('id') or ''),
            'kind': str(e.get('kind') or ''),
            'label': _kind_cn(str(e.get('kind') or '')),
            'layer': str(e.get('layer') or ''),
            'layerCn': LAYER_CN.get(str(e.get('layer') or ''), ''),
            'start': round(float(e.get('start') or 0) / fps, 3),
            'end': round(float(e.get('end') or 0) / fps, 3),
            'text': text,
        })
    return out



def _shots_meta(timeline: dict) -> list[dict]:
    fps = float(timeline.get('fps') or 24)
    out = []
    for s in timeline.get('shots') or []:
        if not s.get('on_timeline', True):
            continue
        out.append({'id': str(s.get('id') or ''), 'kind': str(s.get('kind') or ''),
                    'start': round(float(s.get('start') or 0) / fps, 3),
                    'end': round(float(s.get('end') or 0) / fps, 3)})
    return out



def _subs_meta(timeline: dict) -> list[dict]:
    """字幕时间轴：vkfx.subs 是毫秒（startMs/endMs），顶层 subs 是帧；两种都收。"""
    fps = float(timeline.get('fps') or 24)
    out = []
    for s in (timeline.get('vkfx') or {}).get('subs') or timeline.get('subs') or []:
        try:
            if 'startMs' in s or 'endMs' in s:
                start = float(s.get('startMs') or 0) / 1000
                end = float(s.get('endMs') or 0) / 1000
            else:
                start = float(s.get('start') or 0) / fps
                end = float(s.get('end') or 0) / fps
        except (TypeError, ValueError):
            continue
        out.append({'text': str(s.get('text') or '')[:80], 'start': round(start, 3), 'end': round(end, 3)})
    return out



def runs(job: str) -> list[dict]:
    _, wk = _work_dir(job)
    return _runs(wk) if wk else []



def meta(job: str, run: str = '') -> dict:
    """前端入口：可用就返回场景信息，不可用返回原因（前端据此关掉元素拾取并提示）。"""
    try:
        return build(job, run)
    except SceneError as error:
        return {'ok': False, 'reason': error.reason, 'runs': runs(job)}
    except PermissionError as error:
        return {'ok': False, 'reason': str(error) or '没有权限', 'runs': []}
    except Exception as error:      # noqa: BLE001 - 兜底：元素拾取不可用不该让页面报错
        _log.warning('fx scene unavailable for %s: %s', job, error, exc_info=True)
        return {'ok': False, 'reason': '图形层解析失败，可改用画面框选反馈', 'runs': []}



def invalidate(job: str) -> None:
    with _CACHE_LOCK:
        _CACHE.pop(job, None)


def build(job: str, run: str = '') -> dict:
    """构建（或复用）场景页；返回 meta。"""
    job_dir, wk = _work_dir(job)
    if job_dir is None or wk is None:
        raise SceneError('工单目录不存在')
    run_dir = _run_dir(wk, run)
    if run_dir is None:
        raise SceneError('这个版本没有可用的渲染记录（时间轴），只能按画面框选反馈')
    tl_path = run_dir / 'timeline.json'
    try:
        st = tl_path.stat()
    except OSError:
        raise SceneError('这个版本的时间轴读不到') from None
    fingerprint = f'{run_dir.name}:{st.st_mtime_ns}:{st.st_size}'
    with _CACHE_LOCK:
        hit = _CACHE.get(job)
        if hit and hit['fingerprint'] == fingerprint:
            return hit['meta']
        lock = _BUILD_LOCKS.setdefault(job, threading.Lock())
    with lock:
        with _CACHE_LOCK:
            hit = _CACHE.get(job)
            if hit and hit['fingerprint'] == fingerprint:
                return hit['meta']
        meta, entry = _build_scene(job, job_dir, run_dir, tl_path, fingerprint)
        with _CACHE_LOCK:
            _CACHE[job] = {'fingerprint': fingerprint, 'meta': meta, **entry}
            while len(_CACHE) > MAX_CACHE:
                _CACHE.pop(next(iter(_CACHE)))
        return meta


def _build_scene(job: str, job_dir: Path, run_dir: Path, tl_path: Path, fingerprint: str) -> tuple[dict, dict]:
    """把这一版的时间轴重建成成片那套图形层页面（file:// 资源原样保留，交给本机 Chrome 读）。"""
    _vk_path()
    try:
        from .store import _vk_reload_if_stale
        _vk_reload_if_stale()
    except Exception:      # noqa: BLE001
        pass
    try:
        timeline = json.loads(tl_path.read_text(encoding='utf-8'))
    except (OSError, ValueError):
        raise SceneError('这个版本的时间轴读不到') from None
    width, height = int(timeline.get('width') or 0), int(timeline.get('height') or 0)
    if width < 64 or height < 64:
        raise SceneError('时间轴里没有画幅信息')
    if not (timeline.get('events') or []) and not ((timeline.get('vkfx') or {}).get('subs') or []):
        raise SceneError('这一版没有可定位的图形层（纯实拍或原生 HTML 工单），只能按画面框选反馈')

    from videokit.render.scene import build_scene
    try:
        bundle, bundle_hash = _bundle(job, timeline)
    except Exception as error:      # noqa: BLE001 - 组件打包失败（工单自定义特效语法错等）
        raise SceneError(f'特效组件打包失败：{error}') from None
    fonts = _font_map(job_dir)
    WORK.mkdir(parents=True, exist_ok=True)
    dst = WORK / f'{job}-{run_dir.name}.scene.html'
    scene_tl = _graphics_only(timeline)
    try:
        build_scene(dst, timeline=scene_tl, bundle_js=bundle, fonts=fonts, repo_root=common.ROOT)
    except FileNotFoundError as error:
        raise SceneError(f'场景页缺依赖：{error}') from None
    html = dst.read_text(encoding='utf-8')
    total = int(scene_tl.get('total_frames') or 0)
    if not total:
        raise SceneError('时间轴里没有帧数')
    dst.write_text(html.replace('</body>', f'<script>\n{PROBE_JS.read_text(encoding="utf-8")}\n</script>\n</body>'),
                   encoding='utf-8')
    fps = float(scene_tl.get('fps') or 24)
    warnings = []
    render_hash = _render_bundle_hash(run_dir)
    # aligned=None 表示这版没有渲染记账可查（老 run），不拿它当"位置准确"的担保
    aligned = None if not render_hash else (render_hash == bundle_hash)
    if aligned is False:
        warnings.append('这一版成片是旧版特效组件渲染的，和现在重建的画面不一致，元素框只能作参考')
    meta = {
        'ok': True,
        'job': job,
        'run': run_dir.name,
        'width': width,
        'height': height,
        'fps': fps,
        'total_frames': total,
        'seconds': round(total / fps, 3),
        'aligned': aligned,
        'bundle': bundle_hash,
        'render_bundle': render_hash,
        'events': _events_meta(scene_tl),
        'shots': _shots_meta(scene_tl),
        'subs': _subs_meta(scene_tl),
        'warnings': warnings,
    }
    _log.info('fx scene built: %s %s %.0fKB', job, run_dir.name, len(html) / 1024)
    return meta, {'path': dst, 'run': run_dir.name}

# ── headless Chrome（服务端量元素） ────────────────────────────────────────
#
# Playwright 的 sync API 绑定线程：对象只能在创建它的线程里用。所以起一个常驻线程，
# 用队列把任务送进去，别的线程只管等结果。

CHROME_ARGS = [
    '--headless', '--no-sandbox', '--disable-gpu', '--hide-scrollbars',
    '--force-device-scale-factor=1', '--disable-lcd-text', '--font-render-hinting=none',
    '--disable-skia-runtime-opts', '--disable-font-subpixel-positioning',
    '--disable-dev-shm-usage', '--disable-background-timer-throttling',
    '--disable-renderer-backgrounding', '--disable-backgrounding-occluded-windows',
    '--allow-file-access-from-files',          # 场景页用 file:// 引字体/模块
    '--enable-unsafe-swiftshader',             # --disable-gpu 下 WebGL 走软件渲染
    '--no-first-run', '--no-default-browser-check', '--disable-breakpad', '--disable-crash-reporter',
]

READY_JS = ("() => typeof window.seek === 'function' && window.__vkSceneReady === true")
BOXES_JS = "(frame) => window.__fxSceneBoxes(frame)"


class BrowserUnavailable(RuntimeError):
    pass


def _chrome_path() -> str | None:
    from . import sandbox
    for path in sandbox._chrome_candidates():
        try:
            if path.is_file():
                return str(path)
        except OSError:
            continue
    return None


class _Runner:
    """常驻线程里的 Playwright：打开/复用场景页，按帧量盒子。"""

    def __init__(self):
        self._tasks: queue.Queue = queue.Queue()
        self._started = threading.Event()
        self._error: BaseException | None = None
        self._thread = threading.Thread(target=self._loop, name='fxscene-chrome', daemon=True)
        self._thread.start()
        if not self._started.wait(60):
            raise BrowserUnavailable('浏览器没有按时就绪')

    # 外部接口：在调用线程里等结果
    def call(self, fn, timeout: float = 120):
        box: dict = {'done': threading.Event()}
        self._tasks.put((fn, box))
        if not box['done'].wait(timeout):
            raise BrowserUnavailable('浏览器响应超时')
        if box.get('error') is not None:
            raise box['error']
        return box.get('value')

    def _loop(self):
        try:
            from playwright.sync_api import sync_playwright
        except Exception as error:      # noqa: BLE001 - 没装 playwright：整条链路降级
            self._error = BrowserUnavailable(f'服务端没有可用的浏览器：{error}')
            self._started.set()
            return
        try:
            with sync_playwright() as pw:
                self._pw = pw
                self._started.set()
                while True:
                    item = self._tasks.get()
                    if item is None:
                        break
                    fn, box = item
                    try:
                        box['value'] = fn(self)
                    except BaseException as error:      # noqa: BLE001
                        box['error'] = error
                    finally:
                        box['done'].set()
        except Exception as error:      # noqa: BLE001
            self._error = BrowserUnavailable(str(error))
            self._started.set()
        finally:
            self._close_all()

    def _close_all(self):
        for job in list(getattr(self, '_pages', {})):
            self._drop(job)

    @property
    def error(self):
        return self._error

    # 以下只在常驻线程里调用
    def browser(self):
        if self._error:
            raise self._error
        if not hasattr(self, '_browser'):
            exe = _chrome_path()
            if not exe:
                raise BrowserUnavailable('这台机器上找不到 chrome-headless-shell')
            self._browser = self._pw.chromium.launch(executable_path=exe, args=CHROME_ARGS)
            self._pages: OrderedDict[str, dict] = OrderedDict()
        return self._browser

    def page(self, key: str, path: Path, width: int, height: int):
        browser = self.browser()
        self._reap()
        hit = self._pages.get(key)
        if hit and hit['path'] == path:
            hit['used'] = time.time()
            self._pages.move_to_end(key)
            return hit
        if hit:
            self._drop(key)
        context = browser.new_context(viewport={'width': width, 'height': height},
                                      device_scale_factor=1)
        page = context.new_page()
        page.goto(path.as_uri(), wait_until='load')
        page.wait_for_function(READY_JS, timeout=45000)
        entry = {'context': context, 'page': page, 'path': path, 'used': time.time(),
                 'frames': OrderedDict(), 'width': width, 'height': height}
        self._pages[key] = entry
        while len(self._pages) > MAX_PAGES:
            self._drop(next(iter(self._pages)))
        return entry

    def _drop(self, key: str):
        entry = self._pages.pop(key, None)
        if not entry:
            return
        try:
            entry['context'].close()
        except Exception:      # noqa: BLE001 - 页面已经崩了，关不掉就算了
            pass

    def _reap(self):
        now = time.time()
        for key, entry in list(self._pages.items()):
            if now - entry['used'] > IDLE_SECONDS:
                self._drop(key)


_RUNNER: _Runner | None = None
_RUNNER_LOCK = threading.Lock()


def _runner() -> _Runner:
    global _RUNNER
    with _RUNNER_LOCK:
        if _RUNNER is None or _RUNNER.error:
            _RUNNER = _Runner()
        return _RUNNER


def _entry(job: str) -> dict:
    with _CACHE_LOCK:
        entry = _CACHE.get(job)
    if not entry:
        raise SceneError('场景已重建，请重开元素拾取')
    return entry


def measure(job: str, run: str, frames: list[int]) -> dict:
    """按帧返回元素方框：{frame: [box, ...]}。第一次会拉起浏览器并等场景页就绪。"""
    meta = build(job, run)
    entry = _entry(job)
    path = entry['path']
    key = f'{job}:{entry.get("run") or ""}'
    want = [int(f) for f in frames][:24]
    if not want:
        return {'frames': {}, 'warning': '', 'spec': {'width': meta['width'], 'height': meta['height'],
                                                      'fps': meta['fps'], 'total': meta['total_frames']}}

    def task(runner: _Runner):
        page_entry = runner.page(key, path, meta['width'], meta['height'])
        page = page_entry['page']
        cache: OrderedDict = page_entry['frames']
        out, spec, warning = {}, None, ''
        for frame in want:
            frame = max(0, min(meta['total_frames'] - 1, frame))
            hit = cache.get(frame)
            if hit is None:
                try:
                    hit = page.evaluate(BOXES_JS, frame)
                except Exception:      # noqa: BLE001 - 页面崩了（WebGL 丢上下文等）：重开一次
                    runner._drop(key)
                    page_entry = runner.page(key, path, meta['width'], meta['height'])
                    page, cache = page_entry['page'], page_entry['frames']
                    hit = page.evaluate(BOXES_JS, frame)
                cache[frame] = hit
                while len(cache) > FRAME_CACHE:
                    cache.popitem(last=False)
            out[frame] = hit.get('boxes') or []
            spec = hit.get('spec') or spec
            warning = warning or (hit.get('warning') or '')
        page_entry['used'] = time.time()
        return {'frames': out, 'spec': spec, 'warning': warning}

    return _runner().call(task)


def shutdown() -> None:
    """进程退出时收掉浏览器（不保证一定跑到，正常路径靠 daemon 线程随进程结束）。"""
    global _RUNNER
    with _RUNNER_LOCK:
        runner, _RUNNER = _RUNNER, None
    if runner:
        runner._tasks.put(None)
