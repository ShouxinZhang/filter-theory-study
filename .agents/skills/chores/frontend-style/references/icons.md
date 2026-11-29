# ChatGPT Minimal 图标库与纯图标悬浮提示规范

本技能内置一套 **48 枚 ChatGPT Minimal 风格** 矢量图标库，位于 `assets/icons/`，配合 L3 原子组件 `.fs-icon-btn` 与 `[data-fs-tooltip]` 使用，确保全仓库前端交互视觉克制、统一且零硬编码。

## 1. 光学与绘制规范（单一真源）

所有源图标位于 `assets/icons/svg/*.svg`，由 `assets/icons/catalog.json` 索引，强制满足以下参数：

| 参数 | 规范值 | 说明 |
| --- | --- | --- |
| `viewBox` | `0 0 24 24` | 统一 24px 逻辑画布，核心图形安全区 `3.5 .. 20.5` |
| `stroke-width` | `1.75` | 中性克制线宽，兼顾 `14px / 16px / 18px / 24px / 32px` 清晰度 |
| `stroke-linecap` / `stroke-linejoin` | `round` / `round` | 柔和圆端与圆角折点，消除尖锐锯齿感 |
| `stroke` / `fill` | `currentColor` / `none` | 100% 跟随父级 `color` 令牌换肤；仅 `info/warning/error` 提示圆点允许 `fill="currentColor" stroke="none"` |
| 硬编码色值 / `<style>` | **严禁** | 不允许 `#hex`、`rgb()`、`hsl()`、内联 `style` 与 `<script>` |

## 2. 导航交互设计铁律（必守）

> **返回、前进、上下切换、外链等方向箭头严禁与中文文字硬挤在同一颗按钮里**（禁止 `← 主模拟器`、`进入试玩 →` 这类拼接写法）。

- **标准做法**：一律使用 **纯图标按钮（`.fs-icon-btn`）+ 悬停/聚焦悬浮提示（`[data-fs-tooltip]`）+ 屏幕阅读器标签（`aria-label`）**。
- **支持变体**：
  - 尺寸：`.fs-icon-btn--sm`（`30px`）、默认 `md`（`36px`）、`.fs-icon-btn--lg`（`42px`）
  - 形状：默认圆角矩形（`--fs-r-md`）、`.fs-icon-btn--round`（全圆 `--fs-r-pill`，推荐用于顶栏返回/主前进按钮）
  - 视觉层级：默认描边（`outline`）、`.fs-icon-btn--ghost`（透明次级操作）、`.fs-icon-btn--solid`（白底黑字主动作）、`.fs-icon-btn--accent`（强调蓝）
- **悬浮提示属性**：
  - `data-fs-tooltip="返回主模拟器"`：提示文案，纯 CSS `::after` 渲染，零 JS 依赖，100% 消费 `--fs-*-tooltip` 令牌。
  - `data-fs-tooltip-pos="bottom | top | left | right"`：弹出方位（默认 `bottom`，适配吸顶顶栏防止顶部裁切）。
  - `.is-tooltip-open`：可控常显类，用于演示、教学或 2x 截图回归验证。
- **键帽组件 `.fs-kbd`**：支持嵌套单个小号箭头图标（如 `<kbd class="fs-kbd"><fs-icon name="arrow-up" size="12"></fs-icon></kbd>`）或短快捷键（`P` / `V` / `Space`）。

```html
<!-- 规范示范：顶栏纯图标返回 + 上下切换 + 进入试玩 -->
<a class="fs-icon-btn fs-icon-btn--round" href="../index.html"
   data-fs-tooltip="返回主模拟器" data-fs-tooltip-pos="bottom" aria-label="返回主模拟器">
  <fs-icon name="arrow-left" size="18"></fs-icon>
</a>

<div class="fs-icon-group">
  <button class="fs-icon-btn fs-icon-btn--ghost" type="button"
          data-fs-tooltip="上一个模型" data-fs-tooltip-pos="bottom" aria-label="上一个模型">
    <fs-icon name="arrow-up" size="18"></fs-icon>
  </button>
  <button class="fs-icon-btn fs-icon-btn--ghost" type="button"
          data-fs-tooltip="下一个模型" data-fs-tooltip-pos="bottom" aria-label="下一个模型">
    <fs-icon name="arrow-down" size="18"></fs-icon>
  </button>
</div>

<a class="fs-icon-btn fs-icon-btn--round fs-icon-btn--solid" href="./play.html"
   data-fs-tooltip="进入试玩" data-fs-tooltip-pos="bottom" aria-label="进入试玩">
  <fs-icon name="arrow-right" size="18"></fs-icon>
</a>
```

## 3. 三种零构建插用方式

### 方式 A：`<fs-icon>` 自定义元素（推荐，零 `innerHTML`）

引入 `icons/fs-icon.js` 后直接在 HTML 使用（HTTP 静态服务直接 `<script type="module">`）：

```html
<script type="module" src="./icons/fs-icon.js"></script>
<fs-icon name="arrow-left" size="18" stroke-width="1.75"></fs-icon>
```

### 方式 B：JS 模块函数 `createIcon` / `getIconSvg` / `listIcons`

```js
import { createIcon, getIconSvg, listIcons } from "./icons/fs-icon.js";

const svgEl = createIcon("cube-3d", { size: 20, label: "3D 模型" });
container.appendChild(svgEl);

const rawSvg = getIconSvg("arrow-right", { size: 18 });
console.log("可用图标数：", listIcons().length);
```

### 方式 C：SVG 雪碧图 `sprite.svg`

适合零 JS 页面或内联 `<svg style="display:none">` 场景（注意：`file://` 协议下外部 `<use href="./sprite.svg#...">` 可能被浏览器 CORS 拦截，本地离线直开推荐直接内联雪碧图或使用图鉴页的数据载体模式）：

```html
<svg class="fs-icon" width="18" height="18" viewBox="0 0 24 24"
     fill="none" stroke="currentColor" stroke-width="1.75"
     stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">
  <use href="./icons/sprite.svg#fs-icon-arrow-left"></use>
</svg>
```

## 4. CLI 速查

```bash
F=.agents/skills/chores/frontend-style/scripts/frontend_style.py

# 校验 48 枚 SVG 真源并确定性生成 manifest.json / sprite.svg / fs-icon.js
python3 $F icons build

# 列出全部图标或按分类筛选（支持 --json）
python3 $F icons list
python3 $F icons list --category navigation
python3 $F icons list --json

# 生成 X Dark 离线交互式图标图鉴页（含纯图标导航 + Hover Tooltip 示范区，支持 ?demo-tooltips=1）
python3 $F icons gallery -o /tmp/icon-gallery
```

## 5. 6 大类 48 枚图标索引

- **导航与方向 `navigation` (10，全部 `navIconOnly`)**：`arrow-left`、`arrow-right`、`arrow-up`、`arrow-down`、`arrow-up-right`、`chevron-left`、`chevron-right`、`chevron-up`、`chevron-down`、`external-link`
- **常用操作 `actions` (10)**：`search`、`close`、`check`、`plus`、`minus`、`copy`、`refresh`、`download`、`trash`、`edit`
- **媒体与播放 `media` (6)**：`play`、`pause`、`reset`、`volume-on`、`volume-off`、`fullscreen`
- **3D / 仿真 / 工程 `spatial` (10)**：`cube-3d`、`triangle-mesh`、`layers`、`wireframe`、`camera`、`crosshair`、`globe`、`compass`、`ruler`、`graph-nodes`
- **界面与面板 `interface` (6)**：`sliders`、`sidebar-left`、`sidebar-right`、`sun`、`moon`、`grid`
- **状态与反馈 `status` (6)**：`info`、`warning`、`error`、`sparkle`、`lock`、`unlock`
