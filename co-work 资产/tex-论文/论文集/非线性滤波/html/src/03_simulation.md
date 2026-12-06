# 仿真实验 {#cw:sec:simulation}
本章依次在三个递进场景上验证前述理论与算法：首先在强过程噪声 Gordon 一维基准上开展滤波精度对照、参数消融与串行计时分析，其次通过零过程噪声混沌 Logistic 模型检验离散输运对单点贫化的抑制及四项误差分解，最后在 $784$ 维 MNIST 逐窗口含噪手写数字识别任务上评估流形压缩还原与条件输运映射滤波的表现；实验软硬件环境汇总于{@cw:tab:sim-environment}。

<figure class="tbl" data-label="cw:tab:sim-environment">
<figcaption>运行环境</figcaption>
<table>
<thead><tr><th>项目</th><th>配置</th></tr></thead>
<tbody>
<tr><td>CPU</td><td>AMD Ryzen 9 9955HX3D，16 核 32 线程</td></tr>
<tr><td>GPU</td><td>NVIDIA GeForce RTX 5090 Laptop GPU，24 GiB 显存</td></tr>
<tr><td>系统可见内存</td><td>60.50 GiB</td></tr>
<tr><td>操作系统</td><td>Ubuntu 24.04.4 LTS</td></tr>
<tr><td>低维基准数值内核（4.1--4.4 节）</td><td>C++17 / Eigen 3.4.0（双精度）</td></tr>
<tr><td>高维识别学习框架（4.5 节）</td><td>Python 3.12 / PyTorch 2.11.0 / CUDA 13.0（单精度）</td></tr>
</tbody>
</table>
</figure>

## Gordon 基准模型与实验设置
本节采用 Gordon 等提出的一维非线性状态空间基准[@gordon1993novel]，并按本实验设定选取初始分布：
$$ {#cw:eq:sim-model}
\begin{aligned}
&X_k=\tfrac12X_{k-1}+\frac{25X_{k-1}}{1+X_{k-1}^2}+8\cos\!\bigl(1.2(k-1)\bigr)+N_{x,k},\\
&Y_k=X_k^2/20+N_{y,k},\quad
X_0\sim\mathcal N(0,2),\ N_{x,k}\sim\mathcal N(0,10),\ N_{y,k}\sim\mathcal N(0,1).
\end{aligned}
$$
其中正态分布记号 $\mathcal N(\mu,\sigma^2)$ 的第二参数表示方差。状态在每一时间步演化，仅在 $k\in m\mathbb N$ 时提供观测，参数 $m$ 表示观测间隔。

对照方法包括扩展 Kalman 滤波（EKF）[@bar2001estimation]、自举粒子滤波（BPF）[@gordon1993novel]、集合 Kalman 滤波（EnKF）[@evensen2003ensemble]及熵正则化集合输运粒子滤波（ETPF）[@reich2013nonparametric,cuturi2013sinkhorn]。不同算法与观测间隔共用同一组预先生成的状态真值与完整观测序列。为在强过程噪声场景下构造方差更低的粒子滤波基线，4.1--4.3 节中的 BPF 采用系统重采样[@doucet2001sequential]（区别于第 3 章理论分析及 4.4 节退化实验采用的多项重采样）。ETPF 的熵正则化输运耦合通过稳定化 Sinkhorn 迭代[@schmitzer2019stabilized]与边际修正[@altschuler2017nearlinear]求解；将 Sinkhorn 在 $1000$ 次迭代内未达到边缘容差 $10^{-8}$ 的观测更新次数占比记为未收敛率，其补数为收敛率。

实验共生成 $B=8$ 条独立轨迹，每条包含 $K=100$ 个状态步。记第 $b$ 条轨迹在第 $k$ 步的状态真值为 $x_k^{(b)}$，在线点估计为 $\widehat x_k^{+,(b)}$（缺测步取预测均值）。定义逐时刻与全时域均方根误差（RMSE）及归一化均方根误差（NRMSE）如下：
$$ {#cw:eq:sim-metrics}
\begin{aligned}
&\mathrm{RMSE}_k=\sqrt{\frac1B\sum_{b=1}^{B}(\widehat x_k^{+,(b)}-x_k^{(b)})^2},\quad
\mathrm{RMSE}=\sqrt{\frac1K\sum_{k=1}^{K}\mathrm{RMSE}_k^2},\\
&S_X=\sqrt{\frac1{BK}\sum_{b,k}(x_k^{(b)})^2},\qquad
\mathrm{NRMSE}=100\,\mathrm{RMSE}/S_X\ (\%).
\end{aligned}
$$

{@cw:tab:sim-runtime} 汇总了基准配置（$m=1$、$N=500$、ETPF 取 $\varepsilon=1$）下四种方法的全时域相对误差与单核串行每步耗时。在该设置下，BPF 与 ETPF 的相对误差接近，分别为 $43.83\%$ 与 $44.43\%$，低于 EnKF（$48.32\%$）与 EKF（$167.87\%$）；但在计算开销上，ETPF 每步需 $28.29\,\mathrm{ms}$（且未收敛率为 $23.13\%$），显著高于 BPF 的 $38.01\,\mu\mathrm{s}$、EnKF 的 $49.68\,\mu\mathrm{s}$ 与 EKF 的 $0.104\,\mu\mathrm{s}$。不同观测间隔下的时序跟踪表现，以及粒子数、正则强度与计算开销的消融分析分别在 4.2 节与 4.3 节展开。

<figure class="tbl" data-label="cw:tab:sim-runtime">
<figcaption>Gordon 基准下的滤波精度与串行计算开销</figcaption>
<table>
<thead><tr><th>算法</th><th>每步内核时间 $\downarrow$ ($\mu$s)</th><th>相对误差 $\downarrow$ (%)</th><th>未收敛率 $\downarrow$</th></tr></thead>
<tbody>
<tr><td>EKF</td><td>$\mathbf{0.104}\pm 0.003$</td><td>$167.87$</td><td>—</td></tr>
<tr><td>BPF</td><td>$38.013\pm 0.100$</td><td>$\mathbf{43.83}$</td><td>—</td></tr>
<tr><td>EnKF</td><td>$49.680\pm 0.125$</td><td>$48.32$</td><td>—</td></tr>
<tr><td>ETPF</td><td>$28293.091\pm 2576.275$</td><td>$44.43$</td><td>23.13%</td></tr>
</tbody>
</table>
<p class="note">注：取 $m=1$，$N=500$，ETPF 取 $\varepsilon=1$；时间为每条轨迹三次重复的中位数，再对 $8$ 条轨迹取均值 $\pm$ 样本标准差</p>
</figure>

<!--tex-env: \FloatBarrier-->
<!--tex-env: \Needspace{10\baselineskip}-->
## 时序误差分析
<!--tex-env: \suppressfloats[t]-->

{@cw:tab:sim-accuracy} 与{@cw:fig:sim-time} 对比了观测间隔 $m\in\{1,2,4,8\}$ 下的滤波误差，{@cw:fig:sim-observation} 给出 $m=1$ 时首条轨迹的状态与观测序列。由于平方观测 $h(x)=x^2/20$ 关于原点偶对称，单步似然无法区分 $\pm\sqrt{20y_k}$ 两个反号分支，符号辨识依赖状态方程中的余弦驱动项跨步打破对称性；故{@cw:fig:sim-observation} 中当真值大幅跨越零点时（如 $k=10$ 附近），各集合方法的均值会出现短暂反号偏折，随后在数步内恢复跟踪。

<figure class="tbl" data-label="cw:tab:sim-accuracy">
<figcaption>不同观测间隔下的全时域滤波误差对比</figcaption>
<table>
<thead><tr><th>算法</th><th>$m=1$</th><th>$m=2$</th><th>$m=4$</th><th>$m=8$</th></tr></thead>
<tbody>
<tr><td>EKF</td><td>$17.80_{-1.74}^{+1.38}$<br>$(167.87\%)$</td><td>$22.80_{-3.26}^{+2.61}$<br>$(215.01\%)$</td><td>$40.85_{-24.81}^{+25.07}$<br>$(385.27\%)$</td><td>$16.67_{-3.19}^{+3.07}$<br>$(157.17\%)$</td></tr>
<tr><td>BPF</td><td>$\mathbf{4.65}_{-0.58}^{+0.59}$<br>$(\mathbf{43.83}\%)$</td><td>$6.44_{-0.57}^{+0.59}$<br>$(60.76\%)$</td><td>$\mathbf{7.46}_{-0.34}^{+0.22}$<br>$(\mathbf{70.34}\%)$</td><td>$8.14_{-0.45}^{+0.37}$<br>$(76.78\%)$</td></tr>
<tr><td>EnKF</td><td>$5.12_{-0.62}^{+0.61}$<br>$(48.32\%)$</td><td>$6.71_{-0.58}^{+0.65}$<br>$(63.26\%)$</td><td>$7.94_{-0.29}^{+0.31}$<br>$(74.85\%)$</td><td>$8.39_{-0.26}^{+0.23}$<br>$(79.16\%)$</td></tr>
<tr><td>ETPF</td><td>$4.71_{-0.66}^{+0.66}$<br>$(44.43\%)$</td><td>$\mathbf{6.41}_{-0.56}^{+0.56}$<br>$(\mathbf{60.43}\%)$</td><td>$7.50_{-0.36}^{+0.22}$<br>$(70.76\%)$</td><td>$\mathbf{8.14}_{-0.45}^{+0.35}$<br>$(\mathbf{76.76}\%)$</td></tr>
</tbody>
</table>
<p class="note">注：表中给出全时域 RMSE $\downarrow$，括号内为 NRMSE $\downarrow$；上下标为整条轨迹 bootstrap（$1000$ 次）所得 95% 区间相对中心值的偏移，按未舍入值标粗每列最优</p>
</figure>

在四个观测间隔下，BPF 与 ETPF 的全时域 RMSE 始终接近（$m=1$ 时为 $4.65$ 对 $4.71$，$m=8$ 时均为 $8.14$），在这 $8$ 条轨迹上的点估计差不超过 $0.064$；当 $m>1$ 时，{@cw:fig:sim-time} 呈现缺测步预测扩散、观测步更新回落的锯齿形态。EnKF 在各间隔下均比粒子方法高约 $3\%$--$10\%$，原因是预测集合横跨正负半轴时，偶对称观测削弱了状态与观测的样本协方差，使线性增益更新偏向两峰中间。EKF 则在所有间隔下失效（NRMSE 均超过 $157\%$）：单点导数 $H_k=\hat x_k^-/10$ 一旦落在反号分支便给出反向修正，靠近零点时又趋于退化；$m=4$ 恰好在 $k=20$ 触发严重发散（$\mathrm{RMSE}_{20}=311.55$），将全时域 RMSE 推高至 $40.85$，而 $m=8$ 避开该更新时刻后回落至 $16.67$。

<figure class="fig" data-label="cw:fig:sim-time">
<img src="figs/rmse_time.svg" alt="">
<figcaption>不同观测间隔下的逐时刻跨轨迹 RMSE</figcaption>
</figure>

<figure class="fig" data-label="cw:fig:sim-observation">
<img src="figs/trajectory.svg" alt="">
<figcaption>首条轨迹的状态与观测序列</figcaption>
</figure>

<!--tex-env: \FloatBarrier-->
## 粒子数与正则强度及计算开销

固定观测间隔 $m=1$，{@cw:fig:sim-ablation}（a）（b）分别考察粒子规模 $N$ 与熵正则强度 $\varepsilon$ 对全时域 RMSE 的影响：
- **粒子规模 $N$（{@cw:fig:sim-ablation}（a））：** EnKF 在 $N\in\{100,250,500\}$ 下始终维持在 $5.09$--$5.12$，表明其误差主要受限于线性更新偏差而非样本量。BPF 随 $N$ 增大单调改善（$4.95\to 4.65$）；ETPF（$\varepsilon=1$）在 $N=250$ 与 $N=500$ 处结果接近（$4.57$ 对 $4.71$），小幅倒挂主要源于仅 $8$ 条轨迹的有限样本波动。
- **正则强度 $\varepsilon$（{@cw:fig:sim-ablation}（b），以 $N=500$ 为例）：** $\varepsilon=10$ 时 Sinkhorn 收敛最快（未收敛率 $1.13\%$），但耦合过于平滑（亦即熵正则项占主导、距离代价被弱化，使各输出粒子过度向加权均值聚拢，导致方差过度收缩），RMSE 升至 $4.81$；$\varepsilon\le 0.1$ 时 $1000$ 步迭代的未收敛率超过 $78\%$，截断近似反而使 RMSE 回退至 $4.91$ 以上。因此 $\varepsilon=1$ 在平滑偏差与迭代截断误差间最为均衡。

<figure class="fig" data-label="cw:fig:sim-ablation">
<img src="figs/ablation_runtime.svg" alt="">
<figcaption>粒子数与正则强度消融及每步内核耗时</figcaption>
</figure>

计算开销上（{@cw:fig:sim-ablation}（c）与{@cw:tab:sim-runtime}），当 $N$ 由 $100$ 增至 $500$ 时，BPF（$6.79\to 38.01\,\mu\mathrm{s}$）与 EnKF（$8.50\to 49.68\,\mu\mathrm{s}$）呈 $O(N)$ 增长；本节稠密 Sinkhorn 求解器则由 $0.95\,\mathrm{ms}$ 增至 $28.29\,\mathrm{ms}$（增幅 $29.9$ 倍，$N=500$ 时约为 BPF 的 $744$ 倍），耗时集中于每轮 $O(N^2)$ 的 Sinkhorn 矩阵缩放。{@cw:fig:sim-density} 的后验密度对比了四类近似的分布形态：$k=11$ 存在符号歧义时，BPF 与 ETPF 均保留双峰且主峰对齐真值，EKF 锁定于错误的负峰，EnKF 则将单峰铺在两峰之间的低密度区；$k=21$ 回归单峰后四者主峰一致，ETPF 方差（$4.41$）略窄于 BPF（$5.08$）。由于该基准的过程噪声较强（方差为 $10$），每步预测扩散足以打散复制粒子，BPF 已能以 $O(N)$ 开销达到相近精度。

<figure class="fig" data-label="cw:fig:sim-density">
<img src="figs/posterior_density.svg" alt="">
<figcaption>首条轨迹的后验密度估计对比</figcaption>
</figure>

<!--tex-env: \FloatBarrier-->
<!--tex-file: sections/completed_work/simulation/logistic.tex-->

## 零过程噪声下粒子贫化与稳健性 {#cw:sec:sim-logistic}
为剥离过程噪声对粒子多样性的补充并验证{@cw:thm:four-errors} 与{@cw:prop:bpf-impoverishment}，考察零过程噪声下的确定性混沌 Logistic 映射与平方观测：
$$ {#cw:eq:sim-logistic-model}
\begin{aligned}
&X_k=4X_{k-1}(1-X_{k-1}),\quad X_k\in[0,1],\\
&Y_k=h(X_k)+N_{y,k},\quad h(x)=x^2,\quad
X_0\sim U[0,1],\quad N_{y,k}\sim\mathcal N(0,0.1).
\end{aligned}
$$
取 $N=128$，共 $64$ 条独立路径，每条 $1000$ 步并独立重复运行 $32$ 次（共 $2048$ 次）。BPF 采用每步多项重采样；ETPF 采用一维排序分位数精确最优输运（$O(N\log N)$），不引入熵正则与迭代截断误差。Bayes 参考风险由 $16384$ 格有限体积法计算，不同粒子位置数 $D_k$ 按双精度精确去重统计。

{@cw:fig:sim-logistic-robustness}（b）验证了{@cw:prop:bpf-impoverishment}：BPF 在全部 $2048$ 次运行中均贫化为单点（$D_k=1$），首次单点步数中位数为 $16$（最晚第 $55$ 步）。ETPF 则无一次发生单点贫化，末步平均保留 $69.67$ 个不同位置：一维最优输运中，当高权重粒子质量超过 $1/N$ 时，跨越等质量分界线的目标槽位会对相邻源粒子作凸组合插值，从而在零过程噪声下持续生成内部支撑点。

<figure class="tbl" data-label="cw:tab:sim-logistic-errors">
<figcaption>Logistic 模型的四项误差与实测总 MSE</figcaption>
<table>
<thead><tr><th>误差项</th><th>BPF</th><th>ETPF</th></tr></thead>
<tbody>
<tr><td>不可约 Bayes 误差</td><td>0.048755</td><td>0.048755</td></tr>
<tr><td>算法偏差平方</td><td>0.075192</td><td>0.002376</td></tr>
<tr><td>算法随机波动</td><td>0.123494</td><td>0.021038</td></tr>
<tr><td>当前重采样扰动</td><td>$4.48\times10^{-6}$</td><td>$5.03\times10^{-31}$</td></tr>
<tr><td>实测总 MSE</td><td>0.247544</td><td>0.072128</td></tr>
</tbody>
</table>
<p class="note">注：表中数值为第 $1$--$1000$ 步平均</p>
</figure>

<figure class="fig" data-label="cw:fig:sim-logistic-robustness">
<img src="figs/logistic_robustness.svg" alt="">
<figcaption>Logistic 模型同一批运行的误差与粒子多样性</figcaption>
</figure>

{@cw:tab:sim-logistic-errors} 与{@cw:fig:sim-logistic-robustness}（a）按{@cw:eq:four-errors} 对重采样后均值 $\hat X_k=X_k^+\mathbf1_N/N$ 统计第 $1$--$1000$ 步平均的四项误差（有限样本交叉项仅 $10^{-7}$--$10^{-4}$ 量级）。ETPF 的当前重采样扰动为 $5.03\times 10^{-31}$，数值上为零，验证了质心守恒。值得注意的是，BPF 的当前重采样扰动均值同样很小（$4.48\times 10^{-6}$）：这是因为第 $55$ 步前粒子已全部塌缩为单点，此后重采样当步扰动恒为零，各粒子分得等权 $1/N$ 而唯一位置总质量恒为 $1$，从而失去观测修正能力；塌缩后的单点沿混沌映射自由演化至 $\mathrm{Beta}(1/2,1/2)$ 平稳分布（方差 $1/8=0.125$），致使稳态段随机波动升至 $0.125$，稳态段 MSE 与两独立平稳轨道 $0.250$ 基准相近。相比之下，ETPF 将算法偏差平方由 $0.075192$ 降至 $0.002376$，算法随机波动由 $0.123494$ 降至 $0.021038$，总 MSE 降低 $70.9\%$ 至 $0.072128$（其中不可约 Bayes 误差占 $0.048755$），体现了确定性输运对零过程噪声粒子贫化的稳健性。

<!--/tex-file-->
<!--tex-env: \FloatBarrier-->
<!--tex-file: sections/completed_work/simulation/mnist_transport.tex-->

## 高维手写数字序贯识别实验 {#cw:sec:ml-experiments}

{@cw:sec:sim-logistic} 在一维零过程噪声系统上表明，离散最优输运可通过预测粒子的重心凸插值缓解多项重采样的单点塌缩。在更高维的视觉序贯场景中，整幅图像含 784 个像素、每步新增 49 个含噪像素、潜状态维数为 16，基于似然权重的离散变换与免权重连续条件输运映射各自的表现边界仍有待检验。为此，本节在 MNIST 手写数字数据集[@lecun1998gradient]上构造含噪逐窗口序贯识别任务，从分类判决精度、潜空间后验逼近误差与综合计算预算三个维度展开对比。

### 实验协议、数据划分与对比方法

**序贯观测与潜空间设定：**

- **逐窗观测：** 将每幅 $28\times28$ 完整图像 $X\in\mathbb R^{784}$（像素归一化至 $[0,1]$）切分为 $K=16$ 个互不重叠的 $7\times7$ 局部窗口，按自左向右、自上而下的扫描顺序在时刻 $k=1,\dots,16$ 依次揭示第 $k$ 个窗口的观测。
- **噪声与粒子规模：** 按{@cw:eq:ml-model} 在原图上叠加标准差为 $\sigma=0.3$ 的独立同分布高斯噪声；主实验取潜空间维数 $n_d=16$、粒子规模 $N=256$。
- **配对一致性：** 在同一测试图像与评估随机种子下，所有滤波方法共用完全相同的观测噪声流与初始先验粒子。

**数据划分与重复设计：**

- **训练与验证划分：** 将官方 60000 张训练图像按类别分层划分为 55000 张训练集与 5000 张验证集；前者用于拟合压缩还原算子 $\mathscr T_{\Rightarrow},\mathscr T_{\Leftarrow}$、类别读出映射 $\ell$ 及摊销输运网络。
- **验证选参：** 在验证集中固定选取 24 张图像比较候选参数，以各图、各观测步平均的潜后验切片 $W_2$ 距离作为选参准则。
- **测试集与配对子集：** 从官方测试集中固定抽取 2000 张图像比较 BPF、BPF 加扰动、ETPF 与静态摊销四种方法；另从中选定 32 张构成共同配对子集，用于比较全部七种方法及其后验逼近误差。
- **交叉重复统计：** 主分类与后验比较采用 $3\times3$ 交叉重复设计（3 个独立网络训练种子 $\times$ 3 个粒子与噪声种子），先在单次重训内平均 3 组评估重复，再跨 3 次重训取等权平均；计算预算表采用单个重训种子并对粒子与噪声重复求平均。

**对比方法与验证选参结果：**

除直接按参考后验抽样的“参考抽样”基线外，本节共对比三类、七种潜空间粒子更新方案：

- **BPF（代理似然加权）：** 按{@cw:eq:ml-weights} 利用解码图像计算代理似然权重，每步执行多项重采样。
- **BPF 加扰动（代理似然加权）：** 在多项重采样后叠加各向同性高斯扰动，验证选定标准差为 $0.05$。
- **ETPF（代理似然加权）：** 采用熵正则 Sinkhorn 耦合与重心变换，验证选定相对熵正则系数为 $0.005$，固定迭代 $50$ 轮且无边际修正。
- **递推 PCA 与递推全窗（逐步在线条件输运）：** 依据文献[@aljarrah2024brenier] 的极大极小框架逐观测步在线训练条件映射，以解码图像生成模拟观测，分别采用当前窗口的 4 维主成分投影（每步 300 轮）与全部 49 个窗口像素（每步 40 轮）。
- **累积在线（前缀在线条件输运）：** 与静态摊销共享相同的输入与先验设定——每步从固定初始先验出发，输入全部已揭示像素与位置掩码，从训练库抽取成对样本并在当前前缀上在线训练 10 轮（隐藏层宽度 64），用于在可用观测信息相同的条件下比较逐图在线拟合与离线训练后复用的效果。
- **静态摊销 OTPF（本文采用的静态摊销实现，{@cw:alg:amortized-otpf}）：** 依据{@cw:lem:ml-static} 的静止后验一步累积性质，在 55000 张训练集与随机前缀掩码上离线统一训练单一条件输运网络（隐藏层宽度 512，离线训练预算 240 s），在线每步仅从初始先验执行单次前向推理。

### 识别性能与后验逼近分析

**单样本粒子演化示例：** {@cw:fig:ml-evolution} 以配对子集中一个判决出现分歧的样本（测试索引 6655，真实类别 9）为例，展示五种方法随窗口揭示而更新的粒子解码形态。第 6 步仅揭示数字顶部的封闭圆弧，局部观测存在明显歧义：

- **加权滤波（BPF、BPF 加扰动、ETPF）：** BPF 与 BPF 加扰动在三个展示时刻均出现误判，所展示的 4 个解码样本全程集中于“0”；ETPF 所展示的 4 个解码样本中有 3 个集中于“0”、仅 1 个接近“9”，且在第 6 至第 16 步形态几无变化。
- **连续条件输运（递推 PCA、静态摊销）：** 递推 PCA 在第 10 步即已给出正确判决，至第 16 步仍保持正确识别，尽管第 10 步的解码轮廓仍有一定形变；静态摊销在第 6 步同时保留“7”“9”“0”等多种兼容上半弧的假设，第 10 步的 Brier 分数即已降至 0（全部 256 个粒子均读作 9），第 16 步稳定呈现清晰的“9”形态。

<figure class="fig" data-label="cw:fig:ml-evolution">
<img src="figs/ml_evolution.svg" alt="">
<figcaption>同一数字的逐窗观测与粒子解码（测试索引 6655，真实类别 9）。首行蓝灰色为尚未观测的像素，其余各行按方法展示每步粒子数组的前 4 个解码样本</figcaption>
</figure>

**大测试集分类性能与重复波动：** 以粒子读出频率 $\hat p_c$ 估计读出类别 $\widetilde C=\ell(Z)$ 的条件概率，在真实标签 $C$ 上报告众数判决准确率与多类 Brier 分数 $\sum_c(\hat p_c-\mathbf 1_{\{C=c\}})^2$，并以无噪完整原图（97.9%）与同噪声全图（91.9%）的直接读出准确率作为对照。{@cw:tab:ml-main} 汇总了 2000 张测试图像上的结果及两类波动（单位均为百分点，粗体为列最优）：为检验结果是否依赖单次网络训练的随机性，分别报告重训间（$3$ 次独立重训网络之间的样本标准差）与重训内（固定网络下 $3$ 组噪声与初始粒子重复的均方根标准差）波动。

<figure class="tbl" data-label="cw:tab:ml-main">
<figcaption>原图窗口的分类结果及末步准确率波动</figcaption>
<table>
<thead><tr><th>方法</th><th>半程（%）$\uparrow$</th><th>末步（%）$\uparrow$</th><th>末步 Brier $\downarrow$</th><th>重训间</th><th>重训内</th></tr></thead>
<tbody>
<tr><td>BPF</td><td>46.7</td><td>46.8</td><td>1.064</td><td>0.13</td><td>1.14</td></tr>
<tr><td>BPF 加扰动</td><td>48.0</td><td>48.6</td><td>0.999</td><td>0.38</td><td>1.15</td></tr>
<tr><td>ETPF</td><td>54.0</td><td>54.5</td><td>0.905</td><td>0.31</td><td>0.78</td></tr>
<tr><td>静态摊销</td><td>**89.6**</td><td>**97.1**</td><td>**0.046**</td><td>0.02</td><td>0.15</td></tr>
</tbody>
</table>
</figure>

由{@cw:tab:ml-main} 可见，三种加权方案在半程（$k=8$）至末步的准确率增益十分有限（仅提高 0.1–0.6 个百分点，末步停留在 46.8%–54.5%），末步 Brier 分数也维持在 0.905–1.064。相反，静态摊销在半程即达 89.6%，末步升至 97.1%（较含噪全图直接读出高 5.1 个百分点，距无噪基线仅差 0.8 个百分点），末步 Brier 降至 0.046；重训间、重训内与跨图标准误分别为 0.02、0.15 与 0.30 个百分点，显示出较高的复现稳定性。

**参考后验构造与分布误差指标：** 给定测试观测，对训练库全部 55000 幅原图计算累积高斯似然，第 $i$ 幅原图 $x_i$ 的权重满足 $w_{i,k}\propto\exp[-\sum_{j=1}^k\|y_j-H_jx_i\|^2/(2\sigma^2)]$，归一化后得到给定经验先验与原图观测模型的参考后验 $\pi_k^{\rm ref}=\sum_i w_{i,k}\delta_{\mathscr T_{\Rightarrow}(x_i)}$；对读出类别相同的原子汇总质量即得参考读出分布。后验逼近误差采用两项指标衡量：

- **潜后验切片 $W_2$ 距离：** 在 64 个固定单位方向上分别计算一维加权 Wasserstein 距离平方，取平均后开方，度量 16 维潜粒子分布与 $\pi_k^{\rm ref}$ 的几何差距。
- **读出类别全变差（TV）：** 粒子读出概率与参考读出概率绝对差之和的一半，度量相对参考读出分布的误差。

{@cw:tab:ml-posterior} 在 32 张共同配对子集上并列原图与解码图观测下的步均误差（后者以解码图生成测试观测、训练配对与参考似然，重新拟合摊销网络并重选基线参数，两种模式共用测试图索引与噪声流），另列各步依参考权重直接抽取等量粒子的“参考抽样”一行给出有限采样的误差尺度，粗体为七种滤波方法中的列最优值。

<figure class="tbl" data-label="cw:tab:ml-posterior">
<figcaption>共同子集的末步识别准确率与步均后验误差</figcaption>
<table>
<thead><tr><th>方法</th><th>原图（%）$\uparrow$</th><th>原图 $W_2\downarrow$</th><th>原图 TV $\downarrow$</th><th>解码图 $W_2\downarrow$</th><th>解码图 TV $\downarrow$</th></tr></thead>
<tbody>
<tr><td>BPF</td><td>55.6</td><td>0.800</td><td>0.438</td><td>0.742</td><td>0.395</td></tr>
<tr><td>BPF 加扰动</td><td>58.3</td><td>0.759</td><td>0.420</td><td>0.684</td><td>0.370</td></tr>
<tr><td>ETPF</td><td>62.2</td><td>0.672</td><td>0.371</td><td>0.608</td><td>0.319</td></tr>
<tr><td>递推 PCA</td><td>83.3</td><td>0.618</td><td>0.364</td><td>0.555</td><td>0.340</td></tr>
<tr><td>递推全窗</td><td>28.1</td><td>1.051</td><td>0.758</td><td>1.019</td><td>0.748</td></tr>
<tr><td>累积在线</td><td>3.1</td><td>0.962</td><td>0.888</td><td>0.950</td><td>0.888</td></tr>
<tr><td>静态摊销</td><td>**94.8**</td><td>**0.396**</td><td>**0.152**</td><td>**0.333**</td><td>**0.113**</td></tr>
<tr><td>参考抽样</td><td>94.4</td><td>0.056</td><td>0.016</td><td>0.055</td><td>0.017</td></tr>
</tbody>
</table>
<p class="note">注：表中“累积在线”采用每步 10 轮配置，其在线耗时（95.6 ms/图）已为静态摊销（0.50 ms/图）的 190 余倍；若将末步在线训练增至 1024 轮，32 图末步准确率可升至 87.5%（末步 $W_2=0.598$），但仍低于静态摊销，且全部训练开销均须在每幅测试图到来时在线承担。</p>
</figure>

**逐观测步误差轨迹与对照诊断：** {@cw:fig:ml-curves} 给出原图配对子集上读出类别 TV 与潜后验切片 $W_2$ 随观测步数 $k$ 的变化，各方法呈现三类不同走势：

- **前期抬升后平台滞留（BPF、BPF 加扰动、ETPF）：** 前数步误差迅速升高，第 6 步起趋于水平平台（TV 滞留于 0.40–0.46，切片 $W_2$ 滞留于 0.74–0.87），后续窗口对误差的进一步削减十分有限。
- **在线训练高位偏离（递推全窗、累积在线）：** 递推全窗在 49 维像素上以 256 个粒子在线优化，第 3–7 步误差迅速攀升（$W_2$ 升至约 1.25，末步准确率 28.1%）；累积在线因单前缀仅训练 10 轮且容量受限，全程维持在高误差区间（TV 约 0.85–0.91）。
- **达峰后总体下降（递推 PCA、静态摊销）：** 静态摊销的 TV 在第 5 步达峰（0.286），切片 $W_2$ 在第 6 步达峰（0.547），此后总体下降，末步分别降至 0.072 与 0.343，全程处于七种滤波方法中的最低水平；递推 PCA 同样在后半程显著回落。同时，相对维持在极低水平的参考抽样（步均 $W_2=0.056$），静态摊销（$0.396$）仍存在明显的近似差距。

<figure class="fig" data-label="cw:fig:ml-curves">
<img src="figs/ml_curves.svg" alt="">
<figcaption>原图配对子集的读出类别全变差与潜后验切片距离随观测步数的变化</figcaption>
</figure>

**配对差异、轮数控制与在线耗时：** 针对潜在混杂因素，进一步作三项核查：

- **配对差与观测模式诊断：** 在原图观测下，累积在线减去静态摊销的配对步均切片 $W_2$ 差为 $+0.567$（跨图配对标准误 $0.026$），该差值同时受训练方式、网络容量与预算影响。原图与解码图诊断改变了观测分布与参考后验，跨列差异不能单独归因于代理似然失配，且部分基线的相对次序有所变化（如原图 TV 上递推 PCA 低于 ETPF，而解码图 TV 上 ETPF 更低），但静态摊销在两种模式下的步均 TV 与切片 $W_2$ 均为七种滤波方法中最低。此外，为排除固定 50 轮 Sinkhorn 未完全收敛引入的边际误差对基线表现的影响，以双精度高精度求解复核 ETPF，2000 张图末步准确率为 53.2%，32 张原图末步准确率与步均切片 $W_2$ 分别为 60.4% 与 0.679，各方法排序与核心结论均未改变。
- **递推方法同轮数对照：** 在相同观测与初始粒子下，若将递推 PCA 与递推全窗的每步训练轮数均固定为 40 轮，二者的步均切片 $W_2$ 分别为 1.060 与 1.051，表现相近；这表明递推 PCA 在主实验中的精度优势主要源于低维输入下每步可承受更多优化轮数。
- **在线推理耗时：** 在同一子集与同一批量下，递推 PCA、递推全窗、累积在线与静态摊销处理单幅完整观测序列的在线时间分别为 2775.62、369.68、95.56 与 0.50 毫秒。

### 计算预算、粒子规模与潜空间维数

**等预算开销与性能权衡：** 在同一设备与批量 8（32 图实测）下预热后计时，每图在线耗时为完整 16 步粒子更新时间除以图像数（不含抽样、读出与参考后验）。{@cw:tab:ml-budget} 按实测训练与批处理更新耗时推算 200 张服务规模下的总成本，将静态摊销与累积在线对齐至 60 s、120 s 与 240 s 三档总预算（依验证计时反推在线轮数，共省略平均 2.9 s 的编码与读出训练，取首个重训种子并平均评估重复，粗体为档内较小值）。

<figure class="tbl" data-label="cw:tab:ml-budget">
<figcaption>推算的 200 图服务成本与步均切片 $W_2$</figcaption>
<table>
<thead><tr><th>离线档/s</th><th>在线轮数</th><th>摊销/s $\downarrow$</th><th>在线/s $\downarrow$</th><th>摊销 $W_2\downarrow$</th><th>在线 $W_2\downarrow$</th></tr></thead>
<tbody>
<tr><td>60</td><td>32</td><td>60.1</td><td>**59.6**</td><td>**0.430**</td><td>1.032</td></tr>
<tr><td>120</td><td>65</td><td>120.1</td><td>**116.8**</td><td>**0.405**</td><td>1.070</td></tr>
<tr><td>240</td><td>131</td><td>240.1</td><td>**234.2**</td><td>**0.396**</td><td>1.046</td></tr>
</tbody>
</table>
</figure>

- **静态摊销的优势：** 在几乎相同的总预算下，步均切片 $W_2$ 随预算单调降至 0.396，远优于累积在线；且在线仅需 0.50 毫秒/图，相对 10 轮默认在线（表内三档）约在 2525（202–206）张后总耗时更低。
- **在线方法的劣势：** 累积在线即便将单步轮数增至 131 轮，切片 $W_2$ 仍滞留于 1.032–1.070 高位；递推 PCA 虽精度较高，但单图耗时达 2775.62 毫秒，难以实时扩展（上述精度差异同时受训练方式、网络容量与跨样本复用影响）。

**粒子规模与潜空间维数消融：** {@cw:fig:ml-ablations} 在 32 张共同测试子集上比较粒子规模（沿用相同噪声）与潜空间维数（重训各网络并保持相同摊销时长）对末步准确率的影响。

<figure class="fig" data-label="cw:fig:ml-ablations">
<img src="figs/ml_ablations.svg" alt="">
<figcaption>粒子规模与潜空间维数对末步分类准确率的影响（左图固定 $n_d=16$，右图固定 $N=256$）</figcaption>
</figure>

- **粒子规模（左图）：** 三种加权方法高度依赖密集采样，$N=64$ 时仅 37.5%–49.7%，增至 $N=1024$ 仍处于 67.4%–69.8% 区间且显著加重 ETPF 的 $O(N^2)$ 耦合开销；静态摊销在 $N=64$ 即达 94.8%（$N=1024$ 为 95.5%），对粒子规模变化不敏感。
- **潜空间维数（右图）：** 随 $n_d$ 由 8 增至 32，ETPF 由 66.3% 降至 58.3%，BPF 维持在 55.6%–60.4% 的较低水平，均未随潜维数升高而改善；静态摊销则由 93.8% 升至 95.1%。

<!--/tex-file-->

<!--tex-env: \FloatBarrier-->
## 本章小结

在强过程噪声的 Gordon 模型中，BPF 与熵正则化 ETPF 在四种观测间隔下的跟踪误差接近，BPF 的计算开销更低。在零过程噪声的混沌 Logistic 系统中，采用多项重采样的 BPF 在全部 2048 次运行中均退化为单点，首次退化步数的中位数为 16；同批运行中，一维精确分位数 ETPF 始终保有多个粒子位置，跟踪均方误差较 BPF 降低 70.9%。

在手写数字逐窗识别实验中，静态摊销在 2000 张测试图像上的末步准确率为 97.1%，三种代理似然加权方法为 46.8%–54.5%。在 32 张配对图像的原图观测下，静态摊销的步均切片 $W_2$ 为 0.396，在七种滤波方法中最低；累积在线拟合与参考后验直接抽样分别为 0.962 与 0.056。静态摊销处理完整 16 步观测的在线耗时为 0.50 毫秒/图；计入离线训练后，在服务 200 张图像的三个预算档内，其实测总耗时均略高于累积在线拟合，后验误差均更低。
