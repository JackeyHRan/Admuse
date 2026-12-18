import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";
import tailwindcss from "@tailwindcss/vite";
import path from "node:path";
import { fileURLToPath } from "node:url";

// 默认 base 为 "/"（站点根部署）。挂在反代子路径下时设 STUDIO_PUBLIC_BASE=/your-prefix/，
// 或设 STUDIO_PUBLIC_BASE=./ 产出相对路径的 dist（同一份产物可放任意前缀下）。
const base = process.env.STUDIO_PUBLIC_BASE || '/';
if (base !== './' && !/^\/(?:[A-Za-z0-9_-]+\/)*$/.test(base)) throw new Error('STUDIO_PUBLIC_BASE must be ./ or a local URL prefix ending with /');
const prefix = base === './' || base === '/' ? '' : base.replace(/\/$/, '');

export default defineConfig({
  base,
  plugins: [react(), tailwindcss()],
  resolve: {
    alias: { "@": path.resolve(path.dirname(fileURLToPath(import.meta.url)), "src") },
    dedupe: ["react", "react-dom"],
  },
  optimizeDeps: {
    include: [
      "react",
      "react-dom",
      "react-dom/client",
      "react/jsx-runtime",
      "react/jsx-dev-runtime",
      "@monaco-editor/react",
      "dompurify",
      "marked",
      "monaco-editor/editor/editor.api",
      "monaco-editor/languages/definitions/python/register",
    ],
  },
  server: {
    port: 5174,
    proxy: {
      "/api": "http://localhost:8777",
      "/media": "http://localhost:8777",
      "/media-html": "http://localhost:8777",
      ...(prefix
        ? {
            [`${prefix}/api`]: { target: "http://localhost:8777", changeOrigin: true, rewrite: (p: string) => p.slice(prefix.length) },
            [`${prefix}/media`]: { target: "http://localhost:8777", changeOrigin: true, rewrite: (p: string) => p.slice(prefix.length) },
          }
        : {}),
    },
  },
  build: {
    outDir: "dist",
    /* 不清空 dist：服务进程直接挂 dist 对外服务，清空会让发布那几秒里旧标签动态 import 的
       chunk 直接 404（工单页、文件预览等懒加载路由当场报错）。产物文件名带内容哈希，
       旧文件留着只多占几 MB；超期未引用的由 scripts/prune-dist-assets.mjs 清理。 */
    emptyOutDir: false,
    /* vite 的 chunk 体积告警按「最大合法单块 = monaco 编辑器内核」抬高：
       monaco 只在打开画布编辑器时按需加载，内部循环依赖不宜强拆。
       逐块预算由 scripts/check-chunk-sizes.mjs 在构建后断言（普通块 ≤500 kB）。 */
    chunkSizeWarningLimit: 3000,
    rollupOptions: {
      output: {
        /* 第三方按用途切块，避免全部并进首屏 index：marked/dompurify 只在渲染 Markdown 用，
           react 全家桶独立走缓存。
           注意不要把 monaco 单列成块：它由 lazy(CanvasEditor) 动态引入，天然自成一块；
           强行 manualChunks 会把 index 也依赖的共享模块拽进 monaco 块，index.html 就会
           modulepreload 整个编辑器内核（首屏多 2.7 MB），比不切还差。 */
        manualChunks(id: string) {
          if (!id.includes("node_modules")) return;
          /* monaco / xyflow 及其依赖不指定分块：交给 Rollup 留在各自的 lazy 动态边界里 */
          if (
            id.includes("monaco-editor") ||
            id.includes("@xyflow") ||
            id.includes("d3-") ||
            id.includes("zustand") ||
            id.includes("classcat") ||
            id.includes("use-sync-external-store")
          ) {
            return;
          }
          if (id.includes("marked") || id.includes("dompurify")) return "markdown";
          if (/[\\/]node_modules[\\/](react|react-dom|scheduler)[\\/]/.test(id)) return "react";
          return "vendor";
        },
      },
    },
  },
});
