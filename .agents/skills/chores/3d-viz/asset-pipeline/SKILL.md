---
name: asset-pipeline
description: 单物种原子 GLB 资产管线子技能：提供 JSON 规格驱动的无损 GLB 原子拆包、manifest.json v2.0.0 单一真相源契约、可选组合模型依赖图与几何预览校验。
---

# 3d-viz / asset-pipeline

将多物种合包 GLB 沉淀为单物种/单道具原子 `.glb`（兼容 Three.js 与 UE5），并以 `manifest.json` v2.0.0 作为资产体积、三角面数、包围盒与 `requiredNodes` 的单一真相源。

具有多个可复用部件的模型可在条目中设置可选的 `composition`。导出时记录原型、每次放置和预览几何，图鉴据此展示依赖并反查位置。详见[组合模型契约](references/composition.md)。

## 速查

```bash
P=.agents/skills/chores/3d-viz/asset-pipeline/scripts

# 1. 校验默认挂载仓 .agents/assets/3d-viz/（或指定自定义 --manifest，可直接运行）
python3 $P/manifest_sync.py [--manifest <web>/assets/manifest.json]

# 2. 按 JSON 规格在 Blender 后台无损拆包 GLB 并生成 manifest v2（调用 Blender 须先询问用户）
blender --background --python $P/split_atomic_glbs.py -- \
  --spec <split_spec.json> --assets-dir <web>/assets [--clean-bundles]
```

## 参考与模板

- [references/spec.md](references/spec.md)：单物种原子粒度规范、节点命名契约与 `.py`/`.blend` 双轨微调策略。
- `assets/templates/manifest.schema.json`：`manifest.json` v2.0.0 标准起步模板。
- `tests/test_asset_pipeline.py`：GLB 节点契约校验与缺失节点拦截单测。
