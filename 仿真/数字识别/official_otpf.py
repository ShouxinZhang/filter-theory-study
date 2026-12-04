"""以作者官方代码作为 OTPF 对照。

官方仓库：https://github.com/Mohd9485/Filtering-with-Optimal-Transport （Static MNIST/OT.py）。
本脚本不修改官方源码，直接调用其 OT() 函数；网络结构、损失、优化器与超参数全部取官方 main.py 的设置。
只替换问题本身的输入：还原算子（官方为生成对抗网络的生成器）、观测函数、观测序列与初始粒子。
官方实现固定在 CPU 上运行且一次处理一幅图像，故用多进程并行处理若干幅测试图像。

这项附加对照读取已完成的正式测试批次，使用相同编码器、初始粒子和噪声。
结果单独储存。须先按 README 提供官方代码并完成 run.py 的验证和正式测试。

用法：python -I official_otpf.py --run-dir OUTPUT --trial TEST_CELL --count 28 --workers 8
"""
import argparse
import contextlib
import hashlib
import importlib.util
import io
import json
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))                                  # -I 模式下须显式加入本包路径

import numpy as np
import torch

from latent_filter.config import OUT, ROOT, Config

OFFICIAL = ROOT / "third_party" / "Filtering-with-Optimal-Transport" / "Static MNIST" / "OT.py"


def official_parameters(cfg, n_particles, iteration):
    """官方 Static MNIST/main.py 中的网络与训练超参数，原样照搬。"""
    return {
        "normalization": "None",
        "NUM_NEURON": 32 * 10,
        "SAMPLE_SIZE": n_particles,
        "BATCH_SIZE": 64,
        "LearningRate": 1e-3,
        "ITERATION": iteration,                                # 官方为 1024
        "Final_Number_ITERATION": 64 * 16 * 4,
        "INPUT_DIM": [cfg.n_d, cfg.window ** 2],
    }


def init_worker(weights, latent_dim):
    """每个 CPU 工作进程只加载一次官方代码和本次正式批次的解码器。"""
    global _official, _restore
    from latent_filter.nets import CompressRestore
    torch.set_num_threads(1)
    spec = importlib.util.spec_from_file_location("official_ot", OFFICIAL)
    _official = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(_official)
    model = CompressRestore(latent_dim)
    model.load_state_dict(weights)
    model.eval().requires_grad_(False)

    class Restore(torch.nn.Module):
        def forward(self, z):
            return model.restore(z)

    _restore = Restore()


def worker(job):
    """子进程返回原始测试编号、各步粒子 [K,N,d] 及单核耗时。"""
    image_id, z0, y_full, cfg, iteration, particle_noise = job
    torch.manual_seed(1000 + image_id)
    np.random.seed(1000 + image_id)
    w, g = cfg.window, 28 // cfg.window
    h_index = torch.tensor([[(k // g) * w, (k % g) * w] for k in range(cfg.n_steps)])

    def h(img, corner):                                        # 官方接口中的 h：取出窗口内像素
        r0, c0 = int(corner[0]), int(corner[1])
        return img[:, r0:r0 + w, c0:c0 + w].reshape(img.shape[0], -1)

    y_img = torch.from_numpy(y_full).view(1, 28, 28)
    y_seq = torch.stack([h(y_img, c)[0] for c in h_index])[None]          # [1, K, r^2]
    x_dummy = torch.zeros(1, 1, cfg.n_d)                       # 官方只用到其形状
    noise = [0.0, particle_noise, 0.0, cfg.sigma, 0.0]         # [未用, 粒子人工噪声, 未用, 观测噪声, 未用]
    t0 = time.time()
    with contextlib.redirect_stdout(io.StringIO()):
        out = _official.OT(x_dummy, y_seq, z0.T[None].astype(np.float64), official_parameters(cfg, z0.shape[0], iteration),
                     _restore, h, None, 1, noise, h_index, w)
    return image_id, out[0, 1:].transpose(0, 2, 1).astype(np.float32), time.time() - t0


def frozen_comparison(run_dir, trial_name, count):
    """从已有分片按原运行顺序取得同一批样本及对应的比较指标。"""
    if not (run_dir / "freeze.json").is_file():
        raise ValueError("请先完成验证选参并冻结正式协议")
    trials = run_dir / "trials"
    if trial_name and Path(trial_name).name != trial_name:
        raise ValueError("--trial 应为 run-dir/trials 中的批次目录名")
    candidates = [trials / trial_name] if trial_name else sorted(trials.glob("test-*"))
    options = []
    for folder in candidates:
        if not (folder / "complete.json").is_file():
            continue
        spec = json.loads((folder / "spec.json").read_text())
        if spec["stage"] == "test" and spec["mode"] == "real" and spec["count"] >= count:
            options.append((folder, spec))
    if not options:
        raise ValueError(f"没有至少含 {count} 张图的已完成原图测试批次")
    # 默认取覆盖比较方法最多且样本量最大的单元；路径排序消除多个种子时的歧义。
    folder, spec = min(options, key=lambda item: (-len(item[1]["method_specs"]), -item[1]["count"], item[0].name))
    ids, labels, metrics = [], [], {}
    for file in sorted(folder.glob("batch-*.npz")):
        with np.load(file) as arrays:
            take = min(len(arrays["ids"]), count - len(ids))
            ids.extend(arrays["ids"][:take].tolist())
            labels.extend(arrays["labels"][:take].tolist())
            for key in arrays:
                if "__" in key:
                    metrics.setdefault(key, []).append(arrays[key][:take])
        if len(ids) == count:
            break
    if len(ids) != count or len(set(ids)) != count:
        raise ValueError("测试分片索引不完整或重复")
    comparisons = {}
    for key, pieces in metrics.items():
        method, metric = key.split("__")
        comparisons.setdefault(method, {})[metric] = np.concatenate(pieces).mean(axis=0).tolist()
    return folder, spec, ids, labels, comparisons


def exact_weights(run_dir, stage, content_id):
    """可选官方对照使用主实验已经锁定的模型参数，跨设备回放时仍用相同权重。"""
    for file in sorted((run_dir / "checkpoints").glob(f"{stage}-*.pt")):
        state = torch.load(file, map_location="cpu", weights_only=True)
        if state["content_id"] == content_id and state["spec"]["stage"] == stage:
            return state["weights"]
    raise FileNotFoundError(f"正式运行的 {stage} 检查点不存在：{content_id}")


def main():
    import multiprocessing as mp
    from latent_filter.design import runtime
    from latent_filter.evaluate import Context, step_metrics
    from latent_filter.filters.comparison import paired_inputs
    from latent_filter.nets import CompressRestore, mlp
    from latent_filter.observe import window_masks
    from latent_filter.protocol import load_partition
    from latent_filter.reference import ReferenceBank
    from latent_filter.trial import digest, save_json

    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--run-dir", type=Path, default=OUT / "revision")
    ap.add_argument("--trial", help="已完成的原图正式测试批次名")
    ap.add_argument("--count", type=int, default=28)
    ap.add_argument("--workers", type=int, default=28)
    ap.add_argument("--particles", type=int, help="若指定，须等于参考测试批次的粒子数")
    ap.add_argument("--iteration", type=int, default=1024)
    ap.add_argument("--particle-noise", type=float, default=0.1)
    ap.add_argument("--device", default="cuda" if torch.cuda.is_available() else "cpu")
    ap.add_argument("--tag", default="")
    args = ap.parse_args()
    if min(args.count, args.workers, args.iteration) < 1 or args.particle_noise < 0:
        ap.error("样本数、并行数与迭代数须为正，噪声须为非负数")
    if not OFFICIAL.is_file():
        ap.error(f"缺少官方 OT.py，请按 README 安装到 {OFFICIAL}")
    folder, spec, ids, labels, others = frozen_comparison(args.run_dir, args.trial, args.count)
    frozen = json.loads((args.run_dir / "freeze.json").read_text())
    if frozen["split_id"] != spec["split_id"]:
        ap.error("正式测试批次与冻结协议的分区不一致")
    torch.set_num_threads(frozen["runtime"]["threads"])
    torch.set_float32_matmul_precision(frozen["runtime"]["matmul_precision"])
    if runtime(args.device) != frozen["runtime"]:
        ap.error("请使用冻结清单的预处理设备和计算精度，以复现粒子输入；官方算法在 CPU 工作进程内运行")
    cfg = Config(**spec["config"])
    if args.particles is not None and args.particles != cfg.n_particles:
        ap.error("--particles 与所选正式测试批次的粒子数不一致")
    split = json.loads((args.run_dir / "split_manifest.json").read_text())
    if split["split_id"] != spec["split_id"]:
        ap.error("测试批次的分区编号与清单不符")
    part = load_partition(args.device, args.run_dir, split_seed=split["seed"], n_val=len(split["val_ids"]),
                          n_test=len(split["test_ids"]), include_test=True)
    row = {image_id: i for i, image_id in enumerate(part.test_ids.tolist())}
    positions = [row[i] for i in ids]
    x, truth = part.x_test[positions], part.y_test[positions]
    if truth.tolist() != labels:
        raise ValueError("已锁定样本的标签与正式分片不符")
    dev = x.device
    encoder_weights = exact_weights(args.run_dir, "encoder", spec["shared_cache"]["encoder"])
    model = CompressRestore(cfg.n_d).to(dev).eval().requires_grad_(False)
    model.load_state_dict(encoder_weights)
    readout = mlp([cfg.n_d, 256, 256, 10]).to(dev).eval().requires_grad_(False)
    readout.load_state_dict(exact_weights(args.run_dir, "readout", spec["shared_cache"]["readout"]))
    masks, cum_masks = window_masks(cfg.window, dev)
    ctx = Context(cfg, model, readout, masks, cum_masks)
    z_train = torch.cat([model.compress(batch) for batch in part.x_train.split(2048)])
    z0, y_full = paired_inputs(z_train, x, ids, cfg.n_particles, cfg.sigma, spec["noise_seed"])
    identity = {"cell": folder.name, "ids": ids, "split_id": spec["split_id"], "cache_ids": spec["shared_cache"],
                "noise_seed": spec["noise_seed"], "iteration": args.iteration, "particle_noise": args.particle_noise,
                "official_sha256": hashlib.sha256(OFFICIAL.read_bytes()).hexdigest(), "tag": args.tag}
    result_dir = args.run_dir / "official" / digest(identity)
    result_dir.mkdir(parents=True, exist_ok=True)
    jobs = [(image_id, z0[i].cpu().numpy(), y_full[i].cpu().numpy(), cfg, args.iteration, args.particle_noise)
            for i, image_id in enumerate(ids) if not (result_dir / f"image-{image_id}.npz").exists()]
    t0 = time.perf_counter()
    if jobs:
        with mp.get_context("spawn").Pool(min(args.workers, len(jobs)), initializer=init_worker,
                                           initargs=(encoder_weights, cfg.n_d)) as pool:
            for image_id, particles, seconds in pool.imap_unordered(worker, jobs, chunksize=1):
                tmp = result_dir / f"image-{image_id}.tmp.npz"
                np.savez_compressed(tmp, particles=particles, seconds=seconds)
                tmp.replace(result_dir / f"image-{image_id}.npz")
    elapsed = time.perf_counter() - t0
    parts, seconds = [], []
    for i in ids:
        with np.load(result_dir / f"image-{i}.npz") as data:
            parts.append(torch.as_tensor(data["particles"], device=dev))
            seconds.append(float(data["seconds"]))
    parts = torch.stack(parts)
    res = {"cpu_seconds_per_image": seconds, "time": [sum(seconds) / len(ids) / cfg.n_steps] * cfg.n_steps}
    if spec["reference"]:
        classes = torch.cat([readout(z).argmax(-1) for z in z_train.split(2048)])
        ref = ReferenceBank(part.x_train, z_train, classes, masks, cfg.sigma,
                            n_projections=spec["projections"], projection_seed=spec["projection_seed"])
        steps = ref.steps(y_full)
    for k in range(cfg.n_steps):
        metrics = step_metrics(ctx, parts[:, k], x, truth)
        if spec["reference"]:
            ref_metrics = next(steps).prepare(cfg.n_particles).score(parts[:, k], readout(parts[:, k]).argmax(-1), truth)
            metrics.update(ref_metrics)
        for key, value in metrics.items():
            res.setdefault(key, []).append(value.mean().item())
    record = {**identity, "source_trial": folder.name, "official_otpf": res, "others_same_subset": others,
              "worker_wall_seconds_this_invocation": elapsed, "computed_this_invocation": len(jobs)}
    save_json(result_dir / "summary.json", record)
    print(f"官方 OTPF 配对摘要：{result_dir / 'summary.json'}")


if __name__ == "__main__":
    main()
