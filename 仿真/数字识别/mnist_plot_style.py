"""数字实验图件的字体、方法标识与版面。"""
from pathlib import Path
from typing import NamedTuple


class MethodStyle(NamedTuple):
    label: str
    color: str
    linestyle: str | tuple
    marker: str


STYLES = {
    "bpf": MethodStyle("BPF", "#1f77b4", "--", "o"),
    "bpf_jitter": MethodStyle("BPF 加扰动", "#8c564b", ":", "s"),
    "etpf": MethodStyle("ETPF", "#008060", "-.", "^"),
    "otpf_pca": MethodStyle("递推 PCA", "#e67e22", "-", "D"),
    "otpf_raw": MethodStyle("递推全窗", "#96560a", (0, (5, 2, 1, 2)), "v"),
    "otpf_cumulative": MethodStyle("累积在线", "#75538a", (0, (5, 2)), "P"),
    "amortized": MethodStyle("静态摊销", "#c0392b", "-", "*"),
    "refdraw": MethodStyle("参考抽样", "#4a4a4a", (0, (2, 2)), "x"),
}
METHODS = {key: style.label for key, style in STYLES.items()}
METHODS["full_readout"] = "无噪全图"
PANELS = (
    ("readout_tv", "(a) 读出类别全变差", "TV"),
    ("sw2", "(b) 潜后验切片距离", r"切片 $W_2$"),
)
SIZE = (5.85, 3.02)
MARGINS = dict(left=.095, right=.984, bottom=.35, top=.89, wspace=.35)
LEGEND = dict(loc="lower center", ncol=4, frameon=False, bbox_to_anchor=(.5, .058),
              handlelength=2, columnspacing=1.35, labelspacing=.32)


BAND = dict(alpha=.12, linewidth=0)
TICKS = dict(length=3, width=.8, pad=2)
GRID = dict(alpha=.25, linewidth=.5)
NOTE = dict(ha="center", fontsize=9)
SPINE_WIDTH = .85


def line_options(method, index, markers):
    """试绘使用错开的标记位置，以免相近曲线的点型重叠。"""
    style = STYLES[method]
    options = dict(label=style.label, color=style.color, linestyle=style.linestyle, lw=1.5)
    if markers:
        options.update(marker=style.marker, markevery=(index % 3, 3), lw=1.4,
                       markersize=6 if method == "amortized" else 3.9, markeredgewidth=.95,
                       markerfacecolor="white", markeredgecolor=style.color, clip_on=False)
    return options


def font_settings():
    """注册原稿字体；中文、西文和数学使用各自的字族。"""
    from matplotlib import font_manager

    def register(path):
        font_manager.fontManager.addfont(str(path))
        return font_manager.FontProperties(fname=str(path)).get_name()

    simsun = Path("/usr/local/share/fonts/simsun.ttc")
    chinese = register(simsun) if simsun.exists() else "Noto Serif CJK SC"
    western = Path("/usr/share/fonts/truetype/msttcorefonts")
    fonts = [register(path) for path in (western / "Times_New_Roman.ttf",
                                         western / "Times_New_Roman_Italic.ttf") if path.exists()]
    return chinese, {
        "font.family": list(dict.fromkeys([*fonts, "STIXGeneral", chinese])),
        "mathtext.fontset": "stix", "font.size": 9.8, "axes.titlesize": 10.2,
        "axes.labelsize": 9.8, "xtick.labelsize": 9.2, "ytick.labelsize": 9.2,
        "legend.fontsize": 9.2, "axes.unicode_minus": False, "pdf.fonttype": 42,
        "ps.fonttype": 42, "svg.hashsalt": "mnist-conditional-posterior", "svg.fonttype": "path",
    }

ABLATION_PANELS = (("particles", "(a) 粒子规模", r"$N$"), ("dimension", "(b) 潜空间维数", r"$n_d$"))
ABLATION_SIZE = (5.85, 2.98)
ABLATION_MARGINS = dict(left=.117, right=.98, bottom=.28, top=.88, wspace=.12)
EVOLUTION_SIZE = (5.85, 2.85)
UNOBSERVED_COLOR = "#c5d6dd"
