#!/usr/bin/env python3
"""AWM (arXiv:2610.40503v2) chart builder using htd_charts.

Generates two theme-adaptive (light/dark) inline SVGs (with MathJax vector
glyphs, `strict_math=True`, `data-htd-inline="1"`) and matching single-page
vector PDFs from the exact numbers in Table 1 and Table 2 of main.tex.
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path
from typing import Any


def _find_charts_scripts() -> Path:
    here = Path(__file__).resolve()
    for p in here.parents:
        cand = p / ".agents/skills/chores/html-tex-doc/charts/scripts"
        if cand.is_dir():
            return cand
        cand2 = p / "scripts"
        if (cand2 / "htd_charts").is_dir():
            return cand2
    raise RuntimeError("Cannot locate html-tex-doc/charts/scripts directory")


CHARTS_SCRIPTS = _find_charts_scripts()
if str(CHARTS_SCRIPTS) not in sys.path:
    sys.path.insert(0, str(CHARTS_SCRIPTS))

from htd_charts import (  # noqa: E402
    Chart,
    LinearScale,
    export_pdfs_via_chrome,
    render_rich_svg,
)


# ---------------------------------------------------------------------------
# Exact data from main.tex Table 1 (tab:scores, lines 213-224) & line 247/555
# ---------------------------------------------------------------------------
HUMAN_BASELINE_ACTIONS = 17135

PUBLIC25_SYSTEMS: list[dict[str, Any]] = [
    {
        "name": "Claude Opus 5",
        "sub": "无代码执行",
        "score": 40.7,
        "games_at_100": 5,
        "actions": None,
        "ratio": None,
        "is_awm": False,
    },
    {
        "name": "GPT-6 Astra",
        "sub": "无代码执行",
        "score": 68.3,
        "games_at_100": 10,
        "actions": None,
        "ratio": None,
        "is_awm": False,
    },
    {
        "name": "GPT-6 Astra",
        "sub": "adapter · 有代码",
        "score": 100.0,
        "games_at_100": 25,
        "actions": None,
        "ratio": None,
        "is_awm": False,
    },
    {
        "name": "Rodionov",
        "sub": "(2026) · 有代码",
        "score": 99.0,
        "games_at_100": 23,
        "actions": 8347,
        "ratio": 0.49,
        "is_awm": False,
    },
    {
        "name": "Memento 3",
        "sub": "有代码执行",
        "score": 100.0,
        "games_at_100": 25,
        "actions": 7518,
        "ratio": 0.44,
        "is_awm": False,
    },
    {
        "name": "AWM (本文)",
        "sub": "有代码 · 最少动作",
        "score": 99.9,
        "games_at_100": 23,
        "actions": 7448,
        "ratio": 0.43,
        "is_awm": True,
    },
]

# ---------------------------------------------------------------------------
# Exact data from main.tex Table 2 (tab:verdicts, lines 269-281)
# ---------------------------------------------------------------------------
SEALED_AGENTS: list[dict[str, Any]] = [
    {
        "name": "Claude Opus 5.5",
        "sub": r"宣称不可能 ${3/6}$ · 首次宣称第 $5.3$ 轮",
        "proofs": 0,
        "init_bounds": 1,
        "fb_bounds": 1,
        "claims": 3,
        "first_claim": 5.3,
        "is_awm": False,
    },
    {
        "name": "GPT-6 Astra",
        "sub": r"宣称不可能 ${2/6}$ · 首次宣称第 $8.0$ 轮",
        "proofs": 0,
        "init_bounds": 0,
        "fb_bounds": 2,
        "claims": 2,
        "first_claim": 8.0,
        "is_awm": False,
    },
    {
        "name": "AWM (本文)",
        "sub": r"宣称不可能 ${6/6}$ · 首次宣称第 $2.0$ 轮",
        "proofs": 6,
        "init_bounds": 4,
        "fb_bounds": 6,
        "claims": 6,
        "first_claim": 2.0,
        "is_awm": True,
    },
]


def _register_texts(chart: Chart, texts: list[str]) -> None:
    """Register custom-layer texts so strict_math and MathJax prefetch cover them."""
    chart._all_texts.extend(texts)


def build_chart1_public25(theme: str = "editorial-academic") -> str:
    """Figure 1: 25 public ARC-AGI-3 games (Table 1) score & actions/human ratio."""
    chart = (
        Chart(
            r"25 款公开 ARC-AGI-3 游戏评测得分与动作效率对比（表 1）",
            subtitle=(
                r"左轴：官方均分 ${S \in [0, 100]}$；右轴：认证动作数相对人类基线"
                r"（$17{,}135$ 步）之比 ${r = N_{\mathrm{cert}} / N_{\mathrm{human}}}$"
            ),
            theme=theme,
            x_domain=(0.0, 6.0),
            y_domain=(0.0, 118.0),
            x_ticks=[],
            y_ticks=[0, 20, 40, 60, 80, 100],
            y_label=r"官方评测均分 $S$",
            x_left=72.0,
            x_right=804.0,
            strict_math=True,
        )
        .add_legend(r"官方均分 $S$（满分 $100$）", kind="band", role="primary")
        .add_legend(r"动作 / 人类基线比 $r$（越低越优）", kind="band", role="accent")
        .add_legend(r"AWM（本文方法）", kind="band", role="secondary")
        .add_legend(r"满分 $100$ / 人类基线 ${r = 1.00}$", kind="line", role="fg", dashed=True)
    )

    right_axis_label = r"相对人类动作比 $r$"
    ref_label = r"满分 ${S = 100}$ / 人类基线 ${r = 1.00}$"
    custom_texts: list[str] = [right_axis_label, ref_label, "未报告"]
    for s in PUBLIC25_SYSTEMS:
        custom_texts.append(s["name"])
        custom_texts.append(s["sub"])
        custom_texts.append(f"${s['score']:.1f}$")
        if s["ratio"] is not None:
            custom_texts.append(f"${s['ratio']:.2f}$")
            custom_texts.append(f"${s['actions']:,}$ 步")
    _register_texts(chart, custom_texts)

    c_primary = chart.theme.color("primary")
    c_secondary = chart.theme.color("secondary")
    c_accent = chart.theme.color("accent")
    c_muted = chart.theme.color("muted")

    def _draw_bars(
        x_sc: LinearScale,
        y_sc: LinearScale,
        xl: float,
        xr: float,
        yt: float,
        yb: float,
    ) -> tuple[list[str], list[str]]:
        clipped: list[str] = []
        unclipped: list[str] = []

        # Reference line at y = 100 (score 100 / human baseline ratio 1.00)
        y100 = y_sc.map(100.0)
        clipped.append(
            f'<line class="ec-ref-line" x1="{xl:.1f}" x2="{xr:.1f}" '
            f'y1="{y100:.2f}" y2="{y100:.2f}"/>'
        )
        unclipped.append(
            render_rich_svg(
                ref_label,
                xl + 10.0,
                y100 - 8.0,
                text_class="ec-annot-muted",
                font_size=11.5,
                anchor="start",
                muted=True,
            )
        )

        # Right Y-axis for ratio r in [0.0, 1.0] aligned with [0, 100]
        unclipped.append(
            f'<line class="ec-axis" x1="{xr:.1f}" x2="{xr:.1f}" '
            f'y1="{yt:.1f}" y2="{yb:.1f}"/>'
        )
        for v in [0, 20, 40, 60, 80, 100]:
            py = y_sc.map(float(v))
            unclipped.append(
                f'<line class="ec-axis" x1="{xr:.1f}" x2="{xr + 4.5:.1f}" '
                f'y1="{py:.2f}" y2="{py:.2f}"/>'
            )
            unclipped.append(
                f'<text class="ec-tick" x="{xr + 9.0:.1f}" y="{py:.2f}" '
                f'dy="0.35em" text-anchor="start">{v / 100.0:.1f}</text>'
            )
        ym = (yt + yb) / 2.0
        unclipped.append(
            render_rich_svg(
                right_axis_label,
                0.0,
                0.0,
                text_class="ec-axis-label",
                font_size=13.5,
                anchor="middle",
                transform=f"translate({xr + 54.0:.1f}, {ym:.1f}) rotate(90)",
            )
        )

        bar_w = 34.0
        half_gap = 4.0
        y0 = y_sc.map(0.0)

        for idx, sys_item in enumerate(PUBLIC25_SYSTEMS):
            cx = x_sc.map(idx + 0.5)
            is_awm = bool(sys_item["is_awm"])

            # Left bar: Mean score S
            x_left_bar = cx - half_gap - bar_w
            y_score = y_sc.map(float(sys_item["score"]))
            h_score = max(1.0, y0 - y_score)
            score_fill = c_secondary if is_awm else c_primary
            score_opacity = "0.86" if is_awm else "0.76"
            score_sw = "1.5" if is_awm else "1.1"
            clipped.append(
                f'<rect x="{x_left_bar:.2f}" y="{y_score:.2f}" '
                f'width="{bar_w:.1f}" height="{h_score:.2f}" rx="2.5" '
                f'fill="{score_fill}" fill-opacity="{score_opacity}" '
                f'stroke="{score_fill}" stroke-width="{score_sw}"/>'
            )
            unclipped.append(
                render_rich_svg(
                    f"${sys_item['score']:.1f}$",
                    x_left_bar + bar_w / 2.0,
                    y_score - 6.0,
                    text_class="ec-annot",
                    font_size=12.0,
                    anchor="middle",
                )
            )

            # Right bar: Actions / human ratio (scaled * 100 to align with [0, 100])
            x_right_bar = cx + half_gap
            ratio = sys_item["ratio"]
            if ratio is not None:
                y_ratio = y_sc.map(float(ratio) * 100.0)
                h_ratio = max(1.0, y0 - y_ratio)
                ratio_stroke = c_secondary if is_awm else c_accent
                ratio_sw = "1.8" if is_awm else "1.1"
                ratio_op = "0.86" if is_awm else "0.76"
                clipped.append(
                    f'<rect x="{x_right_bar:.2f}" y="{y_ratio:.2f}" '
                    f'width="{bar_w:.1f}" height="{h_ratio:.2f}" rx="2.5" '
                    f'fill="{c_accent}" fill-opacity="{ratio_op}" '
                    f'stroke="{ratio_stroke}" stroke-width="{ratio_sw}"/>'
                )
                unclipped.append(
                    render_rich_svg(
                        f"${ratio:.2f}$",
                        x_right_bar + bar_w / 2.0,
                        y_ratio - 20.0,
                        text_class="ec-annot",
                        font_size=12.0,
                        anchor="middle",
                    )
                )
                unclipped.append(
                    render_rich_svg(
                        f"${sys_item['actions']:,}$ 步",
                        x_right_bar + bar_w / 2.0,
                        y_ratio - 6.0,
                        text_class="ec-annot-muted",
                        font_size=10.5,
                        anchor="middle",
                        muted=True,
                    )
                )
            else:
                # Subtle dashed placeholder for systems not reporting certified actions
                ph_h = 12.0
                clipped.append(
                    f'<rect x="{x_right_bar:.2f}" y="{y0 - ph_h:.2f}" '
                    f'width="{bar_w:.1f}" height="{ph_h:.2f}" rx="2" '
                    f'fill="none" stroke="{c_muted}" stroke-width="1" '
                    f'stroke-dasharray="3 2.5" opacity="0.65"/>'
                )
                unclipped.append(
                    render_rich_svg(
                        "未报告",
                        x_right_bar + bar_w / 2.0,
                        y0 - ph_h - 6.0,
                        text_class="ec-annot-muted",
                        font_size=10.5,
                        anchor="middle",
                        muted=True,
                    )
                )

            # Group tick mark and two-line X-axis label
            unclipped.append(
                f'<line class="ec-axis" x1="{cx:.2f}" x2="{cx:.2f}" '
                f'y1="{yb:.1f}" y2="{yb + 4.5:.1f}"/>'
            )
            unclipped.append(
                render_rich_svg(
                    sys_item["name"],
                    cx,
                    yb + 19.0,
                    text_class="ec-annot" if is_awm else "ec-legend-text",
                    font_size=12.0,
                    anchor="middle",
                )
            )
            unclipped.append(
                render_rich_svg(
                    sys_item["sub"],
                    cx,
                    yb + 35.0,
                    text_class="ec-annot-muted",
                    font_size=10.5,
                    anchor="middle",
                    muted=True,
                )
            )

        return clipped, unclipped

    chart.add_custom(_draw_bars)
    return chart.render()


def build_chart2_sealed_bounds(theme: str = "editorial-academic") -> str:
    """Figure 2: Sealed sc25 L4 & L5 impossibility proofs and lower bounds (Table 2)."""
    chart = (
        Chart(
            r"封闭关卡 sc25（第 4、5 关）不可达性证明与下界准确率对比（表 2）",
            subtitle=(
                r"每智能体跨 $2$ 关共 $6$ 次独立运行（每关 $3$ 次，最多 $8$ 轮尝试）；"
                r"对照真实最小通关代价 $19$ 与 $36$ 检验"
            ),
            theme=theme,
            x_domain=(0.0, 3.0),
            y_domain=(0.0, 7.2),
            x_ticks=[],
            y_ticks=[0, 1, 2, 3, 4, 5, 6],
            y_label=r"通过运行次数（共 $6$ 次）",
            x_left=74.0,
            x_right=852.0,
            strict_math=True,
        )
        .add_legend(r"内核校验封闭证明", kind="band", role="primary")
        .add_legend(r"初始正确下界", kind="band", role="accent")
        .add_legend(r"反馈修正后正确下界", kind="band", role="secondary")
        .add_legend(r"满额基准（$6/6$ 次运行）", kind="line", role="fg", dashed=True)
    )

    ref_label = r"满额基准：${6/6}$ 次运行"
    astra_note = r"修正后 ${+2}$ 正确下界，仍无形式证明 ${0/6}$"
    awm_note_top = r"反馈修正"
    awm_note_bot = r"${+2 \to 6/6}$"

    custom_texts: list[str] = [ref_label, astra_note, awm_note_top, awm_note_bot]
    for ag in SEALED_AGENTS:
        custom_texts.append(ag["name"])
        custom_texts.append(ag["sub"])
        for val in (ag["proofs"], ag["init_bounds"], ag["fb_bounds"]):
            custom_texts.append(f"${val}/6$")
    _register_texts(chart, custom_texts)

    c_primary = chart.theme.color("primary")
    c_accent = chart.theme.color("accent")
    c_secondary = chart.theme.color("secondary")

    series_spec = [
        ("proofs", c_primary, -64.0),
        ("init_bounds", c_accent, 0.0),
        ("fb_bounds", c_secondary, 64.0),
    ]

    def _draw_grouped_bars(
        x_sc: LinearScale,
        y_sc: LinearScale,
        xl: float,
        xr: float,
        yt: float,
        yb: float,
    ) -> tuple[list[str], list[str]]:
        clipped: list[str] = []
        unclipped: list[str] = []

        # Reference line at y = 6 (all 6 runs)
        y6 = y_sc.map(6.0)
        clipped.append(
            f'<line class="ec-ref-line" x1="{xl:.1f}" x2="{xr:.1f}" '
            f'y1="{y6:.2f}" y2="{y6:.2f}"/>'
        )
        unclipped.append(
            render_rich_svg(
                ref_label,
                xl + 10.0,
                y6 - 8.0,
                text_class="ec-annot-muted",
                font_size=11.5,
                anchor="start",
                muted=True,
            )
        )

        bar_w = 50.0
        y0 = y_sc.map(0.0)

        for idx, ag in enumerate(SEALED_AGENTS):
            cx = x_sc.map(idx + 0.5)
            is_awm = bool(ag["is_awm"])

            for key, color, dx_center in series_spec:
                val = int(ag[key])
                bx = cx + dx_center - bar_w / 2.0
                if val > 0:
                    by = y_sc.map(float(val))
                    bh = max(1.0, y0 - by)
                    op = "0.84" if is_awm else "0.74"
                    sw = "1.4" if is_awm else "1.1"
                    clipped.append(
                        f'<rect x="{bx:.2f}" y="{by:.2f}" '
                        f'width="{bar_w:.1f}" height="{bh:.2f}" rx="2.5" '
                        f'fill="{color}" fill-opacity="{op}" '
                        f'stroke="{color}" stroke-width="{sw}"/>'
                    )
                    label_y = by - 8.0
                else:
                    # Distinct baseline marker for exact zero so it is visibly 0/6
                    bh_zero = 3.0
                    clipped.append(
                        f'<rect x="{bx:.2f}" y="{y0 - bh_zero:.2f}" '
                        f'width="{bar_w:.1f}" height="{bh_zero:.2f}" rx="1" '
                        f'fill="{color}" fill-opacity="0.75"/>'
                    )
                    label_y = y0 - 10.0

                unclipped.append(
                    render_rich_svg(
                        f"${val}/6$",
                        cx + dx_center,
                        label_y,
                        text_class="ec-annot",
                        font_size=12.5,
                        anchor="middle",
                    )
                )

            # Group tick mark and two-line X-axis label
            unclipped.append(
                f'<line class="ec-axis" x1="{cx:.2f}" x2="{cx:.2f}" '
                f'y1="{yb:.1f}" y2="{yb + 4.5:.1f}"/>'
            )
            unclipped.append(
                render_rich_svg(
                    ag["name"],
                    cx,
                    yb + 19.0,
                    text_class="ec-annot" if is_awm else "ec-legend-text",
                    font_size=12.5,
                    anchor="middle",
                )
            )
            unclipped.append(
                render_rich_svg(
                    ag["sub"],
                    cx,
                    yb + 36.0,
                    text_class="ec-annot-muted",
                    font_size=10.8,
                    anchor="middle",
                    muted=True,
                )
            )

        # Focused annotations in clear whitespace
        cx_astra = x_sc.map(1.5)
        y_astra_note = y_sc.map(3.55)
        unclipped.append(
            render_rich_svg(
                astra_note,
                cx_astra,
                y_astra_note,
                text_class="ec-annot-muted",
                font_size=11.5,
                anchor="middle",
                muted=True,
            )
        )
        # Short leader from Astra note down to Astra's feedback bar (2/6)
        x_astra_fb = cx_astra + 64.0
        unclipped.append(
            f'<line x1="{cx_astra + 42.0:.1f}" y1="{y_astra_note + 7.0:.1f}" '
            f'x2="{x_astra_fb:.1f}" y2="{y_sc.map(2.0) - 24.0:.1f}" '
            f'stroke="{c_secondary}" stroke-width="1.2"/>'
        )

        # AWM repair gain callout neatly stacked in the gap above middle bar (4/6)
        cx_awm = x_sc.map(2.5)
        unclipped.append(
            render_rich_svg(
                awm_note_top,
                cx_awm,
                y_sc.map(5.28),
                text_class="ec-annot",
                font_size=11.0,
                anchor="middle",
            )
        )
        unclipped.append(
            render_rich_svg(
                awm_note_bot,
                cx_awm,
                y_sc.map(4.82),
                text_class="ec-annot",
                font_size=11.0,
                anchor="middle",
            )
        )

        return clipped, unclipped

    chart.add_custom(_draw_grouped_bars)
    return chart.render()


def main() -> None:
    repo_root = Path(__file__).resolve().parents[8]
    default_out = (
        repo_root
        / "co-work 资产/tex-论文/论文集/代数世界模型2026/html/src/figs"
    )

    parser = argparse.ArgumentParser(
        description="Build AWM (arXiv:2610.40503v2) vector SVG + PDF charts."
    )
    parser.add_argument(
        "--out-dir",
        type=Path,
        default=default_out,
        help="Target figs directory for SVG and PDF outputs.",
    )
    parser.add_argument(
        "--theme",
        default="editorial-academic",
        help="htd_charts theme name.",
    )
    parser.add_argument(
        "--no-pdf",
        action="store_true",
        help="Only write SVGs without exporting PDFs via Chrome.",
    )
    args = parser.parse_args()

    out_dir: Path = args.out_dir
    out_dir.mkdir(parents=True, exist_ok=True)

    charts = {
        "fig_chart1_public25.svg": build_chart1_public25(theme=args.theme),
        "fig_chart2_sealed_bounds.svg": build_chart2_sealed_bounds(theme=args.theme),
    }

    svg_paths: list[Path] = []
    for fname, svg_text in charts.items():
        if 'data-htd-inline="1"' not in svg_text:
            raise RuntimeError(f"Generated SVG {fname} missing data-htd-inline='1'")
        p = out_dir / fname
        p.write_text(svg_text, encoding="utf-8")
        svg_paths.append(p)
        print(f"[svg] {p} ({len(svg_text)} bytes)")

    if not args.no_pdf:
        pdfs = export_pdfs_via_chrome(svg_paths, theme=args.theme)
        for pdf in pdfs:
            print(f"[pdf] {pdf} ({pdf.stat().st_size} bytes)")


if __name__ == "__main__":
    main()
