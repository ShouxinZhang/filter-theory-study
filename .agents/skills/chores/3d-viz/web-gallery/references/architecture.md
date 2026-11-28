# Web 3D 四层正交架构与 L0–L5 零 GC 前端规范

针对浏览器原生 ES Modules（零打包构建、纯 `.js` + JSDoc）Web 3D 图鉴、试玩与大世界仿真工程，强制遵循**四层正交解耦架构**与 **L0–L5 零 GC 实时渲染守则**，确保高频资产 CRUD 零宿主改动、公共行为包可跨场景复用、大世界与图鉴物理隔离。

## 四层正交架构总览

```text
+-----------------------------------------------------------------------------------+
| Layer 1: @viz3d/kit-* 公共行为包库（浏览器原生 <script type="importmap"> 零构建）    |
|   kits/importmap.json + kits/{registry, camera-gta, locomotion-track,             |
|     locomotion-wheel, turret-weapon, biped-parkour, uav-flight,                   |
|     tour-walkthrough, composition}/index.js                                       |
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

通过 HTML `<script type="importmap">` 映射 `kits/importmap.json` 全部 11 项（`three`、`three/addons/` 与 9 个行为包），零 bundler 直跑：

| 包名 | 入口 | 核心能力 |
| --- | --- | --- |
| `@viz3d/kit-registry` | `./kits/registry/index.js` | `fetchRegistry`（支持 v3 + v2 回退）、`fetchWorldsRegistry`、`loadActorModule`、`createDefaultShowcaseActor`、`createDefaultPlaytestActor`、`disposeObject3D` |
| `@viz3d/kit-camera-gta` | `./kits/camera-gta/index.js` | `GTACameraRig`（追尾 360° + 自动回正 + 速度 FOV + 阻尼震动 / 1P 光学瞄具 / 开顶内构特写） |
| `@viz3d/kit-locomotion-track` | `./kits/locomotion-track/index.js` | `DifferentialTrackDrive`、`TorsionBarSuspension`、`TrackedVehicleController`（154 节点差速履带与扭杆悬架） |
| `@viz3d/kit-locomotion-wheel` | `./kits/locomotion-wheel/index.js` | `discoverWheels`、`computeAckermannAngles`、`WheeledVehicleController`（4×4/6×6/8×8 自动车轮探测、`-Z`/`+X` 自适应、前双轴阿克曼转向、$\omega = v/R$ 差速滚动与后坐悬架） |
| `@viz3d/kit-turret-weapon` | `./kits/turret-weapon/index.js` | `WeaponVfxSystem`（0-GC 对象池，`apfsds`/`he155`/`pea`/`tracer`/`pistol50` 与地面弹坑）+ `TurretWeaponRig`（兼容 `+X`/`-Z` 炮管与机械装填状态机） |
| `@viz3d/kit-biped-parkour` | `./kits/biped-parkour/index.js` | `BipedParkourController`（跑跳/冲刺/攀爬/翻越/跳板/连招/战术姿态）+ `DragonFlight` |
| `@viz3d/kit-uav-flight` | `./kits/uav-flight/index.js` | `UavFlightController`（共轴多旋翼 3D 飞控、悬停微颤、360° 稳定光电云台） |
| `@viz3d/kit-tour-walkthrough` | `./kits/tour-walkthrough/index.js` | `MeshoptDecoder`、`BuildingTour`、`PalaceTour`、`TaiheTour`、`CameraWaypointTour` |
| `@viz3d/kit-composition` | `./kits/composition/index.js` | `CompositionGraph` + 可插拔预览特效注册表 `registerPreviewFx` / `runPreviewFx`（彻底消除具体资产硬耦合） |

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
- **显存闭环回收**：模式切换、资产卸载或世界卸载时必须调用 `disposeObject3D()` 递归释放 Geometry、Material 与 Texture，并清理私有 DOM 浮层。
- **单一资产真源**：业务模块一律通过 `@viz3d/kit-registry` 或 `assetRegistry` 读取 `registry.json` / `manifest.json`，禁止散落 `"./assets/*.glb"` 字面量。
