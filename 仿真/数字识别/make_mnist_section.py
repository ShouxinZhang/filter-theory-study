"""读取正式实验的冻结协议和分片汇总，以可复算表格生成学位论文 §4.5。"""
import argparse
from pathlib import Path

from mnist_plot_style import METHODS, STYLES
from mnist_results import Results
from mnist_tables import column_groups, paired_groups, table
from mnist_evolution import METHODS as FAST, STEPS, SLOTS, evolution_data, example_identity, reference_trial

ALL = tuple(STYLES)


# 人工修订的实验协议以论文源文件为准，生成器仅替换其后的结果段。
PAPER_SECTION = (Path(__file__).resolve().parents[2] / "co-work 资产/tex-论文/论文集/非线性滤波"
                 / "sections/completed_work/simulation/mnist_transport.tex")
RESULTS_HEADING = r"\subsection{分类判决与潜后验精度}"


def results(data):
    main, ref, diag = data.group("main"), data.group("reference"), data.group("diagnostic","decoded")
    last = data.window_count
    sections = [RESULTS_HEADING,
                (r"用粒子读出频率 $\hat p_c$ 估计读出类别 $\widetilde C=\ell(Z)$ 的条件概率。"
                 r"在真实标签 $C$ 上报告众数判决准确率和多类 Brier 分数 $\sum_c(\hat p_c-\mathbf 1_{\{C=c\}})^2$。"
                 r"完整无噪原图的直接压缩与读出作为分类基线。表~\ref{cw:tab:ml-main} 同时列出两种重复的波动。")]
    rows = []
    for m in FAST:
        last_row = data.row(main,m,"acc",last)
        rows.append([METHODS[m], data.fmt(main,m,"acc",last//2,1,100), data.fmt(main,m,"acc",last,1,100),
                     data.fmt(main,m,"brier",last), f"{100*float(last_row['between_sd']):.2f}",
                     f"{100*float(last_row['within_sd']):.2f}"])
    sections.append(table("原图窗口的分类结果及末步准确率波动","main",
                          ["方法",r"半程（\%）$\uparrow$",r"末步（\%）$\uparrow$",r"末步 Brier $\downarrow$","重训间","重训内"], rows,
                          column_groups(range(len(rows)), {1: max, 2: max, 3: min})))
    full = data.fmt(main,"full_readout","acc",1,1,100)
    acc = data.fmt(main,"amortized","acc",last,1,100)
    sections.extend([
        ("粗体表示该列最优值。表内两列波动均以百分点为单位。先对测试图求平均，重训间取各重训平均准确率的样本标准差，"
         "重训内取每次重训下各评估重复方差的平均后开方。"
         rf"全图直接读出准确率为 {full}\%，逐窗静态摊销的末步准确率为 {acc}\%。"),
        (r"给定测试观测，对训练库的全部原图计算累积高斯似然。第 $i$ 幅原图 $x_i$ 的权重满足"
         r" $w_{i,k}\propto\exp[-\sum_{j=1}^k\|y_j-H_jx_i\|^2/(2\sigma^2)]$，归一化后得到"
         r" $\pi_k^{\rm ref}=\sum_i w_{i,k}\delta_{\mathscr T_{\Rightarrow}(x_i)}$。"
         "该分布是给定经验先验和原图观测模型的后验。对读出相同的原子汇总质量即得参考读出概率。"
         r"在 64 个固定单位方向上分别计算一维加权 Wasserstein 距离平方，取平均后开方得到切片 $W_2$。"
         "读出概率的全变差（TV）为两组类别概率绝对差之和的一半。"),
        (r"表~\ref{cw:tab:ml-posterior} 并列原图和解码图观测下的步均误差。后者以解码图生成测试观测、"
         "训练配对和参考似然，并重新拟合摊销网络。两种模式共用测试图索引与噪声流。"
         "参考抽样一行表示各步依参考权重直接抽取同样数量的粒子，给出有限采样的误差尺度。粗体表示七种滤波方法中的列最优值。")])
    cols = [[METHODS[m], data.fmt(ref,m,"acc",last,1,100), *[data.fmt(g,m,metric,"步均") for g in (ref,diag) for metric in ("sw2","readout_tv")]]
            for m in ALL]
    sections.append(table("共同子集的末步识别准确率与步均后验误差","posterior",
                          ["方法",r"原图（\%）$\uparrow$", r"原图 $W_2\downarrow$", r"原图 TV $\downarrow$",
                           r"解码图 $W_2\downarrow$", r"解码图 TV $\downarrow$"], cols,
                          column_groups([i for i, m in enumerate(ALL) if m != "refdraw"],
                                        {1: max, 2: min, 3: min, 4: min, 5: min})))
    sections.append(r"图~\ref{cw:fig:ml-curves} 给出相同图像与观测步上的后验误差。" + "\n"
                 + figure_tex("curves", "原图配对子集的读出类别全变差与潜后验切片距离随观测步数的变化"))
    delta = data.paired[ref,"otpf_cumulative","amortized","sw2","步均"]
    sections.append(
        r"在原图观测下，累积在线减去静态摊销的配对步均切片 $W_2$ 差为 $"
        + format(float(delta["mean_difference"]),"+.3f") + "$，跨图像的配对标准误为 "
        + format(float(delta["paired_image_se"]),".3f") + "。该差值同时受训练方式、容量与预算影响。"
        "原图与解码图诊断改变了观测分布和参考后验，跨列差异不能单独归因于似然失配。")
    rounds = data.projection_iters
    same = data.group("projection",variant=f"{rounds}iters")
    pca_sw2 = data.fmt(same,"otpf_pca","sw2","步均")
    raw_sw2 = data.fmt(same,"otpf_raw","sw2","步均")
    sections.append(
        "两种递推方法各自选参时采用的轮数可能不同。另取原验证网格中双方共同的最大轮数，"
        f"固定每步均训练 {rounds} 轮。在相同观测和初始粒子下，递推 PCA 与递推全窗的"
        r"配对步均切片 $W_2$ 分别为 " + pca_sw2 + " 和 " + raw_sw2 +
        "；此组比较控制了优化步数，投影的开销和网络输入维数随方法改变。")
    timed = ("otpf_pca", "otpf_raw", "otpf_cumulative", "amortized")
    millis = [data.fmt(ref,m,"seconds","合计",2,1000) for m in timed]
    sections.append(
        "在同一子集、同一批量下，递推 PCA、递推全窗、累积在线及静态摊销每张图处理完整观测序列的"
        "在线时间分别为 " + "、".join(millis) + " 毫秒。")
    return sections


def ablations(data):
    f = data.freeze
    ref = data.group("reference")
    service = f["budget_service"]
    parts = [r"\subsection{计算预算、粒子规模与潜空间维数}",
             (r"在同一设备和批量下预热后计时，每图在线时间为全部观测步的批量耗时除以图像数。"
              "计时包含在线拟合与粒子更新，参考后验计算另计。"
              r"表~\ref{cw:tab:ml-budget} 按固定服务规模匹配预算。先用验证计时估算在线迭代数，再报告正式测试的实测成本。")]
    rows = []
    for val in sorted(f["budget_grid"].values(), key=lambda v:v["seconds"]):
        g = data.group("budget",variant=f"{int(val['seconds'])}s")
        ae = data.costs[g,"amortized"]
        on = data.costs[g,"otpf_cumulative"]
        total_ae = float(ae["method_training_s"]) + service*float(ae["online_s_per_image"])
        total_on = float(on["method_training_s"]) + service*float(on["online_s_per_image"])
        rows.append([int(val["seconds"]), val["iters"],f"{total_ae:.1f}",f"{total_on:.1f}",
                     data.fmt(g,"amortized","sw2","步均"),data.fmt(g,"otpf_cumulative","sw2","步均")])
    parts.append(table(r"固定服务量下的实测成本与步均切片 $W_2$","budget",
                       ["离线档/s","在线轮数",r"摊销/s $\downarrow$", r"在线/s $\downarrow$",
                        r"摊销 $W_2\downarrow$", r"在线 $W_2\downarrow$"], rows,
                       paired_groups(rows, [(2, 3), (4, 5)])))
    shared = float(data.costs[ref,"amortized"]["shared_training_s"])
    c = data.costs[ref,"otpf_cumulative"]["amortized_breakeven_images_vs_method"]
    crossover = (f"按验证胜出配置的实测每图耗时推算，摊销离线成本相对累积在线的回收点约为 {int(float(c))} 张。"
                 if c else "在胜出配置的实测时间下，未得到有限的摊销成本回收点。")
    parts.append(
        f"同一预算档内，成本和误差分别加粗较小值。表中服务规模为 {service} 张，两种总成本均省略相同的编码与读出训练"
        f"（主维数下各次训练平均 {shared:.1f} 秒），包含对应方法的离线及在线开销。"
        "预算表取首个重训种子，并对粒子和噪声重复求平均。"+crossover)
    parts.append(
        r"图~\ref{cw:fig:ml-ablations} 在共同测试子集上比较粒子规模与潜维数对末步识别的影响。"
        "粒子规模改变时沿用相同观测噪声；潜维数改变时重训编码、读出和摊销网络，各维数使用相同的摊销训练时长。")
    cfg = f["config"]
    parts.append(figure_tex("ablations", "粒子规模与潜空间维数对末步分类准确率的影响"
                            + rf"（左图固定 $n_d={cfg['n_d']}$，右图固定 $N={cfg['n_particles']}$）"))
    return parts


def figure_tex(name, caption):
    return "\n".join([r"\begin{figure}[!htb]", r"\centering",
                      rf"\includegraphics[width=0.98\linewidth]{{figs/completed_work/ml_{name}.pdf}}",
                      rf"\caption{{{caption}}}", rf"\label{{cw:fig:ml-{name}}}", r"\end{figure}"])


def generate(run_dir, output, figure_dir=None, *, markers=False):
    root = Path(run_dir)
    data = Results(root)
    prefix, separator, _ = PAPER_SECTION.read_text().partition(RESULTS_HEADING)
    if not separator:
        raise ValueError("未找到人工协议与实验结果的分界")
    image_id, label = example_identity(reference_trial(root, data.freeze))
    parts = results(data)
    if figure_dir is not None:
        from mnist_figure import draw_reference_figure, draw_evolution, draw_ablations
        sample = evolution_data(root, data.freeze)
        Path(figure_dir).mkdir(exist_ok=True, parents=True)
        draw_evolution(sample, figure_dir, FAST, STEPS)
        draw_ablations(data, figure_dir, FAST)
        draw_reference_figure(data, figure_dir)
        if markers:
            draw_reference_figure(data, figure_dir, markers=True)
    parts.insert(1, r"图~\ref{cw:fig:ml-evolution} 以配对子集中的典型歧义样本为例，展示五种方法随窗口揭示而更新的粒子解码形态。")
    parts.insert(2, figure_tex("evolution", "同一数字的逐窗观测与粒子解码"
        + rf"（测试索引 {image_id}，真实类别 {label}）。"
        + f"首行蓝灰色为尚未观测的像素。其余各行按方法展示每步粒子数组的前 {len(SLOTS)} 个解码样本"))
    parts += ablations(data)
    output = Path(output)
    output.write_text(prefix + "\n\n".join(parts) + "\n", encoding="utf-8")
    return output


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("run_dir", type=Path)
    parser.add_argument("output_tex", type=Path)
    parser.add_argument("--figure-dir", type=Path,
                        help="重绘三幅论文图，导出 PDF 和 SVG")
    parser.add_argument("--markers", action="store_true", help="在图件目录输出几何标记试绘 PNG")
    args = parser.parse_args()
    if args.markers and args.figure_dir is None:
        parser.error("--markers 需要 --figure-dir")
    print(generate(args.run_dir, args.output_tex, args.figure_dir, markers=args.markers))
