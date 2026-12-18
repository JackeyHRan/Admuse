// 构建后体积闸门：monaco 内核单独给预算（只在打开画布编辑器时按需加载），
// 其余任何 chunk 超 500 kB 直接让构建失败——vite 的全局告警改成这条按块断言。
import { readdirSync, statSync } from "node:fs";
import path from "node:path";

const KB = 1024;
const LIMIT_DEFAULT = 500 * KB;
const LIMIT_EDITOR = 3000 * KB; // 画布编辑器块（monaco 内核 + 语言包，lazy 独占，首屏不加载）

const dist = path.resolve(process.cwd(), "dist/assets");
const rows = readdirSync(dist)
  .filter((f) => f.endsWith(".js") || f.endsWith(".css"))
  .map((f) => ({ f, size: statSync(path.join(dist, f)).size }))
  .sort((a, b) => b.size - a.size);

const over = rows.filter(({ f, size }) => {
  const limit = /^(monaco|CanvasEditor)[-.]/.test(f) ? LIMIT_EDITOR : LIMIT_DEFAULT;
  return size > limit;
});

const top = rows.slice(0, 6)
  .map(({ f, size }) => `  ${(size / KB).toFixed(0).padStart(6)} kB  ${f}`)
  .join("\n");
console.log(`[chunk-sizes] 最大 6 块：\n${top}`);

if (over.length) {
  console.error(`[chunk-sizes] ✗ 超预算：${over.map(({ f, size }) => `${f}=${(size / KB).toFixed(0)}kB`).join(", ")}`);
  process.exit(1);
}
console.log(`[chunk-sizes] ✓ 全部在预算内（普通块 ≤500 kB / 画布编辑器块 ≤3000 kB，共 ${rows.length} 块）`);
