# 公共 PBR 材质库契约（`viz3d.material-registry/1.0`）

为彻底消除多栋建筑/多件原子 GLB 重复内嵌相同 PBR 贴图导致的体积与显存膨胀，并实现**图鉴单槽位热换肤**与**大世界全建筑一键换肤**，Web 3D 工程将高频复用的标准化 PBR 材质与无缝贴图统一沉淀于 `<web-dir>/assets/materials/`，由 `@viz3d/kit-materials` 单例池共享加载。

## 目录结构与磁盘预算

```text
<web-dir>/assets/materials/
├── registry.json                      # 公共材质与主题预设注册表（schema: "viz3d.material-registry/1.0"）
├── textures/
│   └── <material-id>/
│       ├── basecolor.webp             # 512×512 无缝平铺，sRGB (SRGBColorSpace)
│       ├── normal.webp                # 512×512 切线空间法线，线性 (NoColorSpace)
│       └── orm.webp                   # 512×512 通道打包 ORM，线性 (NoColorSpace)
└── swatches/
    └── <material-id>.webp             # 160×160 GGX 光追材质球预览图（UI 色卡用）
```

- **通道与纹理规范**：
  - `basecolor.webp`：512×512 无缝平铺（Seamless Tileable），WebP 压缩，`SRGBColorSpace`；`flipY = false`、`RepeatWrapping`。
  - `normal.webp`：512×512 OpenGL 切线空间法线（`+Y` 向上），`NoColorSpace`。
  - `orm.webp`：512×512 线性贴图（`NoColorSpace`），严格遵循 glTF 2.0 通道打包约定：**R = Ambient Occlusion（AO）、G = Roughness、B = Metalness**；运行时 `aoMap`、`roughnessMap`、`metalnessMap` 必须**复用同一份 `THREE.Texture` 实例**，零重复解码。
  - `swatches/<id>.webp`：160×160 离线 GGX 光追渲染的物理材质球缩略图，供图鉴右侧换肤面板与大世界风格栏直接呈现真实高光/微表面质感。
- **体积目标**：40+ 套全套 PBR 材质（约 126 张 512px WebP + 42 张 160px Swatch + `registry.json`）总磁盘体积控制在 **`<= 5 MB`**（实战基准：42 套材质实测 3.6 MB）。

## `assets/materials/registry.json` Schema v1

```json
{
  "version": 1,
  "schema": "viz3d.material-registry/1.0",
  "revision": "b6d19b485d3e",
  "generatedAt": "2026-12-01T13:35:38Z",
  "textureResolution": 512,
  "swatchResolution": 160,
  "materialCount": 42,
  "categories": [
    { "id": "facade", "label": "建筑立面与铺装", "order": 1 },
    { "id": "roof", "label": "屋面瓦片与地坪", "order": 2 },
    { "id": "wood_stone", "label": "木石与自然地表", "order": 3 },
    { "id": "metal_tech", "label": "现代金属与奢华饰面", "order": 4 },
    { "id": "military_industrial", "label": "军工装甲与重工橡胶", "order": 5 },
    { "id": "glass", "label": "建筑幕墙玻璃", "order": 6 },
    { "id": "emissive", "label": "建筑夜光与发光", "order": 7 }
  ],
  "materials": {
    "stone_travertine_white": {
      "id": "stone_travertine_white",
      "label": "暖白石灰华洞石",
      "description": "哑光暖米白石灰华洞石大板与细腻天然孔隙拼缝",
      "category": "facade",
      "legacyNames": ["stone_travertine_white", "Mat_Travertine", "Mat_InteriorPlaster"],
      "pbr": {
        "color": "#ffffff",
        "previewColor": "#b9b09f",
        "roughness": 1.0,
        "metalness": 1.0,
        "meanRoughness": 0.682,
        "meanMetalness": 0.0,
        "opacity": 1.0,
        "transparent": false,
        "emissive": "#000000",
        "emissiveIntensity": 0.0,
        "envMapIntensity": 0.95,
        "normalScale": 0.95,
        "ior": 1.5
      },
      "maps": {
        "basecolor": "textures/stone_travertine_white/basecolor.webp",
        "normal": "textures/stone_travertine_white/normal.webp",
        "orm": "textures/stone_travertine_white/orm.webp"
      },
      "swatch": "swatches/stone_travertine_white.webp",
      "repeat": [1.0, 1.0],
      "isGlass": false,
      "isEmissive": false
    }
  },
  "presets": {
    "default_classic": { "id": "default_classic", "label": "原版典藏", "isReset": true, "skipEmissive": true },
    "obsidian_gold": { "id": "obsidian_gold", "label": "黑金轻奢现代", "isReset": false, "skipEmissive": true, "categoryMap": {}, "materialMap": {}, "keywordRules": [] }
  }
}
```

### 核心字段契约

| 字段 | 语义 |
| --- | --- |
| `schema` | 固定为 `"viz3d.material-registry/1.0"` |
| `revision` | 材质库内容指纹（12 位 hex 哈希）；同时参与 `@viz3d/kit-materials` 材质池 `cacheKey` 与大世界 IndexedDB 预合批缓存键，材质库更新时自动失效旧缓存 |
| `materials.<id>.pbr` | 当存在 `orm.webp` 时 `roughness` 与 `metalness` 设为 `1.0`（作为乘子让贴图 G/B 通道生效），真实均值记录在 `meanRoughness` / `meanMetalness` 供 UI 展示 |
| `materials.<id>.legacyNames` | 兼容历史 GLB 材质名的别名列表（大小写不敏感）。运行时匹配顺序：`userData.viz3dMaterialId` 显式绑定 → 精确/别名匹配 → 剥离 Blender `.001` 与 `_uv0.55` 后缀后再匹配 → 标准 ID 子串回退 |
| `isGlass` / `isEmissive` | 控制玻璃双面渲染（`DoubleSide`、`depthWrite: false`）与夜光自发光通道保护（如 `WindowGlow_*`），非透明建筑壳默认 `shadowSide = THREE.FrontSide` 防自阴影痤疮 |

## 五套风格预设规范（`presets`）

每个预设由三层递进映射构成（**幂等执行**，始终基于模型出厂原始快照映射，不叠加前一次换肤结果）：

1. **`materialMap`**（最高优先级）：精确 `materialId` 或旧材质名到目标共享 `materialId` 的一对一覆盖；
2. **`keywordRules`**（次优先级）：针对未精确命中的历史材质名执行正则关键字匹配（`[{ pattern, target }]`），同时受有机/特殊材质白名单保护（水体、草叶、地毯、织物、屏幕画面不被误刷）；
3. **`categoryMap`**（兜底）：按槽位推断的分类（`facade`/`roof`/`wood_stone`/`metal_tech`/`military_industrial`/`glass`）统一替换。

标准五套预设组合示例：
- `default_classic`（`isReset: true`）：一键无损还原模型出厂默认 PBR 材质；
- `obsidian_gold`：黑金轻奢现代（黑金大理石 + 香槟金 + 暗影反光幕墙）；
- `white_jade_palace`：汉白玉宫廷（雪白汉白玉 + 翡翠琉璃瓦 + 24K 亮金）；
- `imperial_crimson`：盛世紫禁（朱砂红墙 + 明黄琉璃瓦 + 青砖台基）；
- `tactical_stealth`：军工战地哑光（橄榄绿战术漆 + 舰灰装甲 + 隐身炭黑）。

> 若 `skipEmissive: true`（默认），所有夜光/灯效槽位（如 `WindowGlow_*`）默认保持原状，仅当 `materialMap` 显式指定目标夜光色温（如 `WindowGlow_TechCyan -> WindowGlow_AmberGold`）时才切换，确保大世界昼夜灯光系统契约不被破坏。

## 离线烘焙与缓存失效联动

- 程序化烘焙脚本在重新生成 `textures/`、`swatches/` 与 `registry.json` 时，必须基于全部材质定义与贴图文件哈希计算新的 `revision` 字段；
- 下游运行时（图鉴 `@viz3d/kit-materials` 与大世界 IndexedDB 预合批缓存）将 `materials.revision` 拼入缓存指纹，实现「改材质库即刻热生效、零手动清缓存」。
