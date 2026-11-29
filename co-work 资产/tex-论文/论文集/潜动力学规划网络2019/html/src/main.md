---
title: 从像素观测中学习用于规划的潜动力学
lang: zh
macros: macros.tex
bib: refs.bib
bib_order: file
---

<header class="title">
<h1>从像素观测中学习用于规划的潜动力学[^1]</h1>
<p class="subtitle">Danijar Hafner, Timothy Lillicrap, Ian Fischer, Ruben Villegas, David Ha, Honglak Lee, James Davidson[^2] · Proceedings of the 36th International Conference on Machine Learning (ICML), PMLR Vol. 97, pp. 2555–2565, 2019</p>
</header>

<p class="h2">摘要</p>

*在环境动力学已知的控制任务中，规划方法已取得了巨大成功。为了在未知环境中利用规划，智能体需要从与外界的交互中学习环境动力学。然而，学习足以满足规划精度要求的动力学模型一直是一项长期挑战，在基于图像的任务领域尤为如此。我们提出深度规划网络（Deep Planning Network, PlaNet），这是一种纯基于模型的智能体，能够直接从图像中学习环境动力学，并通过在潜空间中执行快速在线规划来选择动作。为实现高性能，动力学模型必须能够提前多个时间步精确预测奖励。我们通过一种同时包含确定性与随机性转移分量的潜动力学模型来解决这一问题。此外，我们提出了一种多步变分推断目标函数，并将其命名为潜空间多步前推（Latent Overshooting）。仅使用像素观测，我们的智能体即可求解包含接触动力学、部分可观测性与稀疏奖励的连续控制任务，其难度超越了以往借助学习模型进行规划所解决的任务。PlaNet 所需的交互回合数显著更少，且达到了接近、有时甚至高于强无模型算法的最终性能。*

<!--include 01_引言.md-->
<!--include 02_潜空间规划.md-->
<!--include 03_循环状态空间模型.md-->
<!--include 04_潜空间多步前推.md-->
<!--include 05_实验.md-->
<!--include 06_相关工作.md-->
<!--include 07_讨论.md-->
<!--include 08_附录A至J.md-->
<!--include 09_参考文献.md-->
<!--include 10_独立复现实验报告.md-->
<!--include 99_审核与校勘附录.md-->
