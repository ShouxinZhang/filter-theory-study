"""从已读取的实验结果绘制论文图 4-6，以及使用相同数据的几何标记试绘。"""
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
                    ax.plot(steps, means, **style.line_options(method, index, markers))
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
