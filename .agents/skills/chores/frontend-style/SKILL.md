---
name: frontend-style
description: 分层解耦的前端风格体系（内置 X Dark 等主题令牌包、正交布局骨架、原子组件与 Canvas 令牌桥接），附脚手架生成与硬编码字面量自动体检 CLI。
---

# chores / frontend-style

面向 Web 页面、交互工具与 Canvas/游戏原型的四层正交前端风格子技能：严格隔离 **L1 Design Tokens（单一真源）→ L2 Layout Archetypes → L3 Atomic Components → L4 Domain Assets & Renderer**，确保换肤只改 L1，DOM 与 Canvas 同步生效。

## 速查

```bash
F=.agents/skills/chores/frontend-style/scripts/frontend_style.py

# 列出已安装主题包与布局骨架
python3 $F themes
python3 $F layouts

# 为新项目生成 4 层解耦前端脚手架（默认 X Dark + stage-drawer，支持 file:// 直开）
python3 $F scaffold <target-dir> --theme x-dark --layout stage-drawer --title "My App"

# 基于现有主题派生新主题包（落盘到 assets/themes/<name>/）
python3 $F init-theme <new-theme> --from x-dark

# 架构护栏体检：拦截非 tokens CSS 与（可选）JS 渲染器中的硬编码色值/圆角/层级
python3 $F lint <target-dir> [--check-js]
```

## 架构分层

- `assets/themes/<name>/`：L1 主题包（`tokens.css` + `meta.json`），当前内置 `x-dark`（X Lights Out 纯黑风）。
- `assets/layouts/`：L2 正交布局骨架（`stage-drawer.css`、`x-three-col.css`），纯空间拓扑、零视觉字面量。
- `assets/core/`：L3 原子组件（`components.css`）与 L1→L4 跨介质桥接器（`theme_bridge.js`，供 Canvas/SVG 读取 `--fs-canvas-*`）。
- `scripts/frontend_style.py`：纯 Python 标准库 CLI，提供主题/布局枚举、脚手架生成与静态门禁体检。

## 硬性约定

1. 非 `*tokens*.css` 文件严禁出现 `#hex`、`rgba?(`、`border-radius: Npx`、`z-index: N`；交付前须通过 `lint`。
2. 游戏/可视化资产（如 Sprite `0/1` 位图、SVG 路径）与状态机逻辑保持无色化，颜色与发光参数统一由 `theme_bridge.js` 从 L1 读取。

## 参考

- [references/spec.md](references/spec.md): 四层正交规范、令牌命名契约、Canvas 桥接与 lint 规则。
- [references/themes/x-dark.md](references/themes/x-dark.md): X Dark (Lights Out) 视觉风格参考卡。
- [references/examples/blastar-x-dark.md](references/examples/blastar-x-dark.md): Blastar 1984 接入四层架构的示范蓝图。
