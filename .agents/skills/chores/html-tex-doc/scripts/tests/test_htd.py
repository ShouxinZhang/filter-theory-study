#!/usr/bin/env python3
"""html-tex-doc 的单元与回归测试。运行：python3 -m unittest discover -s <scripts>/tests -v"""
from __future__ import annotations

import os
import re
import shutil
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace

SCRIPTS = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(SCRIPTS))

from htd import assets, mathpre, texfig  # noqa: E402
from htd.bib import fmt_ref, parse_bib  # noqa: E402
from htd.build import build_project  # noqa: E402
from htd.cli import cmd_init  # noqa: E402
from htd.mdconv import MarkdownCompiler  # noqa: E402
from htd.numbering import auto_label_sections, number  # noqa: E402
from htd.paths import ASSETS_DIR  # noqa: E402

HAS_TEX = bool(shutil.which("xelatex") and shutil.which("dvisvgm"))
BIB = "@article{k1, author={Kalman, Rudolf}, title={A new approach}, journal={J. Basic Eng.}, year={1960}}\n" \
      "@book{k2, author={{李天成} and {范红旗}}, title={粒子滤波}, publisher={某出版社}, year=2015}\n"


class Numbering(unittest.TestCase):
    DOC = ('<h2 data-label="sec:a">A</h2><div class="eq" data-label="eq:1">\\[x\\]</div>'
           '<h3>无标签小节</h3><div class="eq" data-label="eq:2">\\[y\\]</div>'
           '<div class="thm" data-kind="引理" data-label="lem:1"><p>t</p></div>'
           '<figure class="tbl" data-label="tab:1"><figcaption>c</figcaption></figure>')

    def test_numbers_follow_document_order(self):
        errors: list[str] = []
        labels = number(auto_label_sections(self.DOC), errors)
        self.assertEqual(errors, [])
        self.assertEqual(labels["sec:a"]["num"], "1")
        self.assertEqual(labels["eq:2"]["text"], "式 (2)")
        self.assertEqual(labels["lem:1"]["text"], "引理 1")
        self.assertEqual(labels["tab:1"]["text"], "表 1")
        self.assertIn("1.1", [v["num"] for v in labels.values()])

    def test_duplicate_label_is_an_error(self):
        errors: list[str] = []
        number(self.DOC + '<div class="eq" data-label="eq:1">\\[z\\]</div>', errors)
        self.assertTrue(any("eq:1" in e for e in errors))


class Bib(unittest.TestCase):
    def test_parse_and_format(self):
        bib = parse_bib(BIB)
        self.assertEqual(set(bib), {"k1", "k2"})
        self.assertEqual(bib["k2"]["year"], "2015")
        ref = fmt_ref(bib["k1"])
        self.assertIn("Rudolf Kalman", ref)
        self.assertIn("<em>J. Basic Eng.</em>", ref)
        self.assertIn("李天成", fmt_ref(bib["k2"]))

    def test_bib_preserves_and_converts_inline_math(self):
        bib = parse_bib(r'@article{r1, author={J. V. Ryff}, title={Orbits of {$L^1$} and $\tilde{O}(\sqrt{\mathrm{rank}})$}, year={1965}}')
        ref = fmt_ref(bib["r1"])
        self.assertIn(r"\(L^1\)", ref)
        self.assertIn(r"\(\tilde{O}(\sqrt{\mathrm{rank}})\)", ref)
        self.assertNotIn("$L^1$", ref)


class Markdown(unittest.TestCase):
    def compile(self, text: str) -> tuple[str, list[str]]:
        c = MarkdownCompiler(parse_bib(BIB))
        return c.convert(text, "t.md"), c.errors

    def test_blocks(self):
        html_, errors = self.compile(
            "# 章 {#sec:x}\n\n正文 $a<b$ 见[@k2,k1]。\n\n$$ {#eq:m}\nx &= 1\n$$\n\n::: 定理 {#thm:t} 名称\n\n内容\n\n:::\n\n- 甲\n- 乙\n")
        self.assertEqual(errors, [])
        self.assertRegex(html_, r'<h2[^>]*data-label="sec:x"')
        self.assertIn(r"\(a&lt;b\)", html_)
        self.assertRegex(html_, r'<div class="eq"[^>]*data-label="eq:m"')
        self.assertIn("x &amp;= 1", html_)
        self.assertRegex(html_, r'<div class="thm"[^>]*data-kind="定理"[^>]*data-label="thm:t"')
        self.assertRegex(html_, r"<ul[^>]*>.*甲.*乙.*</ul>")
        self.assertRegex(html_, r'href="#ref-k2"[^>]*>1<')   # 文献按首次出现编号
        self.assertRegex(html_, r'data-file="t\.md"')         # 源码锚点

    def test_unknown_citation_is_reported(self):
        _, errors = self.compile("见[@nope]。\n")
        self.assertTrue(any("nope" in e for e in errors))

    def test_zh_abstract_marked_as_kai_and_en_untouched(self):
        from htd.render import _mark_zh_abstracts
        html_in = (
            '<p class="h2" data-l1="1">摘要</p>\n'
            '<p data-l1="3"><em>中文第一段</em></p>\n'
            '<p class="cont" data-l1="5"><em>中文第二段</em></p>\n'
            '<p class="h2">Abstract</p>\n'
            '<p data-l1="9"><em>English abstract</em></p>\n'
            '<h2 id="sec-1">正文</h2>'
        )
        out = _mark_zh_abstracts(html_in)
        self.assertIn('<p class="abstract-zh" data-l1="3"><em>中文第一段</em></p>', out)
        self.assertIn('<p class="cont abstract-zh" data-l1="5"><em>中文第二段</em></p>', out)
        self.assertIn('<p data-l1="9"><em>English abstract</em></p>', out)

    def test_nested_indented_lists(self):
        md = (
            "1. 外层甲\n"
            "2. 外层乙：\n"
            "   - 中层一\n"
            "   - 中层二：\n"
            "     - 内层A\n"
            "     - 内层B\n"
            "   - 中层三\n"
        )
        html_, errors = self.compile(md)
        self.assertEqual(errors, [])
        self.assertIn("<ol ", html_)
        self.assertEqual(html_.count("<ul "), 2)
        self.assertIn("内层A", html_)
        self.assertNotIn("- 中层一", html_)
        self.assertNotIn("- 内层A", html_)

    def test_fullwidth_paren_ordered_list(self):
        md = (
            "实验共对比三种方案：\n"
            "（1）**BPF**：基线；\n"
            "（2）**ETPF**：正则化；\n"
            "（3） **OTPF**：摊销。\n"
        )
        html_, errors = self.compile(md)
        self.assertEqual(errors, [])
        self.assertIn("<p ", html_)
        self.assertIn("<ol ", html_)
        self.assertEqual(html_.count("<li "), 3)
        self.assertNotIn("（1）", html_)
        self.assertIn("<strong>BPF</strong>", html_)

    def test_inline_vs_superscript_citations_and_texsync_roundtrip(self):
        from htd.texsync.inline import md_inline_to_tex, tex_inline_to_md

        bib = {
            "r1": {"title": "One", "author": "A", "year": "2001"},
            "r2": {"title": "Two", "author": "B", "year": "2002"},
            "r3": {"title": "Three", "author": "C", "year": "2003"},
        }
        md = "角标引用[@r1]，行内引用参见 [@r1|i]、[@r1,r2,r3|inline]。\n"
        c = MarkdownCompiler(bib, bib_order="file")
        html_, errors = c.convert(md, "t.md"), c.errors
        self.assertEqual(errors, [])
        self.assertIn('<sup class="cites">[<a class="cite" href="#ref-r1">1</a>]</sup>', html_)
        self.assertIn('<span class="cites-inline">[<a class="cite" href="#ref-r1">1</a>]</span>', html_)
        self.assertIn('<span class="cites-inline">[<a class="cite" href="#ref-r1">1</a>–<a class="cite" href="#ref-r3">3</a>]</span>', html_)

        src_md = "参见 [@r1|i] 与 [@r2,r3|i]，另见背景[@r1]。"
        tex = md_inline_to_tex(src_md)
        self.assertEqual(tex, r"参见 \onlinecite{r1} 与 \onlinecite{r2,r3}，另见背景\cite{r1}。")
        self.assertEqual(tex_inline_to_md(tex), src_md)
        self.assertEqual(tex_inline_to_md(r"见 \inlinecite{r2}"), "见 [@r2|i]")

    def test_theorem_title_renders_inline_math_and_citations(self):
        from htd.numbering import number
        from htd.render import render

        bib = {"r1": {"title": "One", "author": "A", "year": "2001"}}
        c = MarkdownCompiler(bib, bib_order="file")
        md = "::: 命题 {#prop:k} 极锥 $K$ 的刻画 [@r1|i]\n内容。\n\n:::\n"
        doc = c.convert(md, "t.md")
        self.assertEqual(c.errors, [])
        errs: list[str] = []
        labels = number(doc, errs, lang="zh")
        with tempfile.TemporaryDirectory() as d:
            body, _ = render(doc, labels, Path(d), Path(d), False, errs, lang="zh")
        self.assertEqual(errs, [])
        self.assertIn(r"\(K\)", body)
        self.assertNotIn("$K$", body)
        self.assertIn('<span class="cites-inline">[<a class="cite" href="#ref-r1">1</a>]</span>', body)

    def test_multiline_inline_math_no_line_doubling_or_truncation(self):
        md = "首行 $a +\nb$ 接续\n第三行尾部文字。\n"
        html_, errors = self.compile(md)
        self.assertEqual(errors, [])
        self.assertIn(r"\(a + b\)", html_)
        self.assertIn('data-l="1"', html_)
        self.assertIn('data-l="3">第三行尾部文字。</span>', html_)

    def test_proof_non_para_lead_qed_anchor_and_list_blank_eq(self):
        md = (
            "::: 证明\n\n$$\nx = 1\n$$\n\n正文段落。\n\n:::\n\n"
            "- 首项含空行公式\n  $$\n  a = 1\n\n  b = 2\n  $$\n"
            "- $$\n  c = 3\n  $$\n"
            "  - 子项一\n"
            "外层续行文本\n"
        )
        html_, errors = self.compile(md)
        self.assertEqual(errors, [])
        self.assertIn('<p class="proof-lead" data-file="t.md" data-l="1"><em>证明.</em> </p>', html_)
        self.assertIn('<p class="qed" data-file="t.md" data-l="9">∎</p>', html_)
        self.assertEqual(html_.count("<ul "), 2)
        self.assertIn("a = 1\n\nb = 2", html_)
        self.assertIn('</ul><span class="sl" data-file="t.md" data-l="21">外层续行文本</span>', html_)

    def test_begingroup_layout_blocks_and_texsync_roundtrip(self):
        from htd.texsync.codec import md_to_tex, tex_to_md
        md = "$$\na = b\n$$\n\\begingroup\\raggedright\n更一般地，$x = y$。\n\\endgroup\n\n\\begingroup\\sloppy\n自动剥壳。\n\\endgroup\n"
        c = MarkdownCompiler()
        html_ = c.convert(md, "t.md")
        self.assertEqual(c.errors, [])
        self.assertNotIn(r"\begingroup", html_)
        self.assertNotIn(r"\endgroup", html_)
        self.assertIn('class="cont ragged-right"', html_)
        self.assertIn("更一般地", html_)
        self.assertIn("自动剥壳", html_)
        tex = "\\begingroup\\raggedright\n更一般地，$x = y$。\\par\n\\endgroup\n"
        self.assertEqual(md_to_tex(tex_to_md(tex)), tex)


class Assets(unittest.TestCase):
    LITERAL = re.compile(r"#[0-9a-fA-F]{3,8}\b|rgba?\(|border-radius:[^;]*\dpx|z-index:\s*\d|\"[A-Z][^\"]* (?:CJK|Mono|Sans|Serif)[^\"]*\"")
    LONG_OK = {"70_workbench.js"}  # 含一个 323 行的 DOM 构建函数，拆它需要改写函数体，另行处理

    def test_literals_live_only_in_tokens(self):
        for f in assets.part_files("style.css"):
            if f.name == "00_tokens.css":
                continue
            for i, line in enumerate(f.read_text(encoding="utf-8").splitlines(), 1):
                self.assertIsNone(self.LITERAL.search(line), f"{f.name}:{i} 出现了应放进 00_tokens.css 的字面量：{line.strip()[:80]}")

    def test_bundle_order_and_core(self):
        css = assets.bundle("style.css")
        self.assertLess(css.index("--font-serif"), css.index("main.doc-pane"))
        for name in ("reader.js", "editor.js"):
            self.assertTrue(assets.bundle(name).startswith((ASSETS_DIR / "js/core.js").read_text(encoding="utf-8")))

    def test_source_files_stay_small(self):
        files = [p for n in ("style.css", "reader.js", "editor.js") for p in assets.part_files(n)]
        files += list((SCRIPTS / "htd").rglob("*.py"))
        for f in files:
            n = len(f.read_text(encoding="utf-8").splitlines())
            if f.name not in self.LONG_OK:
                self.assertLessEqual(n, 300, f"{f} 有 {n} 行")

    def test_ui_classes_used_by_scripts_are_defined(self):
        """脚本与目录生成器里用到的 ui-* 组件类，都必须在 08_components.css 里有定义。"""
        css = (ASSETS_DIR / "css" / "08_components.css").read_text(encoding="utf-8")
        defined = set(re.findall(r"\.(ui-[a-z-]+)", css))
        sources = [p for n in ("reader.js", "editor.js") for p in assets.part_files(n)] + [SCRIPTS / "htd" / "toc.py"]
        used = {c for p in sources for c in re.findall(r"\b(ui-[a-z]+(?:--[a-z]+)?)\b", p.read_text(encoding="utf-8"))}
        self.assertTrue(used, "没有扫描到任何 ui-* 类")
        self.assertEqual(used - defined, set())

    def test_project_overrides(self):
        with tempfile.TemporaryDirectory() as d:
            src = Path(d)
            (src / "theme.css").write_text(":root{--accent:red}", encoding="utf-8")
            css = assets.bundle("style.css", src)
            self.assertTrue(css.rstrip().endswith(":root{--accent:red}"))
            (src / "style.css").write_text("body{}", encoding="utf-8")   # 旧工程的整份覆盖仍然生效
            self.assertEqual(assets.bundle("style.css", src), "body{}")


class TexFigureCache(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.src, self.build = Path(self.tmp.name) / "src", Path(self.tmp.name) / "build"
        (self.src / "figs").mkdir(parents=True)
        self.build.mkdir()
        self.fig = self.src / "figs" / "a.tex"
        self.fig.write_text("\\input{common}\\cref{eq:1}", encoding="utf-8")
        self.labels("式~(1)", "式~(2)")

    def tearDown(self):
        self.tmp.cleanup()

    def labels(self, one: str, two: str) -> None:
        (self.build / "labels.tex").write_text(f"\\lbl{{eq:1}}{{{one}}}{{eq-1}}\n\\lbl{{eq:2}}{{{two}}}{{eq-2}}\n", encoding="utf-8")

    def key(self) -> str:
        return texfig.cache_key(self.fig, self.src, self.build)

    def test_key_depends_on_content_not_mtime(self):
        k = self.key()
        os.utime(self.fig, (1, 1))
        self.assertEqual(self.key(), k)
        self.fig.write_text(self.fig.read_text(encoding="utf-8") + "%", encoding="utf-8")
        self.assertNotEqual(self.key(), k)

    def test_only_referenced_labels_matter(self):
        k = self.key()
        self.labels("式~(1)", "式~(9)")      # 无关编号变化
        self.assertEqual(self.key(), k)
        self.labels("式~(3)", "式~(9)")      # 被引用的编号变化
        self.assertNotEqual(self.key(), k)


@unittest.skipIf(mathpre.available(), "公式预渲染依赖未安装")
class MathPrerender(unittest.TestCase):
    BODY = r"<p>设 \(a&lt;b\)，则</p><div class=\"eq\">\[ x^2 \tag{1} \]</div><code>\(保持原样\)</code>".replace('\\"', '"')

    def test_cache_is_reliable(self):
        with tempfile.TemporaryDirectory() as d:
            b, o = Path(d) / "build", Path(d) / "out"
            out1, css1, st1 = mathpre.prerender(self.BODY, {}, b, o)
            out2, css2, st2 = mathpre.prerender(self.BODY, {}, b, o)
            self.assertEqual((st1["miss"], st2["miss"], st2["hit"]), (2, 0, 2))
            self.assertEqual((out1, css1), (out2, css2))
            self.assertEqual(out1.count("<mjx-container"), 2)
            self.assertIn(r"<code>\(保持原样\)</code>", out1)
            self.assertEqual(st1["errors"], 0)
            out3, _, st3 = mathpre.prerender(self.BODY, {"R": "\\mathbb{R}"}, b, o)   # 宏变了，全部失效
            self.assertEqual(st3["miss"], 2)
            shutil.rmtree(b / "mathcache")                                             # 删磁盘缓存后内存缓存随之失效
            _, _, st4 = mathpre.prerender(self.BODY, {}, b, o)
            self.assertEqual(st4["miss"], 2)

    def test_mathjax4_linebreaking_and_woff2_fonts(self):
        body = (
            r"<p>\(((\pi_i)_*\mathbb{P}_{X_{1..N}})_{i=1}^N = (\mathbb{P}_{X_i})_{i=1}^N\)</p>"
            r'<div class="eq">\[ a+b+c+d+e+f+g+h+i+j+k+l+m+n+o+p+q+r+s+t = x_1+x_2+x_3+x_4+x_5+x_6+x_7+x_8 \]</div>'
        )
        with tempfile.TemporaryDirectory() as d:
            b, o = Path(d) / "build", Path(d) / "out"
            out, css, st = mathpre.prerender(body, {}, b, o)
            self.assertEqual(st["errors"], 0)
            self.assertIn('overflow="linebreak"', out)
            self.assertIn("<mjx-break", out)
            self.assertIn("<mjx-linestack", out)
            self.assertIn(".woff2", css)
            self.assertTrue(any((o / "mathjax-fonts").glob("*.woff2")))


@unittest.skipUnless(HAS_TEX, "需要 xelatex 与 dvisvgm")
class EndToEnd(unittest.TestCase):
    def test_academic_template_builds_reproducibly(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            self.assertEqual(cmd_init(SimpleNamespace(dir=str(root), title="测试", preset="academic-md", force=False)), 0)
            self.assertFalse((root / "src" / "reader.js").exists())     # 运行时资源不再复制进工程
            pages = []
            for _ in range(2):
                rc, msg, _body = build_project(root / "src", root / "build", root / "out")
                self.assertEqual(rc, 0, msg)
                pages.append((root / "out" / "index.html").read_bytes())
            self.assertEqual(pages[0], pages[1])
            for f in ("style.css", "reader.js"):
                self.assertTrue((root / "out" / f).stat().st_size > 1000)

    def test_fenced_code_block_html_and_texsync_roundtrip(self):
        from htd.mdconv import MarkdownCompiler
        from htd.texsync.codec import md_to_tex, tex_to_md
        from htd.lint import run_lint

        md = (
            "# 代码块测试\n\n"
            "```python\n"
            "# 中文注释：含 $x+y$ 与 100% 符号\n"
            "def reverse_list(head):\n"
            "    prev, cur = None, head  # [@fake] 不应解析\n"
            "    return prev\n"
            "```\n\n"
            "```\nplain text % keep\n```\n"
        )
        conv = MarkdownCompiler({})
        out = conv.convert(md, "01.md")
        self.assertEqual(conv.errors, [])
        self.assertIn('class="code-block" data-lang="python"', out)
        self.assertIn('class="code-copy"', out)
        self.assertIn('class="tok-kw">def</span>', out)
        self.assertIn('class="tok-cm"># 中文注释', out)
        self.assertNotIn("cites", out)
        self.assertIn("$x+y$", out)

        tex = md_to_tex(md)
        self.assertIn("\\begin{htdcode}[python]\n# 中文注释：含 $x+y$ 与 100% 符号", tex)
        self.assertIn("\\begin{htdcode}\nplain text % keep\n\\end{htdcode}", tex)
        self.assertEqual(tex_to_md(tex), md)

        legacy = "\\begin{lstlisting}[language=C++]\nint x = 1; // 注释\n\\end{lstlisting}\n"
        self.assertIn("```c++\nint x = 1; // 注释\n```", tex_to_md(legacy))

        with tempfile.TemporaryDirectory() as td:
            src = Path(td) / "src"
            src.mkdir()
            (src / "01.md").write_text("::: 定义 {#alg:1} 测试\n1. a\n\n:::\n", encoding="utf-8")
            issues = run_lint(src)
            self.assertTrue(any(i.rule == "alg-box-style" for i in issues))


if __name__ == "__main__":
    unittest.main()
