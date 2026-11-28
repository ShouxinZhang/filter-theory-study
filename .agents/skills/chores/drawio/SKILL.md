---
name: chores-drawio
description: 面向系统架构、微内核拓扑、实验流水线与科研论文框图的图鉴式 Draw.io 子技能：双态单源 .drawio.svg 引擎（外层 SVG 1.1 + 内嵌可编辑 mxfile）、3 套主题令牌包、原生 mxlibrary 素材库、双态与中文溢出 lint、2x 无头 Chrome 渲染验收及静态 HTML 图鉴页 CLI。
---

# chores / drawio

与 `chores/html-tex-doc/charts`（科研数据曲线图）正交互补：本技能专攻**系统架构图、模块依赖图、流程流水线、状态拓扑与论文方法总览框图**，全部产出为双态单源 `.drawio.svg`（Markdown/浏览器高保真直显 + VS Code Draw.io / diagrams.net 原生拖拽编辑）。

## 速查 CLI

```bash
D=.agents/skills/chores/drawio/scripts/drawio_cli.py

# 查看主题令牌包与原生 <mxlibrary> 素材库
python3 $D themes
python3 $D stencils

# 检索与复用图鉴范例，或初始化新图脚本脚手架
python3 $D list
python3 $D search <keyword>
python3 $D init <out_script.py> --theme slate-light [--example layered-arch]

# 校验双态 XML 一致性、文本溢出、素材库与 manifest
python3 $D lint <path_or_dir> --check-stencils --check-manifest

# 无头 Chrome 2x 高分 PNG 视觉验收渲染
python3 $D render <diagram.drawio.svg> -o <preview.png> --scale 2

# 生成自包含静态 HTML 图鉴页（含范例、主题与素材库）
python3 $D gallery -o <output_dir>
```

## 硬性规范与验收门禁

1. **双态单源契约**：所有架构图统一输出 `.drawio.svg`，外层为带显式背景底板的 SVG 1.1，根 `<svg content="...">` 内嵌 HTML 转义后的等价 `<mxfile>`，每个节点与连线携带 `data-cell-id` 与内嵌 `mxCell` 1:1 严格对齐。
2. **零第三方依赖**：引擎 `scripts/drawio_lib.py` 与 `scripts/drawio_cli.py` 仅使用 Python 标准库，零外部 MCP 依赖。
3. **人机共用素材库**：`assets/stencils/{infra,agent,badges}.xml` 严格遵守 draw.io 官方 `<mxlibrary>` 格式，人类可在 VS Code Draw.io 中「打开库」直接拖拽，Agent 可通过 `Diagram.add_stencil()` 编程调用。
4. **防溢出与 2x 视觉复核**：交付前必须通过 `drawio_cli.py lint`（0 错误、0 文本溢出告警），并用 `drawio_cli.py render --scale 2` 输出 PNG 后以 `read_file` 目视确认中英文无截断、连线无撞字。
5. **轻重资产分离**：轻量文本资产（`.drawio.svg`、主题 JSON、`<mxlibrary>` XML、Python 脚本）入 git；高分辨率 PNG 验收图与临时图鉴 HTML 落盘于 `.agents/.tmp/task/.../outputs/`（gitignored）。

## 目录分层

- `assets/themes/`：3 套语义令牌包（`slate-light`、`x-dark`、`academic-mono`）。
- `assets/stencils/`：3 套原生 draw.io `<mxlibrary>` 素材库（`infra.xml`、`agent.xml`、`badges.xml`）。
- `scripts/`：双态生成与校验引擎 `drawio_lib.py`、统一入口 `drawio_cli.py`。
- `references/examples/`：范例图鉴与 `manifest.json` 总索引。
- `references/templates/`：新图脚手架 `diagram_script.py.tmpl` 与 X Dark 静态图鉴页模板 `gallery.{html,css}.tmpl`。
- `tests/`：双态一致性、`<mxlibrary>` 合法性、溢出检测与 CLI 冒烟单测。

## 参考

- [references/spec.md](references/spec.md): 双态 `.drawio.svg` 格式契约、主题令牌 Schema、`<mxlibrary>` 规范、`drawio_lib.py` API、防溢出估算与 Chrome 2x 验收细则。
- [references/templates/diagram_script.py.tmpl](references/templates/diagram_script.py.tmpl): 新建架构图脚本标准脚手架。
