"""构建期公式预渲染（常驻 MathJax 守护进程 + 内存/磁盘两级内容哈希缓存）。"""
from __future__ import annotations

import atexit
import hashlib
import json
import re
import shutil
import subprocess
import threading
from pathlib import Path

from .paths import SCRIPTS_DIR

NODE_SCRIPT = SCRIPTS_DIR / "math_prerender.mjs"
MJ_PKG = SCRIPTS_DIR / "node_modules" / "@mathjax" / "src"
MJ_FONT_PKG = SCRIPTS_DIR / "node_modules" / "@mathjax" / "mathjax-newcm-font"
FONT_DIR_NAME = "mathjax-fonts"

# 不进入数学扫描的片段（与浏览器内 MathJax 的 skipHtmlTags 一致，另加内联 SVG）
PROTECTED = re.compile(r"<(code|pre|script|style|svg)\b.*?</\1>", re.S)
MATH = re.compile(r"\\\[(.+?)\\\]|\\\((.+?)\\\)", re.S)

# 与浏览器内 MathJax 的输出保持一致：容器 position: relative；字号按正文字体的 x 高度缩放
EXTRA_CSS = 'mjx-container[jax="CHTML"]{position:relative;font-size:var(--mjx-scale,113.1%)}'

SCALE_SCRIPT = (
    '<script>(()=>{const s=document.createElement("span");'
    's.style.cssText="position:absolute;visibility:hidden;height:1ex;width:1em";'
    "document.body.appendChild(s);const r=s.getBoundingClientRect();s.remove();"
    'if(r.width)document.documentElement.style.setProperty("--mjx-scale",(100*r.height/r.width/0.442).toFixed(1)+"%")})()</script>'
)

_MEM_LIMIT = 8192
_MEM_LOCK = threading.Lock()
_MEM_CACHE: dict[str, dict[str, str]] = {}
_FONTS_READY: set[tuple[str, int, int]] = set()
_MJ_VERSION: str | None = None


class _MathDaemon:
    """线程安全的常驻 Node + MathJax 子进程；异常退出时自动重启并支持一次性回退。"""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._proc: subprocess.Popen[str] | None = None

    def _spawn(self) -> subprocess.Popen[str]:
        proc = subprocess.Popen(
            ["node", str(NODE_SCRIPT), "--daemon"],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            encoding="utf-8",
            bufsize=1,
            cwd=SCRIPTS_DIR,
        )
        self._proc = proc
        return proc

    def _close_locked(self) -> None:
        proc, self._proc = self._proc, None
        if proc is None:
            return
        try:
            if proc.stdin and not proc.stdin.closed:
                proc.stdin.close()
        except OSError:
            pass
        try:
            proc.wait(timeout=0.8)
        except subprocess.TimeoutExpired:
            proc.terminate()
            try:
                proc.wait(timeout=0.5)
            except subprocess.TimeoutExpired:
                proc.kill()
                proc.wait(timeout=0.5)
        for pipe in (proc.stdout, proc.stderr):
            try:
                if pipe and not pipe.closed:
                    pipe.close()
            except OSError:
                pass

    def close(self) -> None:
        with self._lock:
            self._close_locked()

    def render(self, job: dict[str, object]) -> dict[str, object]:
        payload = json.dumps(job, ensure_ascii=False)
        with self._lock:
            for _attempt in range(2):
                proc = self._proc
                if proc is None or proc.poll() is not None:
                    self._close_locked()
                    proc = self._spawn()
                try:
                    assert proc.stdin is not None and proc.stdout is not None
                    proc.stdin.write(payload + "\n")
                    proc.stdin.flush()
                    line = proc.stdout.readline()
                    if not line:
                        self._close_locked()
                        continue
                    res = json.loads(line)
                    if isinstance(res, dict) and "error" in res:
                        raise RuntimeError(f"公式预渲染失败：{str(res['error']).strip()[-600:]}")
                    return res
                except RuntimeError:
                    raise
                except Exception:
                    self._close_locked()
        # 常驻进程连续异常时回退到一次性子进程调用
        r = subprocess.run(
            ["node", str(NODE_SCRIPT)],
            input=payload,
            capture_output=True,
            text=True,
            encoding="utf-8",
            cwd=SCRIPTS_DIR,
        )
        if r.returncode != 0:
            raise RuntimeError(f"公式预渲染失败：{r.stderr.strip()[-600:]}")
        return json.loads(r.stdout)


_DAEMON = _MathDaemon()
atexit.register(_DAEMON.close)


def shutdown() -> None:
    """主动关闭常驻 MathJax 子进程。"""
    _DAEMON.close()


def available() -> str:
    """可用时返回空串，否则返回原因。"""
    if not shutil.which("node"):
        return "未找到 node"
    if not (MJ_PKG / "package.json").exists() or not (MJ_FONT_PKG / "package.json").exists():
        return f"未安装 MathJax 4（运行：npm install --prefix {SCRIPTS_DIR}）"
    return ""


def _unescape(s: str) -> str:
    return s.replace("&lt;", "<").replace("&gt;", ">").replace("&amp;", "&")


def _mj_version() -> str:
    global _MJ_VERSION
    if _MJ_VERSION is None:
        _MJ_VERSION = json.loads((MJ_PKG / "package.json").read_text(encoding="utf-8"))["version"]
    return _MJ_VERSION


def _bucket_for(cache: Path, reset: bool = False) -> dict[str, str]:
    bid = str(cache.resolve())
    with _MEM_LOCK:
        if reset:
            _MEM_CACHE.pop(bid, None)
        bucket = _MEM_CACHE.get(bid)
        if bucket is None:
            if sum(len(v) for v in _MEM_CACHE.values()) >= _MEM_LIMIT:
                _MEM_CACHE.clear()
            bucket = {}
            _MEM_CACHE[bid] = bucket
        return bucket


def _sync_fonts(out_dir: Path) -> None:
    fonts_dst = out_dir / FONT_DIR_NAME
    fonts_dst.mkdir(parents=True, exist_ok=True)
    st = fonts_dst.stat()
    fid = (str(fonts_dst.resolve()), st.st_dev, st.st_ino)
    with _MEM_LOCK:
        if fid in _FONTS_READY:
            return
    fonts_src = MJ_FONT_PKG / "chtml" / "woff2"
    for f in fonts_src.glob("*.woff2"):
        if not (fonts_dst / f.name).exists():
            shutil.copy2(f, fonts_dst / f.name)
    with _MEM_LOCK:
        _FONTS_READY.add(fid)


def prerender(body: str, macros: dict[str, object], build_dir: Path, out_dir: Path) -> tuple[str, str, dict[str, int]]:
    """返回 (替换后的正文, 样式表, 统计 {total, hit, miss, errors})。"""
    version = _mj_version()
    font_url = FONT_DIR_NAME
    salt = json.dumps([version, "chtml-v4-lb", font_url, macros], ensure_ascii=False, sort_keys=True).encode()
    cache = build_dir / "mathcache"
    css_key = f"css-{hashlib.sha256(salt).hexdigest()}"
    css_file = cache / f"{css_key}.css"
    fresh = not cache.exists()
    cache.mkdir(parents=True, exist_ok=True)
    mem = _bucket_for(cache, reset=fresh)
    if not css_file.exists():
        with _MEM_LOCK:
            if css_key in mem:
                mem.clear()

    def key(tex: str, display: bool) -> str:
        return hashlib.sha256(salt + (b"D" if display else b"I") + tex.encode()).hexdigest()

    # 第一遍：收集全部公式及其缓存状态
    found: dict[str, tuple[str, bool]] = {}
    segments: list[tuple[bool, str]] = []
    pos = 0
    for m in PROTECTED.finditer(body):
        segments.append((True, body[pos : m.start()]))
        segments.append((False, m.group(0)))
        pos = m.end()
    segments.append((True, body[pos:]))
    for scan, text in segments:
        if scan:
            for m in MATH.finditer(text):
                display = m.group(1) is not None
                tex = _unescape(m.group(1) if display else m.group(2)).strip()
                found.setdefault(key(tex, display), (tex, display))

    rendered: dict[str, str] = {}
    missing: list[str] = []
    with _MEM_LOCK:
        for k in found:
            hit = mem.get(k)
            if hit is not None:
                rendered[k] = hit
            else:
                missing.append(k)

    still_missing: list[str] = []
    disk_hits: dict[str, str] = {}
    for k in missing:
        f = cache / f"{k}.html"
        if f.exists():
            val = f.read_text(encoding="utf-8")
            rendered[k] = val
            disk_hits[k] = val
        else:
            still_missing.append(k)
    missing = still_missing

    with _MEM_LOCK:
        css_text = mem.get(css_key)
    if css_text is None and css_file.exists():
        css_text = css_file.read_text(encoding="utf-8")
        disk_hits[css_key] = css_text
    need_css = css_text is None

    if missing or need_css:
        job = {
            "macros": macros,
            "fontURL": font_url,
            "css": need_css,
            "items": [{"tex": found[k][0], "display": found[k][1]} for k in missing],
        }
        res = _DAEMON.render(job)
        html_list = res["html"]
        assert isinstance(html_list, list)
        for k, html_ in zip(missing, html_list):
            (cache / f"{k}.html").write_text(html_, encoding="utf-8")
            rendered[k] = html_
            disk_hits[k] = html_
        if need_css:
            css_text = str(res["css"])
            css_file.write_text(css_text, encoding="utf-8")
            disk_hits[css_key] = css_text

    if disk_hits:
        with _MEM_LOCK:
            if len(mem) + len(disk_hits) > _MEM_LIMIT:
                mem.clear()
            mem.update(disk_hits)

    def sub(m: re.Match[str]) -> str:
        display = m.group(1) is not None
        tex = _unescape(m.group(1) if display else m.group(2)).strip()
        return rendered[key(tex, display)]

    out = "".join(MATH.sub(sub, text) if scan else text for scan, text in segments)
    _sync_fonts(out_dir)

    stats = {
        "total": len(found),
        "hit": len(found) - len(missing),
        "miss": len(missing),
        "errors": sum(1 for k in found if "data-mjx-error" in rendered[k]),
    }
    assert css_text is not None
    return out, css_text + EXTRA_CSS, stats
