---
name: audio-lib
description: 透明音频与音乐图鉴（Audio Atlas）工业化工具链与 X Dark 审美调音台：覆盖可复用声学合成核心（LUFS/真峰值/双二阶/多变体）、8 场地 IR 与 4 档距离库、微表情乐器与共振峰保持人声重铸、7 项硬门禁体检、A/B 放大镜诊断、声明式批量入库、离线 DAG 组合渲染，以及支持保存与母带导出的 X Dark 图鉴宿主。
---

# chores / audio-lib

面向游戏音效、物理声学合成与原创配乐的透明音频资产工业化工具链。轻量的规范、10 个脚本工具、X Dark 前端模板与自动化单测入 Git；重型音频与图鉴产物统一挂载于已 `.gitignore` 的 **`.agents/assets/audio-lib/`**。

核心设计原则：**面向 Agent 极致透明可组合**（自描述分片 `item.json` + 严格线性相加分轨 `stems/` + 可复现源码 `recipe/` + 纯 JSON 组合配方 DAG），**面向人类极速爽听与审美调音**（秒开波形扫听、分轨独奏、场地/距离/审美实时调音台与离线母带导出）。

## 10 个核心脚本速查

统一使用仓库环境 `.venv/bin/python` 运行，设 `A=.agents/skills/chores/audio-lib/scripts`，`VAULT=.agents/assets/audio-lib`：

| 脚本 | 定位 | 典型命令 / 调用方式 | 何时使用 |
| --- | --- | --- | --- |
| `dsp_core.py` | 共享声学 DSP 核心库 | `import dsp_core`（LUFS / 4x dBTP / 双二阶 / 透明母带 / Round-Robin / 三联诊断图） | 编写任何新合成/母带脚本时直接复用 |
| `ir_vault.py` | 8 场地 IR + 4 档距离引擎 | `.venv/bin/python $A/ir_vault.py --list` / `--input in.wav --output out.wav --venue celestial_hall --wet 0.25 --distance mid_100m` | 为音效/音乐赋予统一物理空间与远近遮挡 |
| `music_alchemy.py` | 微表情乐器 + 参数人声重铸 | `.venv/bin/python $A/music_alchemy.py vocal-recast --input raw.wav --out-dir out/ --transpose 2 --harmony 0,-5,7` | 合成大提琴/铜管/洞箫/战鼓，或保持共振峰移调与多声部圣咏重铸 |
| `audit_asset.py` | 上架前 7 项硬门禁体检 | `.venv/bin/python $A/audit_asset.py <asset_dir> [--script gen.py] [--json]` | 单资产产出后、入库前强制质检 |
| `ab_inspect.py` | A/B 放大镜与凹陷定位 | `.venv/bin/python $A/ab_inspect.py --a raw.mp3 --b fixed.mp3 --t0 17.0 --t1 21.0 --out-dir ab_out/` | 人声提纯/母带对比，定位 50 ms 能量凹陷并导出局部试听切片 |
| `ingest_manifest.py` | 声明式一键质检与上架 | `.venv/bin/python $A/ingest_manifest.py manifest.json --assets-dir $VAULT` | 批量将新资产与组合配方入库并自动同步注册表 |
| `render_composition.py` | 离线 48 kHz DAG 渲染器 | `.venv/bin/python $A/render_composition.py comp.json --assets-dir $VAULT --out-mp3 mix.mp3 --venue celestial_hall --aesthetic epic` | 将组合配方渲染为带空间/距离/审美调制的母带 WAV/MP3 |
| `build_registry.py` | 注册表聚合与 DAG 门禁 | `.venv/bin/python $A/build_registry.py --assets-dir $VAULT --sync` / `--verify` | 提取 240 点峰值包络、校验零断链无环并生成只读 `registry.json` |
| `scaffold_gallery.py` | X Dark 前端一键脚手架 | `.venv/bin/python $A/scaffold_gallery.py --assets-dir $VAULT --theme x-dark --overwrite` | 生成或刷新零构建图鉴与自由组合台前端 |
| `serve_gallery.py` | Range 预览 + 调音台 API | `.venv/bin/python $A/serve_gallery.py --assets-dir $VAULT --host 127.0.0.1 --port 18771` | 启动本地试听服务（支持 206 秒跳与 `/api/*` 预设/IR/保存/导出） |

### 质检与回归门禁

```bash
# 前端四层风格护栏体检
.venv/bin/python .agents/skills/chores/frontend-style/scripts/frontend_style.py lint $VAULT/web --check-js

# 全工具链与后端 API 自动化单元测试
.venv/bin/python -m unittest discover -s .agents/skills/chores/audio-lib/tests -v
```

## 实战沉淀铁律

1. **双耳实听优先**：量化指标只是底线，关键人声与核心音效必须配合 `ab_inspect.py` 导出局部切片并双耳实听复核，防止高音弱句误伤或相位发空。
2. **严格线性分轨零削波**：所有多轨母带须通过 `dsp_core.transparent_mix_and_master` 对全部分轨施加一致平滑增益，保证浮点母带 `max(|sum(stems) - master|) < 1e-12`、`clipped_samples == 0`、`true_peak_db <= -0.1 dBTP`（推荐 `-1.0 ~ -0.8 dBTP`）。
3. **分品类 K 加权感知响度（LUFS）**：武器 `-11.5`、冲击 `-12.0`、音乐 `-14.0`、人声 `-15.0`、机械 `-18.0`、环境 `-21.0 LUFS`；组合配方默认母带 `-14.0 LUFS` / `-0.8 dBTP`。
4. **统一场地与距离声学**：空间混响与远近衰减统一调用 `ir_vault.py`（8 大单位能量归一场地 IR + 4 档距离/遮挡剖面），避免在配方脚本中各写一套简易回声。
5. **Round-Robin 多变体防机械连发**：高频单发资产（枪声/脚步/打击）使用 `dsp_core.generate_round_robin_variants` 生成 4 变体（独立种子 + `±1.8%` 音高 + `±6 ms` 抖动 + `±1.2 dB` 频谱倾斜）。
6. **多声部安全人声处理**：人声去噪后用 `ab_inspect.py` 查验 50 ms 帧差无异常凹陷（`<= -3 dB`）；人声移调与圣咏合唱采用 `music_alchemy.recast_vocal_harmony` 保持声道共振峰包络。
7. **自由组合台保存与导出闭环**：前端实时试听支持场地/距离/审美预设，经 `POST /api/save-composition` 校验写回 `compositions/*.json` 并热刷新 `registry.json`，经 `POST /api/render-composition` 离线导出母带音频。
8. **零人名物理/数学术语**：脚本、元数据、文档与诊断图标签均禁用带人名的物理/数学名词，由 `audit_asset.py` Gate 7 自动拦截。

## 资产仓目录约定（已 gitignore）

```text
.agents/assets/audio-lib/
├── items/<category>/<slug>/   # atoms | sfx | music | ambience
│   ├── item.json              # 元数据、协议、LUFS/dBTP 指标、stems、recipe、DAG 依赖
│   ├── master.mp3             # 320k 试听成片（+ 可选 master.wav 无损母带）
│   ├── stems/*.mp3            # 独立透明分轨（按同步起点对齐，供人类独奏与 Agent 重组）
│   ├── recipe/                # 可复现脚本 / 参数 JSON / 乐谱
│   └── preview/               # peaks.json（240 点峰值包络）+ diag.png（英文 ASCII 三联诊断图）
├── banks/                     # 共享原料仓：soundfonts/ | impulses/ | foley-cc0/
├── compositions/*.json        # 跨资产二次组合配方 DAG（含可选 mastering 空间/审美段）
├── registry.json              # 由 build_registry.py 生成的只读总索引
└── web/                       # 零构建原生 HTML/CSS/JS X Dark 图鉴与自由组合台
```

## 参考

- [references/spec.md](references/spec.md)：`audiolib.item/1.0`、`audiolib.composition/1.0`（含 `mastering` 扩展）、`manifest.json`、7 项体检门禁、8 场地/4 距离/6 审美预设表与后端 REST API 契约。
- `references/templates/web-x-dark/`：零硬编码四层正交前端模板（通过 `frontend_style.py lint --check-js`）。
- `tests/test_audio_lib.py`：覆盖全 10 个脚本与后端 API 的自动化单元测试。
