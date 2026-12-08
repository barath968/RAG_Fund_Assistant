/**
 * Vercel build helper: bake FUNDFACHS_API_BASE into config.js for the browser.
 * Usage: node write-config.mjs
 */
import { writeFileSync } from "node:fs";
import { fileURLToPath } from "node:url";
import { dirname, join } from "node:path";

const dir = dirname(fileURLToPath(import.meta.url));
const DEFAULT_API = "https://ragfundassistant-production.up.railway.app";
const base = (process.env.FUNDFACHS_API_BASE || DEFAULT_API).replace(/\/$/, "");
const out = join(dir, "config.js");
writeFileSync(
  out,
  `window.FUNDFACHS_API_BASE = ${JSON.stringify(base)};\n`,
  "utf8"
);
console.log(`Wrote ${out} with FUNDFACHS_API_BASE=${JSON.stringify(base)}`);
