---
name: 3d-viz
description: 四层模块化 3D 可视化与资产工程子技能：融合 L1 Blender 运维/bpy 建模渲染（执行前须询问用户）、L2 单物种原子 GLB 拆包与 manifest v2 契约校验、L3 复用 frontend-style X Dark 的独立 Web 3D 资产图鉴脚手架，以及 L4 零 GC 实时渲染分层规范与案例。
---

# chores / 3d-viz

面向离线建模、原子 GLB 资产治理与浏览器实时 3D 可视化的四层正交工作流：**L1 Blender 引擎 → L2 原子资产管线 → L3 Web 3D 图鉴与底座 → L4 架构规范与案例**。

## 授权护栏（仅限 L1 Blender 层）

1. **L1 Blender 操作（`env` / `run` / `split-glb` / `install_release.py`）须先询问用户**：用户目前不具备 Blender 专业审核能力，调用 Blender 环境安装、建模或渲染前必须说明计划、影响面与产物，获同意后再传入 `--user-confirmed`。
2. **L2 资产校验与 L3 图鉴脚手架（`sync` / `scaffold-gallery` / `lint`）可直接运行**：纯只读审计或前端模板生成，不触碰 Blender 安装环境。

## 速查

```bash
V=.agents/skills/chores/3d-viz/scripts/viz3d.py

# L1 Blender（须先询问用户并传 --user-confirmed）
python3 $V env --user-confirmed
python3 $V run --blender blender --script <job.py> --work-dir <dir> --user-confirmed
python3 $V split-glb --spec <split.json> --assets-dir <dir> --user-confirmed

# L2 原子资产清单 v2 闭环校验（GLB 二进制头 / 节点契约 / 脚本语法 / 0 孤儿）
python3 $V sync --manifest <web>/assets/manifest.json [--pipeline-dir <p>] [--renders-dir <r>]

# L3 一键生成 X Dark 独立 Web 3D 资产图鉴（正交复用 chores/frontend-style 令牌）
python3 $V scaffold-gallery <target-web-dir> --theme x-dark --with-core --title "My 3D Gallery"
python3 $V lint <target-web-dir>/styles
```

## 按需读取

| 层级与场景 | 参考入口 |
| --- | --- |
| L1 Blender 安装、升级与环境检查 | [Blender 运维](references/blender/operations/index.md) |
| L1 bpy 建模、PBR 材质、Cycles 渲染与 MCP | [Blender 开发技术](references/blender/development/index.md) |
| L2 单物种原子 GLB 规范、节点契约与双轨微调 | [原子资产管线](references/asset-pipeline.md) |
| L3 独立 Web 3D 图鉴与 X Dark 令牌联动 | [Web 资产图鉴](references/web-gallery.md) |
| L4 L0–L5 前端分层、零 GC 主循环与单向依赖 | [3D 前端架构规范](references/architecture.md) |
| 可复用模板清单与脚手架说明 | [模板索引](references/templates/index.md) |
| 实战案例（41 原子 GLB 图鉴 / 果冻 / 黑金校徽） | [UTSZ 原子图鉴](references/examples/utsz-atomic-gallery.md)、[果冻](references/examples/jelly-cube.md)、[黑金校徽](references/examples/hit-black-gold.md) |
| 自动化验证基线与历史记录 | [验证记录](references/validation.md) |
