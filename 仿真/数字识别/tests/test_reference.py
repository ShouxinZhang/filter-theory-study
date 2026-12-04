"""CPU 上的枚举积分、两原子例、参考抽样及分块一致性核验。"""

import math
import torch

from latent_filter.reference import ReferenceBank


def test_reference():
    torch.set_num_threads(2)
    z = torch.tensor([[0.0], [2.0]], dtype=torch.float64)
    mu = torch.tensor([[0.0, 0.0], [1.0, 1.0]], dtype=z.dtype)
    labels = torch.tensor([0, 1])
    y = torch.tensor([[0.5 + math.log(3), 0.5], [0.5, 0.5]], dtype=z.dtype)
    bank = ReferenceBank(mu, z, labels, torch.eye(2), 1, n_classes=2, bank_chunk=1)
    step1, step2 = bank.steps(y)
    expected = torch.tensor([[0.25, 0.75], [0.5, 0.5]], dtype=z.dtype)
    for step in [step1, step2]:
        torch.testing.assert_close(step.weights, expected)
        torch.testing.assert_close(step.class_probs, expected)
        target = step.prepare(4, projection_chunk=9)
        # 第一个候选均为 0，W2²=0.75*4=3，第二个候选恰好等于参考。
        idx = torch.tensor([[0, 0, 0, 0], [0, 0, 1, 1]])
        metrics = target.score(z[idx], labels[idx], labels)
        torch.testing.assert_close(
            metrics["sw2"], torch.tensor([math.sqrt(3), 0], dtype=z.dtype), atol=2e-8, rtol=1e-10
        )
        torch.testing.assert_close(metrics["readout_tv"], torch.tensor([0.75, 0], dtype=z.dtype))
        torch.testing.assert_close(metrics["brier"], torch.tensor([0, 0.5], dtype=z.dtype))
        draws, classes = step.sample(20000, torch.Generator().manual_seed(769))
        torch.testing.assert_close(classes.double().mean(1), expected[:, 1], atol=0.012, rtol=0)
        assert torch.equal(draws[..., 0], 2 * classes)

    # 固定总体数据的小样本穷举：两张不同原图共享一个潜编码；按真实原图分别计算联合密度。
    gen = torch.Generator().manual_seed(85992)
    z = torch.randn((7, 3), generator=gen, dtype=torch.float64)
    z[0] = z[1]
    mu = torch.randn((7, 4), generator=gen, dtype=z.dtype)
    labels = torch.tensor([0, 0, 1, 1, 1, 2, 2])
    y = torch.randn((3, 4), generator=gen, dtype=z.dtype)
    masks = torch.tensor([[1, 0, 0, 1], [0, 1, 1, 0]])
    bank = ReferenceBank(mu, z, labels, masks, 0.4, n_classes=3, bank_chunk=2, n_projections=8)
    unchunked = ReferenceBank(mu, z, labels, masks, 0.4, n_classes=3, bank_chunk=17, n_projections=8)
    torch.testing.assert_close(bank.prior(3).weights, torch.full((3, 7), 1 / 7, dtype=z.dtype))
    for k, (step, whole) in enumerate(zip(bank.steps(y), unchunked.steps(y))):
        active = masks[: k + 1].sum(0).bool()
        logw = -(mu[None, :, active] - y[:, None, active]).square().sum(-1) / (0.4**2 * 2)
        w = logw.softmax(dim=1)
        torch.testing.assert_close(step.weights, w)
        torch.testing.assert_close(step.weights, whole.weights)
        torch.testing.assert_close(step.class_probs[:, 0], w[:, 0] + w[:, 1])
        for n in (1, 5):
            candidate = torch.randn((3, n, 3), generator=gen, dtype=z.dtype)
            target = step.prepare(n, projection_chunk=3)
            out = target.score(candidate, torch.randint(3, (3, n), generator=gen), labels[:3])
            for b in range(len(y)):
                # 独立积分算法：对每对区间直接计算交叠长度与距离平方。
                cost = 0.0
                for v in bank.directions.T:
                    vals, order = (z @ v).sort()
                    masses = w[b, order]
                    cdf = masses.cumsum(0)
                    p = (candidate[b] @ v).sort().values
                    for j in range(n):
                        length = (cdf.clamp(max=(j + 1) / n) - (cdf - masses).clamp(min=j / n)).clamp_min(0)
                        cost += (length * (vals - p[j]).square()).sum().item()
                assert abs(out["sw2"][b] - math.sqrt(cost / len(bank.directions.T))) < 1e-9
    print(
        "two atoms, duplicate encodings, empty prior, joint likelihood, chunking, sampling, weighted SW2 direct integration, TV and Brier passed"
    )


if __name__ == "__main__":
    test_reference()
