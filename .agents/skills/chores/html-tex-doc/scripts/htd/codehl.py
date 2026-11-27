"""受控 Markdown 围栏代码块离线词法高亮与 HTML 渲染（零外部依赖，适配深浅双主题）。"""
from __future__ import annotations

import html
import re

_LANG_ALIAS = {
    "py": "python", "python3": "python", "python": "python",
    "c++": "cpp", "cc": "cpp", "cxx": "cpp", "hpp": "cpp", "h": "cpp", "cpp": "cpp", "c": "c",
    "js": "javascript", "mjs": "javascript", "jsx": "javascript", "javascript": "javascript",
    "ts": "typescript", "tsx": "typescript", "typescript": "typescript",
    "sh": "bash", "shell": "bash", "zsh": "bash", "bash": "bash",
    "tex": "latex", "latex": "latex",
    "rs": "rust", "rust": "rust", "go": "go", "json": "json", "sql": "sql",
}

_KW = {
    "python": (
        "False|None|True|and|as|assert|async|await|break|class|continue|def|del|elif|else|"
        "except|finally|for|from|global|if|import|in|is|lambda|nonlocal|not|or|pass|raise|"
        "return|try|while|with|yield|match|case"
    ),
    "cpp": (
        "alignas|alignof|auto|bool|break|case|catch|char|class|const|constexpr|continue|"
        "default|delete|do|double|else|enum|explicit|extern|false|float|for|friend|goto|"
        "if|inline|int|long|mutable|namespace|new|noexcept|nullptr|operator|private|"
        "protected|public|return|short|signed|sizeof|static|struct|switch|template|this|"
        "throw|true|try|typedef|typename|union|unsigned|using|virtual|void|volatile|while"
    ),
    "c": (
        "auto|break|case|char|const|continue|default|do|double|else|enum|extern|float|for|"
        "goto|if|inline|int|long|register|restrict|return|short|signed|sizeof|static|struct|"
        "switch|typedef|union|unsigned|void|volatile|while|NULL|bool|true|false"
    ),
    "javascript": (
        "async|await|break|case|catch|class|const|continue|debugger|default|delete|do|else|"
        "export|extends|false|finally|for|from|function|if|import|in|instanceof|let|new|null|"
        "of|return|static|super|switch|this|throw|true|try|typeof|undefined|var|void|while|yield"
    ),
    "typescript": (
        "abstract|any|as|async|await|boolean|break|case|catch|class|const|continue|default|"
        "delete|do|else|enum|export|extends|false|finally|for|from|function|if|implements|"
        "import|in|instanceof|interface|keyof|let|never|new|null|number|of|private|protected|"
        "public|readonly|return|static|string|super|switch|this|throw|true|try|type|typeof|"
        "undefined|unknown|var|void|while|yield"
    ),
    "bash": (
        "case|do|done|elif|else|esac|export|fi|for|function|if|in|local|readonly|return|"
        "select|set|then|trap|unset|until|while|true|false"
    ),
    "rust": (
        "as|async|await|break|const|continue|crate|dyn|else|enum|extern|false|fn|for|if|"
        "impl|in|let|loop|match|mod|move|mut|pub|ref|return|self|Self|static|struct|super|"
        "trait|true|type|unsafe|use|where|while"
    ),
    "go": (
        "break|case|chan|const|continue|default|defer|else|fallthrough|for|func|go|goto|if|"
        "import|interface|map|package|range|return|select|struct|switch|type|var|true|false|nil"
    ),
    "sql": (
        "SELECT|FROM|WHERE|JOIN|LEFT|RIGHT|INNER|OUTER|ON|GROUP|BY|ORDER|ASC|DESC|LIMIT|"
        "INSERT|INTO|VALUES|UPDATE|SET|DELETE|CREATE|TABLE|DROP|ALTER|AS|AND|OR|NOT|NULL|IN|IS"
    ),
}

_BUILTIN = {
    "python": r"\b(?:len|range|enumerate|zip|map|filter|sum|min|max|abs|sorted|reversed|list|dict|set|tuple|int|float|str|bool|print|isinstance|type|float|inf|heapq|deque)\b",
    "cpp": r"\b(?:std|vector|unordered_map|map|set|queue|priority_queue|deque|pair|string|size_t|int64_t|uint64_t|make_pair|push_back|emplace_back)\b",
    "c": r"\b(?:size_t|int32_t|int64_t|uint32_t|uint64_t|printf|malloc|calloc|free|sizeof)\b",
}


def _build_pattern(norm: str) -> re.Pattern[str] | None:
    if norm == "json":
        return re.compile(
            r'(?P<key>"(?:\\.|[^"\\])*")(?=\s*:)|(?P<str>"(?:\\.|[^"\\])*")|'
            r'(?P<num>-?\d+(?:\.\d+)?(?:[eE][+-]?\d+)?)|(?P<kw>\b(?:true|false|null)\b)'
        )
    if norm == "latex":
        return re.compile(r"(?P<cm>%[^\n]*)|(?P<kw>\\[A-Za-z@]+|\\.)|(?P<num>\b\d+(?:\.\d+)?\b)")
    if norm not in _KW:
        return None
    parts: list[str] = []
    if norm in ("python", "bash"):
        parts.append(r"(?P<cm>#[^\n]*)")
    elif norm == "sql":
        parts.append(r"(?P<cm>--[^\n]*|/\*[\s\S]*?\*/)")
    else:
        parts.append(r"(?P<cm>//[^\n]*|/\*[\s\S]*?\*/)")
    if norm == "python":
        parts.append(r'(?P<str>[furbFURB]{0,2}(?:"""[\s\S]*?"""|\'\'\'[\s\S]*?\'\'\'|"(?:\\.|[^"\\\n])*"|\'(?:\\.|[^\'\\\n])*\'))')
        parts.append(r"(?P<fn>@[A-Za-z_]\w*)")
    elif norm in ("cpp", "c"):
        parts.append(r"(?P<fn>^\s*#\s*[A-Za-z_]\w*)")
        parts.append(r'(?P<str>"(?:\\.|[^"\\\n])*"|\'(?:\\.|[^\'\\\n])*\')')
    elif norm in ("javascript", "typescript"):
        parts.append(r'(?P<str>`(?:\\.|[^`\\])*`|"(?:\\.|[^"\\\n])*"|\'(?:\\.|[^\'\\\n])*\')')
    else:
        parts.append(r'(?P<str>"(?:\\.|[^"\\\n])*"|\'(?:\\.|[^\'\\\n])*\')')
    parts.append(rf"(?P<kw>\b(?:{_KW[norm]})\b)")
    if norm in _BUILTIN:
        parts.append(rf"(?P<bi>{_BUILTIN[norm]})")
    parts.append(r"(?P<num>\b0[xXbBoO][\da-fA-F_]+\b|\b\d+(?:\.\d+)?(?:[eE][+-]?\d+)?\b)")
    parts.append(r"(?P<fn2>\b[A-Za-z_]\w*(?=\s*\())")
    flags = re.M | (re.I if norm == "sql" else 0)
    return re.compile("|".join(parts), flags)


_PAT_CACHE: dict[str, re.Pattern[str] | None] = {}
_CLS = {"cm": "tok-cm", "str": "tok-str", "kw": "tok-kw", "num": "tok-num", "fn": "tok-fn", "fn2": "tok-fn", "bi": "tok-bi", "key": "tok-kw"}


def highlight_code(code: str, lang: str = "") -> str:
    """将代码文本词法着色为带 .tok-* 类的安全 HTML（未识别语言原样转义）。"""
    norm = _LANG_ALIAS.get(lang.strip().lower(), lang.strip().lower())
    if norm not in _PAT_CACHE:
        _PAT_CACHE[norm] = _build_pattern(norm)
    pat = _PAT_CACHE[norm]
    if pat is None:
        return html.escape(code)
    out: list[str] = []
    pos = 0
    for m in pat.finditer(code):
        if m.start() > pos:
            out.append(html.escape(code[pos : m.start()]))
        kind = m.lastgroup or ""
        out.append(f'<span class="{_CLS[kind]}">{html.escape(m.group(0))}</span>')
        pos = m.end()
    if pos < len(code):
        out.append(html.escape(code[pos:]))
    return "".join(out)


def render_code_block(code: str, lang: str, ef: str, l1: int, l2: int) -> str:
    """渲染受控 Markdown 围栏代码块为带语言角标、复制按钮与源码锚点的 HTML。"""
    clean_lang = lang.strip()
    el = html.escape(clean_lang, quote=True)
    badge = html.escape(clean_lang) if clean_lang else "text"
    body = highlight_code(code, clean_lang)
    return (
        f'<div class="code-block" data-lang="{el}" data-file="{ef}" data-l1="{l1}" data-l2="{l2}">'
        f'<div class="code-head"><span class="code-lang">{badge}</span>'
        f'<button class="code-copy" type="button" aria-label="复制代码">复制</button></div>'
        f'<pre><code>{body}</code></pre></div>'
    )


def consume_code_fence(lines: list[str], i: int, off: int, fname: str, ef: str, fence: str, lang: str, errors: list[str]) -> tuple[str, int]:
    """扫描围栏代码块直到闭合围栏，返回 (HTML 字符串, 下一行索引)。"""
    ln, j = off + i + 1, i + 1
    end_re = re.compile(rf"^{re.escape(fence[0])}{{{len(fence)},}}[ \t]*$")
    while j < len(lines) and not end_re.match(lines[j].strip()):
        j += 1
    if j == len(lines):
        errors.append(f"{fname}:{ln} 代码块 {fence} 未闭合")
    return render_code_block("\n".join(lines[i + 1 : j]), lang, ef, ln, off + min(j + 1, len(lines))), j + 1
