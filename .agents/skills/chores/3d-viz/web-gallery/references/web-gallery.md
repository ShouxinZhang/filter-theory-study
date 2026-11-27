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
