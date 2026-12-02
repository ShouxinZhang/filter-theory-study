#!/usr/bin/env python3
"""
check_world_deps.py — Static ES Module dependency & DAG gate for Viz3D world simulation.

Scans `kits/` and `worlds/` under a target web/template directory and enforces 3 hard rules:
  1. [L0_NO_UPWARD_DEP]  L0 (`kits/world-sim`) MUST NOT import any L1/L2/L3 kit, `worlds/`, or `src/`.
  2. [L1_NO_LATERAL_DEP] Peer L1 engine kits (`kits/physics`, `kits/terrain-biomes`, `kits/atmosphere`)
                         MUST NOT import each other laterally (communication goes through L0 WorldContext/EventBus).
  3. [DAG_NO_CYCLE]      Zero cyclic ES Module dependencies across the entire `kits/` + `worlds/` graph.

Usage:
  python3 check_world_deps.py <target_dir> [--json]
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from dataclasses import asdict, dataclass
from pathlib import Path

L0_KIT = "world-sim"
L1_PEER_KITS = frozenset({"physics", "terrain-biomes", "atmosphere"})
JS_EXTENSIONS = (".js", ".mjs")

# Strip block & line comments while preserving newlines so line numbers stay exact.
BLOCK_COMMENT_RE = re.compile(r"/\*[\s\S]*?\*/")
LINE_COMMENT_RE = re.compile(r"(^|[^:\\])//[^\n]*", re.MULTILINE)

# Static import/export-from and dynamic import('...') specifiers.
IMPORT_PATTERNS = (
    re.compile(r"""\b(?:import|export)\s+(?:type\s+)?(?:[\s\S]*?\s+from\s+)?['"]([^'"]+)['"]"""),
    re.compile(r"""\bimport\s*\(\s*['"]([^'"]+)['"]\s*\)"""),
)


@dataclass(frozen=True)
class Violation:
    rule: str
    file: str
    line: int
    specifier: str
    message: str


def strip_js_comments_preserve_lines(src: str) -> str:
    def _replace_block(m: re.Match[str]) -> str:
        return "\n" * m.group(0).count("\n")

    no_block = BLOCK_COMMENT_RE.sub(_replace_block, src)
    return LINE_COMMENT_RE.sub(lambda m: m.group(1), no_block)


def extract_imports(file_path: Path) -> list[tuple[int, str]]:
    raw = file_path.read_text(encoding="utf-8", errors="replace")
    cleaned = strip_js_comments_preserve_lines(raw)
    found: list[tuple[int, str]] = []
    seen_spans: set[tuple[int, str]] = set()
    for pat in IMPORT_PATTERNS:
        for m in pat.finditer(cleaned):
            spec = m.group(1).strip()
            line_no = cleaned.count("\n", 0, m.start()) + 1
            key = (line_no, spec)
            if key not in seen_spans:
                seen_spans.add(key)
                found.append(key)
    found.sort(key=lambda item: item[0])
    return found


def load_importmap(target_root: Path) -> dict[str, str]:
    imap_path = target_root / "kits" / "importmap.json"
    if not imap_path.is_file():
        return {}
    try:
        data = json.loads(imap_path.read_text(encoding="utf-8"))
        imports = data.get("imports", {})
        return {str(k): str(v) for k, v in imports.items()} if isinstance(imports, dict) else {}
    except Exception:
        return {}


def classify_module(rel_path: Path) -> tuple[str, str]:
    """Return (domain, package_name), e.g. ('kit', 'world-sim') or ('world', 'utsz-campus')."""
    parts = rel_path.parts
    if len(parts) >= 2 and parts[0] == "kits":
        return ("kit", parts[1])
    if len(parts) >= 2 and parts[0] == "worlds":
        return ("world", parts[1])
    if len(parts) >= 1:
        return (parts[0], parts[1] if len(parts) > 1 else "")
    return ("other", "")


def resolve_specifier(
    src_file: Path,
    spec: str,
    target_root: Path,
    importmap: dict[str, str],
) -> tuple[Path | None, str | None, str | None]:
    """
    Resolve an ESM import specifier to (resolved_file_or_None, target_domain, target_pkg).
    Handles relative paths, importmap aliases, and `@viz3d/kit-<name>` bare specifiers.
    """
    if spec == "three" or spec.startswith("three/") or spec.startswith("node:") or spec.startswith("http://") or spec.startswith("https://"):
        return (None, "external", spec)

    mapped_rel: Path | None = None
    if spec in importmap:
        mapped_rel = Path(importmap[spec])
    elif spec.startswith("@viz3d/kit-"):
        rest = spec[len("@viz3d/kit-"):]
        kit_name = rest.split("/", 1)[0]
        sub = rest.split("/", 1)[1] if "/" in rest else "index.js"
        mapped_rel = Path("kits") / kit_name / sub
        candidate = (target_root / mapped_rel).resolve()
        return (candidate if candidate.is_file() else None, "kit", kit_name)

    if mapped_rel is not None:
        candidate = (target_root / mapped_rel).resolve()
    elif spec.startswith("."):
        candidate = (src_file.parent / spec).resolve()
    elif spec.startswith("/"):
        candidate = (target_root / spec.lstrip("/")).resolve()
    else:
        return (None, "external", spec)

    # Try exact file, implicit extension, or index.js
    resolved_file: Path | None = None
    if candidate.is_file():
        resolved_file = candidate
    else:
        for ext in JS_EXTENSIONS:
            with_ext = candidate.with_suffix(ext)
            if with_ext.is_file():
                resolved_file = with_ext
                break
        if resolved_file is None and (candidate / "index.js").is_file():
            resolved_file = (candidate / "index.js").resolve()

    try:
        rel = (resolved_file or candidate).relative_to(target_root.resolve())
        domain, pkg = classify_module(rel)
    except ValueError:
        domain, pkg = ("external", spec)
    return (resolved_file, domain, pkg)


def iter_target_js_files(target_root: Path) -> list[Path]:
    files: list[Path] = []
    for sub in ("kits", "worlds"):
        base = target_root / sub
        if not base.is_dir():
            continue
        for p in sorted(base.rglob("*")):
            if not p.is_file() or p.suffix.lower() not in JS_EXTENSIONS:
                continue
            rel_parts = p.relative_to(base).parts
            if "vendor" in rel_parts or "node_modules" in rel_parts:
                continue
            files.append(p.resolve())
    return files


def detect_cycles(
    adj: dict[Path, list[tuple[Path, int, str]]],
    target_root: Path,
) -> list[Violation]:
    """Deterministic 3-color DFS cycle detection across all scanned ES modules."""
    WHITE, GRAY, BLACK = 0, 1, 2
    color: dict[Path, int] = {node: WHITE for node in adj}
    stack: list[Path] = []
    stack_pos: dict[Path, int] = {}
    edge_info: dict[tuple[Path, Path], tuple[int, str]] = {}
    reported_cycles: set[tuple[str, ...]] = set()
    violations: list[Violation] = []

    def _rel(p: Path) -> str:
        try:
            return p.relative_to(target_root).as_posix()
        except ValueError:
            return str(p)

    def dfs(u: Path) -> None:
        color[u] = GRAY
        stack_pos[u] = len(stack)
        stack.append(u)
        for v, line_no, spec in adj.get(u, ()):
            if v not in color:
                continue
            edge_info[(u, v)] = (line_no, spec)
            if color[v] == GRAY:
                cycle_nodes = stack[stack_pos[v]:] + [v]
                cycle_rels = [_rel(n) for n in cycle_nodes]
                # Canonicalize cycle rotation to avoid duplicate reports
                core = cycle_rels[:-1]
                min_i = min(range(len(core)), key=lambda i: core[i])
                canon = tuple(core[min_i:] + core[:min_i])
                if canon not in reported_cycles:
                    reported_cycles.add(canon)
                    chain = " -> ".join(cycle_rels)
                    violations.append(
                        Violation(
                            rule="DAG_NO_CYCLE",
                            file=_rel(u),
                            line=line_no,
                            specifier=spec,
                            message=f"Cyclic ES Module dependency detected: {chain}",
                        )
                    )
            elif color[v] == WHITE:
                dfs(v)
        stack.pop()
        stack_pos.pop(u, None)
        color[u] = BLACK

    for node in sorted(adj.keys()):
        if color[node] == WHITE:
            dfs(node)
    return violations


def check_directory(target_dir: Path) -> tuple[int, list[Violation]]:
    target_root = target_dir.expanduser().resolve()
    if not target_root.is_dir():
        raise FileNotFoundError(f"Target directory not found: {target_root}")

    importmap = load_importmap(target_root)
    files = iter_target_js_files(target_root)
    adj: dict[Path, list[tuple[Path, int, str]]] = {f: [] for f in files}
    violations: list[Violation] = []

    for src in files:
        rel_src = src.relative_to(target_root)
        src_domain, src_pkg = classify_module(rel_src)
        rel_src_str = rel_src.as_posix()

        for line_no, spec in extract_imports(src):
            resolved_file, dst_domain, dst_pkg = resolve_specifier(src, spec, target_root, importmap)

            # Rule 1: L0 (kits/world-sim) must NEVER import L1/L2/L3 kits, worlds/, or src/
            if src_domain == "kit" and src_pkg == L0_KIT:
                is_same_kit = dst_domain == "kit" and dst_pkg == L0_KIT
                if not is_same_kit:
                    violations.append(
                        Violation(
                            rule="L0_NO_UPWARD_DEP",
                            file=rel_src_str,
                            line=line_no,
                            specifier=spec,
                            message=(
                                f"L0 microkernel 'kits/{L0_KIT}' must not import "
                                f"'{spec}' ({dst_domain}:{dst_pkg})"
                            ),
                        )
                    )

            # Rule 2: L1 peer engine kits must NEVER import each other laterally
            if src_domain == "kit" and src_pkg in L1_PEER_KITS:
                if dst_domain == "kit" and dst_pkg in L1_PEER_KITS and dst_pkg != src_pkg:
                    violations.append(
                        Violation(
                            rule="L1_NO_LATERAL_DEP",
                            file=rel_src_str,
                            line=line_no,
                            specifier=spec,
                            message=(
                                f"Peer L1 kit 'kits/{src_pkg}' must not import peer L1 kit "
                                f"'kits/{dst_pkg}' directly (use L0 WorldContext/EventBus)"
                            ),
                        )
                    )

            # Build full file-level adjacency list for DAG cycle detection
            if resolved_file is not None and resolved_file in adj:
                adj[src].append((resolved_file, line_no, spec))

    # Rule 3: Strict DAG (zero cyclic dependencies)
    violations.extend(detect_cycles(adj, target_root))
    return len(files), violations


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Static ES Module dependency & DAG gate for Viz3D world-sim")
    parser.add_argument("target", help="Target directory containing kits/ and/or worlds/")
    parser.add_argument("--json", action="store_true", help="Output structured JSON report")
    args = parser.parse_args(argv)

    try:
        scanned_count, violations = check_directory(Path(args.target))
    except FileNotFoundError as exc:
        print(f"[ERROR] {exc}", file=sys.stderr)
        return 2

    if args.json:
        print(
            json.dumps(
                {
                    "target": str(Path(args.target).resolve()),
                    "scannedFiles": scanned_count,
                    "violationCount": len(violations),
                    "violations": [asdict(v) for v in violations],
                },
                ensure_ascii=False,
                indent=2,
            )
        )
    else:
        if not violations:
            print(
                f"[PASS] check_world_deps: scanned {scanned_count} ES module(s) under "
                f"{Path(args.target).resolve()} — 0 violations (DAG clean)"
            )
        else:
            print(
                f"[FAIL] check_world_deps: {len(violations)} violation(s) found across "
                f"{scanned_count} ES module(s):",
                file=sys.stderr,
            )
            for v in violations:
                print(f"  - [{v.rule}] {v.file}:{v.line} ({v.specifier}): {v.message}", file=sys.stderr)

    return 0 if not violations else 1


if __name__ == "__main__":
    sys.exit(main())
