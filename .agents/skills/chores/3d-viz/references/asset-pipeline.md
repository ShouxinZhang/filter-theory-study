# L2 单物种原子 GLB 资产管线规范

## 原子粒度原则

- **单物种 / 单道具独立落盘**：拒绝将多个无关物种打成单一巨型 GLB；按 `assets/<domain>/<subcategory>/<species>.glb` 原子存放（例如 `assets/campus/trees/{banyan,flame,royal_palm,shrub}.glb`）。
- **多部件同物种保留子根节点**：同一物种若需区分材质或风动着色器（如树干 `*_Trunk` 与树冠 `*_Foliage`），保留在同一原子 GLB 内的独立根节点名，确保前端 `extractMeshPart` 与 `InstancedMesh` 零改动兼容。
- **跨引擎中立**：统一导出标准 glTF 2.0 二进制 `.glb`（`export_yup=True`），原点贴地（`minY ≈ 0.0 m`），同时兼容 Three.js 实时加载与 UE5 无损导入。

## `manifest.json` v2.0.0 单一真相源

每份原子资产在 `assets/manifest.json` 中登记：`id`、`name`、`category`、`subcategory`、`path`、`url`、`bytes`、`meshes`、`triangles`、`bboxMeters`（`w/h/d/minY`）、`requiredNodes`、`animations`、`tags`、`pipeline`、`showcase`、`description`。

使用黑盒校验器确保清单、二进制 GLB 与离线脚本零漂移：

```bash
python3 .agents/skills/chores/3d-viz/scripts/viz3d.py sync \
  --manifest <web>/assets/manifest.json \
  --pipeline-dir <project>/pipeline \
  --renders-dir <project>/outputs/renders
```

## 双轨微调策略

- **批量参数化资产**：修改对应原子 `.py` 脚本并单独重跑（默认跳过 Cycles 全图，1–3 秒覆盖导出 `.glb`，传 `--render` 按需出图）。
- **主角模型局部精修**：可保留 `.blend` 工程文件，局部精修目标网格/材质后重新导出同名 `.glb`，保持 `requiredNodes` 不变即可前端零改动生效。
