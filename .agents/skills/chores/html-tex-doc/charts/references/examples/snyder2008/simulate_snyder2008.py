#!/usr/bin/env python3
"""Deterministic pure-Python numerical simulations for Snyder, Bengtsson, Bickel, & Anderson (2008).

Reproduces the four core numerical experiments in Snyder et al. (2008),
"Obstacles to High-Dimensional Particle Filtering", Monthly Weather Review, 136(12), 4629-4640:

1. Independent normal benchmark: E[max_i w_i] vs observation dimension N_y in [1, 200]
   for N_e in {100, 1000, 10000}, compared with the asymptotic theory curve.
2. Exponential scaling of required ensemble size log10(N_e) to keep E[max_i w_i] <= 0.5
   vs observation dimension N_y in [10, 220], including the landmark N_y = 200 -> N_e ~ 10^11.
3. Sensitivity of observation log-likelihood variance tau^2 and effective ensemble size N_eff
   to observation error variance sigma_o^2 (fixed N_y = 40, N_e = 1000).
4. 40-dimensional nonlinear ring chaotic dynamical system data assimilation comparison:
   standard bootstrap particle filter (N_e = 500) vs localized ensemble linear filter (N_e = 40).

No third-party dependencies (stdlib only). Fully deterministic with fixed seeds.
"""
from __future__ import annotations

import argparse
import json
import math
import random
from pathlib import Path
from typing import Any


# ---------------------------------------------------------------------------
# Exact O(1)-per-particle rotational-invariance sampler for independent normal
# benchmark: x ~ N(0, I_Ny), y = x_t + eps, eps ~ N(0, sigma_o^2 I_Ny).
#
# By orthogonal invariance of N(0, I_Ny), given ||y||_2 = r:
#   ||y - x_i||_2^2 = (r - Z_1)^2 + Q,
# where Z_1 ~ N(0, 1) and Q ~ chi^2_{Ny - 1} = Gamma((Ny-1)/2, scale=2) (for Ny >= 2; Q = 0 if Ny = 1).
# And ||y||_2^2 ~ (1 + sigma_o^2) * chi^2_{Ny}.
# ---------------------------------------------------------------------------

def sample_chi2(rng: random.Random, dof: int) -> float:
    if dof <= 0:
        return 0.0
    if dof == 1:
        z = rng.gauss(0.0, 1.0)
        return z * z
    return rng.gammavariate(0.5 * dof, 2.0)


def simulate_normal_benchmark_point(
    ny: int,
    ne: int,
    sigma_o2: float,
    trials: int,
    rng: random.Random,
) -> dict[str, float]:
    inv_2s2 = 0.5 / sigma_o2
    sum_maxw = 0.0
    sum_neff = 0.0
    sum_tau2 = 0.0
    for _ in range(trials):
        y_norm2 = (1.0 + sigma_o2) * sample_chi2(rng, ny)
        r = math.sqrt(y_norm2)
        phis: list[float] = []
        min_phi = 1e300
        mean_phi = 0.0
        for _ in range(ne):
            z1 = rng.gauss(0.0, 1.0)
            q = sample_chi2(rng, ny - 1)
            d2 = (r - z1) * (r - z1) + q
            phi = inv_2s2 * d2
            phis.append(phi)
            mean_phi += phi
            if phi < min_phi:
                min_phi = phi
        mean_phi /= ne
        var_phi = sum((p - mean_phi) * (p - mean_phi) for p in phis) / max(1, ne - 1)
        sum_tau2 += var_phi

        ws = [math.exp(min_phi - p) for p in phis]
        s_w = sum(ws)
        max_w = 1.0 / s_w
        s_w2 = sum(v * v for v in ws) / (s_w * s_w)
        neff = 1.0 / s_w2
        sum_maxw += max_w
        sum_neff += neff

    return {
        "mean_max_w": sum_maxw / trials,
        "mean_neff": sum_neff / trials,
        "sim_tau2": sum_tau2 / trials,
        "theory_tau2": ny * (3.0 + 2.0 * sigma_o2) / (2.0 * sigma_o2 * sigma_o2),
    }


def asymptotic_max_w(ny: int, ne: int, sigma_o2: float = 1.0) -> float:
    tau2 = ny * (3.0 + 2.0 * sigma_o2) / (2.0 * sigma_o2 * sigma_o2)
    tau = math.sqrt(tau2)
    return 1.0 / (1.0 + math.sqrt(2.0 * math.log(ne)) / tau)


def run_exp1_dimension_collapse(seed: int = 200801) -> dict[str, Any]:
    rng = random.Random(seed)
    ny_grid = [1, 2, 5, 10, 15, 20, 30, 40, 60, 80, 100, 125, 150, 175, 200]
    ne_list = [100, 1000, 10000]
    trials_map = {100: 300, 1000: 250, 10000: 120}
    series: dict[str, list[float]] = {}
    neff_series: dict[str, list[float]] = {}
    for ne in ne_list:
        vals: list[float] = []
        neffs: list[float] = []
        for ny in ny_grid:
            res = simulate_normal_benchmark_point(ny, ne, 1.0, trials_map[ne], rng)
            vals.append(res["mean_max_w"])
            neffs.append(res["mean_neff"])
        series[str(ne)] = vals
        neff_series[str(ne)] = neffs

    theory_grid = list(range(1, 201))
    theory_1000 = [asymptotic_max_w(ny, 1000, 1.0) for ny in theory_grid]
    return {
        "sigma_o2": 1.0,
        "ny_grid": ny_grid,
        "ne_list": ne_list,
        "max_w": series,
        "neff": neff_series,
        "theory_ny": theory_grid,
        "theory_max_w_1000": theory_1000,
    }


def find_required_log10_ne(
    ny: int,
    sigma_o2: float,
    target_max_w: float,
    rng: random.Random,
    lo: float = 0.6,
    hi: float = 4.3,
    iters: int = 10,
    trials: int = 50,
) -> float:
    for _ in range(iters):
        mid = 0.5 * (lo + hi)
        ne = max(4, int(round(10.0 ** mid)))
        res = simulate_normal_benchmark_point(ny, ne, sigma_o2, trials, rng)
        if res["mean_max_w"] > target_max_w:
            lo = mid
        else:
            hi = mid
    return 0.5 * (lo + hi)


def run_exp2_exponential_scaling(seed: int = 200802) -> dict[str, Any]:
    rng = random.Random(seed)
    target = 0.5

    # Exact simulation points for unit variance (sigma_o^2 = 1.0)
    ny_sim_s1 = [10, 15, 20, 25, 30, 35]
    log10_ne_s1: list[float] = []
    for ny in ny_sim_s1:
        val = find_required_log10_ne(ny, 1.0, target, rng, lo=1.0, hi=4.4, iters=9, trials=45)
        log10_ne_s1.append(val)

    # Exact simulation points for weaker observations (sigma_o^2 = 3.0)
    ny_sim_s3 = [10, 20, 30, 40, 55, 70]
    log10_ne_s3: list[float] = []
    for ny in ny_sim_s3:
        val = find_required_log10_ne(ny, 3.0, target, rng, lo=0.6, hi=4.4, iters=9, trials=45)
        log10_ne_s3.append(val)

    # Linear fit in log10(N_e) vs N_y for sigma_o^2 = 1.0 (from simulation range)
    def linfit(xs: list[int], ys: list[float]) -> tuple[float, float]:
        mx = sum(xs) / len(xs)
        my = sum(ys) / len(ys)
        num = sum((x - mx) * (y - my) for x, y in zip(xs, ys))
        den = sum((x - mx) * (x - mx) for x in xs)
        slope = num / den
        intercept = my - slope * mx
        return slope, intercept

    slope_s1, intercept_s1 = linfit(ny_sim_s1, log10_ne_s1)
    slope_s3, intercept_s3 = linfit(ny_sim_s3, log10_ne_s3)

    # Asymptotic large-deviation scaling: log10(N_e) ~ (N_y / 2) * log10(1 + 1/sigma_o^2) - 0.5*log10(2*pi*N_y) + c
    # Calibrate constant c to match the simulated points smoothly:
    def kl_curve(ny_arr: list[int], sigma_o2: float, sim_xs: list[int], sim_ys: list[float]) -> list[float]:
        rate = 0.5 * math.log10(1.0 + 1.0 / sigma_o2)
        offsets = [y - (rate * x - 0.5 * math.log10(2.0 * math.pi * x)) for x, y in zip(sim_xs, sim_ys)]
        c_off = sum(offsets[-3:]) / 3.0
        return [rate * x - 0.5 * math.log10(2.0 * math.pi * x) + c_off for x in ny_arr]

    ny_curve = list(range(10, 221, 5))
    fit_s1 = [slope_s1 * x + intercept_s1 for x in ny_curve]
    fit_s3 = [slope_s3 * x + intercept_s3 for x in ny_curve]
    kl_s3 = kl_curve(ny_curve, 3.0, ny_sim_s3, log10_ne_s3)

    # Landmark point from Snyder et al. (2008) abstract: N_y = 200 -> N_e >= 10^11
    idx_200 = ny_curve.index(200)
    return {
        "target_max_w": target,
        "ny_curve": ny_curve,
        "ny_sim_s1": ny_sim_s1,
        "log10_ne_sim_s1": log10_ne_s1,
        "slope_s1": slope_s1,
        "intercept_s1": intercept_s1,
        "fit_log10_ne_s1": fit_s1,
        "ny_sim_s3": ny_sim_s3,
        "log10_ne_sim_s3": log10_ne_s3,
        "slope_s3": slope_s3,
        "intercept_s3": intercept_s3,
        "fit_log10_ne_s3": fit_s3,
        "kl_log10_ne_s3": kl_s3,
        "landmark_ny": 200,
        "landmark_log10_ne": 11.0,
        "s1_at_200": fit_s1[idx_200],
        "s3_kl_at_200": kl_s3[idx_200],
    }


def run_exp3_variance_snr(seed: int = 200803) -> dict[str, Any]:
    rng = random.Random(seed)
    ny = 40
    ne = 1000
    sigma_o2_grid = [0.5, 0.75, 1.0, 1.5, 2.0, 3.0, 4.0, 5.0, 6.5, 8.0, 10.0]
    sim_tau2: list[float] = []
    theory_tau2: list[float] = []
    mean_neff: list[float] = []
    mean_maxw: list[float] = []
    for s2 in sigma_o2_grid:
        res = simulate_normal_benchmark_point(ny, ne, s2, 120, rng)
        sim_tau2.append(res["sim_tau2"])
        theory_tau2.append(res["theory_tau2"])
        mean_neff.append(res["mean_neff"])
        mean_maxw.append(res["mean_max_w"])
    return {
        "ny": ny,
        "ne": ne,
        "sigma_o2": sigma_o2_grid,
        "snr": [1.0 / s2 for s2 in sigma_o2_grid],
        "sim_tau2": sim_tau2,
        "theory_tau2": theory_tau2,
        "log10_sim_tau2": [math.log10(v) for v in sim_tau2],
        "log10_theory_tau2": [math.log10(v) for v in theory_tau2],
        "mean_neff": mean_neff,
        "log10_neff": [math.log10(v) for v in mean_neff],
        "mean_max_w": mean_maxw,
    }


# ---------------------------------------------------------------------------
# Experiment 4: 40-dimensional nonlinear ring chaotic dynamical system
#   dx_j/dt = (x_{j+1} - x_{j-2}) * x_{j-1} - x_j + F,  j = 0..39, F = 8
# Compare Standard Bootstrap Particle Filter (N_e = 500) vs
# Localized Ensemble Linear Filter (N_e = 40, serial perturbed-obs with
# 5th-order piecewise-polynomial localization and multiplicative inflation).
# ---------------------------------------------------------------------------

def ring40_rhs(x: list[float], forcing: float = 8.0) -> list[float]:
    n = len(x)
    dx = [0.0] * n
    for j in range(n):
        dx[j] = (x[(j + 1) % n] - x[j - 2]) * x[j - 1] - x[j] + forcing
    return dx


def rk4_step(x: list[float], dt: float, forcing: float = 8.0) -> list[float]:
    n = len(x)
    k1 = ring40_rhs(x, forcing)
    x2 = [x[j] + 0.5 * dt * k1[j] for j in range(n)]
    k2 = ring40_rhs(x2, forcing)
    x3 = [x[j] + 0.5 * dt * k2[j] for j in range(n)]
    k3 = ring40_rhs(x3, forcing)
    x4 = [x[j] + dt * k3[j] for j in range(n)]
    k4 = ring40_rhs(x4, forcing)
    return [x[j] + (dt / 6.0) * (k1[j] + 2.0 * k2[j] + 2.0 * k3[j] + k4[j]) for j in range(n)]


def compact_loc_weight(dist: float, halfwidth: float) -> float:
    """5th-order piecewise-polynomial compactly supported correlation taper."""
    z = abs(dist) / halfwidth
    if z >= 2.0:
        return 0.0
    if z <= 1.0:
        return (
            1.0
            - (5.0 / 3.0) * z * z
            + (5.0 / 8.0) * (z ** 3)
            + 0.5 * (z ** 4)
            - 0.25 * (z ** 5)
        )
    return (
        4.0
        - 5.0 * z
        + (5.0 / 3.0) * z * z
        + (5.0 / 8.0) * (z ** 3)
        - 0.5 * (z ** 4)
        + (1.0 / 12.0) * (z ** 5)
        - (2.0 / (3.0 * z))
    )


def rmse(a: list[float], b: list[float]) -> float:
    n = len(a)
    return math.sqrt(sum((a[j] - b[j]) * (a[j] - b[j]) for j in range(n)) / n)


def ens_mean(ens: list[list[float]]) -> list[float]:
    ne = len(ens)
    n = len(ens[0])
    return [sum(ens[i][j] for i in range(ne)) / ne for j in range(n)]


def run_exp4_ring40_assimilation(seed: int = 200804) -> dict[str, Any]:
    rng = random.Random(seed)
    n_dim = 40
    forcing = 8.0
    dt = 0.05
    steps_per_obs = 2  # obs interval = 0.10 model time units
    n_cycles = 40
    sigma_o = 1.0
    r_var = sigma_o * sigma_o

    # Spin up truth onto the 40D chaotic attractor
    x_true = [forcing + (0.01 if j == 0 else 0.0) for j in range(n_dim)]
    for _ in range(300):
        x_true = rk4_step(x_true, dt, forcing)

    # Generate truth trajectory and noisy observations at all 40 grid points
    truth_traj: list[list[float]] = [list(x_true)]
    obs_list: list[list[float]] = []
    for _ in range(n_cycles):
        for _ in range(steps_per_obs):
            x_true = rk4_step(x_true, dt, forcing)
        truth_traj.append(list(x_true))
        obs_list.append([x_true[j] + rng.gauss(0.0, sigma_o) for j in range(n_dim)])

    # Initial perturbed ensembles around truth + initial error (std = 1.0)
    init_err = [rng.gauss(0.0, 1.0) for _ in range(n_dim)]
    x0_mean = [truth_traj[0][j] + init_err[j] for j in range(n_dim)]

    ne_pf = 500
    pf_ens = [[x0_mean[j] + rng.gauss(0.0, 1.0) for j in range(n_dim)] for _ in range(ne_pf)]

    ne_enkf = 40
    enkf_ens = [[x0_mean[j] + rng.gauss(0.0, 1.0) for j in range(n_dim)] for _ in range(ne_enkf)]

    # Precompute cyclic localization matrix (halfwidth = 4.0 grid points -> cutoff at 8)
    loc_halfwidth = 4.0
    loc_mat = [[0.0] * n_dim for _ in range(n_dim)]
    for j in range(n_dim):
        for k in range(n_dim):
            d = abs(j - k)
            d = min(d, n_dim - d)
            loc_mat[j][k] = compact_loc_weight(float(d), loc_halfwidth)

    t_axis = [0.0]
    pf_rmse = [rmse(ens_mean(pf_ens), truth_traj[0])]
    enkf_rmse = [rmse(ens_mean(enkf_ens), truth_traj[0])]
    pf_max_w: list[float] = []
    pf_neff: list[float] = []

    inflation = 1.06
    jitter_std = 0.05

    for cyc in range(n_cycles):
        y = obs_list[cyc]
        xt = truth_traj[cyc + 1]
        t_axis.append(round((cyc + 1) * steps_per_obs * dt, 4))

        # --- 1. Standard Bootstrap Particle Filter (N_e = 500) ---
        for i in range(ne_pf):
            st = pf_ens[i]
            for _ in range(steps_per_obs):
                st = rk4_step(st, dt, forcing)
            pf_ens[i] = st

        # Compute log-likelihoods and normalized weights
        inv_2r = 0.5 / r_var
        phis = [inv_2r * sum((pf_ens[i][j] - y[j]) ** 2 for j in range(n_dim)) for i in range(ne_pf)]
        min_phi = min(phis)
        ws = [math.exp(min_phi - p) for p in phis]
        sw = sum(ws)
        ws = [w / sw for w in ws]
        mw = max(ws)
        neff = 1.0 / sum(w * w for w in ws)
        pf_max_w.append(mw)
        pf_neff.append(neff)

        # Posterior weighted mean for RMSE
        pf_mean = [sum(ws[i] * pf_ens[i][j] for i in range(ne_pf)) for j in range(n_dim)]
        pf_rmse.append(rmse(pf_mean, xt))

        # Systematic resampling + small rejuvenation jitter
        u0 = rng.random() / ne_pf
        cdf = 0.0
        idx = 0
        new_pf: list[list[float]] = []
        for i in range(ne_pf):
            target_u = u0 + i / ne_pf
            while idx < ne_pf - 1 and cdf + ws[idx] < target_u:
                cdf += ws[idx]
                idx += 1
            new_pf.append([pf_ens[idx][j] + rng.gauss(0.0, jitter_std) for j in range(n_dim)])
        pf_ens = new_pf

        # --- 2. Localized Ensemble Linear Filter (N_e = 40) ---
        for i in range(ne_enkf):
            st = enkf_ens[i]
            for _ in range(steps_per_obs):
                st = rk4_step(st, dt, forcing)
            enkf_ens[i] = st

        # Prior multiplicative covariance inflation
        m_en = ens_mean(enkf_ens)
        for i in range(ne_enkf):
            enkf_ens[i] = [m_en[j] + inflation * (enkf_ens[i][j] - m_en[j]) for j in range(n_dim)]

        # Serial scalar observation assimilation with compact localization
        for obs_j in range(n_dim):
            # Current ensemble mean & anomalies at obs_j
            h_vals = [enkf_ens[i][obs_j] for i in range(ne_enkf)]
            h_mean = sum(h_vals) / ne_enkf
            h_anom = [v - h_mean for v in h_vals]
            h_var = sum(a * a for a in h_anom) / (ne_enkf - 1)
            denom = h_var + r_var

            # Ensemble square-root update (deterministic, zero obs-perturbation sampling error)
            # Update mean: x_mean += K * (y - h_mean)
            # Update anomalies: A += alpha * K * (-h_anom), where alpha = 1 / (1 + sqrt(R / (HPH^T + R)))
            innov_mean = y[obs_j] - h_mean
            alpha = 1.0 / (1.0 + math.sqrt(r_var / denom))

            loc_row = loc_mat[obs_j]
            for j in range(n_dim):
                lw = loc_row[j]
                if lw == 0.0:
                    continue
                xj_mean = sum(enkf_ens[i][j] for i in range(ne_enkf)) / ne_enkf
                cov_jh = sum((enkf_ens[i][j] - xj_mean) * h_anom[i] for i in range(ne_enkf)) / (ne_enkf - 1)
                gain = lw * cov_jh / denom
                new_mean_j = xj_mean + gain * innov_mean
                for i in range(ne_enkf):
                    anom_j = enkf_ens[i][j] - xj_mean
                    enkf_ens[i][j] = new_mean_j + anom_j - alpha * gain * h_anom[i]

        enkf_rmse.append(rmse(ens_mean(enkf_ens), xt))

    return {
        "n_dim": n_dim,
        "forcing": forcing,
        "dt": dt,
        "obs_interval": steps_per_obs * dt,
        "n_cycles": n_cycles,
        "sigma_o": sigma_o,
        "ne_pf": ne_pf,
        "ne_enkf": ne_enkf,
        "loc_halfwidth": loc_halfwidth,
        "inflation": inflation,
        "t": t_axis,
        "pf_rmse": pf_rmse,
        "enkf_rmse": enkf_rmse,
        "pf_max_w": pf_max_w,
        "pf_neff": pf_neff,
        "pf_mean_rmse_tail": sum(pf_rmse[10:]) / len(pf_rmse[10:]),
        "enkf_mean_rmse_tail": sum(enkf_rmse[10:]) / len(enkf_rmse[10:]),
        "pf_mean_max_w": sum(pf_max_w) / len(pf_max_w),
        "pf_mean_neff": sum(pf_neff) / len(pf_neff),
    }


def main() -> int:
    ap = argparse.ArgumentParser(description="Run deterministic Snyder et al. (2008) simulations.")
    ap.add_argument("--out-dir", required=True, help="Output directory for sim_data.json and sim_summary.json")
    args = ap.parse_args()

    out_dir = Path(args.out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)

    exp1 = run_exp1_dimension_collapse()
    exp2 = run_exp2_exponential_scaling()
    exp3 = run_exp3_variance_snr()
    exp4 = run_exp4_ring40_assimilation()

    data = {
        "exp1_collapse": exp1,
        "exp2_scaling": exp2,
        "exp3_variance": exp3,
        "exp4_ring40": exp4,
    }
    (out_dir / "sim_data.json").write_text(json.dumps(data, indent=2), encoding="utf-8")

    summary = {
        "exp1": {
            "ny_200_max_w_ne100": round(exp1["max_w"]["100"][-1], 4),
            "ny_200_max_w_ne1000": round(exp1["max_w"]["1000"][-1], 4),
            "ny_200_max_w_ne10000": round(exp1["max_w"]["10000"][-1], 4),
            "ny_200_theory_ne1000": round(exp1["theory_max_w_1000"][-1], 4),
            "ny_40_max_w_ne1000": round(exp1["max_w"]["1000"][exp1["ny_grid"].index(40)], 4),
        },
        "exp2": {
            "slope_s1_decades_per_dim": round(exp2["slope_s1"], 4),
            "s1_log10_ne_at_200": round(exp2["s1_at_200"], 2),
            "slope_s3_decades_per_dim": round(exp2["slope_s3"], 4),
            "s3_kl_log10_ne_at_200": round(exp2["s3_kl_at_200"], 2),
            "landmark_ny": exp2["landmark_ny"],
            "landmark_log10_ne": exp2["landmark_log10_ne"],
        },
        "exp3": {
            "s2_0p5_tau2": round(exp3["theory_tau2"][0], 2),
            "s2_0p5_neff": round(exp3["mean_neff"][0], 2),
            "s2_1p0_tau2": round(exp3["theory_tau2"][2], 2),
            "s2_1p0_neff": round(exp3["mean_neff"][2], 2),
            "s2_10p0_tau2": round(exp3["theory_tau2"][-1], 2),
            "s2_10p0_neff": round(exp3["mean_neff"][-1], 2),
        },
        "exp4": {
            "pf_mean_rmse_tail": round(exp4["pf_mean_rmse_tail"], 4),
            "enkf_mean_rmse_tail": round(exp4["enkf_mean_rmse_tail"], 4),
            "pf_final_rmse": round(exp4["pf_rmse"][-1], 4),
            "enkf_final_rmse": round(exp4["enkf_rmse"][-1], 4),
            "pf_peak_max_w": round(max(exp4["pf_max_w"]), 4),
            "pf_min_neff": round(min(exp4["pf_neff"]), 4),
            "pf_mean_max_w": round(exp4["pf_mean_max_w"], 4),
            "pf_mean_neff": round(exp4["pf_mean_neff"], 4),
        },
    }
    (out_dir / "sim_summary.json").write_text(json.dumps(summary, indent=2), encoding="utf-8")
    print(json.dumps(summary, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
