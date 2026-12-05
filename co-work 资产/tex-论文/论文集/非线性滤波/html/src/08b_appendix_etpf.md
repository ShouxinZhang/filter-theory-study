# 集合输运粒子滤波的退化边界与大样本一致性 {#cw:app:etpf}

本附录给出{@cw:sec:algorithm-errors}所涉及的集合输运粒子滤波（ETPF）两项核心性质的数学陈述。以下结论的完整证明均已在 Lean 4（基于 Mathlib 库）中完成形式化编码与机器验证（对应随文代码库 `FilterFormalization.ETPF` 模块），此处略去证明。

沿用第 {@cw:sec:algorithms|n} 章记号：设时刻 $k$ 的预测粒子为 $\{x_k^{-,(i)}\}_{i=1}^{N}\subset\mathbb R^{n_x}$，归一化权重为 $\bm w_k^+\in\Delta_{N-1}$，可行耦合矩阵为 $\bm\Pi_k\in U(\bm w_k^+,\mathbf 1_N/N)$，$\mathcal Z_k$ 为本步重采样前的历史信息。

::: 命题 {#cw:prop:etpf-contraction} ETPF 重心更新的粒子收缩与单点塌缩
令列重心输出为 $x_k^{+,(j)}=N\sum_{i=1}^{N}\Pi_{k;ij}x_k^{-,(i)}$（$j=1,\dots,N$），则对任意 $j$ 有
$$
x_k^{+,(j)}\in\operatorname{conv}\bigl\{x_k^{-,(1)},\dots,x_k^{-,(N)}\bigr\},
$$
且输出样本方差不大于加权输入方差。特别地，若所有正权重预测粒子重合于同一点 $c\in\mathbb R^{n_x}$，则对任意可行耦合 $\bm\Pi_k\in U(\bm w_k^+,\mathbf 1_N/N)$ 均有 $x_k^{+,(j)}=c$（$j=1,\dots,N$），粒子集一步塌缩为单点。
:::

此外，在存在重复粒子的离散情形下（例如在 $0,1$ 两处各占一半重复粒子、观测后目标后验为 $0.9\delta_0+0.1\delta_1$），无论正则强度 $\varepsilon>0$ 如何选取，确定性列重心输出均无法随 $N\to\infty$ 弱收敛至目标后验。

::: 命题 {#cw:prop:etpf-sampling-consistency} 按耦合列独立抽样的大样本一致性
将确定性列重心替换为按列独立抽样：对每个槽位 $j=1,\dots,N$，在给定 $\mathcal Z_k$ 下独立地以概率 $N\Pi_{k;ij}$ 抽取 $x_k^{-,(i)}$ 作为输出粒子 $\tilde x_k^{+,(j)}$。当 $N\to\infty$ 时，只要加权输入分布 $\sum_{i=1}^{N}w_k^{+,(i)}\delta_{x_k^{-,(i)}}$ 依概率弱收敛至目标后验 $\nu$，按列独立抽样所得经验分布 $\frac1N\sum_{j=1}^{N}\delta_{\tilde x_k^{+,(j)}}$ 亦对任意有界连续函数依概率收敛至 $\nu$。
:::
