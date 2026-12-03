"""I3（多空行/尾空行/尾注释零差异）与 I4（定理类环境增改删及不成对/非白名单拦截）测试。"""
from __future__ import annotations

import contextlib
import io
from pathlib import Path
import sys
import tempfile
import unittest

SCRIPTS_DIR = Path(__file__).resolve().parents[1]
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

from htd.texsync.codec import tex_to_md  # noqa: E402
from htd.texsync.diffpatch import patch_tex, run_export_cli  # noqa: E402
from htd.texsync.inline import BOOK_SPEC  # noqa: E402


class TestI3WhitespacePreservation(unittest.TestCase):
    def test_multiple_blank_lines_and_trailing_blanks_comments_zero_diff(self) -> None:
        orig_tex = (
            "\n\n"
            "% 文件头注释\n\n"
            "第一段正文。\n\n\n"
            "% 块间注释\n\n"
            "第二段正文。\n\n\n\n"
            "第三段正文。\n\n"
            "% 文件尾注释\n\n"
        )
        md = tex_to_md(orig_tex, BOOK_SPEC)
        res = patch_tex(orig_tex, md, BOOK_SPEC, filename="ws.tex")
        self.assertTrue(res.ok, res.manual_items or res.roundtrip_mismatch)
        self.assertEqual(res.diff_text, "")
        self.assertEqual(res.patched_tex, orig_tex)

    def test_editing_one_paragraph_keeps_other_multi_blanks(self) -> None:
        orig_tex = "第一段。\n\n\n第二段。\n\n\n第三段。\n\n"
        md = tex_to_md(orig_tex, BOOK_SPEC).replace("第二段。", "第二段已改。")
        res = patch_tex(orig_tex, md, BOOK_SPEC, filename="ws2.tex")
        self.assertTrue(res.ok, res.manual_items or res.roundtrip_mismatch)
        self.assertEqual(res.patched_tex, "第一段。\n\n\n第二段已改。\n\n\n第三段。\n\n")


class TestI4TheoremEnvEditAndGatekeeper(unittest.TestCase):
    def test_insert_remark_theorem_and_proof(self) -> None:
        orig_tex = "\\section{分析}\n\n前文段落。\n\n后文段落。\n"
        md = tex_to_md(orig_tex, BOOK_SPEC).replace(
            "后文段落。",
            "::: 注 {#rem:1} 稳定性\n正文说明。\n:::\n\n::: 命题 {#prop:1} 新命题\n命题内容。\n:::\n\n::: 证明\n证明过程。\n:::\n\n后文段落。",
        )
        res = patch_tex(orig_tex, md, BOOK_SPEC, filename="env_add.tex")
        self.assertTrue(res.ok, res.manual_items or res.roundtrip_mismatch)
        self.assertIn("\\begin{remark}[稳定性]\\label{rem:1}\n正文说明。\n\\end{remark}", res.patched_tex)
        self.assertIn("\\begin{proposition}[新命题]\\label{prop:1}\n命题内容。\n\\end{proposition}", res.patched_tex)
        self.assertIn("\\begin{proof}\n证明过程。\n\\end{proof}", res.patched_tex)
        self.assertEqual(tex_to_md(res.patched_tex, BOOK_SPEC), md)

    def test_rename_title_and_change_label_preserving_inline_comment(self) -> None:
        orig_tex = (
            "\\begin{proposition}[旧标题]\\label{prop:old} % 行尾注\n"
            "命题正文。\n"
            "\\end{proposition}\n"
        )
        # 仅改标题
        md1 = tex_to_md(orig_tex, BOOK_SPEC).replace("旧标题", "新标题")
        r1 = patch_tex(orig_tex, md1, BOOK_SPEC, filename="env_tit.tex")
        self.assertTrue(r1.ok, r1.manual_items or r1.roundtrip_mismatch)
        self.assertIn("\\begin{proposition}[新标题]\\label{prop:old} % 行尾注", r1.patched_tex)

        # 同时改 label
        md2 = md1.replace("{#prop:old}", "{#prop:new}")
        r2 = patch_tex(orig_tex, md2, BOOK_SPEC, filename="env_lab.tex")
        self.assertTrue(r2.ok, r2.manual_items or r2.roundtrip_mismatch)
        self.assertIn("\\begin{proposition}[新标题]\\label{prop:new} % 行尾注", r2.patched_tex)

        # 删除标题但保留 label 与注释
        md3 = tex_to_md(orig_tex, BOOK_SPEC).replace(" 旧标题", "")
        r3 = patch_tex(orig_tex, md3, BOOK_SPEC, filename="env_notit.tex")
        self.assertTrue(r3.ok, r3.manual_items or r3.roundtrip_mismatch)
        self.assertIn("\\begin{proposition}\\label{prop:old} % 行尾注", r3.patched_tex)

    def test_add_title_to_untitled_env_and_delete_env(self) -> None:
        orig_tex = (
            "前段。\n\n"
            "\\begin{theorem}\\label{thm:a}\n"
            "定理正文。\n"
            "\\end{theorem}\n\n"
            "后段。\n"
        )
        md_add_tit = tex_to_md(orig_tex, BOOK_SPEC).replace("::: 定理 {#thm:a}", "::: 定理 {#thm:a} 补充标题")
        r1 = patch_tex(orig_tex, md_add_tit, BOOK_SPEC, filename="env_addtit.tex")
        self.assertTrue(r1.ok, r1.manual_items or r1.roundtrip_mismatch)
        self.assertIn("\\begin{theorem}[补充标题]\\label{thm:a}", r1.patched_tex)

        # 删除整个定理环境
        md_del = "前段。\n\n后段。\n"
        r2 = patch_tex(orig_tex, md_del, BOOK_SPEC, filename="env_del.tex")
        self.assertTrue(r2.ok, r2.manual_items or r2.roundtrip_mismatch)
        self.assertEqual(r2.patched_tex, "前段。\n\n后段。\n")

    def test_change_env_kind_updates_both_open_and_close(self) -> None:
        orig_tex = "\\begin{theorem}[标题]\\label{thm:1}\n内容。\n\\end{theorem}\n"
        md = tex_to_md(orig_tex, BOOK_SPEC).replace("::: 定理", "::: 命题")
        res = patch_tex(orig_tex, md, BOOK_SPEC, filename="env_swap.tex")
        self.assertTrue(res.ok, res.manual_items or res.roundtrip_mismatch)
        self.assertIn("\\begin{proposition}[标题]\\label{thm:1}", res.patched_tex)
        self.assertIn("\\end{proposition}", res.patched_tex)

    def test_unpaired_and_non_whitelist_blocked_with_zero_byte_write(self) -> None:
        cases = [
            ("缺少闭合", "前段。\n\n::: 注 {#rem:bad} 未闭合\n正文。\n"),
            ("多余闭合", "前段。\n\n:::\n"),
            ("非白名单", "前段。\n\n::: 习题 {#ex:1} 练习\n题目。\n:::\n"),
            ("证明加label", "前段。\n\n::: 证明 {#prf:1}\n内容。\n:::\n"),
        ]
        for name, bad_md in cases:
            with self.subTest(case=name), tempfile.TemporaryDirectory() as td:
                tp, mp = Path(td) / "sec.tex", Path(td) / "sec.md"
                orig = "前段。\n"
                tp.write_text(orig, encoding="utf-8")
                mp.write_text(bad_md, encoding="utf-8")
                snap = tp.read_bytes()
                err = io.StringIO()
                with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(err):
                    rc = run_export_cli([(tp, mp)], spec=BOOK_SPEC, argv=["--apply"])
                self.assertEqual(rc, 1, f"{name} 应返回 1")
                self.assertIn("需人工处理", err.getvalue(), f"{name} 应报告需人工处理")
                self.assertEqual(tp.read_bytes(), snap, f"{name} 必须保证 0 字节写入")


if __name__ == "__main__":
    unittest.main()
