"""语法强阻断 lint 规则（默认 error，在 build 阶段自动阻断）。"""
from __future__ import annotations

import re
from pathlib import Path

from .registry import Issue, register_rule

_CODE_FENCE = re.compile(r"^\s*```")
_INLINE_CODE = re.compile(r"`[^`\n]+`")
_BARE_XREF = re.compile(
    r"(?<!\{)(?<!\[)(?<![\w.])@((?:eq|fig|tab|sec|thm|prop|lem|cor|alg|def|rem|ex|cw):[\w.:-]+)"
)
_MISPLACED_BOX_LABEL = re.compile(
    r"^:::[ \t]*(\S+)[ \t]+(?!\{#)([^\n]*?)[ \t]+\{#([^\s}]+)\}[ \t]*$"
)
_IMPORT_PLACEHOLDER = re.compile(r"@@(?:MID|TOP|BOT)@@")


def _iter_non_code_lines(text: str):
    in_code = False
    for idx, line in enumerate(text.splitlines(), 1):
        if _CODE_FENCE.match(line):
            in_code = not in_code
            continue
        if in_code:
            continue
        yield idx, _INLINE_CODE.sub("", line)


@register_rule(
    "bare-xref",
    severity="error",
    fixable=True,
    summary="禁止漏写花括号的裸 @kind:id 交叉引用",
)
def check_bare_xref(path: Path, text: str, lang: str) -> list[Issue]:
    out: list[Issue] = []
    for ln, clean in _iter_non_code_lines(text):
        for m in _BARE_XREF.finditer(clean):
            lab = m.group(1).rstrip(".,;:)")
            out.append(
                Issue(
                    rule="bare-xref",
                    severity="error",
                    file=path.name,
                    line=ln,
                    message=f"裸交叉引用 @{lab} 缺少花括号，应写为 {{@{lab}}}",
                    fixable=True,
                )
            )
    return out


@register_rule(
    "box-label-order",
    severity="error",
    fixable=True,
    summary="::: 块中 {#id} 必须紧跟类型之后，不能放在标题或编号后面",
)
def check_box_label_order(path: Path, text: str, lang: str) -> list[Issue]:
    out: list[Issue] = []
    for ln, clean in _iter_non_code_lines(text):
        if m := _MISPLACED_BOX_LABEL.match(clean):
            kind, middle, lab = m.group(1), m.group(2).strip(), m.group(3)
            out.append(
                Issue(
                    rule="box-label-order",
                    severity="error",
                    file=path.name,
                    line=ln,
                    message=f"::: {kind} 的标签 {{#{lab}}} 错放在「{middle}」后，应改为 ::: {kind} {{#{lab}}} ...",
                    fixable=True,
                )
            )
    return out


@register_rule(
    "import-placeholder",
    severity="error",
    fixable=False,
    summary="禁止残留导入脚本占位符（如 @@MID@@）",
)
def check_import_placeholder(path: Path, text: str, lang: str) -> list[Issue]:
    out: list[Issue] = []
    for ln, clean in _iter_non_code_lines(text):
        if m := _IMPORT_PLACEHOLDER.search(clean):
            out.append(
                Issue(
                    rule="import-placeholder",
                    severity="error",
                    file=path.name,
                    line=ln,
                    message=f"检测到导入占位符残留 {m.group(0)}",
                    fixable=False,
                )
            )
    return out
