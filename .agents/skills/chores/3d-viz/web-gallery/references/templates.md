# 可复用模板索引

`assets/templates/` 收录了已从实战案例中提炼出的四层正交、零具体资产耦合模板，可通过 `viz3d.py scaffold-gallery` 一键实例化到任意目标工程：

- **`assets/templates/kits/`**：Layer 1 浏览器原生 ESM 公共行为包库（`importmap.json`、`README.md` 与 11 个 `@viz3d/kit-*` 包：`registry`、`camera-gta`、`locomotion-track`、`locomotion-wheel`、`turret-weapon`、`biped-parkour`、`uav-flight`、`tour-walkthrough`、`composition`、`anim-library`、`materials`）。
- **`assets/templates/gallery-x-dark/`**：Layer 3 基于 `chores/frontend-style` X Dark（Lights Out）的零硬编码图鉴与试玩宿主工作台：
  - `gallery.html` + `gallery.css` + `src/gallery/{gallery_host,composition_panel,composition_graph,studio_viewer,inspector_panel}.js`
  - `playtest.html` + `playtest.css` + `src/playtest/playtest_host.js`
  - 运行期由 `scaffold_gallery.py` 直接从单一真源 `chores/frontend-style` 注入 `styles/tokens.css`、`styles/components.css` 与 `icons/fs-icon.js`（不在 `3d-viz` 冗余拷贝 48 枚 SVG）。模板 HTML/JS 严禁廉价 Unicode 箭头/`△` 字符，导航返回与关闭按钮一律采用 `.fs-icon-btn` + `[data-fs-tooltip]`，详见 [ChatGPT Minimal 图标与纯图标导航规范](../../../frontend-style/references/icons.md)。
- **`assets/templates/core/`**：可选 L0 通用底座（`math.js`、`geometry.js`、`asset_registry.js`），通过 `--with-core` 拷贝。
- **`asset-pipeline/assets/templates/manifest.schema.json`**：`manifest.json` v2.0.0 最小合法起步模板；配合 `viz3d.py registry --web-dir <web> --bootstrap --sync` 生成 `items/` 分片与只读 `assets/registry.json` v3.0.0。

具体案例（如 `blender/assets/examples/jelly-cube/` 与 `hit-black-gold/`）保留于 `examples/` 作为造型与材质参考，不自动并入脚手架。
