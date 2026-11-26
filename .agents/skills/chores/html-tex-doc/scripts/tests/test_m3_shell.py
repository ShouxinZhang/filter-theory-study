#!/usr/bin/env python3
"""M3 外壳页、设计变量、接口前缀化与存储隔离单元回归测试。"""
from __future__ import annotations

import http.client
import json
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import unittest
from pathlib import Path

_HERE = Path(__file__).resolve().parent
SCRIPTS = _HERE / "scripts" if (_HERE / "scripts" / "htd").is_dir() else _HERE.parent
if str(SCRIPTS) not in sys.path:
    sys.path.insert(0, str(SCRIPTS))

from htd import assets  # noqa: E402
from htd.paths import ASSETS_DIR  # noqa: E402
from htd.server.http import make_library_server  # noqa: E402
from htd.workspace import discover_papers  # noqa: E402


class ShellAssetsAndIsolation(unittest.TestCase):
    LITERAL = re.compile(
        r"#[0-9a-fA-F]{3,8}\b|rgba?\(|border-radius:[^;]*\dpx|z-index:\s*\d|\"[A-Z][^\"]* (?:CJK|Mono|Sans|Serif)[^\"]*\""
    )
    HARDCODED_FETCH = re.compile(r"""fetch\s*\(\s*["'`]/__|["'`]/__(?:api|raw|live)\b""")
    LONG_OK = {"70_workbench.js"}

    def test_shell_bundles_and_render_html(self):
        shell_css = assets.bundle("shell.css")
        tokens_css = (ASSETS_DIR / "css" / "00_tokens.css").read_text(encoding="utf-8")
        comp_css = (ASSETS_DIR / "css" / "08_components.css").read_text(encoding="utf-8")
        self.assertTrue(shell_css.startswith(tokens_css))
        self.assertIn(comp_css, shell_css)
        self.assertIn(".sh-rail", shell_css)
        self.assertIn(".sh-frame", shell_css)
        self.assertIn(".sh-ctx", shell_css)
        self.assertNotIn(".sh-folder-hd:hover .sh-folder-acts", shell_css)

        # 单篇论文 style.css 不混入外壳私有样式
        style_css = assets.bundle("style.css")
        self.assertNotIn(".sh-rail", style_css)
        self.assertNotIn(".sh-frame", style_css)

        shell_js = assets.bundle("shell.js")
        core_js = (ASSETS_DIR / "js" / "core.js").read_text(encoding="utf-8")
        self.assertTrue(shell_js.startswith(core_js))
        self.assertIn("MAX_ALIVE = 3", shell_js)
        self.assertIn("ShellFolders", shell_js)
        self.assertIn("sh-folder-hd", shell_js)

        html_doc = assets.render_shell_html("测试<工作区>")
        self.assertIn("<title>测试&lt;工作区&gt;</title>", html_doc)
        self.assertIn('href="/__shell.css"', html_doc)
        self.assertIn('defer src="/__shell.js"', html_doc)
        self.assertIn('id="sh-app"', html_doc)
        self.assertIn('localStorage.getItem("reader.theme")', html_doc)

    def test_literals_live_only_in_tokens_including_shell(self):
        css_files = {p for n in ("style.css", "shell.css") for p in assets.part_files(n)}
        for f in sorted(css_files):
            if f.name == "00_tokens.css":
                continue
            for i, line in enumerate(f.read_text(encoding="utf-8").splitlines(), 1):
                self.assertIsNone(
                    self.LITERAL.search(line),
                    f"{f.name}:{i} 出现了应放进 00_tokens.css 的字面量：{line.strip()[:80]}",
                )

    def test_shell_frame_uses_visibility_not_display_none(self):
        shell_only_css = (ASSETS_DIR / "css" / "shell" / "60_shell.css").read_text(encoding="utf-8")
        self.assertIn("visibility: hidden", shell_only_css)
        self.assertIn("visibility: visible", shell_only_css)
        self.assertIn("transition: none", shell_only_css)
        self.assertIn(".sh-toggle", shell_only_css)
        self.assertIn(".sh-rail.is-collapsed", shell_only_css)
        self.assertNotIn("grid-template-columns", shell_only_css)
        # 确保 .sh-frame 与 .sh-rail.is-collapsed 绝不使用 display: none
        for sel in (r"\.sh-frame", r"\.sh-rail\.is-collapsed"):
            m = re.search(sel + r"\s*\{([^}]*)\}", shell_only_css)
            self.assertIsNotNone(m, sel)
            self.assertNotIn("display: none", m.group(1))
        ed_css = (ASSETS_DIR / "css" / "50_editor.css").read_text(encoding="utf-8")
        self.assertIn('html[data-in-shell="1"][data-split="1"] .ed-topbar', ed_css)

    def test_source_files_stay_within_line_limits(self):
        bundles = ("style.css", "reader.js", "editor.js", "shell.css", "shell.js")
        files = {p for n in bundles for p in assets.part_files(n)}
        files.update((SCRIPTS / "htd").rglob("*.py"))
        for f in sorted(files):
            n = len(f.read_text(encoding="utf-8").splitlines())
            if f.name == "00_shell.js":
                self.assertLessEqual(n, 280, f"00_shell.js 超出 280 行限制：{n} 行")
            elif f.name not in self.LONG_OK:
                self.assertLessEqual(n, 300, f"{f} 超出 300 行限制：{n} 行")

    def test_ui_classes_used_across_all_bundles_are_defined(self):
        css = (ASSETS_DIR / "css" / "08_components.css").read_text(encoding="utf-8")
        defined = set(re.findall(r"\.(ui-[a-z-]+)", css))
        sources = [p for n in ("reader.js", "editor.js", "shell.js") for p in assets.part_files(n)]
        sources.append(SCRIPTS / "htd" / "toc.py")
        used = {c for p in sources for c in re.findall(r"\b(ui-[a-z]+(?:--[a-z]+)?)\b", p.read_text(encoding="utf-8"))}
        self.assertTrue(used)
        self.assertEqual(used - defined, set(), f"存在未在 08_components.css 定义的 ui-* 类：{used - defined}")

    def test_editor_js_has_no_hardcoded_root_api_paths(self):
        for f in assets.part_files("editor.js"):
            text = f.read_text(encoding="utf-8")
            m = self.HARDCODED_FETCH.search(text)
            self.assertIsNone(m, f"{f.name} 仍残留硬编码根路径接口调用：{m.group(0) if m else ''}")

    @unittest.skipUnless(shutil.which("node"), "需要 node 运行前端隔离断言")
    def test_core_api_prefix_and_store_isolation(self):
        core_path = ASSETS_DIR / "js" / "core.js"
        script = f"""
const fs = require("fs");
const vm = require("vm");
const code = fs.readFileSync({json.dumps(str(core_path))}, "utf8");
function makeEnv(base, paper, bag) {{
  const ls = {{
    getItem: (k) => (k in bag ? bag[k] : null),
    setItem: (k, v) => {{ bag[k] = String(v); }},
    removeItem: (k) => {{ delete bag[k]; }},
  }};
  const win = {{ __HTD_BASE__: base, __HTD_PAPER__: paper, localStorage: ls }};
  win.window = win;
  vm.runInNewContext(code, win);
  return win.HTD;
}}
const bag = {{}};
const single = makeEnv("/", "", bag);
single.store.set("reader.theme", "dark");
single.store.set("editor.lastFile", "01.md");

const libA = makeEnv("/p/p1/", "非线性滤波/html", bag);
const libB = makeEnv("/p/p2/", "kalman-note", bag);
libA.store.set("editor.lastFile", "a.md");
libB.store.set("editor.lastFile", "b.md");
libA.store.set("editor.splitOpen", "1");
libB.store.set("editor.autoSave", "0");

console.log(JSON.stringify({{
  singleRaw: single.api("__raw"),
  singleSlash: single.api("/__api/files"),
  libARaw: libA.api("__raw"),
  libASlash: libA.api("/__api/file?path=a.md"),
  themeInA: libA.store.get("reader.theme"),
  autoSaveInA: libA.store.get("editor.autoSave"),
  singleLast: single.store.get("editor.lastFile"),
  aLast: libA.store.get("editor.lastFile"),
  bLast: libB.store.get("editor.lastFile"),
  bSplit: libB.store.get("editor.splitOpen"),
  keys: Object.keys(bag).sort(),
}}));
"""
        proc = subprocess.run(["node", "-e", script], check=True, capture_output=True, text=True)
        out = json.loads(proc.stdout)
        self.assertEqual(out["singleRaw"], "/__raw")
        self.assertEqual(out["singleSlash"], "/__api/files")
        self.assertEqual(out["libARaw"], "/p/p1/__raw")
        self.assertEqual(out["libASlash"], "/p/p1/__api/file?path=a.md")
        self.assertEqual(out["themeInA"], "dark")
        self.assertEqual(out["autoSaveInA"], "0")
        self.assertEqual(out["singleLast"], "01.md")
        self.assertEqual(out["aLast"], "a.md")
        self.assertEqual(out["bLast"], "b.md")
        self.assertIsNone(out["bSplit"])
        self.assertIn("htd:非线性滤波/html:editor.lastFile", out["keys"])
        self.assertIn("htd:kalman-note:editor.lastFile", out["keys"])

    @unittest.skipUnless(shutil.which("node"), "需要 node 运行前端文件夹状态测试")
    def test_shell_folders_state_and_drag_ops(self):
        folders_path = ASSETS_DIR / "js" / "shell" / "00_folders.js"
        script = f"""
const fs = require("fs");
const vm = require("vm");
const code = fs.readFileSync({json.dumps(str(folders_path))}, "utf8");
const bag = {{}};
const ls = {{
  getItem: (k) => (k in bag ? bag[k] : null),
  setItem: (k, v) => {{ bag[k] = String(v); }},
  removeItem: (k) => {{ delete bag[k]; }},
}};
const ctx = {{ window: {{ HTD: {{ escHtml: (s) => String(s), ico: () => "" }} }}, localStorage: ls }};
vm.runInNewContext(code, ctx);
const SF = ctx.window.HTD.ShellFolders;
SF.sync([{{id:"p1"}}, {{id:"p2"}}, {{id:"p3"}}]);
const f1 = SF.create("参考文献");
const f2 = SF.create("草稿");
SF.movePaperToFolder("p2", f1.id);
SF.movePaperToFolder("p3", f1.id);
SF.movePaperBefore("p3", "p2");
SF.rename(f1.id, "经典文献");
SF.moveFolder(f1.id, f2.id);
const mid = JSON.parse(JSON.stringify(SF.getState()));
SF.remove(f1.id);
const afterRemove = JSON.parse(JSON.stringify(SF.getState()));
console.log(JSON.stringify({{ mid, afterRemove }}));
"""
        proc = subprocess.run(["node", "-e", script], check=True, capture_output=True, text=True)
        out = json.loads(proc.stdout)
        self.assertEqual(out["mid"]["folders"][0]["name"], "经典文献")
        self.assertEqual(out["mid"]["folders"][0]["items"], ["p3", "p2"])
        self.assertEqual(out["mid"]["root"], ["p1"])
        # Deleting folder safely returns papers to root without losing any paper
        self.assertEqual(out["afterRemove"]["root"], ["p1", "p3", "p2"])
        self.assertEqual(len(out["afterRemove"]["folders"]), 1)

    @unittest.skipUnless(shutil.which("node"), "需要 node 运行前端多级文件夹测试")
    def test_shell_folders_nested_cycle_guard_and_promote(self):
        folders_path = ASSETS_DIR / "js" / "shell" / "00_folders.js"
        script = f"""
const fs = require("fs");
const vm = require("vm");
const code = fs.readFileSync({json.dumps(str(folders_path))}, "utf8");
const bag = {{}};
const ls = {{
  getItem: (k) => (k in bag ? bag[k] : null),
  setItem: (k, v) => {{ bag[k] = String(v); }},
  removeItem: (k) => {{ delete bag[k]; }},
}};
const ctx = {{ window: {{ HTD: {{ escHtml: (s) => String(s), ico: () => "" }} }}, localStorage: ls }};
vm.runInNewContext(code, ctx);
const SF = ctx.window.HTD.ShellFolders;
SF.sync([{{id:"p1"}}, {{id:"p2"}}, {{id:"p3"}}, {{id:"p4"}}]);
const top = SF.create("经典文献");
const sub = SF.create("经典与粒子滤波", top.id);
const leaf = SF.create("子分支", sub.id);
SF.movePaperToFolder("p2", sub.id);
SF.movePaperToFolder("p3", leaf.id);
const cntTop = SF.countRecursive(top.id);
const cntSub = SF.countRecursive(sub.id);
const containsTopP3 = SF.containsPaperRecursive(top.id, "p3");
const selfNest = SF.moveFolderToFolder(top.id, top.id);
const cycleNest = SF.moveFolderToFolder(top.id, leaf.id);
const descCheck = SF.isDescendant(top.id, leaf.id);
const html = SF.renderList(new Map([["p1",{{id:"p1",title:"P1"}}],["p2",{{id:"p2",title:"P2"}}],["p3",{{id:"p3",title:"P3"}}],["p4",{{id:"p4",title:"P4"}}]]));
// Remove middle folder: leaf promotes to top, p2 promotes to top.items
SF.remove(sub.id);
const afterPromote = JSON.parse(JSON.stringify(SF.getState()));
const toRootOk = SF.moveFolderToRoot(leaf.id);
const afterRoot = JSON.parse(JSON.stringify(SF.getState()));
// Import cyclic & orphan parentId data: must safely break cycle and normalize parentId
SF.importState({{
  folders: [
    {{ id: "a", name: "A", parentId: "b", items: ["p1"] }},
    {{ id: "b", name: "B", parentId: "a", items: [] }},
    {{ id: "c", name: "C", parentId: "missing", items: [] }},
  ],
  root: ["p4"],
}});
const afterCycleImport = JSON.parse(JSON.stringify(SF.getState()));
const menuHtml = SF.renderFolderMenu();
console.log(JSON.stringify({{
  cntTop, cntSub, containsTopP3, selfNest, cycleNest, descCheck,
  noInlineActs: !html.includes("sh-folder-acts") && !html.includes('data-fact="add-sub"'),
  hasMenuActs: menuHtml.includes('data-fact="add-sub"') && menuHtml.includes('data-fact="rename"') && menuHtml.includes('data-fact="del"'),
  afterPromote, toRootOk, afterRoot, afterCycleImport,
}}));
"""
        proc = subprocess.run(["node", "-e", script], check=True, capture_output=True, text=True)
        out = json.loads(proc.stdout)
        self.assertEqual(out["cntTop"], 2)
        self.assertEqual(out["cntSub"], 2)
        self.assertTrue(out["containsTopP3"])
        self.assertFalse(out["selfNest"])
        self.assertFalse(out["cycleNest"])
        self.assertTrue(out["descCheck"])
        self.assertTrue(out["noInlineActs"])
        self.assertTrue(out["hasMenuActs"])
        by_id = {f["id"]: f for f in out["afterPromote"]["folders"]}
        top_f = next(f for f in out["afterPromote"]["folders"] if f["name"] == "经典文献")
        leaf_f = next(f for f in out["afterPromote"]["folders"] if f["name"] == "子分支")
        self.assertEqual(leaf_f["parentId"], top_f["id"])
        self.assertIn("p2", top_f["items"])
        self.assertEqual(len(by_id), 2)
        self.assertTrue(out["toRootOk"])
        leaf_root = next(f for f in out["afterRoot"]["folders"] if f["name"] == "子分支")
        self.assertIsNone(leaf_root["parentId"])
        imp = {f["id"]: f for f in out["afterCycleImport"]["folders"]}
        self.assertIsNone(imp["c"]["parentId"])
        self.assertTrue(imp["a"]["parentId"] is None or imp["b"]["parentId"] is None)

    def test_shell_folders_server_persistence_api(self):
        with tempfile.TemporaryDirectory() as tmp:
            lib_root = Path(tmp) / "论文集"
            src = lib_root / "主论文" / "src"
            src.mkdir(parents=True)
            (src / "01_正文.md").write_text("<!-- title: 主论文 -->\n\n# 标题\n", encoding="utf-8")
            srv = make_library_server(lib_root, host="127.0.0.1", port=0)
            port = srv.server_address[1]
            t = threading.Thread(target=srv.serve_forever, daemon=True)
            t.start()
            try:
                def req(method: str, path: str, body: object | None = None):
                    conn = http.client.HTTPConnection("127.0.0.1", port, timeout=10.0)
                    try:
                        raw = json.dumps(body, ensure_ascii=False).encode("utf-8") if body is not None else None
                        hdrs = {"Content-Type": "application/json; charset=utf-8"} if raw is not None else {}
                        conn.request(method, path, body=raw, headers=hdrs)
                        resp = conn.getresponse()
                        return resp.status, json.loads(resp.read().decode("utf-8"))
                    finally:
                        conn.close()

                st0, d0 = req("GET", "/__shell/folders")
                self.assertEqual(st0, 200)
                self.assertEqual(d0, {"folders": None, "root": None})

                st_bad, _ = req("PUT", "/__shell/folders", {"folders": "invalid", "root": []})
                self.assertEqual(st_bad, 400)

                payload = {
                    "folders": [
                        {"id": "f_classic", "name": "经典文献", "parentId": None, "open": True, "items": []},
                        {"id": "f_pf", "name": "经典与粒子滤波", "parentId": "f_classic", "open": False, "items": ["主论文"]},
                    ],
                    "root": [],
                }
                st_put, d_put = req("PUT", "/__shell/folders", payload)
                self.assertEqual(st_put, 200)
                self.assertEqual(d_put, {"ok": True})
                self.assertTrue((lib_root / ".htd-folders.json").is_file())

                st1, d1 = req("GET", "/__shell/folders")
                self.assertEqual(st1, 200)
                self.assertEqual(d1, payload)
                # .htd-folders.json 绝不被 discover_papers 误识别为论文
                self.assertEqual([p["id"] for p in discover_papers(lib_root)], ["主论文"])
            finally:
                srv.shutdown()
                srv.server_close()
                t.join(timeout=2.0)


if __name__ == "__main__":
    unittest.main()
