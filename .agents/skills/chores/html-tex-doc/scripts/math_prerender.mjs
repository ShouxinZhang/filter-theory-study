#!/usr/bin/env node
/* 构建期公式预渲染（MathJax 4.1.3，由 mathpre.py 调用，不直接使用）。
 * 一次性模式（默认）或常驻模式（--daemon，按行 NDJSON 请求/响应）：
 * 请求: {"macros": {...}, "fontURL": "...", "containerWidth": 640, "items": [{"tex": "...", "display": true}, ...], "css": true}
 * 响应: {"version": "4.1.3", "html": ["<mjx-container ...>", ...], "css": "..."}
 * 每条公式独立转换、互不依赖，因此结果可以逐条缓存。 */
import { createRequire } from "node:module";
import { readdirSync, readFileSync } from "node:fs";
import { dirname, join } from "node:path";
import { createInterface } from "node:readline";

const require = createRequire(import.meta.url);
require("@mathjax/src/cjs/util/asyncLoad/node.js");
const { mathjax } = require("@mathjax/src/cjs/mathjax.js");
const { TeX } = require("@mathjax/src/cjs/input/tex.js");
const { CHTML } = require("@mathjax/src/cjs/output/chtml.js");
const { liteAdaptor } = require("@mathjax/src/cjs/adaptors/liteAdaptor.js");
const { RegisterHTMLHandler } = require("@mathjax/src/cjs/handlers/html.js");
const { MathJaxNewcmFont } = require("@mathjax/mathjax-newcm-font/cjs/chtml.js");

const version = require("@mathjax/src/package.json").version;
const adaptor = liteAdaptor();
RegisterHTMLHandler(adaptor);

const SKIP_PKGS = new Set(["colorv2", "setoptions", "require", "autoload", "bboldx", "fontsizev3", "noerrors"]);
const texDir = join(dirname(require.resolve("@mathjax/src/cjs/input/tex.js")), "tex");
const ALL_PKGS = [];
for (const entry of readdirSync(texDir, { withFileTypes: true })) {
  if (!entry.isDirectory() || SKIP_PKGS.has(entry.name)) continue;
  const sub = join(texDir, entry.name);
  const cfg = readdirSync(sub).find((f) => f.endsWith("Configuration.js") && !f.startsWith("All"));
  if (cfg) {
    require(join(sub, cfg));
    ALL_PKGS.push(entry.name);
  }
}

const MATH_FONT_CHUNKS = [
  "latin", "latin-b", "latin-i", "latin-bi",
  "double-struck", "fraktur", "script",
  "sans-serif", "sans-serif-r", "sans-serif-b", "sans-serif-i", "sans-serif-bi",
  "monospace", "calligraphic", "math", "symbols", "symbols-b-i",
  "greek", "arrows", "marrows", "accents", "accents-b-i", "shapes", "mshapes", "variants",
];

const fontCache = new Map();

async function getFont(fontURL) {
  const key = fontURL || "mathjax-fonts";
  if (fontCache.has(key)) return fontCache.get(key);
  const font = new MathJaxNewcmFont({ fontURL: key });
  for (const name of MATH_FONT_CHUNKS) {
    const file = MathJaxNewcmFont.dynamicFiles?.[name];
    if (file) await mathjax.handleRetriesFor(() => font.loadDynamicFile(file));
  }
  fontCache.set(key, font);
  return font;
}

async function renderJob(job) {
  const font = await getFont(job.fontURL);
  const tex = new TeX({ packages: ALL_PKGS, macros: job.macros || {}, tags: "none" });
  const containerWidth = Number(job.containerWidth) || 40 * 16;
  // adaptiveCSS: false + 预载数学字体分块 —— 样式表稳定，缓存命中的公式不会缺字形
  const chtml = new CHTML({
    fontData: font,
    adaptiveCSS: false,
    displayOverflow: "linebreak",
    linebreaks: { inline: true, width: "100%", lineleading: 0.25 },
  });
  const doc = mathjax.document("", { InputJax: tex, OutputJax: chtml });
  const html = [];
  for (const { tex: src, display } of job.items || []) {
    const node = await mathjax.handleRetriesFor(() =>
      doc.convert(src, { display: Boolean(display), em: 16, ex: 8, containerWidth })
    );
    html.push(adaptor.outerHTML(node));
  }
  const css = job.css ? adaptor.textContent(chtml.styleSheet(doc)) : "";
  return { version, html, css };
}

if (process.argv.includes("--daemon")) {
  const rl = createInterface({ input: process.stdin, crlfDelay: Infinity });
  for await (const line of rl) {
    if (!line.trim()) continue;
    try {
      const res = await renderJob(JSON.parse(line));
      process.stdout.write(JSON.stringify(res) + "\n");
    } catch (err) {
      process.stdout.write(JSON.stringify({ error: String(err && err.stack ? err.stack : err) }) + "\n");
    }
  }
} else {
  const res = await renderJob(JSON.parse(readFileSync(0, "utf8")));
  process.stdout.write(JSON.stringify(res));
}
