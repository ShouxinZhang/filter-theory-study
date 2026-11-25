"""幂等机械化修复器：仅改写无歧义语法与空行问题，默认预览 diff，--apply 落盘。"""
from __future__ import annotations

import difflib
import re
from pathlib import Path

from .registry import iter_markdown_files

_CODE_FENCE = re.compile(r"^\s*```")
_FENCE_MATH = re.compile(r"^\s*\$\$(?:\s*\{#[^}]+\})?\s*$")
_CONT_HEAD = re.compile(r"^(?:其中|这里|式中|即|从而|这里，|其中，|式中，|由此|进而|故|因此|记)")
_SENT_END = re.compile(r"[。！？.!?：:；;]$")
_MISPLACED_BOX_LABEL = re.compile(
    r"^:::[ \t]*(\S+)[ \t]+(?!\{#)([^\n]*?)[ \t]+\{#([^\s}]+)\}[ \t]*$"
)


def _fix_bare_xref_line(line: str) -> str:
    # 1. 第 @sec:xxx 节 -> 第 {@sec:xxx|n} 节
    line = re.sub(r"第\s*(?<!\{)@(sec:[\w.:-]+)\s*节", r"第 {@\1|n} 节", line)
    # 2. 附录 @sec:xxx -> 附录 {@sec:xxx|n}
    line = re.sub(r"附录\s*(?<!\{)@(sec:[\w.:-]+)", r"附录 {@\1|n}", line)
    # 3. 避免「不等式 @eq:x」吞掉「式」变成「不等{@eq:x}」
    line = re.sub(r"(不等式)\s*(?<!\{)@(eq:[\w.:-]+)", r"\1 ({@\2|n})", line)
    # 4. 定理/命题/引理/推论/图/表/式 @kind:xxx -> {@kind:xxx}
    line = re.sub(
        r"(?<![不等])(?:定理|命题|引理|推论|定义|注|例|算法|图|表|式)\s*(?<!\{)@((?:thm|prop|lem|cor|def|rem|ex|alg|fig|tab|eq):[\w.:-]+)",
        r"{@\1}",
        line,
    )
    # 5. 其余裸 @kind:xxx -> {@kind:xxx}
    line = re.sub(
        r"(?<!\{)(?<!\[)(?<![\w.])@((?:eq|fig|tab|sec|thm|prop|lem|cor|alg|def|rem|ex|cw):[\w.:-]+)",
        r"{@\1}",
        line,
    )
    return line


def _fix_box_label_line(line: str) -> str:
    m = _MISPLACED_BOX_LABEL.match(line)
    if not m:
        return line
    kind, middle, lab = m.group(1), m.group(2).strip(), m.group(3)
    # 若 middle 仅是编号（如 "1.1"），去掉裸编号以免与自动编号重复；若含括号标题，保留标题文本
    title_m = re.match(r"^(?:\d+(?:\.\d+)*)\s*(?:（([^）]+)）|\(([^)]+)\))?$", middle)
    if title_m:
        title = title_m.group(1) or title_m.group(2) or ""
    else:
        title = middle
    return f"::: {kind} {{#{lab}}}" + (f" {title}" if title else "")


def fix_markdown_text(text: str, *, rules: set[str] | None = None) -> str:
    """对单份 Markdown 文本执行指定（或全部可修复）规则的幂等改写。"""
    enabled = rules or {"bare-xref", "box-label-order", "math-blank-line"}
    lines = text.splitlines()
    trailing_nl = text.endswith("\n")

    # 行级修复（跳过代码块）
    in_code = False
    fixed: list[str] = []
    for line in lines:
        if _CODE_FENCE.match(line):
            in_code = not in_code
            fixed.append(line)
            continue
        if in_code:
            fixed.append(line)
            continue
        if "box-label-order" in enabled:
            line = _fix_box_label_line(line)
        if "bare-xref" in enabled:
            line = _fix_bare_xref_line(line)
        fixed.append(line)

    # 段内 $$ 多余空行清理
    if "math-blank-line" in enabled:
        cleaned: list[str] = []
        in_code = False
        in_math = False
        i, n = 0, len(fixed)
        while i < n:
            cur = fixed[i]
            if _CODE_FENCE.match(cur):
                in_code = not in_code
                cleaned.append(cur)
                i += 1
                continue
            if not in_code and _FENCE_MATH.match(cur):
                if not in_math:
                    if len(cleaned) >= 2 and not cleaned[-1].strip() and cleaned[-2].strip():
                        prev = cleaned[-2].strip()
                        if not prev.startswith(("#", ":::", "<", "-", "*", ">", "|")) and (
                            prev.endswith(("：", ":", "，", ",")) or not _SENT_END.search(prev)
                        ):
                            cleaned.pop()
                    cleaned.append(cur)
                    in_math = True
                    i += 1
                    continue
                cleaned.append(cur)
                in_math = False
                if i + 2 < n and not fixed[i + 1].strip() and _CONT_HEAD.match(fixed[i + 2].strip()):
                    i += 2
                else:
                    i += 1
                continue
            cleaned.append(cur)
            i += 1
        fixed = cleaned

    out = "\n".join(fixed)
    return out + ("\n" if trailing_nl else "")


def fix_project(
    src_dir: Path,
    *,
    apply: bool = False,
    rules: set[str] | None = None,
) -> tuple[int, str]:
    """修复 src_dir 下所有可机械化改写的问题；返回 (变动文件数, unified diff 文本)。"""
    diffs: list[str] = []
    changed = 0
    for rel, path in iter_markdown_files(src_dir):
        orig = path.read_text(encoding="utf-8")
        new = fix_markdown_text(orig, rules=rules)
        if new != orig:
            changed += 1
            diffs.extend(
                difflib.unified_diff(
                    orig.splitlines(keepends=True),
                    new.splitlines(keepends=True),
                    fromfile=f"a/{rel}",
                    tofile=f"b/{rel}",
                )
            )
            if apply:
                path.write_text(new, encoding="utf-8")
    return changed, "".join(diffs)
