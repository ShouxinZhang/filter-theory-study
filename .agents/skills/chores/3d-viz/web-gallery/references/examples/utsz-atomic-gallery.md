# 实战案例：深圳大学城 41 份原子 GLB 与 X Dark 独立 3D 图鉴

本案例记录了 `2026-11-22_11-11_heavy-uav-urban-flight-sim` 工程从 43,748 行扁平代码重构为四层原子化资产与独立图鉴的完整范式；全部 41 份原子 `.glb`、40 份脚本与 13 份渲染图已统一挂载于 gitignore 外置资产仓 `.agents/assets/3d-viz/`（不入 Git）。

## 架构演进指标

- **资产原子化**：将 14 份粗粒度合包（共 27.52 MB、312,385 三角面）无损拆分为 **41 份单物种/单道具原子 `.glb`**（覆盖 `vehicles` 1 份、`campus` 21 份、`mountain` 17 份、`combat` 2 份），配套 **40 份单物种原子 Blender `.py`** 与 `manifest.json` v2.0.0。
- **前端五层解耦**：消除 27 处重复几何/随机函数与 15 处硬编码路径，将 2,450 行单体 `app.js` 拆解为 9 个 L0–L5 模块（入口 `main.js` 202 行），33/33 JS 零循环依赖、主循环零每帧 GC、L0/L1 支持纯 Node 无头物理回归。
- **独立 X Dark 图鉴**：落地 `gallery.html` + `src/gallery/{gallery_main,studio_viewer,inspector_panel}.js`，通过 `frontend_style.py lint` 0 违规，双页面（`gallery.html` 与 `?mode=ut`）在浏览器端 41/41 GLB `200 OK`、0 报错通过。

## 复用方式

新建任意 3D 项目时，直接执行脚手架即可复用同一套图鉴与 L0 底座：

```bash
python3 .agents/skills/chores/3d-viz/scripts/viz3d.py scaffold-gallery <target-web> --theme x-dark --with-core
```
