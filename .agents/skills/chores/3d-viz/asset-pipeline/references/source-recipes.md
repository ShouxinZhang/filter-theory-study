# 保存和复用模型生成源码

从仓库根目录用图鉴资产 ID 查配方。返回的 `modules` 按依赖顺序列出 Git 中的源码路径和职责，可以直接导入 Python 模块。反查示例中的橡胶贴图用于裸胎与车轮总成。

```bash
V=.agents/skills/chores/3d-viz/scripts/viz3d.py
python3 "$V" sources asset vehicles.all_terrain_tyre_17
python3 "$V" sources consumers wheel17.rubber.textures
python3 "$V" sources check
```

## 重建并核对产物

在目标 Git 修订的仓库根目录运行。按配方的 `environment` 准备 Python、包与外部输入，使用该 Python 解释器运行 `argv`，将 `{output}` 替换为输出目录。轮胎配方记录了字体文件的 SHA-256，可以用 `--font` 指定内容相同的本地字体。要核对发行版本，保留 `parameters` 中的默认值。

```bash
python -m modeling.wheel17.build_tyre /tmp/tyre/base
python3 "$V" sources verify vehicles.all_terrain_tyre_17 /tmp/tyre/base
python -m modeling.wheel17.build_tyre /tmp/tyre/smooth --wear 0
python -m modeling.wheel17.verify_wear /tmp/tyre/base/AT-265-70R17-continuous.glb /tmp/tyre/smooth/AT-265-70R17-continuous.glb
```

轮辋和总成各有独立配方。仅需纹理时，`from modeling.wheel17.rubber_textures import rubber_textures`，遍历 `rubber_textures(seed=26570, wear=0)` 即可取得每个表面区域的颜色、切线法线和粗糙度像素数组。粗糙度写在绿色通道，可直接供 glTF 材质使用。

## 登记一个新生成器

1. 将可维护的生成源码放入 `modeling/<系列>/` 并纳入 Git。将能独立复用或验证的部分赋予稳定模块 ID，在 `modeling/registry.json` 的 `modules` 登记仓库相对路径、`role` 和直接使用的模块 `dependsOn`。裸胎的材质绑定直接使用橡胶贴图，三个构建入口共用 GLB 写入器。
2. 在 `modeling/recipes/<图鉴资产ID>.json` 写配方，在索引的 `recipes` 中以资产 ID 登记它的路径。轮胎配方可作最小示例。每个配方写明入口、入口模块、逐项命令参数、几何单位、随机种子或其他参数、环境与外部输入、发行版标识、输出相对路径及 SHA-256。工作目录约定为仓库根目录。
3. 在发布时为成品的清单或分片填写可选 `sourceRecipe`，值为上一步配方的仓库相对路径。先核对该成品的摘要，再运行原有的分片和聚合流程。此路径供能读取仓库的 agent 使用。旧资产继续使用原有 `pipeline`，查询未登记条目会返回 `registered: false`。图鉴的 `composition` 描述成品部件，源码依赖在 `modeling/registry.json` 中维护。
4. 从干净 Git 检出重建，再用 `sources verify` 校验。记录检出的 Git 版本与命令结果。这个命令只比对传入文件的摘要；直接拿图鉴现有 GLB 运行只能证明文件匹配。Git 提交和远端备份也分别核实，远端分支须包含交付提交。

| 角色 | 提供给调用者的接口 |
| --- | --- |
| geometry | 米制顶点、三角形、UV 与表面区域，可独立做拓扑校验 |
| texture | 接受种子、表面尺度或磨耗参数，返回具名通道 |
| material | 将通道绑定到区域，设定粗糙度、金属度等 PBR 参数 |
| rig / animation | 对需要变形的资产，分别提供关节层级与蒙皮、按稳定关节名寻址的动作 |
| assembly / export | 将所需部件接入场景，序列化并写出成品 |

根据实际依赖选择角色。轮胎这次只更换表面磨耗，验证脚本逐项检查导出的索引、渲染顶点属性与材质绑定，并解码贴图检查受影响的区域和通道。
