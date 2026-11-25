#!/usr/bin/env python3
"""Cuturi (2013) Chinese chart builder using htd_charts.

All mathematical expressions use explicit $...$ delimiters pre-rendered via
MathJax SVG paths (`strict_math=True`); zero CSS, HTML, or SVG glyph path
hardcoding; strict zero-eponymous-term gate in Chinese prose and chart labels.
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path
from typing import Any


def _find_charts_scripts() -> Path:
    here = Path(__file__).resolve()
    for p in here.parents:
        cand = p / ".agents/skills/chores/html-tex-doc/charts/scripts"
        if cand.is_dir():
            return cand
        cand2 = p / "scripts"
        if (cand2 / "htd_charts").is_dir():
            return cand2
    raise RuntimeError("Cannot locate html-tex-doc/charts/scripts directory")


CHARTS_SCRIPTS = _find_charts_scripts()
if str(CHARTS_SCRIPTS) not in sys.path:
    sys.path.insert(0, str(CHARTS_SCRIPTS))

from htd_charts import Chart, export_pdfs_via_chrome  # noqa: E402

FORBIDDEN_ZH_PATTERN = re.compile(
    r"(Sinkhorn|Wasserstein|Monge|Kantorovich|Kullback|Leibler|Lagrange|Hilbert|"
    r"Birkhoff|Gaussian|Frobenius|Euclidean|Gibbs|Boltzmann|Shannon|Bregman|Perron|"
    r"Cuturi|Knight|Villani|Rubner|Pele|Werman|Altschuler|Peyr[eé]|"
    r"辛克霍恩|瓦瑟斯坦|蒙日|坎托罗维奇|库尔贝克|莱布勒|拉格朗日|希尔伯特|"
    r"高斯|伯克霍夫|弗罗贝尼乌斯|欧几里得|欧氏|吉布斯|玻尔兹曼|香农|布雷格曼|佩龙)",
    re.IGNORECASE,
)


def build_all_charts(sim: dict[str, Any], theme: str = "editorial-academic") -> dict[str, str]:
    e1 = sim["exp1_convergence"]
    e2 = sim["exp2_bias_tradeoff"]
    e3 = sim["exp3_entropy_concentration"]
    e4 = sim["exp4_runtime_scaling"]
    svgs: dict[str, str] = {}

    # ------------------------------------------------------------------
    # Fig 1: Geometric convergence of marginal violation vs iteration t
    # ------------------------------------------------------------------
    c5 = e1["curves"]["5"]
    c15 = e1["curves"]["15"]
    c40 = e1["curves"]["40"]
    t_arr = [float(v) for v in c5["iters"]]
    y5 = [float(v) for v in c5["log10_err"]]
    y15 = [float(v) for v in c15["log10_err"]]
    y40 = [float(v) for v in c40["log10_err"]]

    svgs["fig1"] = (
        Chart(
            r"双向矩阵缩放迭代边缘违背度 $\log_{10} e_t$ 的几何收敛行为",
            subtitle=r"边缘违背度 $e_t = \|\bm{\Pi}^{(t)}\mathbf{1}_n - \bm{a}\|_1 + \|(\bm{\Pi}^{(t)})^{\mathrm{T}}\mathbf{1}_n - \bm{b}\|_1$ · 增大 $\lambda$（减小 $\varepsilon = 1/\lambda$）减缓射影压缩速率",
            theme=theme,
            x_domain=(0.0, 82.0),
            y_domain=(-14.5, 0.8),
            x_ticks=[0, 10, 20, 30, 40, 50, 60, 70, 80],
            y_ticks=[-14, -12, -10, -8, -6, -4, -2, 0],
            x_label=r"矩阵缩放迭代步数 $t$",
            y_label=r"边缘违背度对数 $\log_{10} e_t$",
            x_grid=True,
            strict_math=True,
        )
        .add_legend(r"$\lambda = 5$ ($\varepsilon = 0.200$)", kind="line", role="primary")
        .add_legend(r"$\lambda = 15$ ($\varepsilon = 0.067$)", kind="line", role="secondary")
        .add_legend(r"$\lambda = 40$ ($\varepsilon = 0.025$)", kind="line", role="accent")
        .add_legend(r"收敛精度门槛 ($10^{-6}$)", kind="line", role="fg", dashed=True)
        .add_line([0.0, 80.0], [-6.0, -6.0], role="fg", dashed=True, thin=True)
        .add_line(t_arr, y5, role="primary")
        .add_line(t_arr, y15, role="secondary")
        .add_line(t_arr, y40, role="accent")
        .add_markers(
            [float(c5["iter_to_1e6"]), float(c15["iter_to_1e6"]), float(c40["iter_to_1e6"])],
            [y5[c5["iter_to_1e6"] - 1], y15[c15["iter_to_1e6"] - 1], y40[c40["iter_to_1e6"] - 1]],
            glyph="star",
            size=9.5,
            role="fg",
        )
        .add_callout(
            12.0,
            y5[11],
            f"$\\lambda = 5$: ${c5['iter_to_1e6']}$ 步 ($\\rho \\approx {c5['empirical_contraction_rate']:.2f}$)",
            dx=14,
            dy=4,
            anchor="start",
            leader_role="primary",
            leader_dx=10,
            leader_dy=2,
        )
        .add_callout(
            26.0,
            y15[25],
            f"$\\lambda = 15$: ${c15['iter_to_1e6']}$ 步达 $10^{{-6}}$ ($\\rho \\approx {c15['empirical_contraction_rate']:.2f}$)",
            dx=16,
            dy=-12,
            anchor="start",
            leader_role="secondary",
            leader_dx=12,
            leader_dy=-8,
        )
        .add_callout(
            float(c40["iter_to_1e6"]),
            y40[c40["iter_to_1e6"] - 1],
            f"$\\lambda = 40$: ${c40['iter_to_1e6']}$ 步达 $10^{{-6}}$ ($\\rho \\approx {c40['empirical_contraction_rate']:.2f}$)",
            dx=10,
            dy=-24,
            anchor="start",
            leader_role="accent",
            leader_dx=6,
            leader_dy=-18,
        )
        .render()
    )

    # ------------------------------------------------------------------
    # Fig 2: Regularization bias vs computational cost trade-off
    # ------------------------------------------------------------------
    recs = e2["records"]
    iters_2 = [float(r["iters"]) for r in recs]
    costs_2 = [float(r["cost"]) for r in recs]
    exact_c = float(e2["exact_cost"])
    rec_map = {int(r["lambda"]): r for r in recs}

    lm_lams = [5, 15, 40, 100, 240]
    lm_x = [float(rec_map[k]["iters"]) for k in lm_lams]
    lm_y = [float(rec_map[k]["cost"]) for k in lm_lams]

    svgs["fig2"] = (
        Chart(
            r"正则化偏差与计算代价的权衡：输运代价 $\langle \bm{\Pi}^{\lambda}, \bm{C}\rangle$ 随迭代步数逼近精确最优解",
            subtitle=r"边缘精度门槛 $e_t \le 10^{-6}$，$\lambda \in [2, 240]$ · 增大 $\lambda$ 单调压低正则化偏差，同时线性增加收敛所需迭代步数",
            theme=theme,
            x_domain=(0.0, 275.0),
            y_domain=(0.072, 0.152),
            x_ticks=[0, 50, 100, 150, 200, 250],
            y_ticks=[0.08, 0.09, 0.10, 0.11, 0.12, 0.13, 0.14, 0.15],
            x_label=r"达到 $e_t \le 10^{-6}$ 所需矩阵缩放迭代步数 $T_{\lambda}$",
            y_label=r"期望输运代价 $\langle \bm{\Pi}^{\lambda}, \bm{C}\rangle$",
            x_grid=True,
            strict_math=True,
        )
        .add_legend(r"熵正则化输运代价 $\langle \bm{\Pi}^{\lambda}, \bm{C}\rangle$", kind="line", role="primary")
        .add_legend(r"无正则化精确最优传输代价 $d_{\bm{C}}(\bm{a}, \bm{b})$", kind="line", role="secondary", dashed=True)
        .add_legend(r"代表性 $\lambda$ 标定节点", kind="dot", role="accent")
        .add_line([0.0, 270.0], [exact_c, exact_c], role="secondary", dashed=True, thin=True)
        .add_line(iters_2, costs_2, role="primary")
        .add_markers(lm_x, lm_y, glyph="triangle", size=8.5, role="accent", fill_role="card")
        .add_callout(
            float(rec_map[5]["iters"]),
            float(rec_map[5]["cost"]),
            f"$\\lambda = 5$: $T = {rec_map[5]['iters']}$, 相对偏差 $+{rec_map[5]['rel_bias_pct']:.1f}\\%$",
            dx=16,
            dy=-6,
            anchor="start",
            leader_role="primary",
            leader_dx=12,
            leader_dy=-4,
        )
        .add_callout(
            float(rec_map[15]["iters"]),
            float(rec_map[15]["cost"]),
            f"$\\lambda = 15$: $T = {rec_map[15]['iters']}$, 偏差 $+{rec_map[15]['rel_bias_pct']:.1f}\\%$",
            dx=20,
            dy=-16,
            anchor="start",
            leader_role="primary",
            leader_dx=14,
            leader_dy=-12,
        )
        .add_callout(
            float(rec_map[40]["iters"]),
            float(rec_map[40]["cost"]),
            f"$\\lambda = 40$: $T = {rec_map[40]['iters']}$, 偏差 $+{rec_map[40]['rel_bias_pct']:.1f}\\%$",
            dx=14,
            dy=-24,
            anchor="start",
            leader_role="primary",
            leader_dx=10,
            leader_dy=-18,
        )
        .add_callout(
            float(rec_map[240]["iters"]),
            float(rec_map[240]["cost"]),
            f"$\\lambda = 240$: $T = {rec_map[240]['iters']}$, 偏差 $+{rec_map[240]['rel_bias_pct']:.2f}\\%$",
            dx=-14,
            dy=-22,
            anchor="end",
            leader_role="accent",
            leader_dx=-10,
            leader_dy=-16,
        )
        .add_callout(
            185.0,
            exact_c,
            f"精确基线 $d_{{\\bm{{C}}}} = {exact_c:.4f}$",
            dx=0,
            dy=16,
            anchor="middle",
            muted=True,
        )
        .render()
    )

    # ------------------------------------------------------------------
    # Fig 3: Coupling entropy h(Pi^lambda) and concentration D(Pi^lambda || a b^T)
    # ------------------------------------------------------------------
    lx3 = [float(v) for v in e3["log10_lambda"]]
    h_arr = [float(v) for v in e3["entropy"]]
    d_arr = [float(v) for v in e3["rel_entropy"]]
    h_indep = float(e3["h_indep"])
    h_exact = float(e3["h_exact"])
    snaps = e3["snapshots"]

    svgs["fig3"] = (
        Chart(
            r"一维离散分布对下耦合熵 $h(\bm{\Pi}^{\lambda})$ 与相对熵集中度随 $\log_{10}\lambda$ 的演化",
            subtitle=r"小 $\lambda$ 趋近高熵平滑独立乘积 $\bm{a}\bm{b}^{\mathrm{T}}$；大 $\lambda$ 收敛至沿单调分位脊线高度集中的精确输运计划",
            theme=theme,
            x_domain=(-0.05, 3.10),
            y_domain=(-0.15, 6.85),
            x_ticks=[0.0, 0.5, 1.0, 1.5, 2.0, 2.5, 3.0],
            y_ticks=[0.0, 1.0, 2.0, 3.0, 4.0, 5.0, 6.0],
            x_label=r"正则化强度对数 $\log_{10}\lambda$（对应 $\lambda \in [1, 1000]$）",
            y_label=r"信息度量（自然对数单位，nats）",
            x_grid=True,
            strict_math=True,
        )
        .add_legend(r"耦合联合熵 $h(\bm{\Pi}^{\lambda})$", kind="line", role="primary")
        .add_legend(r"相对熵集中度 $D(\bm{\Pi}^{\lambda}\,\|\,\bm{a}\bm{b}^{\mathrm{T}})$", kind="line", role="secondary")
        .add_legend(r"独立耦合上界 $h(\bm{a}) + h(\bm{b})$", kind="line", role="fg", dashed=True)
        .add_legend(r"精确单调计划熵下界 $h(\bm{\Pi}^{\mathrm{opt}})$", kind="line", role="accent", dashed=True)
        .add_line([0.0, 3.05], [h_indep, h_indep], role="fg", dashed=True, thin=True)
        .add_line([0.0, 3.05], [h_exact, h_exact], role="accent", dashed=True, thin=True)
        .add_line(lx3, h_arr, role="primary")
        .add_line(lx3, d_arr, role="secondary")
        .add_markers(
            [0.30103, 2.0, 3.0],
            [snaps["2"]["entropy"], snaps["100"]["entropy"], snaps["1000"]["entropy"]],
            glyph="star",
            size=8.5,
            role="primary",
        )
        .add_callout(
            0.30103,
            snaps["2"]["entropy"],
            f"平滑高熵计划 ($\\lambda = 2$): $h = {snaps['2']['entropy']:.2f}$, 脊带 ${snaps['2']['ridge_band_mass']*100:.1f}\\%$",
            dx=14,
            dy=48,
            anchor="start",
            leader_role="primary",
            leader_dx=10,
            leader_dy=36,
        )
        .add_callout(
            3.0,
            snaps["1000"]["entropy"],
            f"尖锐近单调 ($\\lambda = 1000$): $h = {snaps['1000']['entropy']:.2f}$, 脊带 ${snaps['1000']['ridge_band_mass']*100:.1f}\\%$",
            dx=-4,
            dy=-62,
            anchor="end",
            leader_role="primary",
            leader_dx=-3,
            leader_dy=-48,
        )
        .add_callout(
            0.85,
            h_exact,
            f"精确单调耦合下界 $h = {h_exact:.2f}$",
            dx=0,
            dy=-10,
            anchor="start",
            muted=True,
        )
        .add_callout(
            3.0,
            d_arr[-1],
            f"$\\lambda = 1000$: $D = {snaps['1000']['rel_entropy']:.2f}$",
            dx=-14,
            dy=-26,
            anchor="end",
            leader_role="secondary",
            leader_dx=-10,
            leader_dy=-18,
        )
        .render()
    )

    # ------------------------------------------------------------------
    # Fig 4: Computational scaling log10(runtime ms) vs log10(n)
    # ------------------------------------------------------------------
    ln_ms = [float(v) for v in e4["log10_n_sinkhorn"]]
    lt_ms = [float(v) for v in e4["log10_ms_times"]]
    ln_lp = [float(v) for v in e4["log10_n_lp"]]
    lt_lp = [float(v) for v in e4["log10_lp_times"]]
    ln_ref = [float(v) for v in e4["log10_n_ref"]]
    lt_n2 = [float(v) for v in e4["log10_ref_n2"]]
    lt_n3 = [float(v) for v in e4["log10_ref_n3logn"]]

    idx64_ms = e4["n_sinkhorn"].index(64)
    idx64_lp = e4["n_lp"].index(64)

    svgs["fig4"] = (
        Chart(
            r"计算耗时随支撑规模 $n$ 的标度对比：双向矩阵缩放与精确线性规划",
            subtitle=r"二维点云基准 ($\lambda = 20, e_t \le 10^{-6}$) · 矩阵缩放遵循 $O(n^2)$ 标度，较 $O(n^3\ln n)$ 精确线性规划实现两个数量级加速",
            theme=theme,
            x_domain=(1.02, 2.48),
            y_domain=(-0.75, 4.15),
            x_ticks=[1.2, 1.4, 1.6, 1.8, 2.0, 2.2, 2.4],
            y_ticks=[-0.5, 0.0, 0.5, 1.0, 1.5, 2.0, 2.5, 3.0, 3.5, 4.0],
            x_label=r"离散支撑规模对数 $\log_{10} n$（对应 $n \in [12, 256]$）",
            y_label=r"实测运行耗时对数 $\log_{10}(\mathrm{ms})$",
            x_grid=True,
            strict_math=True,
        )
        .add_legend(r"双向矩阵缩放实测耗时 ($O(n^2)$)", kind="line", role="primary")
        .add_legend(r"精确线性规划实测耗时 ($n \le 64$)", kind="line", role="secondary")
        .add_legend(r"理论 $O(n^3\ln n)$ 复杂度斜率参考", kind="line", role="accent", dashed=True)
        .add_legend(r"理论 $O(n^2)$ 复杂度斜率参考", kind="line", role="fg", dashed=True)
        .add_line(ln_ref, lt_n3, role="accent", dashed=True, thin=True)
        .add_line(ln_ref, lt_n2, role="fg", dashed=True, thin=True)
        .add_line(ln_lp, lt_lp, role="secondary")
        .add_markers(ln_lp, lt_lp, glyph="triangle", size=8.0, role="secondary", fill_role="card")
        .add_line(ln_ms, lt_ms, role="primary")
        .add_markers(ln_ms, lt_ms, glyph="star", size=8.5, role="primary")
        .add_callout(
            ln_lp[idx64_lp],
            lt_lp[idx64_lp],
            f"$n = 64$ 精确线性规划: ${e4['lp_times_ms'][idx64_lp]:.1f}\\,\\mathrm{{ms}}$ (斜率 ${e4['lp_empirical_exponent']:.2f}$)",
            dx=-12,
            dy=-20,
            anchor="end",
            leader_role="secondary",
            leader_dx=-8,
            leader_dy=-14,
        )
        .add_callout(
            ln_ms[idx64_ms],
            lt_ms[idx64_ms],
            f"$n = 64$: ${e4['ms_times_ms'][idx64_ms]:.2f}\\,\\mathrm{{ms}}$ (实测加速 ${e4['speedup_n64_empirical']:.1f}\\times$)",
            dx=14,
            dy=22,
            anchor="start",
            leader_role="primary",
            leader_dx=10,
            leader_dy=16,
        )
        .add_callout(
            ln_ms[-1],
            lt_ms[-1],
            f"$n = 256$: ${e4['ms_times_ms'][-1]:.1f}\\,\\mathrm{{ms}}$ (提速 ${e4['speedup_n256_vs_ref']:.0f}\\times$)",
            dx=-10,
            dy=-24,
            anchor="end",
            leader_role="primary",
            leader_dx=-6,
            leader_dy=-18,
        )
        .add_callout(
            ln_ref[-2],
            lt_n3[-2],
            r"$O(n^3\ln n)$ 斜率参考",
            dx=-14,
            dy=-14,
            anchor="end",
            leader_role="accent",
            leader_dx=-10,
            leader_dy=-10,
        )
        .render()
    )

    for name, content in svgs.items():
        m = FORBIDDEN_ZH_PATTERN.search(content)
        if m:
            raise ValueError(f"Forbidden eponymous term '{m.group(0)}' found in {name}.svg")
    return svgs


def main() -> int:
    ap = argparse.ArgumentParser(description="Build Cuturi (2013) Chinese charts via htd_charts.")
    ap.add_argument("--sim", required=True, help="Path to sim_data.json")
    ap.add_argument("--out-dir", required=True, help="Output directory for fig1..fig4 SVG and PDF files")
    ap.add_argument("--theme", default="editorial-academic", help="Theme pack name")
    ap.add_argument("--no-pdf", action="store_true", help="Skip headless Chrome PDF export")
    args = ap.parse_args()

    sim = json.loads(Path(args.sim).read_text(encoding="utf-8"))
    out_dir = Path(args.out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)

    charts = build_all_charts(sim, theme=args.theme)
    all_svgs: list[Path] = []
    for i in range(1, 5):
        p = out_dir / f"fig{i}.svg"
        p.write_text(charts[f"fig{i}"], encoding="utf-8")
        all_svgs.append(p)
    if not args.no_pdf:
        export_pdfs_via_chrome(all_svgs, theme=args.theme)
    print(f"Rendered {len(all_svgs)} SVGs{' and PDFs' if not args.no_pdf else ''} into {out_dir}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
