"""浮动体编解码（table / figure / algorithm）、子文件表格与最小差异回写。"""
from __future__ import annotations

from collections.abc import Mapping
from contextlib import contextmanager
from contextvars import ContextVar
import difflib
from pathlib import Path
import re
from typing import Any
from .inline import KALMAN_SPEC, SyncSpec, grab_braced, grab_bracketed, md_inline_to_tex, strip_tex_comment, tex_inline_to_md
from .notes import NOTE_MD_RE, _mask_comments, patch_table_note, render_table_note_md

_UNSET: Any = object()
TEX_ROOT: ContextVar[Path | None] = ContextVar("htd_tex_root", default=None)
_SUB_OVERRIDES: ContextVar[Mapping[Path, str] | None] = ContextVar("htd_sub_overrides", default=None)
_SKIP_SUB_LABELS: ContextVar[frozenset[str]] = ContextVar("htd_skip_sub_labels", default=frozenset())
_EMPTY_TBL_RE = re.compile(r'<figure class="tbl" data-label="([^"]*)">\n<figcaption>(?:(?!</figcaption>).)*?</figcaption>\n<table>\n<thead></thead>\n<tbody>\n\n</tbody>\n</table>(?:\n<p class="note">.*?</p>)?\n</figure>', re.S)
_TBL_STRUCT_RE = re.compile(r"\\(?:multicolumn|multirow|cline|cmidrule|midrule|toprule|bottomrule|hline|begin\{tabular)")
_TABLE_RULES_RE = re.compile(r"\\toprule(?:\[[^\]]*\])?(.*?)\\midrule(?:\[[^\]]*\])?(.*?)\\bottomrule(?:\[[^\]]*\])?", re.S)
_MD_FIG_INLINE_RE = re.compile(r"^!\[(.*)\]\(([^()\s]+)\)\s*(?:\{#([^}]+)\})?\s*$")

@contextmanager
def tex_root_ctx(root: Path | None = _UNSET, *, overrides: Mapping[Path, str] | None = _UNSET, md_hint: str | None = None):
    t1 = TEX_ROOT.set(Path(root).resolve() if root is not None else None) if root is not _UNSET else None
    t2 = _SUB_OVERRIDES.set(overrides) if overrides is not _UNSET else None
    t3 = _SKIP_SUB_LABELS.set(frozenset(_EMPTY_TBL_RE.findall(md_hint))) if md_hint is not None else None
    try:
        yield
    finally:
        if t3 is not None: _SKIP_SUB_LABELS.reset(t3)
        if t2 is not None: _SUB_OVERRIDES.reset(t2)
        if t1 is not None: TEX_ROOT.reset(t1)

def _sub_table_path(no_cmt: str) -> Path | None:
    root = TEX_ROOT.get()
    if root is None or r"\toprule" in no_cmt or cmd_arg(no_cmt, r"\label") in _SKIP_SUB_LABELS.get():
        return None
    hits = [res[0].strip() for m in re.finditer(r"\\input\s*\{", no_cmt) if (res := grab_braced(no_cmt, m.end() - 1))]
    if len(hits) != 1:
        return None
    cand = (root / (hits[0] if hits[0].endswith(".tex") else f"{hits[0]}.tex")).resolve()
    return cand if cand.is_file() else None

def _read_sub_tex(path: Path) -> str:
    ov = _SUB_OVERRIDES.get()
    return ov[path] if (ov is not None and path in ov) else path.read_text(encoding="utf-8")

def _cmd_arg_span(tex: str, cmd: str) -> tuple[int, int] | None:
    masked, pos = _mask_comments(tex), 0
    while (idx := masked.find(cmd, pos)) != -1:
        end = idx + len(cmd)
        if end < len(masked) and masked[end].isalpha():
            pos = end; continue
        k = end + len(masked[end:]) - len(masked[end:].lstrip(" \t"))
        if k < len(masked) and masked[k] == "[" and (br := grab_bracketed(masked, k)):
            k = br[1] + len(masked[br[1]:]) - len(masked[br[1]:].lstrip(" \t"))
        if k < len(masked) and masked[k] == "{" and (res := grab_braced(masked, k)):
            return k + 1, res[1] - 1
        pos = end
    return None

def cmd_arg(text: str, cmd: str) -> str:
    return text[sp[0] : sp[1]] if (sp := _cmd_arg_span(text, cmd)) else ""

def _tag_inner(tag: str, s: str) -> str:
    return m.group(1) if (m := re.search(rf"<{tag}[^>]*>(.*?)</{tag}>", s, re.S)) else ""

def _no_comments(tex_block: str) -> str:
    return "\n".join(strip_tex_comment(ln) for ln in tex_block.split("\n") if not re.match(r"^\s*%", ln))

def _scan_tex_table_spans(masked: str, s0: int, e0: int, *, by_row: bool) -> list[tuple[int, int]]:
    items, start, i, depth, env_d, in_math = [], s0, s0, 0, 0, False
    while i < e0:
        if not in_math and masked.startswith(r"\begin{tabular", i):
            env_d += 1; i += 14
        elif not in_math and masked.startswith(r"\end{tabular}", i):
            env_d = max(0, env_d - 1); i += 13
        elif not by_row and masked.startswith(r"\texttt{", i) and not in_math and (cr := grab_braced(masked, i + 7)):
            i = cr[1]
        elif by_row and masked.startswith("\\\\", i) and not in_math and depth == 0 and env_d == 0:
            if masked[start:i].strip():
                items.append((start, i))
            i += 2
            i = br[1] if (i < e0 and masked[i] == "[" and (br := grab_bracketed(masked, i))) else i
            start = i
        elif not by_row and not in_math and depth == 0 and env_d == 0 and masked[i] == "&":
            items.append((start, i)); start = i = i + 1
        elif masked[i] == "\\" and i + 1 < e0:
            i += 2
        else:
            in_math = (not in_math) if masked[i] == "$" else in_math
            depth = max(0, depth + (1 if masked[i] == "{" else -1)) if (not in_math and masked[i] in "{}") else depth
            i += 1
    return ([*items, (start, e0)] if masked[start:e0].strip() else items) if by_row else [*items, (start, e0)]

def _scan_tex_table(s: str, *, by_row: bool) -> list[str]:
    return [s[a:b].strip() for a, b in _scan_tex_table_spans(s, 0, len(s), by_row=by_row)]

def tex_table_parts(tex_block: str) -> tuple[list[list[str]], list[list[str]], str]:
    no_cmt = _no_comments(tex_block)
    if m := _TABLE_RULES_RE.search(no_cmt):
        rows = lambda seg: [_scan_tex_table(r, by_row=False) for r in _scan_tex_table(seg, by_row=True)]
        return rows(m.group(1)), rows(m.group(2)), no_cmt
    if sp := _sub_table_path(no_cmt):
        hr, br, _ = tex_table_parts(_read_sub_tex(sp))
        return hr, br, no_cmt
    return [], [], no_cmt

def tex_htdtable_to_md(raw_blk: str, spec: SyncSpec) -> str:
    hr, br, _ = tex_table_parts(raw_blk)
    h_md = [tex_inline_to_md(c, spec) for c in (hr[0] if hr else [])]
    return "\n".join(["| " + " | ".join(h_md) + " |", "| " + " | ".join("---" for _ in h_md) + " |", *("| " + " | ".join(tex_inline_to_md(c, spec) for c in r) + " |" for r in br)])

def _cell_html(c: str, tag: str, spec: SyncSpec) -> str:
    s, extra = re.sub(r"^\s*\\midrule(?:\[[^\]]*\])?\s*", "", c.strip()), ""
    if (mc := re.fullmatch(r"\\multicolumn\{(\d+)\}\{[^}]*\}\{(.*)\}", s, re.S)):
        extra, s = f' colspan="{mc.group(1)}"', mc.group(2)
    if (m := re.fullmatch(r"\\begin\{tabular\}(?:\[[^\]]*\])?\{[^{}]*(?:\{[^{}]*\}[^{}]*)*\}(.*?)\\end\{tabular\}", s, re.S)):
        inner = "<br>".join(tex_inline_to_md(p.strip(), spec) for p in re.split(r"\\\\(?:\[[^\]]*\])?", m.group(1)))
    else:
        inner = tex_inline_to_md(s, spec)
    return f"<{tag}{extra}>{inner}</{tag}>"

def tex_table_to_md(raw_blk: str, spec: SyncSpec) -> tuple[str, str]:
    hr, br, no_cmt = tex_table_parts(raw_blk)
    cap_md, lab = tex_inline_to_md(cmd_arg(no_cmt, r"\caption"), spec), cmd_arg(no_cmt, r"\label")
    thead = "".join("<tr>" + "".join(_cell_html(c, "th", spec) for c in r) + "</tr>" for r in hr)
    tbody = "\n".join("<tr>" + "".join(_cell_html(c, "td", spec) for c in r) + "</tr>" for r in br)
    note_s = f"\n{nt}" if (nt := render_table_note_md(raw_blk, spec)) else ""
    return f'<figure class="tbl" data-label="{lab}">\n<figcaption>{cap_md}</figcaption>\n<table>\n<thead>{thead}</thead>\n<tbody>\n{tbody}\n</tbody>\n</table>{note_s}\n</figure>', lab

def tex_figure_to_md(raw_blk: str, spec: SyncSpec) -> tuple[str, str]:
    no_cmt = _no_comments(raw_blk)
    imgs = [f'<img src="figs/{Path(res[0].strip()).stem}.svg" alt="">' for m in re.finditer(r"\\includegraphics\s*(?:\[[^\]]*\])?\s*\{", no_cmt) if (res := grab_braced(no_cmt, m.end() - 1))]
    cap_md, lab = tex_inline_to_md(cmd_arg(no_cmt, r"\caption"), spec).replace("\n\n", "\n"), cmd_arg(no_cmt, r"\label")
    d_lab = f' data-label="{lab}"' if lab else ""
    return "\n".join([f'<figure class="fig"{d_lab}>', *imgs, f"<figcaption>{cap_md}</figcaption>", "</figure>"]), lab


def alg_name_from_label(lab: str, idx: int = 1) -> str:
    return re.sub(r"[^\w.-]", "-", (lab.split(":")[-1].strip() if lab else "")).strip("-") or f"alg-{idx}"


def tex_algorithm_to_md(raw_blk: str, spec: SyncSpec, idx: int = 1) -> tuple[str, str]:
    no_cmt = _no_comments(raw_blk)
    cap_md, lab = tex_inline_to_md(cmd_arg(no_cmt, r"\caption"), spec).replace("\n\n", "\n"), cmd_arg(no_cmt, r"\label")
    name, d_lab = alg_name_from_label(lab, idx), (f' data-label="{lab}"' if lab else "")
    return f'<figure class="alg"{d_lab} data-tex="algs/{name}.tex">\n<figcaption>{cap_md}</figcaption>\n<!--TEX-->\n</figure>', lab


def _strip_cmd_calls(line: str, cmds: tuple[str, ...]) -> str:
    out, i, n = [], 0, len(line)
    while i < n:
        if hit := next((c for c in cmds if line.startswith(c, i) and (i + len(c) == n or not line[i + len(c)].isalpha())), None):
            k = i + len(hit) + len(line[i + len(hit):]) - len(line[i + len(hit):].lstrip(" \t"))
            if k < n and line[k] == "[" and (br := grab_bracketed(line, k)):
                k = br[1] + len(line[br[1]:]) - len(line[br[1]:].lstrip(" \t"))
            if k < n and line[k] == "{" and (cr := grab_braced(line, k)):
                i = cr[1]; continue
        out.append(line[i]); i += 1
    return "".join(out)


def _alg_refs_to_cref(text: str, spec: SyncSpec) -> str:
    for pf, op, sf in spec.ref_templates:
        text = re.sub(re.escape(op) + r"([\w:.-]+)\}" + re.escape(sf), lambda m, p=pf: rf"\cref{{{m.group(1)}}}" if (m.group(1).startswith(p) or f":{p}" in m.group(1)) else m.group(0), text)
    return re.sub(r"\\(?:eq)?ref\{([\w:.-]+)\}", r"\\cref{\1}", text)


def extract_alg_standalone(raw_alg_block: str, spec: SyncSpec = KALMAN_SPEC, idx: int = 1) -> tuple[str, str]:
    lab = cmd_arg(_no_comments(raw_alg_block), r"\label")
    rel = f"algs/{alg_name_from_label(lab, idx)}.tex"
    body_lines: list[str] = []
    for ln in raw_alg_block.split("\n"):
        if re.match(r"^\s*%", ln):
            continue
        cleaned = re.sub(r"^(\s*\\begin\{algorithm\})(?:\[[^\]]*\])?", r"\1[H]", strip_tex_comment(ln))
        stripped = _strip_cmd_calls(cleaned, (r"\caption", r"\label"))
        if stripped == cleaned or stripped.strip():
            body_lines.append(_alg_refs_to_cref(stripped, spec))
    body = "\n".join(body_lines).strip()
    inc = r"\input{algcommon}" if r"\begin{algorithmic}" in body else r"\input{alg2e}"
    doc = "\n".join([r"\documentclass[varwidth=15cm,border=1pt]{standalone}", r"\input{common}", r"\usepackage{bm,mathrsfs}", inc, r"\begin{document}", body, r"\end{document}", ""])
    return rel, doc


def md_figure_block_to_unit_fields(blk: str, spec: SyncSpec) -> tuple[str, str, str]:
    cls = m.group(1) if (m := re.match(r'^<figure\s+class="(tbl|fig|alg)"', blk)) else "tbl"
    lab = m.group(1) if (m := re.search(r'data-label="([^"]*)"', blk)) else ""
    if cls in ("fig", "alg"):
        return ("figure" if cls == "fig" else "algorithm"), "", lab
    cap = md_inline_to_tex(_tag_inner("figcaption", blk), spec)
    ths = [md_inline_to_tex(c, spec) for c in re.findall(r"<th[^>]*>(.*?)</th>", _tag_inner("thead", blk), re.S)]
    trs = [" & ".join(md_inline_to_tex(c, spec) for c in re.findall(r"<td[^>]*>(.*?)</td>", tr, re.S)) + r" \\" for tr in re.findall(r"<tr[^>]*>(.*?)</tr>", _tag_inner("tbody", blk), re.S)]
    cspec = "cXX" if len(ths) == 3 else ("l" * max(0, len(ths) - 1) + "X")
    return "html_table", "\n".join([r"\begin{table}[htbp]", r"\centering", rf"\caption{{{cap}}}\label{{{lab}}}", rf"\begin{{tabularx}}{{\textwidth}}{{{cspec}}}", r"\toprule", " & ".join(ths) + r" \\", r"\midrule", *trs, r"\bottomrule", r"\end{tabularx}", r"\end{table}"]), lab


def tex_code_block_to_md(bname: str, head_rest: str, body_lines: list[str]) -> tuple[str, str]:
    rest = head_rest.strip()
    br = grab_bracketed(rest, 0) if rest.startswith("[") else None
    lang = br[0].strip() if br else ""
    if bname == "lstlisting":
        lang = lm.group(1).strip().lower() if (lm := re.search(r"\blanguage\s*=\s*([^,\]]+)", lang)) else ""
    return f"```{lang}\n" + "\n".join(body_lines) + "\n```", lang


def grab_seq(text: str, count: int) -> list[str]:
    pos, out = text.find("{"), []
    for _ in range(count):
        if pos == -1 or not (res := grab_braced(text, pos)):
            return [""] * count
        out.append(res[0]); pos = text.find("{", res[1])
    return out


def md_code_block_to_tex(lines: list[str], i: int, fence: str, lang: str) -> tuple[str, str, int]:
    j, end_re = i + 1, re.compile(rf"^{re.escape(fence[0])}{{{len(fence)},}}[ \t]*$")
    while j < len(lines) and not end_re.match(lines[j].strip()):
        j += 1
    end_i = min(j, len(lines) - 1)
    opt = f"[{lang}]" if lang else ""
    return "\n".join(lines[i : end_i + 1]), f"\\begin{{htdcode}}{opt}\n" + "\n".join(lines[i + 1 : end_i]) + "\n\\end{htdcode}", end_i + 1


def patch_caption(tex_block: str, new_cap_md: str, spec: SyncSpec = KALMAN_SPEC) -> str | None:
    return (tex_block[: sp[0]] + md_inline_to_tex(new_cap_md, spec) + tex_block[sp[1] :]) if (sp := _cmd_arg_span(tex_block, r"\caption")) else None


def _patch_htdfig_caption(tex_block: str, new_cap_md: str, spec: SyncSpec) -> str | None:
    masked, pos, span = _mask_comments(tex_block), tex_block.find("{"), None
    for _ in range(3):
        if pos == -1 or not (res := grab_braced(masked, pos)):
            return None
        span, pos = (pos + 1, res[1] - 1), masked.find("{", res[1])
    return tex_block[: span[0]] + md_inline_to_tex(new_cap_md, spec) + tex_block[span[1] :] if span else None


def patch_table_cells(tex_block: str, old_hr: list[list[str]], new_hr: list[list[str]], old_br: list[list[str]], new_br: list[list[str]], spec: SyncSpec = KALMAN_SPEC) -> str | None:
    masked = _mask_comments(tex_block)
    if not (m := _TABLE_RULES_RE.search(masked)): return None
    c_sp = lambda sp: [_scan_tex_table_spans(masked, a, b, by_row=False) for a, b in _scan_tex_table_spans(masked, *sp, by_row=True)]
    h_sp, b_sp = c_sp(m.span(1)), c_sp(m.span(2))
    if not (len(h_sp) == len(old_hr) == len(new_hr) and len(b_sp) == len(old_br) == len(new_br)): return None
    edits: list[tuple[int, int, str]] = []
    for sp_rows, o_rows, n_rows in ((h_sp, old_hr, new_hr), (b_sp, old_br, new_br)):
        for sp_r, o_r, n_r in zip(sp_rows, o_rows, n_rows):
            if not (len(sp_r) == len(o_r) == len(n_r)): return None
            for (cs, ce), o_md, n_md in zip(sp_r, o_r, n_r):
                if o_md == n_md: continue
                seg = masked[cs:ce]
                if _TBL_STRUCT_RE.search(seg) or _TBL_STRUCT_RE.search(n_md): return None
                nt = md_inline_to_tex(n_md, spec)
                edits.append((cs + len(seg) - len(seg.lstrip()), ce - (len(seg) - len(seg.rstrip())), nt) if seg.strip() else (cs, ce, f" {nt} " if nt else seg))
    out = tex_block
    for s, e, rep in sorted(edits, reverse=True):
        out = out[:s] + rep + out[e:]
    return out


def _parse_html_rows(sec: str, tag: str) -> list[list[str]] | None:
    if re.sub(r"<tr[^>]*>.*?</tr>", "", sec, flags=re.S).strip(): return None
    trs = re.findall(r"<tr[^>]*>(.*?)</tr>", sec, re.S)
    if any(re.sub(rf"<{tag}[^>]*>.*?</{tag}>", "", tr, flags=re.S).strip() for tr in trs): return None
    return [re.findall(rf"<{tag}[^>]*>(.*?)</{tag}>", tr, re.S) for tr in trs]


def patch_float_unit(ou: Any, nu: Any, spec: SyncSpec = KALMAN_SPEC, sub_patches: dict[Path, str] | None = None) -> str | None:
    if ou.kind != nu.kind or ou.kind not in ("figure", "html_table"): return None
    if ou.kind == "figure":
        if ou.tex_text.lstrip().startswith(r"\htdfig"):
            mo, mn = _MD_FIG_INLINE_RE.match(ou.md_text), _MD_FIG_INLINE_RE.match(nu.md_text)
            return _patch_htdfig_caption(ou.tex_text, mn.group(1), spec) if (mo and mn and mo.group(2) == mn.group(2) and mo.group(3) == mn.group(3)) else None
        strip_cap = lambda s: re.sub(r"<figcaption>.*?</figcaption>", "<figcaption></figcaption>", s, count=1, flags=re.S)
        return patch_caption(ou.tex_text, _tag_inner("figcaption", nu.md_text), spec) if ("<figcaption>" in ou.md_text and "<figcaption>" in nu.md_text and strip_cap(ou.md_text) == strip_cap(nu.md_text)) else None
    skel = lambda s: re.sub(r"<(figcaption|thead|tbody)[^>]*>.*?</\1>", r"<\1></\1>", NOTE_MD_RE.sub('<p class="note"></p>', s), flags=re.S)
    if skel(ou.md_text) != skel(nu.md_text): return None
    o_hr, n_hr = _parse_html_rows(_tag_inner("thead", ou.md_text), "th"), _parse_html_rows(_tag_inner("thead", nu.md_text), "th")
    o_br, n_br = _parse_html_rows(_tag_inner("tbody", ou.md_text), "td"), _parse_html_rows(_tag_inner("tbody", nu.md_text), "td")
    if None in (o_hr, n_hr, o_br, n_br) or len(o_hr) != len(n_hr) or len(o_br) != len(n_br): return None
    res, o_cap, n_cap = ou.tex_text, _tag_inner("figcaption", ou.md_text), _tag_inner("figcaption", nu.md_text)
    if o_cap != n_cap and (res := patch_caption(res, n_cap, spec)) is None: return None
    o_nt, n_nt = (m.group(1) if (m := NOTE_MD_RE.search(ou.md_text)) else ""), (m.group(1) if (m := NOTE_MD_RE.search(nu.md_text)) else "")
    if o_nt != n_nt and (res := patch_table_note(res, n_nt, spec)) is None: return None
    if o_hr != n_hr or o_br != n_br:
        if _TABLE_RULES_RE.search(_no_comments(res)): return patch_table_cells(res, o_hr, n_hr, o_br, n_br, spec)
        if sub_patches is not None and (sp := _sub_table_path(_no_comments(res))) and (sub_new := patch_table_cells(sub_patches.get(sp) or _read_sub_tex(sp), o_hr, n_hr, o_br, n_br, spec)) is not None:
            sub_patches[sp] = sub_new
        else:
            return None
    return res


def sub_table_diffs(sub_patches: Mapping[Path, str], tex_root: Path) -> list[tuple[Path, str, str]]:
    out = []
    for sp, new_t in sub_patches.items():
        old_t, rel = sp.read_text(encoding="utf-8"), sp.resolve().relative_to(tex_root.resolve()).as_posix() if sp.resolve().is_relative_to(tex_root.resolve()) else sp.name
        out.append((sp, new_t, "" if old_t == new_t else "".join(difflib.unified_diff(old_t.splitlines(keepends=True), new_t.splitlines(keepends=True), fromfile=f"a/{rel}", tofile=f"b/{rel}"))))
    return out
