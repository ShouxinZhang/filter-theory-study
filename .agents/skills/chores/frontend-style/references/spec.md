# Frontend Style 四层正交架构规范

本子技能用于约束所有独立前端页面、交互工具、数据看板与 Canvas/游戏原型，确保**换一套视觉风格只改 L1 Tokens，零改动布局、原子组件与业务逻辑**。

## 1. 四层职责边界

| 层级 | 目录/文件 | 职责 | 禁止事项 |
| --- | --- | --- | --- |
| **L1 Design Tokens** | `assets/themes/<name>/tokens.css` + `meta.json` | 唯一的色值、表面、边框、圆角、字阶、阴影、层级与 Canvas 配色真源 | 不得混写组件类或布局选择器 |
| **L2 Layout Archetypes** | `assets/layouts/*.css` | 空间拓扑（Grid / Flex / Sticky / 响应式断点） | 禁止硬编码 `#hex`、`rgba()`、`border-radius: Npx`、`z-index: N`、字体名 |
| **L3 Atomic Components** | `assets/core/components.css` | 只消费 `var(--fs-*)` 的通用控件（按钮、卡片、胶囊、底部指示条 Tab、遮罩、代码行） | 同上，禁止任何视觉字面量 |
| **L4 Domain Assets & Renderer** | 项目自有的 `assets/`、`sim.js`、`renderer.js` + `assets/core/theme_bridge.js` | 几何/数据资产与纯业务逻辑彻底无色化；渲染器通过 `FrontendStyleTheme.readTokens()` 取色 | 禁止在 Sprite 定义、状态机或 Canvas 绘制函数中写死主题色 |

## 2. 令牌命名契约（`--fs-*`）

所有主题包必须实现以下核心变量，确保任何主题可无缝互换：

- **表面与交互**：`--fs-bg`、`--fs-bg-elevated`、`--fs-bg-subtle`、`--fs-bg-header`、`--fs-bg-scrim`、`--fs-hover`、`--fs-hover-accent`
- **边框与文本**：`--fs-border`、`--fs-border-strong`、`--fs-fg`、`--fs-fg-muted`、`--fs-fg-code`、`--fs-fg-inverse`
- **动作与状态**：`--fs-primary`、`--fs-primary-hover`、`--fs-primary-fg`、`--fs-accent`、`--fs-accent-hover`、`--fs-accent-fg`、`--fs-danger`、`--fs-danger-bg`、`--fs-success`、`--fs-warn`
- **形状与间距**：`--fs-r-sm`、`--fs-r-md`、`--fs-r-card`、`--fs-r-pill`、`--fs-gap-xs/sm/md/lg`、`--fs-pad-card`、`--fs-pad-btn-y/x`
- **排版与深度**：`--fs-font-sans`、`--fs-font-mono`、`--fs-text-xs/sm/md/lg/xl`、`--fs-shadow-card`、`--fs-shadow-pop`、`--fs-blur-header`、`--fs-blur-scrim`、`--fs-z-base/overlay/header/pop`、`--fs-t-fast`
- **跨介质 Canvas 桥接**：`--fs-canvas-bg`、`--fs-canvas-grid`、`--fs-canvas-star`、`--fs-canvas-fg`、`--fs-canvas-accent`、`--fs-canvas-enemy`、`--fs-canvas-danger`、`--fs-canvas-glow-blur`、`--fs-canvas-crt-default`

## 3. Canvas / 游戏资产解耦原则

1. **几何资产与皮肤分离**：像素点阵（`0/1` 矩阵）、SVG path、音频 MML 乐谱只描述结构与语义槽位（如 `role: "player" | "enemy" | "hazard"`），不携带 `#hex`。
2. **单一真源桥接**：渲染器启动时调用 `const theme = window.FrontendStyleTheme.readTokens()`，并通过 `watchTheme(next => ...)` 监听 `<html>` 主题切换，实现 DOM 与 Canvas 同步换肤。
3. **离线零依赖兼容**：静态页面优先按顺序通过 `<link>` 与 `<script defer>` 加载，避免 `file://` 下 ES Module 的 CORS 阻断。

## 4. 自动化护栏（`frontend_style.py lint`）

交付前对目标目录运行：

```bash
python3 .agents/skills/chores/frontend-style/scripts/frontend_style.py lint <target-dir> --check-js
```

规则：
- 扫描所有非 `*tokens*.css` 的样式文件，若发现 `#hex`、`rgba?(`、`border-radius: ...px`、`z-index: \d+` 立即报错并返回非零退出码。
- 传入 `--check-js` 时，同步扫描非 `theme_bridge.js` 与非数据文件的 JS，拦截残留的硬编码十六进制色值，确保 Canvas 渲染真正走令牌桥接。
