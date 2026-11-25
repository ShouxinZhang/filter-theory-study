"""htd/lint 模块化检查与机械化修复单测。"""
from __future__ import annotations

import shutil
import sys
import tempfile
import unittest
from pathlib import Path

SCRIPTS = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(SCRIPTS))

from htd.build import build_project  # noqa: E402
from htd.cli import main as cli_main  # noqa: E402
from htd.lint import fix_markdown_text, fix_project, list_rules, run_lint  # noqa: E402

HAS_TEX = bool(shutil.which("xelatex") and shutil.which("dvisvgm"))


class LintRulesAndFixerTest(unittest.TestCase):
    def test_rules_registered(self):
        ids = {sp.rule_id for sp in list_rules()}
        self.assertTrue({"bare-xref", "box-label-order", "import-placeholder", "math-blank-line", "zh-eponym"} <= ids)

    def test_syntax_errors_detected_and_code_ignored(self):
        with tempfile.TemporaryDirectory() as d:
            src = Path(d)
            (src / "01.md").write_text(
                "由性质 @eq:e48 与定理 @thm:1.1 可得。\n"
                "行内代码 `@eq:ignored` 不应误报。\n"
                "```\n@eq:fenced\n```\n"
                "::: 定理 1.1（存在性） {#thm:1.1}\n内容。\n\n:::\n"
                "<tr><td>@@MID@@ 合计</td></tr>\n",
                encoding="utf-8",
            )
            issues = run_lint(src, lang="zh")
            rules = [it.rule for it in issues if it.severity == "error"]
            self.assertEqual(rules.count("bare-xref"), 2)
            self.assertEqual(rules.count("box-label-order"), 1)
            self.assertEqual(rules.count("import-placeholder"), 1)

    def test_style_warnings_and_lang_filter(self):
        with tempfile.TemporaryDirectory() as d:
            src = Path(d)
            (src / "01.md").write_text(
                "<!--TOC-->\n"
                "下面给出公式：\n\n"
                "$$ {#eq:1}\nA^{\\top} \\quad x\n$$\n\n"
                "其中 $x$ 为状态，见式 {@eq:1}，按（i）与（ii）评估卡尔曼滤波。\n"
                "<figcaption>参数 σ 的曲线</figcaption>\n",
                encoding="utf-8",
            )
            zh_rules = {it.rule for it in run_lint(src, lang="zh")}
            self.assertTrue(
                {
                    "inline-toc",
                    "math-blank-line",
                    "quad-spacing",
                    "transpose-top",
                    "dup-xref-prefix",
                    "inline-roman-list",
                    "unicode-math-caption",
                    "zh-eponym",
                }
                <= zh_rules
            )
            en_rules = {it.rule for it in run_lint(src, lang="en")}
            self.assertNotIn("zh-eponym", en_rules)

            strict_issues = run_lint(src, lang="zh", strict=True)
            self.assertTrue(all(it.severity == "error" for it in strict_issues))

    def test_fixer_is_idempotent_and_preserves_semantics(self):
        raw = (
            "第 @sec:intro 节由定理 @thm:1.1 与不等式 @eq:e46 推出：\n\n"
            "$$ {#eq:e46}\nx = 1\n$$\n\n"
            "其中 $x$ 满足条件 @eq:e46。\n"
            "::: 定理 1.1（主定理） {#thm:1.1}\n正文。\n\n:::\n"
        )
        once = fix_markdown_text(raw)
        twice = fix_markdown_text(once)
        self.assertEqual(once, twice)
        self.assertIn("第 {@sec:intro|n} 节由{@thm:1.1} 与不等式 ({@eq:e46|n}) 推出：\n$$ {#eq:e46}", once)
        self.assertIn("$$\n其中 $x$ 满足条件 {@eq:e46}。", once)
        self.assertIn("::: 定理 {#thm:1.1} 主定理", once)

    def test_fix_project_dry_run_vs_apply(self):
        with tempfile.TemporaryDirectory() as d:
            src = Path(d)
            p = src / "01.md"
            orig = "见 @eq:1。\n"
            p.write_text(orig, encoding="utf-8")
            n, diff = fix_project(src, apply=False)
            self.assertEqual(n, 1)
            self.assertIn("{@eq:1}", diff)
            self.assertEqual(p.read_text(encoding="utf-8"), orig)
            n2, _ = fix_project(src, apply=True)
            self.assertEqual(n2, 1)
            self.assertEqual(p.read_text(encoding="utf-8"), "见 {@eq:1}。\n")

    @unittest.skipUnless(HAS_TEX, "需要 xelatex 与 dvisvgm")
    def test_build_blocks_on_lint_error(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            src = root / "src"
            src.mkdir()
            (src / "01.md").write_text("# 标题\n\n见 @eq:1。\n", encoding="utf-8")
            rc, msg, _ = build_project(src, root / "build", root / "out")
            self.assertEqual(rc, 1)
            self.assertIn("bare-xref", msg)

    def test_cli_lint_exit_codes(self):
        with tempfile.TemporaryDirectory() as d:
            src = Path(d) / "src"
            src.mkdir()
            (src / "01.md").write_text("见 @eq:1。\n", encoding="utf-8")
            self.assertEqual(cli_main(["lint", d]), 1)
            self.assertEqual(cli_main(["lint", d, "--fix", "--apply"]), 0)
            self.assertEqual(cli_main(["lint", d]), 0)


if __name__ == "__main__":
    unittest.main()
