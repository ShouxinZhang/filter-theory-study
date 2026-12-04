"""数字识别的配对输入、逐窗口对照及固定先验的在线累积对照。"""
from copy import copy
from dataclasses import replace
import hashlib

import torch
from torch import nn

from ..nets import BatchedMLP
from ..train import minimax_losses
from . import amortized, bpf, etpf, otpf_online


def _stream_seed(seed, image_id, stream):
    key = f"{int(seed)}/{int(image_id)}/{stream}".encode()
    return int.from_bytes(hashlib.blake2b(key, digest_size=8).digest(), "little") & ((1 << 63) - 1)


def paired_inputs(z_bank, obs_images, image_ids, n_particles, sigma, seed):
    """以稳定图像编号划分独立的粒子和观测噪声流；切批、换方法及换噪声模型仍可配对。"""
    if len(obs_images) != len(image_ids) or not len(obs_images) or not len(z_bank):
        raise ValueError("先验库和观测批必须非空，且每个观测须有对应的图像编号。")
    if n_particles < 1 or sigma < 0:
        raise ValueError("粒子数须为正，噪声标准差须非负。")
    if torch.is_tensor(image_ids):
        image_ids = image_ids.detach().cpu().tolist()
    # 在 CPU 上生成小批量索引和噪声，保证不同计算设备可使用相同的随机输入。
    rng = torch.Generator(device="cpu")
    indices = []
    noise = []
    for image_id in image_ids:
        rng.manual_seed(_stream_seed(seed, image_id, "initial"))
        indices.append(torch.randint(len(z_bank), (n_particles,), generator=rng))
        rng.manual_seed(_stream_seed(seed, image_id, "observation"))
        noise.append(torch.randn(obs_images.shape[1:], generator=rng, dtype=obs_images.dtype))
    z0 = z_bank[torch.stack(indices).to(z_bank.device)]
    y = obs_images + sigma * torch.stack(noise).to(obs_images.device)
    return z0, y


class _PrefixNet(nn.Module):
    """每张待评图独立的一对 MLP；逐步拟合时只提供当前已揭示的像素。"""

    def __init__(self, batch, d, n_visible, width, feat, output):
        super().__init__()
        self.obs = BatchedMLP(batch, [n_visible, width, feat])
        self.body = BatchedMLP(batch, [d + feat, width, width, output])

    def forward(self, z, feat):
        return self.body(torch.cat((z, feat), dim=-1))


@torch.enable_grad()
def _cumulative(ctx, z0, y_full, x_bank, z_bank):
    """每幅图、每个固定前缀从头训练。观测位置固定时，掩码、零填充可精确折入第一仿射层。

    有序的观测列由 mask 唯一决定，等价于 (m*y,m)；训练对和查询应用同一列选择。
    采样单位是训练图，不会用测试图的完整像或编码生成训练对。每次推断都从 z0 出发。
    """
    if x_bank is None or z_bank is None or len(x_bank) != len(z_bank) or not len(z_bank):
        raise ValueError("累积在线对照需要逐项配对的训练观测库和潜编码库。")
    if x_bank.shape[1:] != y_full.shape[1:] or z_bank.shape[1:] != z0.shape[2:]:
        raise ValueError("训练库和测试批的形状不匹配。")
    cfg = ctx.cfg
    batch, n, d = z0.shape
    width = cfg.online_hidden
    # 与离线 CondNet 相同的两段结构；在线宽度、学习率与训练预算须由验证集选定。
    feat = min(width, 128)
    for mask in ctx.cum_masks:
        visible = torch.nonzero(mask, as_tuple=True)[0]
        t_net = _PrefixNet(batch, d, len(visible), width, feat, d).to(z0.device)
        f_net = _PrefixNet(batch, d, len(visible), width, feat, 1).to(z0.device)
        opt_t = torch.optim.Adam(t_net.parameters(), lr=cfg.online_lr, betas=(0.5, 0.9))
        opt_f = torch.optim.Adam(f_net.parameters(), lr=cfg.online_lr, betas=(0.5, 0.9))
        for _ in range(cfg.online_iters):
            idx = torch.randint(len(z_bank), (batch, n), device=z0.device)
            target = z_bank[idx]
            prior = z_bank[torch.randint(len(z_bank), (batch, n), device=z0.device)]
            # 同一编号的原图（诊断模式为还原图）与目标编码配对，训练库仅索引可见列。
            simulated = x_bank[idx[..., None], visible]
            simulated = simulated + cfg.sigma * torch.randn_like(simulated)
            f_net.requires_grad_(False)
            check_features = f_net.obs(simulated).detach()
            for _ in range(cfg.online_inner):
                moved = t_net(prior, t_net.obs(simulated))
                cost = 0.5 * (moved - prior).square().sum(-1)
                loss_t = (cost - f_net(moved, check_features).squeeze(-1)).mean() * batch
                opt_t.zero_grad(set_to_none=True)
                loss_t.backward()
                opt_t.step()
            f_net.requires_grad_(True)
            with torch.no_grad():
                moved = t_net(prior, t_net.obs(simulated))
            # 复用离线训练的检验函数损失，仅更新本图对应批网络的参数。
            _, loss_f = minimax_losses(f_net, moved, target, prior, f_net.obs(simulated))
            opt_f.zero_grad(set_to_none=True)
            (loss_f * batch).backward()
            opt_f.step()
        with torch.no_grad():
            condition = t_net.obs(y_full[:, None, visible]).expand(batch, n, feat)
            result = t_net(z0, condition)
        yield result, {}


def run_method(name, ctx, z0, y_full, *, x_bank=None, z_bank=None, seed=0):
    """标准逐步生成器。每次 next 独享随机数状态，交错调用不同方法不会互相消耗随机数。"""
    if name == "bpf":
        steps = bpf.run(ctx, z0, y_full)
    elif name == "bpf_jitter":
        steps = bpf.run(ctx, z0, y_full, jitter=ctx.cfg.jitter)
    elif name == "etpf":
        steps = etpf.run(ctx, z0, y_full)
    elif name in ("otpf_pca", "otpf_raw", "otpf"):
        method_ctx = copy(ctx)
        q = 0 if name == "otpf_raw" else ctx.cfg.online_ypca
        if name == "otpf_pca" and q < 1:
            raise ValueError("PCA 对照须指定正的 online_ypca。")
        method_ctx.cfg = replace(ctx.cfg, online_ypca=q)
        steps = otpf_online.run(method_ctx, z0, y_full)
    elif name == "otpf_cumulative":
        steps = _cumulative(ctx, z0, y_full, x_bank, z_bank)
    elif name == "amortized":
        steps = amortized.run(ctx, z0, y_full)
    else:
        raise ValueError(f"未知滤波方法 {name!r}")

    device = z0.device
    cuda_devices = [device.index] if device.type == "cuda" else []
    # 逐步隔离随机状态；检验指标（包括参考采样）不会改变后续的滤波序列。
    try:
        for step in range(len(ctx.masks)):
            step_seed = _stream_seed(seed, step, "online")
            with torch.random.fork_rng(devices=cuda_devices):
                torch.random.default_generator.manual_seed(step_seed)
                if cuda_devices:
                    torch.cuda.default_generators[device.index].manual_seed(step_seed)
                with torch.inference_mode(False):
                    result = next(steps)
            yield result
    finally:
        steps.close()
