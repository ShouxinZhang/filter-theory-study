"""冻结正式服务规模、子集和时间预算，再用验证胜出设置评估锁定测试集。"""

from dataclasses import asdict, replace
import json

import torch

from .protocol import prepare_shared, _immutable_json
from .trial import run_cell, digest


def runtime(device):
    record = {
        "device": str(device),
        "torch": str(torch.__version__),
        "threads": torch.get_num_threads(),
        "matmul_precision": torch.get_float32_matmul_precision(),
    }
    if torch.device(device).type == "cuda":
        record.update(gpu=torch.cuda.get_device_name(device), cuda=torch.version.cuda)
    return record


def freeze(out, part, cfg, selection, device):
    results = selection["scores"]["real"]
    high_cost = max(v["median_sequence_seconds_per_image"] for v in results.values())
    size = 32 if high_cost > 0.1 else 64
    record = {
        "config": asdict(cfg),
        "split_id": part.split_id,
        "selection_id": digest(selection),
        "winners": selection["winners"],
        "runtime": runtime(device),
        "split_seed": 20261204,
        "n_test": len(part.test_ids),
        "train_seeds": [0, 1, 2],
        "noise_seeds": [11, 22, 33],
        "reference_count": min(size, len(part.test_ids)),
        "batch_reference": 8,
        "batch_main": 32,
        "n_val": len(part.val_ids),
        "budget_service": 200,
        "budget_grid": {},
    }
    for budget in (60.0, 120.0, 240.0):
        off = next(
            v
            for v in results.values()
            if v["method"] == "amortized" and v["settings"]["amort_seconds"] == budget
        )
        target = budget / record["budget_service"] + off["median_sequence_seconds_per_image"]
        times = sorted(
            (v["settings"]["online_iters"], v["median_sequence_seconds_per_image"])
            for v in results.values()
            if v["method"] == "otpf_cumulative"
        )
        (i0, t0), (i1, t1) = times[0], times[-1]
        slope = max((t1 - t0) / (i1 - i0), t1 / i1 * 0.25, 1e-6)
        record["budget_grid"][str(int(budget))] = {
            "seconds": budget,
            "iters": max(1, round(i0 + (target - t0) / slope)),
            "expected_seconds_per_image": target,
        }
    _immutable_json(out / "freeze.json", record)
    return record


def check_freeze(out, part, cfg, device):
    frozen = json.loads((out / "freeze.json").read_text())
    selected = json.loads((out / "selection.json").read_text())
    if (
        digest(selected) != frozen["selection_id"]
        or part.split_id != frozen["split_id"]
        or len(part.test_ids) != frozen["n_test"]
        or asdict(cfg) != frozen["config"]
        or runtime(device) != frozen["runtime"]
    ):
        raise ValueError("测试分区、设备或配置与冻结记录不符")
    return frozen


def formal(out, part, cfg, frozen):
    for ts in frozen["train_seeds"]:
        shared = prepare_shared(cfg, part, out, ts)
        winners = frozen["winners"]["real"]
        fast = {k: winners[k] for k in ("bpf", "bpf_jitter", "etpf", "amortized")}
        for ns in frozen["noise_seeds"]:

            def evaluate(
                group, mode, methods, count, batch, *, base=cfg, sh=shared, variant="", reference=True
            ):
                return run_cell(
                    out,
                    part,
                    sh,
                    base,
                    stage="test",
                    subset=group,
                    mode=mode,
                    train_seed=ts,
                    noise_seed=ns,
                    method_specs=methods,
                    count=count,
                    batch_size=batch,
                    variant=variant,
                    reference=reference,
                )

            size, batch = frozen["reference_count"], frozen["batch_reference"]
            evaluate("reference", "real", winners, size, batch)
            evaluate("main", "real", fast, frozen["n_test"], frozen["batch_main"], reference=False)
            evaluate("diagnostic", "decoded", frozen["winners"]["decoded"], size, batch)
            for n in (64, 1024):
                evaluate("particles", "real", fast, size, batch, base=replace(cfg, n_particles=n))
            for d in (8, 32):
                dc = replace(cfg, n_d=d)
                ds = prepare_shared(dc, part, out, ts)
                evaluate("dimension", "real", fast, size, batch, base=dc, sh=ds)
            if ts == frozen["train_seeds"][0]:
                for g in frozen["budget_grid"].values():
                    comp = {
                        "amortized": {"method": "amortized", "settings": {"amort_seconds": g["seconds"]}},
                        "otpf_cumulative": {
                            "method": "otpf_cumulative",
                            "settings": {
                                **winners["otpf_cumulative"]["settings"],
                                "online_iters": g["iters"],
                            },
                        },
                    }
                    evaluate("budget", "real", comp, size, batch, variant=f"{int(g['seconds'])}s")

    matched_projection(out, part, cfg, frozen)


def matched_projection(out, part, cfg, frozen):
    """两种递推输入复用原验证网格中共同的最大迭代数，隔离各自选参带来的预算差异。"""
    preg = json.loads((out / "selection_prereg.json").read_text())
    iters = {}
    for name in ("otpf_pca", "otpf_raw"):
        iters[name] = {c["settings"]["online_iters"] for c in preg["grid"].values() if c["method"] == name}
    common = max(iters["otpf_pca"] & iters["otpf_raw"])
    methods = {
        name: {
            "method": name,
            "settings": {**frozen["winners"]["real"][name]["settings"], "online_iters": common},
        }
        for name in iters
    }
    _immutable_json(
        out / "projection_control.json",
        {
            "selection_id": frozen["selection_id"],
            "rule": "预登记的两种递推方法共同候选迭代数的最大值",
            "methods": methods,
            "count": frozen["reference_count"],
            "train_seeds": frozen["train_seeds"],
            "noise_seeds": frozen["noise_seeds"],
        },
    )
    for ts in frozen["train_seeds"]:
        sh = prepare_shared(cfg, part, out, ts)
        for ns in frozen["noise_seeds"]:
            run_cell(
                out,
                part,
                sh,
                cfg,
                stage="test",
                subset="projection",
                mode="real",
                train_seed=ts,
                noise_seed=ns,
                method_specs=methods,
                count=frozen["reference_count"],
                batch_size=frozen["batch_reference"],
                variant=f"{common}iters",
                reference=True,
            )
