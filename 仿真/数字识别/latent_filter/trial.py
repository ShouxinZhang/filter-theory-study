"""逐图配对的验证和测试。每个完整批次独立落盘，支持中断续跑。"""

from dataclasses import replace
from pathlib import Path
import hashlib
import json
import os
import time
import uuid

import numpy as np
import torch

from .evaluate import Context
from .filters.comparison import paired_inputs, run_method
from .protocol import prepare_amortized
from .reference import ReferenceBank


def save_json(path, record):
    temp = path.with_name(f".{path.name}.{uuid.uuid4().hex}.tmp")
    temp.write_text(json.dumps(record, ensure_ascii=False, indent=2, allow_nan=False) + "\n")
    os.replace(temp, path)


def digest(obj):
    return hashlib.sha256(json.dumps(obj, sort_keys=True).encode()).hexdigest()[:16]


def sync(device):
    if device.type == "cuda":
        torch.cuda.synchronize(device)


@torch.no_grad()
def decode(model, z):
    return torch.cat([model.restore(batch) for batch in z.split(1024)])


def _inputs(part, stage):
    if stage == "select":
        return part.x_val, part.y_val, part.val_ids
    if stage != "test" or part.x_test is None:
        raise ValueError("评估需要指定验证或已锁定的测试数据")
    return part.x_test, part.y_test, part.test_ids


def _contexts(part, shared, cfg, configs, out, train_seed, mode):
    ctxs, costs, identities = {}, {}, {}
    for name, spec in configs.items():
        conf = replace(cfg, **spec.get("settings", {}))
        net = None
        if spec["method"] == "amortized":
            net, costs[name], identities[name] = prepare_amortized(
                conf, part, shared, out, train_seed, mode
            )
        ctxs[name] = Context(conf, shared.model, shared.readout, shared.masks, shared.cum_masks, net)
    return ctxs, costs, identities


@torch.no_grad()
def _label_scores(votes, truth):
    probs = torch.nn.functional.one_hot(votes, 10).float().mean(1)
    target = torch.nn.functional.one_hot(truth, 10)
    return {"acc": (probs.argmax(-1) == truth).float(), "brier": (probs - target).square().sum(-1)}


def _batch(env, configs, ctxs, bank, x, labels, ids, z0, y, rng_seed, clean):
    """所有方法共享参考分位积分；计时只覆盖一次方法更新及其同步。"""
    sh, xbank = env
    dev = x.device
    steps = bank.steps(y) if bank is not None else None
    rng = torch.Generator(device=dev).manual_seed(rng_seed)
    gens = {
        name: run_method(s["method"], ctxs[name], z0, y, x_bank=xbank, z_bank=sh.z_train, seed=rng_seed)
        for name, s in configs.items()
    }
    records = {}
    for k in range(len(sh.masks)):
        step = next(steps) if steps else None
        target = step.prepare(z0.shape[1]) if step else None
        for name in [*gens, *(["refdraw"] if step else [])]:
            if name == "refdraw":
                z, votes = step.sample(z0.shape[1], generator=rng)
                seconds = None
            else:
                sync(dev)
                t0 = time.perf_counter()
                z, _ = next(gens[name])
                sync(dev)
                seconds = (time.perf_counter() - t0) / len(x)
                with torch.no_grad():
                    votes = sh.readout(z).argmax(-1)
            metrics = target.score(z, votes, labels) if target is not None else _label_scores(votes, labels)
            if seconds is not None:
                metrics["seconds"] = torch.full_like(metrics["acc"], seconds, dtype=torch.float64)
            for key, value in metrics.items():
                records.setdefault(f"{name}__{key}", []).append(value.detach())
    for gen in gens.values():
        gen.close()
    values = {key: torch.stack(series, 1).cpu().numpy() for key, series in records.items()}
    if any(not np.isfinite(arr).all() for arr in values.values()):
        raise FloatingPointError("逐图指标含非有限值")
    values.update(ids=ids.numpy(), labels=labels.cpu().numpy(), full_readout=clean.cpu().numpy())
    return values


def run_cell(
    out,
    part,
    shared,
    cfg,
    *,
    stage,
    subset,
    mode,
    train_seed,
    noise_seed,
    method_specs,
    count,
    batch_size,
    variant="",
    indices=None,
    reference=True,
):
    """indices 是已分区数组中的位置，保存到分片的 ids 是原始 MNIST 编号。"""
    out = Path(out)
    xall, labels, ids = _inputs(part, stage)
    positions = torch.arange(count) if indices is None else torch.as_tensor(indices, dtype=torch.long)
    if len(positions) != count or not (0 < count <= len(xall)) or len(positions.unique()) != count:
        raise ValueError("实验样本数或索引不合法")
    if int(positions.min()) < 0 or int(positions.max()) >= len(xall) or batch_size < 1:
        raise ValueError("实验参数越界")
    if mode not in ("real", "decoded"):
        raise ValueError(mode)
    trial = {
        "stage": stage,
        "subset": subset,
        "mode": mode,
        "train_seed": train_seed,
        "noise_seed": noise_seed,
        "n_particles": cfg.n_particles,
        "n_d": cfg.n_d,
        "count": count,
        "batch_size": batch_size,
        "method_specs": method_specs,
        "variant": variant,
        "reference": reference,
        "split_id": part.split_id,
        "ids_hash": digest(ids[positions].tolist()),
        "config": cfg.to_dict(),
        "shared_cache": shared.cache_ids,
        "projections": 64,
        "projection_seed": 0,
    }
    cell = (
        f"{stage}-{subset}-{mode}-d{cfg.n_d}-n{cfg.n_particles}-t{train_seed}-s{noise_seed}-{digest(trial)}"
    )
    folder = out / "trials" / cell
    folder.mkdir(parents=True, exist_ok=True)
    if (folder / "complete.json").exists():
        return folder
    print(f"评估 {cell}，{count} 张，{list(method_specs)}", flush=True)
    ctxs, costs, model_ids = _contexts(part, shared, cfg, method_specs, out, train_seed, mode)
    dev = part.x_train.device
    xbank = part.x_train if mode == "real" else decode(shared.model, shared.z_train)
    with torch.no_grad():
        classes = torch.cat([shared.readout(z).argmax(-1) for z in shared.z_train.split(2048)])
    bank = ReferenceBank(xbank, shared.z_train, classes, shared.masks, cfg.sigma) if reference else None
    save_json(
        folder / "spec.json",
        {
            **trial,
            "cell": cell,
            "methods": list(method_specs) + (["refdraw"] if reference else []),
            "costs": {**shared.costs, **costs},
            "amortized_models": model_ids,
        },
    )
    # 批量相同的验证输入预热；不耗用评估的配对随机流。计时含每步实际求解和方法初始化。
    idx = positions[:batch_size]
    wx = part.x_val[: len(idx)]
    with torch.no_grad():
        if mode == "decoded":
            wx = shared.model.restore(shared.model.compress(wx))
    wz, wy = paired_inputs(shared.z_train, wx, part.val_ids[: len(wx)], cfg.n_particles, cfg.sigma, 31415)
    for name, spec in method_specs.items():
        gen = run_method(
            spec["method"], ctxs[name], wz, wy, x_bank=xbank, z_bank=shared.z_train, seed=31415
        )
        next(gen)
        gen.close()
    sync(dev)
    for j in range(0, count, batch_size):
        dest = folder / f"batch-{j:05d}.npz"
        if dest.exists():
            continue
        pos = positions[j : j + batch_size]
        x, truth, original_ids = xall[pos], labels[pos], ids[pos]
        with torch.no_grad():
            zclean = shared.model.compress(x)
            clean = shared.readout(zclean).argmax(-1)
            observed = x if mode == "real" else shared.model.restore(zclean)
        z0, y = paired_inputs(
            shared.z_train, observed, original_ids, cfg.n_particles, cfg.sigma, noise_seed
        )
        seed = int(digest([noise_seed, original_ids.tolist()])[:12], 16)
        values = _batch(
            (shared, xbank), method_specs, ctxs, bank, x, truth, original_ids, z0, y, seed, clean
        )
        tmp = dest.with_suffix(f".{uuid.uuid4().hex}.tmp")
        with tmp.open("wb") as f:
            np.savez_compressed(f, **values)
        os.replace(tmp, dest)
    save_json(
        folder / "complete.json", {"images": count, "batches": (count + batch_size - 1) // batch_size}
    )
    return folder
