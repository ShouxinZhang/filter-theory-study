#!/usr/bin/env node
/* 构建期公式预渲染（由 mathpre.py 调用，不直接使用）。
 * 一次性模式（默认）或常驻模式（--daemon，按行 NDJSON 请求/响应）：
 * 请求: {"macros": {...}, "fontURL": "...", "items": [{"tex": "...", "display": true}, ...], "css": true}
 * 响应: {"version": "3.2.2", "html": ["<mjx-container ...>", ...], "css": "..."}
 * 每条公式独立转换、互不依赖，因此结果可以逐条缓存。 */
import { createRequire } from "node:module";
import { readFileSync } from "node:fs";
import { createInterface } from "node:readline";

const require = createRequire(import.meta.url);
const { mathjax } = require("mathjax-full/js/mathjax.js");
const { TeX } = require("mathjax-full/js/input/tex.js");
const { CHTML } = require("mathjax-full/js/output/chtml.js");
const { liteAdaptor } = require("mathjax-full/js/adaptors/liteAdaptor.js");
const { RegisterHTMLHandler } = require("mathjax-full/js/handlers/html.js");
const { AllPackages } = require("mathjax-full/js/input/tex/AllPackages.js");

const version = require("mathjax-full/package.json").version;
const adaptor = liteAdaptor();
RegisterHTMLHandler(adaptor);

function renderJob(job) {
  const tex = new TeX({ packages: AllPackages, macros: job.macros || {}, tags: "none" });
  // adaptiveCSS: false —— 样式表不随"本次用到哪些字形"变化，缓存命中的公式才不会缺样式
  const chtml = new CHTML({ fontURL: job.fontURL, adaptiveCSS: false });
  const doc = mathjax.document("", { InputJax: tex, OutputJax: chtml });
  const html = (job.items || []).map(({ tex: src, display }) =>
    adaptor.outerHTML(doc.convert(src, { display, em: 16, ex: 8, containerWidth: 80 * 16 })));
  const css = job.css ? adaptor.textContent(chtml.styleSheet(doc)) : "";
  return { version, html, css };
}

if (process.argv.includes("--daemon")) {
  const rl = createInterface({ input: process.stdin, crlfDelay: Infinity });
  rl.on("line", (line) => {
    if (!line.trim()) return;
    try {
      process.stdout.write(JSON.stringify(renderJob(JSON.parse(line))) + "\n");
    } catch (err) {
      process.stdout.write(JSON.stringify({ error: String(err && err.stack ? err.stack : err) }) + "\n");
    }
  });
} else {
  const job = JSON.parse(readFileSync(0, "utf8"));
  process.stdout.write(JSON.stringify(renderJob(job)));
}
