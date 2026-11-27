# L4 3D 前端分层架构规范（L0–L5）

针对原生 ES Modules（零打包器）Web 3D 仿真与可视化工程，强制遵循单向无环六层架构，确保物理可独立无头回归、渲染零每帧 GC、资产零硬编码路径。

## 分层与单向依赖契约

- **L0 公共底座 (`src/core/`)**：`math.js`（确定性随机 `mulberry32`、ENU↔Y-up 坐标换算）、`geometry.js`（2D 多边形/线段距离）、`asset_registry.js`（读取 `manifest.json`、GLTF 缓存、`loadAtomicGroup`、`extractMeshPart`、`disposeObject3D`）、`scene_manager.js`（WebGLRenderer、光照、IBL）。严禁反向依赖上层。
- **L1 纯物理仿真 (`src/sim/`)**：零 Three.js 依赖，可在纯 Node 环境执行无头数值与碰撞回归测试。
- **L2 世界与场景 (`src/worlds/`)**：按域分层，统一导出 `{ id, group, colliders, stats, update(dt, t, ctx), dispose() }` 契约。
- **L3 实体与玩法 (`src/entities/`)**：载具骨骼绑定、零 GC 对象池特效（弹道/粒子）、NPC/敌军状态机。
- **L4 交互与仪表 (`src/ui/`)**：键鼠视角控制、2x HiDPI 雷达/示波器、HUD 遥测绑定，通过回调注入与下层通信。
- **L5 薄入口 (`src/main.js`)**：控制在约 200 行以内，仅负责依赖注入装配与 `requestAnimationFrame` 驱动。

## 性能与内存守则

- **零每帧分配**：禁止在 `animate()`、`update()` 或碰撞热循环中调用 `new THREE.Vector3/Quaternion/Matrix4/Euler`，全部预分配模块级或实例级暂存对象。
- **显存闭环回收**：模式切换或资产卸载时必须调用 `disposeObject3D()` 递归释放 Geometry、Material 与 Texture。
- **单一资产真源**：业务模块一律通过 `assetRegistry.getUrl(id)` / `loadGLTF(id)` / `loadAtomicGroup(ids)` 加载，禁止散落 `"./assets/*.glb"` 字面量。
