"""MNIST 修订实验的数据分区、训练成本与可恢复检查点。"""
from __future__ import annotations

import fcntl
import hashlib
import json
import os
import tempfile
import time
from contextlib import contextmanager
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

import torch
from torchvision.datasets import MNIST

from . import nets, train
from .config import DATA
from .observe import window_masks

TEST_COUNT = 10000
OLD_MAIN_PREFIX = 500
HISTORY = {
    "previous_tuning": "旧 tune_baselines.py 使用 MNIST 官方测试集的前 100 张调参。",
    "previous_comparison": "旧 run.py 主实验、消融与官方适配入口从测试集前缀取样；已发布主表用前 500 张。",
    "previous_full_test_exposure": "旧 prepare 在全部 10000 张官方测试图上计算并记录了完整图重构误差及读出准确率。",
    "interpretation": "此次测试索引不含已知的前缀调参/主表样本；不能称为历史完全未接触的留出集。",
}


def _json_digest(record):
    data = json.dumps(record, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode()
    return hashlib.sha256(data).hexdigest()


def _tensor_digest(value):
    h = hashlib.sha256()
    h.update(str((tuple(value.shape), value.dtype)).encode())
    h.update(memoryview(value.detach().cpu().contiguous().numpy()).cast("B"))
    return h.hexdigest()


@contextmanager
def _locked(path):
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.with_suffix(path.suffix + ".lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        yield


@contextmanager
def _atomic_file(path):
    """同目录替换，异常或中断不会发布半成品。"""
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=path.parent, prefix=path.name + ".", suffix=".tmp")
    os.close(fd)
    tmp = Path(tmp)
    try:
        yield tmp
        os.replace(tmp, path)
    finally:
        tmp.unlink(missing_ok=True)


def _immutable_json(path, record):
    with _locked(path):
        if path.exists():
            if json.loads(path.read_text()) != record:
                raise ValueError(f"分区清单已存在但内容不一致，请恢复原配置或选择独立输出目录：{path}")
        else:
            with _atomic_file(path) as tmp:
                tmp.write_text(json.dumps(record, ensure_ascii=False, separators=(",", ":")) + "\n")


def partition_indices(labels, *, split_seed, n_val, n_test):
    """按训练标签分层，最大余数法确保验证分区总数精确等于 n_val。"""
    labels = labels.cpu()
    if not 0 < n_val < len(labels) or not 0 < n_test <= TEST_COUNT - OLD_MAIN_PREFIX:
        raise ValueError("无效的验证集或测试集大小")
    rng = torch.Generator().manual_seed(split_seed)
    classes, counts = torch.unique(labels, sorted=True, return_counts=True)
    numerators = counts * n_val
    quotas = numerators // len(labels)
    remainder = numerators % len(labels)
    order = torch.argsort(remainder, descending=True, stable=True)
    quotas[order[:n_val - int(quotas.sum())]] += 1
    val_ids = []
    for cls, count in zip(classes, quotas):
        ids = torch.where(labels == cls)[0]
        val_ids.append(ids[torch.randperm(len(ids), generator=rng)[:int(count)]])
    val_ids = torch.cat(val_ids)
    val_ids = val_ids[torch.randperm(n_val, generator=rng)]
    in_train = torch.ones(len(labels), dtype=torch.bool)
    in_train[val_ids] = False
    train_ids = torch.where(in_train)[0]
    # 仅依赖官方测试集大小和固定独立随机种子，锁定时无需读取测试标签或图像。
    test_rng = torch.Generator().manual_seed(split_seed + 1)
    test_ids = OLD_MAIN_PREFIX + torch.randperm(TEST_COUNT - OLD_MAIN_PREFIX, generator=test_rng)[:n_test]
    return train_ids, val_ids, test_ids


@dataclass
class Partition:
    x_train: torch.Tensor
    y_train: torch.Tensor
    x_val: torch.Tensor
    y_val: torch.Tensor
    x_test: torch.Tensor | None
    y_test: torch.Tensor | None
    train_ids: torch.Tensor
    val_ids: torch.Tensor
    test_ids: torch.Tensor
    split_id: str
    train_id: str


def _take(dataset, ids, device):
    return (dataset.data[ids].flatten(1).to(device=device, dtype=torch.float32).div_(255),
            dataset.targets[ids].to(device))


def load_partition(device, run_dir, *, split_seed=20261204, n_val=5000, n_test=2000, include_test=False):
    tr = MNIST(str(DATA), train=True, download=True)
    train_ids, val_ids, test_ids = partition_indices(tr.targets, split_seed=split_seed,
                                                     n_val=n_val, n_test=n_test)
    train_id = _json_digest({
        "mnist_training_ubytes": _tensor_digest(tr.data),
        "mnist_training_labels": _tensor_digest(tr.targets),
        "training_indices": _tensor_digest(train_ids),
    })
    record = {
        "version": 1, "dataset": "MNIST", "seed": split_seed, "train_id": train_id,
        "train_ids": train_ids.tolist(), "val_ids": val_ids.tolist(), "test_ids": test_ids.tolist(),
        "index_spaces": {"train_ids": "official train", "val_ids": "official train", "test_ids": "official test"},
        "history": HISTORY,
    }
    split_id = _json_digest(record)
    _immutable_json(Path(run_dir) / "split_manifest.json", {**record, "split_id": split_id})
    x_train, y_train = _take(tr, train_ids, device)
    x_val, y_val = _take(tr, val_ids, device)
    x_test, y_test = None, None
    if include_test:
        test = MNIST(str(DATA), train=False, download=True)
        if len(test.targets) != TEST_COUNT:
            raise ValueError("测试数据集与锁定的官方 MNIST 测试集大小不符")
        x_test, y_test = _take(test, test_ids, device)
    return Partition(x_train, y_train, x_val, y_val, x_test, y_test, train_ids, val_ids, test_ids,
                     split_id, train_id)


def _sync(device):
    if device.type == "cuda":
        torch.cuda.synchronize(device)


@lru_cache(maxsize=1)
def _source_id():
    """摘要覆盖训练目标、网络结构与本模块使用的参数设定。"""
    files = [Path(train.__file__), Path(nets.__file__), Path(__file__), Path(window_masks.__code__.co_filename)]
    return _json_digest([hashlib.sha256(path.read_bytes()).hexdigest() for path in files])


def _cache_model(run_dir, name, spec, build, construct, device, log):
    machine = {"device_type": device.type, "torch": str(torch.__version__), "threads": torch.get_num_threads()}
    if device.type == "cuda":
        machine.update(gpu=torch.cuda.get_device_name(device), cuda=torch.version.cuda,
                       matmul_precision=torch.get_float32_matmul_precision())
    spec = {**spec, "stage": name, "implementation": _source_id(), "runtime": machine}
    key = _json_digest(spec)
    path = Path(run_dir) / "checkpoints" / f"{name}-{key}.pt"
    with _locked(path):
        if path.exists():
            payload = torch.load(path, map_location=device, weights_only=True)
            if payload["spec"] != spec:
                raise ValueError(f"检查点身份不匹配：{path}")
            with torch.random.fork_rng(devices=[]):
                model = construct().to(device)
            model.load_state_dict(payload["weights"])
            log(f"复用 {name} {key[:12]}，原训练 {payload['seconds']:.3f}s")
        else:
            devices = [device] if device.type == "cuda" else []
            with torch.random.fork_rng(devices=devices):
                torch.random.default_generator.manual_seed(spec["seed"])
                if devices:
                    with torch.cuda.device(device):
                        torch.cuda.manual_seed(spec["seed"])
                _sync(device)
                t0 = time.perf_counter()
                model = build()
                _sync(device)
                seconds = time.perf_counter() - t0
            weights = {k: v.detach().cpu() for k, v in model.state_dict().items()}
            content_id = _json_digest({k: _tensor_digest(v) for k, v in weights.items()})
            payload = {"spec": spec, "weights": weights, "seconds": seconds, "content_id": content_id}
            with _atomic_file(path) as tmp:
                torch.save(payload, tmp)
            log(f"保存 {name} {key[:12]}，训练 {seconds:.3f}s")
    return model.eval().requires_grad_(False), float(payload["seconds"]), payload["content_id"]


@dataclass
class Shared:
    model: torch.nn.Module
    readout: torch.nn.Module
    z_train: torch.Tensor
    masks: torch.Tensor
    cum_masks: torch.Tensor
    costs: dict
    cache_ids: dict


def prepare_shared(cfg, part, run_dir, train_seed, log=print):
    """只接触训练图像及训练标签。缓存键含训练分区和上游实际权重身份。"""
    device = part.x_train.device
    base = {"train_id": part.train_id, "seed": int(train_seed), "latent_dim": cfg.n_d}
    model, ae_seconds, ae_id = _cache_model(
        run_dir, "encoder", {**base, "epochs": cfg.ae_epochs},
        lambda: train.train_compress_restore(cfg, part.x_train, log),
        lambda: nets.CompressRestore(cfg.n_d), device, log)
    with torch.no_grad():
        z_train = torch.cat([model.compress(x) for x in part.x_train.split(2048)])
    readout, read_seconds, read_id = _cache_model(
        run_dir, "readout", {**base, "encoder_id": ae_id, "epochs": cfg.readout_epochs},
        lambda: train.train_readout(cfg, z_train, part.y_train, log),
        lambda: nets.mlp([cfg.n_d, 256, 256, 10]), device, log)
    masks, cum_masks = window_masks(cfg.window, device)
    return Shared(model, readout, z_train, masks, cum_masks,
                  {"encoder": ae_seconds, "readout": read_seconds}, {"encoder": ae_id, "readout": read_id})


def prepare_amortized(cfg, part, shared, run_dir, train_seed, mode="real", log=print):
    """同一个训练索引在两种模式下均以其训练编码为目标。"""
    if mode not in ("real", "decoded"):
        raise ValueError(f"未知观测生成模式：{mode}")
    if cfg.amort_seconds <= 0:
        raise ValueError("离线时间预算必须为正")
    spec = {"train_id": part.train_id, "seed": int(train_seed), "encoder_id": shared.cache_ids["encoder"],
            "mode": mode, "latent_dim": cfg.n_d, "seconds": cfg.amort_seconds, "batch": cfg.batch,
            "inner": cfg.amort_inner, "sigma": cfg.sigma, "window": cfg.window}

    def build():
        x = part.x_train
        if mode == "decoded":
            with torch.no_grad():
                x = torch.cat([shared.model.restore(z) for z in shared.z_train.split(2048)])
        return train.train_amortized(cfg, x, shared.z_train, shared.cum_masks, log, seconds=cfg.amort_seconds)

    return _cache_model(run_dir, "amortized", spec, build, lambda: nets.CondNet(cfg.n_d, cfg.n_d),
                        part.x_train.device, log)
