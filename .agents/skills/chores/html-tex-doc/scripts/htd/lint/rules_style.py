"""版式与写作规范 lint 规则（默认 warning，可 --strict 升级为 error）。"""
from __future__ import annotations

import re
from pathlib import Path

from .registry import Issue, register_rule

_CODE_FENCE = re.compile(r"^\s*```")
_FENCE_MATH = re.compile(r"^\s*\$\$(?:\s*\{#[^}]+\})?\s*$")
_CONT_HEAD = re.compile(r"^(?:其中|这里|式中|即|从而|这里，|其中，|式中，|由此|进而|故|因此|记)")
_SENT_END = re.compile(r"[。！？.!?：:；;]$")
_QUAD = re.compile(r"\\q?quad\b")
_UNICODE_MATH = re.compile(r"[α-ωΑ-Ω₀-₉⁰-⁹²³±×÷≤≥≠≈∞∇∂∑∫∈∉⊂⊆∪∩→←⇒⇔]")
_CAPTION_LINE = re.compile(r"<figcaption\b|!\[[^\]]*\]\(")
_DUP_PREFIX = re.compile(
    r"(?:定理|命题|引理|推论|定义|算法|图|表|式)[ \t]*\{@(?:thm|prop|lem|cor|def|alg|fig|tab|eq):[^}|]+\}"
)
_INLINE_ROMAN = re.compile(r"（[ivxIVX]{1,4}）")
_TRANSPOSE_TOP = re.compile(r"\^(?:\{\\top\}|\\top\b)")
_ZH_EPONYMS = re.compile(
    r"(?:Kalman|卡尔曼|Bayes|贝叶斯|Gauss|高斯|Markov|马尔可夫|Brenier|Sinkhorn|Kantorovich|Monge|Wasserstein|Hilbert|希尔伯特|Banach|巴拿赫|Laplace|拉普拉斯|Jacobian|雅可比|Hessian|黑塞|Frobenius|弗罗贝尼乌斯|Euclidean|欧几里得|欧氏|Lipschitz|利普希茨|Lebesgue|勒贝格|Radon|Nikodym|Lyapunov|李雅普诺夫|Monte\s*Carlo|蒙特卡洛|Kullback|Leibler|Euler|欧拉|Riccati|黎卡提|Cholesky|乔列斯基)"
)
_SKIP_EPONYM_FILES = {"99_审核与校勘附录.md", "main.md"}


def _in_code_mask(lines: list[str]) -> list[bool]:
    mask: list[bool] = []
    in_code = False
    for line in lines:
        if _CODE_FENCE.match(line):
            in_code = not in_code
            mask.append(True)
        else:
            mask.append(in_code)
    return mask


@register_rule("math-blank-line", severity="warning", fixable=True, summary="段内 $$ 紧贴上文或续句词时不应留空行")
def check_math_blank_line(path: Path, text: str, lang: str) -> list[Issue]:
    lines = text.splitlines()
    code = _in_code_mask(lines)
    out: list[Issue] = []
    in_math = False
    for i, line in enumerate(lines):
        if code[i]:
            continue
        if _FENCE_MATH.match(line):
            if not in_math:
                # Opening $$: blank line after a non-heading prose line ending with colon/comma/no sentence-end
                if i >= 2 and not lines[i - 1].strip() and lines[i - 2].strip():
                    prev = lines[i - 2].strip()
                    if not prev.startswith(("#", ":::", "<", "-", "*", ">", "|")) and (
                        prev.endswith(("：", ":", "，", ",")) or not _SENT_END.search(prev)
                    ):
                        out.append(Issue("math-blank-line", "warning", path.name, i + 1, "行间公式 $$ 紧承上文句段前存在多余空行", True))
                in_math = True
            else:
                # Closing $$: blank line before continuation word
                if i + 2 < len(lines) and not lines[i + 1].strip() and _CONT_HEAD.match(lines[i + 2].strip()):
                    out.append(Issue("math-blank-line", "warning", path.name, i + 1, "闭合 $$ 后紧接同段续句前存在多余空行", True))
                in_math = False
    return out


@register_rule("quad-spacing", severity="warning", fixable=False, summary="公式排版规范禁用 \\quad 与 \\qquad")
def check_quad_spacing(path: Path, text: str, lang: str) -> list[Issue]:
    lines = text.splitlines()
    code = _in_code_mask(lines)
    return [
        Issue("quad-spacing", "warning", path.name, i + 1, "使用了规范禁用的 \\quad 或 \\qquad")
        for i, line in enumerate(lines)
        if not code[i] and _QUAD.search(line)
    ]


@register_rule("unicode-math-caption", severity="warning", fixable=False, summary="图题注与表格中数学符号应使用 LaTeX $...$")
def check_unicode_math_caption(path: Path, text: str, lang: str) -> list[Issue]:
    lines = text.splitlines()
    code = _in_code_mask(lines)
    out: list[Issue] = []
    for i, line in enumerate(lines):
        if code[i]:
            continue
        if (_CAPTION_LINE.search(line) or line.lstrip().startswith("|")) and _UNICODE_MATH.search(line):
            out.append(Issue("unicode-math-caption", "warning", path.name, i + 1, "图注或表格含裸 Unicode 数学符，宜改用 $...$"))
    return out


@register_rule("inline-toc", severity="warning", fixable=False, summary="正文不应内联 <!--TOC-->（目录由抽屉承担）")
def check_inline_toc(path: Path, text: str, lang: str) -> list[Issue]:
    return [
        Issue("inline-toc", "warning", path.name, i + 1, "包含内联 <!--TOC--> 注释")
        for i, line in enumerate(text.splitlines())
        if "<!--TOC-->" in line
    ]


@register_rule("dup-xref-prefix", severity="warning", fixable=False, summary="避免「定理 {@thm:x}」等造成重复前缀")
def check_dup_xref_prefix(path: Path, text: str, lang: str) -> list[Issue]:
    lines = text.splitlines()
    code = _in_code_mask(lines)
    out: list[Issue] = []
    for i, line in enumerate(lines):
        if code[i]:
            continue
        for m in _DUP_PREFIX.finditer(line):
            out.append(Issue("dup-xref-prefix", "warning", path.name, i + 1, f"交叉引用可能产生重复前缀：{m.group(0)}"))
    return out


@register_rule("inline-roman-list", severity="warning", fixable=False, summary="列表统一使用无数字或数字编号，避免行内（i）杂项编号")
def check_inline_roman_list(path: Path, text: str, lang: str) -> list[Issue]:
    lines = text.splitlines()
    code = _in_code_mask(lines)
    return [
        Issue("inline-roman-list", "warning", path.name, i + 1, "检测到行内罗马数字编号（i）/（ii），建议统一为列表环境")
        for i, line in enumerate(lines)
        if not code[i] and _INLINE_ROMAN.search(line)
    ]


@register_rule("transpose-top", severity="warning", fixable=False, summary="矩阵转置按习惯.md统一写作 ^{\\mathrm{T}} 而非 ^\\top")
def check_transpose_top(path: Path, text: str, lang: str) -> list[Issue]:
    lines = text.splitlines()
    code = _in_code_mask(lines)
    return [
        Issue("transpose-top", "warning", path.name, i + 1, "矩阵转置使用了 ^\\top，按习惯.md宜写作 ^{\\mathrm{T}}")
        for i, line in enumerate(lines)
        if not code[i] and _TRANSPOSE_TOP.search(line)
    ]


@register_rule("zh-eponym", severity="warning", fixable=False, summary="中文版正文按习惯.md禁用人名冠名数学/物理术语")
def check_zh_eponym(path: Path, text: str, lang: str) -> list[Issue]:
    if lang != "zh" or path.name in _SKIP_EPONYM_FILES:
        return []
    lines = text.splitlines()
    code = _in_code_mask(lines)
    out: list[Issue] = []
    for i, line in enumerate(lines):
        if code[i] or line.lstrip().startswith(("[^", "<p class=\"subtitle\"")):
            continue
        if m := _ZH_EPONYMS.search(line):
            out.append(Issue("zh-eponym", "warning", path.name, i + 1, f"中文正文命中疑似人名术语：{m.group(0)}"))
    return out


_ALG_BOX_RE = re.compile(r"^:::[ \t]*(?:定义|算法|定理|命题)[ \t]+\{#alg:[^}]+\}")


@register_rule("alg-box-style", severity="warning", fixable=False, summary="算法伪代码宜用 algs/*.tex (algorithm2e) 而非 ::: 块硬凑")
def check_alg_box_style(path: Path, text: str, lang: str) -> list[Issue]:
    lines = text.splitlines()
    code = _in_code_mask(lines)
    return [
        Issue("alg-box-style", "warning", path.name, i + 1, "算法框使用了 ::: 块，建议改用 algs/*.tex（algorithm2e）并以 ![标题](algs/x.tex){#alg:x} 引用")
        for i, line in enumerate(lines)
        if not code[i] and _ALG_BOX_RE.match(line.strip())
    ]
