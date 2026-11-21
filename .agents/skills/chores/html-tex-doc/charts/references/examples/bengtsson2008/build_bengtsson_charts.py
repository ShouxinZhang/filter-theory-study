#!/usr/bin/env python3
"""Bengtsson, Bickel, & Li (2008) Chinese chart builder using htd_charts.

All mathematical expressions use explicit $...$ delimiters pre-rendered via
MathJax SVG paths (strict_math=True); zero CSS, HTML, or SVG glyph path hardcoding.
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path
from typing import Any

CHARTS_SCRIPTS = Path(__file__).resolve().parents[3] / "scripts"
if str(CHARTS_SCRIPTS) not in sys.path:
    sys.path.insert(0, str(CHARTS_SCRIPTS))

from htd_charts import Chart, export_pdfs_via_chrome  # noqa: E402

FORBIDDEN_ZH_PATTERN = re.compile(
    r"(Kalman|Bayesian|Gaussian|Cauchy|Student|Monte\s*Carlo|Bengtsson|Bickel|Snyder|Gumbel|Cram[eé]r|"
    r"卡尔曼|高斯|贝叶斯|柯西|学生|蒙特卡洛|蒙特卡罗|耿贝尔|古姆贝尔|克拉默|马尔可夫|切比雪夫|泊松|泰勒|雅可比|拉普拉斯)",
    re.IGNORECASE,
)


def build_all_charts(sim: dict[str, Any], theme: str = "editorial-academic") -> dict[str, str]:
    e1 = sim["exp1_collapse_vs_d"]
    e2 = sim["exp2_phase_collapse"]
    e3 = sim["exp3_scaling_n_req"]
    e4 = sim["exp4_heavy_tail_vs_normal"]
    svgs: dict[str, str] = {}

    # ------------------------------------------------------------------
    # Fig 1: Mean max weight E[max_i w_i] vs dimension d for fixed N
    # ------------------------------------------------------------------
    dims1 = [float(v) for v in e1["dims"]]
    w100 = [float(v) for v in e1["series"]["100"]["w_max"]]
    w1k = [float(v) for v in e1["series"]["1000"]["w_max"]]
    w10k = [float(v) for v in e1["series"]["10000"]["w_max"]]

    svgs["fig1"] = (
        Chart(
            r"固定粒子数下最大归一化权重期望 $\mathbb{E}[\max_i w_i]$ 随维数 $d$ 的塌缩曲线",
            subtitle=r"独立同分布正态模型 ($\sigma^2 = 1$) · 粒子数增至百倍仍无法阻止权重向 $1$ 集中",
            theme=theme,
            x_domain=(0.0, 155.0),
            y_domain=(0.0, 1.04),
            x_ticks=[0, 25, 50, 75, 100, 125, 150],
            y_ticks=[0.0, 0.2, 0.4, 0.6, 0.8, 1.0],
            x_label=r"状态维数 $d$",
            y_label=r"最大权重期望 $\mathbb{E}[\max_i w_i]$",
            x_grid=True,
            strict_math=True,
        )
        .add_legend(r"$N = 100$", kind="line", role="secondary")
        .add_legend(r"$N = 1000$", kind="line", role="primary")
        .add_legend(r"$N = 10000$", kind="line", role="accent", dashed=True)
        .add_line([0.0, 155.0], [1.0, 1.0], role="fg", thin=True, dashed=True)
        .add_line(dims1, w100, role="secondary")
        .add_line(dims1, w1k, role="primary")
        .add_line(dims1, w10k, role="accent", dashed=True)
        .add_scatter([dims1[-1]], [w100[-1]], r=3.5, role="secondary", opacity=0.95)
        .add_scatter([dims1[-1]], [w1k[-1]], r=3.5, role="primary", opacity=0.95)
        .add_scatter([dims1[-1]], [w10k[-1]], r=3.5, role="accent", opacity=0.95)
        .add_callout(
            150.0,
            w100[-1],
            f"$N=100$: ${w100[-1]:.3f}$",
            dx=-12,
            dy=-14,
            anchor="end",
        )
        .add_callout(
            150.0,
            w10k[-1],
            f"$N=10000$: ${w10k[-1]:.3f}$",
            dx=-12,
            dy=32,
            anchor="end",
        )
        .render()
    )

    # ------------------------------------------------------------------
    # Fig 2: Collapse phase curve: N_eff/N vs beta = tau / sqrt(2 ln N)
    # ------------------------------------------------------------------
    g100 = e2["groups"]["100"]
    g500 = e2["groups"]["500"]
    g2k = e2["groups"]["2000"]
    g10k = e2["groups"]["10000"]
    ref = e2["ref_curve"]

    svgs["fig2"] = (
        Chart(
            r"有效样本比 $N_{\mathrm{eff}}/N$ 随无量纲塌缩参数 $\tau/\sqrt{2\ln N}$ 的相变曲线",
            subtitle=r"多组 $(d, N)$ 组合 ($\sigma^2 = 2$) · 当 $\tau/\sqrt{2\ln N}$ 越过临界区时有效样本比骤降至 $0$",
            theme=theme,
            x_domain=(0.0, 2.5),
            y_domain=(0.0, 1.02),
            x_ticks=[0.0, 0.5, 1.0, 1.5, 2.0, 2.5],
            y_ticks=[0.0, 0.2, 0.4, 0.6, 0.8, 1.0],
            x_label=r"无量纲塌缩参数 $\tau / \sqrt{2\ln N}$",
            y_label=r"有效样本比 $N_{\mathrm{eff}} / N$",
            x_grid=True,
            strict_math=True,
        )
        .add_legend(r"$N = 100$", kind="dot", role="secondary")
        .add_legend(r"$N = 500$", kind="dot", role="primary")
        .add_legend(r"$N = 2000$", kind="dot", role="accent")
        .add_legend(r"$N = 10000$", kind="dot", role="fg")
        .add_legend(r"渐近衰减参考包络", kind="line", role="fg", dashed=True)
        .add_vline(1.0, marker_glyph="star", marker_size=9.5, marker_role="primary")
        .add_top_label(1.0, r"临界标度 $\tau = \sqrt{2\ln N}$", dx=8, dy=18, anchor="start")
        .add_line(ref["beta"], ref["neff_ratio"], role="fg", thin=True, dashed=True)
        .add_line(g100["beta"], g100["neff_ratio"], role="secondary", thin=True)
        .add_line(g500["beta"], g500["neff_ratio"], role="primary", thin=True)
        .add_line(g2k["beta"], g2k["neff_ratio"], role="accent", thin=True)
        .add_line(g10k["beta"], g10k["neff_ratio"], role="fg", thin=True)
        .add_scatter(g100["beta"], g100["neff_ratio"], r=3.3, role="secondary", opacity=0.92)
        .add_markers(g500["beta"], g500["neff_ratio"], glyph="triangle", size=7.2, role="primary", fill_role="card")
        .add_scatter(g2k["beta"], g2k["neff_ratio"], r=3.3, role="accent", opacity=0.92)
        .add_markers(g10k["beta"], g10k["neff_ratio"], glyph="star", size=7.8, role="fg")
        .add_callout(
            1.65,
            0.04,
            r"$\beta > 1$: 权重完全塌缩 ($N_{\mathrm{eff}}/N \to 0$)",
            dx=0,
            dy=-24,
            anchor="middle",
        )
        .render()
    )

    # ------------------------------------------------------------------
    # Fig 3: Semi-log required particle count log10(N) vs dimension d
    # ------------------------------------------------------------------
    d3 = [float(v) for v in e3["dims"]]
    y3 = [float(v) for v in e3["log10_n_req"]]
    fit = e3["fit"]
    slope = float(fit["slope_log10_per_d"])
    intercept = float(fit["intercept"])
    fit_x = [float(v) for v in fit["dims"]]
    fit_y = [float(v) for v in fit["log10_n"]]

    svgs["fig3"] = (
        Chart(
            r"维持 $\mathbb{E}[\max_i w_i] \le 0.5$ 所需粒子数 $\log_{10} N$ 随维数 $d$ 的指数增长律",
            subtitle=rf"半对数坐标 ($\sigma^2 = 1$) · 线性斜率 $\approx {slope:.3f}/\text{{维}}$，维数每增 $10$ 粒子数约增十倍",
            theme=theme,
            x_domain=(0.0, 62.0),
            y_domain=(0.5, 7.2),
            x_ticks=[0, 10, 20, 30, 40, 50, 60],
            y_ticks=[1.0, 2.0, 3.0, 4.0, 5.0, 6.0, 7.0],
            x_label=r"状态维数 $d$",
            y_label=r"所需粒子数对数 $\log_{10} N$",
            x_grid=True,
            strict_math=True,
        )
        .add_legend(r"直接仿真临界点 ($\mathbb{E}[\max_i w_i] = 0.5$)", kind="dot", role="primary")
        .add_legend(r"指数标度律拟合及外推", kind="line", role="secondary", dashed=True)
        .add_line(fit_x, fit_y, role="secondary", dashed=True)
        .add_line(d3, y3, role="primary")
        .add_scatter(d3, y3, r=3.6, role="primary", opacity=0.95)
        .add_callout(
            d3[-1],
            y3[-1],
            f"$d=30$: $N \\approx {e3['n_req'][-1]}$",
            dx=-10,
            dy=-18,
            anchor="end",
            leader_role="primary",
            leader_dx=-6,
            leader_dy=-14,
        )
        .add_callout(
            50.0,
            intercept + slope * 50.0,
            f"外推 $d=50$: $N \\approx 10^{{{intercept + slope * 50.0:.1f}}}$",
            dx=-18,
            dy=-24,
            anchor="end",
            leader_role="secondary",
            leader_dx=-10,
            leader_dy=-18,
        )
        .render()
    )

    # ------------------------------------------------------------------
    # Fig 4: Normal vs heavy-tailed symmetric likelihood collapse vs d
    # ------------------------------------------------------------------
    d4 = [float(v) for v in e4["dims"]]
    wn = [float(v) for v in e4["normal"]]
    wt3 = [float(v) for v in e4["heavy_nu3"]]
    wt1 = [float(v) for v in e4["heavy_nu1"]]

    svgs["fig4"] = (
        Chart(
            r"正态似然与对称重尾似然下最大权重期望 $\mathbb{E}[\max_i w_i]$ 随维数 $d$ 的对比",
            subtitle=rf"固定 $N = {e4['n_particles']}$ · 重尾似然仅在中低维延缓退化，高维仍不可避免塌缩至 $1$",
            theme=theme,
            x_domain=(0.0, 155.0),
            y_domain=(0.0, 1.04),
            x_ticks=[0, 25, 50, 75, 100, 125, 150],
            y_ticks=[0.0, 0.2, 0.4, 0.6, 0.8, 1.0],
            x_label=r"状态维数 $d$",
            y_label=r"最大权重期望 $\mathbb{E}[\max_i w_i]$",
            x_grid=True,
            strict_math=True,
        )
        .add_legend(r"标准正态似然 ($\sigma^2 = 1$)", kind="line", role="secondary")
        .add_legend(r"对称重尾似然 ($\nu = 3$)", kind="line", role="primary")
        .add_legend(r"极重尾对称似然 ($\nu = 1$)", kind="line", role="accent", dashed=True)
        .add_line([0.0, 155.0], [1.0, 1.0], role="fg", thin=True, dashed=True)
        .add_line(d4, wn, role="secondary")
        .add_line(d4, wt3, role="primary")
        .add_line(d4, wt1, role="accent", dashed=True)
        .add_scatter([d4[7]], [wn[7]], r=3.5, role="secondary", opacity=0.95)
        .add_scatter([d4[7]], [wt1[7]], r=3.5, role="accent", opacity=0.95)
        .add_callout(
            d4[7],
            wn[7],
            f"$d=40$: 正态 ${wn[7]:.3f}$",
            dx=-8,
            dy=-16,
            anchor="end",
        )
        .add_callout(
            d4[7],
            wt1[7],
            f"$d=40$: $\\nu=1$ 仅 ${wt1[7]:.3f}$",
            dx=10,
            dy=16,
            anchor="start",
        )
        .add_callout(
            150.0,
            wt1[-1],
            f"$d=150$: 均趋向塌缩 (${wt1[-1]:.3f}$)",
            dx=-10,
            dy=34,
            anchor="end",
        )
        .render()
    )

    for name, content in svgs.items():
        m = FORBIDDEN_ZH_PATTERN.search(content)
        if m:
            raise ValueError(f"Forbidden eponymous term '{m.group(0)}' found in {name}.svg")
    return svgs


def main() -> int:
    ap = argparse.ArgumentParser(description="Build Bengtsson, Bickel, & Li (2008) Chinese charts via htd_charts.")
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
