# Snyder, Bengtsson, Bickel, & Anderson (2008) 仿真与出图示例

本目录归档论文 *Obstacles to High-Dimensional Particle Filtering*（*Monthly Weather Review*, Vol. 136, No. 12, pp. 4629–4640, 2008）中文校订版的确定性数值仿真脚本与 `htd_charts` 出图脚本。

## 文件说明

- `simulate_snyder2008.py`：纯 Python（零第三方依赖）确定性复现脚本，输出 `sim_data.json` 与 `sim_summary.json`，涵盖：
  1. 独立正态基准下 $\mathbb{E}[\max_i w_i]$ 随观测维数 $N_y \in [1, 200]$ 的退化曲线（$N_e \in \{100, 1000, 10000\}$）及渐近理论对照；
  2. 避免权重塌缩（$\mathbb{E}[\max_i w_i] \le 0.5$）所需集合规模 $\log_{10} N_e$ 随 $N_y \in [10, 220]$ 的指数增长规律与 $N_y = 200 \Rightarrow N_e \approx 10^{11}$ 里程碑；
  3. 观测误差方差 $\sigma_o^2$（信噪比）对对数似然方差 $\tau^2$ 与有效集合规模 $N_{\mathrm{eff}}$ 的定量调控（固定 $N_y = 40, N_e = 1000$）；
  4. 40 维非线性环形混沌动力系统（$F = 8$）数据同化对比：标准粒子滤波（$N_e = 500$）与局地化集合线性滤波（$N_e = 40$）的均方根误差演化。
- `build_snyder_charts.py`：基于 `htd_charts.Chart`（`strict_math=True`）与 `export_pdfs_via_chrome` 渲染 4 张中英文规范矢量图 `fig1..fig4.{svg,pdf}`，严格执行仓库《符号习惯》去人名术语门禁。

## 复现命令

```bash
OUT_SIM=".agents/.tmp/task/2026-11-15_2026-11-21/2026-11-20_16-17_2008粒子滤波维数灾难双篇中文版入库/outputs/snyder2008"
OUT_FIGS="co-work 资产/tex-论文/论文集/高维粒子滤波障碍2008/html/src/figs"

python3 .agents/skills/chores/html-tex-doc/charts/references/examples/snyder2008/simulate_snyder2008.py \
  --out-dir "$OUT_SIM"

python3 .agents/skills/chores/html-tex-doc/charts/references/examples/snyder2008/build_snyder_charts.py \
  --sim "$OUT_SIM/sim_data.json" \
  --out-dir "$OUT_FIGS"
```
