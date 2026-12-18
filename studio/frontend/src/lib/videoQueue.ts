const TIMEOUT_MS = 8_000;


const TOUCH_GRACE_MS = 3_000;
const touchAt = new WeakMap<HTMLVideoElement, number>();
const touchHdl = new WeakMap<HTMLVideoElement, () => void>();
function recentlyTouched(el: HTMLVideoElement): boolean {
  return Date.now() - (touchAt.get(el) || 0) < TOUCH_GRACE_MS;
}

const queue: HTMLVideoElement[] = [];
let inflight: HTMLVideoElement | null = null;
let inflightResolve: (() => void) | null = null;
let pumping = false;

function hasSrc(el: HTMLVideoElement): boolean {
  return Boolean(el.getAttribute("src")) || Boolean(el.currentSrc) || el.querySelector("source") != null;
}

function loadOne(el: HTMLVideoElement): Promise<void> {
  inflightResolve = null;
  return new Promise<void>((resolve) => {
    /* 无源 / 已卸载 / metadata 已就绪：立即放行，不占队列 */
    if (!el.isConnected || !hasSrc(el) || el.readyState >= 1) {
      resolve();
      return;
    }
    let done = false;
    const cut = () => {


      if (!el.isConnected || !el.paused || el.networkState !== HTMLMediaElement.NETWORK_LOADING) return;
      if (recentlyTouched(el)) { window.setTimeout(cut, 1000); return; }
      el.load();
    };
    const finish = () => {
      if (done) return;
      done = true;
      inflightResolve = null;
      el.removeEventListener("loadedmetadata", onMeta);
      el.removeEventListener("error", onErr);
      el.removeEventListener("play", onPlay);
      window.clearTimeout(timer);
      /* 切回 none：已加载的 metadata/首帧保留，但不再向前预取数据 */
      if (el.isConnected) el.preload = "none";
      cut();
      resolve();
    };
    const onMeta = () => finish();
    const onErr = () => finish();
    const onPlay = () => finish(); /* 用户已开始播放：浏览器自会取数 */
    const timer = window.setTimeout(finish, TIMEOUT_MS);
    el.addEventListener("loadedmetadata", onMeta);
    el.addEventListener("error", onErr);
    el.addEventListener("play", onPlay);
    inflightResolve = () => finish();
    const begin = () => {
      el.preload = "metadata";
      /* 已经在取（如刚点过播放暂停了）就只等事件，不重复 load() 重取 */
      if (el.networkState !== HTMLMediaElement.NETWORK_LOADING) el.load();
    };


    if (recentlyTouched(el)) {
      window.setTimeout(() => { if (done) return; recentlyTouched(el) ? finish() : begin(); }, TOUCH_GRACE_MS);
    } else {
      begin();
    }
  });
}

async function pump(): Promise<void> {
  if (pumping) return;
  pumping = true;
  try {
    for (;;) {
      const el = queue.shift();
      if (!el) return;
      if (!el.isConnected || el.readyState >= 1 || !hasSrc(el)) continue;
      inflight = el;
      await loadOne(el);
      inflight = null;
      inflightResolve = null;
    }
  } finally {
    pumping = false;
  }
}

/* 入队并启动泵；返回清理函数（<Video> 组件 effect 的 cleanup 直接返回它） */
export function registerVideo(el: HTMLVideoElement): () => void {
  if (el === inflight || queue.includes(el)) return () => {};
  /* 记录用户触碰时刻（原生控件点击会派发到元素）：宽限窗口内队列不重置元素 */
  const touch = () => { touchAt.set(el, Date.now()); };
  el.addEventListener("pointerdown", touch);
  el.addEventListener("click", touch);
  touchHdl.set(el, touch);
  queue.push(el);
  void pump();
  return () => unregisterVideo(el);
}

export function unregisterVideo(el: HTMLVideoElement): void {
  const t = touchHdl.get(el);
  if (t) {
    el.removeEventListener("pointerdown", t);
    el.removeEventListener("click", t);
    touchHdl.delete(el);
  }
  const i = queue.indexOf(el);
  if (i >= 0) queue.splice(i, 1);
  if (inflight === el && inflightResolve) {
    const r = inflightResolve;
    inflightResolve = null;
    r(); /* 在飞的元素被卸载/换源：立即放行，推进下一条 */
  }
}
