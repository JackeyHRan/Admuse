// 构建后生成 PWA App Shell 离线预缓存清单并写入 dist/sw.js：
// 只预缓存图标与 index.html 直接声明的核心入口 JS/CSS，避免安装阶段抓取全部懒加载路由块。
import { createHash } from "node:crypto";
import { existsSync, readFileSync, statSync, writeFileSync } from "node:fs";
import path from "node:path";

const distDir = path.resolve(process.cwd(), "dist");
const indexHtmlPath = path.join(distDir, "index.html");
const swPath = path.join(distDir, "sw.js");

function generateAppShell() {
  if (!existsSync(indexHtmlPath) || !existsSync(swPath)) {
    throw new Error("dist/index.html 或 dist/sw.js 不存在");
  }

  const SKIP_HEAVY = /^(CanvasEditor|monaco|editor\.worker)[-.]/;

  const indexHtml = readFileSync(indexHtmlPath, "utf8");
  const discovered = new Set();

  function recordAsset(relAsset) {
    const clean = relAsset.replace(/^\.?\/+/, "");
    const baseName = path.basename(clean);
    if (SKIP_HEAVY.test(baseName)) return;
    const fullPath = path.join(distDir, clean);
    if (!existsSync(fullPath) || !statSync(fullPath).isFile()) return;
    discovered.add(`./${clean}`);
  }

  // 1. 静态图标与 PWA 基础资源
  for (const icon of [
    "favicon.svg",
    "favicon-32.png",
    "favicon-16.png",
    "pwa-192.png",
    "apple-touch-icon.png",
  ]) {
    recordAsset(icon);
  }

  // 2. 从 dist/index.html 提取入口 JS/CSS（懒加载路由块由 SW 在首次访问时按需写入 Cache）
  for (const m of indexHtml.matchAll(/(?:src|href)=["'](\.?\/?assets\/[A-Za-z0-9_.-]+\.(?:js|css))["']/g)) {
    recordAsset(m[1]);
  }

  const precacheList = Array.from(discovered).sort();
  let totalBytes = Buffer.byteLength(indexHtml, "utf8");
  for (const rel of precacheList) {
    totalBytes += statSync(path.join(distDir, rel.slice(2))).size;
  }

  const hash = createHash("sha256")
    .update(indexHtml)
    .update(precacheList.join("\n"))
    .digest("hex")
    .slice(0, 8);
  const shellVersion = `v7-${hash}`;

  let swCode = readFileSync(swPath, "utf8");
  swCode = swCode.replace(
    /\/\*__SHELL_VERSION__\*\/[\s\S]*?\/\*__END_SHELL_VERSION__\*\//,
    `/*__SHELL_VERSION__*/ ${JSON.stringify(shellVersion)} /*__END_SHELL_VERSION__*/`,
  );
  swCode = swCode.replace(
    /\/\*__PRECACHE_ASSETS__\*\/[\s\S]*?\/\*__END_PRECACHE_ASSETS__\*\//,
    `/*__PRECACHE_ASSETS__*/ ${JSON.stringify(precacheList, null, 2)} /*__END_PRECACHE_ASSETS__*/`,
  );
  writeFileSync(swPath, swCode, "utf8");

  console.log(
    `[app-shell] ✓ 已生成离线预缓存清单（${shellVersion}，共 ${precacheList.length} 项，总计 ${(totalBytes / 1024).toFixed(0)} kB）`,
  );
}

try {
  generateAppShell();
} catch (error) {
  console.error("[app-shell] ✗ 离线预缓存生成失败：", error instanceof Error ? error.message : error);
  process.exitCode = 1;
}
