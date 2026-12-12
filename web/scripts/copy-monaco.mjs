// Copies Monaco's prebuilt AMD bundle into public/monaco/vs so the editor is served from
// our own origin (no CDN). Runs automatically before `dev` and `build`.
import { cpSync, existsSync, mkdirSync, readFileSync, rmSync, writeFileSync } from "node:fs";
import { createRequire } from "node:module";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";

const require = createRequire(import.meta.url);
const root = join(dirname(fileURLToPath(import.meta.url)), "..");
const pkgDir = dirname(require.resolve("monaco-editor/package.json"));
const { version } = JSON.parse(readFileSync(join(pkgDir, "package.json"), "utf8"));
const source = join(pkgDir, "min", "vs");
const target = join(root, "public", "monaco", "vs");
const stamp = join(root, "public", "monaco", ".version");

if (!existsSync(source)) {
  console.error(`[copy-monaco] ${source} not found; is monaco-editor installed?`);
  process.exit(1);
}

if (existsSync(stamp) && readFileSync(stamp, "utf8").trim() === version && existsSync(target)) {
  console.log(`[copy-monaco] monaco-editor ${version} already in public/monaco`);
  process.exit(0);
}

rmSync(join(root, "public", "monaco"), { recursive: true, force: true });
mkdirSync(target, { recursive: true });
cpSync(source, target, { recursive: true });
writeFileSync(stamp, `${version}\n`);
console.log(`[copy-monaco] copied monaco-editor ${version} to public/monaco/vs`);
