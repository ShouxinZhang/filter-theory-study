"""受控 Markdown 的扩展块：管道表格编译与脚注收集渲染。"""
from __future__ import annotations

import html
import re
from typing import TYPE_CHECKING

from .mdsyntax import MATH, PIPE_ROW, PIPE_SEP

if TYPE_CHECKING:
    from .mdinline import MarkdownInline

_CODE_RE = re.compile(r"`[^`\n]+`")
_XREF_RE = re.compile(r"\{@[^}\n]+\}")
_FN_PLACEHOLDER = re.compile(r"<!--\s*FOOTNOTES\s*-->")
_NESTED_ITEM_RE = re.compile(r"^([ \t]*)((?:\d+\.|-)\s+|（\d+）\s*)(.*)$")
_FENCE_RE = re.compile(r"^\s*\$\$(?:\s*\{#[^}]+\})?\s*$")


def is_pipe_table_start(lines: list[str], idx: int) -> bool:
    """判断 lines[idx] 是否为标准 Markdown 管道表首行（下一行为分隔行）。"""
    return idx + 1 < len(lines) and bool(PIPE_ROW.match(lines[idx]) and PIPE_SEP.match(lines[idx + 1]))


def split_pipe_cells(line: str) -> list[str]:
    """在保护行内公式、行内代码、交叉引用与转义竖线后切分管道表单元格。"""
    stash: list[str] = []

    def _keep(m: re.Match[str]) -> str:
        stash.append(m.group(0))
        return f"\x00C{len(stash) - 1}\x00"

    protected = MATH.sub(_keep, line)
    protected = _CODE_RE.sub(_keep, protected)
    protected = _XREF_RE.sub(_keep, protected)
    protected = protected.replace(r"\|", "\x00PIPE\x00").strip()
    if protected.startswith("|"):
        protected = protected[1:]
    if protected.endswith("|"):
        protected = protected[:-1]
    cells: list[str] = []
    for raw in protected.split("|"):
        restored = re.sub(r"\x00C(\d+)\x00", lambda m: stash[int(m.group(1))], raw)
        cells.append(restored.replace("\x00PIPE\x00", "|").strip())
    return cells


def _parse_aligns(sep_line: str) -> list[str]:
    aligns: list[str] = []
    for col in split_pipe_cells(sep_line):
        c = col.strip()
        if c.startswith(":") and c.endswith(":"):
            aligns.append("center")
        elif c.endswith(":"):
            aligns.append("right")
        elif c.startswith(":"):
            aligns.append("left")
        else:
            aligns.append("")
    return aligns


def render_pipe_table(conv: MarkdownInline, pairs: list[tuple[int, str]], fname: str) -> str:
    """将 [(line_no, raw_line), ...] 管道表块编译为带源码锚点的 HTML <table>。"""
    ef = html.escape(fname, quote=True)
    l1, l2 = pairs[0][0], pairs[-1][0]
    head_ln, head_raw = pairs[0]
    aligns = _parse_aligns(pairs[1][1])

    def _cell_attr(idx: int) -> str:
        al = aligns[idx] if idx < len(aligns) else ""
        return f' style="text-align:{al}"' if al else ""

    ths = "".join(
        f"<th{_cell_attr(idx)}>{conv.inline(c)}</th>"
        for idx, c in enumerate(split_pipe_cells(head_raw))
    )
    thead = f'<thead><tr data-file="{ef}" data-l="{head_ln}">{ths}</tr></thead>'
    body_rows: list[str] = []
    for rln, rraw in pairs[2:]:
        tds = "".join(
            f"<td{_cell_attr(idx)}>{conv.inline(c)}</td>"
            for idx, c in enumerate(split_pipe_cells(rraw))
        )
        body_rows.append(f'<tr data-file="{ef}" data-l="{rln}">{tds}</tr>')
    tbody = f"<tbody>{''.join(body_rows)}</tbody>"
    return f'<div class="tbl-wrap"><table data-file="{ef}" data-l1="{l1}" data-l2="{l2}">{thead}{tbody}</table></div>'


def render_list_block(conv: MarkdownInline, pairs: list[tuple[int, str]], fname: str) -> str:
    """将带缩进嵌套的 Markdown 列表块递归编译为带源码锚点的 <ul>/<ol>。"""
    ef = html.escape(fname, quote=True)
    m0 = _NESTED_ITEM_RE.match(pairs[0][1])
    base = len(m0.group(1).expandtabs(4)) if m0 else 0
    tag = "ul" if (m0 and m0.group(2).strip() == "-") else "ol"
    l1, l2 = pairs[0][0], pairs[-1][0]
    items: list[tuple[int, int, list[tuple[str, list[tuple[int, str]]]]]] = []
    i, n = 0, len(pairs)
    while i < n:
        ln, raw = pairs[i]
        m = _NESTED_ITEM_RE.match(raw)
        if not m:
            i += 1
            continue
        first_body = m.group(3)
        segs: list[tuple[str, list[tuple[int, str]]]] = [("text", [(ln, first_body)])]
        end_ln = ln
        i += 1
        in_eq = bool(_FENCE_RE.match(first_body))
        while i < n:
            cln, craw = pairs[i]
            if _FENCE_RE.match(craw):
                in_eq = not in_eq
                if segs[-1][0] != "text":
                    segs.append(("text", []))
                segs[-1][1].append((cln, craw.strip()))
                end_ln = cln
                i += 1
                continue
            if not in_eq and (cm := _NESTED_ITEM_RE.match(craw)):
                cind = len(cm.group(1).expandtabs(4))
                if cind <= base:
                    break
                sub: list[tuple[int, str]] = []
                sub_eq = False
                while i < n:
                    sln, sraw = pairs[i]
                    if _FENCE_RE.match(sraw):
                        sub_eq = not sub_eq
                    elif not sub_eq:
                        sm = _NESTED_ITEM_RE.match(sraw)
                        if sm:
                            if len(sm.group(1).expandtabs(4)) <= base:
                                break
                            if _FENCE_RE.match(sm.group(3)):
                                sub_eq = True
                        elif sraw.strip():
                            sind = len(sraw[: len(sraw) - len(sraw.lstrip(" \t"))].expandtabs(4))
                            if sind <= base:
                                break
                    sub.append((sln, sraw))
                    end_ln = sln
                    i += 1
                segs.append(("list", sub))
                continue
            if segs[-1][0] != "text":
                segs.append(("text", []))
            segs[-1][1].append((cln, craw.strip()))
            end_ln = cln
            i += 1
        items.append((ln, end_ln, segs))
    li_parts: list[str] = []
    for il1, il2, segs in items:
        inner = "".join(
            conv._render_item(chunk, fname) if kind == "text" else render_list_block(conv, chunk, fname)
            for kind, chunk in segs
        )
        li_parts.append(f'<li data-file="{ef}" data-l1="{il1}" data-l2="{il2}">{inner}</li>')
    return f'<{tag} data-file="{ef}" data-l1="{l1}" data-l2="{l2}">{"".join(li_parts)}</{tag}>'


def footnotes_html(footnotes: dict[str, str | tuple[str, str, int, int]]) -> str:
    """将收集到的脚注字典渲染为文末 <section class="footnotes">。"""
    if not footnotes:
        return ""
    items: list[str] = []
    for fid, val in footnotes.items():
        efid = html.escape(fid, quote=True)
        if isinstance(val, tuple):
            body, fname, l1, l2 = val
            loc = f' data-file="{html.escape(fname, quote=True)}" data-l1="{l1}" data-l2="{l2}"'
        else:
            body, loc = val, ""
        items.append(
            f'<li id="fn-{efid}"{loc}>{body} '
            f'<a class="fn-back" href="#fnref-{efid}" aria-label="返回正文">↩</a></li>'
        )
    return f'<section class="footnotes"><ol class="fn-list">{"".join(items)}</ol></section>'


def apply_footnotes(conv: MarkdownInline, doc: str) -> str:
    """校验全部行内脚注引用是否已定义，并展开或追加脚注区块。"""
    seen_missing: set[str] = set()
    for fid in conv.fn_refs:
        if fid not in conv.footnotes and fid not in seen_missing:
            seen_missing.add(fid)
            conv.errors.append(f"未定义脚注：[^{fid}]")
    fn_sec = footnotes_html(conv.footnotes)
    if _FN_PLACEHOLDER.search(doc):
        return _FN_PLACEHOLDER.sub(lambda _: fn_sec, doc)
    if fn_sec:
        return f"{doc}\n{fn_sec}" if doc else fn_sec
    return doc
