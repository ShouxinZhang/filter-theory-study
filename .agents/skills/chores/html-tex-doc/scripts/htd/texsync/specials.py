"""hithesis 文末专用无编号大标题的双向映射。"""
from __future__ import annotations

import re

_HIT_H2 = {
    r"\begin{conclusions}": ("sec-conclusions", "结论"),
    r"\begin{publication}": ("sec-publication", "攻读硕士学位期间发表的论文及其他成果"),
    r"\begin{acknowledgements}": ("sec-acknowledgements", "致谢"),
}
_HIT_H2_REV = {f'<h2 class="unnumbered" id="{i}">{t}</h2>': k for k, (i, t) in _HIT_H2.items()}
_HIT_H2_RE = re.compile(r'^<h2 class="unnumbered" id="[^"]+"(?: data-tex="([^"]+)")?>([^<]+)</h2>$')


def hit_heading_to_md(s: str) -> str | None:
    if s in _HIT_H2:
        hid, tit = _HIT_H2[s]
        return f'<h2 class="unnumbered" id="{hid}">{tit}</h2>'
    if (m := re.match(r"^\\hit@appendix@chapter\*\{([^}]+)\}", s)):
        return f'<h2 class="unnumbered" id="sec-hit-app" data-tex="{s}">{m.group(1)}</h2>'
    return None


def md_hit_heading_to_tex(st: str) -> str | None:
    if st in _HIT_H2_REV:
        return _HIT_H2_REV[st]
    if (m := _HIT_H2_RE.match(st)) and m.group(1):
        return m.group(1)
    return None
