"""附加官方入口的冻结、索引及计算接口合成核验。"""
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import numpy as np
import torch

import official_otpf as adapter
from latent_filter.config import Config
from latent_filter.nets import CompressRestore


class PairedOfficial(unittest.TestCase):
    def test_frozen_trial_arrays(self):
        with tempfile.TemporaryDirectory(dir=os.environ.get("PROTOCOL_TEST_TMP")) as tmp:
            root = Path(tmp)
            folder = root / "trials/test-main-real"
            folder.mkdir(parents=True)
            spec = {"stage": "test", "mode": "real", "count": 3, "method_specs": {"bpf": {}}}
            (folder / "spec.json").write_text(json.dumps(spec))
            (folder / "complete.json").write_text("{}")
            np.savez(folder / "batch-00000.npz", ids=np.array([800, 900]), labels=np.array([2, 3]),
                     bpf__acc=np.array([[0, 1], [1, 0]]))
            np.savez(folder / "batch-00002.npz", ids=np.array([550]), labels=np.array([5]), bpf__acc=np.array([[1, 1]]))
            with self.assertRaises(ValueError):
                adapter.frozen_comparison(root, None, 3)
            (root / "freeze.json").write_text("{}")
            result = adapter.frozen_comparison(root, folder.name, 3)
            self.assertEqual(result[2:4], ([800, 900, 550], [2, 3, 5]))
            np.testing.assert_allclose(result[4]["bpf"]["acc"], [2/3, 2/3])
            with self.assertRaises(ValueError):
                adapter.frozen_comparison(root, None, 4)

    def test_checkpoint_and_worker_interface(self):
        with tempfile.TemporaryDirectory(dir=os.environ.get("PROTOCOL_TEST_TMP")) as tmp:
            root = Path(tmp)
            (root / "checkpoints").mkdir()
            config = Config(n_d=3)
            encoder = CompressRestore(config.n_d)
            weights = encoder.state_dict()
            torch.save({"spec":{"stage":"encoder"},"content_id":"target","weights":weights},
                       root/"checkpoints/encoder-1.pt")
            retrieved = adapter.exact_weights(root, "encoder", "target")
            self.assertTrue(torch.equal(retrieved["enc.0.weight"], weights["enc.0.weight"]))
            artificial = root/"mock_official.py"
            artificial.write_text("import numpy as np\n"
                                  "def OT(x,y,z,params,model,h,a,b,noise,idx,w):\n"
                                  " assert y.shape[1:] == (16,49) and params['INPUT_DIM'] == [3,49]\n"
                                  " return np.repeat(z[:,None,:,:], y.shape[1]+1, axis=1)\n")
            with patch.object(adapter,"OFFICIAL",artificial):
                adapter.init_worker(retrieved,config.n_d)
                initial=np.arange(15,dtype=np.float32).reshape(5,3)
                image, particles, seconds = adapter.worker((532,initial,np.zeros(784,np.float32),config,1,.1))
                self.assertEqual(image,532)
                self.assertEqual(particles.shape,(16,5,3))
                np.testing.assert_array_equal(particles[-1],initial)


if __name__ == "__main__":
    unittest.main()
