"""预先锁定验证网格，按每图每步等权的潜空间后验误差选择参数。"""
from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import torch

from .protocol import _immutable_json
from .trial import run_cell


def candidate_grid():
    """训练预算和算法设置仅在独立验证图像上比较。"""
    grid = {}

    def register(name, method, **settings):
        grid[name] = {"method": method, "settings": settings}

    register("bpf", "bpf")
    for jitter in (0.05, 0.1, 0.2):
        register(f"jitter_{jitter:g}", "bpf_jitter", jitter=jitter)
    for eps in (0.005, 0.02):
        register(f"etpf_eps_{eps:g}", "etpf", eps_rel=eps)
    for iters in (10, 40):
        register(f"pca4_iter_{iters}", "otpf_pca", online_ypca=4, online_iters=iters)
        register(f"raw_iter_{iters}", "otpf_raw", online_ypca=0, online_iters=iters)
        register(f"cumulative_iter_{iters}", "otpf_cumulative", online_iters=iters)
    register("pca4_iter_300", "otpf_pca", online_ypca=4, online_iters=300)
    for seconds in (60, 120, 240):
        register(f"amort_{seconds}", "amortized", amort_seconds=float(seconds))
    return grid


def _pick(grid, scores):
    selected = {}
    for candidate, spec in grid.items():
        method = spec["method"]
        chosen = selected.get(method)
        # 候选按预注册列表顺序插入。严格相等时采用较早的候选，使结果可复算。
        if chosen is None or scores[candidate]["mean_sw2"] < scores[chosen]["mean_sw2"]:
            selected[method] = candidate
    return selected


def _evidence(cell, out):
    return str(Path(cell).resolve().relative_to(Path(out).resolve()))


def _read_scores(cell, specs, *, expected_ids, steps, out):
    """从该单元的配对观测逐图逐步数值计算选择统计量。"""
    cell = Path(cell)
    actual = json.loads((cell / "spec.json").read_text())
    if (actual["stage"] != "select" or actual["subset"] != "validation"
            or actual["method_specs"] != specs or not actual["reference"]):
        raise ValueError("候选证据不属于已登记的参考后验验证实验")
    if not (cell / "complete.json").exists():
        raise ValueError("实验尚未完成，无法冻结排序")
    all_ids, sw2, seconds = [], {key: [] for key in specs}, {key: [] for key in specs}
    for path in sorted(cell.glob("batch-*.npz")):
        with np.load(path, allow_pickle=False) as chunk:
            ids = chunk["ids"].tolist()
            all_ids.extend(ids)
            for name in specs:
                distance, time = chunk[name + "__sw2"], chunk[name + "__seconds"]
                if distance.shape != (len(ids), steps) or time.shape != distance.shape:
                    raise ValueError(f"样本和步数形状与预登记不符：{name}")
                if not np.isfinite(distance).all() or not np.isfinite(time).all() or (time < 0).any():
                    raise ValueError(f"验证指标或耗时无效：{name}")
                sw2[name].append(distance.astype(np.float64).mean(axis=1))
                seconds[name].append(time.astype(np.float64).sum(axis=1))
    if all_ids != expected_ids:
        raise ValueError("评估分片缺失或样本顺序与锁定的验证索引不符")
    evidence = _evidence(cell, out)
    return {
        name: {
            "method": spec["method"], "settings": spec["settings"],
            "mean_sw2": float(np.concatenate(sw2[name]).mean()),
            "median_sequence_seconds_per_image": float(np.median(np.concatenate(seconds[name]))),
            "mean_sequence_seconds_per_image": float(np.mean(np.concatenate(seconds[name]))),
            "offline_seconds": actual["costs"].get(name, 0.0),
            "shared_training_seconds": {k: actual["costs"][k] for k in ("encoder", "readout")},
            "n_images": len(all_ids), "n_steps": steps, "evidence": evidence,
        } for name, spec in specs.items()
    }


def select(out, part, shared, cfg, *, count=24, batch_size=8):
    """把选择依据、每档成本和各方法胜出设置冻结到 selection.json，返回同一字典。"""
    out = Path(out)
    if not 1 <= count <= len(part.val_ids) or batch_size < 1:
        raise ValueError("验证图像数或批大小无效")
    grid = candidate_grid()
    train_seed = cfg.seed
    noise_seed = 0
    device = part.x_train.device
    hardware = {"type": device.type, "torch": str(torch.__version__), "threads": torch.get_num_threads()}
    if device.type == "cuda":
        hardware.update(device=torch.cuda.get_device_name(device), cuda=torch.version.cuda)
    prereg = {
        "version": 1, "stage": "select", "split_id": part.split_id, "cache_ids": shared.cache_ids,
        "validation_count": count, "validation_ids": part.val_ids[:count].tolist(),
        "train_seed": train_seed, "noise_seed": noise_seed, "batch_size": batch_size,
        "cfg": cfg.to_dict(), "hardware": hardware, "grid": grid, "candidate_order": list(grid),
        "criterion": "逐图逐步切片 W2 的算术平均；相等时取候选顺序中较早者。",
        "decoded_budget_policy": "解码图模式重训摊销网络，沿用原图验证胜出的离线时长。其余方法在相同验证图上重新选参。",
        "timing_statistic": "逐图完整观测序列的每图摊分时间的中位数，以秒计；其中包含在线拟合，离线训练另计。",
    }
    _immutable_json(out / "selection_prereg.json", prereg)
    frozen_path = out / "selection.json"
    if frozen_path.exists():
        frozen = json.loads(frozen_path.read_text())
        if frozen.get("preregistered") != prereg:
            raise ValueError("验证协议已变更，请另设实验输出目录")
        return frozen

    frozen = {"preregistered": prereg, "winners": {}, "choices": {}, "scores": {}}
    for mode in ("real", "decoded"):
        specs = grid
        if mode == "decoded":
            raw_winner = frozen["choices"]["real"]["amortized"]
            specs = {name: spec for name, spec in grid.items()
                     if spec["method"] != "amortized" or name == raw_winner}
        cell = run_cell(out, part, shared, cfg, stage="select", subset="validation", mode=mode,
                        train_seed=train_seed, noise_seed=noise_seed, method_specs=specs,
                        count=count, batch_size=batch_size, variant="grid", reference=True)
        scores = _read_scores(cell, specs, expected_ids=prereg["validation_ids"], steps=cfg.n_steps, out=out)
        choices = _pick(specs, scores)
        frozen["scores"][mode] = scores
        frozen["choices"][mode] = choices
        frozen["winners"][mode] = {method: specs[name] for method, name in choices.items()}
    _immutable_json(frozen_path, frozen)
    return frozen
