# 算法分析 {#cw:sec:algorithms}
在第 2 章测度输运、流形拟合与条件后验理论的基础上，本章组装具体的递推滤波算法并开展误差与机制分析：先给出基于似然权重的自举粒子滤波（BPF）与集合输运粒子滤波（ETPF），建立均方误差四项正交分解并证明零过程噪声下的单点贫化性质；再给出潜空间静态摊销条件输运粒子滤波算法，并与加权更新及逐步在线条件输运更新对比支撑集几何、误差传播及在线计算开销。

对于前两节的加权粒子方法，输入观测序列记为 $y_{1:T}=(y_1,\dots,y_T)^{\mathrm T}$，其中 $y_k$ 是时刻 $k$ 实际获得的观测值，$T$ 是总时间步数。已知状态转移模型 $f$、过程噪声分布 $\mathbb P_{N_x}$ 与观测条件密度 $p_{Y_k\mid X_k}(y\mid x)$；收到 $y_k$ 后定义似然函数
$$
 g_k(x):=p_{Y_k\mid X_k}(y_k\mid x).
$$
两种算法都从初始密度 $p(x_0)$ 采样，每轮依次预测粒子，用当前观测更新权重，再生成供下一轮使用的等权粒子。假设每轮的粒子似然总和有限且严格为正。

**初始化与第一次迭代** 第一次观测到达时，精确的预测与更新为
$$ {#cw:eq:algorithm-first-bayes}
\begin{aligned}
&p(x_1)=\int_{\mathcal S_X} p(x_1\mid x_0)p(x_0)\,\mathrm dv_X(x_0),\\
&p(x_1\mid y_1)=\frac{g_1(x_1)p(x_1)}{\displaystyle\int_{\mathcal S_X} g_1(x')p(x')\,\mathrm dv_X(x')}.
\end{aligned}
$$
对应的粒子近似是
$$ {#cw:eq:algorithm-first-particles}
\begin{aligned}
&x_0^{+,(i)}\sim p(x_0),\;n_{x,1}^{(i)}\sim\mathbb P_{N_x},\;x_1^{-,(i)}=f(x_0^{+,(i)},n_{x,1}^{(i)}),\\
&w_1^{+,(i)}=\frac{g_1(x_1^{-,(i)})}{\sum_jg_1(x_1^{-,(j)})},\;
\hat{\mathbb P}_{N,\bm w_1^+;X_1}^+=\sum_iw_1^{+,(i)}\delta_{x_1^{-,(i)}}\approx\mathbb P_{X_1\mid Y_1=y_1}.
\end{aligned}
$$
随后 BPF 按权重随机复制粒子，ETPF 通过最优输运取重心，所得 $x_1^{+,(i)}$ 均作为第二轮预测的输入。

## 自举粒子滤波 {#cw:sec:alg-bpf}
基本 BPF 采用转移先验提议与独立重采样，即 Gordon 等[@gordon1993novel]的预测与抽样更新。给定权重后，每个新粒子独立选取一个旧粒子，第 $i$ 个旧粒子被选中的概率为 $w_k^{+,(i)}$；复制次数因此服从多项分布。

{@cw:alg:bpf} 的权重更新由 Bayes 公式得到；重采样只改变粒子的位置及复制次数；每轮总是从等权粒子开始（亦即，总是暴力重采样而不考虑有效粒子数）。

**间隔观测** 若只在 $\mathcal O\subseteq\{1,\dots,T\}$ 提供观测，输入改为带时刻的观测记录 $\{(k,y_k):k\in\mathcal O\}$。在 $k\notin\mathcal O$ 时，两种算法均只执行预测，令 $x_k^{+,(i)}=x_k^{-,(i)}$，输出 $\hat x_k=N^{-1}\sum_i x_k^{-,(i)}$，然后进入下一时刻。每隔 $m$ 步观测对应 $\mathcal O=\{m,2m,\dots\}\cap\{1,\dots,T\}$。
<figure class="alg" data-label="cw:alg:bpf" data-tex="algs/bpf.tex">
<figcaption>BPF 预测与似然加权及独立重采样</figcaption>
<!--TEX-->
</figure>

## 集合输运粒子滤波 {#cw:sec:alg-etpf}
Reich 的原始 ETPF[@reich2013nonparametric]共享 BPF 的预测与权重更新，通过离散最优输运替换随机重采样。令 $\bm a=\bm w_k^+$，$\bm b=\mathbf1_N/N$，$C_{ij}=\|x_k^{-,(i)}-x_k^{-,(j)}\|^2$，求解线性规划
$$ {#cw:eq:algorithm-etpf-original}
\bm\Pi_k\in\operatorname*{argmin}_{\bm\Pi\in U(\bm a,\bm b)}\langle\bm\Pi\mid\bm C\rangle.
$$
目标槽位 $j$ 的参考位置为 $x_k^{-,(j)}$。由于列和为 $1/N$，$N\Pi_{k;ij}$ 是该槽位对应的条件权重，新粒子取其加权平均。

<figure class="alg" data-label="cw:alg:etpf" data-tex="algs/etpf.tex">
<figcaption>ETPF 最优输运与重心变换</figcaption>
<!--TEX-->
</figure>

**熵正则化版本与基本 Sinkhorn 迭代** 使用{@cw:eq:regularized-matrix} 的熵正则化问题[@cuturi2013sinkhorn]近似上述线性规划，将{@cw:alg:etpf} 中的耦合求解替换为{@cw:alg:sinkhorn-basic}，再执行相同的重心变换。固定 $\varepsilon>0$ 时得到的是正则化 ETPF，与原始 ETPF 的输运目标有所不同。达到迭代上限时仍可返回近似耦合，其边际误差由 $r$ 表示。

<figure class="alg" data-label="cw:alg:sinkhorn-basic" data-tex="algs/sinkhorn-basic.tex">
<figcaption>求解正则化耦合的基本 Sinkhorn 迭代</figcaption>
<!--TEX-->
</figure>

<!--tex-file: sections/completed_work/algorithms/error_analysis.tex-->

## 均方误差的四项分解 {#cw:sec:algorithm-errors}
令 $\mathcal H=L^2(\Omega,\mathcal F,\mathbb P;\mathbb R^{n_x})$，概率空间包含真实系统与算法随机性。
记 $\mathcal Y_k\leqslant\mathcal H$ 为所有关于 $\sigma(Y_{1:k})$ 可测的随机变量构成的闭子空间，
$\mathscr P_{\mathcal Y_k}X_k$ 是利用全部历史观测的最优均方估计。
本节将粒子矩阵 $X_k^\pm$（其第 $i$ 列记为随机向量 $X_k^{\pm,(i)}$）与权重向量 $\bm w_k^+$ 均视为 $(\Omega,\mathcal F,\mathbb P)$ 上的随机变量，记 $\hat X_k=X_k^+\mathbf1_N/N$ 为重采样后均值；{@cw:alg:bpf} 与 {@cw:alg:etpf|n} 的在线输出 $X_k^-\bm w_k^+$ 是重采样前的加权均值。

::: 定理 {#cw:thm:four-errors} 四项误差分解
假设所涉及随机变量平方可积，算法随机源与真实系统独立。
对每步使用新的随机数进行多项重采样的 BPF，或满足精确边际约束的 ETPF，有
$$ {#cw:eq:four-errors}
\begin{aligned}
&\|X_k-\hat X_k\|_{\mathcal H}^2\\
= &\underbrace{\|\mathscr P_{\mathcal Y_k}^{\perp}X_k\|_{\mathcal H}^2}_{\text{不可约 Bayes 误差}}
+\underbrace{\|\mathscr P_{\mathcal Y_k}(X_k-X_k^-\bm w_k^+)\|_{\mathcal H}^2}_{\text{算法偏差平方}}\\
&+\underbrace{\|\mathscr P_{\mathcal Y_k}^{\perp}(X_k^-\bm w_k^+)\|_{\mathcal H}^2}_{\text{算法随机波动}}
+\underbrace{\|X_k^-\bm w_k^+-\hat X_k\|_{\mathcal H}^2}_{\text{当前重采样扰动}}.
\end{aligned}
$$
:::
::: 证明
令 $\mathcal Z_k\leqslant\mathcal H$ 为截至当前的观测 $Y_{1:k}$ 与本步重采样前全部算法随机源生成的闭子空间；加权均值 $X_k^-\bm w_k^+$ 对相应的 $\sigma$ 代数可测，属于该子空间。
随机源独立性给出 $\mathscr P_{\mathcal Z_k}X_k=\mathscr P_{\mathcal Y_k}X_k$；
重采样的条件无偏性给出 $\mathscr P_{\mathcal Z_k}\hat X_k=X_k^-\bm w_k^+$，ETPF 则逐次精确相等。
当前重采样使用新的独立随机数，故其扰动与 $X_k$ 及 $\mathcal Z_k$ 正交。
:::

多项重采样 BPF 的最后一项可以直接计算：
$$ {#cw:eq:bpf-resampling-error}
\|X_k^-\bm w_k^+-\hat X_k\|_{\mathcal H}^2
=\frac1N\sum_{i=1}^N\left\|\sqrt{w_k^{+,(i)}}\bigl(X_k^{-,(i)}-X_k^-\bm w_k^+\bigr)\right\|_{\mathcal H}^2.
$$
ETPF 由 $\bm\Pi_k\mathbf1_N=\bm w_k^+$ 得到
$X_k^+\mathbf1_N/N=X_k^-\bm\Pi_k\mathbf1_N=X_k^-\bm w_k^+$，因此最后一项为零。

不过，质心守恒并不能消除算法偏差与随机波动；有限次 Sinkhorn 迭代的边际残差也可能破坏精确守恒。因而实际数值结果会与理想计算有所不同。

::: 命题 {#cw:prop:bpf-impoverishment} 零过程噪声下的粒子贫化
固定 $N\ge2$，预测为确定性映射，每步权重有效且使用新的随机数进行多项重采样。
固定合法观测记录，记 $D_k:=\#\{x_k^{+,(i)}:i=1..N\}$，则
$$ {#cw:eq:particle-count-decay}
1\le\mathbb E[D_k]\le1+(N-1)(1-N^{1-N})^k,\qquad
\lim_{k\to\infty}\mathbb E[D_k]=1.
$$
:::
::: 证明
确定性预测与复制使 $D_k$ 不增，单点状态为吸收态。
每次全部选中同一祖先的条件概率为 $\sum_i(w_k^{+,(i)})^N\ge N^{1-N}$。
因此 $\mathbb P(D_k>1)\le(1-N^{1-N})^k$，再由 $D_k-1\le(N-1)\mathbb I_{\{D_k>1\}}$ 得证。
:::
更多关于粒子谱系合并的相关结果见
Jacob、Murray 与 Rubenthaler 的研究[@jacob2015path]；{@cw:eq:particle-count-decay} 是上面的直接估计。

相比之下，确定性重心 ETPF 虽消除了单步重采样方差，并在非退化权重下避免了随机复制引发的单点吸收，但当正权重集中于单点时仍会一步塌缩，且在存在重复粒子时不能保证弱收敛至目标后验。若将列重心替换为按耦合各列条件分布独立抽样，则可在任意维度下恢复大样本一致性；上述两项核心结论见附录 {@cw:app:etpf|n}（完整证明已通过 Lean 4 形式化代码完成机器验证）。

<!--/tex-file-->
<!--tex-file: sections/completed_work/algorithms/neural_transport.tex-->

## 潜空间条件输运粒子滤波与更新机制分析 {#cw:sec:ml-updates}

在{@cw:sec:ml-problem}的潜空间模型 ({@cw:eq:ml-model|n}) 下，初始粒子取 $z_0^{+,(1..N)}\sim\mathbb P_Z$，预测步为 $z_k^{-,(i)}=z_{k-1}^{+,(i)}$，记潜空间粒子矩阵为 $Z_k^\pm:=z_k^{\pm,(1..N)}\in\mathbb R^{n_d\times N}$，四类粒子更新做法如下：
- **BPF 与 ETPF：**用解码图像 $\mathscr T_{\Leftarrow}(z)$ 代替原图，按高斯窗口代理似然 $\varphi_\sigma(y_k-\bm H_k\mathscr T_{\Leftarrow}(z))$ 计算权重
$$ {#cw:eq:ml-weights}
w_k^{+,(i)}\propto\exp\!\left(-\frac{1}{2\sigma^2}\bigl\|y_k-\bm H_k\mathscr T_{\Leftarrow}(z_k^{-,(i)})\bigr\|^2\right),\qquad i=1,\dots,N,
$$
分别按{@cw:alg:bpf} 作多项重采样，或按{@cw:alg:etpf}、{@cw:alg:sinkhorn-basic|n} 作熵正则重心变换 $Z_k^+=NZ_k^-\bm\Pi_k$。
- **逐步在线 OTPF：**每步抽样 $n_{y,k}^{(i)}\sim\mathcal N(\bm 0,\sigma^2\bm I_{r^2})$ 生成模拟观测 $y_k^{(i)}=\bm H_k\mathscr T_{\Leftarrow}(z_k^{-,(i)})+n_{y,k}^{(i)}$[@aljarrah2024brenier]，以这些代理观测与预测粒子组成训练样本，按{@cw:sec:ml-minimax}的经验目标交替更新两个网络，令 $z_k^{+,(i)}=T_k(z_k^{-,(i)},y_k)$。
- **静态摊销 OTPF：**由命题 {@cw:lem:ml-static|n} 与{@cw:eq:ml-amortized-pushforward}，离线在全体训练图像与随机步数 $k$ 上训练同一个映射 $T$，在线每步直接计算
$$ {#cw:eq:ml-amortized-update}
z_k^{+,(i)}=T\bigl(z_0^{+,(i)},\bm m_k\odot y,\bm m_k\bigr),\qquad i=1,\dots,N,
$$
并按{@cw:eq:ml-vote} 众数读出类别（{@cw:alg:amortized-otpf}）。

实验另设两种信息对照。其一是在逐步在线更新中直接使用当前窗口的全部像素，与该窗口的主成分投影比较。其二是在每一观测前缀重新训练在线映射：从固定训练库独立抽取先验编码，并从同一库抽取图像及其编码组成训练对，对已揭示的像素加噪。每一前缀的掩码固定，按扫描顺序列出可见像素即可恢复掩码与累积观测。该映射和离线摊销映射均以初始粒子为起点，在同一观测记录上输出粒子；两种实现的网络宽度与训练成本分别记录。

<figure class="alg" data-label="cw:alg:amortized-otpf" data-tex="algs/amortized-otpf.tex">
<figcaption>静态潜空间摊销条件输运粒子滤波</figcaption>
<!--TEX-->
</figure>

<figure class="tbl" data-label="cw:tab:ml-updates">
<figcaption>四类潜空间粒子更新机制的性质对比</figcaption>
<table>
<thead><tr><th>更新方法</th><th>依赖权重</th><th>新粒子取值范围</th><th>每步在线开销</th></tr></thead>
<tbody>
<tr><td>BPF</td><td>是</td><td>原有粒子子集</td><td>$O(N)$</td></tr>
<tr><td>ETPF</td><td>是</td><td>原有粒子的凸包</td><td>每轮迭代 $O(N^2)$</td></tr>
<tr><td>逐步在线 OTPF</td><td>否</td><td>整个潜空间 $\mathcal S_Z$</td><td>一次网络训练</td></tr>
<tr><td>静态摊销 OTPF</td><td>否</td><td>整个潜空间 $\mathcal S_Z$</td><td>$O(N)$ 单次前向</td></tr>
</tbody>
</table>
</figure>

四类方法的区别汇总于{@cw:tab:ml-updates}：
- BPF 只能在初始粒子中复制，零过程噪声下会塌缩为单点（{@cw:prop:bpf-impoverishment}）；ETPF 局限在旧粒子的凸包内，高维空间中权重集中时同样聚向少数粒子；两类 OTPF 不用权重，能把粒子移到 $\mathcal S_Z$ 的任意位置。
- 逐步在线 OTPF 每步用 $N$ 个粒子在线训练，多步复合 $T_k\circ\cdots\circ T_1$ 会累积近似误差，且合成观测带有 $\mathscr T_{\Leftarrow}$ 的还原误差；静态摊销 OTPF 每步都从初始粒子一步映射，并用真实图像加噪离线训练，避开了这两项误差（一般动态模型的摊销做法可参见文献[@aljarrah2025aotf]，此处直接由命题 {@cw:lem:ml-static|n} 导出）。
- 逐步在线 OTPF 每步需要训练网络，ETPF 每轮迭代需 $O(N^2)$ 计算，静态摊销 OTPF 在线只需一次 $O(N)$ 前向计算。

{@cw:fig:ml-architecture} 汇总了{@cw:sec:ml-experiments}高维实验中潜空间压缩还原、类别读出及条件输运模块的具体网络结构与训练配置。

<figure class="fig" data-label="cw:fig:ml-architecture">
<img src="figs/ml_architecture.svg" alt="">
<figcaption>潜空间条件输运滤波的神经网络结构与训练配置</figcaption>
</figure>

静态摊销条件输运算法的有效性建立在三项前提之上：其一，底层潜状态在观测期间保持静止（$Z_k=Z_{k-1}$），使多步后验可经命题 {@cw:lem:ml-static|n} 化归为固定先验上的一步条件更新；其二，各步变长累积观测可通过二值掩码无损嵌入定长向量 $(\bm m_k\odot y,\bm m_k)$；其三，离线阶段具备足量来自目标分布的成对训练样本。

与 Al-Jarrah 等的逐步在线 OTPF[@aljarrah2023otpf,aljarrah2024brenier] 相比，本文静态摊销框架利用静止潜状态的一步累积表示省去了在线逐观测步重训网络与多步映射复合，并直接以真实图像加噪构造离线训练对，避免了由解码重构误差引发的代理似然失配；与面向一般动态系统的摊销最优输运滤波（A-OTF）[@aljarrah2025aotf] 相比，本文聚焦于高维静态目标的逐窗累积掩码推理，无须维护递推预测网络，在固定网络结构下将每步在线推理（含观测编码与粒子前向映射）控制在 $O(N)$ 开销。当扩展至动态演化系统时，源分布随历史观测演变，需结合状态转移预测与历史摘要编码器构造递推条件输运映射。

<!--/tex-file-->

## 本章小结

本章将第 2 章理论转化为递推滤波算法并剖析其退化机制。对于低维离散重采样，四项正交误差分解将均方误差拆分为互不干扰的四部分；ETPF 在重采样步严格保持样本均值，消除了多项重采样的单步抽样波动。在零过程噪声下，BPF 的存活位置数期望按指数衰减至单点，而 ETPF 通过凸组合插值在非退化权重下避免了随机复制导致的单点吸收，其单点退化边界与大样本一致性见附录 {@cw:app:etpf|n}。

推广至高维观测潜空间后，BPF 局限于初始粒子子集，ETPF 受限于初始粒子凸包，且二者均面临高维似然权重集中的困难；条件输运映射则可将粒子连续映射至潜空间任意区域。相比每步重训且叠加跨步误差的逐步在线条件输运，静态摊销将训练全部移至离线，在线仅从初始粒子单次前向推理，避免了多步复合累积，在固定网络下将单步开销降至 $O(N)$。
