# `chores/audio-lib` 透明音频与音乐图鉴技术规范（v1.0）

本规范定义音频与音乐资产仓的目录结构、机器可读 JSON 契约（面向 Agent 透明理解与二次组合）以及 X Dark 三栏听觉工作台前端约束（面向人类极速扫听与分轨试听）。

---

## 1. 资产分类与目录约定

所有重型二进制与静态图鉴产物挂载于仓库忽略目录 `.agents/assets/audio-lib/`（已在 `.gitignore` 中排除），按以下五大桶组织：

| 顶层目录 | 分类标识 | 收纳对象 |
| --- | --- | --- |
| `items/atoms/<slug>/` | `atoms` | 最小原子声源（单次冲击瞬态、单音色、孤立碎石、短风声） |
| `items/sfx/<slug>/` | `sfx` | 复合事件音效（如 155 mm 炮弹爆炸、机械开关、碰撞、UI 反馈） |
| `items/music/<slug>/` | `music` | 乐曲、乐段、动机循环（如《月光·湖畔步道》20 秒独奏钢琴） |
| `items/ambience/<slug>/` | `ambience` | 可无缝循环的环境底噪（湖水微澜、夜风林涛、远城底噪） |
| `banks/<kind>/` | `banks` | 跨资产复用的共享原料：`soundfonts/`（SF2/SFZ）、`impulses/`（IR 冲激响应）、`foley-cc0/`（CC0 开源干声） |
| `compositions/<slug>.json` | `compositions` | 引用多个 `items` 或其 `stems` 的二次组合配方 DAG（纯 JSON，无二进制冗余） |

---

## 2. 单资产契约 `item.json`（`audiolib.item/1.0`）

每个 `items/<category>/<slug>/item.json` 必须满足如下结构：

```json
{
  "schema": "audiolib.item/1.0",
  "id": "sfx/artillery-155mm-250m-incoming",
  "category": "sfx",
  "slug": "artillery-155mm-250m-incoming",
  "title": "155 mm 高爆炮弹 · 250 m 战场完整版",
  "subtitle": "来袭呼啸 + 土壤预震 + 激波鞭裂 + 丘陵滚雷 + 泥石雨",
  "license": "CC0-1.0 / Self-Synthesized",
  "origin": "procedural-python",
  "tags": ["artillery", "155mm", "explosion", "outdoor", "procedural"],
  "audio": {
    "master": "master.mp3",
    "lossless": "master.wav",
    "duration_s": 8.0,
    "sample_rate": 48000,
    "channels": 2,
    "loopable": false,
    "anchor_s": 1.35
  },
  "musical": {
    "key": null,
    "bpm": null
  },
  "metrics": {
    "rms_db": -18.43,
    "peak_db": -0.80,
    "crest_db": 17.63,
    "lr_corr": 0.643,
    "peak_asymmetry": 0.223,
    "tail_rms_db": -87.6,
    "bands": {
      "sub_20_80": 0.492,
      "body_80_500": 0.326,
      "mid_500_2k": 0.127,
      "high_2k_12k": 0.052
    }
  },
  "stems": [
    {
      "id": "incoming",
      "label": "来袭呼啸",
      "role": "pre-impact-air-shear",
      "file": "stems/incoming.mp3",
      "gain": 1.0,
      "notes": "宽带气流撕裂与下滑音高，-1.15 s 至起爆瞬时截断"
    }
  ],
  "recipe": {
    "kind": "python-dsp",
    "entrypoint": "recipe/render_155mm.py",
    "files": ["recipe/blast_physics.py", "recipe/layer_shock_shrapnel.py"],
    "params": {
      "distance_m": 250.0,
      "charge_kg": 9.5,
      "terrain": "open_hills",
      "with_incoming": true
    },
    "reproduce_cmd": ".venv/bin/python recipe/render_155mm.py --version v2"
  },
  "preview": {
    "peaks": "preview/peaks.json",
    "spectrogram": "preview/diag.png"
  },
  "composition": {
    "uses_banks": [],
    "uses_items": []
  },
  "description": "面向 Agent 与人类的完整声学说明。"
}
```

### 校验不变量（由 `build_registry.py` 强制执行）
1. `id` 必须严格等于 `f"{category}/{slug}"`，且与目录路径 `items/<category>/<slug>/` 一致。
2. `audio.master` 指向的文件必须真实存在；所有列出的 `stems[].file`、`recipe.files[]`、`preview.spectrogram`（若非空）必须真实存在，零断链。
3. 若 `preview/peaks.json` 不存在或比 `master.mp3` 更旧，且启用 `--sync`，`build_registry.py` 自动通过 `ffmpeg` 解码抽取 240 段对称峰值包络写入 `preview/peaks.json`。
4. `composition.uses_items` 与 `compositions/*.json` 的所有引用必须存在且构成无环有向图（DAG），存在断链或环路时 `--verify` 返回非零退出码。

---

## 3. 二次组合配方契约 `compositions/<slug>.json`（`audiolib.composition/1.0`）

面向 Agent 进行跨资产再组合时，无需复制大体积音频，只需声明轻量纯 JSON 配方：

```json
{
  "schema": "audiolib.composition/1.0",
  "id": "comp/night-lakeside-distant-shell",
  "title": "夜湖钢琴与远谷炮鸣（示范组合配方）",
  "description": "示范 Agent 如何把两个无关资产按时间偏移与增益重新组合成新叙事场景。",
  "duration_s": 22.0,
  "tracks": [
    {
      "source_item": "music/moonlight-lakeside-piano",
      "stem": null,
      "offset_s": 0.0,
      "gain_db": 0.0,
      "loop": false
    },
    {
      "source_item": "sfx/artillery-155mm-550m-valley",
      "stem": null,
      "offset_s": 11.2,
      "gain_db": -12.0,
      "loop": false
    }
  ]
}
```

`build_registry.py` 在聚合只读 `registry.json`（`audiolib.registry/1.0`）时，会自动为每个 `item` 反向计算 `used_by` 列表（类似 3D 图鉴的“全部使用位置”），让 Agent 与检视器都能一眼看到某条资产被哪些组合场景引用。

---

## 4. X Dark 音频图鉴前端四层正交约束

- **L1 Tokens**：正交复制 `chores/frontend-style/assets/themes/x-dark/tokens.css` 并仅在 `tokens.css` 末尾追加音频语义扩展变量（如 `--fs-wave-idle`、`--fs-wave-played`、`--fs-wave-cursor`）。
- **L2 Layout**：`styles/layout_workbench.css` 纯空间拓扑——顶部固定筛选条 + 左侧窄分类导航 + 中间高密度波形扫听流 + 右侧透明解剖检视器，零视觉字面量。
- **L3 Components & Icons**：复用 `frontend-style/assets/core/components.css` 与 `icons/fs-icon.js`（48 枚 ChatGPT Minimal 图标），严格遵守纯图标按钮 + `[data-fs-tooltip]` 铁律。
- **L4 Audio Engine & Canvas**：
  - 所有 Canvas 波形条通过 `window.FrontendStyleTheme.readTokens()` 动态读取色值，JS 源码零 `#hex`。
  - 播放采用原生 `Web Audio API` + `<audio>`（单主轨秒播）与同步多轨 `AudioBufferSourceNode`（右侧分轨点击 `S` 独奏 / `M` 静音实时混音试听），快捷键支持 `Space` 播停、`↑`/`↓` 切条、`L` 循环。
  - 交付前必须通过 `frontend_style.py lint <web-dir> --check-js` 0 报错。
