// 构建不清空 dist（见 vite.config.ts 的 emptyOutDir），旧哈希产物会一直留着。
// 每次构建都会重写当前产物，所以「一周没被重写过」只可能是过期版本，删掉即可；
// 留一周是为了给还开着旧标签的页面（含发布回退）留余地。
import { readdirSync, statSync, unlinkSync } from "node:fs";
import path from "node:path";

const KEEP_MS = 7 * 24 * 3600 * 1000;
const dir = path.resolve(process.cwd(), "dist/assets");
const now = Date.now();
let removed = 0;
for (const name of readdirSync(dir)) {
  const file = path.join(dir, name);
  try {
    if (statSync(file).isFile() && now - statSync(file).mtimeMs > KEEP_MS) {
      unlinkSync(file);
      removed += 1;
    }
  } catch { /* 构建与清理不能因为单个文件失败而中断 */ }
}
console.log(`[prune-assets] 清理超过 7 天的旧产物 ${removed} 个`);
