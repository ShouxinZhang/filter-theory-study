---
name: web-gallery
description: 独立 Web 3D 资产图鉴与实时前端架构子技能：正交复用 chores/frontend-style X Dark 令牌生成零构建独立 3D 图鉴工作台，并提供 L0–L5 零 GC 前端底座模板。
---

# 3d-viz / web-gallery

在任意 Web 3D 项目中一键生成独立的 **X Dark（Lights Out）3D 资产图鉴与模型检视器**（`gallery.html`）及零业务耦合的 L0 公共底座（`math.js`、`geometry.js`、`asset_registry.js`），直接运行无需询问 Blender 授权。

对于组合资产，图鉴按资产条目的可选 `composition` 清单展示依赖、独立部件预览和全部使用位置。接入与深链见 [组合模型检视](references/web-gallery.md#组合模型检视)。

## 速查

```bash
W=.agents/skills/chores/3d-viz/web-gallery/scripts/scaffold_gallery.py
F=.agents/skills/chores/frontend-style/scripts/frontend_style.py

# 1. 在目标 Web 目录生成 X Dark 独立 3D 资产图鉴（含可选 L0 core/ 底座）
python3 $W <target-web-dir> --theme x-dark --with-core --title "My 3D Gallery"

# 2. 运行 frontend-style 架构护栏体检（确保非 tokens.css 零硬编码字面量）
python3 $F lint <target-web-dir>/styles
```

## 按需读取

| 主题 | 文档入口 |
| --- | --- |
| 独立 3D 资产图鉴功能与 X Dark 令牌联动 | [references/web-gallery.md](references/web-gallery.md) |
| L0–L5 零 GC 实时渲染分层架构规范 | [references/architecture.md](references/architecture.md) |
| 可复用模板清单（gallery-x-dark / core） | [references/templates.md](references/templates.md) |
| 深圳大学城 41 原子 GLB + X Dark 图鉴实战复盘 | [references/examples/utsz-atomic-gallery.md](references/examples/utsz-atomic-gallery.md) |
