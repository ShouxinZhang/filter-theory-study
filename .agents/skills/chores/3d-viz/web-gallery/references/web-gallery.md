# L3 独立 Web 3D 资产图鉴与 X Dark 联动细则

## 定位与解耦关系

`gallery.html` 是独立于主仿真页面的 3D 资产盘点与质检工作台，与主场景共享 `vendor/`（离线 Three.js）与 `assets/manifest.json`，但完全不加载主场景物理或业务图层，也不引入重型前端打包工具。

## 与 `chores/frontend-style` 的正交协作

- 样式严格遵守 `frontend-style` 四层护栏：所有色值、圆角、阴影、层级全部收敛在 `styles/tokens.css`（由 `scaffold_gallery.py` 从 `chores/frontend-style/assets/themes/<theme>/tokens.css` 自动生成，默认 `x-dark` Lights Out 纯黑风）。
- `styles/gallery.css` 严禁出现硬编码 `#hex`、`rgba()`、`border-radius: Npx` 或 `z-index: N`，必须通过 `viz3d.py lint <web>/styles` 零违规门禁。

## 内置质检能力

- **左栏目录与检索**：按 `manifest.json` 的 `categories` 与 `subcategory` 自动分组，支持中文名/ID/标签即时过滤与 `↑`/`↓` 键盘切换。
- **中央 360° 摄影棚**：按包围球自动对焦（适配 0.4 m 小道具至 50+ m 地标）、自适应刻度网格、可开关 **1.80 m 参考人偶**、三套光照预设（中性摄影棚 / 晴空日光 / 暗夜轮廓）、线框/包围盒/坐标轴/自动转盘，切换资产时完整回收 GPU 显存。
- **右侧契约体检面板**：实时统计三角面、顶点、网格、材质、纹理、精确长宽高与 `minY` 贴地徽章；支持点击场景节点树高亮/孤立单个子网格；内置 `AnimationMixer` 动画片段播放器（支持后续骨骼蒙皮 GLB 直接试播）。


## 组合模型检视

为根资产在 `manifest.json` 的条目添加 `composition`，其值是相对此 manifest 的 JSON 路径。图鉴在用户打开「模型依赖图」或直达部件时读取该文件，使用稳定部件 ID 连接原型。节点的 `children` 按实际放置列出每个引用。路径和数量由图索引计算，带相同原型 ID 的部件可出现在多个父装配和多个位置。

根装配默认展示可点开的依赖关系。点击子件后能切换到独立摄影棚旋转和缩放，或继续查看下一级组成。输入名称或 ID 可搜索全部原型，展开「使用位置」后可选取一条具体的引用路径。带 `thumbnail` 的节点在依赖图中显示模型缩略图。图鉴会保留背景模型、机位、分层和选中状态；关闭部件弹窗后释放独立摄影棚。

例如 `gallery.html?asset=house&part=living.sofa` 可直达沙发原型。资产导出方给出整件 GLB，或给出 GLB 和一个原始 glTF 节点名。多基元节点和名称中的空格均由加载器的 glTF 索引定位。带动画的独立文件可沿用摄影棚自带的片段播放，单节点预览展示该部件的几何。引用文件以组合清单所在目录为基准解析。

[资产清单与校验约定](../../asset-pipeline/references/spec.md)
