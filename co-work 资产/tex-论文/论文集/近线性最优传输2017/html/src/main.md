---
title: 基于交替矩阵缩放迭代的近线性时间最优输运近似算法
macros: macros.tex
bib: refs.bib
bib_order: file
---

<header class="title">
<h1>基于交替矩阵缩放迭代的近线性时间最优输运近似算法[^1]</h1>
<p class="subtitle">J. Altschuler · J. Weed · P. Rigollet[^2] · Advances in Neural Information Processing Systems (NeurIPS), Vol. 30, 2017 · arXiv:1705.09634v2</p>
</header>

<p class="h2">摘要</p>

*计算诸如搬土距离一类的最优输运距离，是机器学习、统计学与计算机视觉中的基础问题。尽管近年来已提出多种经验性能良好的算法，但一般的最优输运距离能否在近线性时间内获得近似仍属未知。本文证明，这一颇具挑战性的目标实际上可由熵正则化矩阵缩放距离实现。该结论依托于对交替矩阵缩放迭代的全新分析，而这一分析也直接启发了一种新的贪婪坐标下降算法，即贪婪行列缩放算法，且二者享有相同的理论保证。数值仿真表明，贪婪行列缩放算法在实际表现上显著优于经典的交替矩阵缩放算法。*

<!--include 01_引言.md-->
<!--include 02_近线性时间最优输运.md-->
<!--include 03_线性时间近似熵正则矩阵缩放投影.md-->
<!--include 04_定理1的证明.md-->
<!--include 05_实验结果.md-->
<!--include 06_附录A_省略的证明与补充实验.md-->
<!--include 99_审核与校勘附录.md-->
