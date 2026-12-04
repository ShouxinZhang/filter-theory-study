# MNIST 逐窗口推断与参考后验

实验在同一张 28 × 28 图像上依次揭开 16 个带噪窗口。固定编码器后，按累积观测对 55,000 个训练图像原子精确加权，得到该经验模型的潜空间参考后验。切片 Wasserstein 距离使用 64 个固定方向；类别 TV 比较读出类别分布；准确率与多类 Brier 分数以真实标签计算。refdraw 从参考后验抽取同样数量的等权粒子，供比较采样波动。

## 运行

在本目录使用带 PyTorch、torchvision、NumPy 和 matplotlib 的 Python 环境。训练与正式计时使用同一设备。

```bash
python run.py --smoke
python run.py --stage select
python run.py --stage test
python run.py --stage report
```

默认按上述三个正式阶段顺序运行。通过 `--run-dir DIR` 指定结果目录；各阶段使用同一路径。冒烟测试写入其独立的 smoke 子目录。数据准备与调参仅打开官方训练分区，使用分层划出的 5,000 张验证图中的固定配对子集选择候选。选择准则、候选全集、胜出设置和冻结后的正式协议分别见 selection_prereg.json、selection.json 和 freeze.json。训练检查点按分区、实际权重、预算和种子隔离，重启时复用已完成的检查点和逐图批次。

正式测试取固定的 2,000 个官方测试索引，排除旧主表的前 500 张。此前的代码曾在整个官方测试集上计算全图重构误差和读出准确率。split_manifest.json 记录分区和历史用途。按测试图索引固定噪声与初始粒子，以相同观测比较 BPF、加扰动 BPF、ETPF、逐步在线 OTPF 和摊销 OTPF。完整窗口与 PCA 递推、同信息的在线累积与离线模型、原图与解码图诊断分别比较。原图模式用训练原图算参考权重，解码模式用对应重构图算权重并重训摊销网络。

## 结果与核验

每个实验单元在 trials 目录写入配置、成本、逐图逐步 npz 和完成标记。report 目录汇总各步指标、同图配对差、两层随机变异和成本。全图读出作为描述性基线。正式表格按各自的样本量解读；离线训练与逐图在线开销分别计量。

```bash
PYTHONPATH=. python tests/test_reference.py
python -m unittest discover -s tests
```

独立的官方 OTPF 适配器从已完成的同图测试单元读取输入；运行它需要在 third_party/ 下另行配置上游实现。主表使用仓库中的具名实现。历史协议的主表和补充 JSON 保留在 outputs/metrics/main.json 与 extra.json 供溯源。

正式矩阵包括两种递推方法的等轮数对照。两者在共同的验证候选中取最大轮数，并使用同一批图像、观测及初始粒子。结果归入 projection 子集，具体设置见 projection_control.json。

### 从冻结结果重绘 §4.5

在本目录运行以下命令。`RUN_DIR` 指同一次正式实验的输出目录，含 `freeze.json`、`split_manifest.json`、`report/`、`trials/` 与 `checkpoints/`。

```bash
python make_mnist_section.py RUN_DIR OUTPUT_TEX --figure-dir FIGURE_DIR
```

输出为三张结果表及三幅同名 PDF/SVG 图件。`ml_evolution` 展示参考批次首图在第 6、10、16 步的观测及四种方法的粒子解码，`ml_curves` 展示逐窗后验误差，`ml_ablations` 展示粒子规模与潜维数的消融。加 `--markers` 同时生成曲线的几何标记试绘 PNG。正文沿用仓库中论文 §4.5.1 的手工协议。该段按定稿实验撰写，使用其他实验设置时须相应更新协议。

首次生成粒子图需使用原计算设备、MNIST 数据和冻结权重。`mnist_evolution.py` 重放完整首批，以原分片核对每幅图的准确率和 Brier，然后将绘图数组写入 `RUN_DIR/report/particle-evolution-*.npz`。保留该文件后可在 CPU 上从缓存重绘全部三图。重新核验推理时可在同一运行目录的副本中移走该缓存并执行同一命令。

`mnist_results.py` 读取汇总数值，`mnist_plot_style.py` 提供样式，`mnist_figure.py` 负责绘图。表格由 `mnist_tables.py` 按表内显示值确定全部并列最优值，比较范围由节生成器声明。正式测试样本数取 `freeze.json` 顶层的 `n_test`。
