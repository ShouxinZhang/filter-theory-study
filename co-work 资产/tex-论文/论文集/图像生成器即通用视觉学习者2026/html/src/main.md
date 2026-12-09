---
title: 图像生成器即通用视觉学习者
lang: zh
macros: macros.tex
bib: refs.bib
bib_order: file
---

<header class="title">
<h1>图像生成器即通用视觉学习者[^1]</h1>
<p class="subtitle">Valentin Gabeur, Shangbang Long, Songyou Peng 等（Google DeepMind）[^2] · arXiv:2604.20329 (2026)</p>
</header>

<p class="h2">摘要</p>

*近期研究表明，图像与视频生成器展现出了零样本视觉理解行为，其方式令人联想到大语言模型（LLM）如何从生成式预训练中涌现出语言理解与推理能力。尽管人们长期猜想创造视觉内容的能力蕴含着理解视觉内容的能力，但迄今很少有工作证明通用图像生成器能够在多种不同的视觉任务上达到最先进的理解性能。本文证明，图像生成训练发挥着与 LLM 预训练类似的作用，能够使模型习得强大而通用的视觉表征，从而在多种视觉任务上取得**最先进（SOTA）**的性能。我们提出 Vision Banana，一个通过在原始训练数据与少量视觉任务数据的混合集上对 Nano Banana Pro（NBP）进行指令微调而构建的通用模型。通过将视觉任务的输出空间参数化为 RGB 图像，我们将感知任务无缝重构为图像生成。我们的通用模型 Vision Banana 在涵盖二维与三维理解的多种视觉任务上均取得了最先进的结果，超越或媲美零样本领域专家模型，包括在分割任务上超越 Segment Anything Model 3（SAM 3），以及在度量深度估计上超越 Depth Anything 系列。我们表明，这些结果可通过轻量级指令微调实现，且无需牺牲基座模型的图像生成能力。这些优异结果表明，图像生成预训练本身就是一名通用视觉学习者，同时也表明图像生成能够充当视觉任务的统一通用接口，正如文本生成在语言理解与推理中所扮演的角色一样。我们或许正在见证计算机视觉领域的一场重大范式转变，生成式视觉预训练将在构建兼顾生成与理解的视觉基础模型中占据核心地位。*

项目主页：[vision-banana.github.io](https://vision-banana.github.io)

<!--include 01_引言.md-->
<!--include 02_方法.md-->
<!--include 03_通用视觉模型评测.md-->
<!--include 04_讨论与致谢.md-->
<!--include 05_附录A_实例掩码多阶段聚类解析.md-->
<!--include 06_附录B_SA-Co_Gold详细定量评测.md-->
<!--include 07_附录C_实例分割定性分析.md-->
<!--include 08_附录D_图像生成与编辑能力.md-->
<!--include 99_审核与校勘附录.md-->
