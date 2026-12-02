# Web 3D 四层正交架构与 L0–L5 零 GC 前端规范

针对浏览器原生 ES Modules（零打包构建、纯 `.js` + JSDoc）Web 3D 图鉴、试玩与大世界仿真工程，强制遵循**四层正交解耦架构**与 **L0–L5 零 GC 实时渲染守则**，确保高频资产 CRUD 零宿主改动、公共行为包可跨场景复用、大世界与图鉴物理隔离。

## 四层正交架构总览

```text
+-----------------------------------------------------------------------------------+
| Layer 1: @viz3d/kit-* 公共行为包库（浏览器原生 <script type="importmap"> 零构建）    |
|   kits/importmap.json + kits/{registry, camera-gta, locomotion-track,             |
|     locomotion-wheel, turret-weapon, biped-parkour, uav-flight,                   |
|     tour-walkthrough, composition, anim-library, materials}/index.js              |
|   铁律: 仅依赖 three / three/addons / 其他 @viz3d/kit-*，严禁反向依赖宿主或具体资产  |
+-----------------------------------------+-----------------------------------------+
                                          ^ 按需 import（单向无环）
          +-------------------------------+-------------------------------+
          |                                                               |
+---------+-----------------------------------+   +-----------------------+---------+
| Layer 2: 单资产自治分片目录 + 只读注册表      |   | Layer 4: 独立大世界 Game 资产    |
|   items/<cat>/<slug>/                       |   |   worlds/（与图鉴物理隔离）      |
|   ├── asset.json       (元数据与超链接)      |   |   ├── registry.json             |
|   ├── showcase.js      (可选 IShowcaseActor) |   |   └── <world-id>/world.js       |
|   ├── playtest.js      (可选 IPlaytestActor) |   |       统一导出 IWorldMount     |
|   └── composition.json (可选子模型 DAG)      |   +-----------------------+---------+
|         | viz3d.py registry --sync 自动聚合  |                           ^
|         v                                   |                           | 只读挂载
|   assets/registry.json (v3.0.0 只读总表)     |                           |
+---------------------+-----------------------+                           |
                      ^ 只读 fetch + 动态 import()                        |
+---------------------+---------------------------------------------------+---------+
| Layer 3: 零硬编码极薄宿主壳层（Gallery 图鉴壳 + Playtest 试玩壳）                    |
|   - gallery.html + src/gallery/gallery_host.js (+ composition_panel.js)           |
|   - playtest.html + src/playtest/playtest_host.js (含 WorldBridge 适配层)          |
|   铁律: 0 条具体资产硬编码 import，缺省 showcase/playtest 自动回退默认检视器        |
+-----------------------------------------------------------------------------------+
```

## Layer 1：`@viz3d/kit-*` 公共行为包（`kits/`）

通过 HTML `<script type="importmap">` 映射 `kits/importmap.json` 全部 13 项（`three`、`three/addons/` 与 11 个行为包），零 bundler 直跑：

| 包名 | 入口 | 核心能力 |
| --- | --- | --- |
| `@viz3d/kit-registry` | `./kits/registry/index.js` | `fetchRegistry`（支持 v3 + v2 回退）、`fetchWorldsRegistry`、`loadActorModule`、`createDefaultShowcaseActor`、`createDefaultPlaytestActor`、`disposeObject3D` |
| `@viz3d/kit-camera-gta` | `./kits/camera-gta/index.js` | `GTACameraRig`（追尾 360° + 自动回正 + 速度 FOV + 阻尼震动 / 1P 光学瞄具 / 开顶内构特写） |
| `@viz3d/kit-locomotion-track` | `./kits/locomotion-track/index.js` | `DifferentialTrackDrive`、`TorsionBarSuspension`、`TrackedVehicleController`（154 节点差速履带与扭杆悬架） |
| `@viz3d/kit-locomotion-wheel` | `./kits/locomotion-wheel/index.js` | `discoverWheels`、`computeAckermannAngles`、`WheeledVehicleController`（4×4/6×6/8×8 自动车轮探测、`-Z`/`+X` 自适应、前双轴阿克曼转向、$\omega = v/R$ 差速滚动与后坐悬架） |
| `@viz3d/kit-turret-weapon` | `./kits/turret-weapon/index.js` | `WeaponVfxSystem`（0-GC 对象池，`apfsds`/`he155`/`pea`/`tracer`/`pistol50` 与地面弹坑）+ `TurretWeaponRig`（兼容 `+X`/`-Z` 炮管与机械装填状态机） |
| `@viz3d/kit-biped-parkour` | `./kits/biped-parkour/index.js` | `BipedParkourController`（跑跳/冲刺/攀爬/翻越/跳板/连招/战术姿态）+ `LayeredBipedAnimFSM`（`anim_fsm.js` 三层分层状态机）+ `DragonFlight` |
| `@viz3d/kit-uav-flight` | `./kits/uav-flight/index.js` | `UavFlightController`（共轴多旋翼 3D 飞控、悬停微颤、360° 稳定光电云台） |
| `@viz3d/kit-tour-walkthrough` | `./kits/tour-walkthrough/index.js` | `MeshoptDecoder`、`BuildingTour`、`PalaceTour`、`TaiheTour`、`CameraWaypointTour` |
| `@viz3d/kit-composition` | `./kits/composition/index.js` | `CompositionGraph` + 可插拔预览特效注册表 `registerPreviewFx` / `runPreviewFx`（彻底消除具体资产硬耦合） |
| `@viz3d/kit-anim-library` | `./kits/anim-library/index.js` | 独立骨骼动画库运行时：`fetchAnimRegistry`、`buildBoneNameIndex`、`retargetClipToRoot`、`loadRigAnimations`、`mergeAnimationClips`（仅依赖 `'three'`） |
| `@viz3d/kit-materials` | `./kits/materials/index.js` | 公共 PBR 材质库与实时换肤运行时：`loadMaterialRegistry`、`getSharedMaterial`、`resolveMaterialIdFromName`、`inspectModelMaterialSlots`、`applyMaterialOverride`、`applyThemePreset`、`resetMaterialOverrides`、`exportMaterialOverrides`/`importMaterialOverrides`（仅依赖 `'three'`） |

### `@viz3d/kit-materials` 公共材质库、显存护栏与大世界隔离换肤

为在图鉴单模型检视与开放大世界建筑群之间零重复解码复用 512px 无缝 PBR 贴图（规范见 [公共 PBR 材质库契约](../../asset-pipeline/references/materials.md)），`@viz3d/kit-materials` 维护全局单例纹理池（`_textureCache`）与共享材质池（`_sharedMaterialCache`，单张 `orm.webp` 同时绑定 `aoMap`/`roughnessMap`/`metalnessMap`），并通过 `WeakMap` 按 `Object3D` 根节点无损保存出厂材质快照（完整兼容单材质与多材质数组）：

- **显存防误毁护栏（铁律）**：全局共享单例材质与贴图带有 `userData.viz3dSharedMaterial = true` / `userData.viz3dSharedTexture = true` 标记。**切换、卸载或重新加载任何模型前，宿主必须先调用材质面板 `detachModel()` 或直接调用 `resetMaterialOverrides(root)`** 将网格恢复为原始私有材质引用，绝不可在网格仍挂着共享单例材质时执行 `StudioViewer._clearCurrentModel()` 或 `disposeObject3D()`，否则会误销毁全局共享纹理导致后续模型黑屏/丢贴图。
- **大世界一键换肤 Target Group 物理隔离守则**：在开放世界（`IWorldMount`）中调用 `applyThemePreset(targetRoot, presetId)` 时，**`targetRoot` 必须严格限定在建筑群独立 Group（以及延迟异步加载的建筑子树）**，严禁对整个 `worldGroup` 或 `scene` 递归换肤，彻底防止误伤地形、水体、山体岩石、天空穹顶、植被树木与交通路面。延迟加载完成的建筑子树在挂载后若当前存在激活主题，应立即对其单独补刷一次 `applyThemePreset(lateRoot, activeThemeId)`。
- **夜光与特殊材质保护**：默认 `skipEmissive: true` 保护 `WindowGlow_*` / 航标灯等自发光通道（仅 `materialMap` 显式映射时切换色温）；内置有机/专有贴图白名单保护水体、草坪、织物、电子屏不被关键字规则误刷，同时保持 `castShadow` / `receiveShadow` / `shadowSide` 不变。

### `@viz3d/kit-anim-library` 独立动画库运行时、热覆盖与 `refSpeed` 防滑步

为避免高频调优骨骼动画时反复重导 10–30 MB 角色本体网格，将零网格 `.anim.glb` 剪辑集中托管在 `animations/<rig-id>/clips/` 并通过只读 `animations/registry.json`（`viz3d.anim-registry/1.0`）索引，运行时由 `@viz3d/kit-anim-library` 与 `@viz3d/kit-biped-parkour` 协同热挂载：

- **只读注册表与缓存失效**：`fetchAnimRegistry('./animations/registry.json')` 内置模块级 Promise 缓存，离线或 404 时静默返回 `null` 触发优雅回退；`loadRigAnimations()` 基于 `new URL(entry.file, registryHref)` 拼接 `?rev=${entry.rev}`（要求 `registry.json` 内 `file` 相对 `animations/` 目录，即 `./<rig-id>/clips/<id>.anim.glb`），并发加载并通过 `Promise.allSettled` 实现单剪辑故障隔离。
- **跨骨架零报错重绑与 Root X/Z 锁定**：`buildBoneNameIndex(root)` 双趟扫描，严格 `Bone` 优先于同名 `Mesh`，建立精确名 → `THREE.PropertyBinding.sanitizeNodeName` → 去分隔符小写归一化 → 路径叶节点与去重后缀回退四级索引；`retargetClipToRoot()` 深度克隆轨道不污染缓存、剔除未知/含 `NaN` 轨道，并将 `Root.position` 水平 `X/Z` 锁定至静止位而完整保留 `Y` 垂直起伏与 `Pelvis` 重心移重。
- **零中断热覆盖与 `refSpeed` 1:1 防滑步**：
  - `mergeAnimationClips(embedded, external, metaByName)` 保留内嵌剪辑顺序，对同名且 `overrideEmbedded !== false` 的剪辑原地热替换并标记 `source: 'external'`，其余保留为 `'embedded'`，新增动作自动追加；图鉴端 `gallery_host.js` 通过 `StudioViewer.replaceAnimations()` 自动热挂载并在片段选择器标注 `[动画库]`。
  - 试玩端 `BipedParkourController.mountExternalClips()` / `LayeredBipedAnimFSM.mountExternalClips()` 在运动与连招途中保留当前权重与归一化相位无缝替换剪辑（0 T-Pose 闪烁），Layer 0 按 `clipMeta[name].refSpeed` 以 `timeScale = animSpeed * clamp(speed / refSpeed, lo, hi)` 精确驱动步频，根除不同移速下的脚底滑步，并在零 GC 遥测中暴露 `source`、`activeBaseRefSpeed` 与 `activeBaseTimeScale`。

### `@viz3d/kit-biped-parkour` 三层分层骨骼动画架构（`kits/biped-parkour/anim_fsm.js`）

`LayeredBipedAnimFSM` 通过严格互补权重守恒彻底根除 Three.js `PropertyMixer` 权重跌破 `1.0` 导致的 T-Pose 闪烁，兼容 **89 骨 UE5 人形骨架**（自动按上下半身拆分 67 上半身骨 / 22 下半身骨，兼容去点与 `.L/.R` 命名）并向下兼容 **46 骨 / 5 剪辑**旧模型与无遮罩全身模型：

- **Layer 0 — Base 满权重基础运动层（`idle / walk / run / sprint / airborne / land / climb`）**：轨道无拷贝拆分 `__Lower` 与 `__UpperBase` 且严格相位锁定，每帧归一化保证 `sum(baseWeight) === 1.0`，并按地面速率自适应 `timeScale` 防滑步。
- **Layer 1 — Upper / Full 遮罩连招缓冲层**：基于 `slotA / slotB` 双实例 Ping-Pong 交叉淡化与 `LoopOnce + clampWhenFinished` 规避同招连发权重归零；近战按 `windup → active（精确命中帧）→ recovery（55% 取消窗）` 推进，输入缓冲槽无缝串联多段连招，移动出招优先 `upper` 遮罩实现边跑边打，互补方程保证上下半身有效权重恒为 `1.0`。
- **Layer 2 — 0-GC 程序化后置叠加层**：遵循 `restore → mixer.update → snapshot → applyOverlay` 防静态轨道漂移，零每帧分配叠加脊柱/头颈镜头跟随（89 骨按 `Spine02/Spine03/Chest/Neck+Head` 分配，46 骨回退 `Spine/Chest/Neck/Head`）、转弯倾身、落地骨盆弹簧微压与五指三节握拳/攀爬抓握弯曲。

## Layer 2 & Layer 3：单资产自治入口契约与极薄宿主

新增或修改任何资产，只编辑 `items/<cat>/<slug>/` 并运行 `viz3d.py registry --web-dir <web> --sync`，**宿主代码零改动**。

### `IShowcaseActor`（`items/<cat>/<slug>/showcase.js`，图鉴展陈用）

```js
export default {
  id: 'architecture.example',
  async prepare(ctx) {},      // 可选：GLB 加载前注册解码器或 registerPreviewFx()
  async mount(ctx) {},        // ctx: { viewer, stageEl, viewportEl, overlayEl, asset, dockActionsSlot, onStatus, onExitMode }
  update(dt, ctx) {},         // 可选：每帧动画更新（受宿主暂停键 P 控制）
  getActions(ctx) { return []; }, // 可选：声明底栏胶囊按钮 [{ id, label, active, onClick }]
  enterMode(modeId, ctx) {},  // 可选：模式切换
  exitMode(ctx) {},           // 可选：退出模式
  dispose() {}                // 必选：彻底释放私有特效、监听器与附加 DOM
};
```

### `IPlaytestActor`（`items/<cat>/<slug>/playtest.js`，试玩互动用）

```js
export default {
  id: 'vehicles.example',
  actorKind: 'wheeled',       // 传给 world.getSpawnPoint(actorKind)
  recommendedWorlds: ['firing-range', 'utsz-campus', 'giant-chess'],
  async mount(ctx) {},        // ctx: { scene, camera, renderer, root, modelRoot, gltf, asset, world, cameraRig, weaponSystem, input, ui }
  setWorld(world) {},         // 运行期无刷新切换世界时回调
  placeAtSpawn(spawn) {},     // 放置到目标世界出生点 { x, y, z, yaw }
  update(dt, ctx) {},         // 驱动移动、炮塔、特效与相机追踪
  getActions() { return []; },// 声明底栏主操作按钮，宿主纯渲染
  getTelemetry() { return { speedMps: 0, stateText: '就绪' }; },
  dispose() {}                // 释放私有控制器与资源
};
```

## Layer 4：独立大世界 `IWorldMount` 契约（`worlds/`）

大世界资产物理隔离于 `worlds/<world-id>/world.js`，汇总至 `worlds/registry.json`（`schema: "viz3d.worlds-registry/1.0"`），被 `playtest_host.js` 通过 `WorldBridge` 按需只读挂载：

```js
export function createWorld() {
  return {
    id: 'firing-range',
    name: '综合靶场',
    async load({ scene, renderer, camera, gltfLoader, onProgress, onHitChange }) {
      return { spawnPoint: { x: 0, y: 0, z: 0, yaw: 0 }, bounds: { minX: -80, maxX: 80, minZ: -80, maxZ: 80 }, skyColor: 0x000000 };
    },
    queryGround(x, z, currentY) { return 0; },
    queryCollision(pos, radius, height) { return { x: pos.x, y: pos.y, z: pos.z, hit: false }; },
    queryHit(origin, dir, maxDist) { return null; }, // 同时兼容 (prevPos, curPos) 线段模式
    onTargetHit(target, impactPoint, damage) {},
    getTargets() { return []; },
    getTargetStats() { return { hits: 0, total: 0, label: '命中' }; },
    resetTargets() {},
    getInteractiveZones() { return { ladders: [], jumpPads: [], ledges: [] }; },
    getSpawnPoint(actorKind) { return { x: 0, y: 0, z: 0, yaw: 0 }; },
    update(dt, ctx) {},
    dispose() {} // 释放私有 worldGroup/材质/纹理/阴影 RT，恢复宿主 scene 环境，严禁删除 actorRoot
  };
}
export default createWorld;
```

## 通用 L0–L5 仿真分层与零 GC 性能守则

对于含离线/主仿真应用的项目，内部仍遵循单向无环分层：**L0 公共底座 (`src/core/`) → L1 纯物理 (`src/sim/`，零 Three.js) → L2 世界 (`src/worlds/`) → L3 实体 (`src/entities/`) → L4 交互仪表 (`src/ui/`) → L5 薄入口 (`src/main.js`)**，并严格执行三条性能铁律：

- **零每帧分配**：禁止在 `animate()`、`update()` 或碰撞热循环中调用 `new THREE.Vector3/Quaternion/Matrix4/Euler`，全部预分配模块级或实例级暂存对象。
- **显存闭环回收**：模式切换、资产卸载或世界卸载时必须调用 `disposeObject3D()` 递归释放 Geometry、Material 与 Texture，并清理私有 DOM 浮层；若挂接了 `@viz3d/kit-materials` 共享换肤材质，回收前必须先 `detachModel()` / `resetMaterialOverrides(root)` 避免误毁全局共享单例纹理。
- **单一资产真源**：业务模块一律通过 `@viz3d/kit-registry` 或 `assetRegistry` 读取 `registry.json` / `manifest.json`，禁止散落 `"./assets/*.glb"` 字面量。

## 大型开放世界 3 层加速缓存架构

当 `IWorldMount` 需装配数十栋高精度建筑 GLB、上百张 PBR 贴图与大尺度地形网格时，采用三层缓存管线将二次进入耗时压至亚秒级并消除重复显存占用：

1. **L1 传输层（HTTP `ETag` / `304 Not Modified`）**：本地开发服务器（`server.py`）基于文件 `mtime + size` 或内容指纹生成强 `ETag`，配合 `Cache-Control: no-cache` 响应 `If-None-Match` → `304`，保证大体积 `.glb` / `.webp` / `.json` 在未改动时零重复带宽传输且修改即刻生效。
2. **L2 解码层（`GLTFLoader` 字节哈希 WebP 去重插件）**：通过 `gltfLoader.register(pluginFactory)` 拦截 `loadTextureImage` / 二进制图片 buffer，对多栋建筑 GLB 中内嵌的相同 WebP/PNG 贴图按原始字节哈希（`byteKey`）做内存级去重缓存，同一纹理仅执行一次 `createImageBitmap` 解码并全局共享 `THREE.Texture`（同时把唯一 Blob 异步落盘至 L3）。
3. **L3 持久化层（IndexedDB 预合批快照 + 指纹自动失效）**：在 IndexedDB 持久化缓存地形顶点缓冲、去重 WebP Blob 与预合批建筑几何快照（structured-cloneable `Float32Array` / 索引缓冲）；缓存键必须联合拼入 `assets/materials/registry.json` 的 `revision` 与世界 `map_layout.json` 布局指纹（含版本号），只要公共材质库或场景布局任意变更即自动失效重建，严禁使用永不过期的静态缓存键。

## 世界碰撞与角色服装

试玩世界可在 `worlds/registry.json` 中声明 `physicsProvider`，其值为相对网站根入口的 ESM 路径。该模块导出 `installWorldColliders(physics, rawWorld, scene, worldId)`，可异步登记与可见几何对齐的碰撞体，并返回可选的 `beforeStep(dt)`、`afterStep(dt)`、`dispose()`。宿主等待登记完成后激活世界，按固定时间步推进 Rapier；角色通过 `ctx.world.physics` 获取本世界的胶囊移动、支撑面与落脚净空查询。碰撞体的归属应随世界或分区卸载。单资产预览仍可使用自己的局部物理会话。

服装分片通过 `capabilities.wardrobe` 提供 `rigId`、`slot` 和需要覆盖的原装材质名 `covers`。衣物保有独立可检视 GLB，试穿时由 `kits/wardrobe/` 对照骨名与逆绑定矩阵并装配到目标骨架。`src/gallery/wardrobe_panel.js` 接收角色加载方法，同一组件支持服装单览、原装和试穿。可选的 `capabilities.playtestTarget` 指定目标试玩资产及世界、角色与套装；图鉴及试玩直链读取同一声明。更新模型时应同时更新带内容哈希的 GLB URL。
