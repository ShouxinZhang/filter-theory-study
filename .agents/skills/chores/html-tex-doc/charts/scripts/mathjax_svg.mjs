#!/usr/bin/env node
/* Batch TeX -> self-contained SVG path renderer for html-tex-doc/charts (MathJax 4.1.3).
 * Reuses @mathjax/src + @mathjax/mathjax-newcm-font installed in ../../scripts/node_modules.
 * stdin : {"items": ["\\kappa", "x_{21}", "\\times 10^{-3}"]}
 * stdout: {"version": "...", "items": [{"vb": [x,y,w,h], "w_ex": ..., "h_ex": ..., "va_ex": ..., "inner": "..."}]}
 */
import { createRequire } from "node:module";
import { readdirSync, readFileSync } from "node:fs";
import { dirname, join, resolve } from "node:path";
import { fileURLToPath } from "node:url";

const here = dirname(fileURLToPath(import.meta.url));
const parentPkg = resolve(here, "../../scripts/package.json");
const require = createRequire(parentPkg);
require("@mathjax/src/cjs/util/asyncLoad/node.js");

const { mathjax } = require("@mathjax/src/cjs/mathjax.js");
const { TeX } = require("@mathjax/src/cjs/input/tex.js");
const { SVG } = require("@mathjax/src/cjs/output/svg.js");
const { liteAdaptor } = require("@mathjax/src/cjs/adaptors/liteAdaptor.js");
const { RegisterHTMLHandler } = require("@mathjax/src/cjs/handlers/html.js");
const { MathJaxNewcmFont } = require("@mathjax/mathjax-newcm-font/cjs/svg.js");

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

const job = JSON.parse(readFileSync(0, "utf8"));
const adaptor = liteAdaptor();
RegisterHTMLHandler(adaptor);

const tex = new TeX({
  packages: ALL_PKGS,
  macros: { bm: ["\\boldsymbol{#1}", 1], ...(job.macros || {}) },
  tags: "none",
});
// fontCache: 'none' keeps every formula 100% self-contained with zero <defs> ID collisions
const svgFont = new MathJaxNewcmFont();
const svg = new SVG({ fontData: svgFont, fontCache: "none" });
const doc = mathjax.document("", { InputJax: tex, OutputJax: svg });

const parseEx = (s) => {
  const m = String(s || "").match(/(-?\d+(?:\.\d+)?)ex/);
  return m ? parseFloat(m[1]) : 0.0;
};

const items = [];
for (const src of job.items || []) {
  const node = await mathjax.handleRetriesFor(() =>
    doc.convert(String(src), { display: false, em: 16, ex: 8, containerWidth: 80 * 16 })
  );
  const html = adaptor.outerHTML(node);
  const svgMatch = html.match(/<svg([^>]*)>([\s\S]*?)<\/svg>/);
  if (!svgMatch) {
    items.push({ vb: [0, 0, 0, 0], w_ex: 0, h_ex: 0, va_ex: 0, inner: "" });
    continue;
  }
  const attrs = svgMatch[1];
  const inner = svgMatch[2];
  const vbM = attrs.match(/viewBox="([^"]+)"/);
  const wM = attrs.match(/\bwidth="([^"]+)"/);
  const hM = attrs.match(/\bheight="([^"]+)"/);
  const vaM = attrs.match(/vertical-align:\s*([^;"]+)/);
  const vb = vbM ? vbM[1].trim().split(/\s+/).map(Number) : [0, 0, 0, 0];
  items.push({
    vb,
    w_ex: parseEx(wM && wM[1]),
    h_ex: parseEx(hM && hM[1]),
    va_ex: parseEx(vaM && vaM[1]),
    inner,
  });
}

process.stdout.write(
  JSON.stringify({
    version: require("@mathjax/src/package.json").version,
    items,
  })
);
