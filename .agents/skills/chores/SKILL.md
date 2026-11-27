---
name: chores
description: '杂务总入口: 本机运维、工具排障、前端风格体系、3D 可视化与资产工程、PDF 视觉 OCR 重建 TeX 与无分页混合排版，包含四层解耦前端风格与 X Dark 主题脚手架（frontend-style）、融合 Blender 运维建模（须先询问用户）与原子 GLB 管线/X Dark Web 3D 资产图鉴的 3D 可视化子技能（3d-viz）、HTML+TeX 无页混合文档构建（html-tex-doc）、PDF 视觉 OCR 逆向重建 TeX（pdf-tex-rebuild）、开发工具维护，按场景路由到对应子技能。'
---

# chores

按场景选择子技能, 先读对应 `SKILL.md`, 细则再按需查阅其 `references/`.

| 场景 | 子技能 | 入口 |
| --- | --- | --- |
| 分层解耦的前端风格体系（内置 X Dark 等主题令牌包、正交布局骨架、原子组件与 Canvas 令牌桥接），附脚手架生成与硬编码字面量自动体检 CLI。 | frontend-style | [frontend-style/SKILL.md](frontend-style/SKILL.md) |
| 无分页 HTML/受控 Markdown + TeX standalone 出图与算法的混合排版工作流，内置 import-tex/export-tex 毫秒级 TeX 双向互换与最小差异回写，支持可折叠目录、Web 双栏编辑器、全文搜索及 Ctrl+Click 双向高亮对齐。 | html-tex-doc | [html-tex-doc/SKILL.md](html-tex-doc/SKILL.md) |
| 从论文 PDF 视觉 OCR 逆向回溯可编辑 TeX 重建稿，抽取公式/图/表/算法锚点、恢复引用关系、自动裁图并生成 BibTeX。 | pdf-tex-rebuild | [pdf-tex-rebuild/SKILL.md](pdf-tex-rebuild/SKILL.md) |
| 融合 L1 Blender 运维/bpy 建模渲染（须先询问用户）、L2 原子 GLB 拆包与 manifest v2 契约校验、L3 复用 frontend-style X Dark 的独立 Web 3D 资产图鉴与 L4 零 GC 架构规范。 | 3d-viz | [3d-viz/SKILL.md](3d-viz/SKILL.md) |
| Antigravity/agy 升级、LaTeX Workshop 构建失败、Codex 出现 Claude 对话或删除后侧栏仍显示 | dev-tool-maintenance | [dev-tool-maintenance/SKILL.md](dev-tool-maintenance/SKILL.md) |

## 目录

```text
chores/
├── SKILL.md                 # 本路由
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
└── dev-tool-maintenance/    # 本机开发工具维护（agy-update / latex-workshop-build-fix / codex-imported-chats）
```
