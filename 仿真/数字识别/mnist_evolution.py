"""从正式评估的首个参考批次重放粒子，只缓存通过分片校验的图像。"""
from dataclasses import replace
import json
from pathlib import Path

import numpy as np

STEPS = (6, 10, 16)
SLOTS = (0, 1, 2, 3)
METHODS = ("bpf", "bpf_jitter", "etpf", "otpf_pca", "amortized")
EXAMPLE_BATCH = "batch-00024.npz"
EXAMPLE_INDEX = 5


def replay(root, folder, spec, freeze):
    import torch
    from latent_filter.checkpoints import exact_weights
    from latent_filter.config import Config
    from latent_filter.evaluate import Context, classification_scores
    from latent_filter.filters.comparison import paired_inputs, run_method
    from latent_filter.nets import CompressRestore, CondNet, mlp
    from latent_filter.observe import window_masks
    from latent_filter.protocol import load_partition
    from latent_filter.trial import digest

    machine = freeze["runtime"]
    device = machine["device"]
    torch.set_num_threads(machine["threads"])
    torch.set_float32_matmul_precision(machine["matmul_precision"])
    cfg = Config(**spec["config"])
    part = load_partition(device, root, split_seed=freeze["split_seed"], n_val=freeze["n_val"],
                          n_test=freeze["n_test"], include_test=True)
    if part.split_id != spec["split_id"] or part.split_id != freeze["split_id"]:
        raise ValueError("冻结分区与测试单元不匹配")
    weights = {**spec["shared_cache"], **spec["amortized_models"]}

    def load(stage, model):
        model.load_state_dict(exact_weights(root, stage, weights[stage], verify=True))
        return model.to(device).eval().requires_grad_(False)

    encoder = load("encoder", CompressRestore(cfg.n_d))
    readout = load("readout", mlp([cfg.n_d, 256, 256, 10]))
    transport = load("amortized", CondNet(cfg.n_d, cfg.n_d))
    masks, cumulative = window_masks(cfg.window, device)
    idx = EXAMPLE_INDEX
    with np.load(folder / EXAMPLE_BATCH) as archived:
        ids = torch.from_numpy(archived["ids"])
        positions = {value: i for i, value in enumerate(part.test_ids.tolist())}
        batch = [positions[value] for value in ids.tolist()]
        truth = part.y_test[batch]
        np.testing.assert_array_equal(truth.cpu().numpy(), archived["labels"])
        with torch.no_grad():
            bank = torch.cat([encoder.compress(x) for x in part.x_train.split(2048)])
            initial, noisy = paired_inputs(bank, part.x_test[batch], ids, cfg.n_particles,
                                           cfg.sigma, spec["noise_seed"])
        seed = int(digest([spec["noise_seed"], ids.tolist()])[:12], 16)
        out = dict(image_id=ids[idx].item(), digit=truth[idx].item(), noisy=noisy[idx].cpu().reshape(28, 28).numpy(),
                   masks=cumulative[[k - 1 for k in STEPS]].cpu().reshape(-1, 28, 28).bool().numpy())
        for method in METHODS:
            settings = spec["method_specs"][method]["settings"]
            ctx = Context(replace(cfg, **settings), encoder, readout, masks, cumulative, transport)
            frames = []
            for k, (z, _) in enumerate(run_method(method, ctx, initial, noisy, seed=seed), start=1):
                if k in STEPS:
                    with torch.no_grad():
                        votes = readout(z).argmax(-1)
                        probs = torch.nn.functional.one_hot(votes, 10).float().mean(1)
                        for metric, values in classification_scores(probs, truth).items():
                            np.testing.assert_allclose(values.cpu().numpy(), archived[f"{method}__{metric}"][:, k-1],
                                                       rtol=0, atol=1e-6, err_msg=f"{method} 第 {k} 步 {metric}")
                        frames.append(encoder.restore(z[idx, list(SLOTS)]).cpu().reshape(-1, 28, 28).numpy())
            out[method] = np.stack(frames)
    return out


def reference_trial(root, freeze):
    cfg = freeze["config"]
    pattern = (f'test-reference-real-d{cfg["n_d"]}-n{cfg["n_particles"]}-'
               f't{freeze["train_seeds"][0]}-s{freeze["noise_seeds"][0]}-*')
    folder, = [p for p in (root / "trials").glob(pattern) if (p / "complete.json").is_file()]
    return folder


def example_identity(folder):
    with np.load(folder / EXAMPLE_BATCH) as batch:
        return int(batch["ids"][EXAMPLE_INDEX]), int(batch["labels"][EXAMPLE_INDEX])


def evolution_data(root, freeze):
    """按测试单元与取样参数命名；后续重绘可在没有 GPU 的环境读取。"""
    import hashlib
    from tempfile import NamedTemporaryFile

    folder = reference_trial(root, freeze)
    spec = json.loads((folder / "spec.json").read_text())
    identity = [spec, EXAMPLE_BATCH, EXAMPLE_INDEX, STEPS, SLOTS, METHODS,
                hashlib.sha256((folder / EXAMPLE_BATCH).read_bytes()).hexdigest()]
    key = hashlib.sha256(json.dumps(identity, sort_keys=True).encode()).hexdigest()[:16]
    path = root / "report" / f"particle-evolution-{key}.npz"
    if not path.exists():
        values = replay(root, folder, spec, freeze)
        with NamedTemporaryFile(dir=path.parent, suffix=".npz", delete=False) as tmp:
            try:
                np.savez_compressed(tmp, **values)
                tmp.close()
                Path(tmp.name).replace(path)
            finally:
                Path(tmp.name).unlink(missing_ok=True)
    with np.load(path) as arrays:
        return dict(arrays)
