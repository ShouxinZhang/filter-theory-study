#!/usr/bin/env python3
"""Reich (2013) Chinese chart builder using htd_charts.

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
    r"(Bayes|Kalman|Gauss|Monge|Kantorovich|Wasserstein|Brenier|Lorenz|"
    r"Monte\s*Carlo|Sinkhorn|Lagrange|Euclidean|Runge|Kutta|Simpson|Hellinger|"
    r"Dirac|Markov|Hilbert|Frobenius|Kullback|Leibler|Shannon|Bregman|Birkhoff|"
    r"Reich|Cotter|Gordon|Evensen|Snyder|Bengtsson|Villani|Cuturi|"
    r"贝叶斯|卡尔曼|高斯|蒙日|坎托罗维奇|瓦瑟斯坦|布雷尼尔|洛伦兹|蒙特卡洛|辛克霍恩|"
    r"拉格朗日|欧几里得|欧氏|龙格|库塔|辛普森|海林格|狄拉克|马尔可夫|希尔伯特|"
    r"弗罗贝尼乌斯|库尔贝克|莱布勒|香农|布雷格曼|伯克霍夫|莱希|科特|戈登|埃文森|斯奈德|本特森|维拉尼)",
    re.IGNORECASE,
)


def build_all_charts(sim: dict[str, Any], theme: str = "editorial-academic") -> dict[str, str]:
    e1 = sim["exp1_variance"]
    e2 = sim["exp2_bimodal"]
    e3 = sim["exp3_diversity"]
    e4 = sim["exp4_chaotic40"]
    svgs: dict[str, str] = {}

    # ------------------------------------------------------------------
    # Fig 1: Posterior mean estimation variance across M in [20, 400]
    # ------------------------------------------------------------------
    recs = e1["records"]
    lm = [float(r["log10_M"]) for r in recs]
    lv_etpf = [float(r["log10_var_etpf"]) for r in recs]
    lv_mult = [float(r["log10_var_mult"]) for r in recs]
    lv_syst = [float(r["log10_var_syst"]) for r in recs]
    lv_ref = [float(v) for v in e1["ref_inv_m_log10"]]

    idx_m20 = 0
    idx_m80 = 4
    idx_m400 = len(recs) - 1

    svgs["fig1"] = (
        Chart(
            r"后验均值估计方差随集合规模 $M$ 的双对数标度对比",
            subtitle=r"确定性最优传输变换 $\bm{D} = M\bm{\Pi}^{\mathrm{opt}}$ 消除条件重采样噪声 · $R = 400$ 次独立随机抽样仿真（$M \in [20, 400]$）",
            theme=theme,
            x_domain=(1.22, 2.72),
            y_domain=(-3.05, -0.85),
            x_ticks=[1.3, 1.5, 1.7, 1.9, 2.1, 2.3, 2.5, 2.7],
            y_ticks=[-3.0, -2.6, -2.2, -1.8, -1.4, -1.0],
            x_label=r"集合粒子规模对数 $\log_{10} M$（对应 $M \in [20, 400]$）",
            y_label=r"后验均值估计方差对数 $\log_{10}\operatorname{Var}(\hat{\mu}^+)$",
            x_grid=True,
            strict_math=True,
        )
        .add_legend(r"集合变换粒子滤波 ($\bm{D} = M\bm{\Pi}^{\mathrm{opt}}$)", kind="line", role="primary")
        .add_legend(r"系统分层重采样", kind="line", role="accent")
        .add_legend(r"自举多项式重采样", kind="line", role="secondary")
        .add_legend(r"理论 $O(M^{-1})$ 渐近斜率参考", kind="line", role="fg", dashed=True)
        .add_line(lm, lv_ref, role="fg", dashed=True, thin=True)
        .add_line(lm, lv_mult, role="secondary")
        .add_markers(lm, lv_mult, glyph="triangle", size=7.5, role="secondary", fill_role="card")
        .add_line(lm, lv_syst, role="accent")
        .add_line(lm, lv_etpf, role="primary")
        .add_markers(lm, lv_etpf, glyph="star", size=8.5, role="primary")
        .add_callout(
            lm[idx_m20],
            lv_mult[idx_m20],
            f"$M = 20$ 多项式: ${recs[idx_m20]['var_mult']:.4f}$",
            dx=64,
            dy=-34,
            anchor="start",
            leader_role="secondary",
            leader_dx=54,
            leader_dy=-26,
        )
        .add_callout(
            lm[idx_m20],
            lv_etpf[idx_m20],
            f"$M = 20$ 变换滤波: ${recs[idx_m20]['var_etpf']:.4f}$ ($-{recs[idx_m20]['var_reduction_pct']:.1f}\\%$)",
            dx=6,
            dy=72,
            anchor="start",
            leader_role="primary",
            leader_dx=4,
            leader_dy=56,
        )
        .add_callout(
            lm[idx_m80],
            lv_etpf[idx_m80],
            f"全区间平均方差降幅 ${e1['mean_var_reduction_pct']:.1f}\\%$ (多项式约为 ${e1['mean_var_ratio']:.2f}\\times$)",
            dx=-10,
            dy=56,
            anchor="end",
            leader_role="primary",
            leader_dx=-7,
            leader_dy=42,
        )
        .add_callout(
            lm[idx_m400],
            lv_mult[idx_m400],
            f"$M = 400$ 多项式斜率 ${e1['slope_mult']:.2f}$",
            dx=26,
            dy=-82,
            anchor="end",
            leader_role="secondary",
            leader_dx=14,
            leader_dy=-64,
        )
        .add_callout(
            lm[idx_m400],
            lv_etpf[idx_m400],
            f"$M = 400$ 变换滤波: ${recs[idx_m400]['var_etpf']:.4f}$",
            dx=-24,
            dy=22,
            anchor="end",
            leader_role="primary",
            leader_dx=-16,
            leader_dy=15,
        )
        .render()
    )

    # ------------------------------------------------------------------
    # Fig 2: Bimodal non-Gaussian 1D posterior density comparison
    # ------------------------------------------------------------------
    grid = [float(v) for v in e2["grid"]]
    exact_p = [float(v) for v in e2["exact_pdf"]]
    etpf_p = [float(v) for v in e2["etpf_pdf"]]
    lin_p = [float(v) for v in e2["lin_pdf"]]

    ex_lp = e2["exact_left_peak"]
    ex_rp = e2["exact_right_peak"]
    et_rp = e2["etpf_right_peak"]
    ln_pk = e2["lin_peak"]

    svgs["fig2"] = (
        Chart(
            r"非线性二次观测下的双峰非正态后验密度更新对比",
            subtitle=r"观测模型 $Y = X^2 + N_y$（$y = 2.40, \sigma_y = 0.72, M = 400$）· 线性集合滤波塌缩至低密度谷底，集合变换精确保持双峰",
            theme=theme,
            x_domain=(-3.4, 3.65),
            y_domain=(-0.03, 1.15),
            x_ticks=[-3.0, -2.0, -1.0, 0.0, 1.0, 2.0, 3.0],
            y_ticks=[0.0, 0.2, 0.4, 0.6, 0.8, 1.0],
            x_label=r"一维状态变量 $x$",
            y_label=r"条件后验概率密度 $p_{X\mid Y}(x \mid y)$",
            x_grid=True,
            strict_math=True,
        )
        .add_legend(r"精确后验密度 $p_{X\mid Y}(x\mid y)$", kind="line", role="fg", dashed=True)
        .add_legend(r"集合变换粒子滤波 ($\mathrm{TV} = 0.093$)", kind="line", role="primary")
        .add_legend(r"线性最小均方集合滤波 ($\mathrm{TV} = 0.590$)", kind="line", role="secondary")
        .add_area(grid, exact_p, baseline=0.0, role="fg", opacity=0.09)
        .add_line(grid, exact_p, role="fg", dashed=True, thin=False)
        .add_line(grid, lin_p, role="secondary")
        .add_line(grid, etpf_p, role="primary")
        .add_markers(
            [float(ex_lp[0]), float(ex_rp[0])],
            [float(ex_lp[1]), float(ex_rp[1])],
            glyph="star",
            size=8.0,
            role="fg",
        )
        .add_callout(
            float(ex_lp[0]),
            float(ex_lp[1]),
            f"负分支峰值 ($x = {ex_lp[0]:.2f}$): 精确与变换滤波吻合",
            dx=10,
            dy=-26,
            anchor="start",
            leader_role="primary",
            leader_dx=7,
            leader_dy=-18,
        )
        .add_callout(
            float(et_rp[0]),
            float(et_rp[1]),
            f"正分支主峰 ($x = {ex_rp[0]:.2f}$): $\\mathrm{{TV}} = {e2['tv_etpf']:.3f}$",
            dx=16,
            dy=-18,
            anchor="start",
            leader_role="primary",
            leader_dx=11,
            leader_dy=-12,
        )
        .add_callout(
            float(ln_pk[0]),
            float(ln_pk[1]),
            f"线性滤波塌缩单峰 ($x = {ln_pk[0]:.2f}, p(0) = {e2['valley_lin']:.2f}$)",
            dx=-48,
            dy=-42,
            anchor="middle",
            leader_role="secondary",
            leader_dx=-32,
            leader_dy=-29,
        )
        .add_callout(
            -0.05,
            float(e2["valley_etpf"]),
            f"谷底 $p(0)$: ${e2['valley_exact']:.4f}$ vs ${e2['valley_etpf']:.4f}$",
            dx=0,
            dy=-16,
            anchor="middle",
            muted=True,
        )
        .render()
    )

    # ------------------------------------------------------------------
    # Fig 3: Unique-particle survival ratio over sequential cycles
    # ------------------------------------------------------------------
    cyc3 = [float(v) for v in e3["cycles"]]
    etpf_u = [float(v) * 100.0 for v in e3["etpf_mean"]]
    syst_u = [float(v) * 100.0 for v in e3["syst_mean"]]
    mult_u = [float(v) * 100.0 for v in e3["mult_mean"]]
    etpf_lo = [float(v) * 100.0 for v in e3["etpf_q10"]]
    etpf_hi = [float(v) * 100.0 for v in e3["etpf_q90"]]
    mult_lo = [float(v) * 100.0 for v in e3["mult_q10"]]
    mult_hi = [float(v) * 100.0 for v in e3["mult_q90"]]

    svgs["fig3"] = (
        Chart(
            r"序贯同化周期中的独立粒子存活率演化对比",
            subtitle=r"零过程噪声二维保守非线性振子（$M = 100, R = 30$ 次平均，阴影为 $10\%$ 至 $90\%$ 分位带）· 确定性凸组合避免样本贫化",
            theme=theme,
            x_domain=(0.0, 41.5),
            y_domain=(-3.0, 108.0),
            x_ticks=[0, 5, 10, 15, 20, 25, 30, 35, 40],
            y_ticks=[0, 20, 40, 60, 80, 100],
            x_label=r"序贯同化周期数 $k$",
            y_label=r"独立粒子存活率 $U_k / M$（$\%$）",
            x_grid=True,
            strict_math=True,
        )
        .add_legend(r"集合变换粒子滤波 ($\bm{X}_k^+ = \bm{X}_k^- \bm{D}_k$)", kind="line", role="primary")
        .add_legend(r"系统分层重采样", kind="line", role="accent")
        .add_legend(r"自举多项式重采样", kind="line", role="secondary")
        .add_band(cyc3, etpf_lo, etpf_hi, role="primary", opacity=0.16, show_edges=False)
        .add_band(cyc3, mult_lo, mult_hi, role="secondary", opacity=0.16, show_edges=False)
        .add_line(cyc3, mult_u, role="secondary")
        .add_line(cyc3, syst_u, role="accent")
        .add_line(cyc3, etpf_u, role="primary")
        .add_markers(
            [10.0, 20.0, 40.0],
            [etpf_u[10], etpf_u[20], etpf_u[40]],
            glyph="star",
            size=8.0,
            role="primary",
        )
        .add_markers(
            [10.0, 20.0, 40.0],
            [mult_u[10], mult_u[20], mult_u[40]],
            glyph="triangle",
            size=7.5,
            role="secondary",
            fill_role="card",
        )
        .add_callout(
            20.0,
            etpf_u[20],
            f"周期 $20$: 变换滤波维持 ${etpf_u[20]:.1f}\\%$ 独立粒子",
            dx=0,
            dy=32,
            anchor="middle",
            leader_role="primary",
            leader_dx=0,
            leader_dy=22,
        )
        .add_callout(
            40.0,
            etpf_u[40],
            f"周期 $40$: ${etpf_u[40]:.1f}\\%$（均方根误差 ${e3['mean_rmse_etpf']:.3f}$）",
            dx=-12,
            dy=46,
            anchor="end",
            leader_role="primary",
            leader_dx=-8,
            leader_dy=34,
        )
        .add_callout(
            10.0,
            syst_u[10],
            f"系统分层重采样 ($k = 10$): ${syst_u[10]:.1f}\\%$",
            dx=26,
            dy=-62,
            anchor="start",
            leader_role="accent",
            leader_dx=18,
            leader_dy=-46,
        )
        .add_callout(
            10.0,
            mult_u[10],
            f"自举多项式 ($k = 10$): 骤降至 ${mult_u[10]:.1f}\\%$",
            dx=42,
            dy=-64,
            anchor="start",
            leader_role="secondary",
            leader_dx=30,
            leader_dy=-48,
        )
        .add_callout(
            40.0,
            mult_u[40],
            f"周期 $40$ 严重贫化: ${mult_u[40]:.1f}\\%$（误差 ${e3['mean_rmse_mult']:.3f}$）",
            dx=-12,
            dy=-54,
            anchor="end",
            leader_role="secondary",
            leader_dx=-8,
            leader_dy=-40,
        )
        .render()
    )

    # ------------------------------------------------------------------
    # Fig 4: 40D cyclic nonlinear chaotic system assimilation RMSE
    # ------------------------------------------------------------------
    t4 = [float(v) for v in e4["times"]]
    r_boot = [float(v) for v in e4["rmse_boot"]]
    r_getpf = [float(v) for v in e4["rmse_getpf"]]
    r_letpf = [float(v) for v in e4["rmse_letpf"]]
    sig_y = float(e4["sig_y"])

    svgs["fig4"] = (
        Chart(
            r"$40$ 维环形非线性混沌动力系统序贯同化均方根误差演化",
            subtitle=r"$N_x = 40, F = 8.0, M = 40, \Delta t_{\mathrm{obs}} = 0.05, \sigma_y = 1.0, r_{\mathrm{loc}} = 2.0$ · 空间局部化破除高维权重塌缩",
            theme=theme,
            x_domain=(0.0, 4.12),
            y_domain=(0.0, 5.55),
            x_ticks=[0.0, 0.5, 1.0, 1.5, 2.0, 2.5, 3.0, 3.5, 4.0],
            y_ticks=[0.0, 1.0, 2.0, 3.0, 4.0, 5.0],
            x_label=r"无量纲物理时间 $t$（共 $K = 80$ 个同化周期）",
            y_label=r"状态估计均方根误差 $\mathrm{RMSE}_k$",
            x_grid=True,
            strict_math=True,
        )
        .add_legend(r"局部化集合变换粒子滤波 ($r_{\mathrm{loc}} = 2.0$)", kind="line", role="primary")
        .add_legend(r"全局集合变换粒子滤波（无局部化）", kind="line", role="accent")
        .add_legend(r"全局自举粒子滤波", kind="line", role="secondary")
        .add_legend(r"观测噪声基准 $\sigma_y = 1.0$", kind="line", role="fg", dashed=True)
        .add_line([0.0, 4.0], [sig_y, sig_y], role="fg", dashed=True, thin=True)
        .add_line(t4, r_boot, role="secondary")
        .add_line(t4, r_getpf, role="accent")
        .add_line(t4, r_letpf, role="primary")
        .add_markers(
            [t4[40], t4[-1]],
            [r_letpf[40], r_letpf[-1]],
            glyph="star",
            size=8.5,
            role="primary",
        )
        .add_markers(
            [t4[40], t4[-1]],
            [r_boot[40], r_boot[-1]],
            glyph="triangle",
            size=7.5,
            role="secondary",
            fill_role="card",
        )
        .add_callout(
            t4[56],
            r_boot[56],
            f"全局自举发散: 后半程均值 ${e4['late_rmse_boot']:.2f}$",
            dx=-12,
            dy=-28,
            anchor="end",
            leader_role="secondary",
            leader_dx=-8,
            leader_dy=-20,
        )
        .add_callout(
            t4[52],
            r_getpf[52],
            f"全局变换受高维塌缩: 均值 ${e4['late_rmse_getpf']:.2f}$ ($N_{{\\mathrm{{eff}}}} \\approx {e4['mean_ess_global']:.1f}$)",
            dx=6,
            dy=78,
            anchor="middle",
            leader_role="accent",
            leader_dx=4,
            leader_dy=62,
        )
        .add_callout(
            t4[62],
            r_letpf[62],
            f"局部化变换稳定锁定: 均值 ${e4['late_rmse_letpf']:.3f}$ ($-{e4['rmse_reduction_letpf_vs_boot_pct']:.1f}\\%$)",
            dx=-8,
            dy=-68,
            anchor="end",
            leader_role="primary",
            leader_dx=-5,
            leader_dy=-54,
        )
        .add_callout(
            0.60,
            sig_y,
            r"观测噪声基准 $\sigma_y = 1.0$",
            dx=0,
            dy=-10,
            anchor="start",
            muted=True,
        )
        .render()
    )

    for name, content in svgs.items():
        m = FORBIDDEN_ZH_PATTERN.search(content)
        if m:
            raise ValueError(f"Forbidden eponymous term '{m.group(0)}' found in {name}.svg")
    return svgs


def main() -> int:
    ap = argparse.ArgumentParser(description="Build Reich (2013) Chinese charts via htd_charts.")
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
