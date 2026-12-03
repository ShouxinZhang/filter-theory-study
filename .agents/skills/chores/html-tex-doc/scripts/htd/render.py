"""把编号、图、目录、交叉引用落到正文 HTML。"""
from __future__ import annotations

import html
from pathlib import Path
import re

from .numbering import REF, _keep_loc, attrs
from .svgtheme import inline_data_svg, inline_svg
from .texfig import compile_tex
from .toc import _build_toc_html


_ZH_ABS_HEAD = re.compile(r'<p\b[^>]*\bclass="h2"[^>]*>\s*摘要\s*</p>')
_ABS_PARA = re.compile(r'(\s*)<p\b(?![^>]*\bclass="h2")([^>]*)>(.*?)</p>', flags=re.S)


def _mark_zh_abstracts(doc: str) -> str:
    """为 <p class="h2">摘要</p> 紧随的连续正文段落注入 abstract-zh 类（不触及英文 Abstract）。"""
    out: list[str] = []
    pos = 0
    for m in _ZH_ABS_HEAD.finditer(doc):
        out.append(doc[pos : m.end()])
        cur = m.end()
        while pm := _ABS_PARA.match(doc, cur):
            ws, attr, inner = pm.group(1), pm.group(2), pm.group(3)
            if 'class="' in attr:
                new_attr = re.sub(r'class="([^"]*)"', r'class="\1 abstract-zh"', attr, count=1)
            else:
                new_attr = f' class="abstract-zh"{attr}'
            out.append(f"{ws}<p{new_attr}>{inner}</p>")
            cur = pm.end()
        pos = cur
    out.append(doc[pos:])
    return "".join(out)


def parse_macros(path: Path) -> dict[str, object]:
    if not path.exists():
        return {}
    text = re.sub(r"(?<!\\)%.*", "", path.read_text(encoding="utf-8"))
    macros: dict[str, object] = {}
    for m in re.finditer(r"\\newcommand\{\\(\w+)\}(?:\[(\d)\])?\{", text):
        depth, i = 1, m.end()
        while depth and i < len(text):
            depth += {"{": 1, "}": -1}.get(text[i], 0)
            i += 1
        body = text[m.end() : i - 1]
        macros[m.group(1)] = [body, int(m.group(2))] if m.group(2) else body
    return macros


def render(
    doc: str,
    labels: dict[str, dict[str, str]],
    src_dir: Path,
    build_dir: Path,
    force: bool,
    errors: list[str],
    lang: str = "zh",
) -> tuple[str, int]:
    is_en = (lang or "").lower().startswith("en")
    n_svg = 0
    titles_by_id = {v["id"]: v["text"] for v in labels.values()}

    def sec_fn(m: re.Match[str]) -> str:
        tag, a, title = m.group(1), attrs(m.group(2)), m.group(3)
        if "unnumbered" in a.get("class", "").split():
            return m.group(0)
        L = labels[a["data-label"]]
        loc = _keep_loc(a)
        return f'<{tag} id="{L["id"]}"{loc}><span class="secnum">{L["num"]}</span>{title}</{tag}>'

    doc = re.sub(r"<(h[23])\b([^>]*)>(.*?)</\1>", sec_fn, doc, flags=re.S)

    toc: list[tuple[int, str, str, str]] = []
    for hm in re.finditer(r'<(h[234])\b([^>]*)>(?:<span class="secnum">(.*?)</span>)?(.*?)</\1>', doc, flags=re.S):
        tag, ha, num, raw_title = hm.group(1), attrs(hm.group(2)), hm.group(3) or "", hm.group(4)
        if "id" not in ha or (not num and "unnumbered" not in ha.get("class", "").split()):
            continue
        clean_title = re.sub(r"</?span\b[^>]*>", "", raw_title)
        lv = {"h2": 1, "h3": 2, "h4": 3}[tag]
        toc.append((lv, ha["id"], num, clean_title))

    def eq_fn(m: re.Match[str]) -> str:
        extra_cls, a, body = m.group(1), attrs(m.group(2)), m.group(3)
        if "data-label" not in a:
            return m.group(0)
        L = labels[a["data-label"]]
        i = body.rfind(r"\]")
        if i == -1:
            errors.append(f"{a['data-label']} 公式块未找到 \\] 结尾")
            return m.group(0)
        body = body[:i] + f"\\tag{{{L['num']}}} " + body[i:]
        loc = _keep_loc(a)
        return f'<div class="eq{extra_cls}" id="{L["id"]}"{loc}>{body}</div>'

    doc = re.sub(r'<div class="eq([^"]*)"([^>]*)>(.*?)</div>', eq_fn, doc, flags=re.S)

    def thm_open_fn(m: re.Match[str]) -> str:
        a = attrs(f"{m.group(1)} {m.group(3)}")
        extra_cls, gap, p_open = m.group(2), m.group(4), m.group(5)
        if "data-label" not in a:
            return m.group(0)
        L = labels[a["data-label"]]
        raw_title = html.unescape(a["data-title"]) if a.get("data-title") else ""
        title = (f" ({raw_title})" if is_en else f"（{raw_title}）") if raw_title else ""
        loc = _keep_loc(a)
        h_loc = ""
        if "data-file" in a and "data-l1" in a:
            h_loc = f' data-file="{html.escape(a["data-file"], quote=True)}" data-l="{html.escape(a["data-l1"], quote=True)}"'
        if p_open:
            sep = "&emsp;" if is_en else "　"
            head = f'<span class="thmhead"{h_loc}>{L["text"]}</span><span class="thmtitle"{h_loc}>{title}</span>{sep}'
            return f'<div class="thm{extra_cls}" id="{L["id"]}"{loc}>{gap}{p_open}{head}'
        lead = f'<p class="thm-lead"{h_loc}><span class="thmhead"{h_loc}>{L["text"]}</span><span class="thmtitle"{h_loc}>{title}</span></p>'
        return f'<div class="thm{extra_cls}" id="{L["id"]}"{loc}>{gap or chr(10)}{lead}{gap}'

    doc = re.sub(r'<div\b([^>]*?)\bclass="thm([^"]*)"([^>]*)>(\s*)(<p\b[^>]*>)?', thm_open_fn, doc, flags=re.S)

    def fig_fn(m: re.Match[str]) -> str:
        nonlocal n_svg
        cls, a, body = m.group(1), attrs(m.group(2)), m.group(3)
        L = labels[a["data-label"]]
        body = re.sub(
            r"<figcaption(\b[^>]*)>",
            lambda fm: f'<figcaption{fm.group(1)}><span class="caplabel">{L["text"]}</span>',
            body,
            count=1,
        )
        if a.get("data-tex"):
            if "<!--TEX-->" not in body:
                errors.append(f"{a['data-label']} 缺少 <!--TEX--> 占位注释")
            svg = compile_tex(a["data-tex"], src_dir, build_dir, force, errors)
            if svg:
                n_svg += 1
                body = body.replace("<!--TEX-->", inline_svg(svg, L["id"], L["text"], titles_by_id))
        elif cls == "fig" and (im := re.search(r'<img\s+src="([^"]+\.svg)"[^>]*>', body)):
            svg_p = (src_dir / im.group(1)).resolve()
            if svg_p.is_file() and svg_p.is_relative_to(src_dir.resolve()):
                raw_svg = svg_p.read_text(encoding="utf-8")
                if 'data-htd-inline="1"' in raw_svg:
                    n_svg += 1
                    body = body[: im.start()] + inline_data_svg(raw_svg, L["id"], L["text"]) + body[im.end() :]
        loc = _keep_loc(a, include_tex=True)
        return f'<figure class="{cls}" id="{L["id"]}"{loc}>{body}</figure>'

    doc = re.sub(r'<figure class="(fig|alg|tbl)"([^>]*)>(.*?)</figure>', fig_fn, doc, flags=re.S)

    if "<!--TOC-->" in doc and toc:
        doc = doc.replace("<!--TOC-->", _build_toc_html(toc, lang=lang))
    else:
        doc = doc.replace("<!--TOC-->", "")

    def ref_fn(m: re.Match[str]) -> str:
        key, mod = m.group(1), m.group(2)
        if key not in labels:
            errors.append(f"HTML 侧未定义引用：{key}")
            return '<span class="xref-missing">??</span>'
        L = labels[key]
        disp = L["text"] if mod is None else (L["num"] if mod == "n" else mod)
        return f'<a class="xref" href="#{L["id"]}">{disp}</a>'

    return _mark_zh_abstracts(REF.sub(ref_fn, doc)), n_svg
