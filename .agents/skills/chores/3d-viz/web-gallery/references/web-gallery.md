# L3 独立 Web 3D 资产图鉴、试玩宿主与 X Dark 联动细则

## 定位与解耦关系

`gallery.html`（`gallery_host.js`）与 `playtest.html`（`playtest_host.js`）构成四层正交架构的 Layer 3 极薄宿主：通过 `<script type="importmap">` 引用 Layer 1 `@viz3d/kit-*` 公共行为包，通过 `@viz3d/kit-registry` 读取 Layer 2 只读 `assets/registry.json`（兼容降级 `assets/manifest.json`），按需动态 `import()` 单资产自治的 `showcase.js` / `playtest.js`；试玩宿主同时按需只读挂载 Layer 4 `worlds/registry.json` 中的独立大世界（`IWorldMount`）。二者零打包构建、零具体资产硬编码。

## 与 `chores/frontend-style` 的正交协作

- **单一真源跨技能联动**：`scaffold_gallery.py` 直接从同级 `chores/frontend-style` 拷贝三项底座资产（`3d-viz` 内绝不冗余拷贝 SVG）：
  - `assets/themes/<theme>/tokens.css` → `<target>/styles/tokens.css`（默认 `x-dark` Lights Out 纯黑风，并追加 `3d-viz` 语义补充令牌）；
  - `assets/core/components.css` → `<target>/styles/components.css`（提供 `.fs-icon-btn`、`[data-fs-tooltip]`、`.fs-kbd` 等 L3 原子组件）；
  - `assets/icons/fs-icon.js` → `<target>/icons/fs-icon.js`（提供 ChatGPT Minimal 48 枚零构建 `<fs-icon>` 运行时）。
- **图标与纯图标导航悬浮提示铁律**（详见 [ChatGPT Minimal 图标与纯图标导航规范](../../../frontend-style/references/icons.md)）：
  - 3D 资产图鉴与试玩界面**严禁使用廉价 Unicode 箭头或几何字符**（禁止 `←`/`→`/`↑`/`↓`/`↗`/`△`/`⌃` 等），统一改用 `<fs-icon>` 矢量图标（如 `arrow-left`、`triangle-mesh`、`graph-nodes`、`sliders`、`chevron-up`、`chevron-right`、`play`、`search`、`close`、`reset`、`cube-3d`）。
  - 顶栏返回按钮与弹窗关闭按钮一律采用 `.fs-icon-btn` + `[data-fs-tooltip]` + `aria-label` 纯图标悬浮提示形态，严禁方向箭头与中文文字硬挤在同一按钮内。
- **零硬编码样式与脚本体检**：`styles/gallery.css`、`styles/playtest.css` 与 `styles/components.css` 严禁出现硬编码 `#hex`、`rgba()`、`border-radius: Npx` 或 `z-index: N`，生成目录须通过 `frontend_style.py lint --check-js <target-web-dir>` 0 违规门禁。

## 内置质检与动态挂载能力

- **左栏目录与检索**：按 `registry.json` / `manifest.json` 的 `categories` 与 `subcategory` 自动分组，支持中文名/ID/标签即时过滤与 `↑`/`↓` 键盘切换。
- **中央 360° 摄影棚与单资产展陈槽位**：按包围球自动对焦（适配 0.4 m 小道具至 50+ m 地标）、自适应刻度网格、可开关 **1.80 m 参考人偶**、三套光照预设（中性摄影棚 / 晴空日光 / 暗夜轮廓）、线框/包围盒/坐标轴/自动转盘；若资产在 `items/<cat>/<slug>/showcase.js` 提供 `IShowcaseActor`，宿主自动挂载并渲染其底栏快捷动作，切换资产时完整回收 GPU 显存与附加 DOM。
- **右侧契约体检面板**：实时统计三角面、顶点、网格、材质、纹理、精确长宽高与 `minY` 贴地徽章；支持点击场景节点树高亮/孤立单个子网格、展示 `sourceUrl` 来源链接与内置 `AnimationMixer` 动画片段播放器。
- **试玩微内核宿主（`playtest_host.js`）**：支持 URL 参数 `?asset=<id>&world=<worldId>` 与运行期无刷新切换独立大世界；对缺少 `entries.playtest` 的静态资产自动回退至 `createDefaultPlaytestActor(asset)`，保证全量图鉴资产零报错可进入检视。

## 组合模型检视与双向依赖 UI 契约

为根资产在 `asset.json`（`entries.composition`）或 `manifest.json`（`composition`）配置依赖清单路径；`build_registry.py --sync` 会自动扫描全部装配清单并向只读 `assets/registry.json` 写入 `dependsOn`、`usedBy` 与 `compositionMeta`（详见 [组合模型与双向依赖规范](../../asset-pipeline/references/composition.md)）。

- **双向入口点亮**：图鉴通过 `Boolean(entries.composition) || usedBy.length > 0` 决定是否显示 `#btn-composition`（「模型依赖图」按钮）。因此**叶子原子件即使没有自身 `composition.json`，只要被任意父装配体引用，同样点亮入口按钮**。
- **角色徽章与向上反查卡片**：目录列表与依赖弹窗头部依据 `compositionMeta.role`（`assembly` / `atomic_part` / `standalone`）显示总装/中层装配体/原子件徽章；弹窗顶部渲染「向上被复用（Used-By）」反向引用卡片条（含父资产名、复用次数 `×N` 与可选缩略图），点击任意卡片即可一键跳转至对应父装配体图鉴页。
- **原型树与可插拔预览特效**：图鉴通过 `@viz3d/kit-composition` 的 `CompositionGraph` 与 `registerPreviewFx()` / `runPreviewFx()` 展示原型树、反查全部使用位置并打开独立 3D 部件预览，无需在 `composition_panel.js` 硬编码任何具体资产逻辑。例如 `gallery.html?asset=house&part=living.sofa` 可直达沙发原型；`gallery_host.js` 会在 `composition.setAsset()` 之前等待该资产 `showcase.js` 完成模块级 `registerPreviewFx()` 注册。关闭弹窗后自动释放独立摄影棚与预览特效。

[资产清单与 v3.0.0 分片注册表规范](../../asset-pipeline/references/spec.md)

## 材质与贴图（检视 + `@viz3d/kit-materials` 实时换肤）

打开右侧「材质与贴图」，选择当前模型使用的材质即可查看材质球、基础色、粗糙度、金属度、透射、折射率和使用部件。选择贴图槽位可查看相应通道的缩略图、像素尺寸、色彩空间、UV 集及共用该图像的槽位。未绑定贴图时面板显示「纯参数材质」。

GLTFLoader 加载模型后，StudioViewer 按网格收集材质的引用关系，material_audit.js 按 Three.js 的 Texture.source 归并图像，保留每个槽位的采样器语义。例如同一张金属度／粗糙度图像在金属度槽读取 B，在粗糙度槽读取 G。材质球使用当前摄影棚的环境反射，展示加载器还原的基础材质。资产专用的展示效果可以继续放在各自的 showcase.js 中。

- **公共 PBR 材质库一键换肤**：当站点存在 `assets/materials/registry.json` 时，图鉴可接入 `@viz3d/kit-materials` 提供 160px Swatch 色卡选材、单槽位热替换（`applyMaterialOverride`）、五套幂等风格预设一键切换（`applyThemePreset`）、无损重置（`resetMaterialOverrides`）与 JSON 换肤配方导入导出（`exportMaterialOverrides` / `importMaterialOverrides`）。
- **切模型显存护栏**：在 `gallery_host.js` 切换当前资产、重加载模型或销毁页面前，必须先调用 `materialPanel.detachModel()`（内部执行 `resetMaterialOverrides(root)`）将模型恢复至原始私有材质，防止 `StudioViewer._clearCurrentModel()` 误释放全局共享单例纹理。

单个部件可在 `preview.views` 声明一组按钮，如 `[{"label":"成品"},{"label":"原画","fx":"example.ink"}]`。第一项为默认视图。图鉴在同一模型和相机上叠加所选项的已注册特效，切换前调用其清理回调。部件基础特效持续到离开部件。
