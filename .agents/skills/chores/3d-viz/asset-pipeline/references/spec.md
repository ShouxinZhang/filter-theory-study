# L2 单物种原子 GLB 资产管线与 v3.0.0 分片注册表规范

## 原子粒度原则

- **单物种 / 单道具独立落盘**：拒绝将多个无关物种打成单一巨型 GLB；按 `assets/<domain>/<subcategory>/<species>.glb` 原子存放（例如 `assets/campus/trees/{banyan,flame,royal_palm,shrub}.glb`）。
- **多部件同物种保留子根节点**：同一物种若需区分材质或风动着色器（如树干 `*_Trunk` 与树冠 `*_Foliage`），保留在同一原子 GLB 内的独立根节点名，确保前端 `extractMeshPart` 与 `InstancedMesh` 零改动兼容。
- **跨引擎中立**：统一导出标准 glTF 2.0 二进制 `.glb`（`export_yup=True`），原点贴地（`minY ≈ 0.0 m`），同时兼容 Three.js 实时加载与 UE5 无损导入。

## 单资产自治分片目录（`items/<cat>/<slug>/`）与 `registry.json` v3.0.0

为杜绝高频资产 CRUD 导致总清单或宿主代码膨胀，Web 端实行**单资产分片自治 + 只读自动汇总索引**：

```text
<web-dir>/
├── items/
│   ├── _categories.json                # 分类元信息与顺序
│   └── <category>/<slug>/              # 单个资产的完整自治目录（CRUD 仅改此目录）
│       ├── asset.json                  # 声明元数据（schema: "viz3d.asset/3.0.0"）
│       ├── showcase.js                 # 可选：图鉴专属展陈入口（IShowcaseActor）
│       ├── playtest.js                 # 可选：试玩专属互动入口（IPlaytestActor）
│       └── composition.json            # 可选：子模型 DAG 依赖图
├── kits/importmap.json                 # 原生 ESM @viz3d/kit-* 映射清单
└── assets/
    ├── manifest.json                   # v2.0.0 底层 GLB 契约清单（向后兼容）
    └── registry.json                   # v3.0.0 只读生成总索引（绝不手改！）
```

### `asset.json`（`viz3d.asset/3.0.0`）字段契约

- **核心标识**：`schema`（`"viz3d.asset/3.0.0"`）、`id`（全局唯一点分 ID）、`name`、`category`、`subcategory`、`glb`（相对站点根 URL）、`path`（相对 `assets/` 路径）。
- **几何与契约**：`requiredNodes`、`animations`、`stats`（`bytes`/`meshes`/`triangles`/`bboxMeters`）、`render`（棚拍相机/材质/光照展示配置）、`capabilities`（能力徽章与推荐试玩配置）。
- **自动探测超链接 `entries`**：`{ showcase, playtest, composition }` 由 `build_registry.py --sync` 实时探测同目录是否存在 `showcase.js`、`playtest.js`、`composition.json` 自动回写，普通静态资产保持 `null`（宿主自动回退默认检视器）。

### `registry.json`（`viz3d.registry/3.0.0`）只读总表规范

- 顶层字段：`schema`（`"viz3d.registry/3.0.0"`）、`schemaVersion`（`"3.0.0"`）、`generatedAt`（UTC ISO-8601）、`readOnly: true`、`generator`、`totalAssets`、`categories`、`importmap`、`assets`（按确定性顺序排列的完整资产数组，每条附 `shard` 与 `entries`）。
- **零主文件 CRUD 铁律**：严禁手工编辑 `assets/registry.json`；任何单资产增删改仅操作对应 `items/<cat>/<slug>/` 目录，随后运行聚合命令刷新只读总表：

```bash
# 从旧 manifest.json 一次性初始化分片并生成 registry.json v3.0.0
python3 .agents/skills/chores/3d-viz/scripts/viz3d.py registry \
  --web-dir <target-web> --bootstrap --sync

# 增改单资产 asset.json / showcase.js / playtest.js 后增量同步只读 registry.json
python3 .agents/skills/chores/3d-viz/scripts/viz3d.py registry \
  --web-dir <target-web> --sync
```

## `manifest.json` v2.0.0 单一真相源校验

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

## 独立纯骨骼动画库（`animations/` 与 `viz3d.anim-registry/1.0`）

将角色重型网格本体（10–30 MB `.glb`）与高频迭代的骨骼动画彻底解耦：每段动作独立导出为零网格 `<id>.anim.glb`（`< 300 KB`）+ 伴随侧车 `<id>.anim.json`（`schema: "viz3d.anim-clip/1.0"`），运行时由 `@viz3d/kit-anim-library` 按需拉取并零中断热挂载，改动画无需重导角色本体。

```text
<web-dir>/animations/
├── registry.json                    # 只读自动聚合总表（schema: "viz3d.anim-registry/1.0"）
└── <rig-id>/                        # 按标准骨架族归类（例如 humanoid-87）
    ├── rig_spec.json                # 可选：骨架层级与 Rest Pose 契约（viz3d.rig-spec/1.0）
    └── clips/
        ├── walk.anim.glb            # 0 meshes，仅骨架通道，含首尾闭合校验
        ├── walk.anim.json           # 侧车元数据（refSpeed / fps / loop / layer / rev）
        └── ...
```

### `viz3d.anim-registry/1.0` 路径与字段契约

- **相对路径基准（防双前缀铁律）**：`registry.json` 内每条剪辑的 `file` 与骨架 `spec` **必须相对 `animations/` 目录**（即 `./<rig-id>/clips/<id>.anim.glb` 与 `./<rig-id>/rig_spec.json`），以便前端通过 `new URL(entry.file, registryUrl)`（`registryUrl = './animations/registry.json'`）精确解析为 `./animations/<rig-id>/clips/<id>.anim.glb`，严禁再拼重复的 `animations/` 前缀。
- **核心字段**：
  - 顶层：`schema`（`"viz3d.anim-registry/1.0"`）、`readOnly: true`、`generatedAt`（UTC ISO-8601）、`rigs`（按 `rigId` 索引的字典）。
  - 剪辑条目：`id`、`name`、`label`、`file`、`rev`（`.anim.glb` 真实 SHA256 前 12 位，供 `?rev=` 缓存失效）、`bytes`、`duration`、`fps`、`loop`、`layer`（`base`/`upper`/`full`）、`refSpeed`（标称移速 m/s，供前端 1:1 防滑步缩放 `timeScale`）、`overrideEmbedded`、`source`、`tags`。

### 离线工具链（`asset-pipeline/scripts/`）

```bash
P=.agents/skills/chores/3d-viz/asset-pipeline/scripts
V=.agents/skills/chores/3d-viz/scripts/viz3d.py

# 1. 从骨架母版 + 动作脚本导出单段零网格 .anim.glb（调用 Blender 须先询问用户）
python3 $P/export_anim_clip.py \
  --rig <pipeline>/animations/<rig-id>/rig_template.blend \
  --script <pipeline>/animations/<rig-id>/walk.py \
  --out-dir <web>/animations/<rig-id>/clips \
  [--armature <ArmatureName>] [--ref-glb <web>/assets/<char>.glb]

# 2. 将 Mixamo / CMU / UE5 标准 BVH / FBX 动捕重定向至骨架母版并导出（调用 Blender 须先询问用户）
python3 $P/retarget_bvh_to_rig.py \
  --rig <pipeline>/animations/<rig-id>/rig_template.blend \
  --input <mocap.bvh|mocap.fbx> \
  --out-dir <web>/animations/<rig-id>/clips \
  --name WalkMocap --id walk_mocap --label "动捕步行" --loop --in-place --ref-speed 1.65

# 3. 扫描 animations/*/clips/*.anim.json 聚合只读 animations/registry.json 并做门禁校验（无需 Blender）
python3 $V anims --web-dir <web> --verify
python3 $V anims --web-dir <web> --check        # 仅校验不覆写 registry.json
```

> 门禁标准：`export_anim_clip.py` / `build_anim_registry.py --verify` 强制校验 0 meshes、体积 `< 300 KB`（`--max-bytes` 可配）、动画名命中、`0 NaN/Inf`、循环动作首尾闭合误差 `< 1e-5` 及可选参考角色 GLB 关节集 100% 覆盖。
