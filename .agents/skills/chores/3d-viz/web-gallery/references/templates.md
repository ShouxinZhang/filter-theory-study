# 可复用模板索引

`assets/templates/` 收录了已从实战案例中提炼出的零业务耦合模板，可通过 `viz3d.py scaffold-gallery` 一键实例化到任意目标工程：

- **`assets/templates/gallery-x-dark/`**：基于 `chores/frontend-style` X Dark（Lights Out）的独立 Web 3D 资产图鉴工作台（`gallery.html`、`gallery.css`、`src/gallery/{gallery_main,studio_viewer,inspector_panel}.js`）。
- **`assets/templates/core/`**：L0 前端通用底座（`math.js` 确定性随机与 ENU↔Y-up 变换、`geometry.js` 2D 几何判定、`asset_registry.js` 清单驱动 GLTF 缓存与 `loadAtomicGroup`）。
- **`assets/templates/manifest.schema.json`**：`manifest.json` v2.0.0 最小合法起步模板。

具体案例（如 `assets/examples/jelly-cube/` 与 `assets/examples/hit-black-gold/`）保留于 `examples/` 作为造型与材质参考，不自动并入脚手架。
