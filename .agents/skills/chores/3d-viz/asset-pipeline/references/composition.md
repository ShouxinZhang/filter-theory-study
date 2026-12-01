# 组合模型清单 v1

一个原型是一件可复用的模型，例如沙发或带家具的客厅。一条从父原型指向子原型的边表示一次实际放置。同款沙发被两间客厅使用时，两个客厅可以指向同一个沙发 ID。从整楼沿边展开可得到每次放置的完整位置，从子件反查这些路径可得到修改一个原型的影响范围。

## 登记

在 manifest v2 的某个资产条目添加 `"composition": "furniture/lounge.json"`。该路径相对于 `assets/manifest.json`。以下为 `assets/furniture/lounge.json` 的示例。

```json
{
  "version": 1,
  "root": "lounge",
  "nodes": [
    {
      "id": "lounge",
      "label": "会客室",
      "children": [
        {"slot": "east", "label": "东侧", "ref": "sofa"},
        {"slot": "west", "label": "西侧", "ref": "sofa"}
      ]
    },
    {
      "id": "sofa",
      "label": "三人沙发",
      "preview": {"file": "seating.glb", "node": "Sofa"},
      "thumbnail": "sofa.webp"
    }
  ]
}
```

| 字段 | 语义 |
| --- | --- |
| `root`、`nodes[].id` | ID 在一份组合清单中唯一且稳定。根可达全部原型，引用形成有向无环图 |
| `label` | 原型或实例的可读名称，可使用中文 |
| `children[].ref` | 指向同一清单中的子原型 ID。多个父原型可以引用它 |
| `children[].slot` | 本次放置在直接父原型内唯一且稳定的标识。结合祖先的 slot 即可区分各实例 |
| `preview.file` | 相对于该组合清单的本地 GLB。整件模型可以直接指定 GLB |
| `preview.node` | 可选。GLB 中唯一的原始节点名，默认场景内该节点子树须有可渲染几何 |
| `thumbnail` | 可选。相对于组合清单的 PNG、JPEG、WebP 或 AVIF |

## 制作与校验

1. 在生成器合并物体前记录部件边界，同时写入实例关系。为在同一 GLB 中独立预览子件，可保留具名子树。已经合批的物件可由相同源几何单独导出。
2. 给每个叶原型提供 `preview`。装配节点可以只声明子件；需要整件预览时也可提供几何。预览资源可共享。
3. 路径使用相对本地文件名并限定于站点内。可以从 `assets/` 引用同级的发布资源目录。使用原始文件名，包括中文与空格。资源文件必须存在，预览节点名须精确匹配导出的名称。
4. 运行 `manifest_sync.py`。它沿根核对节点可达性、重复 ID、重复放置、循环、几何和缩略图；被引用的 GLB 及缩略图计入现有孤儿文件检查。未声明 `composition` 的 v2 条目仍按原有资产契约检查。

## 双向依赖索引（`dependsOn` / `usedBy` / `compositionMeta`）

在 v3.0.0 只读总表聚合阶段，`build_registry.py --sync` 会自动扫描全部资产的 `entries.composition`（`composition.json`），递归展开跨资产引用计数（按 `edge.count` 沿祖先链相乘并防循环），为每条资产自动注入双向索引字段，无需人工维护反向引用：

```json
{
  "id": "furniture.sofa_3seat",
  "compositionMeta": {
    "role": "atomic_part",
    "dependsOnCount": 0,
    "usedByCount": 2
  },
  "dependsOn": [],
  "usedBy": [
    {
      "id": "architecture.lounge_hall",
      "title": "会客大厅",
      "category": "architecture",
      "count": 4,
      "thumbnail": "./items/architecture/lounge_hall/thumb.webp"
    }
  ]
}
```

### 字段与角色语义

| 字段 / 角色 | 语义与生成规则 |
| --- | --- |
| `dependsOn` | 向下依赖列表：`[{ id, count }]`，仅收录在 `registry.json` 中真实存在且 `id != self` 的外部子资产，按 `(-count, id)` 降序稳定排列 |
| `usedBy` | 向上被复用列表：`[{ id, title, category, count, thumbnail? }]`，由所有父装配体的 `composition.json` 反向汇总；若父清单根节点声明了本地合法 `thumbnail`，自动归一化为 `./` 相对站点路径 |
| `compositionMeta.role` | 自动判定资产在依赖图中的角色：<br>- `assembly`：自身声明了 `entries.composition`（总装体或中层子装配体，可同时拥有 `dependsOn` 与 `usedBy`）；<br>- `atomic_part`：无自身 `composition`，但 `usedBy.length > 0`（叶子原子件）；<br>- `standalone`：既无 `composition` 也未被其他资产引用（独立资产） |
| `compositionMeta.dependsOnCount` / `usedByCount` | 分别等于 `len(dependsOn)` 与 `len(usedBy)`，供图鉴列表徽章与筛选器零遍历读取 |

### 叶子原子件反查契约

- 叶子原子件（`role === "atomic_part"`）无需重复编写空的 `composition.json`；
- 只要任意父资产的 `composition.json` 中节点边的 `ref` 命中该原子件的全局 `id`，`build_registry.py --sync` 就会自动在原子件条目生成 `usedBy`；
- 图鉴前端依据 `Boolean(entries.composition) || usedBy.length > 0` 点亮依赖图入口按钮，使修改任意原子件前即可反向追溯全部受影响的父装配体并一键跳转检视。
