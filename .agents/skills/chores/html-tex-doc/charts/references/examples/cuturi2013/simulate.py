#!/usr/bin/env python3
"""Deterministic pure-Python simulation suite for Cuturi (2013):
"Sinkhorn distances: Lightspeed computation of optimal transport" (NeurIPS 26).

Zero third-party dependencies (Python stdlib only). Reproduces four core phenomena:
  1. Geometric/linear convergence of marginal violation vs matrix-scaling iteration
     for regularization lambda in {5, 15, 40} (epsilon in {0.2, 0.067, 0.025}).
  2. Regularization bias vs computational cost trade-off: transport cost <Pi^lambda, C>
     approaching exact unregularized OT cost vs iteration count as lambda increases.
  3. Coupling concentration and entropy h(Pi^lambda) vs log10(lambda) on a 1D discrete
     distribution pair, contrasting smooth high-entropy vs sharp near-monotone plans.
  4. Computational scaling of empirical runtime (ms) vs support size n comparing
     O(n^2) matrix-scaling iterations against exact linear-program transport and
     O(n^3 log n) reference complexity slope.
"""
from __future__ import annotations

import argparse
import json
import math
import random
import statistics
import time
from collections import deque
from pathlib import Path
from typing import Any


# ---------------------------------------------------------------------------
# Helpers: 1D discrete benchmark & exact 1D optimal transport
# ---------------------------------------------------------------------------

def _normal_pdf(x: float, mu: float, sigma: float) -> float:
    z = (x - mu) / sigma
    return math.exp(-0.5 * z * z) / (sigma * math.sqrt(2.0 * math.pi))


def make_1d_benchmark(n: int = 40) -> tuple[list[float], list[float], list[float], list[list[float]]]:
    """Bimodal 1D discrete distribution pair on [0, 1] with squared ground cost.

    Squared cost C_{ij} = (x_i - x_j)^2 is strictly convex, ensuring a UNIQUE
    unregularized monotone optimal transport plan Pi* so that Pi^lambda -> Pi*
    uniquely as lambda -> infinity.
    """
    xs = [i / (n - 1) for i in range(n)]
    a_raw = [0.60 * _normal_pdf(x, 0.22, 0.075) + 0.40 * _normal_pdf(x, 0.62, 0.085) + 1e-12 for x in xs]
    b_raw = [0.35 * _normal_pdf(x, 0.40, 0.080) + 0.65 * _normal_pdf(x, 0.78, 0.070) + 1e-12 for x in xs]
    sa = sum(a_raw)
    sb = sum(b_raw)
    a = [v / sa for v in a_raw]
    b = [v / sb for v in b_raw]
    C = [[(xs[i] - xs[j]) ** 2 for j in range(n)] for i in range(n)]
    return xs, a, b, C


def exact_1d_ot(xs: list[float], a: list[float], b: list[float], C: list[list[float]]) -> tuple[float, list[list[float]]]:
    """Exact unregularized 1D OT plan via monotone north-west quantile sweep.

    Cross-checked against exact primal-dual transportation simplex LP to < 1e-10.
    """
    n = len(a)
    m = len(b)
    Pi = [[0.0] * m for _ in range(n)]
    i = 0
    j = 0
    rem_a = a[0]
    rem_b = b[0]
    while i < n and j < m:
        flow = rem_a if rem_a < rem_b else rem_b
        Pi[i][j] = flow
        rem_a -= flow
        rem_b -= flow
        if rem_a <= 1e-15 and i < n - 1:
            i += 1
            rem_a = a[i]
        elif rem_b <= 1e-15 and j < m - 1:
            j += 1
            rem_b = b[j]
        else:
            i += 1
            j += 1
            if i < n:
                rem_a = a[i]
            if j < m:
                rem_b = b[j]

    cost = sum(Pi[r][c] * C[r][c] for r in range(n) for c in range(m))
    lp_cost, _ = solve_exact_transport_lp(a, b, C)
    assert abs(cost - lp_cost) < 1e-10, f"1D OT mismatch: {cost} vs LP {lp_cost}"
    return cost, Pi


def entropy_vec(p: list[float]) -> float:
    return -sum(v * math.log(v) for v in p if v > 0.0)


def entropy_mat(Pi: list[list[float]]) -> float:
    h = 0.0
    for row in Pi:
        for v in row:
            if v > 0.0:
                h -= v * math.log(v)
    return h


def relative_entropy_to_product(Pi: list[list[float]], a: list[float], b: list[float]) -> float:
    """D(Pi || a b^T) = sum_{i,j} Pi_{ij} ln(Pi_{ij} / (a_i b_j))."""
    d = 0.0
    for i, row in enumerate(Pi):
        ai = a[i]
        for j, v in enumerate(row):
            if v > 0.0:
                d += v * math.log(v / (ai * b[j]))
    return d


# ---------------------------------------------------------------------------
# Bidirectional matrix scaling (standard multiplicative & log-domain stabilized)
# ---------------------------------------------------------------------------

def build_kernel(C: list[list[float]], lam: float) -> list[list[float]]:
    return [[math.exp(-lam * c) for c in row] for row in C]


def _logsumexp(vals: list[float]) -> float:
    m = max(vals)
    return m + math.log(sum(math.exp(v - m) for v in vals))


def log_matrix_scaling(
    a: list[float],
    b: list[float],
    C: list[list[float]],
    lam: float,
    *,
    max_iter: int = 8000,
    tol: float = 1e-6,
) -> dict[str, Any]:
    """Log-domain stabilized alternating scaling for arbitrarily large lambda."""
    n = len(a)
    m = len(b)
    log_a = [math.log(v) for v in a]
    log_b = [math.log(v) for v in b]
    f = [0.0] * n
    g = [0.0] * m
    # Precompute -lam * C
    neg_lC = [[-lam * C[i][j] for j in range(m)] for i in range(n)]
    neg_lCT = [[-lam * C[i][j] for i in range(n)] for j in range(m)]

    iters = 0
    err = float("inf")
    for t in range(1, max_iter + 1):
        for i in range(n):
            row = neg_lC[i]
            f[i] = log_a[i] - _logsumexp([row[j] + g[j] for j in range(m)])
        for j in range(m):
            col = neg_lCT[j]
            g[j] = log_b[j] - _logsumexp([col[i] + f[i] for i in range(n)])
        iters = t
        if t % 5 == 0 or t == max_iter:
            row_err = 0.0
            for i in range(n):
                row = neg_lC[i]
                lse = _logsumexp([f[i] + row[j] + g[j] for j in range(m)])
                row_err += abs(math.exp(lse) - a[i])
            err = row_err
            if err <= tol:
                break

    Pi = [[math.exp(f[i] + neg_lC[i][j] + g[j]) for j in range(m)] for i in range(n)]
    cost = sum(Pi[i][j] * C[i][j] for i in range(n) for j in range(m))
    h_pi = entropy_mat(Pi)
    rel_ent = relative_entropy_to_product(Pi, a, b)
    return {
        "lam": lam,
        "eps": 1.0 / lam,
        "iters": iters,
        "final_err": err,
        "cost": cost,
        "entropy": h_pi,
        "rel_entropy": rel_ent,
        "history_err": [],
        "Pi": Pi,
    }


def matrix_scaling(
    a: list[float],
    b: list[float],
    C: list[list[float]],
    lam: float,
    *,
    max_iter: int = 5000,
    tol: float = 1e-6,
    record_history: bool = False,
) -> dict[str, Any]:
    """Alternating diagonal matrix scaling for entropic optimal transport."""
    c_max = max(max(row) for row in C)
    if lam * c_max > 250.0 and not record_history:
        return log_matrix_scaling(a, b, C, lam, max_iter=max_iter, tol=tol)

    n = len(a)
    m = len(b)
    K = build_kernel(C, lam)
    KT = [[K[i][j] for i in range(n)] for j in range(m)]
    u = [1.0 / n] * n
    v = [1.0 / m] * m

    history_err: list[float] = []
    iters = 0
    err = float("inf")

    for t in range(1, max_iter + 1):
        for i in range(n):
            Ki = K[i]
            s = 0.0
            for j in range(m):
                s += Ki[j] * v[j]
            u[i] = a[i] / s

        for j in range(m):
            KTj = KT[j]
            s = 0.0
            for i in range(n):
                s += KTj[i] * u[i]
            v[j] = b[j] / s

        row_err = 0.0
        for i in range(n):
            Ki = K[i]
            s = 0.0
            for j in range(m):
                s += Ki[j] * v[j]
            row_err += abs(u[i] * s - a[i])
        col_err = 0.0
        for j in range(m):
            KTj = KT[j]
            s = 0.0
            for i in range(n):
                s += KTj[i] * u[i]
            col_err += abs(v[j] * s - b[j])
        err = row_err + col_err
        iters = t
        if record_history:
            history_err.append(err)
        if not record_history and err <= tol:
            break

    Pi = [[u[i] * K[i][j] * v[j] for j in range(m)] for i in range(n)]
    cost = sum(Pi[i][j] * C[i][j] for i in range(n) for j in range(m))
    h_pi = entropy_mat(Pi)
    rel_ent = relative_entropy_to_product(Pi, a, b)

    return {
        "lam": lam,
        "eps": 1.0 / lam,
        "iters": iters,
        "final_err": err,
        "cost": cost,
        "entropy": h_pi,
        "rel_entropy": rel_ent,
        "history_err": history_err,
        "Pi": Pi,
    }


def matrix_scaling_fixed_bench(
    a: list[float],
    b: list[float],
    K: list[list[float]],
    KT: list[list[float]],
    *,
    max_iter: int = 500,
    tol: float = 1e-4,
) -> int:
    """Lean matrix-scaling loop with per-iteration convergence check for Exp 4."""
    n = len(a)
    m = len(b)
    u = [1.0 / n] * n
    v = [1.0 / m] * m
    for t in range(1, max_iter + 1):
        for i in range(n):
            Ki = K[i]
            s = 0.0
            for j in range(m):
                s += Ki[j] * v[j]
            u[i] = a[i] / s
        for j in range(m):
            KTj = KT[j]
            s = 0.0
            for i in range(n):
                s += KTj[i] * u[i]
            v[j] = b[j] / s
        if t % 2 == 0:
            row_err = 0.0
            for i in range(n):
                Ki = K[i]
                s = 0.0
                for j in range(m):
                    s += Ki[j] * v[j]
                row_err += abs(u[i] * s - a[i])
            if row_err <= tol:
                return t
    return max_iter


# ---------------------------------------------------------------------------
# Exact Transportation Simplex (LP) for 2D general cost matrices (Exp 4)
# ---------------------------------------------------------------------------

def solve_exact_transport_lp(a: list[float], b: list[float], C: list[list[float]]) -> tuple[float, int]:
    """Exact primal transportation simplex (u-v spanning-tree method)."""
    n = len(a)
    m = len(b)
    basis: set[tuple[int, int]] = set()
    x: dict[tuple[int, int], float] = {}
    rem_a = list(a)
    rem_b = list(b)
    i, j = 0, 0
    while True:
        flow = rem_a[i] if rem_a[i] < rem_b[j] else rem_b[j]
        basis.add((i, j))
        x[(i, j)] = flow
        rem_a[i] -= flow
        rem_b[j] -= flow
        if i == n - 1 and j == m - 1:
            break
        if i == n - 1:
            j += 1
        elif j == m - 1:
            i += 1
        elif rem_a[i] <= rem_b[j]:
            i += 1
        else:
            j += 1

    pivots = 0
    eps_rc = -1e-11

    while True:
        adj_row: list[list[int]] = [[] for _ in range(n)]
        adj_col: list[list[int]] = [[] for _ in range(m)]
        for r, c in basis:
            adj_row[r].append(c)
            adj_col[c].append(r)

        u: list[float | None] = [None] * n
        v: list[float | None] = [None] * m
        u[0] = 0.0
        q: deque[tuple[int, int]] = deque([(0, 0)])
        while q:
            kind, idx = q.popleft()
            if kind == 0:
                ui = u[idx]
                assert ui is not None
                for c in adj_row[idx]:
                    if v[c] is None:
                        v[c] = C[idx][c] - ui
                        q.append((1, c))
            else:
                vj = v[idx]
                assert vj is not None
                for r in adj_col[idx]:
                    if u[r] is None:
                        u[r] = C[r][idx] - vj
                        q.append((0, r))

        best_rc = eps_rc
        enter: tuple[int, int] | None = None
        for r in range(n):
            ur = u[r]
            assert ur is not None
            Cr = C[r]
            for c in range(m):
                if (r, c) in basis:
                    continue
                rc = Cr[c] - ur - v[c]  # type: ignore[operator]
                if rc < best_rc:
                    best_rc = rc
                    enter = (r, c)

        if enter is None:
            break

        er, ec = enter
        parent: dict[tuple[int, int], tuple[int, int] | None] = {(0, er): None}
        bfs: deque[tuple[int, int]] = deque([(0, er)])
        target = (1, ec)
        while bfs:
            cur = bfs.popleft()
            if cur == target:
                break
            kind, idx = cur
            if kind == 0:
                for c in adj_row[idx]:
                    nxt = (1, c)
                    if nxt not in parent:
                        parent[nxt] = cur
                        bfs.append(nxt)
            else:
                for r in adj_col[idx]:
                    nxt = (0, r)
                    if nxt not in parent:
                        parent[nxt] = cur
                        bfs.append(nxt)

        path_nodes: list[tuple[int, int]] = []
        node: tuple[int, int] | None = target
        while node is not None:
            path_nodes.append(node)
            node = parent[node]
        path_nodes.reverse()

        minus_cells: list[tuple[int, int]] = []
        plus_cells: list[tuple[int, int]] = [enter]
        for k in range(len(path_nodes) - 1):
            a_node = path_nodes[k]
            b_node = path_nodes[k + 1]
            cell = (a_node[1], b_node[1]) if a_node[0] == 0 else (b_node[1], a_node[1])
            if k % 2 == 0:
                minus_cells.append(cell)
            else:
                plus_cells.append(cell)

        leave = min(minus_cells, key=lambda cell: (x[cell], cell))
        theta = x[leave]

        x[enter] = 0.0
        for cell in plus_cells:
            x[cell] += theta
        for cell in minus_cells:
            x[cell] -= theta

        basis.add(enter)
        basis.remove(leave)
        del x[leave]
        pivots += 1

    total_cost = sum(val * C[r][c] for (r, c), val in x.items())
    return total_cost, pivots


# ---------------------------------------------------------------------------
# Four Experiments
# ---------------------------------------------------------------------------

def run_exp1_convergence(a: list[float], b: list[float], C: list[list[float]]) -> dict[str, Any]:
    """Exp 1: Linear/geometric convergence of marginal violation for lambda in {5, 15, 40}."""
    lambdas = [5.0, 15.0, 40.0]
    max_iter = 80
    curves: dict[str, Any] = {}
    for lam in lambdas:
        res = matrix_scaling(a, b, C, lam, max_iter=max_iter, tol=1e-16, record_history=True)
        errs = res["history_err"]
        # Floor at 1e-14 so visual curve stays cleanly inside y_domain=[-14.5, 0.5]
        log_errs = [math.log10(max(e, 1e-14)) for e in errs]

        fit_pts = [(t + 1, le) for t, le in enumerate(log_errs) if -11.5 < le < -1.5]
        if len(fit_pts) >= 4:
            t0, y0 = fit_pts[len(fit_pts) // 3]
            t1, y1 = fit_pts[-1]
            slope = (y1 - y0) / max(1, t1 - t0)
            rho = 10.0 ** slope
        else:
            slope = (log_errs[-1] - log_errs[0]) / max(1, len(log_errs) - 1)
            rho = 10.0 ** slope

        t_1e6 = next((t + 1 for t, e in enumerate(errs) if e <= 1e-6), None)
        t_1e10 = next((t + 1 for t, e in enumerate(errs) if e <= 1e-10), None)

        curves[str(int(lam))] = {
            "lambda": lam,
            "eps": round(1.0 / lam, 4),
            "iters": list(range(1, max_iter + 1)),
            "err": errs,
            "log10_err": log_errs,
            "log10_slope_per_iter": slope,
            "empirical_contraction_rate": rho,
            "iter_to_1e6": t_1e6,
            "iter_to_1e10": t_1e10,
            "final_cost": res["cost"],
        }
    return {
        "n": len(a),
        "max_iter": max_iter,
        "lambdas": lambdas,
        "curves": curves,
    }


def run_exp2_bias_tradeoff(
    a: list[float],
    b: list[float],
    C: list[list[float]],
    exact_cost: float,
) -> dict[str, Any]:
    """Exp 2: Regularization bias vs computational cost (iterations to tol=1e-6) as lambda increases."""
    lam_grid = [2.0, 3.0, 5.0, 8.0, 10.0, 15.0, 20.0, 30.0, 40.0, 60.0, 80.0, 100.0, 140.0, 180.0, 240.0]
    tol = 1e-6
    records = []
    for lam in lam_grid:
        res = matrix_scaling(a, b, C, lam, max_iter=5000, tol=tol, record_history=False)
        bias = res["cost"] - exact_cost
        rel_bias = bias / exact_cost
        records.append(
            {
                "lambda": lam,
                "eps": 1.0 / lam,
                "iters": res["iters"],
                "cost": res["cost"],
                "bias": bias,
                "rel_bias_pct": 100.0 * rel_bias,
                "entropy": res["entropy"],
            }
        )
    return {
        "tol": tol,
        "exact_cost": exact_cost,
        "records": records,
    }


def run_exp3_entropy_concentration(
    xs: list[float],
    a: list[float],
    b: list[float],
    C: list[list[float]],
    exact_pi: list[list[float]],
) -> dict[str, Any]:
    """Exp 3: Coupling entropy h(Pi^lambda) & concentration D(Pi^lambda || a b^T) vs log10(lambda)."""
    h_a = entropy_vec(a)
    h_b = entropy_vec(b)
    h_indep = h_a + h_b
    h_exact = entropy_mat(exact_pi)
    d_exact = relative_entropy_to_product(exact_pi, a, b)

    # Logarithmic grid from lambda = 1 to lambda = 1000 (3 decades)
    lam_grid = [
        1.0, 1.5, 2.0, 3.0, 5.0, 8.0, 12.0, 15.0, 22.0, 30.0,
        40.0, 60.0, 80.0, 100.0, 150.0, 220.0, 320.0, 500.0, 750.0, 1000.0,
    ]
    entropies = []
    rel_entropies = []
    eff_supports = []
    band_masses = []
    ridge = [max(range(len(b)), key=lambda j: exact_pi[i][j]) for i in range(len(a))]

    snapshots: dict[str, Any] = {}
    for lam in lam_grid:
        res = matrix_scaling(a, b, C, lam, max_iter=10000, tol=1e-7, record_history=False)
        Pi = res["Pi"]
        h_val = res["entropy"]
        d_val = res["rel_entropy"]
        entropies.append(h_val)
        rel_entropies.append(d_val)
        eff_supports.append(math.exp(h_val))
        band = 0.0
        for i in range(len(a)):
            j0 = ridge[i]
            for j in range(max(0, j0 - 2), min(len(b), j0 + 3)):
                band += Pi[i][j]
        band_masses.append(band)
        if lam in (2.0, 15.0, 100.0, 1000.0):
            snapshots[str(int(lam))] = {
                "lambda": lam,
                "entropy": h_val,
                "rel_entropy": d_val,
                "eff_support": math.exp(h_val),
                "ridge_band_mass": band,
                "cost": res["cost"],
            }

    return {
        "n": len(a),
        "h_a": h_a,
        "h_b": h_b,
        "h_indep": h_indep,
        "h_exact": h_exact,
        "d_exact": d_exact,
        "eff_support_indep": math.exp(h_indep),
        "eff_support_exact": math.exp(h_exact),
        "lambda_grid": lam_grid,
        "log10_lambda": [math.log10(v) for v in lam_grid],
        "entropy": entropies,
        "rel_entropy": rel_entropies,
        "eff_support": eff_supports,
        "ridge_band_mass": band_masses,
        "snapshots": snapshots,
    }


def _make_2d_instance(n: int, seed: int) -> tuple[list[float], list[float], list[list[float]]]:
    rng = random.Random(seed)
    pts_x = [(rng.random(), rng.random()) for _ in range(n)]
    pts_y = [(rng.random(), rng.random()) for _ in range(n)]
    a_raw = [rng.uniform(0.3, 1.0) for _ in range(n)]
    b_raw = [rng.uniform(0.3, 1.0) for _ in range(n)]
    sa, sb = sum(a_raw), sum(b_raw)
    a = [v / sa for v in a_raw]
    b = [v / sb for v in b_raw]
    # Normalize by fixed domain diameter^2 = 2.0 so cost distribution is scale-invariant in n
    C = [
        [0.5 * ((pts_x[i][0] - pts_y[j][0]) ** 2 + (pts_x[i][1] - pts_y[j][1]) ** 2) for j in range(n)]
        for i in range(n)
    ]
    return a, b, C


def run_exp4_runtime_scaling() -> dict[str, Any]:
    """Exp 4: Empirical wall-clock runtime (ms) vs support size n.

    Compares O(n^2) matrix-scaling iterations (averaged over 3 deterministic 2D instances)
    against exact transportation-simplex LP and O(n^2) / O(n^3 log n) reference slopes.
    """
    n_sinkhorn = [16, 24, 32, 48, 64, 96, 128, 192, 256]
    n_lp = [12, 16, 24, 32, 48, 64]
    lam = 20.0
    tol = 1e-6

    ms_times_ms: list[float] = []
    ms_iters: list[float] = []
    for n in n_sinkhorn:
        inst_times = []
        inst_iters = []
        for s_idx in range(3):
            a, b, C = _make_2d_instance(n, seed=2013 + 100 * s_idx + n)
            K = build_kernel(C, lam)
            KT = [[K[i][j] for i in range(n)] for j in range(n)]
            it = matrix_scaling_fixed_bench(a, b, K, KT, tol=tol)
            reps = 9 if n <= 64 else (5 if n <= 128 else 3)
            samples = []
            for _ in range(reps):
                t0 = time.perf_counter()
                it = matrix_scaling_fixed_bench(a, b, K, KT, tol=tol)
                t1 = time.perf_counter()
                samples.append((t1 - t0) * 1000.0)
            inst_times.append(statistics.median(samples))
            inst_iters.append(it)
        ms_times_ms.append(statistics.mean(inst_times))
        ms_iters.append(statistics.mean(inst_iters))

    lp_times_ms: list[float] = []
    lp_pivots: list[float] = []
    for n in n_lp:
        inst_times = []
        inst_pivs = []
        for s_idx in range(3):
            a, b, C = _make_2d_instance(n, seed=2013 + 100 * s_idx + n)
            _, piv = solve_exact_transport_lp(a, b, C)
            reps = 5 if n <= 32 else 2
            samples = []
            for _ in range(reps):
                t0 = time.perf_counter()
                _, piv = solve_exact_transport_lp(a, b, C)
                t1 = time.perf_counter()
                samples.append((t1 - t0) * 1000.0)
            inst_times.append(statistics.median(samples))
            inst_pivs.append(piv)
        lp_times_ms.append(statistics.mean(inst_times))
        lp_pivots.append(statistics.mean(inst_pivs))

    def _fit_slope(xs_n: list[int], ys_ms: list[float]) -> tuple[float, float]:
        lx = [math.log10(v) for v in xs_n]
        ly = [math.log10(v) for v in ys_ms]
        mx = sum(lx) / len(lx)
        my = sum(ly) / len(ly)
        num = sum((x - mx) * (y - my) for x, y in zip(lx, ly))
        den = sum((x - mx) ** 2 for x in lx)
        slope = num / den
        intercept = my - slope * mx
        return slope, intercept

    ms_slope, _ = _fit_slope(n_sinkhorn[2:], ms_times_ms[2:])
    lp_slope, _ = _fit_slope(n_lp[1:], lp_times_ms[1:])

    n_ref = [12, 16, 24, 32, 48, 64, 96, 128, 192, 256]
    idx64_ms = n_sinkhorn.index(64)
    c_n2 = ms_times_ms[idx64_ms] / (64.0 ** 2)
    ref_n2_ms = [c_n2 * (n ** 2) for n in n_ref]

    idx32_lp = n_lp.index(32)
    c_n3logn = lp_times_ms[idx32_lp] / ((32.0 ** 3) * math.log(32.0))
    ref_n3logn_ms = [c_n3logn * (n ** 3) * math.log(n) for n in n_ref]

    idx64_lp = n_lp.index(64)
    speedup_64 = lp_times_ms[idx64_lp] / ms_times_ms[idx64_ms]
    speedup_256_ref = ref_n3logn_ms[-1] / ms_times_ms[-1]

    return {
        "lambda": lam,
        "tol": tol,
        "n_sinkhorn": n_sinkhorn,
        "log10_n_sinkhorn": [math.log10(v) for v in n_sinkhorn],
        "ms_times_ms": ms_times_ms,
        "log10_ms_times": [math.log10(v) for v in ms_times_ms],
        "ms_iters": ms_iters,
        "ms_empirical_exponent": ms_slope,
        "n_lp": n_lp,
        "log10_n_lp": [math.log10(v) for v in n_lp],
        "lp_times_ms": lp_times_ms,
        "log10_lp_times": [math.log10(v) for v in lp_times_ms],
        "lp_pivots": lp_pivots,
        "lp_empirical_exponent": lp_slope,
        "n_ref": n_ref,
        "log10_n_ref": [math.log10(v) for v in n_ref],
        "ref_n2_ms": ref_n2_ms,
        "log10_ref_n2": [math.log10(v) for v in ref_n2_ms],
        "ref_n3logn_ms": ref_n3logn_ms,
        "log10_ref_n3logn": [math.log10(v) for v in ref_n3logn_ms],
        "speedup_n64_empirical": speedup_64,
        "speedup_n256_vs_ref": speedup_256_ref,
    }


def build_summary(sim: dict[str, Any]) -> dict[str, Any]:
    e1 = sim["exp1_convergence"]
    e2 = sim["exp2_bias_tradeoff"]
    e3 = sim["exp3_entropy_concentration"]
    e4 = sim["exp4_runtime_scaling"]
    rec_by_lam = {int(r["lambda"]): r for r in e2["records"]}
    return {
        "benchmark_1d": {
            "n": e1["n"],
            "exact_ot_cost": round(e2["exact_cost"], 6),
            "h_a": round(e3["h_a"], 4),
            "h_b": round(e3["h_b"], 4),
            "h_indep": round(e3["h_indep"], 4),
            "h_exact": round(e3["h_exact"], 4),
            "d_exact": round(e3["d_exact"], 4),
        },
        "exp1_convergence": {
            k: {
                "lambda": v["lambda"],
                "eps": v["eps"],
                "iter_to_1e6": v["iter_to_1e6"],
                "iter_to_1e10": v["iter_to_1e10"],
                "contraction_rate": round(v["empirical_contraction_rate"], 4),
                "err_at_t80": v["err"][-1],
                "log10_err_at_t80": round(v["log10_err"][-1], 2),
            }
            for k, v in e1["curves"].items()
        },
        "exp2_bias_tradeoff": {
            "exact_cost": round(e2["exact_cost"], 6),
            "landmarks": {
                str(lam): {
                    "iters": rec_by_lam[lam]["iters"],
                    "cost": round(rec_by_lam[lam]["cost"], 6),
                    "bias": round(rec_by_lam[lam]["bias"], 6),
                    "rel_bias_pct": round(rec_by_lam[lam]["rel_bias_pct"], 2),
                }
                for lam in (5, 15, 40, 100, 240)
            },
        },
        "exp3_entropy_concentration": {
            "h_indep": round(e3["h_indep"], 4),
            "h_exact": round(e3["h_exact"], 4),
            "d_exact": round(e3["d_exact"], 4),
            "eff_support_indep": round(e3["eff_support_indep"], 1),
            "eff_support_exact": round(e3["eff_support_exact"], 1),
            "snapshots": {
                k: {
                    "entropy": round(v["entropy"], 4),
                    "rel_entropy": round(v["rel_entropy"], 4),
                    "eff_support": round(v["eff_support"], 1),
                    "ridge_band_mass_pct": round(100.0 * v["ridge_band_mass"], 2),
                    "cost": round(v["cost"], 6),
                }
                for k, v in e3["snapshots"].items()
            },
        },
        "exp4_runtime_scaling": {
            "lambda": e4["lambda"],
            "tol": e4["tol"],
            "ms_empirical_exponent": round(e4["ms_empirical_exponent"], 2),
            "lp_empirical_exponent": round(e4["lp_empirical_exponent"], 2),
            "ms_time_n64_ms": round(e4["ms_times_ms"][e4["n_sinkhorn"].index(64)], 3),
            "lp_time_n64_ms": round(e4["lp_times_ms"][e4["n_lp"].index(64)], 3),
            "ms_time_n256_ms": round(e4["ms_times_ms"][-1], 3),
            "ref_n3logn_n256_ms": round(e4["ref_n3logn_ms"][-1], 1),
            "speedup_n64_empirical": round(e4["speedup_n64_empirical"], 1),
            "speedup_n256_vs_ref": round(e4["speedup_n256_vs_ref"], 1),
            "ms_iters_range": [round(min(e4["ms_iters"]), 1), round(max(e4["ms_iters"]), 1)],
        },
    }


def main() -> int:
    ap = argparse.ArgumentParser(description="Deterministic simulation suite for Cuturi (2013).")
    ap.add_argument("--out-dir", required=True, help="Output directory for sim_data.json and sim_summary.json")
    args = ap.parse_args()

    out_dir = Path(args.out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)

    xs, a, b, C = make_1d_benchmark(n=40)
    exact_cost, exact_pi = exact_1d_ot(xs, a, b, C)

    sim = {
        "meta": {
            "paper": "Cuturi (2013), NeurIPS 26, pp. 2292-2300",
            "seed": 2013,
            "n_1d": len(a),
        },
        "exp1_convergence": run_exp1_convergence(a, b, C),
        "exp2_bias_tradeoff": run_exp2_bias_tradeoff(a, b, C, exact_cost),
        "exp3_entropy_concentration": run_exp3_entropy_concentration(xs, a, b, C, exact_pi),
        "exp4_runtime_scaling": run_exp4_runtime_scaling(),
    }
    summary = build_summary(sim)

    (out_dir / "sim_data.json").write_text(json.dumps(sim, indent=2, ensure_ascii=False), encoding="utf-8")
    (out_dir / "sim_summary.json").write_text(json.dumps(summary, indent=2, ensure_ascii=False), encoding="utf-8")
    print(json.dumps(summary, indent=2, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
