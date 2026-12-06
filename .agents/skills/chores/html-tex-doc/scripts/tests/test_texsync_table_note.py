"""表格表注（\\parbox{...}{注：...}）TeX <-> MD 双向同步单元测试。"""
from __future__ import annotations

import sys
import tempfile
import unittest
from pathlib import Path

SCRIPTS = Path(__file__).resolve().parent.parent
if str(SCRIPTS) not in sys.path:
    sys.path.insert(0, str(SCRIPTS))

from htd.texsync.codec import tex_to_md
from htd.texsync.diffpatch import patch_tex, patch_tex_hierarchy
from htd.texsync.floats import tex_root_ctx
from htd.texsync.inline import BOOK_SPEC
from htd.texsync.notes import extract_table_note_span, patch_table_note, render_table_note_md

TABLE_PARBOX_INLINE = r"""\begin{table}[!htb]
\centering
\caption{共同子集的末步识别准确率}
\label{cw:tab:ml-posterior}
\wuhao\setlength{\tabcolsep}{5pt}
\begin{tabular}{lcc}
\toprule[1.5pt]
方法 & 原图（\%） & $W_2\downarrow$ \\
\midrule[1pt]
BPF & 55.6 & 0.800 \\
静态摊销 & \textbf{94.8} & \textbf{0.396} \\
\bottomrule[1.5pt]
\end{tabular}
\par\vspace{3pt}
{\wuhao\parbox{0.96\linewidth}{\hspace*{\ccwd}注：表中“累积在线”耗时为静态摊销的 190 余倍，准确率升至 87.5\%（末步 $W_2=0.598$）。}}
\end{table}
"""

TABLE_NO_NOTE = r"""\begin{table}[htbp]
\centering
\caption{无表注表格}
\label{tab:no-note}
\begin{tabular}{lc}
\toprule
A & B \\
\midrule
1 & 2 \\
\bottomrule
\end{tabular}
\end{table}
"""


class TestTableNoteSync(unittest.TestCase):
    def test_inline_wrapped_parbox_import_roundtrip_and_patch(self) -> None:
        md0 = tex_to_md(TABLE_PARBOX_INLINE, BOOK_SPEC)
        self.assertIn('<p class="note">注：表中“累积在线”耗时为静态摊销的 190 余倍，准确率升至 87.5%（末步 $W_2=0.598$）。</p>', md0)
        res0 = patch_tex(TABLE_PARBOX_INLINE, md0, BOOK_SPEC)
        self.assertTrue(res0.ok and not res0.diff_text, (res0.manual_items, res0.diff_text))

        md1 = md0.replace("190 余倍", "200 余倍").replace("55.6", "56.0").replace("末步识别准确率", "末步准确率")
        res1 = patch_tex(TABLE_PARBOX_INLINE, md1, BOOK_SPEC)
        self.assertTrue(res1.ok, (res1.manual_items, res1.roundtrip_mismatch))
        self.assertIn(r"{\wuhao\parbox{0.96\linewidth}{\hspace*{\ccwd}注：表中“累积在线”耗时为静态摊销的 200 余倍，准确率升至 87.5\%（末步 $W_2=0.598$）。}}", res1.patched_tex)
        self.assertIn("BPF & 56.0 & 0.800", res1.patched_tex)
        self.assertIn(r"\caption{共同子集的末步准确率}", res1.patched_tex)

    def test_sbox_wd0_parbox_import_and_hierarchy_patch(self) -> None:
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            (root / "tables").mkdir()
            sub = root / "tables/rt.tex"
            sub.write_text("\\begin{tabular}{lr}\n\\toprule\n方法 & 耗时 \\\\\n\\midrule\nBPF & $38.01$ \\\\\n\\bottomrule\n\\end{tabular}\n", encoding="utf-8")
            parent = root / "chap.tex"
            parent_tex = (
                "\\begin{table}[htbp]\n\\centering\n\\caption{计算开销}\n\\label{tab:rt}\n"
                "\\sbox0{\\input{tables/rt.tex}}%\n\\usebox0\n\\par\\vspace{3pt}\n"
                "\\parbox{\\wd0}{\\wuhao\\hspace*{\\ccwd}注：取 $m=1$，$N=500$，按 95\\% 区间统计}\n\\end{table}\n"
            )
            parent.write_text(parent_tex, encoding="utf-8")
            with tex_root_ctx(root):
                md0 = tex_to_md(parent_tex, BOOK_SPEC)
            self.assertIn('<p class="note">注：取 $m=1$，$N=500$，按 95% 区间统计</p>', md0)
            res0 = patch_tex_hierarchy(parent, md0, root, BOOK_SPEC)
            self.assertTrue(all(r.ok and not r.diff_text for _, r in res0))

            md1 = md0.replace("$N=500$", "$N=1000$").replace("$38.01$", "$36.50$")
            results = dict(patch_tex_hierarchy(parent, md1, root, BOOK_SPEC))
            self.assertTrue(all(r.ok for r in results.values()))
            self.assertIn(r"\parbox{\wd0}{\wuhao\hspace*{\ccwd}注：取 $m=1$，$N=1000$，按 95\% 区间统计}", results[parent].patched_tex)
            self.assertIn("BPF & $36.50$", results[sub.resolve()].patched_tex)

    def test_no_note_regression_and_structural_note_rejection(self) -> None:
        self.assertIsNone(extract_table_note_span(TABLE_NO_NOTE))
        self.assertEqual(render_table_note_md(TABLE_NO_NOTE, BOOK_SPEC), "")
        self.assertIsNone(patch_table_note(TABLE_NO_NOTE, "注：新增", BOOK_SPEC))
        md_no = tex_to_md(TABLE_NO_NOTE, BOOK_SPEC)
        self.assertNotIn('<p class="note">', md_no)
        self.assertTrue(patch_tex(TABLE_NO_NOTE, md_no, BOOK_SPEC).ok)
        # 删除原有表注应拒绝自动回写
        md_with = tex_to_md(TABLE_PARBOX_INLINE, BOOK_SPEC)
        md_removed = "\n".join(ln for ln in md_with.splitlines() if not ln.startswith('<p class="note">')) + "\n"
        self.assertFalse(patch_tex(TABLE_PARBOX_INLINE, md_removed, BOOK_SPEC).ok)


if __name__ == "__main__":
    unittest.main()
