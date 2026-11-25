# Cuturi (2013) 仿真与出图示例

本目录归档论文 *Sinkhorn Distances: Lightspeed Computation of Optimal Transport*（*Advances in Neural Information Processing Systems (NeurIPS)*, Vol. 26, pp. 2292–2300, 2013）中文校订版的确定性数值仿真脚本与 `htd_charts` 出图脚本。

## 文件说明

- `simulate.py`：纯 Python（零第三方依赖）确定性复现脚本，输出 `sim_data.json` 与 `sim_summary.json`，涵盖：
  1. 双向矩阵缩放迭代边缘违背度 $\log_{10}(\|\bm{\Pi}^{(t)}\mathbf{1}_n - \bm{a}\|_1 + \|(\bm{\Pi}^{(t)})^{\mathrm{T}}\mathbf{1}_n - \bm{b}\|_1)$ 随迭代步数 $t \in [1, 80]$ 在 $\lambda \in \{5, 15, 40\}$（$\varepsilon \in \{0.200, 0.067, 0.025\}$）下的几何收敛曲线；
  2. 正则化偏差与计算代价的最优权衡：固定边缘精度 $e_t \le 10^{-6}$，期望输运代价 $\langle \bm{\Pi}^{\lambda}, \bm{C}\rangle$ 随所需迭代步数 $T_{\lambda}$（$\lambda \in [2, 240]$）逼近一维无正则化精确最优传输基线；
  3. 一维双峰离散分布对下耦合联合熵 $h(\bm{\Pi}^{\lambda})$ 与相对熵集中度 $D(\bm{\Pi}^{\lambda} \,\|\, \bm{a}\bm{b}^{\mathrm{T}})$ 随 $\log_{10}\lambda \in [0, 3]$ 的演化（含 $\lambda > 250$ 对数域稳定化更新），对比平滑高熵独立耦合与尖锐单调输运计划；
  4. 二维点云基准上实测运行耗时（$\mathrm{ms}$）随支撑规模 $n \in [12, 256]$ 的双对数标度对比，对照 $O(n^2)$ 双向矩阵缩放迭代与精确输运单纯形线性规划及 $O(n^3 \ln n)$ 复杂度斜率。
- `build_charts.py`：基于 `htd_charts.Chart`（`strict_math=True`）与 `export_pdfs_via_chrome` 渲染 4 张规范矢量图 `fig1..fig4.{svg,pdf}`，严格执行仓库《符号习惯》零人名术语门禁。

## 复现命令

```bash
OUT_SIM=".agents/.tmp/task/2026-11-22_2026-11-28/2026-11-23_19-30_OT系列论文批量重建入库/outputs/cuturi2013"
OUT_FIGS="co-work 资产/tex-论文/论文集/熵正则最优传输2013/html/src/figs"

python3 .agents/skills/chores/html-tex-doc/charts/references/examples/cuturi2013/simulate.py \
  --out-dir "$OUT_SIM"

python3 .agents/skills/chores/html-tex-doc/charts/references/examples/cuturi2013/build_charts.py \
  --sim "$OUT_SIM/sim_data.json" \
  --out-dir "$OUT_FIGS"
```
