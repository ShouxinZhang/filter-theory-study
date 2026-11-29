---
name: frontend-style
description: 分层解耦的前端风格体系（内置 X Dark 等主题令牌包、正交布局骨架、原子组件、48 枚 ChatGPT Minimal 图标库与 Canvas 令牌桥接），附脚手架、图标构建/图鉴与硬编码字面量自动体检 CLI。
---

# chores / frontend-style

面向 Web 页面、交互工具与 Canvas/游戏原型的四层正交前端风格子技能：严格隔离 **L1 Design Tokens（单一真源）→ L2 Layout Archetypes → L3 Atomic Components & Icons → L4 Domain Assets & Renderer**，确保换肤只改 L1，DOM、图标与 Canvas 同步生效。

## 速查

```bash
F=.agents/skills/chores/frontend-style/scripts/frontend_style.py

# 列出已安装主题包、布局骨架与 48 枚 ChatGPT Minimal 图标
python3 $F themes
python3 $F layouts
python3 $F icons list [--category navigation] [--json]

# 校验 SVG 真源并生成 manifest.json / sprite.svg / fs-icon.js；输出离线交互图鉴页
python3 $F icons build
python3 $F icons gallery -o <target-dir>

# 生成 4 层解耦前端脚手架（默认 X Dark + stage-drawer，含 icons/fs-icon.js）
python3 $F scaffold <target-dir> --theme x-dark --layout stage-drawer --title "My App"

# 派生新主题包 & 架构护栏体检（拦截非 tokens CSS / JS 硬编码字面量）
python3 $F init-theme <new-theme> --from x-dark
python3 $F lint <target-dir> [--check-js]
```

## 架构分层

- `assets/themes/<name>/`：L1 主题包（`tokens.css` + `meta.json`），当前内置 `x-dark`（X Lights Out 纯黑风）。
- `assets/layouts/`：L2 正交布局骨架（`stage-drawer.css`、`x-three-col.css`），纯空间拓扑、零视觉字面量。
- `assets/core/`：L3 原子组件（`components.css`，含 `.fs-icon-btn`、`[data-fs-tooltip]`、`.fs-kbd`）与跨介质桥接器（`theme_bridge.js`）。
- `assets/icons/`：48 枚 ChatGPT Minimal SVG 真源（`svg/*.svg`、`catalog.json`）及构建物（`manifest.json`、`sprite.svg`、`fs-icon.js`）。
- `scripts/frontend_style.py`：纯 Python 标准库 CLI，提供主题/布局/图标管理、脚手架、离线图鉴与静态门禁体检。

## 硬性约定

1. 非 `*tokens*.css` 文件严禁出现 `#hex`、`rgba?(`、`border-radius: Npx`、`z-index: N`；交付前须通过 `lint`。
2. **纯图标导航铁律**：返回/前进/上下切换/外链等方向箭头严禁与文字硬挤在同一按钮里，统一使用 `.fs-icon-btn` + `[data-fs-tooltip]`。
3. 游戏/可视化与 SVG 资产保持无色化（纯 `currentColor` 或语义槽位），由 L1 令牌或 `theme_bridge.js` 驱动配色。

## 参考

- [references/spec.md](references/spec.md): 四层正交规范、令牌命名契约、Canvas 桥接与 lint 规则。
- [references/icons.md](references/icons.md): ChatGPT Minimal 图标光学规范、纯图标+Hover Tooltip 铁律与插用速查。
- [references/themes/x-dark.md](references/themes/x-dark.md): X Dark (Lights Out) 视觉风格参考卡。
- [references/examples/blastar-x-dark.md](references/examples/blastar-x-dark.md): Blastar 1984 接入四层架构的示范蓝图。
