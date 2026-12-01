- agent name: gpt-6-astra
- harness: codex
- session: 01a1cb71
- time: 2026-11-12 06:39 (Asia/Shanghai)

# 材质实验说明

先遵循 [使用前约定](../../SKILL.md)。节点、插槽名称和参数范围需要在实际 Blender 版本核对。
使用 bpy 操作材质时，先读场景与材质节点，再进行最小修改，用低分辨率预览判断结果。
目前积累来自 [果冻案例](../examples/jelly-cube.md)：外层、内核与下层分别建模，用不同材质表达透光和颜色。
这些参数是 agent 对参考图的实验选择，尚未获得用户视觉验收；颜色、透射与内核比例保存在案例脚本中。

## 对齐公共 PBR 材质库规范命名（出厂即支持一键换肤）

当资产面向 Web 3D 图鉴与大世界发布时（契约见 [公共 PBR 材质库契约](../../../asset-pipeline/references/materials.md)），建模脚本须优先复用 `assets/materials/registry.json` 中定义的规范材质 ID，确保导出 GLB 无需手写映射即可被 `@viz3d/kit-materials` 精确识别并支持一键换肤：

- **`uv_scale = 1.0` 原名保留铁律**：程序化材质工厂（如按 UV 平铺比例缓存材质实例）在 `uv_scale == 1.0` 时**必须直接使用规范原名**（例如 `stone_travertine_white`、`concrete_board_formed`、`metal_champagne_gold`、`glass_curtain_low_iron`、`WindowGlow_Warm3000K`），切勿无故拼接冗余前缀或 `_uv1.0` 后缀；仅在非 1.0 特殊缩放时附加 `_uv<scale>` 后缀（运行时会自动剥离 `_uv[\d.]+` 与 Blender `.001` 重名后缀）。
- **显式语义绑定（可选）**：若美术需要保留自定义显示名，可在材质自定义属性写入 `mat["viz3dMaterialId"] = "<canonical_id>"`（导出 glTF 勾选 `export_extras=True`），前端将以最高优先级识别。
- **夜光与玻璃槽位隔离**：室内夜光窗格统一命名 `WindowGlow_*`（如 `WindowGlow_Warm3000K` / `WindowGlow_TechCyan` / `WindowGlow_AmberGold`），幕墙玻璃与金属压条各自独立分槽，切勿将玻璃、墙体、发光窗合入同一材质槽。

## Blender 5.x `bmesh.ops.bevel` 倒角 `material_index` 回退 `0` 陷阱

在 Blender 5.x 使用 `bmesh.ops.bevel()` 对**多材质槽网格**（例如主立面槽 `0` + 金属压条/窗框槽 `1` + 屋面槽 `2`）执行边倒角时，存在常见坑点：若未显式控制新生成斜带面的材质索引，倒角面可能静默回退到 `material_index = 0`，导致立面边棱出现异色条带，或在线换肤时金属倒角被错误刷成墙面材质。

### 规范写法

```python
import bmesh

# 1. 显式传入 material=-1，指示 Blender 从相邻原始面继承 material_index（而非强制写 0）
ret = bmesh.ops.bevel(
    bm,
    geom=target_edges,
    offset=0.02,
    offset_type="OFFSET",
    segments=2,
    profile=0.5,
    affect="EDGES",
    clamp_overlap=True,
    material=-1,
)

# 2. 对跨材质边界的复杂倒角，显式核查/回填 ret["faces"] 的 material_index
for f in ret.get("faces", []):
    if f.is_valid and f.material_index == 0 and expected_slot != 0:
        f.material_index = expected_slot
```

- 若同一网格中仅某单一材质部件需要倒角，推荐先在独立 `BMesh` 或分离几何阶段完成倒角与 `material_index` 赋值，再合并到目标物体，彻底杜绝跨槽污染。
