#!/usr/bin/env python3
"""Snyder, Bengtsson, Bickel, & Anderson (2008) Chinese chart builder using htd_charts.

All mathematical expressions use explicit $...$ delimiters pre-rendered via
MathJax SVG paths (`strict_math=True`); zero CSS, HTML, or SVG glyph path hardcoding;
strict zero-eponymous-term gate in Chinese prose and chart labels.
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
    r"(EKF|UKF|EnKF|Kalman|Bayesian|Gaussian|Lorenz|Monte\s*Carlo|Gaspari|Cohn|"
    r"Snyder|Bengtsson|Bickel|Anderson|卡尔曼|高斯|贝叶斯|洛伦兹|蒙特卡洛|马尔可夫)",
    re.IGNORECASE,
)


def build_all_charts(sim: dict[str, Any], theme: str = "editorial-academic") -> dict[str, str]:
    e1 = sim["exp1_collapse"]
    e2 = sim["exp2_scaling"]
    e3 = sim["exp3_variance"]
    e4 = sim["exp4_ring40"]
    svgs: dict[str, str] = {}

    # ------------------------------------------------------------------
    # Fig 1: Independent normal benchmark — E[max_i w_i] vs N_y
    # ------------------------------------------------------------------
    ny_g = [float(v) for v in e1["ny_grid"]]
    w100 = [float(v) for v in e1["max_w"]["100"]]
    w1000 = [float(v) for v in e1["max_w"]["1000"]]
    w10000 = [float(v) for v in e1["max_w"]["10000"]]
    th_ny = [float(v) for v in e1["theory_ny"]]
    th_w = [float(v) for v in e1["theory_max_w_1000"]]

    svgs["fig1"] = (
        Chart(
            r"独立正态基准下最大粒子权重期望 $\mathbb{E}[\max_i w_i]$ 随维数 $N_y$ 演化",
            subtitle=r"单位先验与观测方差 ($\sigma_p^2 = \sigma_o^2 = 1$) · 随 $N_y$ 增大，最大权重迅速逼近 $1$，粒子数增至 $10^4$ 亦难遏制塌缩",
            theme=theme,
            x_domain=(0.0, 205.0),
            y_domain=(0.0, 1.05),
            x_ticks=[0, 25, 50, 75, 100, 125, 150, 175, 200],
            y_ticks=[0.0, 0.2, 0.4, 0.6, 0.8, 1.0],
            x_label=r"观测维数 $N_y$",
            y_label=r"最大权重期望 $\mathbb{E}[\max_i w_i]$",
            x_grid=True,
            strict_math=True,
        )
        .add_legend(r"随机抽样仿真 ($N_e = 100$)", kind="line", role="secondary")
        .add_legend(r"随机抽样仿真 ($N_e = 1000$)", kind="line", role="primary")
        .add_legend(r"随机抽样仿真 ($N_e = 10000$)", kind="line", role="accent")
        .add_legend(r"渐近理论 ($N_e = 1000$)", kind="line", role="fg", dashed=True)
        .add_line(ny_g, w100, role="secondary")
        .add_line(ny_g, w1000, role="primary")
        .add_line(ny_g, w10000, role="accent")
        .add_line(th_ny, th_w, role="fg", dashed=True, thin=True)
        .add_markers([200.0], [w1000[-1]], glyph="star", size=9.5, role="primary")
        .add_callout(
            200.0,
            w1000[-1],
            f"$N_y = 200$: $\\mathbb{{E}}[\\max_i w_i] \\approx {w1000[-1]:.2f}$",
            dx=-14,
            dy=22,
            anchor="end",
            leader_role="primary",
            leader_dx=-10,
            leader_dy=16,
        )
        .add_callout(
            60.0,
            th_w[59],
            r"渐近式 $(1 + \sqrt{2\ln N_e}/\tau)^{-1}$",
            dx=12,
            dy=-18,
            anchor="start",
            leader_role="fg",
            leader_dx=8,
            leader_dy=-14,
        )
        .render()
    )

    # ------------------------------------------------------------------
    # Fig 2: Exponential scaling of required log10(N_e) vs N_y
    # ------------------------------------------------------------------
    ny_c = [float(v) for v in e2["ny_curve"]]
    fit_s1 = [float(v) for v in e2["fit_log10_ne_s1"]]
    kl_s3 = [float(v) for v in e2["kl_log10_ne_s3"]]
    sim_x1 = [float(v) for v in e2["ny_sim_s1"]]
    sim_y1 = [float(v) for v in e2["log10_ne_sim_s1"]]
    sim_x3 = [float(v) for v in e2["ny_sim_s3"]]
    sim_y3 = [float(v) for v in e2["log10_ne_sim_s3"]]
    lm_ny = float(e2["landmark_ny"])
    lm_logne = float(e2["landmark_log10_ne"])

    svgs["fig2"] = (
        Chart(
            r"避免权重塌缩所需集合规模 $\log_{10} N_e$ 随观测维数 $N_y$ 的指数增长",
            subtitle=r"判定准则 $\mathbb{E}[\max_i w_i] \le 0.5$ · $N_y = 200$ 时即要求 $N_e \ge 10^{11}$，单位方差情形更高达 $10^{19}$ 量级",
            theme=theme,
            x_domain=(0.0, 225.0),
            y_domain=(0.0, 22.5),
            x_ticks=[0, 40, 80, 120, 160, 200],
            y_ticks=[0, 4, 8, 12, 16, 20],
            x_label=r"观测维数 $N_y$",
            y_label=r"所需集合规模对数 $\log_{10} N_e$",
            x_grid=True,
            strict_math=True,
        )
        .add_legend(r"单位观测方差 ($\sigma_o^2 = 1$) 指数外推", kind="line", role="primary")
        .add_legend(r"弱观测情形 ($\sigma_o^2 = 3$) 渐近标度", kind="line", role="secondary", dashed=True)
        .add_legend("直接二分仿真核验点", kind="dot", role="fg")
        .add_legend(r"代表性里程碑 ($N_y = 200 \Rightarrow N_e \approx 10^{11}$)", kind="ref", role="accent")
        .add_line(ny_c, fit_s1, role="primary")
        .add_line(ny_c, kl_s3, role="secondary", dashed=True)
        .add_markers(sim_x1, sim_y1, glyph="triangle", size=8.0, role="primary", fill_role="card")
        .add_markers(sim_x3, sim_y3, glyph="triangle", size=8.0, role="secondary", fill_role="card")
        .add_vline(lm_ny, marker_glyph="star", marker_size=10.5, marker_role="accent")
        .add_markers([lm_ny], [lm_logne], glyph="star", size=12.0, role="accent")
        .add_callout(
            lm_ny,
            lm_logne,
            r"里程碑: $N_y = 200 \Rightarrow N_e \approx 10^{11}$",
            dx=-16,
            dy=-18,
            anchor="end",
            leader_role="accent",
            leader_dx=-12,
            leader_dy=-14,
        )
        .add_callout(
            165.0,
            fit_s1[ny_c.index(165.0)],
            f"$\\sigma_o^2 = 1$: 斜率 ${e2['slope_s1']:.3f}$ 数量级/维",
            dx=-12,
            dy=-16,
            anchor="end",
            leader_role="primary",
            leader_dx=-8,
            leader_dy=-12,
        )
        .render()
    )

    # ------------------------------------------------------------------
    # Fig 3: Effect of observation variance sigma_o^2 on tau^2 and N_eff
    # ------------------------------------------------------------------
    s2_g = [float(v) for v in e3["sigma_o2"]]
    log_tau2_th = [float(v) for v in e3["log10_theory_tau2"]]
    log_tau2_sim = [float(v) for v in e3["log10_sim_tau2"]]
    log_neff = [float(v) for v in e3["log10_neff"]]

    svgs["fig3"] = (
        Chart(
            r"观测误差方差 $\sigma_o^2$ 对对数似然方差 $\tau^2$ 与有效集合规模 $N_{\mathrm{eff}}$ 的影响",
            subtitle=r"固定 $N_y = 40, N_e = 1000$ · 增大 $\sigma_o^2$（降低信噪比）显著压低 $\tau^2$ 并提升 $N_{\mathrm{eff}}$",
            theme=theme,
            x_domain=(0.0, 10.5),
            y_domain=(0.0, 3.1),
            x_ticks=[0, 1, 2, 4, 6, 8, 10],
            y_ticks=[0.0, 0.5, 1.0, 1.5, 2.0, 2.5, 3.0],
            x_label=r"观测误差方差 $\sigma_o^2$（信噪比倒数）",
            y_label=r"对数尺度指标 ($\log_{10} \tau^2$ 与 $\log_{10} N_{\mathrm{eff}}$)",
            x_grid=True,
            strict_math=True,
        )
        .add_legend(r"对数似然方差解析值 $\log_{10} \tau^2$", kind="line", role="secondary")
        .add_legend(r"对数似然方差仿真值", kind="dot", role="secondary")
        .add_legend(r"有效集合规模 $\log_{10} N_{\mathrm{eff}}$", kind="line", role="primary")
        .add_line(s2_g, log_tau2_th, role="secondary")
        .add_markers(s2_g, log_tau2_sim, glyph="triangle", size=7.5, role="secondary", fill_role="card")
        .add_line(s2_g, log_neff, role="primary")
        .add_markers(s2_g, log_neff, glyph="star", size=8.0, role="primary")
        .add_callout(
            1.0,
            log_tau2_th[2],
            f"$\\sigma_o^2 = 1$: $\\tau^2 = {e3['theory_tau2'][2]:.0f}$",
            dx=16,
            dy=-14,
            anchor="start",
            leader_role="secondary",
            leader_dx=12,
            leader_dy=-10,
        )
        .add_callout(
            1.0,
            log_neff[2],
            f"$\\sigma_o^2 = 1$: $N_{{\\mathrm{{eff}}}} \\approx {e3['mean_neff'][2]:.1f}$",
            dx=16,
            dy=16,
            anchor="start",
            leader_role="primary",
            leader_dx=12,
            leader_dy=12,
        )
        .add_callout(
            10.0,
            log_neff[-1],
            f"$\\sigma_o^2 = 10$: $N_{{\\mathrm{{eff}}}} \\approx {e3['mean_neff'][-1]:.0f}$",
            dx=-14,
            dy=20,
            anchor="end",
            leader_role="primary",
            leader_dx=-10,
            leader_dy=14,
        )
        .render()
    )

    # ------------------------------------------------------------------
    # Fig 4: 40D nonlinear ring chaotic system DA RMSE comparison
    # ------------------------------------------------------------------
    t_arr = [float(v) for v in e4["t"]]
    pf_r = [float(v) for v in e4["pf_rmse"]]
    en_r = [float(v) for v in e4["enkf_rmse"]]
    obs_line = [float(e4["sigma_o"]), float(e4["sigma_o"])]

    svgs["fig4"] = (
        Chart(
            r"40 维非线性环形混沌系统数据同化均方根误差对比",
            subtitle=r"强迫 $F = 8$，观测噪声 $\sigma_o = 1$ · 标准粒子滤波 ($N_e = 500$) 迅速发散，局地化集合线性滤波 ($N_e = 40$) 稳定追踪",
            theme=theme,
            x_domain=(0.0, 4.1),
            y_domain=(0.0, 5.6),
            x_ticks=[0.0, 0.5, 1.0, 1.5, 2.0, 2.5, 3.0, 3.5, 4.0],
            y_ticks=[0.0, 1.0, 2.0, 3.0, 4.0, 5.0],
            x_label=r"同化时间 $t$（模式无量纲时间）",
            y_label=r"40 维状态均方根误差 $\mathrm{RMSE}$",
            x_grid=True,
            strict_math=True,
        )
        .add_legend(r"标准粒子滤波 ($N_e = 500$)", kind="line", role="secondary")
        .add_legend(r"局地化集合线性滤波 ($N_e = 40$)", kind="line", role="primary")
        .add_legend(r"观测噪声标准差基线 ($\sigma_o = 1.0$)", kind="line", role="fg", dashed=True)
        .add_line([0.0, 4.0], obs_line, role="fg", dashed=True, thin=True)
        .add_line(t_arr, pf_r, role="secondary")
        .add_line(t_arr, en_r, role="primary")
        .add_callout(
            t_arr[-1],
            pf_r[-1],
            f"权重塌缩致发散 (末态 ${pf_r[-1]:.2f}$)",
            dx=-14,
            dy=-14,
            anchor="end",
            leader_role="secondary",
            leader_dx=-10,
            leader_dy=-10,
        )
        .add_callout(
            2.8,
            en_r[28],
            f"稳定追踪 (后段均值 ${e4['enkf_mean_rmse_tail']:.2f}$)",
            dx=-10,
            dy=-24,
            anchor="middle",
            leader_role="primary",
            leader_dx=-6,
            leader_dy=-18,
        )
        .render()
    )

    for name, content in svgs.items():
        m = FORBIDDEN_ZH_PATTERN.search(content)
        if m:
            raise ValueError(f"Forbidden eponymous term '{m.group(0)}' found in {name}.svg")
    return svgs


def main() -> int:
    ap = argparse.ArgumentParser(description="Build Snyder et al. (2008) Chinese charts via htd_charts.")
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
