"""html-tex-doc 模块化 lint 与机械化修复子包。"""
from __future__ import annotations

from . import rules_style as _rules_style  # noqa: F401  注册版式/规范规则
from . import rules_syntax as _rules_syntax  # noqa: F401  注册语法强阻断规则
from .fixer import fix_markdown_text, fix_project
from .registry import Issue, RuleSpec, format_issues, iter_markdown_files, list_rules, register_rule, run_lint

__all__ = [
    "Issue",
    "RuleSpec",
    "fix_markdown_text",
    "fix_project",
    "format_issues",
    "iter_markdown_files",
    "list_rules",
    "register_rule",
    "run_lint",
]
