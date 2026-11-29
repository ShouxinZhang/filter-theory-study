---
name: web-gallery
description: 独立 Web 3D 资产图鉴、试玩宿主与四层正交前端架构子技能：正交复用 chores/frontend-style X Dark 令牌，一键生成零构建、零硬编码的 gallery_host/playtest_host 与 @viz3d/kit-* 原生 ESM 行为包库。
---

# 3d-viz / web-gallery

在任意 Web 3D 项目中一键生成基于**四层正交架构**的 **X Dark（Lights Out）3D 资产图鉴宿主**（`gallery.html` + `gallery_host.js`）、**试玩微内核宿主**（`playtest.html` + `playtest_host.js`）、10 个浏览器原生 `importmap` **`@viz3d/kit-*` 行为包**（`kits/`，含独立骨骼动画库 `@viz3d/kit-anim-library`）及可选 L0 `core/` 底座，直接运行无需 Blender 授权。

组合资产通过 `@viz3d/kit-composition` 的 `CompositionGraph` 与可插拔 `registerPreviewFx()` 展示依赖、独立部件预览与全部使用位置。详见 [组合模型检视](references/web-gallery.md#组合模型检视)。

## 速查

```bash
W=.agents/skills/chores/3d-viz/web-gallery/scripts/scaffold_gallery.py
F=.agents/skills/chores/frontend-style/scripts/frontend_style.py

# 1. 一键生成 X Dark 四层正交图鉴/试玩宿主 + kits/ 行为包库（自动注入 frontend-style tokens/components/fs-icon）
python3 $W <target-web-dir> --theme x-dark --with-core --title "My 3D Gallery"

# 2. 运行 frontend-style 架构护栏体检（确保非 tokens.css 与 JS 零硬编码字面量）
python3 $F lint --check-js <target-web-dir>
```

## 按需读取

| 主题 | 文档入口 |
| --- | --- |
| 四层正交架构（kits / shards / thin hosts / IWorldMount）与 L0–L5 守则 | [references/architecture.md](references/architecture.md) |
| 独立 3D 资产图鉴、试玩宿主与 X Dark 令牌联动 | [references/web-gallery.md](references/web-gallery.md) |
| 可复用模板清单（kits / gallery-x-dark / core） | [references/templates.md](references/templates.md) |
| 深圳大学城 41 原子 GLB + X Dark 图鉴实战复盘 | [references/examples/utsz-atomic-gallery.md](references/examples/utsz-atomic-gallery.md) |
