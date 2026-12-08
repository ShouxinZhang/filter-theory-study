#!/usr/bin/env python3
"""Zero-dependency Rust code hygiene mechanical scanner.

Checks:
  1. Max brace `{}` nesting depth inside functions (default <= 6)
  2. Max lines per function (default <= 80)
  3. Max lines per file (default <= 600)
  4. Zero `Color32::from_*` outside `tokens.rs`

Usage:
  python3 .agents/prompts/scripts/check_rust_hygiene.py <src_dir>
  python3 .agents/prompts/scripts/check_rust_hygiene.py <src_dir> --max-depth 6 --max-fn-lines 80 --max-file-lines 600 --json
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from dataclasses import asdict, dataclass
from pathlib import Path

FN_DECL_RE = re.compile(
    r"^\s*(?:pub(?:\([^)]*\))?\s+)?(?:async\s+)?(?:unsafe\s+)?(?:const\s+)?fn\s+([A-Za-z_][A-Za-z0-9_]*)\b"
)
COLOR_LITERAL_RE = re.compile(r"\bColor32::from_[A-Za-z0-9_]+\b")
CFG_TEST_RE = re.compile(r"^\s*#\[\s*cfg\s*\(\s*test\s*\)\s*\]")


@dataclass
class Violation:
    rule: str
    file: str
    line: int
    value: int
    limit: int
    detail: str


def strip_rust_comments_and_strings(text: str) -> list[str]:
    """Return line-aligned code with comments and string/char literals blanked out."""
    out: list[str] = []
    n = len(text)
    i = 0
    block_comment_depth = 0
    in_string = False
    in_raw_hashes: int | None = None

    while i < n:
        ch = text[i]
        nxt = text[i + 1] if i + 1 < n else ""

        if block_comment_depth > 0:
            if ch == "/" and nxt == "*":
                block_comment_depth += 1
                out.append("  ")
                i += 2
            elif ch == "*" and nxt == "/":
                block_comment_depth -= 1
                out.append("  ")
                i += 2
            else:
                out.append("\n" if ch == "\n" else " ")
                i += 1
            continue

        if in_raw_hashes is not None:
            if ch == '"':
                hashes = 0
                j = i + 1
                while hashes < in_raw_hashes and j < n and text[j] == "#":
                    hashes += 1
                    j += 1
                if hashes == in_raw_hashes:
                    out.append(" " * (1 + hashes))
                    i = j
                    in_raw_hashes = None
                    continue
            out.append("\n" if ch == "\n" else " ")
            i += 1
            continue

        if in_string:
            if ch == "\\" and i + 1 < n:
                out.append(" " if nxt != "\n" else "\n")
                i += 2
            elif ch == '"':
                out.append(" ")
                in_string = False
                i += 1
            else:
                out.append("\n" if ch == "\n" else " ")
                i += 1
            continue

        # Line comment
        if ch == "/" and nxt == "/":
            while i < n and text[i] != "\n":
                out.append(" ")
                i += 1
            continue

        # Block comment
        if ch == "/" and nxt == "*":
            block_comment_depth = 1
            out.append("  ")
            i += 2
            continue

        # Raw string r#"..."# / br#"..."#
        if ch in ("r", "b"):
            k = i + 1
            if ch == "b" and k < n and text[k] == "r":
                k += 1
            if ch == "r" or (ch == "b" and k > i + 1):
                h_start = k
                while k < n and text[k] == "#":
                    k += 1
                if k < n and text[k] == '"':
                    in_raw_hashes = k - h_start
                    out.append(" " * (k - i + 1))
                    i = k + 1
                    continue

        # Regular string
        if ch == '"':
            in_string = True
            out.append(" ")
            i += 1
            continue

        # Char literal like '{' or '\n' (avoid lifetimes like 'a)
        if ch == "'" and i + 2 < n:
            if text[i + 1] == "\\" and i + 3 < n and text[i + 3] == "'":
                out.append("    ")
                i += 4
                continue
            if text[i + 1] != "'" and text[i + 2] == "'":
                out.append("   ")
                i += 3
                continue

        out.append(ch)
        i += 1

    return "".join(out).splitlines()


def scan_file(
    path: Path,
    root: Path,
    max_depth: int,
    max_fn_lines: int,
    max_file_lines: int,
    check_color: bool,
    skip_tests: bool,
) -> list[Violation]:
    violations: list[Violation] = []
    rel = str(path.relative_to(root))
    raw_text = path.read_text(encoding="utf-8", errors="replace")
    raw_lines = raw_text.splitlines()
    clean_lines = strip_rust_comments_and_strings(raw_text)

    # Locate #[cfg(test)] cutoff if requested
    prod_end = len(raw_lines)
    if skip_tests:
        for idx, line in enumerate(raw_lines):
            if CFG_TEST_RE.match(line):
                prod_end = idx
                break

    if prod_end > max_file_lines:
        violations.append(
            Violation(
                rule="max_file_lines",
                file=rel,
                line=1,
                value=prod_end,
                limit=max_file_lines,
                detail=f"production lines {prod_end} > {max_file_lines}",
            )
        )

    # Color32::from_* check outside tokens.rs
    if check_color and path.name != "tokens.rs":
        for idx, line in enumerate(clean_lines[:prod_end], 1):
            m = COLOR_LITERAL_RE.search(line)
            if m:
                violations.append(
                    Violation(
                        rule="no_raw_color",
                        file=rel,
                        line=idx,
                        value=1,
                        limit=0,
                        detail=f"disallowed `{m.group(0)}` outside tokens.rs",
                    )
                )

    # Track functions and brace nesting depth relative to each function body
    brace_depth = 0
    pending_fn: tuple[str, int, int] | None = None  # (name, start_line, base_depth)
    active_fn: dict | None = None

    for idx, line in enumerate(clean_lines[:prod_end], 1):
        if pending_fn is None and active_fn is None:
            m = FN_DECL_RE.match(line)
            if m:
                pending_fn = (m.group(1), idx, brace_depth)

        for ch in line:
            if ch == "{":
                brace_depth += 1
                if pending_fn is not None and active_fn is None:
                    fn_name, start_line, base_depth = pending_fn
                    active_fn = {
                        "name": fn_name,
                        "start_line": start_line,
                        "base_depth": base_depth,
                        "max_rel_depth": 1,
                        "max_depth_line": idx,
                    }
                    pending_fn = None
                elif active_fn is not None:
                    rel_depth = brace_depth - active_fn["base_depth"]
                    if rel_depth > active_fn["max_rel_depth"]:
                        active_fn["max_rel_depth"] = rel_depth
                        active_fn["max_depth_line"] = idx
            elif ch == "}":
                brace_depth = max(0, brace_depth - 1)
                if active_fn is not None and brace_depth == active_fn["base_depth"]:
                    fn_len = idx - active_fn["start_line"] + 1
                    if fn_len > max_fn_lines:
                        violations.append(
                            Violation(
                                rule="max_fn_lines",
                                file=rel,
                                line=active_fn["start_line"],
                                value=fn_len,
                                limit=max_fn_lines,
                                detail=f"fn `{active_fn['name']}` has {fn_len} lines > {max_fn_lines}",
                            )
                        )
                    if active_fn["max_rel_depth"] > max_depth:
                        violations.append(
                            Violation(
                                rule="max_brace_depth",
                                file=rel,
                                line=active_fn["max_depth_line"],
                                value=active_fn["max_rel_depth"],
                                limit=max_depth,
                                detail=f"fn `{active_fn['name']}` reaches brace depth {active_fn['max_rel_depth']} > {max_depth}",
                            )
                        )
                    active_fn = None
            elif ch == ";" and pending_fn is not None and active_fn is None:
                # Trait method declaration without body
                pending_fn = None

    return violations


def main() -> int:
    ap = argparse.ArgumentParser(description="Rust 代码卫生机械扫描器（嵌套深度/函数行数/文件行数/裸色）")
    ap.add_argument("target", type=Path, help="要扫描的 Rust crate 目录或 src/ 目录")
    ap.add_argument("--max-depth", type=int, default=6, help="单函数最大 {} 嵌套深度 (默认 6)")
    ap.add_argument("--max-fn-lines", type=int, default=80, help="单函数最大行数 (默认 80)")
    ap.add_argument("--max-file-lines", type=int, default=600, help="单文件最大生产代码行数 (默认 600)")
    ap.add_argument("--no-color-check", action="store_true", help="跳过 tokens.rs 外裸色检查")
    ap.add_argument("--include-tests", action="store_true", help="将 #[cfg(test)] 模块计入行数与深度")
    ap.add_argument("--json", action="store_true", help="以 JSON 输出扫描报告")
    args = ap.parse_args()

    root = args.target.resolve()
    if not root.exists():
        print(f"error: path not found: {root}", file=sys.stderr)
        return 2

    rs_files = sorted(
        p for p in (root.rglob("*.rs") if root.is_dir() else [root])
        if "target" not in p.parts
    )
    all_violations: list[Violation] = []
    for path in rs_files:
        all_violations.extend(
            scan_file(
                path=path,
                root=root if root.is_dir() else root.parent,
                max_depth=args.max_depth,
                max_fn_lines=args.max_fn_lines,
                max_file_lines=args.max_file_lines,
                check_color=not args.no_color_check,
                skip_tests=not args.include_tests,
            )
        )

    if args.json:
        print(
            json.dumps(
                {
                    "scanned_files": len(rs_files),
                    "violation_count": len(all_violations),
                    "violations": [asdict(v) for v in all_violations],
                },
                ensure_ascii=False,
                indent=2,
            )
        )
    else:
        print(f"Scanned {len(rs_files)} Rust files under {root}")
        if not all_violations:
            print("PASS: 0 hygiene violations")
        else:
            by_rule: dict[str, int] = {}
            for v in all_violations:
                by_rule[v.rule] = by_rule.get(v.rule, 0) + 1
                print(f"  [{v.rule}] {v.file}:{v.line} — {v.detail}")
            summary = ", ".join(f"{k}={c}" for k, c in sorted(by_rule.items()))
            print(f"FOUND {len(all_violations)} violations ({summary})")

    return 1 if all_violations else 0


if __name__ == "__main__":
    sys.exit(main())
