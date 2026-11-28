---
name: asset-pipeline
description: 单物种原子 GLB 资产管线与 v3.0.0 分片注册表子技能：提供 JSON 规格驱动的无损 GLB 原子拆包、manifest.json v2.0.0 节点契约校验、items/<cat>/<slug>/ 单资产分片聚合为只读 registry.json v3.0.0 与组合模型依赖图校验。
---

# 3d-viz / asset-pipeline

将多物种合包 GLB 沉淀为单物种/单道具原子 `.glb`（兼容 Three.js 与 UE5），以 `manifest.json` v2.0.0 校验资产体积、三角面数、包围盒与 `requiredNodes`，并以 `items/<cat>/<slug>/{asset.json, showcase.js, playtest.js}` 分片自动聚合生成只读 `registry.json` v3.0.0。

具有多个可复用部件的模型可在条目中设置可选的 `composition`。导出时记录原型、每次放置和预览几何，图鉴据此展示依赖并反查位置。详见[组合模型契约](references/composition.md)。

## 速查

```bash
P=.agents/skills/chores/3d-viz/asset-pipeline/scripts

# 1. 校验默认挂载仓 .agents/assets/3d-viz/（或指定自定义 --manifest，可直接运行）
python3 $P/manifest_sync.py [--manifest <web>/assets/manifest.json]

# 2. 初始化单资产分片目录并聚合生成只读 assets/registry.json (v3.0.0)
python3 $P/build_registry.py --web-dir <web> [--bootstrap] --sync

# 3. 按 JSON 规格在 Blender 后台无损拆包 GLB 并生成 manifest v2（调用 Blender 须先询问用户）
blender --background --python $P/split_atomic_glbs.py -- \
  --spec <split_spec.json> --assets-dir <web>/assets [--clean-bundles]
```

## 参考与模板

- [references/spec.md](references/spec.md)：单物种原子粒度、`items/<cat>/<slug>/` 分片与 `registry.json` v3.0.0 规范、双轨微调策略。
- `assets/templates/manifest.schema.json`：`manifest.json` v2.0.0 标准起步模板。
- `tests/test_asset_pipeline.py`、`tests/test_registry_builder.py`：GLB 节点契约与 v3 注册表分片聚合单测。
