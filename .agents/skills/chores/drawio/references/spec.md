# `chores/drawio` 规范细则

本文档定义 `chores/drawio` 的双态 `.drawio.svg` 格式契约、主题令牌 Schema、原生 `<mxlibrary>` 素材库格式、中文/英文防溢出估算、引擎 API 与 2x 无头 Chrome 视觉验收门禁。

---

## 1. 双态单源 `.drawio.svg` 契约

Draw.io（diagrams.net / VS Code Draw.io Integration）原生支持将 `<mxfile>` 编码写入 SVG 根节点 `content` 属性，同时保留外层 SVG 1.1 作为静态预览层：

```xml
<?xml version="1.0" encoding="UTF-8"?>
<svg xmlns="http://www.w3.org/2000/svg" version="1.1"
     width="1600px" height="1000px" viewBox="0 0 1600 1000"
     content="&lt;mxfile ...&gt;...&lt;/mxfile&gt;">
  <!-- 外层高颜值 SVG 1.1 -->
</svg>
```

### 强制要求
1. **显式画布底板**：必须在 SVG 最底层绘制全幅 `<rect x="0" y="0" width="W" height="H" fill="<canvas.bg>"/>`，避免在暗色 Markdown 预览中出现透明底黑字不可读问题。
2. **1:1 节点与边对齐**：`drawio_lib.py` 为每个外层元素组写入 `data-cell-id="<id>"` 与 `data-role="node|edge|banner"`，同时在内嵌 `<mxGraphModel>` 中生成同 ID 的 `<mxCell>`（子节点自动转换为相对父容器的 `x/y` 坐标，连线自动携带 `source`/`target` 与正交折点 `<Array as="points">`）。
3. **XML 合法性与无悬空引用**：外层 SVG 与解码后的内嵌 `<mxfile>` 均须通过 `xml.etree.ElementTree.fromstring` 校验；必须包含基础根单元格 `id="0"` 与 `id="1"`，不得存在重复 ID 或悬空 `source`/`target`。

---

## 2. 主题令牌包（`assets/themes/*.json`）

内置 3 套主题包：

| 主题名 | 模式 | 适用场景 | 视觉特征 |
| --- | --- | --- | --- |
| `slate-light` | `light` | 工程架构、系统模块依赖、技术评审 | `#F8FAFC` 清爽底板、柔和语义泳道色、轻阴影、石板灰高对比排版 |
| `x-dark` | `dark` | 暗色汇报、对齐 `frontend-style` X Dark 页面 | `#000000` 纯黑底板、`#16181C` 浮层、`#1D9BF0` 蓝、`#F4212E` 红、零阴影 |
| `academic-mono` | `print` | 科研论文方法总览、期刊/LaTeX 印刷 | `#FFFFFF` 底板、黑白灰主阶、极克制的石板蓝 `#2C5282` 与砖红 `#9B2C2C`、零阴影 |

每套主题均包含统一字段：
- `canvas`: `bg`, `accent_bar`, `accent_bar_height`, `title_color`, `subtitle_color`, `border_color`, `divider_color`, `legend_fill`, `legend_text`, `legend_muted`, `label_bg`, `label_border`, `label_text`
- `fonts`: `sans`（含 `"PingFang SC", "Noto Sans CJK SC", "Microsoft YaHei", "Inter", sans-serif` 中文字体回退）、`mono`、`serif`
- `radii`: `lane`, `group`, `card`, `pill`, `badge`
- `shadows`: `enabled`, `card_*`, `lane_*`
- `edges`: `solid`, `subtle`, `async`（别名 `fetch`）, `danger`（别名 `debt`）, `success`, `wall`
- `palettes`: 9 组语义色 `indigo`, `teal`, `blue`, `amber`, `slate`, `purple`, `emerald`, `danger`, `neutral`，每组均含 `fill`, `card_fill`, `stroke`, `stroke_soft`, `header_fill`, `header_text`, `title`, `text`, `muted`。

---

## 3. 原生 Draw.io `<mxlibrary>` 素材库（`assets/stencils/*.xml`）

### 文件格式规范
严格遵循 draw.io 官方自定义图形库格式：

```xml
<mxlibrary>
[
  {
    "xml": "&lt;mxGraphModel&gt;&lt;root&gt;&lt;mxCell id=&quot;0&quot;/&gt;&lt;mxCell id=&quot;1&quot; parent=&quot;0&quot;/&gt;&lt;mxCell id=&quot;2&quot; .../&gt;&lt;/root&gt;&lt;/mxGraphModel&gt;",
    "w": 200,
    "h": 68,
    "aspect": "fixed",
    "title": "service-module | 服务模块"
  }
]
</mxlibrary>
```

> 注意：`<mxlibrary>` 文本内容是经过 XML 字符实体转义的 JSON 数组，每项含 `xml`、`w`、`h`、`aspect`、`title` 五个标准字段；`xml` 为未压缩的合法 `<mxGraphModel>`，可直接被 VS Code Draw.io 插件（菜单「文件 → 打开库」）与 diagrams.net 加载拖拽，同时被 `drawio_lib.load_stencils()` 解析并实例化。

### 内置 3 套库（22 个图元）
- `infra.xml`（8）：`service-module`, `microkernel`, `database`, `message-queue`, `browser-client`, `local-cli`, `gpu-node`, `external-mount`
- `agent.xml`（8）：`coordinator`, `subagent`, `skill-router`, `mcp-server`, `tool-node`, `session-memory`, `human-gate`, `visual-qa`
- `badges.xml`（6）：`pain-badge`, `fault-wall`, `contract-pill`, `status-badge`, `swimlane-header`, `legend-bar`

---

## 4. `drawio_lib.py` 核心 API 速查

```python
from drawio_lib import Diagram, CornerBadge, load_theme, load_stencils, validate_drawio_svg

d = Diagram(width=1600, height=1000, title="主标题", subtitle="副标题",
            theme="slate-light", page_name="Architecture",
            corner_badge={"badge_text": "核心原则", "lines": ["行1", "行2"], "palette": "indigo"})
```

常用原语：
- `d.add_swimlane(id, x, y, w, h, title, subtitle="", palette="indigo", header_style="pill"|"bar", ...)`
- `d.add_group(id, x, y, w, h, title, subtitle="", palette="slate", parent="1", dashed=False, badge_text="", ...)`
- `d.add_card(id, x, y, w, h, title, lines=[...], palette="neutral", parent="1", accent_stripe=False, status_tag="", badge_text="", mono_title=False, fill_mode="card"|"tint", ...)`
- `d.add_pill(id, x, y, w, h, text, palette="blue", solid=False, ...)`
- `d.add_badge(id, x, y, w, h, text, palette="danger", ...)`
- `d.add_fault_wall(id, x, y, h, w=100, title="零共享", lines=[...], badge_text="", top_y=..., bottom_y=...)`
- `d.add_stencil(id, "infra/database", x, y, w=None, h=None, title=..., lines=[...], palette=None, parent="1")`
- `d.add_edge(id, source=None, target=None, points=None, waypoints=None, kind="solid"|"subtle"|"async"|"danger"|"success"|"wall", label="", label_pos=None, arrow_end=True, arrow_start=False, source_side=None, target_side=None)`
- `d.add_legend(items=[{"kind": "solid", "label": "..."}], x=46, y=None, w=None, h=48, title="图例说明")`
- `d.check_overflows()` / `d.render_drawio_svg()` / `d.save(path)`

---

## 5. 防溢出估算与布局间距规则

1. **中英文混合字宽估算**（`estimate_text_width`）：
   - CJK 全角字符按 `1.02 * font_size` 估算；
   - 等宽字体 ASCII 按 `0.62 * font_size`，比例字体大写按 `0.66 * font_size`、小写/数字按 `0.56 * font_size`、窄字符（`i l I 1 . , : ; /`）按 `0.34 * font_size`。
2. **安全留白建议**：
   - 卡片内文字左右总留白至少 `20px`（带左侧色条时至少 `24px`）；
   - 泳道间垂直走廊至少 `44px~72px`（需要放跨层连线与中点胶囊时建议 `>= 64px`）；
   - 避免单行中文标题/正文超过卡片可用宽度的 92%，超长文案优先拆分为 `lines` 多行或适当放宽卡片。
3. **自动门禁**：`drawio_cli.py lint` 默认将任何超宽溢出视为 FAIL（返回非零退出码）。

---

## 6. 无头 Chrome 2x 视觉验收流程

1. 先运行逻辑与双态校验：
   ```bash
   python3 .agents/skills/chores/drawio/scripts/drawio_cli.py lint <target.drawio.svg>
   ```
2. 再渲染 2x PNG（输出至 `.agents/.tmp/task/.../outputs/renders/`，不要提交进 git）：
   ```bash
   python3 .agents/skills/chores/drawio/scripts/drawio_cli.py render <target.drawio.svg> -o <preview.png> --scale 2
   ```
   `render` 自动解析 SVG `viewBox` 设置精确 `--window-size`，并以 `--force-device-scale-factor=2` 无头截图，确保 100% 满幅无白边裁切。
3. 使用 `read_file` 打开 `<preview.png>` 逐项核查：标题与副标题无撞边、所有中英文卡片无截断、连线路径与胶囊标签无压字、底部图例条无溢出。

---

## 7. 静态图鉴页数据注入协议（供 `gallery.html.tmpl` 使用）

`drawio_cli.py gallery -o <output_dir>` 读取 `references/examples/manifest.json`、`assets/themes/*.json` 与 `assets/stencils/*.xml`，将完整 JSON 注入 `references/templates/gallery.html.tmpl` 的 `/*__GALLERY_DATA__*/` 占位符，生成自包含 `<output_dir>/index.html`（同时复制一份裸 SVG 至 `<output_dir>/diagrams/<id>.drawio.svg`），支持直接 `file://` 打开零跨域预览。

注入对象结构 `window.__DRAWIO_GALLERY_DATA__`：
- `title`: 页面标题
- `skill_path`: 技能仓库相对路径
- `examples`: `[{id, title, category, theme, description, tags, svg_repo_path, script_repo_path, local_svg, width, height, mx_vertices, mx_edges, svg_inline}]`
- `themes`: `[{name, display_name, mode, description, canvas, palettes, path}]`
- `stencils`: `[{library, path, count, items: [{slug, full_id, title, w, h, shape, fill, stroke}]}]`
