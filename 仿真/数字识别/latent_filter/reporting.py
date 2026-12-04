"""从逐图逐步的 .npz 分片生成分层汇总、配对差、服务成本与论文用矢量图。"""
import argparse
import csv
import hashlib
import json
import math
import subprocess
import sys
from collections import defaultdict
from dataclasses import dataclass
from pathlib import Path

import numpy as np


@dataclass(frozen=True, order=True)
class Setting:
    stage: str
    subset: str
    mode: str
    n_particles: int
    n_d: int
    variant: str

    @classmethod
    def from_spec(cls, spec):
        variant = spec.get("variant", "")
        if not isinstance(variant, str):
            variant = json.dumps(variant, sort_keys=True, ensure_ascii=False)
        return cls(str(spec["stage"]), str(spec["subset"]), str(spec["mode"]),
                   int(spec["n_particles"]), int(spec["n_d"]), variant)

    def caption(self):
        return " / ".join(str(v) for v in (self.stage, self.subset, self.mode,
                                           f"N={self.n_particles}", f"d={self.n_d}", self.variant) if v)


METRICS = ("acc", "brier", "sw2", "readout_tv", "seconds")


def _trial(specfile):
    spec = json.loads(specfile.read_text())
    arrays = defaultdict(list)
    ids = []
    if "count" in spec and not (specfile.parent / "complete.json").is_file():
        return spec, None, {}
    files = sorted(specfile.parent.glob("batch-*.npz"))
    keys = None
    for path in files:
        with np.load(path, allow_pickle=False) as batch:
            if keys is not None and keys != set(batch.files):
                raise ValueError(f"{path} 与同一单元的前序分片字段不同")
            keys = set(batch.files)
            batch_ids = batch["ids"]
            if batch_ids.ndim != 1:
                raise ValueError(f"{path} 图像编号需要是一维数组")
            ids.append(batch_ids)
            if "full_readout" in batch and "labels" in batch:
                arrays["full_readout", "acc"].append(
                    (batch["full_readout"] == batch["labels"]).astype(float).reshape(len(batch_ids), 1)
                )
            for key in batch.files:
                if "__" not in key:
                    continue
                method, metric = key.rsplit("__", 1)
                if metric not in METRICS:
                    continue
                value = batch[key]
                if value.ndim != 2 or len(value) != len(batch_ids):
                    raise ValueError(f"{path}/{key} 需要 [图像数, 观测步数]")
                arrays[(method, metric)].append(value)
    if not files:
        return spec, None, {}
    ids = np.concatenate(ids)
    if len(set(ids.tolist())) != len(ids):
        raise ValueError(f"{specfile} 有重复的测试图像编号")
    if spec.get("count", len(ids)) != len(ids):
        raise ValueError(f"{specfile} 分片总量与锁定规模不符")
    fingerprint = hashlib.sha256(json.dumps(ids.tolist(), sort_keys=True).encode()).hexdigest()[:16]
    if spec.get("ids_hash", fingerprint) != fingerprint:
        raise ValueError(f"{specfile} 分片图像编号与锁定哈希不符")
    expected = spec.get("image_ids")
    if expected is not None and set(ids.tolist()) != set(expected):
        raise ValueError(f"{specfile} 实际编号与锁定编号不符")
    order = np.argsort(ids)
    merged = {}
    for key, pieces in arrays.items():
        arr = np.concatenate(pieces)[order]
        if np.isnan(arr).all():
            continue
        if not np.isfinite(arr).all():
            raise ValueError(f"{specfile}/{key} 存在缺失或非有限的观测值")
        merged[key] = arr
    return spec, ids[order], merged


def _hierarchy(runs):
    """每次独立重训同权；within 为各重训内样本方差的平方平均根。"""
    by_training = defaultdict(list)
    for (training, noise), values in runs.items():
        by_training[training].append(values)
    train_avg = []
    noise_var = []
    for values in by_training.values():
        train_avg.append(np.mean(values, axis=0))
        if len(values) > 1:
            noise_var.append(np.var(values, axis=0, ddof=1))
    mean = np.mean(train_avg, axis=0)
    missing = np.full_like(mean, np.nan, dtype=float)
    between = np.std(train_avg, axis=0, ddof=1) if len(train_avg) > 1 else missing
    within = np.sqrt(np.mean(noise_var, axis=0)) if noise_var else missing
    counts = sorted(len(values) for values in by_training.values())
    return mean, between, within, len(train_avg), "/".join(map(str, counts))


def _summaries(runs):
    """同一组数据同时保留每步、末步和全步均值，耗时另保留每图总耗时。"""
    first = next(iter(runs.values()))
    steps = len(first)
    data = {key: np.r_[v, v.mean(), v.sum()] for key, v in runs.items()}
    mean, sd1, sd2, ntrain, noises = _hierarchy(data)
    labels = [str(i+1) for i in range(steps)] + ["步均", "合计"]
    return [(label, mean[i], sd1[i], sd2[i], ntrain, noises) for i, label in enumerate(labels)]


def _write_csv(path, rows):
    if not rows:
        return
    with path.open("w", encoding="utf-8", newline="") as dst:
        writer = csv.DictWriter(dst, fieldnames=list(rows[0]))
        writer.writeheader()
        for row in rows:
            writer.writerow({k: "" if isinstance(v, (float, np.floating)) and not np.isfinite(v)
                              else v for k,v in row.items()})


def _fmt(v, digits=4):
    return f"{v:.{digits}f}" if v is not None and np.isfinite(v) else "—"


def build_report(run_dir, out_dir=None):
    """返回 summary.md；验证、主测试、诊断和消融分别输出，不将不同索引池合并。"""
    root = Path(run_dir)
    out = Path(out_dir) if out_dir is not None else root / "report"
    files = sorted((root / "trials").glob("*/spec.json"))
    runs, costs, indexes = defaultdict(dict), {}, {}
    counts, used = {}, {}
    paired = defaultdict(dict)
    pending = []
    for specfile in files:
        spec, ids, arrays = _trial(specfile)
        if ids is None:
            pending.append(specfile.parent.name)
            continue
        setting = Setting.from_spec(spec)
        seed = (int(spec["train_seed"]), int(spec["noise_seed"]))
        if setting in indexes and not np.array_equal(indexes[setting], ids):
            raise ValueError(f"{setting} 包含不同评估编号；请使用不同 subset 或 variant")
        indexes[setting] = ids
        costs[(setting, seed)] = spec.get("costs", {})
        for (method, metric), values in arrays.items():
            key = setting, method, metric
            if seed in runs[key]:
                raise ValueError(f"重复的配置和种子 {key} {seed}")
            runs[key][seed] = values.mean(axis=0, dtype=np.float64)
            counts[key] = len(ids)
            # 两种差值都用本图本轮的同一观测。可复查摊销法的相对差距与参考抽样的误差尺度。
            for anchor in ("refdraw", "amortized"):
                ref = arrays.get((anchor, metric))
                if method in (anchor, "full_readout") or ref is None or metric == "seconds":
                    continue
                if values.shape != ref.shape:
                    raise ValueError(f"{specfile}/{method}/{anchor} 的逐图逐步维数不同")
                diffs = values - ref
                pkey = setting, method, anchor, metric
                paired[pkey][seed] = np.column_stack((diffs.mean(axis=1), diffs[:, -1]))
        used[specfile.parent.name] = [len(ids), sorted({m for m, _ in arrays})]
    if not runs:
        raise ValueError("缺少有结果的 trials/<cell>/batch-*.npz")
    out.mkdir(parents=True, exist_ok=True)
    stat_rows, paired_rows, cost_rows = [], [], []
    curves, lookup = {}, {}
    for (setting, method, metric), entries in sorted(runs.items()):
        rows = _summaries(entries)
        numeric = []
        for window, mean, between, within, ns, noise_counts in rows:
            if window == "合计" and metric != "seconds":
                continue
            stat_rows.append(dict(**vars(setting), method=method, metric=metric, window=window,
                                  n_image=counts[setting, method, metric], n_train=ns,
                                  noise_per_train=noise_counts, mean=mean, between_sd=between,
                                  within_sd=within))
            if window.isnumeric():
                numeric.append(mean)
            lookup[(setting, method, metric, window)] = mean
        curves[setting, method, metric] = numeric
    for (setting, method, anchor, metric), entries in sorted(paired.items()):
        # 首先沿相同图像配对，再在固定训练种子内平均噪声，最后对训练种子取平均。
        image_diffs, _, _, _, _ = _hierarchy(entries)
        run_means = {seed: values.mean(axis=0, dtype=np.float64) for seed, values in entries.items()}
        delta, between, within, ns, noise_counts = _hierarchy(run_means)
        for i, window in enumerate(("步均", "末步")):
            n = len(image_diffs)
            se = np.std(image_diffs[:, i], ddof=1) / math.sqrt(n) if n > 1 else np.nan
            paired_rows.append(dict(**vars(setting), method=method, anchor=anchor, metric=metric,
                                    window=window, n_image=n, n_train=ns, noise_per_train=noise_counts,
                                    mean_difference=delta[i], between_sd=between[i], within_sd=within[i],
                                    paired_image_se=se))
    for setting in sorted(indexes):
        methods = sorted(m for s,m,metric in runs if s == setting and metric == "seconds" and m != "refdraw")
        for method in methods:
            elapsed = runs[setting, method, "seconds"]
            common, extra, specific_cost = {}, {}, {}
            for seed in elapsed:
                rec = costs[setting, seed]
                if "encoder" in rec and "readout" in rec:
                    common[seed] = rec["encoder"] + rec["readout"]
                if "amortized" in rec:
                    extra[seed] = rec["amortized"]
                specific_cost[seed] = float(rec.get(method, 0.0))
            shared = float(_hierarchy(common)[0]) if common else np.nan
            amort = float(_hierarchy(extra)[0]) if extra else np.nan
            online = lookup[setting, method, "seconds", "合计"]
            amort_online = lookup.get((setting, "amortized", "seconds", "合计"), np.nan)
            crossing = np.nan
            if method != "amortized" and online > amort_online and np.isfinite(amort):
                crossing = math.ceil(amort / (online - amort_online))
            specific = float(_hierarchy(specific_cost)[0])
            cost_rows.append(dict(**vars(setting), method=method, shared_training_s=shared,
                                  method_training_s=specific, online_s_per_image=online,
                                  service_100_total_s=shared + specific + 100*online,
                                  service_2000_total_s=shared + specific + 2000*online,
                                  amortized_breakeven_images_vs_method=crossing))
    _write_csv(out / "metrics.csv", stat_rows)
    _write_csv(out / "paired.csv", paired_rows)
    _write_csv(out / "costs.csv", cost_rows)
    (out / "coverage.json").write_text(json.dumps({"included": used, "empty": pending}, ensure_ascii=False, indent=1))
    _write_md(out, curves, lookup, indexes, pending)
    _plot(out, curves, indexes)
    return out / "summary.md"


def _write_md(out, curves, lookup, indexes, pending):
    tool = Path(__file__).resolve().parents[3] / ".agents/skills/get-model-name/scripts/get_model_name.py"
    header = subprocess.check_output([sys.executable, str(tool), "--header"], text=True).strip().splitlines()
    lines = [*header, "", "# 数字识别的配对实验结果", "",
             "每个独立重训种子等权，种子内先平均观测与粒子重复，再跨重训平均。"
             "类别标签用于准确率及 Brier；读出 TV 与切片 Wasserstein 距离对应经验参考后验。"
             "缺项用破折号标出。", "",
             "逐步均值、重训之间和重训内评估种子的标准差见 metrics.csv。配对差为本方法减对照，见 paired.csv；"
             "其中 paired_image_se 为跨相同测试图像的配对均值标准误。仅一次独立重训时，重训间标准差为空。",
             "", "同一配置多种服务规模的总成本及摊销成本交点见 costs.csv。"
             "服务成本包含共享训练，交点计算中共同训练项抵消。", ""]
    for setting, ids in sorted(indexes.items()):
        lines.extend([f"## {setting.caption()}", "", f"配对图像数为 {len(ids)}。", "",
                      "| 方法 | 末步准确率 | 末步 Brier | 各步平均切片 W₂ | 各步平均读出 TV | 每图在线总秒数 |",
                      "|---|---:|---:|---:|---:|---:|"])
        methods = sorted({m for s,m,metric in curves if s == setting})
        for m in methods:
            vals = []
            for metric, window in (("acc",-1),("brier",-1),("sw2","步均"),
                                   ("readout_tv","步均"),("seconds","合计")):
                if (setting,m,metric) not in curves:
                    vals.append("—")
                else:
                    val = curves[setting,m,metric][-1] if window == -1 else lookup[setting,m,metric,window]
                    vals.append(_fmt(val))
            lines.append("| " + " | ".join([m, *vals])+" |")
        lines.append("")
    if pending:
        lines.extend(["尚无结果的单元为 " + "、".join(pending) + "。", ""])
    (out / "summary.md").write_text("\n".join(lines))


def _plot(out, curves, indexes):
    formal = [s for s in sorted(indexes) if s.subset in ("main", "reference", "diagnostic")]
    if not formal:
        return
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    from matplotlib.backends.backend_pdf import PdfPages
    with PdfPages(out / "curves.pdf") as pdf:
        for number, setting in enumerate(formal, start=1):
            fig, axes = plt.subplots(1, 3, figsize=(12.0, 4.4), layout="constrained")
            for ax, metric, title in zip(axes, ("acc","sw2","readout_tv"),
                                         ("Accuracy","Sliced Wasserstein-2","Readout TV")):
                series = sorted((m,v) for (s,m,key),v in curves.items() if s == setting and metric == key)
                for name, vals in series:
                    if name == "full_readout":
                        ax.axhline(vals[0], color="gray", ls="--", label=name)
                    else:
                        ax.plot(np.arange(1,len(vals)+1), vals, label=name)
                ax.set(title=title, xlabel="Observation step")
                if series:
                    ax.grid(alpha=0.2)
                else:
                    ax.set_visible(False)
            axes[0].legend(fontsize=7)
            fig.suptitle(f"{setting.subset} / {setting.mode} / N={setting.n_particles} / d={setting.n_d} / {setting.variant}")
            pdf.savefig(fig)
            fig.savefig(out / f"curves-{number:02d}.svg")
            plt.close(fig)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("run_dir", type=Path)
    parser.add_argument("--out", type=Path)
    args = parser.parse_args()
    print(build_report(args.run_dir, args.out))
