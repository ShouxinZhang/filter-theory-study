"""MNIST 分类与后验误差实验。按验证冻结、测试和汇总阶段续跑。"""

import argparse
from dataclasses import replace
from pathlib import Path
import torch
from latent_filter.config import Config, OUT
from latent_filter.design import check_freeze, formal, freeze
from latent_filter.protocol import load_partition, prepare_shared
from latent_filter.trial import run_cell


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--stage", choices=["select", "test", "report", "all", "a"], default="all")
    p.add_argument("--run-dir", "--out", type=Path, default=OUT / "revision")
    p.add_argument("--device", default="cuda" if torch.cuda.is_available() else "cpu")
    p.add_argument("--smoke", action="store_true", help="仅用验证集，在独立目录检查入口和度量")
    args = p.parse_args()
    out = args.run_dir.resolve()
    torch.set_num_threads(4)
    torch.set_float32_matmul_precision("high")
    cfg = Config()
    if args.smoke:
        out = out / "smoke"
        cfg = replace(cfg, ae_epochs=1, readout_epochs=1, n_particles=32, amort_seconds=1.0)
        part = load_partition(args.device, out)
        shared = prepare_shared(cfg, part, out, 0)
        run_cell(
            out,
            part,
            shared,
            cfg,
            stage="select",
            subset="validation",
            mode="real",
            train_seed=0,
            noise_seed=11,
            method_specs={k: {"method": k} for k in ("bpf", "amortized")},
            count=4,
            batch_size=2,
        )
        return
    if args.stage in ("all", "a", "select"):
        from latent_filter.selection import select

        part = load_partition(args.device, out)
        shared = prepare_shared(cfg, part, out, 0)
        selected = select(out, part, shared, cfg)
        freeze(out, part, cfg, selected, args.device)
        del shared, part
    if args.stage in ("all", "a", "test"):
        part = load_partition(args.device, out)
        frozen = check_freeze(out, part, cfg, args.device)
        del part
        part = load_partition(args.device, out, include_test=True)
        formal(out, part, cfg, frozen)
    if args.stage in ("all", "a", "report"):
        from latent_filter.reporting import build_report

        build_report(out)


if __name__ == "__main__":
    main()
