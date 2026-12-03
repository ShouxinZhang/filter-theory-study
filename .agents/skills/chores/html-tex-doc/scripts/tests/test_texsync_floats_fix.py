"""I5/I6 浮动体图题、表题、表格单元格与子文件表格回写单元测试。"""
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
from htd.texsync.floats import TEX_ROOT, patch_caption, tex_root_ctx
from htd.texsync.inline import BOOK_SPEC, KALMAN_SPEC

ML_MAIN_TEX = r"""\begin{table}[!htb]
\centering
% \caption{被注释的旧表题}
\caption{MNIST 逐窗口序贯数字识别主实验结果}
\label{cw:tab:ml-main}
\vspace{0.5em}\wuhao\setlength{\tabcolsep}{5pt}
\begin{tabular}{lccccc}
\toprule[1.5pt]
 & \multicolumn{2}{c}{识别准确率（\%）$\uparrow$} & 类别后验 & 还原 & 每步在线耗时 \\
方法 & $k=8$ & $k=16$ & 平方误差 $\downarrow$ & 均方误差 $\downarrow$ & （ms）$\downarrow$ \\
\midrule[1pt]
BPF & $49.1\pm3.0$ & $49.2\pm3.1$ & $1.016\pm0.062$ & $0.0762$ & $0.034$ \\ % 行尾注释
ETPF & $54.3\pm1.4$ & $54.7\pm1.0$ & $0.902\pm0.021$ & $0.0638$ & $0.24$ \\
\bottomrule[1.5pt]
\end{tabular}
\par\vspace{3pt}
{\wuhao 注：取 $N=256$，$500$ 幅测试图像\par}
\end{table}
"""

FIG_TEX = r"""\begin{figure}[!htb]
\centering
\includegraphics[width=0.94\linewidth]{figs/completed_work/ml_curves.pdf}
\par\vspace{3pt}
{\wuhao 注：实线/虚线为均值\par\vspace{2pt}}
\caption[短图题]{五种潜空间滤波方法的演化}
\label{cw:fig:ml-curves}
\end{figure}
"""


class TestFloatsPatchFix(unittest.TestCase):
    def test_i5_table_caption_minimal_patch(self) -> None:
        md0 = tex_to_md(ML_MAIN_TEX, BOOK_SPEC)
        md1 = md0.replace("MNIST 逐窗口序贯数字识别主实验结果", "MNIST 逐窗口序贯数字识别主实验结果（独立测试集）")
        res = patch_tex(ML_MAIN_TEX, md1, BOOK_SPEC)
        self.assertTrue(res.ok, (res.manual_items, res.roundtrip_mismatch))
        self.assertIn(r"\caption{MNIST 逐窗口序贯数字识别主实验结果（独立测试集）}", res.patched_tex)
        self.assertIn(r"% \caption{被注释的旧表题}", res.patched_tex)
        self.assertIn(r"{\wuhao 注：取 $N=256$，$500$ 幅测试图像\par}", res.patched_tex)
        self.assertEqual(res.patched_tex.replace("（独立测试集）", ""), ML_MAIN_TEX)

    def test_i5_figure_caption_and_htdfig(self) -> None:
        md0 = tex_to_md(FIG_TEX, BOOK_SPEC)
        md1 = md0.replace("五种潜空间滤波方法的演化", "五种潜空间滤波方法在 $K=16$ 步内的演化")
        res = patch_tex(FIG_TEX, md1, BOOK_SPEC)
        self.assertTrue(res.ok, (res.manual_items, res.roundtrip_mismatch))
        self.assertIn(r"\caption[短图题]{五种潜空间滤波方法在 $K=16$ 步内的演化}", res.patched_tex)
        self.assertIn(r"{\wuhao 注：实线/虚线为均值\par\vspace{2pt}}", res.patched_tex)

        htd_tex = r"\htdfig{figs/a.tex}{fig:a}{旧图题}" + "\n"
        htd_md = tex_to_md(htd_tex, KALMAN_SPEC).replace("旧图题", "新图题")
        res2 = patch_tex(htd_tex, htd_md, KALMAN_SPEC)
        self.assertTrue(res2.ok)
        self.assertEqual(res2.patched_tex, r"\htdfig{figs/a.tex}{fig:a}{新图题}" + "\n")

    def test_i5_figure_img_or_label_change_rejected(self) -> None:
        md0 = tex_to_md(FIG_TEX, BOOK_SPEC)
        res_img = patch_tex(FIG_TEX, md0.replace("ml_curves.svg", "other.svg"), BOOK_SPEC)
        self.assertFalse(res_img.ok)
        self.assertTrue(res_img.manual_items)
        res_lab = patch_tex(FIG_TEX, md0.replace("cw:fig:ml-curves", "cw:fig:other"), BOOK_SPEC)
        self.assertFalse(res_lab.ok)

    def test_i6_table_cell_and_caption_combined(self) -> None:
        md0 = tex_to_md(ML_MAIN_TEX, BOOK_SPEC)
        md1 = md0.replace("$49.1\\pm3.0$", "$48.0\\pm3.0$").replace("MNIST 逐窗口序贯数字识别主实验结果", "MNIST 主实验结果")
        res = patch_tex(ML_MAIN_TEX, md1, BOOK_SPEC)
        self.assertTrue(res.ok, (res.manual_items, res.roundtrip_mismatch))
        self.assertIn(r"BPF & $48.0\pm3.0$ & $49.2\pm3.1$", res.patched_tex)
        self.assertIn(r"% 行尾注释", res.patched_tex)
        self.assertIn(r"\multicolumn{2}{c}{识别准确率（\%）$\uparrow$}", res.patched_tex)
        self.assertIn(r"\caption{MNIST 主实验结果}", res.patched_tex)

    def test_i6_adjacent_para_and_table_replace(self) -> None:
        tex = ML_MAIN_TEX + "\n原始说明段落。\n"
        md0 = tex_to_md(tex, BOOK_SPEC)
        md1 = md0.replace("$49.1\\pm3.0$", "$48.0\\pm3.0$").replace("原始说明段落。", "更新说明段落。")
        res = patch_tex(tex, md1, BOOK_SPEC)
        self.assertTrue(res.ok, (res.manual_items, res.roundtrip_mismatch))
        self.assertIn("$48.0\\pm3.0$", res.patched_tex)
        self.assertIn("更新说明段落。", res.patched_tex)

    def test_i6_structural_changes_rejected(self) -> None:
        md0 = tex_to_md(ML_MAIN_TEX, BOOK_SPEC)
        # 1) 删除一行
        md_del_row = md0.replace("<tr><td>ETPF</td><td>$54.3\\pm1.4$</td><td>$54.7\\pm1.0$</td><td>$0.902\\pm0.021$</td><td>$0.0638$</td><td>$0.24$</td></tr>\n", "")
        self.assertFalse(patch_tex(ML_MAIN_TEX, md_del_row, BOOK_SPEC).ok)
        # 2) 新增一行
        md_add_row = md0.replace("</tbody>", "<tr><td>NEW</td><td>1</td><td>2</td><td>3</td><td>4</td><td>5</td></tr>\n</tbody>")
        self.assertFalse(patch_tex(ML_MAIN_TEX, md_add_row, BOOK_SPEC).ok)
        # 3) 修改 \multicolumn 跨度
        md_mc = md0.replace(r"\multicolumn{2}{c}", r"\multicolumn{3}{c}")
        self.assertFalse(patch_tex(ML_MAIN_TEX, md_mc, BOOK_SPEC).ok)
        # 4) 增加列
        md_col = md0.replace("<td>$0.034$</td></tr>", "<td>$0.034$</td><td>extra</td></tr>")
        self.assertFalse(patch_tex(ML_MAIN_TEX, md_col, BOOK_SPEC).ok)

    def test_subfile_sbox_table_context_and_hierarchy_patch(self) -> None:
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            (root / "tables").mkdir()
            sub = root / "tables/runtime_table.tex"
            sub_orig = (
                "% !TeX root = ../main.tex\n"
                "\\begin{tabular}{lrr}\n"
                "\\toprule[1.5pt]\n"
                "算法 & 耗时 & 误差 \\\\\n"
                "\\midrule[1pt]\n"
                "BPF & $38.01$ & $43.83$ \\\\\n"
                "ETPF & $28293.09$ & $44.43$ \\\\\n"
                "\\bottomrule[1.5pt]\n"
                "\\end{tabular}\n"
            )
            sub.write_text(sub_orig, encoding="utf-8")
            parent = root / "chap.tex"
            parent_orig = (
                "\\begin{table}[htbp]\n"
                "\\centering\n"
                "\\caption{运行时间对比}\n"
                "\\label{tab:rt}\n"
                "\\sbox0{\\input{tables/runtime_table.tex}}%\n"
                "\\usebox0\n"
                "\\end{table}\n"
            )
            parent.write_text(parent_orig, encoding="utf-8")

            # 未设置 TEX_ROOT 时保持旧行为（空 thead/tbody），且 patch_tex_hierarchy 零差异不误报
            self.assertIsNone(TEX_ROOT.get())
            md_no_ctx = tex_to_md(parent_orig, BOOK_SPEC)
            self.assertIn("<thead></thead>", md_no_ctx)
            res_unexp = patch_tex_hierarchy(parent, md_no_ctx, root, BOOK_SPEC)
            self.assertTrue(all(r.ok and not r.diff_text for _, r in res_unexp))

            # 设置 TEX_ROOT 后展开子文件表格
            with tex_root_ctx(root):
                md_ctx = tex_to_md(parent_orig, BOOK_SPEC)
            self.assertIn("<td>$38.01$</td>", md_ctx)

            # 同时修改父文件表题和子文件单元格
            md_edit = md_ctx.replace("运行时间对比", "运行时间与误差对比").replace("$38.01$", "$37.50$")
            results = dict(patch_tex_hierarchy(parent, md_edit, root, BOOK_SPEC))
            self.assertTrue(all(r.ok for r in results.values()), [(p.name, r.manual_items, r.roundtrip_mismatch) for p, r in results.items()])
            self.assertIn(parent, results)
            self.assertIn(sub.resolve(), results)
            self.assertIn(r"\caption{运行时间与误差对比}", results[parent].patched_tex)
            self.assertIn("BPF & $37.50$ & $43.83$", results[sub.resolve()].patched_tex)
            self.assertEqual(sub.read_text(encoding="utf-8"), sub_orig)  # patch_tex_hierarchy 不写盘

            # 子文件表格删行反例 -> 拒绝
            md_bad = md_ctx.replace("<tr><td>ETPF</td><td>$28293.09$</td><td>$44.43$</td></tr>\n", "")
            bad_res = patch_tex_hierarchy(parent, md_bad, root, BOOK_SPEC)
            self.assertFalse(all(r.ok for _, r in bad_res))

    def test_patch_caption_returns_none_without_caption(self) -> None:
        self.assertIsNone(patch_caption(r"\begin{table}\end{table}", "新表题", BOOK_SPEC))


if __name__ == "__main__":
    unittest.main()
