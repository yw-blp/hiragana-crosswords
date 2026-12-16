import { copyFileSync, mkdirSync } from "node:fs";
import { dirname, resolve } from "node:path";
import { fileURLToPath } from "node:url";

const version = process.argv[2];
if (!/^\d+$/.test(version ?? "")) {
    console.error("usage: npm run sync-bundle -- <version number, e.g. 1>");
    process.exit(1);
}

const here = dirname(fileURLToPath(import.meta.url));
const source = resolve(here, `../../engine/data/bundles/puzzles_v${version}.db`);
const target = resolve(here, "../assets/puzzles.db");

mkdirSync(dirname(target), { recursive: true });
copyFileSync(source, target);
console.log(`copied ${source} -> ${target}`);