#!/usr/bin/env python3
"""Deterministic pure-Python simulation for Bengtsson, Bickel, & Li (2008).

Model:
  Prior state X ~ N(0, I_d), observation Y | X ~ N(X, sigma^2 I_d).
  By orthogonal invariance of N(0, I_d), conditioned on y,
    ||y - X^(i)||_2^2 = (||y||_2 - Z_1)^2 + U_{d-1},
  where Z_1 ~ N(0, 1) and U_{d-1} ~ chi^2_{d-1} = 2 * Gamma((d-1)/2, 1) are independent.
  This yields exact single-step importance weights in O(N) time independent of d.

Outputs sim_data.json and sim_summary.json into --out-dir.
"""
from __future__ import annotations

import argparse
import json
import math
import random
from pathlib import Path
from typing import Any


def _eval_normal_step(
    rng: random.Random,
    d: int,
    n_particles: int,
    sigma2: float = 1.0,
    trials: int = 80,
) -> tuple[float, float, float]:
    """Exact single-step i.i.d. normal particle filter statistics.

    Returns:
      (mean_w_max, mean_neff_ratio, std_w_max)
    """
    wmax_list: list[float] = []
    neff_ratio_sum = 0.0
    inv_2s2 = -0.5 / sigma2
    half_d = 0.5 * d
    half_dm1 = 0.5 * (d - 1)
    y_scale = 2.0 * (1.0 + sigma2)

    for _ in range(trials):
        y_norm2 = y_scale * rng.gammavariate(half_d, 1.0)
        y_norm = math.sqrt(y_norm2)
        logw: list[float] = []
        for _ in range(n_particles):
            z1 = rng.gauss(0.0, 1.0)
            rem = 2.0 * rng.gammavariate(half_dm1, 1.0) if d > 1 else 0.0
            sq = (y_norm - z1) ** 2 + rem
            logw.append(inv_2s2 * sq)
        m = max(logw)
        ws = [math.exp(v - m) for v in logw]
        sw = sum(ws)
        inv_sw = 1.0 / sw
        wmax_list.append(inv_sw)
        sum_w2 = sum((w * inv_sw) ** 2 for w in ws)
        neff_ratio_sum += (1.0 / sum_w2) / n_particles

    mean_wmax = sum(wmax_list) / trials
    var_wmax = sum((w - mean_wmax) ** 2 for w in wmax_list) / max(1, trials - 1)
    return mean_wmax, neff_ratio_sum / trials, math.sqrt(var_wmax)


def _tau_normal(d: int, sigma2: float = 1.0) -> float:
    """Asymptotic std dev of log-weight D_i = ||y - X^(i)||^2 / (2 sigma^2)."""
    return math.sqrt(d * (3.0 + 2.0 * sigma2) / (2.0 * sigma2 * sigma2))


def run_exp1_collapse_vs_d(seed: int = 200801) -> dict[str, Any]:
    """Fig 1: Fixed N in {100, 1000, 10000}, E[max_i w_i] vs d in [1, 150]."""
    rng = random.Random(seed)
    dims = [1, 2, 3, 5, 7, 10, 14, 18, 22, 26, 30, 35, 40, 50, 60, 70, 80, 95, 110, 125, 140, 150]
    n_values = [100, 1000, 10000]
    sigma2 = 1.0
    series: dict[str, dict[str, list[float]]] = {}

    for n in n_values:
        trials = 100 if n <= 1000 else 50
        wmaxs: list[float] = []
        neff_ratios: list[float] = []
        stds: list[float] = []
        for d in dims:
            wm, nr, sd = _eval_normal_step(rng, d, n, sigma2=sigma2, trials=trials)
            wmaxs.append(round(wm, 6))
            neff_ratios.append(round(nr, 6))
            stds.append(round(sd, 6))
        series[str(n)] = {
            "w_max": wmaxs,
            "neff_ratio": neff_ratios,
            "w_max_std": stds,
        }

    return {
        "seed": seed,
        "sigma2": sigma2,
        "dims": dims,
        "n_values": n_values,
        "series": series,
    }


def run_exp2_phase_collapse(seed: int = 200802) -> dict[str, Any]:
    """Fig 2: Collapse phase curve: N_eff/N vs beta = tau / sqrt(2 ln N) across (d, N) pairs."""
    rng = random.Random(seed)
    sigma2 = 2.0  # tau = sqrt(7d / 8), allows fine sampling of beta in [0.2, 2.5]
    n_list = [100, 500, 2000, 10000]
    dims_map = {
        100: [1, 2, 3, 4, 6, 8, 12, 16, 22, 30, 42, 56],
        500: [1, 2, 3, 5, 8, 12, 18, 26, 36, 50, 68, 86],
        2000: [1, 2, 4, 7, 11, 16, 24, 34, 48, 66, 90, 112],
        10000: [1, 3, 6, 10, 15, 22, 32, 46, 64, 88, 118, 145],
    }

    groups: dict[str, dict[str, list[float]]] = {}
    for n in n_list:
        trials = 100 if n <= 500 else (70 if n <= 2000 else 45)
        s2ln = math.sqrt(2.0 * math.log(n))
        betas: list[float] = []
        neff_ratios: list[float] = []
        wmaxs: list[float] = []
        ds = dims_map[n]
        for d in ds:
            tau = _tau_normal(d, sigma2=sigma2)
            beta = tau / s2ln
            wm, nr, _ = _eval_normal_step(rng, d, n, sigma2=sigma2, trials=trials)
            betas.append(round(beta, 5))
            neff_ratios.append(round(nr, 6))
            wmaxs.append(round(wm, 6))
        groups[str(n)] = {
            "dims": ds,
            "beta": betas,
            "neff_ratio": neff_ratios,
            "w_max": wmaxs,
        }

    # Reference Gaussian-approximation envelope for N_eff / N ~ exp(-tau^2) at N=1000
    ref_betas = [0.05 + 0.05 * i for i in range(48)]
    ref_n = 1000.0
    ref_2ln = 2.0 * math.log(ref_n)
    ref_neff_ratio = [
        round(max(1.0 / ref_n, math.exp(-ref_2ln * (b * b))), 6) for b in ref_betas
    ]

    return {
        "seed": seed,
        "sigma2": sigma2,
        "n_values": n_list,
        "groups": groups,
        "ref_curve": {
            "n_ref": int(ref_n),
            "beta": [round(b, 4) for b in ref_betas],
            "neff_ratio": ref_neff_ratio,
        },
    }


def run_exp3_scaling_n_req(seed: int = 200803) -> dict[str, Any]:
    """Fig 3: Required particle count log10(N) to maintain E[max_i w_i] <= 0.5 vs dimension d."""
    rng = random.Random(seed)
    sigma2 = 1.0
    dims = [4, 6, 8, 10, 12, 14, 16, 18, 20, 22, 24, 26, 28, 30]
    log10_n_emp: list[float] = []
    n_emp: list[int] = []

    for d in dims:
        lo, hi = 0.6, 4.7
        for _ in range(13):
            mid = 0.5 * (lo + hi)
            n_try = max(2, int(round(10.0 ** mid)))
            trials = 70 if n_try <= 2000 else (40 if n_try <= 10000 else 25)
            wm, _, _ = _eval_normal_step(rng, d, n_try, sigma2=sigma2, trials=trials)
            if wm > 0.5:
                lo = mid
            else:
                hi = mid
        mid_final = 0.5 * (lo + hi)
        log10_n_emp.append(round(mid_final, 4))
        n_emp.append(int(round(10.0 ** mid_final)))

    # Ordinary least squares linear fit: log10(N_req) = a + b * d
    n_pts = len(dims)
    mean_d = sum(dims) / n_pts
    mean_y = sum(log10_n_emp) / n_pts
    slope = sum((x - mean_d) * (y - mean_y) for x, y in zip(dims, log10_n_emp)) / sum(
        (x - mean_d) ** 2 for x in dims
    )
    intercept = mean_y - slope * mean_d

    # Extrapolation grid up to d = 60
    fit_dims = [0, 10, 20, 30, 40, 50, 60]
    fit_log10_n = [round(intercept + slope * d, 4) for d in fit_dims]
    # Pure exponential rate c = slope * ln(10) so N ~ C * exp(c * d)
    exp_rate_c = slope * math.log(10.0)

    return {
        "seed": seed,
        "sigma2": sigma2,
        "threshold_wmax": 0.5,
        "dims": dims,
        "log10_n_req": log10_n_emp,
        "n_req": n_emp,
        "fit": {
            "intercept": round(intercept, 5),
            "slope_log10_per_d": round(slope, 5),
            "exp_rate_ln_per_d": round(exp_rate_c, 5),
            "dims": fit_dims,
            "log10_n": fit_log10_n,
        },
    }


def _eval_product_likelihood(
    rng: random.Random,
    d: int,
    n_particles: int,
    mode: str,
    nu: float = 3.0,
    sigma2: float = 1.0,
    trials: int = 50,
) -> float:
    """Evaluate E[max_i w_i] for product normal or symmetric heavy-tailed (Student-t) likelihood."""
    wmax_sum = 0.0
    c = 0.5 * (nu + 1.0)
    inv_ns = 1.0 / (nu * sigma2)
    inv_2s = 0.5 / sigma2
    sqrt_s2 = math.sqrt(sigma2)
    y_std_norm = math.sqrt(1.0 + sigma2)
    half_nu = 0.5 * nu

    for _ in range(trials):
        if mode == "normal":
            y = [rng.gauss(0.0, y_std_norm) for _ in range(d)]
        else:
            y = []
            for _ in range(d):
                xt = rng.gauss(0.0, 1.0)
                g = rng.gammavariate(half_nu, 1.0)
                eps = rng.gauss(0.0, 1.0) / math.sqrt(2.0 * g / nu) * sqrt_s2
                y.append(xt + eps)
        logw: list[float] = []
        if mode == "normal":
            for _ in range(n_particles):
                acc = 0.0
                for yj in y:
                    diff = yj - rng.gauss(0.0, 1.0)
                    acc -= inv_2s * diff * diff
                logw.append(acc)
        else:
            for _ in range(n_particles):
                acc = 0.0
                for yj in y:
                    diff = yj - rng.gauss(0.0, 1.0)
                    acc -= c * math.log1p(diff * diff * inv_ns)
                logw.append(acc)
        m = max(logw)
        sw = sum(math.exp(v - m) for v in logw)
        wmax_sum += 1.0 / sw
    return wmax_sum / trials


def run_exp4_heavy_tail_vs_normal(seed: int = 200804) -> dict[str, Any]:
    """Fig 4: E[max_i w_i] vs d comparing normal vs symmetric heavy-tailed likelihoods (N=500)."""
    rng = random.Random(seed)
    n_particles = 500
    sigma2 = 1.0
    dims = [1, 3, 5, 10, 15, 20, 30, 40, 55, 70, 90, 110, 130, 150]
    trials = 45

    w_normal: list[float] = []
    w_t3: list[float] = []
    w_t1: list[float] = []

    for d in dims:
        # Use exact O(N) sampler for normal, direct product sampler for heavy-tailed
        wn, _, _ = _eval_normal_step(rng, d, n_particles, sigma2=sigma2, trials=trials)
        wt3 = _eval_product_likelihood(rng, d, n_particles, mode="t", nu=3.0, sigma2=sigma2, trials=trials)
        wt1 = _eval_product_likelihood(rng, d, n_particles, mode="t", nu=1.0, sigma2=sigma2, trials=trials)
        w_normal.append(round(wn, 6))
        w_t3.append(round(wt3, 6))
        w_t1.append(round(wt1, 6))

    return {
        "seed": seed,
        "n_particles": n_particles,
        "sigma2": sigma2,
        "trials": trials,
        "dims": dims,
        "normal": w_normal,
        "heavy_nu3": w_t3,
        "heavy_nu1": w_t1,
    }


def build_summary(sim: dict[str, Any]) -> dict[str, Any]:
    e1 = sim["exp1_collapse_vs_d"]
    d1 = e1["dims"]
    idx10 = d1.index(10)
    idx40 = d1.index(40)
    idx150 = d1.index(150)

    e3 = sim["exp3_scaling_n_req"]
    e4 = sim["exp4_heavy_tail_vs_normal"]
    d4 = e4["dims"]
    idx4_20 = d4.index(20)
    idx4_40 = d4.index(40)
    idx4_150 = d4.index(150)

    return {
        "exp1_wmax_at_d10": {n: e1["series"][n]["w_max"][idx10] for n in ("100", "1000", "10000")},
        "exp1_wmax_at_d40": {n: e1["series"][n]["w_max"][idx40] for n in ("100", "1000", "10000")},
        "exp1_wmax_at_d150": {n: e1["series"][n]["w_max"][idx150] for n in ("100", "1000", "10000")},
        "exp3_slope_log10_per_d": e3["fit"]["slope_log10_per_d"],
        "exp3_intercept": e3["fit"]["intercept"],
        "exp3_exp_rate_ln_per_d": e3["fit"]["exp_rate_ln_per_d"],
        "exp3_d10_n_req": e3["n_req"][e3["dims"].index(10)],
        "exp3_d20_n_req": e3["n_req"][e3["dims"].index(20)],
        "exp3_d30_n_req": e3["n_req"][e3["dims"].index(30)],
        "exp3_extrap_d60_log10_n": e3["fit"]["log10_n"][-1],
        "exp4_d20": {
            "normal": e4["normal"][idx4_20],
            "heavy_nu3": e4["heavy_nu3"][idx4_20],
            "heavy_nu1": e4["heavy_nu1"][idx4_20],
        },
        "exp4_d40": {
            "normal": e4["normal"][idx4_40],
            "heavy_nu3": e4["heavy_nu3"][idx4_40],
            "heavy_nu1": e4["heavy_nu1"][idx4_40],
        },
        "exp4_d150": {
            "normal": e4["normal"][idx4_150],
            "heavy_nu3": e4["heavy_nu3"][idx4_150],
            "heavy_nu1": e4["heavy_nu1"][idx4_150],
        },
    }


def main() -> int:
    ap = argparse.ArgumentParser(description="Run Bengtsson, Bickel, & Li (2008) deterministic simulations.")
    ap.add_argument("--out-dir", required=True, help="Output directory for sim_data.json and sim_summary.json")
    args = ap.parse_args()

    out_dir = Path(args.out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)

    sim = {
        "exp1_collapse_vs_d": run_exp1_collapse_vs_d(),
        "exp2_phase_collapse": run_exp2_phase_collapse(),
        "exp3_scaling_n_req": run_exp3_scaling_n_req(),
        "exp4_heavy_tail_vs_normal": run_exp4_heavy_tail_vs_normal(),
    }
    summary = build_summary(sim)

    (out_dir / "sim_data.json").write_text(json.dumps(sim, indent=2), encoding="utf-8")
    (out_dir / "sim_summary.json").write_text(json.dumps(summary, indent=2), encoding="utf-8")
    print(json.dumps(summary, indent=2, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
