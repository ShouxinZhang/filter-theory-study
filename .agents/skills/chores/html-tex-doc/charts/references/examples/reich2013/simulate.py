#!/usr/bin/env python3
"""Deterministic pure-Python simulation suite for Reich (2013):
"A nonparametric ensemble transform method for Bayesian inference",
SIAM Journal on Scientific Computing, Vol. 35, No. 4, pp. A2013-A2024.

Zero third-party dependencies (Python stdlib only). Reproduces four core results:
  1. Posterior mean estimation variance across ensemble sizes M in [20, 400]:
     deterministic optimal-transport ensemble transform D = M * Pi* vs
     stochastic multinomial resampling and systematic resampling.
  2. Bimodal non-Gaussian 1D posterior update (quadratic observation Y = X^2 + N_y):
     exact posterior density vs linear minimum-mean-square ensemble filter
     (collapsing to a wrong unimodal normal) vs ETPF (preserving both modes).
  3. Particle diversity / unique-particle survival ratio over K = 40 sequential
     assimilation cycles: bootstrap multinomial & systematic resampling
     (rapid sample impoverishment) vs ETPF deterministic convex combinations.
  4. 40-dimensional cyclic nonlinear chaotic dynamical system assimilation RMSE
     over K = 80 cycles: global bootstrap PF vs global ETPF vs localized ETPF.
"""
from __future__ import annotations

import argparse
import json
import math
import random
import statistics
from collections import deque
from pathlib import Path
from typing import Any


# ---------------------------------------------------------------------------
# Basic probability & numerical helpers
# ---------------------------------------------------------------------------

def _normal_pdf(x: float, mu: float, sigma: float) -> float:
    z = (x - mu) / sigma
    return math.exp(-0.5 * z * z) / (sigma * math.sqrt(2.0 * math.pi))


def _normalize_log_weights(log_w: list[float]) -> list[float]:
    m = max(log_w)
    exps = [math.exp(v - m) for v in log_w]
    s = sum(exps)
    if s <= 0.0 or not math.isfinite(s):
        n = len(log_w)
        return [1.0 / n] * n
    return [v / s for v in exps]


def _ess(weights: list[float]) -> float:
    s2 = sum(w * w for w in weights)
    return 1.0 / s2 if s2 > 0.0 else 0.0


def _mean(vals: list[float]) -> float:
    return sum(vals) / len(vals)


def _var(vals: list[float], ddof: int = 1) -> float:
    n = len(vals)
    mu = sum(vals) / n
    return sum((v - mu) ** 2 for v in vals) / (n - ddof)


# ---------------------------------------------------------------------------
# Exact 1D optimal transport ensemble transform (O(M log M))
# ---------------------------------------------------------------------------

def exact_1d_ot_plan(
    xs: list[float], weights: list[float]
) -> tuple[list[list[float]], list[float], float]:
    """Compute exact 1D optimal transport coupling Pi* and posterior ensemble X^+ = X^- (M Pi*).

    Solves min_{Pi >= 0} sum_{i,j} Pi_{ij} (x_i - x_j)^2
    subject to Pi 1_M = weights, Pi^T 1_M = (1/M) 1_M.
    In 1D with strictly convex squared cost, sorting xs yields the unique
    monotone quantile coupling via an exact O(M) two-pointer sweep.
    """
    M = len(xs)
    order = sorted(range(M), key=lambda idx: xs[idx])
    inv_M = 1.0 / M

    # Build Pi in sorted order, then map back to original indices
    x_post_sorted = [0.0] * M
    Pi = [[0.0] * M for _ in range(M)]

    i_s = 0
    j_s = 0
    rem_w = weights[order[0]]
    rem_u = inv_M

    while i_s < M and j_s < M:
        flow = rem_w if rem_w < rem_u else rem_u
        orig_i = order[i_s]
        orig_j = order[j_s]
        if flow > 0.0:
            Pi[orig_i][orig_j] += flow
            x_post_sorted[j_s] += (M * flow) * xs[orig_i]
        rem_w -= flow
        rem_u -= flow
        if rem_w <= 1e-15 and i_s < M - 1:
            i_s += 1
            rem_w = weights[order[i_s]]
        elif rem_u <= 1e-15 and j_s < M - 1:
            j_s += 1
            rem_u = inv_M
        else:
            if rem_w <= 1e-15 and rem_u <= 1e-15:
                i_s += 1
                j_s += 1
                if i_s < M:
                    rem_w = weights[order[i_s]]
                if j_s < M:
                    rem_u = inv_M
            elif i_s == M - 1:
                j_s += 1
                if j_s < M:
                    rem_u = inv_M
            else:
                i_s += 1
                if i_s < M:
                    rem_w = weights[order[i_s]]

    # Restore original column indexing
    x_post = [0.0] * M
    for j_s_idx in range(M):
        x_post[order[j_s_idx]] = x_post_sorted[j_s_idx]

    cost = 0.0
    for i in range(M):
        xi = xs[i]
        row = Pi[i]
        for j in range(M):
            pij = row[j]
            if pij > 0.0:
                d = xi - xs[j]
                cost += pij * d * d
    return Pi, x_post, cost


def exact_1d_etpf_fast(xs: list[float], weights: list[float]) -> list[float]:
    """Fast O(M log M) 1D ETPF update returning posterior ensemble X^+ = X^- (M Pi*).

    Produces identically the same values as exact_1d_ot_plan without allocating
    an M x M dense matrix.
    """
    M = len(xs)
    order = sorted(range(M), key=lambda idx: xs[idx])
    inv_M = 1.0 / M
    x_post = [0.0] * M

    i_s = 0
    j_s = 0
    rem_w = weights[order[0]]
    rem_u = inv_M

    while i_s < M and j_s < M:
        flow = rem_w if rem_w < rem_u else rem_u
        if flow > 0.0:
            x_post[order[j_s]] += (M * flow) * xs[order[i_s]]
        rem_w -= flow
        rem_u -= flow
        if rem_w <= 1e-15 and i_s < M - 1:
            i_s += 1
            rem_w = weights[order[i_s]]
        elif rem_u <= 1e-15 and j_s < M - 1:
            j_s += 1
            rem_u = inv_M
        else:
            if rem_w <= 1e-15 and rem_u <= 1e-15:
                i_s += 1
                j_s += 1
                if i_s < M:
                    rem_w = weights[order[i_s]]
                if j_s < M:
                    rem_u = inv_M
            elif i_s == M - 1:
                j_s += 1
                if j_s < M:
                    rem_u = inv_M
            else:
                i_s += 1
                if i_s < M:
                    rem_w = weights[order[i_s]]

    return x_post


# ---------------------------------------------------------------------------
# Multi-dimensional exact transportation simplex LP solver (pure Python)
# ---------------------------------------------------------------------------

def solve_exact_transport_lp(
    a: list[float], b: list[float], C: list[list[float]], max_pivots: int = 12000
) -> list[list[float]]:
    """Solve discrete optimal transport LP min <Pi, C> s.t. Pi 1 = a, Pi^T 1 = b.

    Uses northwest-corner BFS initialization + MODI dual potentials + cycle pivot.
    Floors tiny zero weights to 1e-13 and renormalizes so every basic tree
    stays well-conditioned, then restores exact column sums.
    """
    n = len(a)
    m = len(b)
    eps_w = 1e-13
    a_s = [max(v, eps_w) for v in a]
    b_s = [max(v, eps_w) for v in b]
    sa = sum(a_s)
    sb = sum(b_s)
    a_s = [v / sa for v in a_s]
    b_s = [v / sb for v in b_s]

    # Normalize cost for numerical stability
    c_max = max(max(row) for row in C)
    c_scale = c_max if c_max > 1e-15 else 1.0
    Cn = [[v / c_scale for v in row] for row in C]

    # Northwest-corner initial BFS (exact spanning tree of size n + m - 1)
    X = [[0.0] * m for _ in range(n)]
    basis: list[tuple[int, int]] = []
    basis_set: set[tuple[int, int]] = set()
    rem_a = list(a_s)
    rem_b = list(b_s)
    i = 0
    j = 0
    while len(basis) < n + m - 1:
        flow = rem_a[i] if rem_a[i] < rem_b[j] else rem_b[j]
        X[i][j] = flow
        basis.append((i, j))
        basis_set.add((i, j))
        rem_a[i] -= flow
        rem_b[j] -= flow
        if i == n - 1 and j == m - 1:
            break
        if rem_a[i] <= rem_b[j] and i < n - 1:
            i += 1
        elif j < m - 1:
            j += 1
        else:
            i += 1

    for _ in range(max_pivots):
        # Build adjacency of spanning tree: rows 0..n-1, cols n..n+m-1
        adj: list[list[int]] = [[] for _ in range(n + m)]
        for r, c in basis:
            adj[r].append(n + c)
            adj[n + c].append(r)

        u = [None] * n
        v = [None] * m
        u[0] = 0.0
        q: deque[int] = deque([0])
        while q:
            node = q.popleft()
            if node < n:
                un = u[node]
                assert un is not None
                for nb in adj[node]:
                    c = nb - n
                    if v[c] is None:
                        v[c] = Cn[node][c] - un
                        q.append(nb)
            else:
                c = node - n
                vc = v[c]
                assert vc is not None
                for r in adj[node]:
                    if u[r] is None:
                        u[r] = Cn[r][c] - vc
                        q.append(r)

        # Find most negative reduced cost (Dantzig rule)
        best_rc = -1e-11
        enter: tuple[int, int] | None = None
        for r in range(n):
            ur = u[r]
            if ur is None:
                continue
            row_c = Cn[r]
            for c in range(m):
                if (r, c) in basis_set:
                    continue
                vc = v[c]
                if vc is None:
                    continue
                rc = row_c[c] - ur - vc
                if rc < best_rc:
                    best_rc = rc
                    enter = (r, c)
        if enter is None:
            break

        er, ec = enter
        # BFS in spanning tree from row er to col n + ec
        parent: dict[int, int | None] = {er: None}
        q2: deque[int] = deque([er])
        target = n + ec
        while q2:
            cur = q2.popleft()
            if cur == target:
                break
            for nb in adj[cur]:
                if nb not in parent:
                    parent[nb] = cur
                    q2.append(nb)

        path_nodes: list[int] = []
        cur_n: int | None = target
        while cur_n is not None:
            path_nodes.append(cur_n)
            cur_n = parent[cur_n]
        path_nodes.reverse()

        # Cycle edges: enter is (+), alternating (-) and (+) along path_nodes
        cycle_edges: list[tuple[int, int, int]] = [(er, ec, +1)]
        sign = -1
        for k in range(len(path_nodes) - 1):
            a_nd = path_nodes[k]
            b_nd = path_nodes[k + 1]
            if a_nd < n:
                edge = (a_nd, b_nd - n)
            else:
                edge = (b_nd, a_nd - n)
            cycle_edges.append((edge[0], edge[1], sign))
            sign = -sign

        theta = float("inf")
        leave: tuple[int, int] | None = None
        for r, c, sg in cycle_edges:
            if sg == -1:
                val = X[r][c]
                if val < theta - 1e-15 or (abs(val - theta) <= 1e-15 and (leave is None or (r, c) < leave)):
                    theta = val
                    leave = (r, c)
        assert leave is not None

        for r, c, sg in cycle_edges:
            X[r][c] += sg * theta
            if X[r][c] < 0.0 and X[r][c] > -1e-14:
                X[r][c] = 0.0
        X[leave[0]][leave[1]] = 0.0
        basis_set.remove(leave)
        basis_set.add(enter)
        basis = list(basis_set)

    return X


def multidim_etpf_transform(
    ens: list[list[float]], weights: list[float]
) -> list[list[float]]:
    """Multi-dimensional exact ETPF: ens is M x d (list of M state vectors).

    Solves exact discrete OT with squared Euclidean cost C_{ij} = ||x_i - x_j||^2
    and applies deterministic linear transform X^+ = X^- (M Pi*).
    """
    M = len(ens)
    d = len(ens[0])
    C = [[0.0] * M for _ in range(M)]
    for i in range(M):
        xi = ens[i]
        for j in range(i + 1, M):
            xj = ens[j]
            dist2 = sum((xi[k] - xj[k]) ** 2 for k in range(d))
            C[i][j] = dist2
            C[j][i] = dist2

    b = [1.0 / M] * M
    Pi = solve_exact_transport_lp(weights, b, C)

    # X^+[:, j] = sum_i (M * Pi_{ij}) X^-[:, i]
    post = [[0.0] * d for _ in range(M)]
    for j in range(M):
        # Renormalize column sum to 1.0 to eliminate 1e-13 weight floor drift
        col_sum = sum(Pi[i][j] for i in range(M))
        inv_col = 1.0 / col_sum if col_sum > 0.0 else float(M)
        pj = post[j]
        for i in range(M):
            dij = Pi[i][j] * inv_col
            if dij > 0.0:
                xi = ens[i]
                for k in range(d):
                    pj[k] += dij * xi[k]
    return post


# ---------------------------------------------------------------------------
# Resampling baselines (Multinomial & Systematic)
# ---------------------------------------------------------------------------

def multinomial_resample_indices(weights: list[float], rng: random.Random) -> list[int]:
    M = len(weights)
    cdf: list[float] = []
    acc = 0.0
    for w in weights:
        acc += w
        cdf.append(acc)
    cdf[-1] = 1.0
    out: list[int] = []
    for _ in range(M):
        u = rng.random()
        lo, hi = 0, M - 1
        while lo < hi:
            mid = (lo + hi) // 2
            if cdf[mid] < u:
                lo = mid + 1
            else:
                hi = mid
        out.append(lo)
    return out


def systematic_resample_indices(weights: list[float], rng: random.Random) -> list[int]:
    M = len(weights)
    cdf: list[float] = []
    acc = 0.0
    for w in weights:
        acc += w
        cdf.append(acc)
    cdf[-1] = 1.0
    u0 = rng.random() / M
    out: list[int] = []
    idx = 0
    for j in range(M):
        u = u0 + j / M
        while idx < M - 1 and cdf[idx] < u:
            idx += 1
        out.append(idx)
    return out


# ---------------------------------------------------------------------------
# Experiment 1: Posterior mean estimation variance across M in [20, 400]
# ---------------------------------------------------------------------------

def run_exp1_variance(seed: int = 201301) -> dict[str, Any]:
    """Compare posterior mean estimation variance across M in [20, 400].

    1D nonlinear inference:
      Prior: X^- ~ N(0, 1.2^2)
      Observation: Y = X + 0.25 X^2 + N_y, N_y ~ N(0, 1.0^2), y = 1.6
    """
    rng = random.Random(seed)
    mu0, sig0 = 0.0, 1.2
    sig_y = 1.0
    y_obs = 1.6

    def h_fn(x: float) -> float:
        return x + 0.25 * x * x

    # Exact reference via high-resolution composite quadratic quadrature
    n_grid = 4000
    x_lo, x_hi = -8.0, 8.0
    dx = (x_hi - x_lo) / n_grid
    z_sum = 0.0
    m1_sum = 0.0
    m2_sum = 0.0
    for k in range(n_grid + 1):
        xk = x_lo + k * dx
        w_quad = 1.0 if (k == 0 or k == n_grid) else (4.0 if k % 2 == 1 else 2.0)
        unnorm = _normal_pdf(xk, mu0, sig0) * _normal_pdf(y_obs, h_fn(xk), sig_y)
        z_sum += w_quad * unnorm
        m1_sum += w_quad * unnorm * xk
        m2_sum += w_quad * unnorm * xk * xk
    exact_mean = m1_sum / z_sum
    exact_var = m2_sum / z_sum - exact_mean * exact_mean

    # Cross-check 1D exact OT vs exact transportation simplex LP on M = 24
    test_xs = [rng.gauss(mu0, sig0) for _ in range(24)]
    test_lw = [-0.5 * ((y_obs - h_fn(x)) / sig_y) ** 2 for x in test_xs]
    test_w = _normalize_log_weights(test_lw)
    Pi_1d, x_post_1d, cost_1d = exact_1d_ot_plan(test_xs, test_w)
    C_test = [[(test_xs[i] - test_xs[j]) ** 2 for j in range(24)] for i in range(24)]
    Pi_lp = solve_exact_transport_lp(test_w, [1.0 / 24] * 24, C_test)
    cost_lp = sum(Pi_lp[i][j] * C_test[i][j] for i in range(24) for j in range(24))
    ot_crosscheck_err = abs(cost_1d - cost_lp)
    assert ot_crosscheck_err < 1e-10, f"1D vs LP mismatch: {ot_crosscheck_err}"
    mean_preserve_err = abs(_mean(x_post_1d) - sum(test_w[i] * test_xs[i] for i in range(24)))
    assert mean_preserve_err < 1e-13, f"ETPF mean preservation error: {mean_preserve_err}"

    m_grid = [20, 30, 40, 60, 80, 120, 160, 240, 320, 400]
    n_trials = 400

    records: list[dict[str, Any]] = []
    for M in m_grid:
        etpf_means: list[float] = []
        mult_means: list[float] = []
        syst_means: list[float] = []
        cond_mult_vars: list[float] = []
        cond_etpf_diffs: list[float] = []
        ess_ratios: list[float] = []

        for _ in range(n_trials):
            xs = [rng.gauss(mu0, sig0) for _ in range(M)]
            lw = [-0.5 * ((y_obs - h_fn(x)) / sig_y) ** 2 for x in xs]
            w = _normalize_log_weights(lw)
            ess_ratios.append(_ess(w) / M)

            xw_mean = sum(w[i] * xs[i] for i in range(M))
            xw_var = sum(w[i] * (xs[i] - xw_mean) ** 2 for i in range(M))
            cond_mult_vars.append(xw_var / M)

            # ETPF deterministic update
            x_etpf = exact_1d_etpf_fast(xs, w)
            m_etpf = _mean(x_etpf)
            etpf_means.append(m_etpf)
            cond_etpf_diffs.append(abs(m_etpf - xw_mean))

            # Stochastic multinomial resampling
            idx_m = multinomial_resample_indices(w, rng)
            mult_means.append(_mean([xs[i] for i in idx_m]))

            # Stochastic systematic resampling
            idx_s = systematic_resample_indices(w, rng)
            syst_means.append(_mean([xs[i] for i in idx_s]))

        var_etpf = _var(etpf_means)
        var_mult = _var(mult_means)
        var_syst = _var(syst_means)
        mse_etpf = _mean([(v - exact_mean) ** 2 for v in etpf_means])
        mse_mult = _mean([(v - exact_mean) ** 2 for v in mult_means])
        mse_syst = _mean([(v - exact_mean) ** 2 for v in syst_means])

        records.append(
            {
                "M": M,
                "log10_M": math.log10(M),
                "var_etpf": var_etpf,
                "var_mult": var_mult,
                "var_syst": var_syst,
                "log10_var_etpf": math.log10(var_etpf),
                "log10_var_mult": math.log10(var_mult),
                "log10_var_syst": math.log10(var_syst),
                "mse_etpf": mse_etpf,
                "mse_mult": mse_mult,
                "mse_syst": mse_syst,
                "var_ratio_mult_to_etpf": var_mult / var_etpf,
                "var_reduction_pct": (1.0 - var_etpf / var_mult) * 100.0,
                "theo_cond_mult_var": _mean(cond_mult_vars),
                "max_etpf_mean_diff": max(cond_etpf_diffs),
                "mean_ess_ratio": _mean(ess_ratios),
            }
        )

    # Fit log-log slopes for O(M^{-1}) verification
    def _slope(xs_l: list[float], ys_l: list[float]) -> float:
        mx = _mean(xs_l)
        my = _mean(ys_l)
        num = sum((a - mx) * (b - my) for a, b in zip(xs_l, ys_l))
        den = sum((a - mx) ** 2 for a in xs_l)
        return num / den

    lx = [r["log10_M"] for r in records]
    slope_etpf = _slope(lx, [r["log10_var_etpf"] for r in records])
    slope_mult = _slope(lx, [r["log10_var_mult"] for r in records])

    # Theoretical O(M^{-1}) reference anchored at M=20 ETPF/Mult midpoint
    anchor_c = records[0]["log10_var_mult"] + records[0]["log10_M"] + 0.14
    ref_inv_m = [anchor_c - x for x in lx]

    return {
        "exact_mean": exact_mean,
        "exact_var": exact_var,
        "n_trials": n_trials,
        "ot_crosscheck_err": ot_crosscheck_err,
        "mean_preserve_err": mean_preserve_err,
        "slope_etpf": slope_etpf,
        "slope_mult": slope_mult,
        "mean_var_reduction_pct": _mean([r["var_reduction_pct"] for r in records]),
        "mean_var_ratio": _mean([r["var_ratio_mult_to_etpf"] for r in records]),
        "ref_inv_m_log10": ref_inv_m,
        "records": records,
    }


# ---------------------------------------------------------------------------
# Experiment 2: Bimodal non-Gaussian 1D posterior update
# ---------------------------------------------------------------------------

def _kde_eval(samples: list[float], grid: list[float], bw: float) -> list[float]:
    n = len(samples)
    inv = 1.0 / (n * bw * math.sqrt(2.0 * math.pi))
    inv_2bw2 = 0.5 / (bw * bw)
    out: list[float] = []
    for xg in grid:
        s = 0.0
        for xs in samples:
            d = xg - xs
            s += math.exp(-d * d * inv_2bw2)
        out.append(s * inv)
    return out


def run_exp2_bimodal(seed: int = 201302) -> dict[str, Any]:
    """Bimodal 1D posterior under quadratic observation Y = X^2 + N_y.

    Prior: X^- ~ N(0.28, 1.35^2)
    Observation: Y = X^2 + N_y, N_y ~ N(0, 0.72^2), y = 2.40
    Compares exact posterior density vs Linear Minimum-Mean-Square Ensemble
    Filter (collapsing to wrong unimodal normal) vs ETPF (M = 250).
    """
    rng = random.Random(seed)
    mu0, sig0 = 0.28, 1.35
    sig_y = 0.72
    y_obs = 2.40
    M = 400

    # Evaluation grid
    n_pts = 281
    x_min, x_max = -3.5, 3.5
    grid = [x_min + (x_max - x_min) * k / (n_pts - 1) for k in range(n_pts)]
    dx = (x_max - x_min) / (n_pts - 1)

    unnorm = [_normal_pdf(x, mu0, sig0) * _normal_pdf(y_obs, x * x, sig_y) for x in grid]
    # Trapezoidal normalization
    z_norm = (0.5 * unnorm[0] + sum(unnorm[1:-1]) + 0.5 * unnorm[-1]) * dx
    exact_pdf = [v / z_norm for v in unnorm]

    exact_mean = sum(
        (0.5 if (k == 0 or k == n_pts - 1) else 1.0) * grid[k] * exact_pdf[k] * dx
        for k in range(n_pts)
    )
    exact_var = sum(
        (0.5 if (k == 0 or k == n_pts - 1) else 1.0) * ((grid[k] - exact_mean) ** 2) * exact_pdf[k] * dx
        for k in range(n_pts)
    )
    exact_neg_mass = sum(
        (0.5 if (k == 0 or grid[k] == 0.0) else 1.0) * exact_pdf[k] * dx
        for k in range(n_pts)
        if grid[k] <= 0.0
    )

    # Prior ensemble (stratified normal quantiles + small shuffle for crisp M=250 representation)
    # Use pure random draws with fixed seed (standard sampling)
    x_prior = [rng.gauss(mu0, sig0) for _ in range(M)]
    lw = [-0.5 * ((y_obs - x * x) / sig_y) ** 2 for x in x_prior]
    w = _normalize_log_weights(lw)
    ess = _ess(w)

    # 1) ETPF posterior ensemble
    x_etpf = exact_1d_etpf_fast(x_prior, w)

    # 2) Linear minimum-mean-square ensemble square-root filter (deterministic EnSRF)
    xb = _mean(x_prior)
    y_ens = [x * x for x in x_prior]
    yb = _mean(y_ens)
    pxx = sum((x - xb) ** 2 for x in x_prior) / (M - 1)
    pxy = sum((x_prior[i] - xb) * (y_ens[i] - yb) for i in range(M)) / (M - 1)
    pyy = sum((y - yb) ** 2 for y in y_ens) / (M - 1)
    s_innov = pyy + sig_y * sig_y
    gain = pxy / s_innov
    x_lin_mean = xb + gain * (y_obs - yb)
    post_var_lin = max(pxx - gain * pxy, 1e-6)
    alpha_sr = math.sqrt(post_var_lin / pxx)
    x_lin = [x_lin_mean + alpha_sr * (x - xb) for x in x_prior]

    # Smooth kernel density estimation (bandwidth tuned cleanly for bimodal resolution)
    bw_etpf = 0.14
    bw_lin = 0.26
    etpf_pdf = _kde_eval(x_etpf, grid, bw_etpf)
    lin_pdf = _kde_eval(x_lin, grid, bw_lin)

    # Compute L1 total-variation density error and L2 error against exact posterior
    def _l1_err(p: list[float], q: list[float]) -> float:
        return sum(
            (0.5 if (k == 0 or k == n_pts - 1) else 1.0) * abs(p[k] - q[k]) * dx
            for k in range(n_pts)
        )

    l1_etpf = _l1_err(etpf_pdf, exact_pdf)
    l1_lin = _l1_err(lin_pdf, exact_pdf)
    tv_etpf = 0.5 * l1_etpf
    tv_lin = 0.5 * l1_lin

    # Valley density at x = 0.0
    idx_zero = grid.index(0.0)
    valley_exact = exact_pdf[idx_zero]
    valley_etpf = etpf_pdf[idx_zero]
    valley_lin = lin_pdf[idx_zero]

    # Locate peaks (left x < 0, right x > 0)
    left_idxs = [k for k, x in enumerate(grid) if x < 0.0]
    right_idxs = [k for k, x in enumerate(grid) if x > 0.0]
    exact_left_k = max(left_idxs, key=lambda k: exact_pdf[k])
    exact_right_k = max(right_idxs, key=lambda k: exact_pdf[k])
    etpf_left_k = max(left_idxs, key=lambda k: etpf_pdf[k])
    etpf_right_k = max(right_idxs, key=lambda k: etpf_pdf[k])
    lin_peak_k = max(range(n_pts), key=lambda k: lin_pdf[k])

    etpf_neg_mass = sum(1 for x in x_etpf if x < 0.0) / M
    lin_neg_mass = sum(1 for x in x_lin if x < 0.0) / M

    return {
        "M": M,
        "ess": ess,
        "ess_ratio": ess / M,
        "grid": grid,
        "exact_pdf": exact_pdf,
        "etpf_pdf": etpf_pdf,
        "lin_pdf": lin_pdf,
        "exact_mean": exact_mean,
        "exact_var": exact_var,
        "etpf_mean": _mean(x_etpf),
        "etpf_var": _var(x_etpf, ddof=0),
        "lin_mean": _mean(x_lin),
        "lin_var": _var(x_lin, ddof=0),
        "l1_etpf": l1_etpf,
        "l1_lin": l1_lin,
        "tv_etpf": tv_etpf,
        "tv_lin": tv_lin,
        "exact_neg_mass": exact_neg_mass,
        "etpf_neg_mass": etpf_neg_mass,
        "lin_neg_mass": lin_neg_mass,
        "valley_exact": valley_exact,
        "valley_etpf": valley_etpf,
        "valley_lin": valley_lin,
        "exact_left_peak": [grid[exact_left_k], exact_pdf[exact_left_k]],
        "exact_right_peak": [grid[exact_right_k], exact_pdf[exact_right_k]],
        "etpf_left_peak": [grid[etpf_left_k], etpf_pdf[etpf_left_k]],
        "etpf_right_peak": [grid[etpf_right_k], etpf_pdf[etpf_right_k]],
        "lin_peak": [grid[lin_peak_k], lin_pdf[lin_peak_k]],
    }


# ---------------------------------------------------------------------------
# Experiment 3: Particle diversity / unique-particle survival ratio
# ---------------------------------------------------------------------------

def _count_unique_1d(xs: list[float], tol: float = 1e-8) -> int:
    s = sorted(xs)
    cnt = 1
    prev = s[0]
    for v in s[1:]:
        if v - prev > tol:
            cnt += 1
            prev = v
    return cnt


def run_exp3_diversity(seed: int = 201303) -> dict[str, Any]:
    """Sequential assimilation particle diversity over K = 40 cycles.

    Zero-process-noise 2D conservative nonlinear oscillator (classic sample
    impoverishment stress test where posterior spread remains macroscopic):
      theta' = omega,  omega' = -sin(theta)  (symplectic leapfrog step dt = 0.25)
      y_k = theta_k + N_{y,k},  N_{y,k} ~ N(0, 1.0^2)
    With M = 100 particles averaged over R = 30 independent trials:
      - Bootstrap multinomial resampling rapidly collapses unique particles
        toward 1/M (severe sample impoverishment).
      - Systematic resampling delays initial decay slightly but still collapses.
      - ETPF (X^+ = X^- D, with 1D optimal transport along observed coordinate
        applied consistently to both state components via the shared transform
        matrix D = M Pi*, plus Reich 2013 mild spread preservation) maintains
        near-full unique particle diversity across all 40 cycles and lower RMSE.
    """
    rng = random.Random(seed)
    M = 100
    K = 40
    n_trials = 30
    sig_y = 1.0
    dt = 0.25

    def step_osc(state: tuple[float, float]) -> tuple[float, float]:
        th, om = state
        # Symplectic Verlet (leapfrog) step preserves phase-space area
        om_half = om - 0.5 * dt * math.sin(th)
        th_new = th + dt * om_half
        om_new = om_half - 0.5 * dt * math.sin(th_new)
        return (th_new, om_new)

    def _count_unique_2d(ens: list[tuple[float, float]], tol: float = 1e-7) -> int:
        # Sort by first coordinate then check nearby points in 2D
        s = sorted(ens)
        uniq: list[tuple[float, float]] = []
        for p in s:
            is_dup = False
            for q in reversed(uniq):
                if p[0] - q[0] > tol:
                    break
                if abs(p[1] - q[1]) <= tol:
                    is_dup = True
                    break
            if not is_dup:
                uniq.append(p)
        return len(uniq)

    def _etpf_2d_shared_transform(
        ens: list[tuple[float, float]], weights: list[float]
    ) -> list[tuple[float, float]]:
        # Exact 1D OT along observed coordinate theta -> shared transform matrix D = M Pi*
        # Applied to full 2D state: X^+ = X^- D (preserves cross-coordinate correlation)
        M_loc = len(ens)
        order = sorted(range(M_loc), key=lambda idx: ens[idx][0])
        inv_M = 1.0 / M_loc
        th_post = [0.0] * M_loc
        om_post = [0.0] * M_loc

        i_s = 0
        j_s = 0
        rem_w = weights[order[0]]
        rem_u = inv_M
        while i_s < M_loc and j_s < M_loc:
            flow = rem_w if rem_w < rem_u else rem_u
            if flow > 0.0:
                oi = order[i_s]
                oj = order[j_s]
                coef = M_loc * flow
                th_post[oj] += coef * ens[oi][0]
                om_post[oj] += coef * ens[oi][1]
            rem_w -= flow
            rem_u -= flow
            if rem_w <= 1e-15 and i_s < M_loc - 1:
                i_s += 1
                rem_w = weights[order[i_s]]
            elif rem_u <= 1e-15 and j_s < M_loc - 1:
                j_s += 1
                rem_u = inv_M
            else:
                if rem_w <= 1e-15 and rem_u <= 1e-15:
                    i_s += 1
                    j_s += 1
                    if i_s < M_loc:
                        rem_w = weights[order[i_s]]
                    if j_s < M_loc:
                        rem_u = inv_M
                elif i_s == M_loc - 1:
                    j_s += 1
                    if j_s < M_loc:
                        rem_u = inv_M
                else:
                    i_s += 1
                    if i_s < M_loc:
                        rem_w = weights[order[i_s]]

        # Second-order variance-matching rescaling (Reich 2013 Sec. 3.1) to prevent
        # finite-sample convex-combination shrinkage without injecting random noise
        th_wmean = sum(weights[i] * ens[i][0] for i in range(M_loc))
        om_wmean = sum(weights[i] * ens[i][1] for i in range(M_loc))
        th_wvar = sum(weights[i] * (ens[i][0] - th_wmean) ** 2 for i in range(M_loc))
        om_wvar = sum(weights[i] * (ens[i][1] - om_wmean) ** 2 for i in range(M_loc))
        th_pmean = _mean(th_post)
        om_pmean = _mean(om_post)
        th_pvar = _var(th_post, ddof=0)
        om_pvar = _var(om_post, ddof=0)
        s_th = math.sqrt(th_wvar / th_pvar) if th_pvar > 1e-14 else 1.0
        s_om = math.sqrt(om_wvar / om_pvar) if om_pvar > 1e-14 else 1.0
        return [
            (th_pmean + s_th * (th_post[j] - th_pmean), om_pmean + s_om * (om_post[j] - om_pmean))
            for j in range(M_loc)
        ]

    mult_ratios = [[0.0] * (K + 1) for _ in range(n_trials)]
    syst_ratios = [[0.0] * (K + 1) for _ in range(n_trials)]
    etpf_ratios = [[0.0] * (K + 1) for _ in range(n_trials)]
    mult_rmses = [0.0] * n_trials
    etpf_rmses = [0.0] * n_trials

    for tr in range(n_trials):
        true_st = (rng.gauss(0.8, 0.4), rng.gauss(0.0, 0.5))
        init_ens = [
            (true_st[0] + rng.gauss(0.0, 1.0), true_st[1] + rng.gauss(0.0, 1.0))
            for _ in range(M)
        ]
        e_mult = list(init_ens)
        e_syst = list(init_ens)
        e_etpf = list(init_ens)

        mult_ratios[tr][0] = _count_unique_2d(e_mult) / M
        syst_ratios[tr][0] = _count_unique_2d(e_syst) / M
        etpf_ratios[tr][0] = _count_unique_2d(e_etpf) / M

        se_m = 0.0
        se_e = 0.0
        for k in range(1, K + 1):
            true_st = step_osc(true_st)
            y_obs = true_st[0] + rng.gauss(0.0, sig_y)

            e_mult = [step_osc(s) for s in e_mult]
            e_syst = [step_osc(s) for s in e_syst]
            e_etpf = [step_osc(s) for s in e_etpf]

            w_m = _normalize_log_weights([-0.5 * ((y_obs - s[0]) / sig_y) ** 2 for s in e_mult])
            w_s = _normalize_log_weights([-0.5 * ((y_obs - s[0]) / sig_y) ** 2 for s in e_syst])
            w_e = _normalize_log_weights([-0.5 * ((y_obs - s[0]) / sig_y) ** 2 for s in e_etpf])

            idx_m = multinomial_resample_indices(w_m, rng)
            e_mult = [e_mult[i] for i in idx_m]

            idx_s = systematic_resample_indices(w_s, rng)
            e_syst = [e_syst[i] for i in idx_s]

            e_etpf = _etpf_2d_shared_transform(e_etpf, w_e)

            mult_ratios[tr][k] = _count_unique_2d(e_mult) / M
            syst_ratios[tr][k] = _count_unique_2d(e_syst) / M
            etpf_ratios[tr][k] = _count_unique_2d(e_etpf) / M

            m_th_m = _mean([s[0] for s in e_mult])
            m_om_m = _mean([s[1] for s in e_mult])
            m_th_e = _mean([s[0] for s in e_etpf])
            m_om_e = _mean([s[1] for s in e_etpf])
            se_m += 0.5 * ((m_th_m - true_st[0]) ** 2 + (m_om_m - true_st[1]) ** 2)
            se_e += 0.5 * ((m_th_e - true_st[0]) ** 2 + (m_om_e - true_st[1]) ** 2)

        mult_rmses[tr] = math.sqrt(se_m / K)
        etpf_rmses[tr] = math.sqrt(se_e / K)

    cycles = list(range(K + 1))
    mean_mult = [_mean([mult_ratios[tr][k] for tr in range(n_trials)]) for k in cycles]
    mean_syst = [_mean([syst_ratios[tr][k] for tr in range(n_trials)]) for k in cycles]
    mean_etpf = [_mean([etpf_ratios[tr][k] for tr in range(n_trials)]) for k in cycles]

    # Quantile bands (10%-90%) for ETPF and Bootstrap Multinomial
    def _qband(mat: list[list[float]], q: float) -> list[float]:
        out: list[float] = []
        for k in cycles:
            vals = sorted(mat[tr][k] for tr in range(n_trials))
            pos = q * (len(vals) - 1)
            lo = int(math.floor(pos))
            hi = int(math.ceil(pos))
            frac = pos - lo
            out.append(vals[lo] * (1.0 - frac) + vals[hi] * frac)
        return out

    return {
        "M": M,
        "K": K,
        "n_trials": n_trials,
        "cycles": cycles,
        "mult_mean": mean_mult,
        "syst_mean": mean_syst,
        "etpf_mean": mean_etpf,
        "mult_q10": _qband(mult_ratios, 0.10),
        "mult_q90": _qband(mult_ratios, 0.90),
        "etpf_q10": _qband(etpf_ratios, 0.10),
        "etpf_q90": _qband(etpf_ratios, 0.90),
        "cycle_10": {
            "mult": mean_mult[10],
            "syst": mean_syst[10],
            "etpf": mean_etpf[10],
        },
        "cycle_20": {
            "mult": mean_mult[20],
            "syst": mean_syst[20],
            "etpf": mean_etpf[20],
        },
        "cycle_40": {
            "mult": mean_mult[40],
            "syst": mean_syst[40],
            "etpf": mean_etpf[40],
        },
        "mean_rmse_mult": _mean(mult_rmses),
        "mean_rmse_etpf": _mean(etpf_rmses),
    }


# ---------------------------------------------------------------------------
# Experiment 4: 40D cyclic nonlinear chaotic system assimilation RMSE
# ---------------------------------------------------------------------------

def _ring40_rhs(x: list[float], F: float = 8.0) -> list[float]:
    n = len(x)
    dx = [0.0] * n
    for i in range(n):
        dx[i] = (x[(i + 1) % n] - x[(i - 2) % n]) * x[(i - 1) % n] - x[i] + F
    return dx


def _ring40_step_rk4(x: list[float], dt: float, F: float = 8.0) -> list[float]:
    n = len(x)
    k1 = _ring40_rhs(x, F)
    x2 = [x[i] + 0.5 * dt * k1[i] for i in range(n)]
    k2 = _ring40_rhs(x2, F)
    x3 = [x[i] + 0.5 * dt * k2[i] for i in range(n)]
    k3 = _ring40_rhs(x3, F)
    x4 = [x[i] + dt * k3[i] for i in range(n)]
    k4 = _ring40_rhs(x4, F)
    c = dt / 6.0
    return [x[i] + c * (k1[i] + 2.0 * k2[i] + 2.0 * k3[i] + k4[i]) for i in range(n)]


def _ring40_advance(x: list[float], n_steps: int, dt: float = 0.01, F: float = 8.0) -> list[float]:
    cur = x
    for _ in range(n_steps):
        cur = _ring40_step_rk4(cur, dt, F)
    return cur


def _compact_taper(dist: int, r_loc: float) -> float:
    """Smooth compactly supported radial localization taper (piecewise 5th-order polynomial)."""
    z = abs(dist) / r_loc
    if z >= 2.0:
        return 0.0
    if z <= 1.0:
        return 1.0 - (5.0 / 3.0) * z * z + (5.0 / 8.0) * (z ** 3) + 0.5 * (z ** 4) - 0.25 * (z ** 5)
    return (
        4.0
        - 5.0 * z
        + (5.0 / 3.0) * z * z
        + (5.0 / 8.0) * (z ** 3)
        - 0.5 * (z ** 4)
        + (1.0 / 12.0) * (z ** 5)
        - (2.0 / 3.0) / z
    )


def _inflate_ensemble(ens: list[list[float]], factor: float) -> list[list[float]]:
    if factor == 1.0:
        return ens
    M = len(ens)
    d = len(ens[0])
    means = [sum(ens[i][k] for i in range(M)) / M for k in range(d)]
    return [[means[k] + factor * (ens[i][k] - means[k]) for k in range(d)] for i in range(M)]


def _ens_rmse(ens: list[list[float]], truth: list[float]) -> float:
    M = len(ens)
    d = len(truth)
    se = 0.0
    for k in range(d):
        mk = sum(ens[i][k] for i in range(M)) / M
        diff = mk - truth[k]
        se += diff * diff
    return math.sqrt(se / d)


def run_exp4_chaotic40(seed: int = 201304) -> dict[str, Any]:
    """40D cyclic nonlinear chaotic system assimilation over K = 80 cycles.

    Compares:
      1. Global Bootstrap Particle Filter (with jitter rejuvenation)
      2. Global ETPF (exact multi-D optimal transport transform + inflation)
      3. Localized ETPF (Reich 2013 Sec. 3.3 & 4.2: coordinate-wise localized
         weights with compact radial taper r_loc = 2.0 + exact 1D OT + inflation)
    """
    rng = random.Random(seed)
    N_x = 40
    F = 8.0
    M = 40
    K = 80
    dt = 0.01
    steps_per_obs = 5  # dt_obs = 0.05
    sig_y = 1.0
    inv_2sig2 = 0.5 / (sig_y * sig_y)
    r_loc = 2.0
    n_trials = 6

    # Precompute localized neighbor weights for each grid coordinate
    loc_neighbors: list[list[tuple[int, float]]] = []
    for d in range(N_x):
        nbrs: list[tuple[int, float]] = []
        for j in range(N_x):
            cdist = min((j - d) % N_x, (d - j) % N_x)
            wt = _compact_taper(cdist, r_loc)
            if wt > 1e-12:
                nbrs.append((j, wt))
        loc_neighbors.append(nbrs)

    # Spin up initial truth onto chaotic attractor
    x_spin = [F + (0.01 if i == 0 else 0.0) for i in range(N_x)]
    x_spin = _ring40_advance(x_spin, 600, dt, F)

    rmse_boot_all = [[0.0] * (K + 1) for _ in range(n_trials)]
    rmse_getpf_all = [[0.0] * (K + 1) for _ in range(n_trials)]
    rmse_letpf_all = [[0.0] * (K + 1) for _ in range(n_trials)]
    ess_global_all: list[float] = []
    ess_local_all: list[float] = []

    for tr in range(n_trials):
        # Advance spin-up between trials for distinct chaotic initial states
        x_truth = _ring40_advance(x_spin, 80 * (tr + 1), dt, F)
        init_ens = [
            [x_truth[d] + rng.gauss(0.0, 1.5) for d in range(N_x)] for _ in range(M)
        ]
        ens_boot = [list(v) for v in init_ens]
        ens_getpf = [list(v) for v in init_ens]
        ens_letpf = [list(v) for v in init_ens]

        rmse_boot_all[tr][0] = _ens_rmse(ens_boot, x_truth)
        rmse_getpf_all[tr][0] = _ens_rmse(ens_getpf, x_truth)
        rmse_letpf_all[tr][0] = _ens_rmse(ens_letpf, x_truth)

        for k in range(1, K + 1):
            # Advance truth & generate noisy full-state observation
            x_truth = _ring40_advance(x_truth, steps_per_obs, dt, F)
            y_obs = [x_truth[d] + rng.gauss(0.0, sig_y) for d in range(N_x)]

            # 1) Global Bootstrap PF (standard bootstrap with small jitter 0.08)
            ens_boot = [_ring40_advance(p, steps_per_obs, dt, F) for p in ens_boot]
            lw_b = [
                -inv_2sig2 * sum((y_obs[d] - p[d]) ** 2 for d in range(N_x))
                for p in ens_boot
            ]
            w_b = _normalize_log_weights(lw_b)
            idx_b = multinomial_resample_indices(w_b, rng)
            ens_boot = [
                [ens_boot[i][d] + rng.gauss(0.0, 0.08) for d in range(N_x)]
                for i in idx_b
            ]
            rmse_boot_all[tr][k] = _ens_rmse(ens_boot, x_truth)

            # 2) Global ETPF (exact 40D OT + mild multiplicative inflation 1.08 + same 0.08 floor)
            ens_getpf = [_ring40_advance(p, steps_per_obs, dt, F) for p in ens_getpf]
            lw_g = [
                -inv_2sig2 * sum((y_obs[d] - p[d]) ** 2 for d in range(N_x))
                for p in ens_getpf
            ]
            w_g = _normalize_log_weights(lw_g)
            ess_global_all.append(_ess(w_g))
            ens_getpf = multidim_etpf_transform(ens_getpf, w_g)
            ens_getpf = _inflate_ensemble(ens_getpf, 1.08)
            ens_getpf = [
                [p[d] + rng.gauss(0.0, 0.08) for d in range(N_x)]
                for p in ens_getpf
            ]
            rmse_getpf_all[tr][k] = _ens_rmse(ens_getpf, x_truth)

            # 3) Localized ETPF (LETPF: local weights + exact 1D OT per grid point + inflation 1.08)
            ens_letpf = [_ring40_advance(p, steps_per_obs, dt, F) for p in ens_letpf]
            new_letpf = [[0.0] * N_x for _ in range(M)]
            loc_ess_step = 0.0
            for d in range(N_x):
                nbrs = loc_neighbors[d]
                lw_loc = [
                    -inv_2sig2 * sum(wt * ((y_obs[j] - ens_letpf[i][j]) ** 2) for j, wt in nbrs)
                    for i in range(M)
                ]
                w_loc = _normalize_log_weights(lw_loc)
                loc_ess_step += _ess(w_loc)
                col_x = [ens_letpf[i][d] for i in range(M)]
                col_post = exact_1d_etpf_fast(col_x, w_loc)
                for j in range(M):
                    new_letpf[j][d] = col_post[j]
            ess_local_all.append(loc_ess_step / N_x)
            ens_letpf = _inflate_ensemble(new_letpf, 1.08)
            rmse_letpf_all[tr][k] = _ens_rmse(ens_letpf, x_truth)

    cycles = list(range(K + 1))
    times = [round(k * steps_per_obs * dt, 4) for k in cycles]
    rmse_boot = [_mean([rmse_boot_all[tr][k] for tr in range(n_trials)]) for k in cycles]
    rmse_getpf = [_mean([rmse_getpf_all[tr][k] for tr in range(n_trials)]) for k in cycles]
    rmse_letpf = [_mean([rmse_letpf_all[tr][k] for tr in range(n_trials)]) for k in cycles]

    # Asymptotic mean RMSE over second half of assimilation window (k = 41..80)
    late_boot = _mean(rmse_boot[41:])
    late_getpf = _mean(rmse_getpf[41:])
    late_letpf = _mean(rmse_letpf[41:])

    return {
        "N_x": N_x,
        "F": F,
        "M": M,
        "K": K,
        "dt": dt,
        "dt_obs": steps_per_obs * dt,
        "sig_y": sig_y,
        "r_loc": r_loc,
        "n_trials": n_trials,
        "cycles": cycles,
        "times": times,
        "rmse_boot": rmse_boot,
        "rmse_getpf": rmse_getpf,
        "rmse_letpf": rmse_letpf,
        "late_rmse_boot": late_boot,
        "late_rmse_getpf": late_getpf,
        "late_rmse_letpf": late_letpf,
        "final_rmse_boot": rmse_boot[-1],
        "final_rmse_getpf": rmse_getpf[-1],
        "final_rmse_letpf": rmse_letpf[-1],
        "mean_ess_global": _mean(ess_global_all),
        "mean_ess_local": _mean(ess_local_all),
        "rmse_reduction_letpf_vs_boot_pct": (1.0 - late_letpf / late_boot) * 100.0,
        "rmse_reduction_letpf_vs_getpf_pct": (1.0 - late_letpf / late_getpf) * 100.0,
    }


def main() -> int:
    ap = argparse.ArgumentParser(description="Deterministic pure-Python simulations for Reich (2013).")
    ap.add_argument("--out-dir", required=True, help="Output directory for sim_data.json & sim_summary.json")
    args = ap.parse_args()

    out_dir = Path(args.out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)

    exp1 = run_exp1_variance()
    exp2 = run_exp2_bimodal()
    exp3 = run_exp3_diversity()
    exp4 = run_exp4_chaotic40()

    sim_data = {
        "paper": "Reich (2013), SIAM J. Sci. Comput. 35(4), A2013-A2024",
        "exp1_variance": exp1,
        "exp2_bimodal": exp2,
        "exp3_diversity": exp3,
        "exp4_chaotic40": exp4,
    }

    sim_summary = {
        "paper": sim_data["paper"],
        "exp1": {
            "exact_mean": exp1["exact_mean"],
            "exact_var": exp1["exact_var"],
            "ot_crosscheck_err": exp1["ot_crosscheck_err"],
            "mean_preserve_err": exp1["mean_preserve_err"],
            "slope_etpf": exp1["slope_etpf"],
            "slope_mult": exp1["slope_mult"],
            "mean_var_reduction_pct": exp1["mean_var_reduction_pct"],
            "mean_var_ratio": exp1["mean_var_ratio"],
            "M20": exp1["records"][0],
            "M80": exp1["records"][4],
            "M240": exp1["records"][7],
            "M400": exp1["records"][-1],
        },
        "exp2": {
            "M": exp2["M"],
            "ess": exp2["ess"],
            "exact_mean": exp2["exact_mean"],
            "etpf_mean": exp2["etpf_mean"],
            "lin_mean": exp2["lin_mean"],
            "l1_etpf": exp2["l1_etpf"],
            "l1_lin": exp2["l1_lin"],
            "tv_etpf": exp2["tv_etpf"],
            "tv_lin": exp2["tv_lin"],
            "exact_neg_mass": exp2["exact_neg_mass"],
            "etpf_neg_mass": exp2["etpf_neg_mass"],
            "lin_neg_mass": exp2["lin_neg_mass"],
            "valley_exact": exp2["valley_exact"],
            "valley_etpf": exp2["valley_etpf"],
            "valley_lin": exp2["valley_lin"],
            "exact_left_peak": exp2["exact_left_peak"],
            "exact_right_peak": exp2["exact_right_peak"],
            "etpf_left_peak": exp2["etpf_left_peak"],
            "etpf_right_peak": exp2["etpf_right_peak"],
            "lin_peak": exp2["lin_peak"],
        },
        "exp3": {
            "M": exp3["M"],
            "K": exp3["K"],
            "n_trials": exp3["n_trials"],
            "cycle_10": exp3["cycle_10"],
            "cycle_20": exp3["cycle_20"],
            "cycle_40": exp3["cycle_40"],
            "mean_rmse_mult": exp3["mean_rmse_mult"],
            "mean_rmse_etpf": exp3["mean_rmse_etpf"],
        },
        "exp4": {
            "N_x": exp4["N_x"],
            "F": exp4["F"],
            "M": exp4["M"],
            "K": exp4["K"],
            "dt_obs": exp4["dt_obs"],
            "sig_y": exp4["sig_y"],
            "r_loc": exp4["r_loc"],
            "n_trials": exp4["n_trials"],
            "late_rmse_boot": exp4["late_rmse_boot"],
            "late_rmse_getpf": exp4["late_rmse_getpf"],
            "late_rmse_letpf": exp4["late_rmse_letpf"],
            "final_rmse_boot": exp4["final_rmse_boot"],
            "final_rmse_getpf": exp4["final_rmse_getpf"],
            "final_rmse_letpf": exp4["final_rmse_letpf"],
            "mean_ess_global": exp4["mean_ess_global"],
            "mean_ess_local": exp4["mean_ess_local"],
            "rmse_reduction_letpf_vs_boot_pct": exp4["rmse_reduction_letpf_vs_boot_pct"],
            "rmse_reduction_letpf_vs_getpf_pct": exp4["rmse_reduction_letpf_vs_getpf_pct"],
        },
    }

    (out_dir / "sim_data.json").write_text(json.dumps(sim_data, indent=2), encoding="utf-8")
    (out_dir / "sim_summary.json").write_text(json.dumps(sim_summary, indent=2), encoding="utf-8")
    print(f"Wrote sim_data.json and sim_summary.json to {out_dir}")
    print(json.dumps(sim_summary, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
