"""texsync.json 清单模型、TeX 工程自动发现与一键导入/导出执行器。"""
from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field
import json
import os
from pathlib import Path
import re
import sys
from typing import Any
from ..paths import TEMPLATE_ACADEMIC
from .codec import parse_tex_units
from .diffpatch import PatchResult, _FLOAT_KINDS, _atomic_write, _split_slice, patch_tex, patch_tex_hierarchy, resolve_tex_input
from .floats import extract_alg_standalone, tex_algorithm_to_md, tex_root_ctx
from .front import (
    _build_main_md_skeleton, _check_main_md_guard, _collect_bib_content, _collect_preamble,
    _discover_abstract_pairs, _env_span, _extract_macros_tex, _extract_titles, _front_files,
    _strip_all_comments, _udiff,
)
from .inline import BOOK_SPEC, EN_SPEC, KALMAN_SPEC, SyncSpec

MANIFEST_NAME = "texsync.json"


@dataclass
class TexSyncManifest:
    version: int = 1
    tex_root: str = ".."
    main_tex: str = "main.tex"
    spec: SyncSpec = KALMAN_SPEC
    pairs: list[dict[str, Any]] = field(default_factory=list)

    def __post_init__(self) -> None:
        if isinstance(self.spec, Mapping):
            self.spec = SyncSpec.from_dict(self.spec)

    def to_dict(self) -> dict[str, Any]:
        return {"version": self.version, "tex_root": self.tex_root, "main_tex": self.main_tex, "spec": self.spec.to_dict(), "pairs": [dict(p) for p in self.pairs]}

    @classmethod
    def from_dict(cls, d: Mapping[str, Any]) -> TexSyncManifest:
        return cls(int(d.get("version", 1)), str(d.get("tex_root", "..")), str(d.get("main_tex", "main.tex")), SyncSpec.from_dict(d["spec"]) if "spec" in d else KALMAN_SPEC, [dict(p) for p in d.get("pairs", [])])

    def save(self, manifest_path: Path) -> None:
        _atomic_write(Path(manifest_path), json.dumps(self.to_dict(), ensure_ascii=False, indent=2) + "\n")

    @classmethod
    def load(cls, manifest_path: Path) -> TexSyncManifest:
        return cls.from_dict(json.loads(Path(manifest_path).read_text(encoding="utf-8")))


def render_tex_hierarchy(tex_path: Path, tex_root: Path, spec: SyncSpec, algs_out: dict[str, str] | None = None, alg_ctr: list[int] | None = None, _seen: frozenset[Path] = frozenset(), *, env: str | None = None) -> str:
    """把 tex 文件（env 非空时仅取该环境内部）递归渲染为 Markdown。"""
    ctr, raw_tex = (alg_ctr if alg_ctr is not None else [0]), tex_path.read_text(encoding="utf-8")
    if env:
        raw_tex = raw_tex[sp[0] : sp[1]] if (sp := _env_span(raw_tex, env)) else ""
    with tex_root_ctx(tex_root):
        units, nxt_seen = parse_tex_units(raw_tex, spec), _seen | {tex_path.resolve()}
    for u in units:
        if u.kind == "algorithm":
            ctr[0] += 1; u.md_text = tex_algorithm_to_md(u.tex_text, spec, ctr[0])[0]
            if algs_out is not None:
                algs_out.__setitem__(*extract_alg_standalone(u.tex_text, spec, ctr[0]))
        elif u.kind == "tex_input" and (sp := resolve_tex_input(u.meta, tex_path.parent, tex_root)) and sp.resolve() not in nxt_seen:
            sub_u = parse_tex_units(sp.read_text(encoding="utf-8"), spec)
            if len(sub_u) == 1 and sub_u[0].kind in _FLOAT_KINDS:
                su = sub_u[0]
                if su.kind == "algorithm":
                    ctr[0] += 1; su.md_text = tex_algorithm_to_md(su.tex_text, spec, ctr[0])[0]
                    if algs_out is not None:
                        algs_out.__setitem__(*extract_alg_standalone(su.tex_text, spec, ctr[0]))
                u.md_text = su.md_text
            else:
                sub_rel = sp.resolve().relative_to(tex_root.resolve()).as_posix()
                u.md_text = f"<!--tex-file: {sub_rel}-->\n\n{render_tex_hierarchy(sp, tex_root, spec, algs_out, ctr, nxt_seen).strip(chr(10))}\n\n<!--/tex-file-->"
    return ("".join(u.md_text + u.trailing_sep for u in units) + ("\n" if raw_tex.endswith("\n") else "")) if raw_tex else ""


def discover_tex_project(tex_root: Path, html_dir: Path) -> TexSyncManifest:
    tex_root_abs, html_dir_abs = Path(tex_root).resolve(), Path(html_dir).resolve()
    if (mp := html_dir_abs / MANIFEST_NAME).is_file():
        return TexSyncManifest.load(mp)
    if not (main_tex := tex_root_abs / "main.tex").is_file():
        raise FileNotFoundError(f"未找到 TeX 主文件: {main_tex}")
    clean_main = _strip_all_comments(main_tex.read_text(encoding="utf-8"))
    cm = re.search(r"\\documentclass(?:\[[^\]]*\])?\{([^}]+)\}", clean_main)
    dcls = cm.group(1).strip().lower() if cm else ""
    base_spec = BOOK_SPEC if "book" in dcls else (EN_SPEC if dcls in ("article", "ieeetran", "revtex4-2") else KALMAN_SPEC)
    auto_list, num_names = list(base_spec.auto_envs), {e for e, _ in base_spec.num_envs}
    for m in re.finditer(r"\\newtheorem\*?\{(\w+)\}(?:\[[^\]]*\])?\{([^}]+)\}", _collect_preamble(main_tex, tex_root_abs)):
        en, zh = m.group(1), m.group(2).strip()
        if not en.startswith("htd") and en != base_spec.proof_env[0] and en not in num_names:
            idx = next((k for k, (e, _) in enumerate(auto_list) if e == en), -1)
            auto_list[idx : idx + 1] = [(en, zh)] if idx >= 0 else [*auto_list[idx : idx + 1]]
            if idx < 0:
                auto_list.append((en, zh))
    doc_body = clean_main.split(r"\begin{document}", 1)[1].split(r"\end{document}", 1)[0] if r"\begin{document}" in clean_main else clean_main
    pairs: list[dict[str, Any]] = []
    if am := re.search(r"\\begin\{c?abstract\}\s*\\input\{([^}]+)\}\s*\\end\{c?abstract\}", doc_body):
        if ap := resolve_tex_input(am.group(1).strip(), tex_root_abs, tex_root_abs):
            pairs.append({"tex": ap.resolve().relative_to(tex_root_abs).as_posix(), "md": "src/main.md", "md_slice": ["</header>", "<!--TOC-->"], "guard_main_tex": "main.tex"})
        doc_body = doc_body[: am.start()] + doc_body[am.end() :]
    else:
        pairs.extend(_discover_abstract_pairs(main_tex, tex_root_abs, base_spec is EN_SPEC))
    scan_body = doc_body.split(r"\mainmatter", 1)[1] if r"\mainmatter" in doc_body else doc_body
    used_mds, chap_files, seq = set(), [], 0
    for m in re.finditer(r"\\input\{([^}]+)\}", scan_body):
        if cp := resolve_tex_input(m.group(1).strip(), tex_root_abs, tex_root_abs):
            # 已有同名 md（如旧 HTML 工程）则沿用；否则按 main.tex 出现顺序连续编号并去掉原两位数字前缀
            keep, base = f"src/{cp.stem}.md", re.sub(r"^\d{2}[_-]", "", cp.stem)
            md_rel = keep if ((html_dir_abs / keep).is_file() and keep not in used_mds) else f"src/{seq:02d}_{base}.md"
            seq += 1; used_mds.add(md_rel); chap_files.append(cp); pairs.append({"tex": cp.resolve().relative_to(tex_root_abs).as_posix(), "md": md_rel})
    bib_tex = next((bm.group(1) for tf in [*chap_files, main_tex] if (bm := re.search(r"^(\\bibliography\{[^}]+\})\s*$", _strip_all_comments(tf.read_text(encoding="utf-8")), re.M))), base_spec.bib_tex)
    spec = SyncSpec(base_spec.ref_templates, tuple(auto_list), base_spec.num_envs, base_spec.proof_env, bib_tex, base_spec.colspecs, base_spec.heading_cmds)
    return TexSyncManifest(1, os.path.relpath(tex_root_abs, html_dir_abs).replace(os.sep, "/"), "main.tex", spec, pairs)


def execute_import(tex_root: Path, html_dir: Path, *, check: bool = False, apply: bool = False) -> int:
    tex_root_abs, html_dir_abs = Path(tex_root).resolve(), Path(html_dir).resolve()
    manifest_p = html_dir_abs / MANIFEST_NAME
    has_manifest = manifest_p.is_file()
    manifest = TexSyncManifest.load(manifest_p) if has_manifest else discover_tex_project(tex_root_abs, html_dir_abs)
    algs_out, alg_ctr, md_targets, main_tex_p = {}, [0], {}, tex_root_abs / manifest.main_tex
    for pd in manifest.pairs:
        tp, mp = tex_root_abs / pd["tex"], html_dir_abs / pd["md"]
        conv = render_tex_hierarchy(tp, tex_root_abs, manifest.spec, algs_out=algs_out, alg_ctr=alg_ctr, env=pd.get("tex_env"))
        base_md = md_targets.get(mp, mp.read_text(encoding="utf-8") if mp.is_file() else "")
        if sl_raw := pd.get("md_slice"):
            sl = (str(sl_raw[0]), str(sl_raw[1]))
            base_md = base_md or (_build_main_md_skeleton(main_tex_p, manifest.pairs, manifest.spec) if mp.name == "main.md" else "")
            if (parts := _split_slice(base_md, sl)) is None:
                print(f"[错误] {mp.name}: 缺少切片边界 {sl[0]}..{sl[1]}", file=sys.stderr); return 1
            md_targets[mp] = f"{parts[0]}{parts[1] or chr(10)*2}{conv.strip(chr(10))}{parts[3] or chr(10)*2}{parts[4]}"
        else:
            md_targets[mp] = conv
    if not (main_mp := html_dir_abs / "src/main.md").is_file() and main_mp not in md_targets:
        md_targets[main_mp] = _build_main_md_skeleton(main_tex_p, manifest.pairs, manifest.spec)
    has_diff = False
    for mp, new_md in md_targets.items():
        cur = mp.read_text(encoding="utf-8") if mp.is_file() else ""
        if cur != new_md:
            has_diff = True; lbl = mp.relative_to(html_dir_abs).as_posix() if mp.is_relative_to(html_dir_abs) else mp.name
            sys.stdout.write(_udiff(cur, new_md, lbl))
    if check or not apply:
        return (1 if has_diff else 0) if check else 0
    src_dir = html_dir_abs / "src"; src_dir.mkdir(parents=True, exist_ok=True)
    if not has_manifest:
        if not (src_dir / "macros.tex").exists() and main_tex_p.is_file():
            _atomic_write(src_dir / "macros.tex", _extract_macros_tex(_collect_preamble(main_tex_p, tex_root_abs)))
        if (bib_txt := _collect_bib_content([main_tex_p, *(tex_root_abs / p["tex"] for p in manifest.pairs)], tex_root_abs, src_dir / "refs.bib")) is not None:
            _atomic_write(src_dir / "refs.bib", bib_txt)
        elif not (src_dir / "refs.bib").exists():
            _atomic_write(src_dir / "refs.bib", "")
        if not (gi := html_dir_abs / ".gitignore").exists():
            _atomic_write(gi, "/build/\n/outputs/\n__pycache__/\n")
        manifest.save(manifest_p)
    for alg_rel, alg_doc in algs_out.items():
        if not (ap := src_dir / alg_rel).is_file() or ap.read_text(encoding="utf-8") != alg_doc:
            _atomic_write(ap, alg_doc)
    if any(r"\input{alg2e}" in d for d in algs_out.values()) and not (src_dir / "alg2e.tex").exists() and (tpl_alg := TEMPLATE_ACADEMIC / "alg2e.tex").is_file():
        _atomic_write(src_dir / "alg2e.tex", tpl_alg.read_text(encoding="utf-8"))
    for mp, new_md in md_targets.items():
        if not mp.is_file() or mp.read_text(encoding="utf-8") != new_md:
            _atomic_write(mp, new_md)
    return 0


def execute_export(html_dir: Path, *, tex_root: Path | None = None, apply: bool = False) -> int:
    html_dir_abs = Path(html_dir).resolve()
    if not (manifest_p := html_dir_abs / MANIFEST_NAME).is_file():
        print(f"[错误] 未找到同步清单 {manifest_p}，请先运行 export-tex --init-tex 或 import-tex --apply。", file=sys.stderr); return 1
    manifest = TexSyncManifest.load(manifest_p)
    tex_root_abs = Path(tex_root).resolve() if tex_root is not None else (html_dir_abs / manifest.tex_root).resolve()
    all_res: list[tuple[Path, PatchResult]] = []
    cur_tex: dict[Path, str] = {}  # 同一 tex 文件多环境切片（如 cabstract + eabstract）链式累积补丁
    for pd in manifest.pairs:
        tp, mp = tex_root_abs / pd["tex"], html_dir_abs / pd["md"]
        if not tp.is_file() or not mp.is_file():
            all_res.append((tp, PatchResult(False, "", "", [f"缺失同步文件 {pd['tex']} 或 {pd['md']}，需人工处理"]))); continue
        raw_md = mp.read_text(encoding="utf-8")
        if sl_raw := pd.get("md_slice"):
            sl, orig_tex, env = (str(sl_raw[0]), str(sl_raw[1])), (cur_tex[tp] if tp in cur_tex else tp.read_text(encoding="utf-8")), pd.get("tex_env")
            span = _env_span(orig_tex, env) if env else (0, len(orig_tex))
            if (parts := _split_slice(raw_md, sl)) is None or span is None:
                why = f"{mp.name}:L1 缺少切片边界 {sl[0]}..{sl[1]}" if parts is None else f"{pd['tex']}:L1 缺少独占行的 \\begin{{{env}}}..\\end{{{env}}}"
                all_res.append((tp, PatchResult(False, orig_tex, "", [f"{why}，需人工处理"]))); continue
            g_errs = _check_main_md_guard(raw_md, sl, tex_root_abs / str(pd["guard_main_tex"]), manifest.pairs, manifest.spec, mp.name) if pd.get("guard_main_tex") else []
            inner = orig_tex[span[0] : span[1]]
            res = patch_tex(inner, parts[2] + ("\n" if inner.endswith("\n") else ""), manifest.spec, filename=pd["tex"])
            if env and res.ok:  # 环境内部补丁拼回整文件，diff 以整文件行号重算
                res.patched_tex = orig_tex[: span[0]] + res.patched_tex + orig_tex[span[1] :]
                res.diff_text = _udiff(orig_tex, res.patched_tex, pd["tex"]) if res.patched_tex != orig_tex else ""
            if res.ok:
                cur_tex[tp] = res.patched_tex
            if g_errs:
                res.manual_items = g_errs + res.manual_items; res.ok = False
            all_res.append((tp, res))
        else:
            all_res.extend(patch_tex_hierarchy(tp, raw_md, tex_root_abs, manifest.spec, md_name=pd["md"]))
    for _, res in all_res:
        if res.diff_text:
            sys.stdout.write(res.diff_text)
    if any(not res.ok for _, res in all_res):
        for _, res in all_res:
            for item in res.manual_items:
                print(f"[需人工处理] {item}", file=sys.stderr)
            if res.roundtrip_mismatch and not res.manual_items:
                print(f"[校验失败] {res.roundtrip_mismatch}", file=sys.stderr)
        return 1
    if apply:
        for tp, res in all_res:
            if tp.read_text(encoding="utf-8") != res.patched_tex:
                _atomic_write(tp, res.patched_tex)
    return 0
