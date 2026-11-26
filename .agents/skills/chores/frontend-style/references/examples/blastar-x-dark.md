# 案例映射：Blastar 1984 接入四层前端风格架构

本例说明如何把一个包含 DOM HUD、侧栏源码对照与 Canvas 2D 游戏循环的应用，严格落入 `frontend-style` 四层体系，使未来切换任意主题（如 `x-dark` ↔ 极简纸张 / 复古绿磷 CRT）只需替换 `00_tokens.css`。

## 1. 目录映射

```text
outputs/web/
├── index.html             # 语义结构，按顺序加载 L1 -> L2 -> L3 -> L4
├── css/
│   ├── 00_tokens.css      # L1: 直接拷贝 assets/themes/x-dark/tokens.css
│   ├── 10_layout.css      # L2: 直接拷贝 assets/layouts/stage-drawer.css
│   └── 20_components.css  # L3: 直接拷贝 assets/core/components.css (+ 极少业务特化类，零字面量)
└── js/
    ├── theme_bridge.js    # L1->L4 桥接器（拷贝自 assets/core/theme_bridge.js）
    ├── source_data.js     # L4 纯数据：1984 BASIC 165 行源码与区段表
    ├── sprite_shapes.js   # L4 纯几何：5 组 8x8 0/1 位图矩阵 + role 槽位（零颜色字段）
    ├── audio.js           # L4 纯音频：Web Audio API + MML 演奏器
    ├── sim.js             # L4 纯仿真：玩家/货船/氢弹/得分状态机（零 DOM / Canvas 依赖）
    └── renderer.js        # L4 渲染适配：readTokens() 读取 theme.canvas.* 绘制背景/精灵/光束
```

## 2. 精灵去色示范

```js
// L4 纯几何资产：只声明 role，不写任何 #hex
const SPRITE_SHAPES = {
  player:    { role: "fg",     rows: ["10011001", "..."] },
  freighter: { role: "enemy",  rows: ["00011000", "..."] },
  bomb:      { role: "accent", rows: ["00000000", "..."] },
  rocket:    { role: "danger", rows: ["00000000", "..."] },
};

// L4 渲染器：实时从 L1 令牌取色与发光强度
const theme = window.FrontendStyleTheme.readTokens();
const color = theme.canvas[SPRITE_SHAPES[key].role];
ctx.shadowBlur = theme.canvas.glowBlur;
```

## 3. 验收命令

```bash
S=.agents/skills/chores/frontend-style/scripts/frontend_style.py
python3 $S lint outputs/web --check-js
```
