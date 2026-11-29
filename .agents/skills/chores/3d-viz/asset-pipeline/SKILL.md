---
name: asset-pipeline
description: 单物种原子 GLB 资产管线、v3.0.0 分片注册表与独立纯骨骼动画库子技能：提供 JSON 规格无损拆包、manifest v2 校验、items/ 分片聚合 registry v3.0.0、组合模型 DAG 校验及 animations/ 独立 .anim.glb 导出/重定向/注册表聚合。
---

# 3d-viz / asset-pipeline

将多物种合包 GLB 沉淀为单物种原子 `.glb`，以 `manifest.json` v2.0.0 校验资产契约，以 `items/<cat>/<slug>/` 分片聚合只读 `registry.json` v3.0.0；并将角色重型网格与骨骼动画解耦，以 `animations/<rig-id>/clips/*.anim.glb` 导出/动捕重定向并聚合只读 `animations/registry.json`（`viz3d.anim-registry/1.0`）。

具有多个可复用部件的模型可在条目中设置可选的 `composition`，详见[组合模型契约](references/composition.md)。

## 速查

```bash
P=.agents/skills/chores/3d-viz/asset-pipeline/scripts

# 1. 校验默认挂载仓 .agents/assets/3d-viz/（或指定自定义 --manifest）
python3 $P/manifest_sync.py [--manifest <web>/assets/manifest.json]

# 2. 初始化单资产分片目录并聚合生成只读 assets/registry.json (v3.0.0)
python3 $P/build_registry.py --web-dir <web> [--bootstrap] --sync

# 3. 聚合与校验独立动画库 animations/registry.json (viz3d.anim-registry/1.0)
python3 $P/build_anim_registry.py --web-dir <web> --verify

# 4. Blender 离线拆包 / 单剪辑导出 / BVH 重定向（调用 Blender 须先询问用户）
blender --background --python $P/split_atomic_glbs.py -- --spec <s.json> --assets-dir <web>/assets
python3 $P/export_anim_clip.py --rig <rig.blend> --script <clip.py> --out-dir <web>/animations/<rig>/clips
python3 $P/retarget_bvh_to_rig.py --rig <rig.blend> --input <mocap.bvh> --out-dir <web>/animations/<rig>/clips --name Walk --loop --in-place
```

## 参考与模板

- [references/spec.md](references/spec.md)：原子粒度、`items/` 分片与 `registry` v3.0.0、独立动画库 `viz3d.anim-registry/1.0` 契约与工具链用法。
- `assets/templates/manifest.schema.json`：`manifest.json` v2.0.0 标准起步模板。
- `tests/`：`test_asset_pipeline.py`、`test_registry_builder.py`、`test_composition.py`、`test_anim_registry.py`。
