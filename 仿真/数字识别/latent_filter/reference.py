"""原图或解码观测模型下，有限经验先验的精确后验及配对粒子误差。"""
from dataclasses import dataclass

import torch


class ReferenceBank:
    """训练原子、各窗口的生成均值，以及所有实验共用的切片方向。"""

    @torch.no_grad()
    def __init__(self, observation_bank, z_train, readout_classes, masks, sigma, *,
                 n_projections=64, projection_seed=0, n_classes=10, bank_chunk=4096):
        if sigma <= 0 or n_projections < 1 or bank_chunk < 1:
            raise ValueError("sigma、投影数和原子分块大小须为正")
        m, d = z_train.shape
        if (m == 0 or observation_bank.ndim != 2 or len(observation_bank) != m
                or masks.ndim != 2 or masks.shape[1] != observation_bank.shape[1]
                or readout_classes.shape != (m,)):
            raise ValueError("观测均值、潜编码、类别与窗口的形状不匹配")
        if (masks.bool().sum(0) > 1).any():
            raise ValueError("共享带噪全图仅支持互不重叠的观测窗口")
        self.z = z_train.detach()
        self.classes = readout_classes.to(device=self.z.device, dtype=torch.long)
        self.n_classes = n_classes
        self.sigma = sigma
        self.bank_chunk = bank_chunk
        self.windows = []
        # 每个窗口固定，缓存图像像素的连续布局，避免每批测试图都切全部训练图。
        for mask in masks:
            pixels = mask.bool().nonzero(as_tuple=True)[0]
            x = observation_bank.index_select(1, pixels).to(torch.float64)
            self.windows.append((pixels, x, x.square().sum(1)))

        generator = torch.Generator(device="cpu").manual_seed(projection_seed)
        directions = torch.randn(d, n_projections, generator=generator, dtype=torch.float64)
        self.directions = (directions / directions.norm(dim=0)).to(self.z.device)
        self.projections = (self.z.double() @ self.directions).T.contiguous()
        self.sorted_values, self.order = self.projections.sort(dim=-1)
        self.mean_projection_square = self.projections.square().mean(0)

    def prior(self, batch_size=1):
        weights = torch.full((batch_size, len(self.z)), 1 / len(self.z),
                             device=self.z.device, dtype=torch.float64)
        return ReferenceStep(self, weights)

    @torch.no_grad()
    def steps(self, y_full):
        """每次调用只对应一个测试批次，依次产生累积条件分布。选用哪种观测模型由构造时传入的 observation_bank 决定。"""
        scores = torch.zeros((len(y_full), len(self.z)), device=self.z.device, dtype=torch.float64)
        for pixels, x, xnorm in self.windows:
            obs = y_full.index_select(1, pixels).double()
            for start in range(0, len(self.z), self.bank_chunk):
                sl = slice(start, start + self.bank_chunk)
                # 省去各原子共有的 ||y||² 项。双精度内积不受环境中的 TF32 设置影响。
                scores[:, sl].add_((obs @ x[sl].T - 0.5 * xnorm[sl]) / self.sigma ** 2)
            yield ReferenceStep(self, torch.softmax(scores, dim=1))


class ReferenceStep:
    """给定某个测试批次和观测步的精确归一化权重。重复编码自然共享其质量。"""

    def __init__(self, bank, weights):
        self.bank = bank
        self.weights = weights
        indices = bank.classes.expand(len(weights), -1)
        self.class_probs = weights.new_zeros(len(weights), bank.n_classes)
        self.class_probs.scatter_add_(1, indices, weights)

    @torch.no_grad()
    def sample(self, n_particles, generator=None):
        """各图独立依权重有放回采样，generator 与 bank 位于同一设备。"""
        idx = torch.multinomial(self.weights, n_particles, replacement=True, generator=generator)
        return self.bank.z[idx], self.bank.classes[idx]

    @torch.no_grad()
    def prepare(self, n_particles, *, projection_chunk=16):
        """只需对每个粒子数准备一次；同一步的每种候选方法共用量化区间积分。"""
        if n_particles < 1 or projection_chunk < 1:
            raise ValueError("粒子数和投影分块大小须为正")
        bank = self.bank
        means = self.weights.new_empty(len(self.weights), len(bank.directions.T), n_particles)
        for row, w in enumerate(self.weights):
            # 小于浮点可表示范围的质量已为精确零，只排序实际有非零贡献的支撑。
            active = w.nonzero(as_tuple=True)[0]
            sparse = len(active) < len(w) // 8
            for start in range(0, len(bank.projections), projection_chunk):
                sl = slice(start, start + projection_chunk)
                if sparse:
                    proj, order = bank.projections[sl][:, active].sort(-1)
                    mass = w[active][order]
                else:
                    proj, mass = bank.sorted_values[sl], w[bank.order[sl]]
                means[row, sl] = _quantile_bin_means(proj, mass, n_particles)
        second_moment = self.weights @ bank.mean_projection_square
        return ReferenceTarget(bank.directions, means, second_moment, self.class_probs)


def _quantile_bin_means(values, weights, n):
    """各方向上的 n∫Q(t)dt，积分区间依次为等宽的 n 个分位区间。"""
    cdf = weights.cumsum(-1)
    moment = (weights * values).cumsum(-1)
    if n == 1:
        return moment[:, -1:] / cdf[:, -1:]
    # 在等权候选粒子的分位边界评价参考分位函数的原函数，区间内用精确的分段线性插值。
    edges = torch.arange(1, n, device=values.device, dtype=values.dtype) / n
    total = cdf[:, -1:]
    points = (total * edges).contiguous()
    idx = torch.searchsorted(cdf, points).clamp_max(values.size(1) - 1)
    area = moment.gather(1, idx) - (cdf.gather(1, idx) - points) * values.gather(1, idx)
    integral = torch.cat((torch.zeros_like(total), area, moment[:, -1:]), dim=1)
    return integral.diff() * (n / total)


@dataclass
class ReferenceTarget:
    directions: torch.Tensor
    quantile_means: torch.Tensor  # [B, P, N]
    second_moment: torch.Tensor   # [B]，平均投影二阶矩
    class_probs: torch.Tensor

    @torch.no_grad()
    def score(self, z_particles, particle_classes, labels):
        """返回逐图的 SW2、对参考读出概率的 TV，以及对实际标签的 Brier 和准确率。"""
        if z_particles.shape[:2] != (len(self.class_probs), self.quantile_means.size(2)):
            raise ValueError("候选批次或粒子数与参考目标不匹配")
        projected = (z_particles.double() @ self.directions).transpose(1, 2).sort(-1).values
        # 等权分位函数在各个积分区间恒定，所以乘积项可用参考分位区间均值精确计算。
        w2square = self.second_moment + (projected * (projected - 2 * self.quantile_means)).mean((1, 2))
        counts = torch.zeros_like(self.class_probs)
        counts.scatter_add_(1, particle_classes.long(), torch.ones_like(particle_classes, dtype=counts.dtype))
        probs = counts / z_particles.size(1)
        truths = torch.nn.functional.one_hot(labels.long(), counts.size(1))
        return {
            "sw2": w2square.clamp_min(0).sqrt(),
            "readout_tv": (probs - self.class_probs).abs().sum(-1) / 2,
            "brier": (probs - truths).square().sum(-1),
            "acc": (probs.argmax(-1) == labels).double(),
        }
