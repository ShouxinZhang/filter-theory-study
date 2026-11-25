# Reich (2013) 仿真与出图示例

本目录归档论文 *A Nonparametric Ensemble Transform Method for Bayesian Inference*（*SIAM Journal on Scientific Computing*, Vol. 35, No. 4, pp. A2013–A2024, August 2013）中文校订版的确定性数值仿真脚本与 `htd_charts` 出图脚本。

## 文件说明

- `simulate.py`：纯 Python（零第三方依赖）确定性复现脚本，输出 `sim_data.json` 与 `sim_summary.json`，涵盖：
  1. 后验均值估计方差随集合规模 $M \in [20, 400]$ 的双对数标度对比（$R = 400$ 次独立仿真），对照集合变换粒子滤波（$\bm{D} = M\bm{\Pi}^{\text{✫}}$，零条件重采样方差）、系统分层重采样与自举多项式重采样，同时交叉核验一维单调分位最优传输与多维精确输运单纯形线性规划；
  2. 非线性二次观测 $Y = X^2 + N_y$（$y = 2.40, \sigma_y = 0.72, M = 400$）下的双峰非正态后验密度重构，对比精确后验密度、集合变换粒子滤波与塌缩至低密度谷底的线性最小均方集合滤波；
  3. 零过程噪声二维保守非线性振子在 $K = 40$ 个序贯同化周期（$M = 100, R = 30$ 次平均）中的独立粒子存活率 $U_k / M$ 演化，对比确定性线性凸组合与随机重采样的样本贫化速率；
  4. $40$ 维环形非线性混沌动力系统（$N_x = 40, F = 8.0, M = 40, K = 80, \Delta t_{\mathrm{obs}} = 0.05, \sigma_y = 1.0, r_{\mathrm{loc}} = 2.0$）序贯同化均方根误差演化，对比全局自举粒子滤波、全局集合变换粒子滤波与空间局部化集合变换粒子滤波（LETPF）。
- `build_charts.py`：基于 `htd_charts.Chart`（`strict_math=True`）与 `export_pdfs_via_chrome` 渲染 4 张规范矢量图 `fig1..fig4.{svg,pdf}`，严格执行仓库《符号习惯》零人名术语门禁。

## 复现命令

```bash
OUT_SIM=".agents/.tmp/task/2026-11-22_2026-11-28/2026-11-23_19-30_OT系列论文批量重建入库/outputs/reich2013"
OUT_FIGS="co-work 资产/tex-论文/论文集/集合变换粒子滤波2013/html/src/figs"

python3 .agents/skills/chores/html-tex-doc/charts/references/examples/reich2013/simulate.py \
  --out-dir "$OUT_SIM"

python3 .agents/skills/chores/html-tex-doc/charts/references/examples/reich2013/build_charts.py \
  --sim "$OUT_SIM/sim_data.json" \
  --out-dir "$OUT_FIGS"
```
