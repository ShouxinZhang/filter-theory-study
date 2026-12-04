"""读取正式实验的冻结协议和分片汇总，以可复算表格生成学位论文 §4.5。"""
import argparse
import csv
import json
from pathlib import Path

METHODS = dict(bpf="BPF", bpf_jitter="BPF 加扰动", etpf="ETPF", otpf_pca="递推 PCA",
               otpf_raw="递推全窗", otpf_cumulative="累积在线", amortized="静态摊销",
               refdraw="参考抽样", full_readout="无噪全图")
FAST = ("bpf", "bpf_jitter", "etpf", "amortized")
ALL = tuple(METHODS)[:8]


def loadcsv(path, keys):
    with path.open(newline="", encoding="utf-8") as stream:
        def group(r):
            return r["subset"], r["mode"], int(r["n_particles"]), int(r["n_d"]), r["variant"]
        return {(group(r), *(r[k] for k in keys)): r for r in csv.DictReader(stream) if r["stage"] == "test"}


class Results:
    def __init__(self, root):
        self.freeze = json.loads((root / "freeze.json").read_text())
        self.selection = json.loads((root / "selection.json").read_text())
        self.projection = json.loads((root / "projection_control.json").read_text())
        rounds = {m["settings"]["online_iters"] for m in self.projection["methods"].values()}
        if len(rounds) != 1 or set(self.projection["methods"]) != {"otpf_pca","otpf_raw"}:
            raise ValueError("投影对照方法或训练轮数不匹配。")
        self.projection_iters = rounds.pop()
        self.metrics = loadcsv(root/"report/metrics.csv", ("method", "metric", "window"))
        self.costs = loadcsv(root/"report/costs.csv", ("method",))
        self.paired = loadcsv(root/"report/paired.csv", ("method", "anchor", "metric", "window"))

    def group(self, subset, mode="real", n=None, d=None, variant=""):
        cfg = self.freeze["config"]
        return subset, mode, n or cfg["n_particles"], d or cfg["n_d"], variant

    def row(self, g, method, metric, window):
        row = self.metrics[g, method, metric, str(window)]
        ns = len(self.freeze["noise_seeds"])
        nt = 1 if g[0] == "budget" else len(self.freeze["train_seeds"])
        ni = self.freeze["n_test"] if g[0] == "main" else self.freeze["reference_count"]
        if (int(row["n_train"]) != nt or int(row["n_image"]) != ni
                or list(map(int, row["noise_per_train"].split("/"))) != [ns]*nt):
            raise ValueError(f"正式实验覆盖不完整：{g}, {method}, {metric}。")
        return row

    def fmt(self, g, method, metric, window, digits=3, scale=1):
        return format(float(self.row(g, method, metric, window)["mean"])*scale, f".{digits}f")


def table(title, label, headers, rows):
    def line(values):
        return " & ".join(map(str, values)) + r" \\"
    return "\n".join([
        r"\begin{table}[!htb]", r"\centering", r"\caption{" + title + "}", r"\label{cw:tab:ml-" + label + "}",
        r"\wuhao\setlength{\tabcolsep}{5pt}", r"\begin{tabular}{l" + "c"*(len(headers)-1) + "}",
        r"\toprule[1.5pt]", line(headers), r"\midrule[1pt]", *[line(r) for r in rows],
        r"\bottomrule[1.5pt]", r"\end{tabular}", r"\end{table}"])


def setup(data):
    f = data.freeze
    val = data.selection["preregistered"]["validation_count"]
    cfg = f["config"]
    win = f["winners"]["real"]
    param = {m:v["settings"] for m,v in win.items()}
    return [
        r"% !TeX root = ../../../main.tex",
        r"\section{高维手写数字序贯识别实验}\label{cw:sec:ml-experiments}",
        r"\subsection{观测、数据划分与预先选参}",
        (r"在 MNIST 手写数字数据集\cite{lecun1998gradient}上，将一幅完整图像 $X$ 切为 16 个互不重叠的 "
         r"$7\times7$ 窗口，每步揭示一个窗口内的带噪像素，依次从左到右、自上而下扫描。"
         r"按式~\eqref{cw:eq:ml-model} 在原图上加入标准差为 " + str(cfg["sigma"]) +
         f" 的独立高斯噪声。主设置的潜维数为 {cfg['n_d']}，粒子数为 {cfg['n_particles']}。"
         "各方法在同一图像和评估种子下共用噪声及初始粒子。"),
        (f"将官方训练集按类别分层划分，{60000-f['n_val']} 张用于拟合压缩还原算子、读出映射和输运网络，"
         f"{f['n_val']} 张用于验证。在预先锁定的 {val} 张验证图上比较候选参数，"
         f"按各图、各观测步平均的潜后验切片距离选择参数。正式测试从官方测试集排除旧实验所用前 500 张后固定抽取 {f['n_test']} 张。"
         "旧实验曾用整个官方测试集汇总全图读出与重构指标，因此本轮评估限定为避开旧调参与主表前缀的复验。"),
        (f"主表在 {f['n_test']} 张上评估四种方法。按验证阶段测时另冻结其中 {f['reference_count']} 张"
         "作为计算量较高的配对子集，在其上比较全部方法并计算参考后验。训练种子与粒子、观测噪声种子交叉组合，"
         f"分别取 {len(f['train_seeds'])} 个和 {len(f['noise_seeds'])} 个。汇总时先在每次重训内平均各评估重复，再对重训取等权平均。"),
        (r"BPF 与 ETPF 采用式~\eqref{cw:eq:ml-weights} 的代理似然。递推在线 OTPF\cite{aljarrah2024brenier}"
         "分别使用窗口的四维 PCA 投影和全部 49 个像素，并用解码图生成模拟观测。"
         "累积在线与静态摊销均从固定先验出发，使用全部已见像素及其位置，从训练库获取配对样本。"
         "前者对每张测试图的每个前缀重新训练，后者在离线阶段跨图、跨步拟合一个映射。"
         f"二者的隐藏层宽度分别为 {cfg['online_hidden']} 和 512。"),
        (f"原图验证选出的扰动标准差为 {param['bpf_jitter']['jitter']:g}，ETPF 相对熵正则系数为 "
         f"{param['etpf']['eps_rel']:g}。递推 PCA、递推全窗及累积在线每步分别训练 "
         f"{param['otpf_pca']['online_iters']}、{param['otpf_raw']['online_iters']}、"
         f"{param['otpf_cumulative']['online_iters']} 轮；离线摊销预算为 {param['amortized']['amort_seconds']:g} 秒。"),
    ]


def results(data):
    f = data.freeze
    main, ref, diag = data.group("main"), data.group("reference"), data.group("diagnostic","decoded")
    last = (28 // f["config"]["window"])**2
    sections = [r"\subsection{分类判决与潜后验精度}",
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
                          ["方法",r"半程（\%）",r"末步（\%）","末步 Brier","重训间","重训内"],rows))
    full = data.fmt(main,"full_readout","acc",1,1,100)
    acc = data.fmt(main,"amortized","acc",last,1,100)
    sections.extend([
        ("表内两列波动均以百分点为单位。先对测试图求平均，重训间取各重训平均准确率的样本标准差，"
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
         "参考抽样一行表示各步依参考权重直接抽取同样数量的粒子，给出有限采样的误差尺度。")])
    cols = [[METHODS[m], data.fmt(ref,m,"acc",last,1,100), *[data.fmt(g,m,metric,"步均") for g in (ref,diag) for metric in ("sw2","readout_tv")]]
            for m in ALL]
    sections.append(table("共同子集的末步识别准确率与步均后验误差","posterior",
                          ["方法",r"原图（\%）",r"原图 $W_2$","原图 TV",r"解码图 $W_2$","解码图 TV"],cols))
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
                       ["离线档/s","在线轮数","摊销/s","在线/s",r"摊销 $W_2$",r"在线 $W_2$"],rows))
    shared = float(data.costs[ref,"amortized"]["shared_training_s"])
    c = data.costs[ref,"otpf_cumulative"]["amortized_breakeven_images_vs_method"]
    crossover = (f"按验证胜出配置的实测每图耗时推算，摊销离线成本相对累积在线的回收点约为 {int(float(c))} 张。"
                 if c else "在胜出配置的实测时间下，未得到有限的摊销成本回收点。")
    parts.append(
        f"表中服务规模为 {service} 张，两种总成本均省略相同的编码与读出训练"
        f"（主维数下各次训练平均 {shared:.1f} 秒），包含对应方法的离线及在线开销。"
        "预算表取首个重训种子，并对粒子和噪声重复求平均。"+crossover)
    for sweep, var, axis, label, title in (
        ("particles",r"$N$",2,"particles","粒子规模消融的末步分类结果"),
        ("dimension",r"$n_d$",3,"dim","潜空间维数消融的末步分类结果")):
        groups = {k[0] for k in data.metrics if k[0][0] == sweep}
        groups.add(ref)
        if len(groups)<2:
            raise ValueError(f"缺少 {sweep} 消融")
        rows = [[g[axis], *[data.fmt(g,m,"acc",(28//f["config"]["window"])**2,1,100) for m in FAST]]
                for g in sorted(groups, key=lambda v:v[axis])]
        parts.append(table(title+r"（\%）",label,[var]+[METHODS[m] for m in FAST],rows))
    parts.append(
        r"表~\ref{cw:tab:ml-particles} 与表~\ref{cw:tab:ml-dim} 在共同测试子集上给出消融结果。"
        "粒子规模改变时沿用相同观测噪声；潜维数改变时重训编码、读出和摊销网络，各维数使用相同的摊销训练时长。")
    return parts


def reference_figure(data, figure_dir):
    """共同原图子集的各步均值；每条线用不同点型及线型标记以便灰度印刷。"""
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    from matplotlib import font_manager
    from matplotlib.ticker import MaxNLocator

    fonts = {f.name for f in font_manager.fontManager.ttflist}
    family = next((f for f in ("SimSun", "Droid Sans Fallback", "Noto Sans CJK SC", "WenQuanYi Zen Hei",
                               "Noto Sans CJK JP") if f in fonts), None)
    english = ("BPF", "Jittered BPF", "ETPF", "Recursive PCA", "Recursive full",
               "Cumulative online", "Amortized", "Reference draw")
    styles = (
        ("#282828", "-", "o"), ("#666666", "--", "s"), ("#298168", "-.", "^"),
        ("#875312", ":", "D"), ("#4575a2", "--", "v"), ("#71437d", "-.", "<"),
        ("#00458b", "-", "*"), ("#333333", ":", "x"),
    )
    fig_dir = Path(figure_dir)
    fig_dir.mkdir(parents=True, exist_ok=True)
    cfg = data.freeze["config"]
    k_steps = (28 // cfg["window"])**2
    steps = list(range(1,k_steps+1))
    ref = data.group("reference")
    style = {"font.family": ["DejaVu Sans", family] if family else ["DejaVu Sans"], "font.size": 9, "pdf.fonttype": 42,
             "svg.fonttype": "path", "axes.linewidth": 0.65, "axes.unicode_minus": False}
    with plt.rc_context(style):
        fig, axes = plt.subplots(1, 2, figsize=(6.15, 3.16))
        fig.subplots_adjust(left=.085, right=.983, bottom=.31, top=.895, wspace=.31)
        panels = (("readout_tv", "读出类别 TV", "Readout TV"),
                  ("sw2", "潜后验切片 W₂", "Sliced W₂"))
        handles, labels = [], []
        for j, (ax, (metric, zh, en)) in enumerate(zip(axes,panels)):
            for i, method in enumerate(ALL):
                values = [float(data.row(ref,method,metric,k)["mean"]) for k in steps]
                color, dash, marker = styles[i]
                line, = ax.plot(steps, values, color=color, ls=dash, marker=marker,
                                lw=1.15, markersize=4.2 if method=="amortized" else 3.3,
                                markerfacecolor="white", markeredgewidth=.75, markevery=(i % 2,2))
                if j == 0:
                    handles.append(line)
                    labels.append(METHODS[method] if family else english[i])
            ax.set_title(f"({chr(97+j)}) " + (zh if family else en), fontsize=9.5)
            ax.set_xlabel("观测步" if family else "Observation step", labelpad=1)
            ax.set(xlim=(1,k_steps),xticks=sorted(set([1,*range(4,k_steps+1,4),k_steps])))
            ax.set_xticks(steps,minor=True)
            ax.set_ylim(bottom=0)
            ax.yaxis.set_major_locator(MaxNLocator(nbins=5))
            ax.tick_params(length=3, width=.6, pad=2)
            ax.grid(axis="y", color=".87", linewidth=.5)
            ax.spines[["right","top"]].set_visible(False)
        fig.legend(handles,labels,loc="lower center",bbox_to_anchor=(.5,.01),ncol=4,
                   frameon=False, handlelength=2.5, columnspacing=1.2, fontsize=8.2)
        for ext in ("pdf","svg"):
            fig.savefig(fig_dir / f"ml_curves.{ext}", facecolor="white")
        plt.close(fig)
    return "\n".join([r"图~\ref{cw:fig:ml-curves} 给出相同图像与观测步上的后验误差。",
                      r"\begin{figure}[!htb]",r"\centering",
                      r"\includegraphics[width=0.98\linewidth]{figs/completed_work/ml_curves.pdf}",
                      r"\caption{原图配对子集的读出类别全变差与潜后验切片距离随观测步数的变化}",
                      r"\label{cw:fig:ml-curves}",r"\end{figure}"])


def generate(run_dir, output, figure_dir=None):
    data = Results(Path(run_dir))
    parts = setup(data) + results(data)
    if figure_dir is not None:
        parts.append(reference_figure(data, figure_dir))
    parts += ablations(data)
    output = Path(output)
    output.write_text("\n\n".join(parts)+"\n", encoding="utf-8")
    return output


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("run_dir", type=Path)
    parser.add_argument("output_tex", type=Path)
    parser.add_argument("--figure-dir", type=Path,
                        help="输出正式参考对照曲线 ml_curves.pdf 和 ml_curves.svg，并加入正文")
    args = parser.parse_args()
    print(generate(args.run_dir, args.output_tex, args.figure_dir))
