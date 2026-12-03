"""定理类环境回写辅助（patch_env_line 最小改标题/label；env_errors 白名单与成对嵌套门禁）。"""
from __future__ import annotations

import re
from ..mdsyntax import BOX_OPEN
from .codec import Unit, parse_tex_units
from .inline import KALMAN_SPEC, SyncSpec, grab_braced, grab_bracketed, md_inline_to_tex, patch_paragraph_minimal


def patch_env_line(ou: Unit, nu: Unit, spec: SyncSpec = KALMAN_SPEC) -> str:
    """定理类环境行最小回写: 同名同编号时仅替换标题 [..] 与 \\label{..}，其余原样；换名或改编号则重新生成。"""
    t, om, nm = ou.tex_text, BOX_OPEN.match(ou.md_text), BOX_OPEN.match(nu.md_text)
    if nu.kind == "env_close":
        return t.replace(rf"\end{{{ou.meta}}}", rf"\end{{{nu.meta}}}", 1)
    if not (om and nm and ou.meta == nu.meta and om.group(3) == nm.group(3) and (bm := re.search(rf"\\begin\{{{re.escape(ou.meta)}\}}", t))):
        return nu.tex_text
    p0 = (nr[1] if om.group(3) and (nr := grab_braced(t, bm.end())) else bm.end())
    p1 = p0 + len(t[p0:]) - len(t[p0:].lstrip())
    br = grab_bracketed(t, p1)
    o_tit, n_tit, rest = (br[0] if br else ""), nm.group(4).strip(), t[br[1] if br else p1 :]
    n_t = (patch_paragraph_minimal(o_tit, n_tit, spec) if o_tit else md_inline_to_tex(n_tit, spec)) if n_tit else ""
    o_lab, n_lab = om.group(2) or "", nm.group(2) or ""
    if o_lab != n_lab:
        rest = rest.replace(rf"\label{{{o_lab}}}", rf"\label{{{n_lab}}}" if n_lab else "", 1) if o_lab else rf"\label{{{n_lab}}}" + rest
    return t[:p1] + (f"[{n_t}]" if n_t else "") + rest


def env_errors(units: list[Unit], spec: SyncSpec, pfx: str = "") -> list[str]:
    """门禁: 环境须在 spec 白名单内（单元往返一致）且成对、正确嵌套。"""
    errs, stack = [], []
    for u in units:
        if u.kind == "env_open":
            stack.append(u)
            errs += [] if (pu := parse_tex_units(u.tex_text, spec)) and pu[0].md_text == u.md_text else [f"{pfx}L{u.line} 非白名单或无法往返的环境 {u.md_text[:30]!r}，需人工处理"]
        elif u.kind == "env_close":
            errs += [f"{pfx}L{u.line} 多余的环境闭合 :::，需人工处理"] if not stack or u.meta == "unknown" else []
            stack = stack[:-1]
    return errs + [f"{pfx}L{u.line} 环境 {u.md_text[:30]!r} 缺少闭合 :::，需人工处理" for u in stack]
