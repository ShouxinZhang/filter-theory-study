# Bengtsson, Bickel, & Li (2008) 仿真与科研数据图范例

本目录存放 Bengtsson、Bickel 与 Li（2008）*Curse-of-dimensionality revisited: Collapse of the particle filter in very large scale systems*（IMS Collections, Vol. 2, pp. 316–334）中文校订版的纯 Python 确定性仿真脚本与 `htd_charts` 出图脚本。

## 文件说明

- `simulate_bengtsson2008.py`：零第三方依赖（仅 Python 标准库）确定性随机仿真脚本，利用正交旋转不变性将高维独立同分布正态模型权重精确归约为非中心卡方分布采样，同时复现对称重尾似然（自由度 $\nu \in \{1, 3\}$）下的权重塌缩曲线；向 `--out-dir` 输出 `sim_data.json` 与 `sim_summary.json`。
- `build_bengtsson_charts.py`：基于 `htd_charts.Chart` 与 `export_pdfs_via_chrome` 渲染 4 张主题自适应内联 SVG 与同名无边距单页矢量 PDF（`fig1..fig4.{svg,pdf}`），所有图内数学公式显式使用 `$...$` 并开启 `strict_math=True` 与去人名术语门禁。

## 运行方式

```bash
OUT_SIM=".agents/.tmp/task/2026-11-15_2026-11-21/2026-11-20_16-17_2008粒子滤波维数灾难双篇中文版入库/outputs/bengtsson2008"
OUT_FIGS="co-work 资产/tex-论文/论文集/高维粒子滤波塌缩2008/html/src/figs"

python3 .agents/skills/chores/html-tex-doc/charts/references/examples/bengtsson2008/simulate_bengtsson2008.py \
  --out-dir "$OUT_SIM"

python3 .agents/skills/chores/html-tex-doc/charts/references/examples/bengtsson2008/build_bengtsson_charts.py \
  --sim "$OUT_SIM/sim_data.json" \
  --out-dir "$OUT_FIGS"
```
