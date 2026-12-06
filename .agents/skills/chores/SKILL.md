---
name: chores
description: '杂务总入口: 硕士论文预审、查重与第三方匿名送审，本机运维、工具排障、Google Colab 远程 GPU/TPU 实验闭环（colab-run，默认 colab --auth adc + gdrive 零残留断点同步，colab-mcp 备选）、前端风格体系（frontend-style）、3D 可视化与资产工程（3d-viz）、透明音频与音乐图鉴（audio-lib）、Draw.io 双态架构图与图鉴素材库（drawio）、PDF 视觉 OCR 重建 TeX（pdf-tex-rebuild）、HTML+TeX 无页混合排版（html-tex-doc）与开发工具维护，按场景路由到对应子技能。'
---

# chores

按场景选择子技能, 先读对应 `SKILL.md`, 细则再按需查阅其 `references/`.

| 场景 | 子技能 | 入口 |
| --- | --- | --- |
| 硕士论文提交：预审和查重复制实名编译稿，第三方评阅生成匿名 PDF 与中文摘要。 | thesis-submission | [thesis-submission/SKILL.md](thesis-submission/SKILL.md) |
| 面向架构/流程/拓扑/论文框图的图鉴式 Draw.io 子技能：双态单源 .drawio.svg 引擎（外层 SVG + 内嵌可编辑 mxfile）、3 套主题令牌包、原生 mxlibrary 素材库、双态与溢出 lint 及 2x 无头 Chrome 视觉验收 CLI。 | drawio | [drawio/SKILL.md](drawio/SKILL.md) |
| 面向 Google Colab 远程 GPU/TPU 实验的全自动 bash 运维子技能：默认以 colab --auth adc 完成开机、上传、后台执行、孤儿会话接管与停机闭环，配合 gdrive 流式同步断点至 Google Drive（本机零残留）应对 12-24h 回收，并以 colab-mcp 作为交互式 Notebook 备选。 | colab-run | [colab-run/SKILL.md](colab-run/SKILL.md) |
| 分层解耦的前端风格体系（内置 X Dark 等主题令牌包、正交布局骨架、原子组件与 Canvas 令牌桥接），附脚手架生成与硬编码字面量自动体检 CLI。 | frontend-style | [frontend-style/SKILL.md](frontend-style/SKILL.md) |
| 无分页 HTML/受控 Markdown + TeX standalone 出图与算法的混合排版工作流，内置 import-tex/export-tex 毫秒级 TeX 双向互换与最小差异回写，支持可折叠目录、Web 双栏编辑器、全文搜索及 Ctrl+Click 双向高亮对齐。 | html-tex-doc | [html-tex-doc/SKILL.md](html-tex-doc/SKILL.md) |
| 从论文 PDF 视觉 OCR 逆向回溯可编辑 TeX 重建稿，抽取公式/图/表/算法锚点、恢复引用关系、自动裁图并生成 BibTeX。 | pdf-tex-rebuild | [pdf-tex-rebuild/SKILL.md](pdf-tex-rebuild/SKILL.md) |
| 融合 L1 Blender 运维/bpy 建模渲染（须先询问用户）、L2 原子 GLB 拆包与 manifest v2 契约校验、L3 复用 frontend-style X Dark 的独立 Web 3D 资产图鉴与 L4 零 GC 架构规范。 | 3d-viz | [3d-viz/SKILL.md](3d-viz/SKILL.md) |
| 透明音频与音乐图鉴（Audio Atlas）：面向 Agent 的分片契约（items/ + stems/ + recipe/ + banks/ + compositions/ → registry.json v1.0）与复用 frontend-style X Dark 的三栏波形扫听、分轨独奏试听与时频谱检视前端。 | audio-lib | [audio-lib/SKILL.md](audio-lib/SKILL.md) |
| Antigravity/agy 升级、LaTeX Workshop 构建失败、Codex 出现 Claude 对话或删除后侧栏仍显示 | dev-tool-maintenance | [dev-tool-maintenance/SKILL.md](dev-tool-maintenance/SKILL.md) |

## 目录

```text
chores/
├── SKILL.md                 # 本路由
├── thesis-submission/       # 预审与查重复制原稿，第三方匿名 PDF 和摘要构建
├── colab-run/               # Google Colab 远程 GPU/TPU 实验全自动 bash 运维（colab --auth adc + Drive 零残留同步 + colab-mcp 备选）
│   ├── SKILL.md
│   ├── references/          # playbook.md（G4/503 孤儿接管/Py3.13/EGL/12-24h 容灾/colab-mcp）
│   ├── scripts/             # colab_ops.py (adopt/status/sync-drive/restore-drive/stop)
│   └── tests/               # test_colab_ops.py
├── frontend-style/          # 四层解耦前端风格体系（X Dark 等主题包、布局骨架、原子组件、Canvas 桥接与 lint CLI）
│   ├── SKILL.md
│   ├── assets/              # themes/x-dark/, layouts/{stage-drawer,x-three-col}.css, core/{components.css,theme_bridge.js}
│   ├── references/          # spec.md, themes/x-dark.md, templates/, examples/blastar-x-dark.md
│   ├── scripts/             # frontend_style.py (themes/layouts/init-theme/scaffold/lint)
│   └── tests/               # test_frontend_style.py
├── html-tex-doc/            # 无分页 HTML/Markdown + TeX 混合排版、双向互换与双栏编辑工作流
│   ├── SKILL.md
│   ├── charts/              # 子技能：解耦数据绘图引擎（主题包、外置模板/图标与范例）
│   ├── references/          # spec.md, texsync.md, templates/{src,academic-md,tex-article}, examples/...
│   └── scripts/             # html_tex_doc.py (init/build/serve/import-tex/export-tex), htd/texsync/
├── pdf-tex-rebuild/         # PDF 视觉 OCR 逆向重建可编辑 TeX 工作流
├── 3d-viz/                  # 四层 3D 可视化子技能（L1 Blender 须先询问用户 + L2 原子 GLB 管线 + L3 X Dark 资产图鉴）
├── audio-lib/               # 透明音频与音乐图鉴子技能（items/stems/recipe/compositions 契约 + X Dark 波形扫听与分轨试听宿主）
├── drawio/                  # 图鉴式双态 .drawio.svg 子技能（3 套主题包 + 原生 mxlibrary 素材库 + lint/render/gallery CLI）
│   ├── SKILL.md
│   ├── assets/              # themes/{slate-light,x-dark,academic-mono}.json, stencils/{infra,agent,badges}.xml
│   ├── references/          # spec.md, templates/, examples/{manifest.json, layered-arch, plugin-kernel, pipeline-flow, paper-overview}
│   ├── scripts/             # drawio_lib.py (双态引擎), drawio_cli.py (themes/stencils/list/search/init/lint/render/gallery)
│   └── tests/               # test_drawio_skill.py
└── dev-tool-maintenance/    # 本机开发工具维护（agy-update / latex-workshop-build-fix / codex-imported-chats）
```
