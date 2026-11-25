---
title: 无迹粒子滤波
lang: zh
macros: macros.tex
bib: refs.bib
bib_order: file
---

<header class="title">
<h1>无迹粒子滤波[^1]</h1>
<p class="subtitle">Rudolph van der Merwe, Arnaud Doucet, Nando de Freitas, Eric Wan[^2] · Advances in Neural Information Processing Systems 13 (NeurIPS 2000), pp. 584–590, 2000</p>
</header>

<p class="h2">摘要</p>

*本文提出一种基于序贯重要性抽样的新型粒子滤波算法，称为无迹粒子滤波（UPF）。该算法为每个粒子并行维护一个无迹滤波器，以此生成融合最新观测信息的重要性提议分布。由此构造的局部提议分布兼具两项核心优良性质：其一，它通过确定性对称采样点传播精确吸收最新量测数据，能够将粒子主动迁移至高似然区域；其二，它相较一阶局部线性化方法能够生成更准确且更宽的状态协方差估计，并天然支持重尾对称衰减控制，从而满足重要性权重有界的理论条件。我们在非平稳非线性非正态合成基准与高信噪比尖峰似然情景下开展了系统实验与理论收敛性分析。数值与理论结果一致表明，无迹粒子滤波在估计精度、提议支撑重叠度与权重稳定性上均显著优于标准自举粒子滤波、一阶线性化提议粒子滤波以及单滤波器无迹递推方法。该算法框架同时兼容低方差系统重采样与可选的平稳转移核扰动步。*

<!--include 01_引言与动态状态空间模型.md-->
<!--include 02_序贯重要性抽样与粒子滤波.md-->
<!--include 03_无迹粒子滤波算法与提议分布.md-->
<!--include 04_理论收敛性与重尾条件.md-->
<!--include 05_数值仿真与性能评估.md-->
<!--include 06_结论与参考文献.md-->
<!--include 99_审核与校勘附录.md-->
