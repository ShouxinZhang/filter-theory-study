---
name: audio-lib
description: 透明音频与音乐图鉴（Audio Atlas）资产管线与 X Dark 交互试听宿主：面向 Agent 的分片契约（items/ + stems/ + recipe/ + banks/ + compositions/ → 只读 registry.json v1.0），以及正交复用 frontend-style X Dark 的三栏波形扫听、分轨独奏试听与时频谱检视前端。
---

# chores / audio-lib

面向游戏音效、物理声学合成与原创配乐的透明音频资产管理子技能。与 `3d-viz` 完全对称：轻量的规范、构建器、X Dark 前端模板与单测入 Git；重型音频文件（`.mp3`/`.wav`/`.sf2`/`.ir`）统一挂载于已 `.gitignore` 的 **`.agents/assets/audio-lib/`**。

核心设计原则：**面向 Agent 极致透明可组合**（每个条目均为自描述分片 `item.json` + 分轨 `stems/` + 源码/参数 `recipe/` + 组合配方 DAG），**面向人类清爽极简爽听**（零重型 DAW 负担，专注秒开波形扫听、一键分轨独奏/静音试听与时频诊断检视）。

## 速查

```bash
A=.agents/skills/chores/audio-lib/scripts
VAULT=.agents/assets/audio-lib

# 1. 扫描 items/、banks/、compositions/，自动补全 preview/peaks.json，校验 DAG 并聚合 registry.json
python3 $A/build_registry.py --assets-dir $VAULT --sync

# 2. 仅校验契约、分轨文件存在性与组合 DAG 无环/无断链（CI/提交前门禁）
python3 $A/build_registry.py --assets-dir $VAULT --verify

# 3. 正交复用 frontend-style X Dark 一键生成零构建音频图鉴前端
python3 $A/scaffold_gallery.py --assets-dir $VAULT --theme x-dark --overwrite

# 4. 启动带 HTTP Range（206）拖动秒跳支持的本地音频图鉴预览服务
python3 $A/serve_gallery.py --assets-dir $VAULT --host 127.0.0.1 --port 18771

# 5. 前端风格护栏体检与单元测试
python3 .agents/skills/chores/frontend-style/scripts/frontend_style.py lint $VAULT/web --check-js
python3 -m unittest discover -s .agents/skills/chores/audio-lib/tests -v
```

## 资产仓目录约定（已 gitignore）

```text
.agents/assets/audio-lib/
├── items/<category>/<slug>/   # atoms | sfx | music | ambience
│   ├── item.json              # 元数据、协议、声学指标、stems、recipe、composition 依赖
│   ├── master.mp3             # 320k 试听成片（+ 可选 master.wav 母带）
│   ├── stems/*.mp3            # 独立透明分轨（按同步起点对齐，供人类独奏与 Agent 重组）
│   ├── recipe/                # 可复现脚本 / 参数 JSON / MIDI 乐谱
│   └── preview/               # peaks.json（240 点峰值包络）+ diag.png（对数时频诊断图）
├── banks/                     # 共享原料仓：soundfonts/ | impulses/ | foley-cc0/
├── compositions/*.json        # 跨资产二次组合配方 DAG（供 Agent 读取与重渲）
├── registry.json              # 由 build_registry.py 生成的只读总索引
└── web/                       # 零构建原生 HTML/CSS/JS 图鉴页
```

## 参考

- [references/spec.md](references/spec.md)：`audiolib.item/1.0`、`audiolib.registry/1.0`、`audiolib.composition/1.0` 契约细则与 X Dark 三栏工作台设计规范。
- `references/templates/web-x-dark/`：零硬编码四层正交前端模板（通过 `frontend_style.py lint --check-js`）。
- `tests/test_audio_lib.py`：注册表聚合、波形提峰、DAG 环/断链检测与前端 lint 自动化单测。
