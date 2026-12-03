"""单元测试：Web 端按章编号（numbering: chapter / chapter-dot）与 BOOK_SPEC 自动配置。"""
from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from htd.numbering import number
from htd.texsync.front import _build_main_md_skeleton
from htd.texsync.inline import BOOK_SPEC, KALMAN_SPEC
from htd.workspace import read_paper_meta


SAMPLE_DOC = """
<h2 data-label="sec:c1">绪论</h2>
<div class="eq" data-label="eq:1">$$x=1$$</div>
<h2 data-label="sec:c2">理论</h2>
<div class="eq" data-label="eq:2">$$x=2$$</div>
<div class="eq" data-label="eq:3">$$x=3$$</div>
<div class="thm" data-kind="定理" data-label="thm:1">t1</div>
<div class="thm" data-kind="定理" data-num="99" data-label="thm:explicit">t2</div>
<figure class="fig" data-label="fig:1"></figure>
<figure class="tbl" data-label="tbl:1"></figure>
<figure class="alg" data-label="alg:1"></figure>
<h2 data-label="sec:c3">算法</h2>
<div class="eq" data-label="eq:4">$$x=4$$</div>
<div class="thm" data-kind="定理" data-label="thm:2">t3</div>
"""


class TestChapterNumbering(unittest.TestCase):
    def test_default_global_numbering_unchanged(self) -> None:
        errs: list[str] = []
        lab = number(SAMPLE_DOC, errs)
        self.assertEqual(errs, [])
        self.assertEqual(lab["eq:1"]["num"], "1")
        self.assertEqual(lab["eq:2"]["num"], "2")
        self.assertEqual(lab["eq:4"]["num"], "4")
        self.assertEqual(lab["thm:2"]["text"], "定理 2")

    def test_chapter_hyphen_numbering_and_reset(self) -> None:
        errs: list[str] = []
        lab = number(SAMPLE_DOC, errs, numbering="chapter")
        self.assertEqual(errs, [])
        self.assertEqual(lab["eq:1"]["text"], "式 (1-1)")
        self.assertEqual(lab["eq:2"]["text"], "式 (2-1)")
        self.assertEqual(lab["eq:3"]["text"], "式 (2-2)")
        self.assertEqual(lab["thm:1"]["text"], "定理 2-1")
        self.assertEqual(lab["thm:explicit"]["text"], "定理 99")
        self.assertEqual(lab["fig:1"]["text"], "图 2-1")
        self.assertEqual(lab["tbl:1"]["text"], "表 2-1")
        self.assertEqual(lab["alg:1"]["text"], "算法 2-1")
        self.assertEqual(lab["eq:4"]["text"], "式 (3-1)")
        self.assertEqual(lab["thm:2"]["text"], "定理 3-1")

    def test_chapter_dot_numbering(self) -> None:
        errs: list[str] = []
        lab = number(SAMPLE_DOC, errs, lang="en", numbering="chapter-dot")
        self.assertEqual(errs, [])
        self.assertEqual(lab["eq:2"]["text"], "Eq. (2.1)")
        self.assertEqual(lab["fig:1"]["text"], "Fig. 2.1")

    def test_workspace_reads_numbering_and_book_skeleton_emits_it(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            (root / "main.tex").write_text("\\documentclass{ctexbook}\n\\title{测试}\n", encoding="utf-8")
            book_md = _build_main_md_skeleton(root / "main.tex", [{"tex": "c1.tex", "md": "src/00_c1.md"}], BOOK_SPEC)
            art_md = _build_main_md_skeleton(root / "main.tex", [{"tex": "c1.tex", "md": "src/00_c1.md"}], KALMAN_SPEC)
            self.assertIn("numbering: chapter", book_md)
            self.assertNotIn("numbering: chapter", art_md)
            src = root / "src"
            src.mkdir()
            (src / "main.md").write_text(book_md, encoding="utf-8")
            meta = read_paper_meta(src)
            self.assertEqual(meta.numbering, "chapter")


if __name__ == "__main__":
    unittest.main()
