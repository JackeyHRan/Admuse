const CACHE_PREFIX = "admuse-studio-shell-";
const SHELL_VERSION = /*__SHELL_VERSION__*/ "v6-dev" /*__END_SHELL_VERSION__*/;
const CACHE_NAME = `${CACHE_PREFIX}${SHELL_VERSION}`;
const API_CACHE_PREFIX = "admuse-studio-api-";
const THUMB_CACHE_PREFIX = "admuse-studio-thumb-";
const API_CACHE_NAME = `${API_CACHE_PREFIX}v2`;
const THUMB_CACHE_NAME = `${THUMB_CACHE_PREFIX}v2`;
const MAX_ASSET_ENTRIES = 200;
const MAX_API_ENTRIES = 80;
const MAX_THUMB_ENTRIES = 80;
const NAV_TIMEOUT_MS = 900;
const OFFLINE_API_TIMEOUT_MS = 900;
const ONLINE_SNAPSHOT_TIMEOUT_MS = 12000;

const openCache = (() => {
  const handles = new Map();
  return (name) => {
    if (!handles.has(name)) handles.set(name, caches.open(name));
    return handles.get(name);
  };
})();
const trimWrites = new Map();

const PRECACHE_ASSETS = /*__PRECACHE_ASSETS__*/ [
  "./favicon.svg",
  "./favicon-32.png",
  "./favicon-16.png",
  "./pwa-192.png",
  "./apple-touch-icon.png",
] /*__END_PRECACHE_ASSETS__*/;

// 记录最近一次对服务端探针的可达状态：
// 后端不可达（网络切换、VPN 断开等）时请求可能长时间挂起，利用该状态将只读 API 快速回退至本地快照。
let intranetReachable = true;

const OFFLINE_HTML = `<!doctype html>
<html lang="zh-CN">
<head>
  <meta charset="UTF-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1.0, viewport-fit=cover" />
  <title>服务未连接 · admuse studio</title>
  <style>
    body { margin: 0; min-height: 100dvh; display: flex; align-items: center; justify-content: center;
      padding: 24px; background: #f5f5f7; color: #1d1d1f; -webkit-font-smoothing: antialiased;
      font-family: -apple-system, BlinkMacSystemFont, "SF Pro Text", "PingFang SC", "Noto Sans SC", sans-serif; }
    .card { width: 100%; max-width: 380px; background: #ffffff; border: 1px solid rgba(0,0,0,.06);
      border-radius: 20px; padding: 28px 24px; text-align: center;
      box-shadow: 0 12px 32px rgba(0,0,0,.06), 0 2px 6px rgba(0,0,0,.03); }
    .badge { display: inline-flex; align-items: center; gap: 6px; margin-bottom: 12px; padding: 4px 10px;
      border-radius: 999px; background: rgba(255,149,0,.12); color: #b26200; font-size: 12px; font-weight: 600; }
    h1 { margin: 0 0 8px; font-size: 16px; font-weight: 600; letter-spacing: -0.015em; }
    p { margin: 0 0 22px; font-size: 13px; line-height: 1.65; color: #6e6e73; }
    button { height: 38px; padding: 0 22px; border: 0; border-radius: 999px; background: #007aff;
      color: #ffffff; font-size: 14px; font-weight: 500; cursor: pointer;
      box-shadow: 0 2px 8px rgba(0,122,255,.24); transition: transform .15s ease, background .15s ease; }
    button:active { transform: scale(0.96); background: #0062cc; }
  </style>
</head>
<body>
  <div class="card">
    <div class="badge">服务未连接</div>
    <h1>无法连接 admuse studio 服务</h1>
    <p>请确认 studio 后端服务正在运行、网络可达后重试。</p>
    <button type="button" onclick="location.reload()">重新加载</button>
  </div>
</body>
</html>`;

function allowsSwCache(resp, { rejectPrivate = false } = {}) {
  if (!resp || !resp.ok || resp.type !== "basic" || resp.redirected) return false;
  const cc = (resp.headers.get("cache-control") || "").toLowerCase();
  if (cc.includes("no-store")) return false;
  if (rejectPrivate && cc.includes("private")) return false;
  return true;
}

function normalizeRelPath(rawRel) {
  let decoded = rawRel;
  try {
    decoded = decodeURIComponent(rawRel);
  } catch {
    // 含非法百分号编码的歧义路径一律绕过 SW 缓存
    return null;
  }
  const parts = [];
  for (const seg of decoded.split("/")) {
    if (!seg || seg === ".") continue;
    if (seg === "..") {
      if (parts.length === 0) return null;
      parts.pop();
      continue;
    }
    parts.push(seg);
  }
  return parts.join("/");
}

function isCacheableHtml(resp) {
  if (!allowsSwCache(resp)) return false;
  const ct = (resp.headers.get("content-type") || "").toLowerCase();
  return ct.includes("text/html");
}

function isCacheableAsset(resp) {
  if (!allowsSwCache(resp, { rejectPrivate: true })) return false;
  const ct = (resp.headers.get("content-type") || "").toLowerCase();
  return !ct.includes("text/html");
}

function isCacheableJson(resp) {
  if (!allowsSwCache(resp)) return false;
  const ct = (resp.headers.get("content-type") || "").toLowerCase();
  return ct.includes("application/json");
}

function isCacheableImage(resp) {
  if (!allowsSwCache(resp)) return false;
  const ct = (resp.headers.get("content-type") || "").toLowerCase();
  return ct.startsWith("image/");
}

function isReadOnlySnapshotApi(rel) {
  if (!rel.startsWith("api/")) return false;
  if (
    rel === "api/me" ||
    rel === "api/agent/active" ||
    rel === "api/dev-mode" ||
    /^api\/chat\/[^/]+\/(?:live|queue)$/.test(rel)
  ) {
    return false;
  }
  return /^api\/(?:sessions|jobs|personas|samples|skills|models|fx|sfx|bgm)(?:\/|$)/.test(
    rel,
  );
}

function withOfflineHeader(resp) {
  const headers = new Headers(resp.headers);
  headers.set("X-Studio-From-Cache", "1");
  return new Response(resp.body, {
    status: resp.status,
    statusText: resp.statusText,
    headers,
  });
}

async function fetchWithTimeout(req, timeoutMs) {
  const ctrl = new AbortController();
  const timer = setTimeout(() => ctrl.abort(), timeoutMs);
  try {
    return await fetch(req, { signal: ctrl.signal });
  } finally {
    clearTimeout(timer);
  }
}

async function trimCache(cache, name, maxEntries) {
  const count = (trimWrites.get(name) || 0) + 1;
  trimWrites.set(name, count);
  if (count % 20 !== 0) return;
  const keys = await cache.keys();
  if (keys.length <= maxEntries) return;
  const overflow = keys.length - maxEntries;
  for (let i = 0; i < overflow; i++) {
    await cache.delete(keys[i]);
  }
}

async function precacheAppShell(cache, scopeUrl) {
  const shellResp = await fetch(scopeUrl.href, { cache: "no-cache" }).catch(() => null);
  if (isCacheableHtml(shellResp)) {
    await cache.put(scopeUrl.href, shellResp);
  }
  const queue = PRECACHE_ASSETS.slice();
  const workers = Array.from({ length: Math.min(2, queue.length) }, async () => {
    while (queue.length > 0) {
      const item = queue.shift();
      if (!item) break;
      try {
        const u = new URL(item, scopeUrl).href;
        if (await cache.match(u)) continue;
        const r = await fetch(u);
        if (isCacheableAsset(r)) await cache.put(u, r);
      } catch {
        /* 单项失败不阻塞整体安装 */
      }
    }
  });
  await Promise.all(workers);
}

self.addEventListener("install", (event) => {
  const isFirstInstall = !self.registration.active;
  event.waitUntil(
    (async () => {
      try {
        const cache = await openCache(CACHE_NAME);
        const scopeUrl = new URL("./", self.registration.scope);
        await precacheAppShell(cache, scopeUrl);
      } catch {
        /* 离线或待鉴权时不阻塞安装 */
      }
      if (isFirstInstall) await self.skipWaiting();
    })(),
  );
});

self.addEventListener("activate", (event) => {
  event.waitUntil(
    (async () => {
      const names = await caches.keys();
      await Promise.all(
        names
          .filter(
            (n) =>
              (n.startsWith(CACHE_PREFIX) && n !== CACHE_NAME) ||
              (n.startsWith(API_CACHE_PREFIX) && n !== API_CACHE_NAME) ||
              (n.startsWith(THUMB_CACHE_PREFIX) && n !== THUMB_CACHE_NAME),
          )
          .map((n) => caches.delete(n)),
      );
      await self.clients.claim();
    })(),
  );
});

self.addEventListener("message", (event) => {
  if (event.data && event.data.type === "SKIP_WAITING") {
    void self.skipWaiting();
  } else if (event.data && event.data.type === "STUDIO_INTRANET_STATE") {
    intranetReachable = Boolean(event.data.online);
  } else if (event.data && event.data.type === "STUDIO_SHOW_NOTIFICATION" && typeof event.data.title === "string") {
    event.waitUntil(
      self.registration
        .showNotification(event.data.title, event.data.options || {})
        .catch((err) => console.warn("[studio-sw] showNotification failed:", err)),
    );
  }
});

self.addEventListener("notificationclick", (event) => {
  event.notification.close();
  const data = event.notification.data || {};
  const targetHash = typeof data.hash === "string" && data.hash.startsWith("#/") ? data.hash : "#/jobs";
  const scopeUrl = new URL("./", self.registration.scope);
  const targetUrl = new URL(targetHash, scopeUrl).href;

  event.waitUntil(
    (async () => {
      const winClients = await self.clients.matchAll({ type: "window", includeUncontrolled: true });
      for (const client of winClients) {
        try {
          const cu = new URL(client.url);
          if (cu.origin === scopeUrl.origin && cu.pathname.startsWith(scopeUrl.pathname)) {
            if ("focus" in client) await client.focus();
            client.postMessage({ type: "STUDIO_NAVIGATE_HASH", hash: targetHash });
            return;
          }
        } catch {
          /* ignore */
        }
      }
      if (self.clients.openWindow) {
        await self.clients.openWindow(targetUrl);
      }
    })(),
  );
});

self.addEventListener("fetch", (event) => {
  const req = event.request;
  if (req.method !== "GET" || req.headers.has("range")) return;

  const url = new URL(req.url);
  const scopeUrl = new URL("./", self.registration.scope);
  if (url.origin !== scopeUrl.origin || !url.pathname.startsWith(scopeUrl.pathname)) return;
  if (url.searchParams.has("code") || url.searchParams.has("state") || url.searchParams.has("ticket")) return;

  const rawRel = url.pathname.slice(scopeUrl.pathname.length).replace(/^\/+/, "");
  const rel = normalizeRelPath(rawRel);
  if (rel === null) return;

  // 实时探针接口：不缓存，仅借此同步服务端可达标记
  if (rel === "api/me" || rel === "api/agent/active") {
    event.respondWith(
      (async () => {
        if (!self.navigator.onLine) {
          intranetReachable = false;
          return Response.error();
        }
        try {
          const resp = await fetch(req);
          if (resp.status < 500) intranetReachable = true;
          return resp;
        } catch (err) {
          intranetReachable = false;
          throw err;
        }
      })(),
    );
    return;
  }

  // 卡片小图缩略图兜底（仅限带 thumb 参数的小体积图片，不缓存原视频与大图）
  if (url.searchParams.has("thumb") && (rel === "media" || rel.startsWith("api/"))) {
    event.respondWith(
      (async () => {
        const thumbCache = await openCache(THUMB_CACHE_NAME);
        const cachedPromise = thumbCache.match(req);
        if (!self.navigator.onLine) {
          const cached = await cachedPromise;
          if (cached) return cached;
          return Response.error();
        }
        try {
          const resp = !intranetReachable
            ? await fetchWithTimeout(req, OFFLINE_API_TIMEOUT_MS)
            : await fetch(req);
          if (isCacheableImage(resp)) {
            const copy = resp.clone();
            event.waitUntil(thumbCache.put(req, copy).then(() => trimCache(thumbCache, THUMB_CACHE_NAME, MAX_THUMB_ENTRIES)));
          }
          return resp;
        } catch (err) {
          const cached = await cachedPromise;
          if (cached) return cached;
          throw err;
        }
      })(),
    );
    return;
  }

  // 只读列表/详情 API 快照兜底（服务端可达时走实时网络并异步更新快照；不可达时快速回退上次快照）
  if (isReadOnlySnapshotApi(rel)) {
    event.respondWith(
      (async () => {
        const apiCache = await openCache(API_CACHE_NAME);
        const cachedPromise = apiCache.match(req);
        if (!self.navigator.onLine) {
          intranetReachable = false;
          const cached = await cachedPromise;
          if (cached) return withOfflineHeader(cached);
          return Response.error();
        }
        try {
          const resp = !intranetReachable
            ? await fetchWithTimeout(req, OFFLINE_API_TIMEOUT_MS)
            : await fetchWithTimeout(req, ONLINE_SNAPSHOT_TIMEOUT_MS);
          if (resp.status < 500) intranetReachable = true;
          if (isCacheableJson(resp)) {
            const copy = resp.clone();
            event.waitUntil(apiCache.put(req, copy).then(() => trimCache(apiCache, API_CACHE_NAME, MAX_API_ENTRIES)));
          }
          return resp;
        } catch (err) {
          if (!self.navigator.onLine) intranetReachable = false;
          const cached = await cachedPromise;
          if (cached) return withOfflineHeader(cached);
          throw err;
        }
      })(),
    );
    return;
  }

  if (
    rel === "sw.js" ||
    rel === "manifest.json" ||
    rel === "api" ||
    rel.startsWith("api/") ||
    rel.startsWith("media") ||
    rel.startsWith("hook-cards/")
  ) {
    return;
  }

  // 页面导航：有本地 App Shell 缓存时加 900ms 短超时，避免服务不可达时白屏十几秒；
  // 服务可达时网关鉴权跳转与新版 HTML 均可原样生效。
  if (req.mode === "navigate") {
    event.respondWith(
      (async () => {
        const cache = await openCache(CACHE_NAME);
        const cachedShell =
          (await cache.match(scopeUrl.href)) ||
          (await cache.match(new URL("./index.html", scopeUrl).href));

        if (!self.navigator.onLine && cachedShell) {
          intranetReachable = false;
          return cachedShell;
        }

        try {
          const resp = cachedShell
            ? await fetchWithTimeout(req, NAV_TIMEOUT_MS)
            : await fetchWithTimeout(req, 3500);
          intranetReachable = true;
          if (isCacheableHtml(resp)) {
            void cache.put(scopeUrl.href, resp.clone());
          }
          return resp;
        } catch {
          intranetReachable = false;
          if (cachedShell) return cachedShell;
          return new Response(OFFLINE_HTML, {
            status: 200,
            headers: { "Content-Type": "text/html; charset=utf-8", "Cache-Control": "no-store" },
          });
        }
      })(),
    );
    return;
  }

  if (rel.startsWith("assets/")) {
    event.respondWith(
      (async () => {
        const cache = await openCache(CACHE_NAME);
        const cached = await cache.match(req);
        if (cached) return cached;
        const resp = await fetch(req);
        if (isCacheableAsset(resp)) {
          const copy = resp.clone();
          event.waitUntil(cache.put(req, copy).then(() => trimCache(cache, CACHE_NAME, MAX_ASSET_ENTRIES)));
        }
        return resp;
      })(),
    );
    return;
  }

  if (rel.startsWith("fonts/") || /\.(?:png|svg|ico|webp)$/i.test(rel)) {
    event.respondWith(
      (async () => {
        const cache = await openCache(CACHE_NAME);
        const cached = await cache.match(req, { ignoreSearch: true });
        const networkFetch = fetchWithTimeout(req, 2500)
          .then((resp) => {
            if (isCacheableAsset(resp)) {
              void cache.put(req, resp.clone());
            }
            return resp;
          })
          .catch(() => null);
        if (cached) {
          event.waitUntil(networkFetch);
          return cached;
        }
        const fresh = await networkFetch;
        if (fresh) return fresh;
        return Response.error();
      })(),
    );
  }
});
