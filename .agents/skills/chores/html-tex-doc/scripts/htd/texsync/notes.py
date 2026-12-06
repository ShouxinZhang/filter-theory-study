"""表格表注（\\parbox{...}{注：...}）提取、MD 渲染与最小差异回写。"""
from __future__ import annotations

import re

from .inline import KALMAN_SPEC, SyncSpec, grab_braced, grab_bracketed, md_inline_to_tex, strip_tex_comment, tex_inline_to_md

_TBL_BODY_END_RE = re.compile(r"\\end\{tabular\*?x?\}|\\usebox\s*(?:\{\d+\}|\d+)")
_PARBOX_RE = re.compile(r"\\parbox(?![A-Za-z])")
_LEAD_CMD_RE = re.compile(r"(?:[ \t\r\n]+|\\(?:wuhao|xiaowu|centering|par|noindent|raggedright|footnotesize|scriptsize|small)(?![A-Za-z]))+")
_LEAD_ARG_CMD_RE = re.compile(r"\\(?:hspace|vspace)\*?(?![A-Za-z])")
NOTE_MD_RE = re.compile(r'<p class="note">(.*?)</p>', re.S)


def _mask_comments(tex: str) -> str:
    return "\n".join((c := strip_tex_comment(ln)) + " " * (len(ln) - len(c)) for ln in tex.split("\n"))


def _skip_ws(s: str, pos: int) -> int:
    n = len(s)
    while pos < n and s[pos] in " \t\r\n":
        pos += 1
    return pos


def extract_table_note_span(tex_block: str) -> tuple[int, int, str] | None:
    masked, n = _mask_comments(tex_block), len(tex_block)
    ends = list(_TBL_BODY_END_RE.finditer(masked))
    if not ends or not (pm := _PARBOX_RE.search(masked, ends[-1].end())):
        return None
    k = pm.end()
    while (k := _skip_ws(masked, k)) < n and masked[k] == "[" and (br := grab_bracketed(masked, k)):
        k = br[1]
    if k >= n or masked[k] != "{" or not (w_res := grab_braced(masked, k)):
        return None
    k = _skip_ws(masked, w_res[1])
    if k >= n or masked[k] != "{" or not (c_res := grab_braced(masked, k)):
        return None
    s_idx, e_idx = k + 1, c_res[1] - 1
    while s_idx < e_idx:
        if m := _LEAD_CMD_RE.match(masked, s_idx, e_idx):
            s_idx = m.end(); continue
        if m := _LEAD_ARG_CMD_RE.match(masked, s_idx, e_idx):
            j = _skip_ws(masked, m.end())
            if j < e_idx and masked[j] == "{" and (arg := grab_braced(masked, j)):
                s_idx = min(arg[1], e_idx); continue
        break
    while e_idx > s_idx and masked[e_idx - 1] in " \t\r\n":
        e_idx -= 1
    if not masked[s_idx:e_idx].strip():
        return None
    return s_idx, e_idx, tex_block[s_idx:e_idx]


def render_table_note_md(raw_blk: str, spec: SyncSpec = KALMAN_SPEC) -> str:
    if not (sp := extract_table_note_span(raw_blk)):
        return ""
    note_md = tex_inline_to_md(sp[2], spec).strip()
    return f'<p class="note">{note_md}</p>' if note_md else ""


def patch_table_note(tex_block: str, new_note_md: str, spec: SyncSpec = KALMAN_SPEC) -> str | None:
    if not (sp := extract_table_note_span(tex_block)):
        return None
    return tex_block[: sp[0]] + md_inline_to_tex(new_note_md, spec) + tex_block[sp[1] :]
