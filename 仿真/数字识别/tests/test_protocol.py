"""使用合成数据核验分区、测试集隔离、训练缓存和解码对照。"""
import json
import os
import tempfile
import unittest
from dataclasses import replace
from pathlib import Path
from unittest.mock import patch

import torch

from latent_filter import nets
from latent_filter.config import Config
from latent_filter.design import check_freeze, freeze
from latent_filter import protocol as impl


class FakeMNIST:
    opens = []

    def __init__(self, root, train, download):
        self.opens.append(train)
        n = 70 if train else 10000
        self.targets = torch.arange(n) % 10
        self.data = (torch.arange(n, dtype=torch.int32) % 255).to(torch.uint8).view(n, 1, 1).expand(n, 28, 28)


class TrainingProtocol(unittest.TestCase):
    def test_balanced_split_and_manifest(self):
        labels = torch.arange(73) % 10
        train, val, test = impl.partition_indices(labels, split_seed=7, n_val=18, n_test=2000)
        self.assertEqual(len(train) + len(val), len(labels))
        self.assertEqual(len(set(train.tolist()) & set(val.tolist())), 0)
        self.assertLessEqual((torch.bincount(labels[val]) - torch.bincount(labels) * len(val) / len(labels)).abs().max(), 1)
        self.assertEqual(len(set(test.tolist())), 2000)
        self.assertGreaterEqual(int(test.min()), 500)
        with tempfile.TemporaryDirectory(dir=os.environ.get("PROTOCOL_TEST_TMP")) as home, patch.object(impl, "MNIST", FakeMNIST):
            FakeMNIST.opens.clear()
            kwargs = dict(split_seed=13, n_test=8, n_val=11)
            first = impl.load_partition("cpu", home, **kwargs)
            second = impl.load_partition("cpu", home, include_test=True, **kwargs)
            self.assertEqual(FakeMNIST.opens, [True, True, False])
            self.assertIsNone(first.x_test)
            self.assertTrue(torch.equal(first.x_train, second.x_train))
            self.assertTrue(torch.equal(second.y_test, second.test_ids % 10))
            self.assertTrue(torch.equal(second.x_val[:, 0], (second.val_ids % 255).float() / 255))
            self.assertEqual(first.split_id, second.split_id)
            manifest = json.loads((Path(home) / "split_manifest.json").read_text())
            self.assertIn("10000", manifest["history"]["previous_full_test_exposure"])
            with self.assertRaises(ValueError):
                impl.load_partition("cpu", home, **{**kwargs, "split_seed": 14})

    def test_freeze_uses_locked_test_indices(self):
        # 小分区可以暴露误用旧配置字段或正式协议默认样本数的路径。
        selected = {"winners": {}, "scores": {"real": {}}}
        scores = selected["scores"]["real"]
        for seconds in (60, 120, 240):
            scores[str(seconds)] = dict(method="amortized", settings={"amort_seconds": seconds},
                                        median_sequence_seconds_per_image=0.01)
        for iterations in (10, 40):
            scores[str(iterations)] = dict(method="otpf_cumulative", settings={"online_iters": iterations},
                                           median_sequence_seconds_per_image=0.02 * iterations)
        with tempfile.TemporaryDirectory() as tmp, patch.object(impl, "MNIST", FakeMNIST):
            root = Path(tmp)
            part = impl.load_partition("cpu", root, n_val=11, n_test=10)
            (root / "selection.json").write_text(json.dumps(selected))
            freeze(root, part, Config(), selected, "cpu")
            record = check_freeze(root, part, Config(), "cpu")
            self.assertEqual(record["n_test"], len(part.test_ids))
            self.assertEqual(record["n_val"], len(part.val_ids))
            self.assertEqual(record["reference_count"], 10)

    def test_model_lineage_and_reuse(self):
        torch.set_num_threads(1)
        calls = {"encoder": 0, "readout": 0, "amortized": 0}
        observed_x = []

        def toy_encoder(cfg, x, log):
            calls["encoder"] += 1
            self.assertEqual(len(x), 59)
            return nets.CompressRestore(cfg.n_d)

        def toy_readout(cfg, z, labels, log):
            calls["readout"] += 1
            self.assertEqual(len(labels), 59)
            return nets.mlp([cfg.n_d, 256, 256, 10])

        def toy_amort(cfg, x, z, masks, log, seconds):
            calls["amortized"] += 1
            observed_x.append(x.detach().clone())
            return nets.CondNet(cfg.n_d, cfg.n_d)

        config = Config(ae_epochs=2, n_d=3, readout_epochs=2, amort_seconds=2)
        with tempfile.TemporaryDirectory(dir=os.environ.get("PROTOCOL_TEST_TMP")) as home, patch.object(impl, "MNIST", FakeMNIST), patch.object(impl.train, "train_compress_restore", toy_encoder), patch.object(impl.train, "train_readout", toy_readout), patch.object(impl.train, "train_amortized", toy_amort):
            part = impl.load_partition("cpu", home, n_val=11, n_test=10)
            before = torch.get_rng_state()
            shared = impl.prepare_shared(config, part, home, 13, log=lambda m: None)
            again = impl.prepare_shared(config, part, home, 13, log=lambda m: None)
            self.assertTrue(torch.equal(before, torch.get_rng_state()))
            self.assertTrue(torch.equal(again.z_train, shared.z_train))
            self.assertEqual(shared.cache_ids, again.cache_ids)
            self.assertEqual(shared.costs, again.costs)
            for mode in ["real", "decoded", "real", "decoded"]:
                impl.prepare_amortized(config, part, shared, home, 13, mode, log=lambda m: None)
            self.assertEqual(calls, {"encoder": 1, "readout": 1, "amortized": 2})
            self.assertTrue(torch.equal(observed_x[0], part.x_train))
            self.assertTrue(torch.allclose(observed_x[1], shared.model.restore(shared.z_train)))
            other = impl.prepare_shared(config, part, home, 14, log=lambda m: None)
            self.assertNotEqual(other.cache_ids["encoder"], shared.cache_ids["encoder"])
            self.assertEqual(calls["readout"], 2)
            cfg2 = replace(config, amort_seconds=1)
            impl.prepare_amortized(cfg2, part, shared, home, 13, "real", log=lambda m: None)
            self.assertEqual(calls["amortized"], 3)


if __name__ == "__main__":
    unittest.main()
