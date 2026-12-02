# `@viz3d/kit-world-sim` — L0 世界仿真微内核

极薄、零重依赖的 L0 仿真微内核，负责世界生命周期编排、确定性逆序显存清理、同步事件总线、只读黑板服务定位与旧世界平滑适配。

## 四层 DAG 架构红线

```text
L3  具体世界与玩法（worlds/*、src/playtest/*）
 │   └─ 仅向下依赖 L2 / L1 / L0
 ▼
L2  业务合成子系统（biome / spawner / streaming / 自定义扩展槽位）
 │   └─ 仅通过 WorldContext 读取 L1 契约，不横向耦合
 ▼
L1  平级基础引擎（terrain-biomes / atmosphere / physics）
 │   └─ 彼此严格禁止横向 import！跨系统协作只走 L0 WorldContext + EventBus
 ▼
L0  @viz3d/kit-world-sim（contracts.js + index.js）
     └─ 严禁导入任何 L1 / L2 / L3 模块或 worlds/*
```

使用 `$SKILL/scripts/check_world_deps.py` 可对任意 Web 工程或模板目录执行静态 ES Module 依赖门禁，保证零跨层逆向导入、零 L1 横向耦合、零环依赖。

## 星型总线与黑板通信原则

- **零网状依赖**：任何子系统都不直接 `import` 另一个同级子系统，而是通过 `WorldHost` 注入的只读 `WorldContext`（`ctx.get('terrain')`、`ctx.get('atmosphere')`、`ctx.get('physics')`）按 L0 契约调用。
- **同步事件解耦**：天气切换（`onWeatherChange`）、雷击（`onThunderStrike`）、B 模式实体生成（`onEntitySpawned`）统一走 `ctx.events`（`EventBus`）。
- **核心与扩展槽位**：内置 6 大标准契约槽位（`terrain`、`atmosphere`、`physics`、`biome`、`spawner`、`streaming`），同时原生支持任意自定义扩展槽位（如 `audio`、`traffic`、`scenario`），默认排在 `L1 -> L2 -> custom` 之后执行，卸载时按严格逆拓扑序销毁并清空 `DisposalBag`。

## 如何热替换任意子系统

由于所有消费方只依赖 `contracts.js` 中的最小契约接口，热替换任意子系统只需在 `WorldHost` 上重新注册同一槽位：

```js
import { WorldHost, SUBSYSTEM_SLOTS } from '@viz3d/kit-world-sim';

const host = new WorldHost({ worldId: 'sandbox-a', scene, camera, renderer });
host.registerSubsystem(SUBSYSTEM_SLOTS.TERRAIN, analyticTerrain);
host.registerSubsystem(SUBSYSTEM_SLOTS.ATMOSPHERE, skyAtmosV1);
await host.init();

// 运行中零侵入热替换大气子系统：自动 dispose 旧实例后挂入新实现
host.registerSubsystem(SUBSYSTEM_SLOTS.ATMOSPHERE, volumetricAtmosV2);
await skyAtmosV2.init?.(host.context);
```

## 旧世界平滑迁移

使用 `adaptLegacyWorld(legacyMount, { id, tier, terrainQuery })` 可将既有 `IWorldMount` 世界（如 `utsz-campus`、`lord-m-estate`、`firing-range`）原封不动接入 `WorldHost`，自动暴露标准 `terrain` 契约并纳入 `DisposalBag` 生命周期管理。
