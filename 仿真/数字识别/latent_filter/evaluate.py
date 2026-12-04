"""评估：在同一批初始粒子与同一批观测噪声上运行各方法，逐步统计指标。"""
import torch


class Context:
    """各滤波器共用的只读环境。"""

    def __init__(self, cfg, model, readout, masks, cum_masks, t_net=None):
        self.cfg, self.model, self.readout = cfg, model, readout
        self.masks, self.cum_masks, self.t_net = masks, cum_masks, t_net


def make_inputs(cfg, z_train, x_test, seed):
    """固定随机种子，生成初始粒子（先验样本）与带噪完整图像，供所有方法共用。"""
    g = torch.Generator(device=x_test.device).manual_seed(seed)
    idx = torch.randint(len(z_train), (len(x_test), cfg.n_particles), generator=g, device=x_test.device)
    noise = torch.randn(x_test.shape, generator=g, device=x_test.device)
    return z_train[idx], x_test + cfg.sigma * noise


def classification_scores(probs, labels):
    """从读出概率评估真实标签。argmax 在并列时返回最小类别编号。"""
    target = torch.nn.functional.one_hot(labels.long(), probs.size(-1))
    return {
        "acc": (probs.argmax(-1) == labels).to(probs.dtype),
        "brier": (probs - target).square().sum(-1),
    }


@torch.no_grad()
def step_metrics(ctx, z, x, labels):
    """单步指标，按图像给出，形状均为 [B]。"""
    votes = torch.nn.functional.one_hot(ctx.readout(z).argmax(-1), 10).float().mean(1)   # 类别后验的粒子近似
    return {
        **classification_scores(votes, labels),
        "p_true": votes.gather(1, labels[:, None]).squeeze(1),
        "mse": (ctx.model.restore(z).mean(1) - x).square().mean(-1),     # 还原均值的像素均方误差
        "spread": z.var(1).mean(-1).sqrt(),                              # 粒子在潜空间中的离散程度
    }
