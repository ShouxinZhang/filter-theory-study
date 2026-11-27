# 学术论文中/英文重建与入库标准工作流（SOP）

本规范沉淀自仓库经典滤波论文集（1960、1993 中/英、1997、2008 双篇）的实战经验，统一约束后续每一篇参考文献从仿真出图、双语写作、双向 TeX 互换到交付验收的全流程。

## 1. 资产布局与命名约定

- 论文库根目录：`co-work 资产/tex-论文/论文集/`（各篇平级平铺，供 `html_tex_doc.py serve --library` 两层自动发现；侧边栏收纳夹为纯前端 `localStorage` 虚拟分组，不搬动磁盘路径）。
- 目录命名：
  - 中文版：`<结构化主题短名><年份>/`（如 `线性滤波与预测1960/`、`自举粒子滤波1993/`、`无迹非线性滤波1997/`），不使用学者姓名冠名。
  - 英文版：`<中文目录名>-en/`（如 `自举粒子滤波1993-en/`），按需建立。
- 论文目录纯度红线：
  - 论文目录仅保存受控 Markdown（`html/src/*.md`）、`macros.tex`、`refs.bib`、成品矢量图（`html/src/figs/*.{svg,pdf}`）、`html/texsync.json` 与父级 XeLaTeX 工程（`main.tex`、`preamble.tex`、`sections/*.tex`、`build.sh`），以及屏蔽 `build/`、`outputs/`、`mathcache/` 的两级 `.gitignore`。
  - **严禁在论文目录存放 `.py` 仿真/出图脚本或中间数据**；仿真与出图源码统一归档至 `charts/references/examples/<paper-slug>/`，中间仿真产物放 `.agents/.tmp/task/.../outputs/`。

## 2. 中/英文版写作与版式硬规范

### 2.1 `main.md` 前置块与双语差异

| 项目 | 中文版（默认） | 英文版（`lang: en`） |
| --- | --- | --- |
| Frontmatter | `title`, `macros: macros.tex`, `bib: refs.bib`, `bib_order: file` | 同左，额外声明 `lang: en` |
| 摘要标题 | `<p class="h2">摘要</p>` | `<p class="h2">Abstract</p>` |
| 术语体系 | 严格遵守仓库 `习惯.md` 零人名术语（人名仅限副标题作者、脚注出处与 `refs.bib`） | 保留原刊标准学术英文术语 |
| 编号与导言 | 自动使用「图 / 表 / 式 / 参考文献」与中文 `ctexart` 导言 | 自动切换 `Fig. / Table / Eq. / References` 与英文导言 |

### 2.2 统一正文版式（零例外）

- **严禁无底本默写（底本强制门禁）**：启动论文重建前必须确认本地已有原刊 PDF（先检索仓库、任务 `inputs/` 与 `~/Downloads/`，公开预印本可直接拉取 arXiv）；若仍缺失原刊 PDF，必须立即停止并向用户显式回报，严禁静默降级为“凭记忆结构化重构”或擅自增删原刊章节。
- **严禁正文内联目录**：`main.md` 中不得放置 `<!--TOC-->`（目录统一由右上角 `☰ 目录` 抽屉承担）。
- **固定阅读顺序**：`<header class="title">` → 显式「摘要 / Abstract」标题与斜体摘要 → 正文各章（`01_*.md` 起严格按原论文自然章节结构划分，不强凑固定章数）→ 结论与参考文献（含 `<!--REFS-->` 与 `<!--FOOTNOTES-->`，切勿误写 `<!--BIB-->`）→ 文末固定文件 `99_审核与校勘附录.md`（`# 审核与校勘附录 {#sec:audit}`）。
- **审核细节置文末**：译校说明、底本核验边界、符号对照表（映射 `习惯.md`）、数值复现指标核对表与门禁核查结果一律放入文末附录，严禁挡在摘要与引言之间。
- **Markdown/TeX 兼容细节**：
  - 定理/命题/注块采用 `::: 命题 {#prop:x}`（空格分隔），闭合 `:::` 前必须留空行，防止被列表或公式块吞并；
  - **算法伪代码规范**：含循环缩进与公式的伪代码须独立存为 `src/algs/<name>.tex`（配合 `src/alg2e.tex` 与 `src/common.tex` 的 `algorithm2e` 独立框），并在正文中用 `![标题](algs/<name>.tex){#alg:x}` 引用；禁止用 `::: 定义 {#alg:x}` 或平铺 Markdown 列表硬拼伪代码；
  - **围栏代码块规范**：支持标准 ` ```lang ` / `~~~lang` 代码块，HTML 侧自动离线语法高亮、显示语言角标并提供一键复制按钮，TeX 侧由 `texsync` 逐字节无损互转为 `\begin{htdcode}[lang]...\end{htdcode}`（基于 `fvextra` 原生兼容 UTF-8 中文注释、自动折行与跨页）；
  - 行间公式 `$$` 紧贴上文句段时**不得留空行**（保持 `tight-top` 与 TeX 段内连续）；闭合 `$$` 后若紧接同段续句（如 `其中`、`这里`、`式中`、`即`、`从而`）同样**不得留空行**（保持 `tight-bot` 与 `p.cont` 无首行缩进），仅另起新段时留空行（交付自检对此按提示告警而非强阻断）；
  - 图题注与表格中的数学符号一律使用 LaTeX `$...$`，禁止裸 Unicode 希腊字母或下标（如 `κ`、`σ`、`x₅`），避免 XeLaTeX 缺字警告；
  - 含子图的插图（尤其是主论文 `非线性滤波/`）须在图题注或对应正文中逐一解释各子图内容与含义，不得只解释总图而遗漏子图；
  - 列表环境统一仅使用无数字编号（`- ` / `itemize`，不需按号引用时）与数字编号（`1. ` / `enumerate`，需按号引用或强调顺序时），避免行内或相邻列表混用 `（i）`、`（1）` 等杂项编号；
  - 文献引用区分上标角标与行内平齐：作句尾/词尾附注时写 `[@k]`（渲染为上标 `<sup class="cites">` ↔ TeX `\cite{k}`）；作句子主语/宾语（如「参见 `[@k|i]`」「文献 `[@k|i]`」）时写 `[@k|i]`（对齐 `{@eq:1|n}` 风格，亦兼容 `[@k|inline]`，渲染为行内 `<span class="cites-inline">` ↔ TeX `\onlinecite{k}`）；
  - 数学记号统一遵守 `习惯.md`（矩阵转置 $\bm{A}^{\mathrm{T}}$、迹 $\operatorname{tr}(\cdot)$、预测/后验上标 $-, +$、期望 $\mathbb{E}[\cdot]$、概率 $\mathbb{P}(\cdot)$）。

## 3. 数据仿真与真 MathJax 矢量出图

- 确定性仿真：`charts/references/examples/<paper-slug>/simulate_<paper>.py` 优先使用 Python 标准库与固定随机种子，接收 `--out-dir` 输出 `sim_data.json` 与 `sim_summary.json`；正文引用的全部数值必须直接取自 `sim_summary.json`，严禁编造或近似手填。
- 解耦出图：`build_<paper>_charts.py` 调用 `htd_charts.Chart` 与 `export_pdfs_via_chrome`（详见 [charts/references/spec.md](../charts/references/spec.md)）：
  - 图内全部数学表达式显式使用 `$...$` 并保持 `strict_math=True`（经 `mathjax_svg.mjs` 转为自包含矢量 `<path>`）；
  - 坐标轴范围须完整包络关键峰值与标注，配合 `add_callout()` 自动钳位杜绝标注压盖标题、副标题或图例；
  - 中文版脚本内置违禁人名术语正则自检；
  - 成品 `fig*.svg`（带 `data-htd-inline="1"`）与同名 `fig*.pdf` 写入目标论文 `html/src/figs/`。

## 4. 构建闭环与交付前强制门禁

```bash
S=.agents/skills/chores/html-tex-doc/scripts/html_tex_doc.py
D="co-work 资产/tex-论文/论文集/<论文目录>"

python3 $S lint "$D/html"                         # 0. 模块化静态检查（可选 --fix --apply 幂等修复）
python3 $S build "$D/html"                        # 1. 构建无分页 HTML 站点（自动执行 lint 阻断 + 公式预渲染 + 内联 SVG）
python3 $S export-tex "$D/html" --init-tex --apply -f   # 2. 生成/同步父级 XeLaTeX 工程与 texsync.json
python3 $S import-tex "$D" --check                # 3. 校验双向往返 0 diff
bash "$D/build.sh"                                # 4. 编译 XeLaTeX 输出 outputs/main.pdf
```

交付前必须逐项通过以下 5 条门禁（缺一不可）：

- **HTML 结构检**：`index.html` 中 `<nav class="toc"` 计数为 `0`；显式 `<p class="h2"...>摘要</p>`（或 `Abstract`）存在；`id="ref-r..."` 参考文献条数与 `id="fn-..."` 脚注条数非空且与源一致。
- **双形态与纯度检**：`import-tex --check` 为 `0` diff，`pdfinfo "$D/outputs/main.pdf"` 正常出页且无缺字报错；论文目录内 `.py` 文件数为 `0`；`git status -uall` 无 `build/`、`outputs/`、`mathcache/` 泄漏。
- **术语合规检**：中文版全部 `.md` 与 `.svg` 扫描违禁人名术语命中为 `0`。
- **技能与单测检**：`python3 .agents/skills/meta-skill/scripts/skill_ctl.py lint` 0 警告；如改动了引擎代码，对应 `tests/` 全绿。
- **实图视觉目视复核（不可跳过）**：用无头 Chrome 截取暗色与浅色模式下的关键数据图，逐张用 `read_file` 目视确认图内公式均为真 MathJax 矢量字形，且标题、副标题、图例、曲线与标注零重叠、无越界。
