# `@viz3d/kit-*` 独立公共行为包库

本目录是面向浏览器原生 ES Module `<script type="importmap">` 的公共 3D 行为包库（纯 `.js` + JSDoc，零打包构建步骤，零图鉴/试玩宿主反向依赖）。

## 在 HTML 中接入

将 `./kits/importmap.json` 的内容嵌入页面 `<head>`：

```html
<script type="importmap">
{
  "imports": {
    "three": "./vendor/package/build/three.module.js",
    "three/addons/": "./vendor/package/examples/jsm/",
    "@viz3d/kit-registry": "./kits/registry/index.js",
    "@viz3d/kit-camera-gta": "./kits/camera-gta/index.js",
    "@viz3d/kit-locomotion-track": "./kits/locomotion-track/index.js",
    "@viz3d/kit-locomotion-wheel": "./kits/locomotion-wheel/index.js",
    "@viz3d/kit-turret-weapon": "./kits/turret-weapon/index.js",
    "@viz3d/kit-biped-parkour": "./kits/biped-parkour/index.js",
    "@viz3d/kit-uav-flight": "./kits/uav-flight/index.js",
    "@viz3d/kit-tour-walkthrough": "./kits/tour-walkthrough/index.js",
    "@viz3d/kit-composition": "./kits/composition/index.js",
    "@viz3d/kit-anim-library": "./kits/anim-library/index.js",
    "@viz3d/kit-materials": "./kits/materials/index.js"
  }
}
</script>
```

## 包清单与边界约定

| 包名 | 入口文件 | 核心职责 |
|---|---|---|
| `@viz3d/kit-registry` | `./kits/registry/index.js` | 读取 `assets/registry.json` 与 `worlds/registry.json`、动态 `import()` 加载单资产/世界模块与回退、Three.js 树显存释放 |
| `@viz3d/kit-camera-gta` | `./kits/camera-gta/index.js` | GTA 追尾 + 1.5s 自动回正 + 速度 FOV + 阻尼震动 / 1P 光学瞄具 / 开顶内构特写相机 |
| `@viz3d/kit-locomotion-track` | `./kits/locomotion-track/index.js` | 履带 154 节点差速驱动（精确 15.15567 m 回路）+ 2 阶扭杆悬架 + 履带车底盘运动学 |
| `@viz3d/kit-locomotion-wheel` | `./kits/locomotion-wheel/index.js` | 通用 4×4/6×6/8×8 多轴轮式驱动：自动车轮探测、$\omega = v/R$ 滚动、阿克曼前轴转向、原地微转弯、车体加减速俯仰与传动轴联动 |
| `@viz3d/kit-turret-weapon` | `./kits/turret-weapon/index.js` | 通用炮塔/枪口偏航俯仰（兼容 `+X` 与 `-Z` 炮管）+ 0-GC 3D 弹道（`apfsds`/`he155`/`pea`/`tracer`/`pistol50`）+ 火球/爆炸/弹坑 + 机械装填状态机 |
| `@viz3d/kit-biped-parkour` | `./kits/biped-parkour/index.js` | 双足跑跳/冲刺/梯子攀爬/翻越/近战连招/突击步兵姿态 + 独立飞龙坐骑挂件 `DragonFlight` |
| `@viz3d/kit-uav-flight` | `./kits/uav-flight/index.js` | 8 旋翼共轴重型无人机飞控、悬停微颤、360° 稳定光电云台与机枪连射 |
| `@viz3d/kit-tour-walkthrough` | `./kits/tour-walkthrough/index.js` | 室内/建筑漫游引擎（`BuildingTour` / `PalaceTour` / `TaiheTour` / `CameraWaypointTour`）+ `MeshoptDecoder` |
| `@viz3d/kit-composition` | `./kits/composition/index.js` | 子模型 DAG 拆解图 `CompositionGraph` + 可插拔预览特效注册表 `registerPreviewFx()` |
| `@viz3d/kit-anim-library` | `./kits/anim-library/index.js` | 独立骨骼动画库运行时：`animations/registry.json` 缓存拉取、骨名映射重绑（含 Root X/Z 锁定）、并发加载与热覆盖合并 |
| `@viz3d/kit-materials` | `./kits/materials/index.js` | 公共 PBR 材质库与实时换肤运行时：`assets/materials/registry.json` 缓存、单例贴图/材质池（含 `MeshPhysicalMaterial` 清漆/虹彩支持）、槽位巡检、单槽热替换、幂等风格预设、无损还原与 JSON 配方导入导出 |
| `@viz3d/kit-terrain-biomes` | `./kits/terrain-biomes/index.js` | 高清多尺度 2.5D 地形与生态渲染包：WebGL2 `DataArrayTexture` 单例池、GLSL 300 es 斜坡自适应三平面/高度混合、Clipmap 足迹与 Poisson 蓝噪散布 |
| `@viz3d/kit-world-sim` | `./kits/world-sim/index.js` | 极薄 L0 世界仿真微内核：6 大子系统契约校验、`DisposalBag`、`EventBus`、`WorldContext`、`WorldHost` 与 `LegacyWorldAdapter` |
| `@viz3d/kit-physics` | `./kits/physics/index.js` | Rapier 0.21.0 WASM 物理世界会话、静态/运动学/动态刚体与角色运动控制器 |
| `@viz3d/kit-wardrobe` | `./kits/wardrobe/index.js` | 角色衣橱/换装运行时 |
| `@viz3d/kit-atmosphere` | `./kits/atmosphere/index.js` | 7 要素通用气象引擎（风/雨/雪/雷电/云/雾/霞）：单向星型 8 模块解耦架构、24h 日月星历与 Rayleigh+Mie 朝晚霞、双层 1-DC 云穹、风驱自适应实例化降水、3D 分叉闪电与光声延迟事件钩子、120FPS 自适应阴影与节流 PMREM |

> 所有包只依赖 `'three'`、`'three/addons/...'` 或其他 `'@viz3d/kit-*'`，绝不反向依赖任何图鉴或试玩宿主代码与具体资产路径。
