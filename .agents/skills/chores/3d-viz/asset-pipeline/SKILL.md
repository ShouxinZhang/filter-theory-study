---
name: asset-pipeline
description: 单物种原子 GLB 资产管线、v3.0.0 分片注册表（含双向依赖）、公共 PBR 材质库与独立纯骨骼动画库子技能：提供 JSON 规格无损拆包、manifest v2 校验、items/ 分片聚合 registry v3.0.0、组合模型 DAG 校验、公共材质注册表契约及 animations/ 独立 .anim.glb 管线。
---

# 3d-viz / asset-pipeline

将多物种合包 GLB 沉淀为单物种原子 `.glb`，以 `manifest.json` v2.0.0 校验资产契约，以 `items/<cat>/<slug>/` 分片聚合只读 `registry.json` v3.0.0（自动生成双向 `dependsOn` / `usedBy` / `compositionMeta` 索引）；统一以 `assets/materials/registry.json`（`viz3d.material-registry/1.0`）托管公共 PBR 材质库，并以 `animations/<rig-id>/clips/*.anim.glb` 导出/重定向及聚合只读 `animations/registry.json`（`viz3d.anim-registry/1.0`）。

## 速查

```bash
P=.agents/skills/chores/3d-viz/asset-pipeline/scripts

# 1. 校验默认挂载仓 .agents/assets/3d-viz/（或指定自定义 --manifest）
python3 $P/manifest_sync.py [--manifest <web>/assets/manifest.json]

# 2. 初始化单资产分片目录并聚合只读 assets/registry.json (v3.0.0，含双向 dependsOn/usedBy)
python3 $P/build_registry.py --web-dir <web> [--bootstrap] --sync

# 3. 聚合与校验独立动画库 animations/registry.json (viz3d.anim-registry/1.0)
python3 $P/build_anim_registry.py --web-dir <web> --verify

# 4. Blender 离线拆包 / 单剪辑导出 / BVH 重定向（调用 Blender 须先询问用户）
blender --background --python $P/split_atomic_glbs.py -- --spec <s.json> --assets-dir <web>/assets
python3 $P/export_anim_clip.py --rig <rig.blend> --script <clip.py> --out-dir <web>/animations/<rig>/clips
python3 $P/retarget_bvh_to_rig.py --rig <rig.blend> --input <mocap.bvh> --out-dir <web>/animations/<rig>/clips --name Walk --loop --in-place
```

## 参考与模板

- [生成源码与构建配方](references/source-recipes.md)：在 Git 中保存正式生成器，通过 `viz3d.py sources` 双向查询资产和源码模块，验证可复建的 GLB。
- [references/spec.md](references/spec.md)：原子粒度、`items/` 分片与 `registry` v3.0.0、独立动画库 `viz3d.anim-registry/1.0` 契约与工具链用法。
- [references/composition.md](references/composition.md)：组合模型清单 v1 与双向依赖索引（`dependsOn` / `usedBy` / `compositionMeta`）契约。
- [references/materials.md](references/materials.md)：公共 PBR 材质库 `viz3d.material-registry/1.0`（512px WebP + ORM、160px Swatch、5 套风格预设与 `revision` 缓存联动）。
- `assets/templates/manifest.schema.json`：`manifest.json` v2.0.0 标准起步模板。
- `tests/`：`test_asset_pipeline.py`、`test_registry_builder.py`、`test_composition.py`、`test_anim_registry.py`。
