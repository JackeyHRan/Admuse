"""videokit.render.chrome —— Chrome DevTools Protocol 直连渲染器（htmlfx 的 Python 重写）"""
from __future__ import annotations

import base64
import contextlib
import json
import io
import math
import os
import select
import socket
import subprocess
import sys
import tempfile
import threading
import time
import urllib.request

from ..process import child_env
from dataclasses import dataclass
from pathlib import Path

CHROME = os.environ.get(
    'VK_CHROME', '/opt/chrome-headless-shell/chrome-headless-shell-linux64/chrome-headless-shell')

# 关掉一切会让两次渲染不一致的东西（htmlfx 口径）
CHROME_ARGS = [
    '--headless', '--no-sandbox', '--disable-gpu', '--hide-scrollbars',
    '--force-device-scale-factor=1',
    '--disable-lcd-text',                  # 关子像素抗锯齿：否则文字边缘带彩边
    '--font-render-hinting=none',          # 关 hinting：不同机器字形一致
    '--disable-skia-runtime-opts',
    '--disable-font-subpixel-positioning',
    '--disable-dev-shm-usage',
    '--disable-background-timer-throttling',
    '--disable-renderer-backgrounding',
    '--disable-backgrounding-occluded-windows',
    '--run-all-compositor-stages-before-draw',
    '--disable-features=PaintHolding',
    '--allow-file-access-from-files',
    '--no-first-run', '--no-default-browser-check',
    '--disable-breakpad', '--disable-crash-reporter',
    '--enable-unsafe-swiftshader',          # --disable-gpu 下 WebGL 走 SwiftShader 软件渲染，新版 Chrome 需显式允许
]
if sys.platform == 'darwin':
    CHROME_ARGS.append('--use-mock-keychain')

# 原生页面：Math.random 用固定种子，并在每帧 renderAt 前按帧号重新播种。帧交错分给多个
# Chrome，不固定种子时初始化随机出来的粒子/星空在相邻帧来自不同实例，成片逐帧闪烁。
NATIVE_RANDOM_SHIM = '''(() => {
  let s = 0;
  const seed = n => { s = ((n >>> 0) ^ 0x9E3779B9) >>> 0; };
  Math.random = () => {
    s = (s + 0x6D2B79F5) >>> 0;
    let t = s;
    t = Math.imul(t ^ (t >>> 15), t | 1);
    t ^= t + Math.imul(t ^ (t >>> 7), t | 61);
    return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
  };
  seed(0);
  Object.defineProperty(window, '__vkSeedRandom', {value: seed});
})();'''


class RenderError(RuntimeError):
    pass


class ChromeUnavailable(RenderError):
    """chrome 起不来（环境/瞬时资源），不是页面或组件的问题。

    调用方应按「未实测」处理（warn），不要把环境抖动当生产失败。"""


def find_chrome() -> Path:
    """Locate the configured browser, PATH tools or an installed Playwright shell."""
    import shutil as _sh
    cand = [os.environ.get('VK_CHROME') or CHROME, 'chrome-headless-shell', 'chromium', 'google-chrome-stable',
            'google-chrome']
    caches = [Path.home() / 'Library/Caches/ms-playwright', Path.home() / '.cache/ms-playwright']
    override = os.environ.get('PLAYWRIGHT_BROWSERS_PATH')
    if override and override != '0':
        caches.insert(0, Path(override).expanduser())
    for cache in caches:
        for pattern in ('chromium_headless_shell-*/chrome-headless-shell-*/chrome-headless-shell',
                        'chromium-*/chrome-linux*/chrome',
                        'chromium-*/chrome-mac*/Google Chrome for Testing.app/Contents/MacOS/Google Chrome for Testing'):
            cand += [str(path) for path in sorted(cache.glob(pattern), reverse=True)]
    # 镜像内的固定安装点：VK_CHROME 指向不存在的文件时按实际布局兜底
    for root in ('/opt/chrome-headless-shell', '/opt/studio-chrome'):
        cand += [f'{root}/chrome-headless-shell']
        cand += [str(path) for path in sorted(Path(root).glob('*/chrome-headless-shell'))]
    cand += ['/Applications/Google Chrome.app/Contents/MacOS/Google Chrome']
    for c in cand:
        if not c:
            continue
        p = Path(c)
        if p.is_absolute() and p.exists():
            return p
        w = _sh.which(c)
        if w:
            return Path(w)
    raise FileNotFoundError(
        f'找不到用来渲染特效的 Chrome 浏览器（试过：{"、".join(c for c in cand if c)}）'
        f' → 这是安装问题：按 README 的「安装」一节装好依赖 安装 chrome-headless-shell，'
        f'或设置环境变量 VK_CHROME=<chrome-headless-shell 路径>')


def _free_port() -> int:
    s = socket.socket()
    s.bind(('127.0.0.1', 0))
    p = s.getsockname()[1]
    s.close()
    return p


RGBA, RGB = 6, 2          # PNG IHDR 的颜色类型


def png_color_type(data: bytes) -> int:
    """截图的 PNG 颜色类型（首帧据此定整条流的像素格式）。"""
    return data[25] if len(data) > 25 else RGBA


def _shader_error(params: dict) -> str | None:
    """WebGL 着色器编译/链接失败时 Three.js 只打 console.error、不抛异常，画面会悄悄缺一块。"""
    if params.get('type') != 'error':
        return None
    text = ' '.join(str(a.get('value') if 'value' in a else a.get('description', '')) for a in params.get('args', []))
    if 'Shader Error' not in text and 'Program Info Log' not in text:
        return None
    lines = [ln.strip() for ln in text.splitlines()]
    detail = [ln for ln in lines if 'ERROR:' in ln]
    kind = next((ln for ln in lines if ln in ('VERTEX', 'FRAGMENT')), '')
    head = f'着色器编译失败（{"顶点着色器" if kind == "VERTEX" else "片元着色器" if kind == "FRAGMENT" else "WebGL"}）'
    return head + '：' + ('；'.join(detail[:3]) or lines[0][:300])


class ChromeTab:
    """一个 headless Chrome 实例 + 一个 tab，通过 CDP 操控。"""

    _stream_color_type: int | None = RGBA   # 默认归一成 RGBA（调用方可指定或 None 探格式）

    def __init__(self, width: int, height: int, *, timeout: float = 30.0,
                 color_type: int | None = RGBA):
        try:
            chrome = find_chrome()
        except FileNotFoundError as error:
            raise RenderError(str(error)) from error
        self.width, self.height = width, height
        self.port = _free_port()
        # SingletonSocket 需要短路径；Linux 沙箱用独立 tmpfs 的 /dev/shm，不占会话 /tmp。
        tmp_root = '/dev/shm' if sys.platform == 'linux' and os.environ.get('VK_ISOLATED') == '1' else '/tmp'
        self._chrome_tmp = tempfile.mkdtemp(prefix='vk-c-', dir=tmp_root)
        try:
            self._profile = tempfile.mkdtemp(prefix='profile-', dir=self._chrome_tmp)
            self._chrome_log = Path(self._profile) / 'chrome.log'
            self._id = 0
            self._stream_color_type = color_type   # 同一条流内的像素格式（见 _uniform_png）
            self._page_errors: list[str] = []
            # 启动是环境动作：瞬时失败重试一次，仍失败则带上 chrome 自己的 stderr 抛
            # ChromeUnavailable（调用方按「未实测」降级，不判生产失败）
            failure: ChromeUnavailable | None = None
            for attempt in range(2):
                with open(self._chrome_log, 'w') as logf:
                    self.proc = subprocess.Popen(
                        [str(chrome), *CHROME_ARGS, f'--remote-debugging-port={self.port}',
                         f'--user-data-dir={self._profile}',
                         f'--window-size={width},{height}', 'about:blank'],
                        stdout=subprocess.DEVNULL, stderr=logf,
                        env=child_env({**os.environ, 'TMPDIR': self._chrome_tmp}))
                    try:
                        self._connect(timeout)
                        failure = None
                        break
                    except ChromeUnavailable as error:
                        failure = error
                self._kill()
                self.port = _free_port()
                time.sleep(0.5 * (attempt + 1))
            if failure is not None:
                detail = self._log_tail()
                raise ChromeUnavailable(f'{failure}（浏览器 {chrome}；浏览器输出：{detail}）')
        except BaseException:
            self.close()
            raise

    def _log_tail(self, lines: int = 8) -> str:
        try:
            text = self._chrome_log.read_text(errors='replace').strip().splitlines()
        except OSError:
            return '<no stderr>'
        return ' / '.join(text[-lines:]) or '<empty stderr>'

    def _kill(self) -> None:
        proc = getattr(self, 'proc', None)
        if proc is not None and proc.poll() is None:
            proc.kill()
            try:
                proc.wait(timeout=5)
            except subprocess.TimeoutExpired:
                pass

    def _connect(self, timeout: float) -> None:
        from websockets.sync.client import connect
        t0 = time.time()
        ver = None
        while time.time() - t0 < timeout:
            try:
                ver = json.load(urllib.request.urlopen(f'http://127.0.0.1:{self.port}/json/version', timeout=2))
                break
            except Exception:
                if self.proc.poll() is not None:
                    raise ChromeUnavailable(
                        f'渲染用的 Chrome 浏览器启动后立即退出（退出码 {self.proc.returncode}）')
                time.sleep(0.05)
        if ver is None:
            raise ChromeUnavailable(f'渲染用的 Chrome 浏览器 {timeout:g} 秒内没有启动完成')
        self.browser_version = ver.get('Browser', '?')
        tabs = json.load(urllib.request.urlopen(f'http://127.0.0.1:{self.port}/json/list', timeout=5))
        ws = next((t['webSocketDebuggerUrl'] for t in tabs if t.get('type') == 'page'), None)
        if not ws:
            raise RenderError('渲染用的 Chrome 浏览器没有可用的页面标签 → 重新提交渲染；仍出现请转给开发排查')
        self.conn = connect(ws, max_size=None, open_timeout=timeout)
        self.cmd('Page.enable')
        self.cmd('Runtime.enable')
        self.cmd('Emulation.setDeviceMetricsOverride',
                 {'width': self.width, 'height': self.height, 'deviceScaleFactor': 1, 'mobile': False})
        # 透明背景：截图 omitBackground 的前提
        self.cmd('Emulation.setDefaultBackgroundColorOverride',
                 {'color': {'r': 0, 'g': 0, 'b': 0, 'a': 0}})

    def cmd(self, method: str, params: dict | None = None, *, timeout: float = 120.0) -> dict:
        self._id += 1
        mid = self._id
        self.conn.send(json.dumps({'id': mid, 'method': method, 'params': params or {}}))
        t0 = time.time()
        while True:
            if time.time() - t0 > timeout:
                raise RenderError(f'渲染用的 Chrome 浏览器 {timeout:g} 秒内没有响应（{method}）'
                                  f' → 重新提交渲染；反复出现多半是某个特效太重，请转给开发排查')
            raw = self.conn.recv(timeout=timeout)
            msg = json.loads(raw)
            if msg.get('method') == 'Runtime.exceptionThrown':
                det = msg.get('params', {}).get('exceptionDetails', {})
                self._page_errors.append(det.get('exception', {}).get('description') or det.get('text', '未知异常'))
            elif msg.get('method') == 'Runtime.consoleAPICalled' and getattr(self, '_contract', '') == 'native':
                shader = _shader_error(msg.get('params', {}))
                if shader:
                    self._page_errors.append(shader)
            if msg.get('id') != mid:
                continue      # 事件通知，忽略
            if 'error' in msg:
                raise RenderError(f'渲染用的 Chrome 浏览器报错（{method}）：{msg["error"]}')
            return msg.get('result', {})

    def eval(self, expr: str, *, await_promise: bool = False):
        r = self.cmd('Runtime.evaluate',
                     {'expression': expr, 'returnByValue': True, 'awaitPromise': await_promise})
        if r.get('exceptionDetails'):
            det = r['exceptionDetails']
            msg = det.get('exception', {}).get('description') or det.get('text')
            raise RenderError(f'特效页面脚本出错：{msg} → 检查报错里提到的特效组件代码或数据')
        return r.get('result', {}).get('value')

    def assert_healthy(self) -> None:
        """React may report an uncaught render error without throwing from seek()."""
        if self._page_errors:
            if getattr(self, '_contract', '') == 'native':
                raise RenderError(f'原生页面脚本出错：{self._page_errors[0]} → 按报错内容改页面代码')
            raise RenderError(f'特效组件渲染出错：{self._page_errors[0]} → 检查报错里提到的特效组件代码或数据')

    def open(self, html_path: str | Path, *, timeout: float = 60.0, contract: str = 'canvas') -> None:
        if contract not in ('canvas', 'native'):
            raise ValueError(f'未知页面契约：{contract}')
        self._contract = contract
        if not Path(html_path).is_file():
            raise RenderError(f'找不到页面文件 {html_path} → 检查路径')
        if contract == 'native':
            from ..timeline.provenance import NATIVE_MEDIA_SHIM
            self.cmd('Page.addScriptToEvaluateOnNewDocument', {'source': NATIVE_RANDOM_SHIM + NATIVE_MEDIA_SHIM})
        url = Path(html_path).resolve().as_uri()
        self.cmd('Page.navigate', {'url': url})
        t0 = time.time()
        while time.time() - t0 < timeout:
            try:
                if self.eval('document.readyState') == 'complete':
                    break
            except RenderError:
                pass
            time.sleep(0.05)
        else:
            raise RenderError(f'特效页面 {timeout:g} 秒内没有加载完成：{html_path} → 重新提交渲染；仍出现请转给开发排查')
        self.assert_healthy()
        if contract == 'native':
            from .native import NativeSpec
            # module 脚本的顶层 await（字体、模型、视频）在 load 之后才跑完：
            # 等 DEMO 出现就定视口，renderAt 等到 __ready 后再检查
            def wait(expr: str, missing: str) -> None:
                while time.time() - t0 < timeout:
                    failure = self.eval('window.__error || null')
                    self.assert_healthy()
                    if failure:
                        raise RenderError(f'原生页面初始化失败：{failure}')
                    if self.eval(expr):
                        return
                    time.sleep(0.05)
                raise RenderError(missing)
            wait('window.DEMO !== undefined || window.__ready === true'
                 ' || !document.querySelector(\'script[type="module"]\')',
                 f'原生页面 {timeout:g} 秒内没有声明画面规格 window.DEMO={{width,height,fps,duration}}'
                 ' → 在页面脚本开头声明；写法见 vk doc native-code-video')
            spec = NativeSpec.from_metadata(self.eval('window.DEMO'))
            self.native_spec = spec
            self.width, self.height = spec.width, spec.height
            self.cmd('Emulation.setDeviceMetricsOverride',
                     {'width': self.width, 'height': self.height, 'deviceScaleFactor': 1, 'mobile': False})
            wait('window.__ready === true',
                 f'原生页面 {timeout:g} 秒内没有就绪 → 字体、模型、媒体准备完成并画好第 0 帧后设置 window.__ready = true；'
                 '初始化抛错时写 window.__error')
            if not self.eval('typeof window.renderAt === "function"'):
                raise RenderError('原生页面缺少 window.renderAt(t)，t 的单位是秒；见 vk doc native-code-video')
            self._await_fonts(timeout=timeout)
            return
        ok = self.eval('typeof window.seek === "function"')
        if not ok:
            raise RenderError('特效页面缺少 window.seek(frame) 函数，无法逐帧渲染 → 这是工具内部问题，请转给开发排查')
        self._await_fonts(timeout=timeout)

    def _assert_frame_ok(self, frame: int) -> None:
        """seek 之后：页面没有报错。"""
        failure = self.eval('window.__error || null')
        if failure:
            raise RenderError(f'第 {frame} 帧渲染出错：{failure}')

    def _await_fonts(self, *, timeout: float = 60.0) -> None:
        """把所有 @font-face 真正加载完再开拍"""
        self.eval('''(async () => {
            const faces = Array.from(document.fonts);
            await Promise.all(faces.map(f => f.load().catch(() => null)));
            await document.fonts.ready;
            return true;
        })()''', await_promise=True)
        t0 = time.time()
        while time.time() - t0 < timeout:
            pend = self.eval(
                'Array.from(document.fonts).filter(f=>f.status!=="loaded").length')
            if not pend:
                return
            time.sleep(0.05)
        raise RenderError('字体加载超时，继续渲染文字会是透明的，已停止 → 检查字体文件是否存在，重新提交渲染')

    def shoot_bytes(self, frame: int) -> bytes:
        """截图返回 PNG 字节；color_type=None 保留 Chrome 输出供 PNG/raw 流直接消费。"""
        self.last_shot_stats = {}
        started = time.monotonic()
        if getattr(self, '_contract', 'canvas') == 'native':
            t = int(frame) / self.native_spec.fps
            self.media_usage = self.eval(f'''(async()=>{{
                window.__vkMediaUse.reset();
                if(window.__vkSeedRandom) window.__vkSeedRandom({int(frame) + 1});
                for(const a of document.getAnimations()) {{a.pause();a.currentTime={t*1000!r};}}
                await window.renderAt({t!r});
                if(window.__error) throw Error(String(window.__error));
                return window.__vkMediaUse.read();
            }})()''', await_promise=True)
        else:
            self.eval(f'window.seek({int(frame)})', await_promise=True)
            self._assert_frame_ok(int(frame))
        self.assert_healthy()
        self.eval('(async()=>{await Promise.all([...document.images]'
                  '.map(i=>i.decode().catch(()=>{})))})()', await_promise=True)
        self.eval('''(async()=>{const t0=Date.now();
          const withT=(p,ms)=>Promise.race([p,new Promise(r=>setTimeout(()=>r(null),ms))]);
          const fonts=()=>[...document.fonts];
          const unloaded=()=>fonts().some(f=>f.status==='unloaded');
          const loading=()=>fonts().some(f=>f.status==='loading');
          // 字体全就绪（常规帧）直接放行：没必要为等一轮 setTimeout 白付 5ms
          if(!unloaded()&&!loading()) return true;
          const kick=()=>Promise.all(fonts()
            .filter(f=>f.status==='unloaded').map(f=>withT(f.load().catch(()=>null),7000)));
          do{await kick();await new Promise(r=>setTimeout(r,5));}
          while(loading()&&Date.now()-t0<8000);
          return !loading();})()''',
          await_promise=True)
        ok = True if getattr(self, '_contract', 'canvas') == 'native' else self.eval('''(async()=>{const t0=Date.now();
          const videoNotReady=()=>[...document.querySelectorAll('video')]
            .some(v=>!v.error&&v.readyState<2);
          while(((window.__vkfxPending||0)>0||videoNotReady())
               &&Date.now()-t0<8000){
            await new Promise(r=>setTimeout(r,10));}
          return (window.__vkfxPending||0)===0&&!videoNotReady();})()''',
                       await_promise=True)
        if not ok:
            bad = self.eval('''JSON.stringify([...document.querySelectorAll('video')]
              .filter(v=>v.error).slice(0,3).map(v=>({src:v.currentSrc||v.src||'?',
              err:v.error.code+':'+v.error.message})))''')
            hint = f'；失败视频 {bad}' if bad and bad != '[]' else ''
            notready = self.eval('''JSON.stringify([...document.querySelectorAll('video')]
              .filter(v=>!v.error&&v.readyState<2).slice(0,3)
              .map(v=>({src:v.currentSrc||v.src||'?',rs:v.readyState})))''')
            hint2 = f'；未就绪视频 {notready}' if notready and notready != '[]' else ''
            raise RenderError('特效页面里的视频 8 秒内没有准备好，继续渲染视频区域会错位，已停止'
                              f'（还有 {self.eval("window.__vkfxPending||0")} 个在等待）{hint}{hint2}'
                              f' → 检查列出的视频文件能否正常播放，再重新提交渲染')
        self.assert_healthy()
        self.last_shot_stats['seek_seconds'] = time.monotonic() - started
        started = time.monotonic()
        r = self.cmd('Page.captureScreenshot',
                     {'format': 'png', 'captureBeyondViewport': False, 'optimizeForSpeed': True,
                      'fromSurface': True})
        # CDP 不单独暴露浏览器 PNG 编码耗时，捕获阶段包含它，不能伪装成纯截图耗时。
        self.last_shot_stats['capture_seconds'] = time.monotonic() - started
        started = time.monotonic()
        data = base64.b64decode(r['data'])
        self.last_shot_stats.update(base64_seconds=time.monotonic() - started,
                                    png_frames=1, png_bytes=len(data))
        del r  # 归一/重编码前释放 CDP 的 Base64 大字符串，不与 Pillow 副本重叠。
        return self._uniform_png(data)

    def _uniform_png(self, data: bytes) -> bytes:
        """文件 PNG / 显式 color_type 的兼容归一，仅颜色类型真的不一致才重编码。

        默认流式 composite_fused 已在 FFmpeg 固定 RGBA 滤镜图，无须 Python 归一；
        color_type=None 原样返回 Chrome PNG（流式 / 单帧预览 / 探格式）。
        """
        if self._stream_color_type is None or png_color_type(data) == self._stream_color_type:
            return data
        from PIL import Image
        metrics = getattr(self, 'last_shot_stats', {})
        output = io.BytesIO()
        started = time.monotonic()
        with Image.open(io.BytesIO(data)) as png:
            png.load()
            metrics['decode_seconds'] = time.monotonic() - started
            started = time.monotonic()
            target = 'RGBA' if self._stream_color_type == RGBA else 'RGB'
            converted = png.convert(target)
            metrics['color_convert_seconds'] = time.monotonic() - started
            metrics['color_converted_frames'] = 1
            started = time.monotonic()
            try:
                converted.save(output, format='PNG', compress_level=1)
            finally:
                converted.close()
            metrics['png_encode_seconds'] = time.monotonic() - started
            metrics['png_reencoded_frames'] = 1
        return output.getvalue()

    def shoot(self, frame: int, out: Path) -> None:
        out.write_bytes(self.shoot_bytes(frame))

    def close(self) -> None:
        try:
            self.conn.close()
        except Exception:
            pass
        try:
            self.proc.terminate()
            self.proc.wait(timeout=5)
        except Exception:
            try:
                self.proc.kill()
            except Exception:
                pass
        import shutil
        shutil.rmtree(self._chrome_tmp, ignore_errors=True)

    def __enter__(self):
        return self

    def __exit__(self, *a):
        self.close()


@dataclass
class RenderStats:
    frames: int
    seconds: float
    workers: int
    stream_format: str = 'png'
    png_frames: int = 0
    png_bytes: int = 0
    png_reencoded_frames: int = 0
    color_converted_frames: int = 0
    seek_seconds: float = 0.0
    capture_seconds: float = 0.0
    base64_seconds: float = 0.0
    decode_seconds: float = 0.0
    color_convert_seconds: float = 0.0
    png_encode_seconds: float = 0.0
    raw_pack_seconds: float = 0.0
    capacity_wait_seconds: float = 0.0
    order_wait_seconds: float = 0.0
    pipe_wait_seconds: float = 0.0
    pipe_write_seconds: float = 0.0
    keep_seconds: float = 0.0
    bytes_written: int = 0
    peak_inflight_frames: int = 0
    peak_inflight_bytes: int = 0

    @property
    def fps(self) -> float:
        return self.frames / self.seconds if self.seconds else 0.0

    @property
    def png_reencode_rate(self) -> float:
        return self.png_reencoded_frames / self.png_frames if self.png_frames else 0.0

    @property
    def color_conversion_rate(self) -> float:
        return self.color_converted_frames / self.png_frames if self.png_frames else 0.0

    @property
    def png_encode_fps(self) -> float:
        return self.png_reencoded_frames / self.png_encode_seconds if self.png_encode_seconds else 0.0

    def add_shot(self, metrics: dict) -> None:
        for key, value in metrics.items():
            setattr(self, key, getattr(self, key) + value)

    def __str__(self) -> str:
        return (f'图形层共 {self.frames} 帧，{self.workers} 路浏览器，格式 {self.stream_format}，'
                f'用时 {self.seconds:.2f} 秒（{self.fps:.1f} 帧/秒）；'
                f'Chrome PNG 共 {self.png_frames} 帧、{self.png_bytes / 1024**2:.1f} MiB；'
                f'Pillow PNG 重编码 {self.png_reencoded_frames} 帧（{self.png_reencode_rate:.1%}，'
                f'{self.png_encode_fps:.1f} 帧/秒），Pillow 颜色转换 {self.color_converted_frames} 帧'
                f'（{self.color_conversion_rate:.1%}）；'
                f'分阶段累计（不含 FFmpeg 解码/滤镜）：页面定位与就绪 {self.seek_seconds:.2f} 秒，'
                f'捕获（含浏览器 PNG 编码）{self.capture_seconds:.2f} 秒，'
                f'Base64 解包 {self.base64_seconds:.2f} 秒，Pillow 解码 {self.decode_seconds:.2f} 秒，'
                f'颜色转换 {self.color_convert_seconds:.2f} 秒，PNG 编码 {self.png_encode_seconds:.2f} 秒，'
                f'RGBA 打包 {self.raw_pack_seconds:.2f} 秒，保存 PNG {self.keep_seconds:.2f} 秒；'
                f'等待摘要：生产端容量 {self.capacity_wait_seconds:.2f} 秒，'
                f'帧序 {self.order_wait_seconds:.2f} 秒，管道背压 {self.pipe_wait_seconds:.2f} 秒，'
                f'管道写入 {self.pipe_write_seconds:.2f} 秒、{self.bytes_written / 1024**2:.1f} MiB；'
                f'总在途峰值 {self.peak_inflight_frames} 帧、'
                f'{self.peak_inflight_bytes / 1024**2:.1f} MiB（保守预留，包含捕获、解码、乱序等待和写入；'
                f'并行阶段累计时间不是墙钟时间）')


@contextlib.contextmanager
def _opened(tab: 'ChromeTab', html: str | Path, **kw):
    """新建的标签页打开页面后交出去；open 失败也会关掉 Chrome。"""
    with tab:
        tab.open(html, **kw)
        yield tab


def shoot_frames(frames: list[int], open_tab, handle, *, should_stop=None, log=None,
                 media_usage=None, before_shoot=None, after_shoot=None,
                 stats: RenderStats | None = None) -> None:
    """按顺序截 frames：open_tab() 返回已 open 好页面的 ChromeTab 上下文管理器，handle(帧号, PNG 字节)
    返回 False 表示停止。before_shoot 在截图前预留容量；after_shoot 在临时字节引用释放后调用。"""
    with open_tab() as tab:
        for frame in frames:
            if should_stop is not None and should_stop():
                return
            if before_shoot is not None and before_shoot(frame) is False:
                return
            data = tab.shoot_bytes(frame)
            if stats is not None:
                stats.add_shot(getattr(tab, 'last_shot_stats', {}))
            if should_stop is not None and should_stop():
                return
            if media_usage is not None:
                media_usage[frame] = tab.media_usage or []
            accepted = handle(frame, data)
            del data
            if accepted is False:
                return
            if after_shoot is not None:
                after_shoot(frame)


def render_frames(html: str | Path, out_dir: str | Path, *, width: int, height: int,
                  total_frames: int, workers: int = 16, frame_range: tuple[int, int] | None = None,
                  progress=None) -> RenderStats:
    """并行渲染透明 PNG 序列。

    交错分片（htmlfx 口径）：worker k 处理 i%workers==k 的帧。
    """
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    lo, hi = frame_range or (0, total_frames)
    frames = list(range(lo, hi))
    if not frames:
        return RenderStats(0, 0.0, 0)
    workers = max(1, min(workers, len(frames)))
    pad = len(str(max(1, total_frames)))
    chunks = [frames[k::workers] for k in range(workers)]
    errors: list[BaseException] = []
    done = [0]
    lock = threading.Lock()
    stats = RenderStats(0, 0.0, workers, stream_format='png_file')

    def work(my: list[int]) -> None:
        local = RenderStats(0, 0.0, 1)
        def handle(f: int, data: bytes) -> None:
            (out / f'f{f:0{pad}d}.png').write_bytes(data)
            with lock:
                done[0] += 1
                if progress and done[0] % 200 == 0:
                    progress(done[0], len(frames))
        try:
            shoot_frames(my, lambda: _opened(ChromeTab(width, height), html), handle, stats=local)
        except BaseException as e:      # noqa: BLE001 —— 汇总到主线程再抛
            errors.append(e)
        finally:
            with lock:
                for key in ('png_frames', 'png_bytes', 'png_reencoded_frames',
                            'color_converted_frames', 'seek_seconds', 'capture_seconds',
                            'base64_seconds', 'decode_seconds', 'color_convert_seconds',
                            'png_encode_seconds'):
                    setattr(stats, key, getattr(stats, key) + getattr(local, key))

    t0 = time.time()
    threads = [threading.Thread(target=work, args=(c,), daemon=True) for c in chunks if c]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    if errors:
        raise errors[0]
    dt = time.time() - t0
    missing = [f for f in frames if not (out / f'f{f:0{pad}d}.png').exists()]
    if missing:
        raise RenderError(f'特效图层缺了 {len(missing)} 帧（第一个是第 {missing[0]} 帧）→ 重新提交渲染；仍出现请转给开发排查')
    stats.frames, stats.seconds = len(frames), dt
    return stats


def frame_pattern(out_dir: str | Path, total_frames: int) -> str:
    pad = len(str(max(1, total_frames)))
    return str(Path(out_dir) / f'f%0{pad}d.png')


def render_frames_stream(html: str | Path, w_fd: int, *, width: int, height: int,
                         total_frames: int, workers: int = 16,
                         frame_range: tuple[int, int] | None = None,
                         progress=None, log=None, contract: str = 'canvas',
                         frames_dir: Path | None = None,
                         color_type: int | None = None, media_usage=None,
                         stream_format: str = 'png', cancel_event=None,
                         max_inflight_frames: int | None = None,
                         max_inflight_bytes: int | None = None,
                         stall_timeout: float = 120.0) -> RenderStats:
    """按帧序写管道，所有路径关闭 w_fd；默认原样 PNG，raw_rgba 只解码一次。

    PNG 默认由 composite_fused 的固定滤镜图统一 RGBA，不在 Pillow 重编码；
    显式 color_type 仍可归一 PNG，兼容单独使用该 feed 的旧调用方。
    总容量在截图前预留，直到整帧写完才归还。帧号滑动窗口保证队头总能拿到名额，
    乱序字典、正在截图/转换的 worker 和部分写入帧都不能绕过容量上限。
    字节预算是图形数据的保守预留（不是 Chrome/FFmpeg 进程 RSS）。
    cancel_event 可与 composite_fused 共用，以便编码进程退出时立即取消。
    """
    threads = []
    tabs = set()
    abort = threading.Event()
    condition = threading.Condition()
    errors: list[BaseException] = []
    stats = RenderStats(0, 0.0, 0, stream_format=stream_format)
    started = time.monotonic()

    def stopped() -> bool:
        return abort.is_set() or (cancel_event is not None and cancel_event.is_set())

    def check() -> None:
        with condition:
            if errors:
                raise errors[0]
        if stopped():
            raise RenderError('图形流已取消，已停止截图和管道写入 → 查看合成程序报错或取消原因')

    try:
        if stream_format not in ('png', 'raw_rgba'):
            raise ValueError(f'未知图形流格式：{stream_format}（可用 png / raw_rgba）')
        if (any(not isinstance(n, int) or isinstance(n, bool) or n < 1 for n in (width, height))
                or not math.isfinite(stall_timeout) or stall_timeout <= 0):
            raise ValueError('图形流宽高必须为正整数，stall_timeout 必须为有限正数')
        if stream_format == 'png' and color_type not in (None, RGB, RGBA):
            raise ValueError('PNG 流颜色类型只能是 None（原样）/ RGB / RGBA')
        lo, hi = frame_range or (0, total_frames)
        if not 0 <= lo <= hi <= total_frames:
            raise ValueError('frame_range 必须在 [0,total_frames] 内且按帧序递增')
        frames = list(range(lo, hi))
        if not frames:
            return stats
        # PNG/Base64/CDP 临时对象 + Pillow 像素/转换副本 + raw 字节均计入每帧预留。
        # 截图为 8 位 RGB/RGBA，24 字节/像素再加固定余量；不把压缩率当作内存保证。
        reserve_bytes = width * height * 24 + 65536
        byte_limit = (max(256 * 1024**2, reserve_bytes) if max_inflight_bytes is None
                      else max_inflight_bytes)
        frame_limit = max(8, workers * 2) if max_inflight_frames is None else max_inflight_frames
        if (any(not isinstance(n, int) or isinstance(n, bool) for n in (frame_limit, byte_limit))
                or frame_limit < 1 or byte_limit < reserve_bytes):
            raise ValueError(f'图形流容量必须为整数且至少为 1 帧、{reserve_bytes} 字节（本画面单帧保守预留）')
        capacity = min(frame_limit, byte_limit // reserve_bytes, len(frames))
        workers = max(1, min(workers, len(frames), capacity))
        stats.workers = workers
        ready: dict[int, bytes] = {}
        produced: set[int] = set()
        reserved: set[int] = set()
        expected = [lo]
        chunks = [frames[k::workers] for k in range(workers)]
        layer = '网页逐帧' if contract == 'native' else '特效图层'
        tag = 'native' if contract == 'native' else 'graphics'
        if frames_dir is not None:
            frames_dir = Path(frames_dir)
            frames_dir.mkdir(parents=True, exist_ok=True)
        if log:
            log(f'[{tag}] {layer}开始流式渲染：{stream_format}，{workers} 路浏览器，'
                f'总在途最多 {capacity} 帧、{capacity * reserve_bytes / 1024**2:.1f} MiB；'
                f'截图前预留，写完才释放，乱序等待也占容量；'
                f'无进展 {stall_timeout:g} 秒即停止，管道写入可取消'
                + ('；保留逐帧 PNG 文件' if frames_dir is not None else ''))

        @contextlib.contextmanager
        def open_tab():
            check()
            # raw 必须直接取 Chrome PNG；任何 RGB/RGBA 切换都在 Pillow 转为 RGBA，
            # 不以首帧不透明为理由丢弃后续帧 alpha。重建也用同一格式与原页面契约。
            tab = ChromeTab(width, height, color_type=None if stream_format == 'raw_rgba' else color_type)
            with condition:
                tabs.add(tab)
            try:
                with tab:
                    check()  # Chrome 初始化期间被取消，不再继续导航/加载页面。
                    tab.open(html, contract=contract)
                    check()
                    yield tab
            finally:
                with condition:
                    tabs.discard(tab)

        def worker(my: list[int]) -> None:
            local = RenderStats(0, 0.0, 1)

            def acquire(f: int) -> bool:
                begin = time.monotonic()
                with condition:
                    while f >= expected[0] + capacity and not stopped():
                        condition.wait(timeout=0.1)
                    local.capacity_wait_seconds += time.monotonic() - begin
                    if stopped():
                        return False
                    reserved.add(f)  # 同一失败帧重试是幂等的，不额外占容量
                    stats.peak_inflight_frames = max(stats.peak_inflight_frames, len(reserved))
                    stats.peak_inflight_bytes = stats.peak_inflight_frames * reserve_bytes
                return True

            def handle(f: int, data: bytes) -> bool:
                if stopped():
                    return False
                # Chrome PNG 的最坏尺寸仍须守约；不允许超大异常截图悄悄越过字节预算。
                if len(data) > width * height * 8 + 65536:
                    raise RenderError(f'第 {f} 帧 PNG 大小异常，超过单帧图形数据预留，已停止')
                # 禁止重建滤镜图的前提：分辨率和位深固定，只允许 RGB/RGBA 的切换。
                if (len(data) < 29 or data[:8] != b'\x89PNG\r\n\x1a\n'
                        or (int.from_bytes(data[16:20], 'big'), int.from_bytes(data[20:24], 'big'))
                        != (width, height) or data[24] != 8 or png_color_type(data) not in (RGB, RGBA)):
                    raise RenderError(f'第 {f} 帧不是固定 {width}×{height} 的 8 位 RGB/RGBA PNG，已停止')
                if frames_dir is not None:
                    begin = time.monotonic()
                    (frames_dir / f'f{f:0{len(str(max(1, total_frames)))}d}.png').write_bytes(data)
                    local.keep_seconds += time.monotonic() - begin
                payload = data
                if stream_format == 'raw_rgba':
                    from PIL import Image
                    begin = time.monotonic()
                    with Image.open(io.BytesIO(data)) as png:
                        if png.size != (width, height):
                            raise RenderError(f'第 {f} 帧截图尺寸 {png.size} 与图形流 {width}×{height} 不一致')
                        png.load()  # 唯一一次 PNG 解码
                        local.decode_seconds += time.monotonic() - begin
                        begin = time.monotonic()
                        rgba = png if png.mode == 'RGBA' else png.convert('RGBA')
                        if rgba is not png:
                            local.color_converted_frames += 1
                        local.color_convert_seconds += time.monotonic() - begin
                        try:
                            begin = time.monotonic()
                            payload = rgba.tobytes()
                            local.raw_pack_seconds += time.monotonic() - begin
                        finally:
                            if rgba is not png:
                                rgba.close()
                    if len(payload) != width * height * 4:
                        raise RenderError(f'第 {f} 帧 RGBA 字节数与画面尺寸不符，已停止')
                with condition:
                    if stopped():
                        return False
                    ready[f] = payload
                    condition.notify_all()
                return True

            def produced_frame(f: int) -> None:
                # shoot_frames 已经释放截图引用，handle 的转换临时对象也已出栈，
                # 这时才允许 writer 完成该帧并归还预留，避免旧帧引用跨进新一轮截图。
                with condition:
                    produced.add(f)
                    condition.notify_all()

            try:
                shoot_frames(my, open_tab, handle, should_stop=stopped, log=log,
                             media_usage=media_usage, before_shoot=acquire,
                             after_shoot=produced_frame, stats=local)
            except BaseException as error:  # noqa: BLE001 —— 第一个错误立即唤醒 writer
                with condition:
                    errors.append(error)
                    abort.set()
                    condition.notify_all()
            finally:
                with condition:
                    for key in ('png_frames', 'png_bytes', 'png_reencoded_frames',
                                'color_converted_frames', 'seek_seconds', 'capture_seconds',
                                'base64_seconds', 'decode_seconds', 'color_convert_seconds',
                                'png_encode_seconds', 'raw_pack_seconds', 'capacity_wait_seconds',
                                'keep_seconds'):
                        setattr(stats, key, getattr(stats, key) + getattr(local, key))
                    condition.notify_all()

        # 非阻塞 fd + 短轮询：FFmpeg 不读时也能检查取消、worker 异常和写入超时。
        # 单靠 writer.join(timeout) 不能解除已经堵在阻塞 os.write 里的线程。
        os.set_blocking(w_fd, False)
        threads = [threading.Thread(target=worker, args=(c,), daemon=True) for c in chunks]
        for thread in threads:
            thread.start()
        last_frame = time.monotonic()
        for f in frames:
            begin = time.monotonic()
            with condition:
                while f not in ready or f not in produced:
                    check()
                    if time.monotonic() - last_frame >= stall_timeout:
                        raise RenderError(f'{layer}等待第 {f} 帧超过 {stall_timeout:g} 秒，'
                                          f'已写入 {stats.frames} 帧 → 检查该时刻页面或特效')
                    condition.wait(timeout=0.1)
                check()
                payload = ready.pop(f)
            stats.order_wait_seconds += time.monotonic() - begin
            view = memoryview(payload)
            last_byte = time.monotonic()
            while view:
                check()
                if time.monotonic() - last_byte >= stall_timeout:
                    raise RenderError(f'合成程序（FFmpeg）超过 {stall_timeout:g} 秒没有接收图形数据，'
                                      f'卡在第 {f} 帧 → 检查编码日志；已取消图形流，不再无限等待')
                begin = time.monotonic()
                try:
                    n = os.write(w_fd, view)
                except BlockingIOError:
                    begin = time.monotonic()
                    select.select([], [w_fd], [], min(0.1, stall_timeout))
                    stats.pipe_wait_seconds += time.monotonic() - begin
                    continue
                except BrokenPipeError as error:
                    raise RenderError('合成程序（FFmpeg）提前关闭了图形管道，已停止截图和写入'
                                      ' → 查看合成编码日志') from error
                stats.pipe_write_seconds += time.monotonic() - begin
                if n <= 0:
                    raise RenderError('图形管道没有写入任何字节，已停止，避免无限等待')
                stats.bytes_written += n
                view = view[n:]
                last_byte = time.monotonic()
            # 清掉 writer 的引用后再放行新截图，避免上一帧 raw 与新帧在预算外重叠。
            del view, payload
            with condition:
                reserved.remove(f)
                produced.remove(f)
                expected[0] = f + 1
                stats.frames += 1
                condition.notify_all()
            last_frame = time.monotonic()
            if progress and stats.frames % 200 == 0:
                progress(stats.frames, len(frames))
            if log and stats.frames % 400 == 0:
                log(f'[{tag}] {layer}已按帧序写入 {stats.frames}/{len(frames)} 帧')
        check()
        for thread in threads:
            # 页面已经完成，只剩关闭浏览器；依然检查错误，不无限 join。
            while thread.is_alive():
                check()
                if time.monotonic() - last_frame > stall_timeout:
                    raise RenderError('图形帧已写完，但浏览器没有按时退出，已停止')
                thread.join(timeout=0.1)
        check()
        stats.seconds = time.monotonic() - started
        if log:
            log(f'[{tag}] {stats}')
        return stats
    finally:
        abort.set()
        with condition:
            condition.notify_all()
            active = list(tabs)
        # 失败不等正在执行的 CDP 命令 120 秒：杀自己的浏览器，让 socket 立即断开。
        # 不从另一线程 close fd（存在 fd 复用竞态），w_fd 始终由本函数独占关闭。
        for tab in active:
            with contextlib.suppress(OSError):
                if tab.proc.poll() is None:
                    tab.proc.kill()
        with contextlib.suppress(OSError):
            os.close(w_fd)
        deadline = time.monotonic() + 2.0
        for thread in threads:
            thread.join(timeout=max(0.0, deadline - time.monotonic()))


__all__ = [
    'find_chrome','ChromeTab', 'render_frames', 'render_frames_stream', 'frame_pattern', 'RenderStats', 'RenderError',
    'shoot_frames', 'CHROME']
