---
title: 面向部分已知动力学的神经辅助线性滤波
lang: zh
macros: macros.tex
bib: refs.bib
bib_order: file
---

<header class="title">
<h1>面向部分已知动力学的神经辅助线性滤波[^1]</h1>
<p class="subtitle">Guy Revach, Nir Shlezinger, Xiaoyong Ni, Adrià López Escoriza, Ruud J. G. van Sloun, Yonina C. Eldar[^2] · IEEE Transactions on Signal Processing, Vol. 70, pp. 1532–1547, 2022</p>
</header>

<p class="h2">摘要</p>

*实时估计动力系统的隐含状态是统计信号处理与控制工程的基础任务。对于完全已知且服从加性正态白噪声的线性状态空间模型，经典线性递归滤波是低复杂度的最小均方误差最优解；但在实际工程中，底层动力学的全局线性性与噪声统计的精确先验往往难以满足。本文系统重建并校订面向部分已知非线性动力学的神经辅助线性滤波混合框架[^3]：完整保留名义一阶矩状态预测 $\hat{\bm{x}}_k^- = \bm{f}(\hat{\bm{x}}_{k-1}^+)$、先验观测预测 $\hat{\bm{y}}_k^- = \bm{h}(\hat{\bm{x}}_k^-)$ 与线性新息更新 $\hat{\bm{x}}_k^+ = \hat{\bm{x}}_k^- + \mathcal{K}_k(\bm{\Theta})\Delta\bm{y}_k$ 的经典递推骨架，仅将对未知噪声协方差 $\bm{Q}, \bm{R}$、局部偏导线性化及在线矩阵求逆依赖最深的滤波增益矩阵计算模块替换为以四类二阶差分特征 $\{\Delta\tilde{\bm{y}}_k, \Delta\bm{y}_k, \Delta\tilde{\bm{x}}_{k-1}, \Delta\hat{\bm{x}}_{k-1}\}$ 为输入的紧凑门控循环神经网络，从而无需先验噪声协方差即可通过端到端状态均方误差时间反向传播学习时变增益。全文严格核验并梳理了原论文在线性系统、合成非线性系统、三维强非线性对流混沌系统与真实移动机器人里程计定位上的实证结论，并通过三项纯标准库确定性数值复现基准定量证实：该混合框架在未知 $\bm{Q}, \bm{R}$ 的 $[-10, 30]\,\mathrm{dB}$ 多信噪比区间平均仅距理论最优下界 $0.153\,\mathrm{dB}$，在 $\Delta\theta \in [0^\circ, 25^\circ]$ 动力学旋转角失配下较失配一阶线性化滤波降低误差达 $4.91\text{–}13.21\,\mathrm{dB}$，并在三维强非线性对流混沌系统上以少 $11.52\times$ 的参数量实现短视界训练向 $10\times$ 长序列外推的零发散稳健追踪。*

<!--include 01_引言与问题背景.md-->
<!--include 02_状态空间模型与模型驱动滤波基础.md-->
<!--include 03_神经辅助线性滤波架构与端到端训练.md-->
<!--include 04_原论文实验综述与确定性数值复现.md-->
<!--include 05_讨论、结论与参考文献.md-->
<!--include 99_审核与校勘附录.md-->
