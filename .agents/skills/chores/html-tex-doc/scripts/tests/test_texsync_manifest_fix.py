"""I1（连续编号去旧前缀）与 I2（嵌套摘要发现、cabstract/eabstract 往返、hithesis 标题提取）测试。"""
from __future__ import annotations

import contextlib
import io
import json
from pathlib import Path
import sys
import tempfile
import unittest

SCRIPTS_DIR = Path(__file__).resolve().parents[1]
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

from htd.texsync.manifest import discover_tex_project, execute_export, execute_import  # noqa: E402


def _write(path: Path, text: str) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    return path


class TestManifestI1Numbering(unittest.TestCase):
    def test_sequential_numbering_strips_old_two_digit_prefix(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root, html = Path(td) / "thesis", Path(td) / "thesis/html"
            _write(
                root / "main.tex",
                "\\documentclass{hithesisbook}\n\\begin{document}\n\\mainmatter\n"
                "\\input{body/00_chapter01}\n"
                "\\input{sections/05_algorithms}\n"
                "\\input{back/04_conclusion}\n"
                "\\input{back/09-appendix}\n"
                "\\input{back/ack}\n"
                "\\end{document}\n",
            )
            for rel in ("body/00_chapter01.tex", "sections/05_algorithms.tex", "back/04_conclusion.tex", "back/09-appendix.tex", "back/ack.tex"):
                _write(root / rel, "\\chapter{测试}\n\n正文。\n")

            mf = discover_tex_project(root, html)
            mds = [p["md"] for p in mf.pairs]
            self.assertEqual(
                mds,
                [
                    "src/00_chapter01.md",
                    "src/01_algorithms.md",
                    "src/02_conclusion.md",
                    "src/03_appendix.md",
                    "src/04_ack.md",
                ],
            )

    def test_existing_legacy_md_name_is_preserved(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root, html = Path(td) / "thesis", Path(td) / "thesis/html"
            _write(root / "main.tex", "\\documentclass{ctexart}\n\\begin{document}\n\\input{sections/05_intro}\n\\input{sections/09_method}\n\\end{document}\n")
            _write(root / "sections/05_intro.tex", "\\section{引言}\n\n第一段。\n")
            _write(root / "sections/09_method.tex", "\\section{方法}\n\n第二段。\n")
            _write(html / "src/05_intro.md", "# 引言\n\n第一段。\n")

            mf = discover_tex_project(root, html)
            self.assertEqual([p["md"] for p in mf.pairs], ["src/05_intro.md", "src/01_method.md"])


class TestManifestI2NestedAbstractAndTitle(unittest.TestCase):
    def _make_hithesis_project(self, root: Path, *, title_in_main: bool = False) -> None:
        title_line = r"ctitle={主文件直接定义的\\{\LaTeX}标题}," if title_in_main else ""
        _write(
            root / "main.tex",
            f"\\documentclass{{hithesisbook}}\n"
            f"{'\\hitsetup{' + title_line + '}' if title_in_main else ''}\n"
            "\\begin{document}\n"
            "\\frontmatter\n"
            "\\input{config/cover}\n"
            "\\mainmatter\n"
            "\\input{body/01_intro}\n"
            "\\end{document}\n",
        )
        cover_title = "" if title_in_main else "  ctitle={联合优化下的非线性滤波\\\\神经网络与输运方法},\n"
        _write(
            root / "config/cover.tex",
            "\\hitsetup{\n"
            f"{cover_title}"
            "  cauthor={测试作者},\n"
            "}\n"
            "\\input{front/abstracts}\n",
        )
        _write(
            root / "front/abstracts.tex",
            "% 摘要文件\n"
            "\\begin{cabstract}\n"
            "中文摘要第一段。\n\n"
            "中文摘要第二段。\n"
            "\\end{cabstract}\n"
            "\\begin{eabstract}\n"
            "English abstract first paragraph.\n\n"
            "English abstract second paragraph.\n"
            "\\end{eabstract}\n",
        )
        _write(root / "body/01_intro.tex", "\\chapter{绪论}\n\n正文段落。\n")

    def test_nested_abstracts_import_export_roundtrip_and_ctitle(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root, html = Path(td) / "thesis", Path(td) / "thesis/html"
            self._make_hithesis_project(root)

            with contextlib.redirect_stdout(io.StringIO()):
                self.assertEqual(execute_import(root, html, apply=True), 0)

            main_md = (html / "src/main.md").read_text(encoding="utf-8")
            self.assertIn("title: 联合优化下的非线性滤波神经网络与输运方法", main_md)
            self.assertIn("<h1>联合优化下的非线性滤波神经网络与输运方法</h1>", main_md)
            self.assertIn('<p class="h2">摘要</p>', main_md)
            self.assertIn("中文摘要第一段。", main_md)
            self.assertIn('<p class="h2">Abstract</p>', main_md)
            self.assertIn("English abstract first paragraph.", main_md)
            self.assertIn("<!--include 00_intro.md-->", main_md)

            mf = json.loads((html / "texsync.json").read_text(encoding="utf-8"))
            abs_pairs = [p for p in mf["pairs"] if p.get("tex_env")]
            self.assertEqual([p["tex_env"] for p in abs_pairs], ["cabstract", "eabstract"])
            self.assertEqual([p["tex"] for p in abs_pairs], ["front/abstracts.tex", "front/abstracts.tex"])

            # 首次导入后 check 零差异，无修改 export 零差异
            out_chk = io.StringIO()
            with contextlib.redirect_stdout(out_chk):
                self.assertEqual(execute_import(root, html, check=True), 0)
            self.assertEqual(out_chk.getvalue(), "")

            out_exp = io.StringIO()
            with contextlib.redirect_stdout(out_exp):
                self.assertEqual(execute_export(html, apply=False), 0)
            self.assertEqual(out_exp.getvalue(), "")

            # 同时修改中英文摘要各一句，链式累积回写到同一 abstracts.tex
            edited = main_md.replace("中文摘要第二段。", "中文摘要第二段已修订。").replace(
                "English abstract second paragraph.", "English abstract second paragraph revised."
            )
            (html / "src/main.md").write_text(edited, encoding="utf-8")

            with contextlib.redirect_stdout(io.StringIO()):
                self.assertEqual(execute_export(html, apply=True), 0)

            abs_tex = (root / "front/abstracts.tex").read_text(encoding="utf-8")
            self.assertIn("中文摘要第二段已修订。", abs_tex)
            self.assertIn("English abstract second paragraph revised.", abs_tex)
            self.assertTrue(abs_tex.startswith("% 摘要文件\n"))

            with contextlib.redirect_stdout(io.StringIO()):
                self.assertEqual(execute_import(root, html, check=True), 0)

    def test_main_md_frame_guard_blocks_write(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root, html = Path(td) / "thesis", Path(td) / "thesis/html"
            self._make_hithesis_project(root)
            with contextlib.redirect_stdout(io.StringIO()):
                self.assertEqual(execute_import(root, html, apply=True), 0)

            snap = (root / "front/abstracts.tex").read_bytes()
            main_md_p = html / "src/main.md"
            main_md_p.write_text(main_md_p.read_text(encoding="utf-8").replace("<h1>联合优化下的非线性滤波神经网络与输运方法</h1>", "<h1>篡改标题</h1>"), encoding="utf-8")

            err = io.StringIO()
            with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(err):
                rc = execute_export(html, apply=True)
            self.assertEqual(rc, 1)
            self.assertIn("需人工处理", err.getvalue())
            self.assertEqual((root / "front/abstracts.tex").read_bytes(), snap)

    def test_ctitle_in_main_tex_preamble_is_extracted(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root, html = Path(td) / "thesis", Path(td) / "thesis/html"
            self._make_hithesis_project(root, title_in_main=True)
            with contextlib.redirect_stdout(io.StringIO()):
                self.assertEqual(execute_import(root, html, apply=True), 0)
            main_md = (html / "src/main.md").read_text(encoding="utf-8")
            self.assertIn("title: 主文件直接定义的", main_md)


if __name__ == "__main__":
    unittest.main()
