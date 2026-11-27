---
name: blender
description: Blender 运维、bpy 建模、PBR 材质、Cycles 渲染、MCP 与果冻/黑金校徽案例。用户尚无 Blender 经验、不具备审核能力；其他 agent 参考执行前必须先询问用户，并谨慎核验适用性。
---

# 3d-viz / blender · 实验版

**用户声明：用户尚无 Blender 经验，暂不具备审核本技能的能力。执行任何 Blender 安装、建模或渲染操作前，必须先询问用户并说明影响面与预期产物。**

## 使用前护栏

1. 其他 agent 参考本子技能执行任何操作前，必须先询问用户；说明计划做什么、影响哪些文件或环境、预计产物与已知不确定性。
2. 用户同意本次范围后再传入 `--user-confirmed`（该标志只记录授权，不能代替询问）。
3. 先在任务目录验证；将可复现结果、失败与未验证部分记录到 task 文档，保留用户工程。

## 按需读取

| 任务 | 模块 |
| --- | --- |
| 安装、升级、配置与环境检查 | [运维](references/operations/index.md) |
| bpy、材质、渲染、MCP | [开发技术](references/development/index.md) |
| 参考粉色内核与半透明叠层 | [果冻具体案例](references/examples/jelly-cube.md) |
| 参考独立黑金校徽、金属浮雕与本地 3D 页面 | [HIT 黑金校徽案例](references/examples/hit-black-gold.md) |
| 历史验证基线与自动化单测 | [实验验证记录](references/validation.md) |

## 脚本与资产

- `scripts/operations/`：系统 Python 环境检查与本地发布包安装工具。
- `scripts/development/run.py`：从系统 Python 启动 Blender，落盘日志与退出状态。
- `scripts/development/inspect_scene.py`、`render.py`：由 Blender 内置 Python 执行。
- `assets/examples/{jelly-cube,hit-black-gold}/`：已有工程、预览图与复现脚本。
