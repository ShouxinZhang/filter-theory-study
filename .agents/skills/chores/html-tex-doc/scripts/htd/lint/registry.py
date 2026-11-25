"""lint 规则注册表、数据模型与调度器。"""
from __future__ import annotations

from collections.abc import Callable, Iterable, Sequence
from dataclasses import dataclass
from pathlib import Path

from ..workspace import parse_frontmatter, read_paper_meta, resolve_in_src

RuleFn = Callable[[Path, str, str], list["Issue"]]


@dataclass(frozen=True)
class Issue:
    rule: str
    severity: str  # "error" | "warning"
    file: str
    line: int
    message: str
    fixable: bool = False

    def as_dict(self) -> dict[str, object]:
        return {
            "rule": self.rule,
            "severity": self.severity,
            "file": self.file,
            "line": self.line,
            "message": self.message,
            "fixable": self.fixable,
        }


@dataclass(frozen=True)
class RuleSpec:
    rule_id: str
    severity: str
    fixable: bool
    summary: str
    check: RuleFn


_REGISTRY: dict[str, RuleSpec] = {}


def register_rule(
    rule_id: str,
    *,
    severity: str = "warning",
    fixable: bool = False,
    summary: str = "",
) -> Callable[[RuleFn], RuleFn]:
    def deco(fn: RuleFn) -> RuleFn:
        _REGISTRY[rule_id] = RuleSpec(
            rule_id=rule_id,
            severity=severity,
            fixable=fixable,
            summary=summary,
            check=fn,
        )
        return fn

    return deco


def list_rules() -> list[RuleSpec]:
    return list(_REGISTRY.values())


def iter_markdown_files(src_dir: Path) -> list[tuple[str, Path]]:
    """按 main.md 的 include 顺序（含 main.md）或目录排序列出 Markdown 源文件。"""
    src_dir = src_dir.resolve()
    main_md = src_dir / "main.md"
    if main_md.is_file():
        out: list[tuple[str, Path]] = [("main.md", main_md)]
        seen: set[Path] = {main_md}
        _, body, _ = parse_frontmatter(main_md.read_text(encoding="utf-8"))
        for line in body.splitlines():
            s = line.strip()
            if s.startswith("<!--include ") and s.endswith("-->"):
                rel = s[len("<!--include ") : -3].strip()
                res = resolve_in_src(src_dir, rel)
                target = res[0] if isinstance(res, tuple) else res
                if target is not None and target.is_file() and target not in seen:
                    seen.add(target)
                    out.append((target.relative_to(src_dir).as_posix(), target))
        return out
    return [(p.name, p) for p in sorted(src_dir.glob("*.md"))]


def run_lint(
    src_dir: Path,
    *,
    lang: str | None = None,
    only: Iterable[str] | None = None,
    ignore: Iterable[str] | None = None,
    strict: bool = False,
) -> list[Issue]:
    """对单个项目 src_dir 运行所有已启用 lint 规则。"""
    src_dir = src_dir.resolve()
    if lang is None:
        lang = read_paper_meta(src_dir).lang or "zh"
    only_set = {r.strip() for r in only if r.strip()} if only else None
    ignore_set = {r.strip() for r in ignore if r.strip()} if ignore else set()

    specs = [
        sp
        for sp in _REGISTRY.values()
        if (only_set is None or sp.rule_id in only_set) and sp.rule_id not in ignore_set
    ]
    issues: list[Issue] = []
    for rel, path in iter_markdown_files(src_dir):
        text = path.read_text(encoding="utf-8")
        for sp in specs:
            for item in sp.check(path, text, lang):
                sev = "error" if (strict and item.severity == "warning") else item.severity
                issues.append(
                    Issue(
                        rule=item.rule,
                        severity=sev,
                        file=rel,
                        line=item.line,
                        message=item.message,
                        fixable=sp.fixable,
                    )
                )
    issues.sort(key=lambda x: (0 if x.severity == "error" else 1, x.file, x.line, x.rule))
    return issues


def format_issues(issues: Sequence[Issue], *, prefix: str = "") -> str:
    lines: list[str] = []
    for it in issues:
        tag = "ERR" if it.severity == "error" else "WARN"
        fix = " [fixable]" if it.fixable else ""
        loc = f"{prefix}{it.file}:{it.line}"
        lines.append(f"[{tag}] {loc} ({it.rule}){fix}: {it.message}")
    return "\n".join(lines)
