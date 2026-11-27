---
name: 3d-viz
description: 3D 可视化与资产工程二级路由组：按场景分发至三个正交子技能——blender（Blender 运维、bpy 建模渲染，执行前须先询问用户）、asset-pipeline（单物种原子 GLB 拆包与 manifest v2 契约校验）、web-gallery（正交复用 frontend-style X Dark 的独立 Web 3D 资产图鉴脚手架与 L0–L5 前端底座）。
---

# chores / 3d-viz

按任务所属层次路由至对应子技能；先读目标子技能的 `SKILL.md`，细则再按需查阅其 `references/`。

| 场景 | 子技能 | 入口 |
| --- | --- | --- |
| Blender 环境安装升级、bpy 建模、PBR 材质、Cycles 渲染、MCP 与历史案例（执行前须先询问用户） | blender | [blender/SKILL.md](blender/SKILL.md) |
| 单物种原子 GLB 无损拆包、manifest.json v2 节点契约与零孤儿一致性校验 | asset-pipeline | [asset-pipeline/SKILL.md](asset-pipeline/SKILL.md) |
| 复用 frontend-style X Dark 的独立 Web 3D 资产图鉴脚手架、L0–L5 零 GC 实时渲染架构 | web-gallery | [web-gallery/SKILL.md](web-gallery/SKILL.md) |

## 统一转发 CLI（可选）

```bash
V=.agents/skills/chores/3d-viz/scripts/viz3d.py
python3 $V env --user-confirmed                        # -> blender/scripts/operations/inspect_env.py
python3 $V run --script <job.py> --work-dir <d> --user-confirmed  # -> blender/scripts/development/run.py
python3 $V split-glb --spec <s.json> --assets-dir <d> --user-confirmed  # -> asset-pipeline
python3 $V sync                                        # 默认校验 .agents/assets/3d-viz/ 挂载仓
python3 $V scaffold-gallery <target-web> --with-core   # -> web-gallery/scripts/scaffold_gallery.py
python3 $V lint <target-web>/styles                    # -> chores/frontend-style lint
```

## 资产挂载约定（已 gitignore）

- 重型 `.glb`、离线建模脚本与 Cycles 渲染图统一挂载于仓库外置资产仓 **`.agents/assets/3d-viz/`**（已加入 `.gitignore`，不污染 Git 历史），含 `assets/`（`manifest.json` + 原子 GLB）、`pipeline/` 与 `renders/`。

## 目录

```text
3d-viz/
├── SKILL.md            # 本二级路由
├── scripts/viz3d.py    # 薄转发入口
├── blender/            # 子技能 1: Blender 运维与 bpy 建模渲染（须先询问用户）
├── asset-pipeline/     # 子技能 2: 单物种原子 GLB 拆包与 manifest v2 校验
└── web-gallery/        # 子技能 3: X Dark 独立 Web 3D 资产图鉴与 L0–L5 底座
```
