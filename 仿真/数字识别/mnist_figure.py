"""从冻结实验绘制逐窗后验误差、消融与粒子解码图。"""
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
from matplotlib import pyplot as plt
from matplotlib.text import Text
import numpy as np

import mnist_plot_style as style


def draw_reference_figure(data, directory, *, markers=False):
    """在同一组子图上绘制均值与重训间标准差，再按用途导出。"""
    directory = Path(directory)
    directory.mkdir(parents=True, exist_ok=True)
    chinese, rc = style.font_settings()
    steps = range(1, data.window_count + 1)
    with plt.rc_context(rc):
        fig, axes = plt.subplots(1, len(style.PANELS), figsize=style.SIZE)
        try:
            fig.subplots_adjust(**style.MARGINS)
            for ax, (metric, title, ylabel) in zip(axes, style.PANELS):
                for index, (method, method_style) in enumerate(style.STYLES.items()):
                    means, stds = np.asarray(data.reference_curve(method, metric))
                    ax.plot(steps, means, **style.line_options(method, index, markers=True))
                    ax.fill_between(steps, means - stds, means + stds,
                                    color=method_style.color, **style.BAND)
                ax.set_title(title, pad=5)
                ax.set_xlabel(r"观测步 $k$", labelpad=2)
                ax.set_ylabel(ylabel, labelpad=3)
                ax.set_xticks(sorted({1, *range(4, steps[-1]+1, 4), steps[-1]}))
                ax.set_xlim(.7, steps[-1]+.3)
                ax.set_ylim(bottom=0)
                ax.spines[["top", "right"]].set_visible(False)
                for key in ("left", "bottom"):
                    ax.spines[key].set_linewidth(style.SPINE_WIDTH)
                ax.tick_params(**style.TICKS)
                ax.grid(True, **style.GRID)
            fig.legend(*axes[0].get_legend_handles_labels(), **style.LEGEND)
            fig.text(.5, .015, "阴影表示三次独立重训结果的均值 ± 一个标准差。", **style.NOTE)
            for artist in fig.findobj(match=Text):
                label = artist.get_text()
                if "$" in label and any("\u3000" <= c <= "\u9fff" or "\uff00" <= c <= "\uffef" for c in label):
                    artist.set_fontfamily(chinese)
            if markers:
                fig.savefig(directory / "ml_curves_markers.png", dpi=320, facecolor="white")
            else:
                for suffix in ("pdf", "svg"):
                    fig.savefig(directory / f"ml_curves.{suffix}", metadata={"Creator": "Matplotlib"})
        finally:
            plt.close(fig)


def save_print_and_web(fig, directory, stem):
    """同时导出印刷和网页资源，固定时间元数据以便核验重复出图。"""
    for suffix, metadata in (("pdf", {"CreationDate": None}), ("svg", {"Date": None})):
        path = Path(directory) / f"{stem}.{suffix}"
        fig.savefig(path, metadata=metadata)
        if suffix == "svg":
            # Matplotlib 会在长路径的换行处输出行尾空格。
            path.write_text("\n".join(line.rstrip() for line in path.read_text().splitlines()) + "\n")


def draw_ablations(data, directory, methods):
    """在相同百分比坐标轴上比较两个消融，各面板独立标出实际设置。"""
    _, rc = style.font_settings()
    with plt.rc_context(rc):
        fig, axes = plt.subplots(1, 2, figsize=style.ABLATION_SIZE, sharey=True)
        try:
            fig.subplots_adjust(**style.ABLATION_MARGINS)
            for ax, (sweep, title, xlabel) in zip(axes, style.ABLATION_PANELS):
                ticks, series = data.ablation_accuracy(sweep, methods)
                for method in methods:
                    s = style.STYLES[method]
                    ax.plot(ticks, series[method], label=s.label, color=s.color, linestyle=s.linestyle,
                            marker=s.marker, markerfacecolor="white", linewidth=1.35,
                            markersize=7 if s.marker == "*" else 5)
                ax.set_xscale("log", base=2)
                ax.set_xticks(ticks, labels=ticks)
                ax.minorticks_off()
                ax.set_xlim(ticks[0]/1.2, ticks[-1]*1.2)
                ax.set_ylim(30, 101)
                ax.set_yticks(range(30, 101, 10))
                ax.set_title(title)
                ax.set_xlabel(xlabel)
                ax.tick_params(**style.TICKS)
                ax.spines[["top", "right"]].set_visible(False)
                ax.grid(axis="y", **style.GRID)
            axes[0].set_ylabel("末步分类准确率（%）")
            fig.legend(*axes[0].get_legend_handles_labels(), loc="lower center", ncol=len(methods),
                       frameon=False, handlelength=2)
            save_print_and_web(fig, directory, "ml_ablations")
        finally:
            plt.close(fig)


def draw_evolution(sample, directory, methods, steps):
    """每个单元格并列显示固定序号的粒子，首行掩码与输入观测来自同一批次。"""
    _, rc = style.font_settings()
    cmap = plt.get_cmap("gray").with_extremes(bad=style.UNOBSERVED_COLOR)
    w, h = style.EVOLUTION_SIZE
    figsize = (w, h * (1 + len(methods)) / 5)
    with plt.rc_context(rc):
        fig, axes = plt.subplots(1+len(methods), len(steps), figsize=figsize)
        try:
            fig.subplots_adjust(left=.16, right=.99, bottom=.02, top=.90, hspace=.14, wspace=.12)
            for col, step in enumerate(steps):
                ax = axes[0, col]
                ax.set_title(f"第 {step} 步")
                visible = np.ma.masked_where(~sample["masks"][col], sample["noisy"])
                ax.imshow(visible, cmap=cmap, vmin=0, vmax=1, interpolation="nearest")
                for row, method in enumerate(methods, start=1):
                    tiles = sample[method][col]
                    gap = np.ones((tiles.shape[1], 2))
                    strip = np.concatenate([np.concatenate((im, gap), axis=1) for im in tiles], axis=1)[:, :-2]
                    axes[row, col].imshow(strip, cmap="gray", vmin=0, vmax=1, interpolation="nearest")
            for ax in axes.flat:
                ax.set_axis_off()
            for row, label in enumerate(["累积观测", *(style.METHODS[m] for m in methods)]):
                box = axes[row, 0].get_position(original=True)
                fig.text(.14, (box.y0+box.y1)/2, label, ha="right", va="center")
            save_print_and_web(fig, directory, "ml_evolution")
        finally:
            plt.close(fig)
