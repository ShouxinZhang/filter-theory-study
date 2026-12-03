"""TeX 前部扫描、摘要切片发现、标题/宏/BibTeX 提取与 main.md 骨架守卫。"""
from __future__ import annotations

from collections.abc import Mapping, Sequence
import difflib
from pathlib import Path
import re
from typing import Any
from .diffpatch import _split_slice, resolve_tex_input
from .floats import cmd_arg
from .inline import SyncSpec, grab_braced, strip_tex_comment, tex_inline_to_md

_SKIP_MACROS = frozenset({"htdtitle", "htdsubtitle", "htdfig", "htdfntext", "lbl", "hlink", "cref"})
_ABS_ENV_RE = re.compile(r"\\begin\{((?:c|e)?abstract)\}")
_ABS_HEAD = {"cabstract": "摘要", "eabstract": "Abstract", "abstract": "摘要"}
_ABS_HEAD_EN = "Abstract"
_TITLE_KEYS = ("ctitle", "ctitlecover")
_LEGACY_SLICE_START = "</header>"


def _udiff(old: str, new: str, lbl: str) -> str:
    """生成 a/lbl -> b/lbl 的 unified diff 文本。"""
    return "".join(difflib.unified_diff(old.splitlines(keepends=True), new.splitlines(keepends=True), fromfile=f"a/{lbl}", tofile=f"b/{lbl}"))


def _env_span(tex: str, env: str) -> tuple[int, int] | None:
    """返回 \\begin{env} 行之后到 \\end{env} 行之前的内部区间；begin/end 须各自独占一行（begin 行可带注释）。"""
    m = re.search(rf"^[ \t]*\\begin\{{{env}\}}[ \t]*(?:%[^\n]*)?\n(.*?)^[ \t]*\\end\{{{env}\}}", tex, re.S | re.M)
    return m.span(1) if m else None


def _strip_all_comments(tex: str) -> str:
    return "\n".join(strip_tex_comment(ln) for ln in tex.splitlines() if not re.match(r"^\s*%", ln))


def _front_files(tex_p: Path, tex_root: Path, *, is_root: bool = True, _seen: frozenset[Path] = frozenset()) -> list[Path]:
    """深度优先收集正文前部（\\mainmatter 之前；无 \\mainmatter 时根文件仅取导言区）经 \\input 递归引入的文件，首项为自身。"""
    txt = _strip_all_comments(tex_p.read_text(encoding="utf-8"))
    txt = txt.split(r"\mainmatter", 1)[0] if r"\mainmatter" in txt else (txt.split(r"\begin{document}", 1)[0] if is_root else txt)
    out, seen = [tex_p], _seen | {tex_p.resolve()}
    for m in re.finditer(r"\\input\{([^}]+)\}", txt):
        if not (rel := m.group(1).strip()).startswith("html/") and (sp := resolve_tex_input(rel, tex_p.parent, tex_root)) and sp.resolve() not in seen:
            sub = _front_files(sp, tex_root, is_root=False, _seen=seen)
            out += sub; seen |= {p.resolve() for p in sub}
    return out


def _collect_preamble(main_tex: Path, tex_root: Path) -> str:
    pre = _strip_all_comments(main_tex.read_text(encoding="utf-8")).split(r"\begin{document}", 1)[0]
    subs = [_strip_all_comments(sp.read_text(encoding="utf-8")) for m in re.finditer(r"\\input\{([^}]+)\}", pre) if not m.group(1).strip().startswith("html/") and (sp := resolve_tex_input(m.group(1).strip(), main_tex.parent, tex_root))]
    return "\n".join([pre, *subs])


def _fallback_title(main_tex: Path) -> str:
    """main.tex 无 \\title 时，在前部文件（含自身导言区与递归 \\input）中找 \\title{} 或 hithesis 的 ctitle={...}。"""
    src = "\n".join(_strip_all_comments(p.read_text(encoding="utf-8")) for p in _front_files(main_tex, main_tex.parent))
    rt = cmd_arg(src, r"\title")
    for key in _TITLE_KEYS:
        if not rt and (km := re.search(rf"\b{key}\s*=\s*(?=\{{)", src)) and (br := grab_braced(src, km.end())):
            rt = br[0]
    rt = re.sub(r"\s*(?:\\protect\s*)?(?:\\\\|\\newline\b)\s*", " ", rt).strip()
    return re.sub(r"(?<=[^\x00-\x7f]) (?=[^\x00-\x7f])", "", rt)


def _extract_titles(main_tex: Path, spec: SyncSpec) -> tuple[str, str]:
    if not main_tex.is_file():
        return "", ""
    src = _strip_all_comments(main_tex.read_text(encoding="utf-8"))
    mt, ms = re.search(r"\\newcommand\{\\htdtitle\}", src), re.search(r"\\newcommand\{\\htdsubtitle\}", src)
    rt = grab_braced(src, mt.end())[0] if mt and grab_braced(src, mt.end()) else cmd_arg(src, r"\title")
    rs = grab_braced(src, ms.end())[0] if ms and grab_braced(src, ms.end()) else cmd_arg(src, r"\author")
    rt = rt or _fallback_title(main_tex)
    rt = bt[0] if (rt.startswith(r"\textbf{") and (bt := grab_braced(rt, 7)) and bt[1] == len(rt)) else rt
    rs = re.sub(r"^\\(?:normalsize|large|small)\s+", "", rs.strip())
    return (tex_inline_to_md(rt, spec) if rt and r"\htdtitle" not in rt else ""), (tex_inline_to_md(rs, spec) if rs and r"\htdsubtitle" not in rs else "")


def _inc_names(pairs: Sequence[Mapping[str, Any]]) -> list[str]:
    return [Path(p["md"]).relative_to("src").as_posix() if Path(p["md"]).parts[:1] == ("src",) else Path(p["md"]).name for p in pairs if not p.get("md_slice") and p.get("md") != "src/main.md"]


def _build_main_md_skeleton(main_tex: Path, pairs: Sequence[Mapping[str, Any]], spec: SyncSpec) -> str:
    h1, sub = _extract_titles(main_tex, spec)
    h1 = h1 or main_tex.parent.name
    plain_t, sub_ln, incs = re.sub(r"\[\^[\w-]+\]", "", h1).strip(), (f'\n<p class="subtitle">{sub}</p>' if sub else ""), _inc_names(pairs)
    num_ln = "\nnumbering: chapter" if (spec.heading_cmds and spec.heading_cmds[0] == "chapter") else ""
    head = f'---\ntitle: {plain_t}\nmacros: macros.tex\nbib: refs.bib\nbib_order: file{num_ln}\n---\n\n<header class="title">\n<h1>{h1}</h1>{sub_ln}\n</header>'
    head += "".join(f"\n\n{p['md_slice'][0]}" for p in pairs if p.get("tex_env") and p.get("md_slice"))
    return f"{head}\n\n<!--TOC-->\n\n" + "\n".join(f"<!--include {inc}-->" for inc in incs) + ("\n" if incs else "")


def _md_frame(md: str, pairs: Sequence[Mapping[str, Any]], md_name: str) -> str | None:
    """md 去掉 frontmatter 与全部切片正文后的框架（空行归一），供摘要切片守卫比对；缺切片边界时返回 None。"""
    for p in pairs:
        if p.get("md_slice") and Path(p["md"]).name == md_name:
            if (pt := _split_slice(md, (str(p["md_slice"][0]), str(p["md_slice"][1])))) is None:
                return None
            md = f"{pt[0]}\n\n{pt[4]}"
    return re.sub(r"\n{2,}", "\n\n", re.sub(r"^---\n.*?\n---", "", md, count=1, flags=re.S)).strip()


def _check_main_md_guard(raw_md: str, sl: tuple[str, str], main_tex: Path, pairs: Sequence[Mapping[str, Any]], spec: SyncSpec, md_name: str) -> list[str]:
    if (parts := _split_slice(raw_md, sl)) is None or not main_tex.is_file():
        return []
    if sl[0] != _LEGACY_SLICE_START:
        cur = _md_frame(raw_md, pairs, md_name)
        return [] if cur is not None and cur == _md_frame(_build_main_md_skeleton(main_tex, pairs, spec), pairs, md_name) else [f"{md_name}:L1 main.md 框架（header/摘要标题/TOC/include 列表）已改动，需人工处理"]
    head, lead, core, trail, tail = parts
    errs, (exp_h1, exp_sub) = [], _extract_titles(main_tex, spec)
    fm_m = re.match(r'^---\n(.*?)\n---\s*<header\s+class="title">\s*<h1>(.*?)</h1>\s*(?:<p\s+class="subtitle">(.*?)</p>\s*)?</header>\s*$', head, re.S)
    if not fm_m or (exp_h1 and fm_m.group(2) != exp_h1) or (exp_sub and (fm_m.group(3) or "") != exp_sub):
        errs.append(f"{md_name}:L1 main.md 头部（frontmatter/header）已改动，需人工处理")
    act_incs, rem_tail = re.findall(r"<!--\s*include\s+([^\s]+?)\s*-->", tail), re.sub(r"<!--TOC-->|<!--\s*include\s+[^\s]+?\s*-->", "", tail).strip()
    if not tail.lstrip().startswith("<!--TOC-->") or act_incs != _inc_names(pairs) or rem_tail:
        errs.append(f"{md_name}:L{raw_md[: len(head) + len(lead) + len(core) + len(trail)].count(chr(10)) + 1} main.md 结构尾部（TOC/include 列表）已改动，需人工处理")
    return errs


def _extract_macros_tex(preamble: str) -> str:
    lines, seen = ["% 共享数学宏：TeX 侧与 MathJax 预渲染共用。", "% 约束：仅 \\newcommand{\\name}[n]{body} 形式。"], set()
    if re.search(r"\\usepackage(?:\[[^\]]*\])?\{[^}]*\bbm\b", preamble):
        lines.append(r"\newcommand{\bm}[1]{\boldsymbol{#1}}"); seen.add("bm")
    for m in re.finditer(r"\\newcommand\*?\{\\(\w+)\}(?:\[(\d)\])?\s*\{", preamble):
        name, nargs = m.group(1), m.group(2)
        if name not in seen and name not in _SKIP_MACROS and (br := grab_braced(preamble, m.end() - 1)):
            body = br[0].strip()
            if not any(bad in body for bad in (r"\ding", r"\hyperlink", r"\hypertarget", r"\par", r"\vspace", "@")):
                lines.append(rf"\newcommand{{\{name}}}" + (f"[{nargs}]" if nargs else "") + f"{{{body}}}"); seen.add(name)
    for m in re.finditer(r"\\DeclareMathOperator(\*?)\{\\(\w+)\}\{([^}]+)\}", preamble):
        if m.group(2) not in seen:
            lines.append(rf"\newcommand{{\{m.group(2)}}}{{\operatorname{m.group(1)}{{{m.group(3).strip()}}}}}"); seen.add(m.group(2))
    return "\n".join(lines) + "\n"


def _collect_bib_content(tex_files: Sequence[Path], tex_root: Path, dst_bib: Path) -> str | None:
    keys = [x.strip() for tf in tex_files if tf.is_file() for m in re.finditer(r"\\bibliography\{([^}]+)\}", _strip_all_comments(tf.read_text(encoding="utf-8"))) for x in m.group(1).split(",") if x.strip()]
    chunks, seen_p = [], set()
    for bk in keys:
        bp = (tex_root / (bk if bk.endswith(".bib") else f"{bk}.bib")).resolve()
        if bp.is_file() and bp != dst_bib.resolve() and bp not in seen_p:
            seen_p.add(bp); chunks.append(bp.read_text(encoding="utf-8").strip())
    return ("\n\n".join(c for c in chunks if c) + "\n") if chunks else None


def _discover_abstract_pairs(main_tex: Path, tex_root: Path, is_en: bool) -> list[dict[str, Any]]:
    """在正文前部递归 \\input 的文件中发现 abstract/cabstract/eabstract 环境，逐个映射为 main.md 中以 h2 标题分隔的切片。"""
    hits: list[tuple[Path, str, str]] = []
    for fp in _front_files(main_tex, tex_root):
        raw = fp.read_text(encoding="utf-8")
        for en in dict.fromkeys(_ABS_ENV_RE.findall(_strip_all_comments(raw))):
            head = f'<p class="h2">{_ABS_HEAD_EN if (is_en and en == "abstract") else _ABS_HEAD[en]}</p>'
            if _env_span(raw, en) and all(h != head for *_, h in hits):
                hits.append((fp, en, head))
    ends = [h for *_, h in hits[1:]] + ["<!--TOC-->"]
    return [{"tex": fp.resolve().relative_to(tex_root).as_posix(), "tex_env": en, "md": "src/main.md", "md_slice": [head, end], **({"guard_main_tex": "main.tex"} if k == 0 else {})} for k, ((fp, en, head), end) in enumerate(zip(hits, ends))]
