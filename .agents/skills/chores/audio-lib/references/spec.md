# `chores/audio-lib` 透明音频与音乐图鉴技术规范（v1.1）

本规范定义音频与音乐资产仓目录结构、机器可读 JSON 契约、感知响度与 7 项质检门禁、空间场地/距离/审美预设表、声明式批量入库清单以及 X Dark 调音台前后端协议。全规范严格遵守**零人名物理/数学术语**约定。

---

## 1. 资产分类与目录约定

所有重型二进制与静态图鉴产物挂载于仓库忽略目录 `.agents/assets/audio-lib/`（已在 `.gitignore` 中排除），按五大桶组织：

| 顶层目录 | 分类标识 | 收纳对象 |
| --- | --- | --- |
| `items/atoms/<slug>/` | `atoms` | 最小原子声源（单次冲击瞬态、单音色、孤立碎石、短风声） |
| `items/sfx/<slug>/` | `sfx` | 复合事件音效（武器射击、爆炸、机械机关、碰撞、人声/兽鸣、UI 反馈） |
| `items/music/<slug>/` | `music` | 乐曲、乐段、器乐演奏、声乐/合唱与动机循环 |
| `items/ambience/<slug>/` | `ambience` | 可无缝循环的环境底噪（风雪、湖水、林涛、室内氛围、远城底噪） |
| `banks/<kind>/` | `banks` | 跨资产复用共享原料：`soundfonts/`、`impulses/`、`foley-cc0/` |
| `compositions/<slug>.json` | `compositions` | 引用多个 `items` 或其 `stems` 的二次组合配方 DAG（纯 JSON，无二进制冗余） |

---

## 2. 单资产契约 `item.json`（`audiolib.item/1.0`）

每个 `items/<category>/<slug>/item.json` 必须满足如下结构（含 K 加权 `lufs` 与 4 倍过采样 `true_peak_db`）：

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
  "musical": { "key": null, "bpm": null },
  "metrics": {
    "lufs": -13.20,
    "true_peak_db": -0.78,
    "rms_db": -18.43,
    "peak_db": -0.80,
    "crest_db": 17.63,
    "lr_corr": 0.643,
    "clipped_samples": 0,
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
      "notes": "宽带气流撕裂与下滑音高，起爆瞬时截断"
    }
  ],
  "recipe": {
    "kind": "python-dsp",
    "entrypoint": "recipe/render_155mm.py",
    "files": ["recipe/blast_physics.py"],
    "params": { "distance_m": 250.0, "charge_kg": 9.5 },
    "reproduce_cmd": ".venv/bin/python recipe/render_155mm.py"
  },
  "preview": {
    "peaks": "preview/peaks.json",
    "spectrogram": "preview/diag.png"
  },
  "composition": { "uses_banks": [], "uses_items": [] },
  "description": "面向 Agent 与人类的完整声学说明。"
}
```

### 2.1 分品类感知响度目标（K 加权 LUFS）

由 `dsp_core.CATEGORY_TARGET_LUFS` 统一定义，避免纯 RMS 标定导致低频过轰或高频刺耳：

| 品类标识 | 目标感知响度 | 真峰值上限 | 说明 |
| --- | --- | --- | --- |
| `weapon` | `-11.5 LUFS` | `-1.0 dBTP` | 枪械/近场重火器，高瞬态冲击 |
| `impact` | `-12.0 LUFS` | `-1.0 dBTP` | 爆炸/碰撞/破冰重击 |
| `music` | `-14.0 LUFS` | `-1.0 dBTP` | 原创配乐/器乐/交响，与主流流媒体对齐 |
| `vocal` | `-15.0 LUFS` | `-1.0 dBTP` | 独唱人声/圣咏重铸，留足动态呼吸 |
| `mechanism` | `-18.0 LUFS` | `-1.0 dBTP` | 机械门栓/钟摆/机关细节 |
| `ambience` | `-21.0 LUFS` | `-1.0 dBTP` | 铺底环境音，混音叠加不抢前景 |

### 2.2 注册表校验不变量（`build_registry.py`）

1. `id` 必须严格等于 `f"{category}/{slug}"`，且与目录路径 `items/<category>/<slug>/` 一致。
2. `audio.master`、`stems[].file`、`recipe.files[]`、`preview.spectrogram`（非空时）必须真实存在，零断链。
3. 启用 `--sync` 时，缺失或过期的 `preview/peaks.json` 自动由 `ffmpeg` 提取 240 段对称峰值包络。
4. `composition.uses_items` 与 `compositions/*.json` 的全部引用必须存在且构成无环有向图（DAG），反向生成 `used_by` 列表；存在断链或环路时 `--verify` 返回非零退出码。

---

## 3. 上架前 7 项硬门禁（`audit_asset.py`）

任何新生成资产在调用 `ingest_manifest.py` 入库前默认经过以下 7 项自动化校验：

| 门禁 ID | 检查内容 | 通过阈值 |
| --- | --- | --- |
| `1_spec` | 主轨与全部分轨音频规格 | `48000 Hz`、双声道立体声、非空 |
| `2_clipping_true_peak` | 样本削波与 4 倍过采样真峰值 | `clipped_samples == 0` 且 `true_peak_db <= -0.1 dBTP` |
| `3_linear_sum` | 线性透明分轨求和一致性 | 元数据误差 `< 1e-12`；存在无损 `stems/*.wav` 时直接求和误差 `< 1e-6` |
| `4_loudness_dynamics` | K 加权感知响度与立体声相位 | `lufs > -45.0`、`lr_corr >= -0.35`（防反相抵消） |
| `5_band_energy` | 四频段能量占比有效性 | `sub_20_80` / `body_80_500` / `mid_500_2k` / `high_2k_12k` 合法且非静音 |
| `6_seam_or_tail` | 循环接缝或单发尾噪 | 循环资产 `seam_jump_ratio < 0.03`；单发资产末尾 0.25 s RMS `WAV < -95 dBFS` / `MP3 < -65 dBFS` |
| `7_terminology` | 零人名物理/数学术语扫描 | `recipe/` 与元数据 JSON 扫描命中数为 `0` |

---

## 4. 组合配方契约 `compositions/<slug>.json`（`audiolib.composition/1.0`）

组合配方以纯 JSON 声明多轨编排与可选的 `mastering` 空间/距离/审美参数，可由前端自由组合台实时试听，也可由 `render_composition.py` 离线渲染为 48 kHz 无损母带（默认 `-14.0 LUFS`、`-0.8 dBTP` 零削波）：

```json
{
  "schema": "audiolib.composition/1.0",
  "id": "comp/palace-choir-horizon",
  "title": "白玉圣殿多声部组合",
  "description": "示范带空间场地、距离剖面与审美调制的组合配方。",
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
      "source_item": "ambience/arctic-blizzard-gale",
      "stem": null,
      "offset_s": 0.0,
      "gain_db": -10.0,
      "loop": true
    }
  ],
  "mastering": {
    "venue_ir": "celestial_hall",
    "reverb_mix": 0.28,
    "distance": "mid_100m",
    "aesthetic": "ethereal",
    "target_lufs": -14.0
  }
}
```

### 4.1 8 大物理声学场地 IR（`ir_vault.VENUES`）

所有场地 IR 均由几何早期反射 + 四频段差异衰减散射尾构成，逐声道单位能量归一，末尾平滑静音：

| Venue ID | 中文名称 | 典型混响时长 (`rt60_s`) | 声学特征 |
| --- | --- | --- | --- |
| `dry_studio` | 棚录极干参考 | `0.16 s` | 强吸声控制室、极短早期反射与干脆瞬态 |
| `dark_study` | 暗木书房 | `0.65 s` | 温润木质书架与帘幕吸声、中低频柔和 |
| `concrete_alley` | 混凝土巷战窄街 | `1.15 s` | 双侧硬墙拍击反射与城市混凝土中高频泛音 |
| `steel_turret` | 密闭厚钢装甲炮塔 | `0.55 s` | 紧凑近壁高反射集群与内敛钢板模态共振 |
| `carrier_deck` | 航母开阔海面钢甲板 | `1.65 s` | 贴地钢面反射、舰岛远壁回声与海空散射 |
| `mountain_valley` | 高原山脊与深谷 | `3.80 s` | 长前延迟、逐级暗化双侧崖壁回声与深谷滚雷 |
| `celestial_hall` | 白玉巨构圣殿 | `4.20 s` | 宏大穹顶前延迟、石柱早期反射与绵长尾韵 |
| `underground_bunker` | 地下混凝土军械掩体 | `2.20 s` | 低频驻留、低矮顶板拍击与暗沉掩体混响 |

### 4.2 4 档距离与遮挡剖面（`ir_vault.DISTANCES`）

| Distance ID | 中文名称 | 声学处理 |
| --- | --- | --- |
| `close` | 贴脸近场 | 全频直达声主导，保留完整瞬态锐度 |
| `mid_100m` | 100 m 中距 | 中距户外空气高频吸收 + 轻微地面早期反射 |
| `far_500m` | 500 m 远谷 | 显著空气高频衰减 + 大气散射瞬态软化 + 远谷余韵 |
| `occluded` | 隔墙/掩体遮挡 | 强中高频衍射衰减，保留墙体透传低中频体量 |

### 4.3 6 档审美调制预设（`render_composition.AESTHETICS`）

| Aesthetic ID | 中文名称 | 核心调制特征 |
| --- | --- | --- |
| `neutral` | 标准平衡 | 直通无染色 |
| `darker` | 更暗沉深邃 | 120 Hz `+2.5 dB`、3.5 kHz 以上 `-4.5 dB`、轻微饱和温润 |
| `ethereal` | 更空灵圣洁 | 280 Hz `-2.5 dB` 去闷、6 kHz `+2.5 dB` 空气感、侧声道展宽 `1.25x` |
| `epic` | 更宏大史诗 | 75 Hz `+3.0 dB`、2.8 kHz `+2.0 dB`、声场展宽 `1.12x` + 微瞬态增强 |
| `intimate` | 更贴耳干爽 | 侧声道收束 `0.72x`、3.2 kHz `+2.0 dB`、自动收敛湿声尾音（`0.42x`） |
| `punchy` | 更劲爆脆利 | 110 Hz `+2.5 dB`、4.5 kHz `+3.0 dB`、快速微动态瞬态塑形 |

---

## 5. 声明式批量入库清单 `manifest.json`（`ingest_manifest.py`）

推荐将新资产打包为声明式 `manifest.json` 一次性通过 7 项质检、自动写入 `lufs`/`true_peak_db` 并刷新注册表：

```json
{
  "series": { "id": "my-pack", "title": "专题合集标题", "subtitle": "副标题" },
  "defaults": { "license": "CC0-1.0 / Self-Synthesized", "origin": "procedural-python" },
  "items": [
    {
      "category": "sfx",
      "slug": "example-hit",
      "title": "示例冲击音效",
      "src_dir": "./staging/example-hit",
      "loopable": false,
      "tags": ["impact", "procedural"],
      "stems": [
        { "id": "body", "label": "主体低中频", "role": "body" },
        { "id": "air", "label": "高频空气", "role": "air" }
      ],
      "script": "./scripts/gen_hit.py"
    }
  ],
  "compositions": [
    {
      "slug": "example-scene",
      "title": "示例组合场景",
      "duration_s": 8.0,
      "tracks": [
        { "source_item": "sfx/example-hit", "stem": null, "offset_s": 0.5, "gain_db": 0.0, "loop": false }
      ]
    }
  ]
}
```

---

## 6. 诊断、微表情乐器与多变体工具约定

- **Round-Robin 多变体**：调用 `dsp_core.generate_round_robin_variants(synth_fn, n=4)`，分层生成独立种子、`±1.8%` 微音高、`±6 ms` 起始抖动与 `±1.2 dB` 互补频谱倾斜，消除连续触发的机械感。
- **A/B 放大镜定位**：调用 `ab_inspect.py --a raw.mp3 --b fixed.mp3 --t0 <start> --t1 <end> --out-dir <dir>`，输出样本级局部切片 `a_zoom.mp3`/`b_zoom.mp3`、英文 ASCII 三联诊断图 `ab_diag.png` 与 `ab_report.json`（自动标出 `B - A <= -3.0 dB` 的异常凹陷区间）。
- **微表情乐器与共振峰保持人声重铸**：`music_alchemy.py` 提供 `render_bowed_cello`、`render_epic_brass_horn`、`render_ancient_xiao`、`render_war_taiko_pattern` 四种物理微表情乐器，以及 `recast_vocal_harmony`（10 ms 连续基频跟踪 + 平滑声道共振峰包络保持 + 4 轨严格线性透明圣咏母带）。

---

## 7. X Dark 前端四层约束与后端 REST API（`serve_gallery.py`）

### 7.1 前端四层正交约束

- **L1 Tokens**：正交复制 `chores/frontend-style/assets/themes/x-dark/tokens.css` 并仅在末尾追加音频语义变量。
- **L2 Layout**：`styles/layout_workbench.css` 纯空间拓扑——顶部筛选条 + 左侧分类/系列导航 + 中间波形扫听流与自由组合台 + 右侧透明解剖检视器，零视觉字面量。
- **L3 Components & Icons**：复用 `frontend-style/assets/core/components.css` 与 `icons/fs-icon.js`，遵守纯图标按钮 + `[data-fs-tooltip]` 铁律。
- **L4 Audio Engine & Canvas**：Canvas 色值全部通过 `window.FrontendStyleTheme.readTokens()` 动态读取，JS 源码零 `#hex`；交付前必须通过 `frontend_style.py lint <web-dir> --check-js` 0 报错。

### 7.2 本地服务后端 REST API（`serve_gallery.py`）

在静态文件与 HTTP Range（206）拖动秒跳基础上，提供 4 个本地调音台闭环接口：

| 方法与路径 | 请求 / 参数 | 响应与行为 |
| --- | --- | --- |
| `GET /api/presets` | 无 | 返回 `{venues, distances, aesthetics}` 完整预设目录 JSON |
| `GET /api/venue-ir/<venue_id>.wav` | 合法 `venue_id` | 返回 48 kHz 16-bit 峰值归一立体声场地 IR WAV（内存缓存）供前端 `ConvolverNode` 实时卷积 |
| `POST /api/save-composition` | `{slug?, title, description?, duration_s, tracks[], mastering?}` | 严格拦截路径穿越并校验字段，写入 `compositions/<slug>.json`，调用 `build_registry.py` 热同步并在校验失败时原子回滚 |
| `POST /api/render-composition` | `{format: "mp3"\|"wav", filename?, composition}` | 调用 `render_composition.py` 离线渲染 48 kHz 母带，流式下载并附带 `X-Audio-LUFS`、`X-Audio-TruePeak-dB`、`X-Audio-Clipped` 响应头 |
