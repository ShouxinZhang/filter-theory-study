# L3 独立 Web 3D 资产图鉴、试玩宿主与 X Dark 联动细则

## 定位与解耦关系

`gallery.html`（`gallery_host.js`）与 `playtest.html`（`playtest_host.js`）构成四层正交架构的 Layer 3 极薄宿主：通过 `<script type="importmap">` 引用 Layer 1 `@viz3d/kit-*` 公共行为包，通过 `@viz3d/kit-registry` 读取 Layer 2 只读 `assets/registry.json`（兼容降级 `assets/manifest.json`），按需动态 `import()` 单资产自治的 `showcase.js` / `playtest.js`；试玩宿主同时按需只读挂载 Layer 4 `worlds/registry.json` 中的独立大世界（`IWorldMount`）。二者零打包构建、零具体资产硬编码。

## 与 `chores/frontend-style` 的正交协作

- 样式严格遵守 `frontend-style` 四层护栏：所有色值、圆角、阴影、层级全部收敛在 `styles/tokens.css`（由 `scaffold_gallery.py` 从 `chores/frontend-style/assets/themes/<theme>/tokens.css` 自动生成，默认 `x-dark` Lights Out 纯黑风）。
- `styles/gallery.css` 与 `styles/playtest.css` 严禁出现硬编码 `#hex`、`rgba()`、`border-radius: Npx` 或 `z-index: N`，必须通过 `viz3d.py lint <web>/styles` 零违规门禁。

## 内置质检与动态挂载能力

- **左栏目录与检索**：按 `registry.json` / `manifest.json` 的 `categories` 与 `subcategory` 自动分组，支持中文名/ID/标签即时过滤与 `↑`/`↓` 键盘切换。
- **中央 360° 摄影棚与单资产展陈槽位**：按包围球自动对焦（适配 0.4 m 小道具至 50+ m 地标）、自适应刻度网格、可开关 **1.80 m 参考人偶**、三套光照预设（中性摄影棚 / 晴空日光 / 暗夜轮廓）、线框/包围盒/坐标轴/自动转盘；若资产在 `items/<cat>/<slug>/showcase.js` 提供 `IShowcaseActor`，宿主自动挂载并渲染其底栏快捷动作，切换资产时完整回收 GPU 显存与附加 DOM。
- **右侧契约体检面板**：实时统计三角面、顶点、网格、材质、纹理、精确长宽高与 `minY` 贴地徽章；支持点击场景节点树高亮/孤立单个子网格、展示 `sourceUrl` 来源链接与内置 `AnimationMixer` 动画片段播放器。
- **试玩微内核宿主（`playtest_host.js`）**：支持 URL 参数 `?asset=<id>&world=<worldId>` 与运行期无刷新切换独立大世界；对缺少 `entries.playtest` 的静态资产自动回退至 `createDefaultPlaytestActor(asset)`，保证全量图鉴资产零报错可进入检视。

## 组合模型检视

为根资产在 `asset.json`（`entries.composition`）或 `manifest.json`（`composition`）配置依赖清单路径。图鉴通过 `@viz3d/kit-composition` 的 `CompositionGraph` 与可插拔特效注册表 `registerPreviewFx()` / `runPreviewFx()` 展示原型树、反查全部使用位置并打开独立 3D 部件预览，无需在 `composition_panel.js` 中硬编码任何具体资产逻辑。

例如 `gallery.html?asset=house&part=living.sofa` 可直达沙发原型；`gallery_host.js` 会在 `composition.setAsset()` 之前预先等待该资产 `showcase.js` 完成模块级 `registerPreviewFx()` 注册。关闭弹窗后自动释放独立摄影棚与预览特效。

[资产清单与 v3.0.0 分片注册表规范](../../asset-pipeline/references/spec.md)
