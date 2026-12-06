---
title: 基于熵正则化最优传输的可微粒子滤波
macros: macros.tex
bib: refs.bib
bib_order: file
---

<header class="title">
<h1>基于熵正则化最优传输的可微粒子滤波[^1]</h1>
<p class="subtitle">A. Corenflos, J. Thornton, G. Deligiannidis, A. Doucet[^2] · Proceedings of the 38th International Conference on Machine Learning (ICML), PMLR 139, pp. 2100–2111, July 2021（arXiv:2102.07850v3）</p>
</header>

<p class="h2">摘要</p>

*粒子滤波（PF）是用于非线性状态空间模型推断的一类成熟方法。重采样是粒子滤波的关键环节，也是获得低方差似然估计和状态估计所必需的步骤。然而，传统重采样方法会使基于粒子滤波的损失函数关于模型参数和粒子滤波参数不可微。在变分推断中，重采样还会导致基于粒子滤波的证据下界产生高方差梯度估计。借助最优传输思想，我们提出一种有原则依据的可微粒子滤波器，并给出其收敛性结果。最后，我们在多种应用中展示了这一新方法。*

<!--include 01_引言.md-->
<!--include 02_基于最优传输的重采样.md-->
<!--include 03_基于熵正则最优传输的可微重采样.md-->
<!--include 04_理论分析.md-->
<!--include 05_实验.md-->
<!--include 06_讨论与参考文献.md-->
<!--include 07_附录A_渐近证据下界梯度命题证明.md-->
<!--include 08_附录B至C_记号假设与定量界证明.md-->
<!--include 09_附录D_可微粒子滤波相合性证明.md-->
<!--include 10_附录E_补充实验与细节.md-->
<!--include 99_审核与校勘附录.md-->
