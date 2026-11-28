#!/usr/bin/env python3
"""
Seed Example 4: paper-overview (academic-mono)
科研论文方法总览框图 · 自适应非线性滤波与多源量测融合框架（印刷级学术风格）
"""

from __future__ import annotations

import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
SKILL_SCRIPTS = HERE.parent.parent.parent / "scripts"
if str(SKILL_SCRIPTS) not in sys.path:
    sys.path.insert(0, str(SKILL_SCRIPTS))

from drawio_lib import Diagram  # noqa: E402


def build_diagram() -> Diagram:
    d = Diagram(
        width=1720,
        height=956,
        title="Fig. 1  自适应非线性滤波与多源量测融合总体方法框图",
        subtitle="Three-Stage Recursive Bayesian Filtering Framework: Observation Gating → Sequential Importance Resampling → PCRLB Diagnostics & Adaptive Feedback",
        theme="academic-mono",
        page_name="Paper Method Overview",
        font_variant="serif",
        corner_badge={
            "badge_text": "Notation",
            "lines": [
                "State x(k) ∈ ℝⁿ,  Obs y(k) ∈ ℝᵐ,  Weights wⁱ(k)",
                "Posterior Particles {xⁱ(k), wⁱ(k)} (i = 1, …, N)",
            ],
            "palette": "slate",
            "width": 416,
        },
    )

    # =========================================================================
    # 宽走廊印刷级三栏布局（两道跨阶段走廊各 96px，所有胶囊居中不压泳道边框）
    # Stage I:   x=46,   w=416 (right=462)
    # Corridor1: 462..558 (cx=510, w=96)
    # Stage II:  x=558,  w=604 (right=1162) — 右内壁额外留 48px 专供 z⁻¹ 递推环线
    # Corridor2: 1162..1258 (cx=1210, w=96)
    # Stage III: x=1258, w=416 (right=1674, 右边距=46)
    # =========================================================================

    # Stage I: 多源量测预处理与门控
    d.add_swimlane(
        "stage_i",
        x=46, y=102, w=416, h=636,
        title="(a) Stage I · 多源量测预处理与门控",
        subtitle="Pre-Processing",
        palette="slate",
        header_style="bar",
    )

    d.add_card(
        "s1_in_ctrl",
        x=68, y=166, w=178, h=84,
        title="动力学输入 u(k)",
        lines=[
            "高频 IMU / 控制量",
            "采样周期 Δt",
        ],
        palette="neutral",
        parent="stage_i",
        align="center",
        fill_mode="tint",
    )
    d.add_card(
        "s1_in_obs",
        x=262, y=166, w=178, h=84,
        title="多源量测 {yₘ(k)}",
        lines=[
            "异步非线性观测",
            "雷达 / 视觉 / 声呐",
        ],
        palette="neutral",
        parent="stage_i",
        align="center",
        fill_mode="tint",
    )

    d.add_card(
        "s1_align",
        x=68, y=296, w=372, h=148,
        title="(a.1) 时空同步对齐与量测噪声标定",
        lines=[
            "多速率时间插值对齐至滤波节拍 t(k)",
            "在线估计量测噪声协方差矩阵 R(k)",
            "输出标准化联合量测向量 ỹ(k) ∈ ℝᵐ",
            "传递至野值门控与似然评估模块",
        ],
        palette="slate",
        parent="stage_i",
        accent_stripe=True,
    )

    d.add_card(
        "s1_gate",
        x=68, y=494, w=372, h=164,
        title="(a.2) 马氏距离异常值门控",
        lines=[
            "计算新息向量 ν(k) = ỹ(k) − h(x̂⁻(k))",
            "统计量 d²(k) = νᵀ(k) S⁻¹(k) ν(k)",
            "门限判别：若 d²(k) > γ² 则触发鲁棒降权",
            "有效抑制重尾非高斯野值导致的滤波发散",
        ],
        palette="danger",
        parent="stage_i",
        dashed=True,
        accent_stripe=True,
        status_tag="Robust Gate",
    )

    d.add_edge("e_s1_a", source="s1_in_obs", target="s1_align", points=[(351, 250), (351, 296)], kind="solid")
    d.add_edge(
        "e_s1_b",
        source="s1_align", target="s1_gate",
        kind="solid",
        label="ỹ(k), R(k)",
        label_pos=(254, 469),
    )

    # Stage II: 状态预测与概率更新核心
    d.add_swimlane(
        "stage_ii",
        x=558, y=102, w=604, h=636,
        title="(b) Stage II · 状态预测与概率更新核心",
        subtitle="Recursive Core",
        palette="indigo",
        header_style="bar",
    )

    d.add_card(
        "s2_prop",
        x=580, y=166, w=512, h=124,
        title="(b.1) 量测引导建议分布采样",
        lines=[
            "结合状态转移 f(x(k−1), u(k)) 与局部线性化量测信息",
            "构造条件建议分布 q(x(k) | xⁱ(k−1), ỹ(k))，缓解样本退化",
            "并行抽取 N 组候选状态粒子 {xⁱ(k)} (i = 1, …, N)",
        ],
        palette="indigo",
        parent="stage_ii",
        accent_stripe=True,
        status_tag="Proposal",
    )

    d.add_card(
        "s2_weight",
        x=580, y=334, w=274, h=144,
        title="(b.2) 鲁棒似然与权重更新",
        lines=[
            "w̃ⁱ(k) ∝ wⁱ(k−1) · p(ỹ|xⁱ) p(xⁱ|xⁱ⁻)/q",
            "引入 Huber / Student-t 似然核",
            "归一化权重 wⁱ(k) = w̃ⁱ(k) / Σⱼ w̃ʲ(k)",
        ],
        palette="blue",
        parent="stage_ii",
        accent_stripe=True,
    )

    d.add_card(
        "s2_ess",
        x=872, y=334, w=220, h=144,
        title="(b.3) 有效样本量监测",
        lines=[
            "N_eff = 1 / Σᵢ (wⁱ(k))²",
            "退化判定准则：",
            "N_eff < α · N  (α ≈ 0.5)",
        ],
        palette="slate",
        parent="stage_ii",
        fill_mode="tint",
    )

    d.add_card(
        "s2_resamp",
        x=580, y=522, w=512, h=136,
        title="(b.4) 低方差系统重采样与核正则化",
        lines=[
            "触发阈值时执行 O(N) 系统重采样，保持粒子分布无偏性",
            "叠加 Epanechnikov 核微扰防止样本贫化（Impoverishment）",
            "输出后验粒子近似 p̂(x(k) | y(1:k)) 与下一拍递推先验",
        ],
        palette="teal",
        parent="stage_ii",
        accent_stripe=True,
        status_tag="闭环递推",
    )

    # Stage II 内部流转 + 内走廊 z^-1 递推环路 (x=1126，距离卡片右边 34px、距离泳道右边 36px)
    d.add_edge(
        "e_s2_pw",
        source="s2_prop", target="s2_weight",
        points=[(717, 290), (717, 334)],
        kind="solid",
        label="{xⁱ(k)}",
        label_pos=(717, 312),
    )
    d.add_edge("e_s2_we", source="s2_weight", target="s2_ess", kind="solid")
    d.add_edge(
        "e_s2_wr",
        source="s2_weight", target="s2_resamp",
        points=[(717, 478), (717, 522)],
        kind="solid",
        label="{wⁱ(k)}",
        label_pos=(717, 500),
    )
    d.add_edge(
        "e_s2_er",
        source="s2_ess", target="s2_resamp",
        points=[(982, 478), (982, 522)],
        kind="async",
        label="触发重采样",
        label_pos=(982, 500),
    )
    d.add_edge(
        "e_s2_recur",
        source="s2_resamp", target="s2_prop",
        points=[(1092, 574), (1128, 574), (1128, 228), (1092, 228)],
        kind="async",
        label="z⁻¹",
        label_pos=(1128, 406),
        label_w=38,
    )

    # Stage III: 误差界与自适应反馈
    d.add_swimlane(
        "stage_iii",
        x=1258, y=102, w=416, h=636,
        title="(c) Stage III · 误差界与自适应反馈",
        subtitle="Diagnostics",
        palette="teal",
        header_style="bar",
    )

    d.add_card(
        "s3_est",
        x=1280, y=166, w=372, h=132,
        title="(c.1) 后验状态矩与不确定度输出",
        lines=[
            "MMSE 点估计：x̂(k|k) = Σᵢ wⁱ(k) xⁱ(k)",
            "后验协方差：P(k|k) = Σᵢ wⁱ eⁱ(eⁱ)ᵀ",
            "对外输出状态轨迹与 95% 置信椭球边界",
        ],
        palette="neutral",
        parent="stage_iii",
        accent_stripe=True,
        status_tag="Output",
    )

    d.add_card(
        "s3_bound",
        x=1280, y=342, w=372, h=138,
        title="(c.2) 后验 Cramér-Rao 界对照评估",
        lines=[
            "递推计算信息矩阵 J(k) 与理论下界 J⁻¹(k)",
            "实时追踪 RMSE / NEES 统计一致性指标",
            "量化滤波器渐近效率与模型失配漂移量",
        ],
        palette="blue",
        parent="stage_iii",
        accent_stripe=True,
    )

    d.add_card(
        "s3_adapt",
        x=1280, y=522, w=372, h=136,
        title="(c.3) 在线自适应参数调节器",
        lines=[
            "监测 NEES 越界或 N_eff 持续衰减信号",
            "自适应调节过程噪声 Q(k) 与样本规模 N",
            "联动更新门控阈值 γ² 维持鲁棒与精度均衡",
        ],
        palette="danger",
        parent="stage_iii",
        accent_stripe=True,
        status_tag="Feedback",
    )

    d.add_edge(
        "e_s3_1",
        source="s3_est", target="s3_bound",
        kind="solid",
        label="x̂(k|k), P(k|k)",
        label_pos=(1466, 320),
    )
    d.add_edge(
        "e_s3_2",
        source="s3_bound", target="s3_adapt",
        kind="solid",
        label="NEES / PCRLB 偏差",
        label_pos=(1466, 501),
    )

    # =========================================================================
    # 跨阶段前向连线 (96px 宽阔白走廊，胶囊居中零压框) + 底部自适应反馈闭环
    # =========================================================================
    # u(k) -> (b.1)
    d.add_edge(
        "e_ctrl_to_prop",
        source="s1_in_ctrl", target="s2_prop",
        points=[(157, 166), (157, 150), (510, 150), (510, 210), (580, 210)],
        kind="subtle",
        label="u(k)",
        label_pos=(510, 180),
        label_w=44,
    )
    # (a.2) -> (b.2)
    d.add_edge(
        "e_s1_to_s2",
        source="s1_gate", target="s2_weight",
        points=[(440, 576), (510, 576), (510, 406), (580, 406)],
        kind="solid",
        label="门控 ỹ(k)",
        label_pos=(510, 492),
    )
    # (b.4) -> (c.1)
    d.add_edge(
        "e_s2_to_s3",
        source="s2_resamp", target="s3_est",
        points=[(1092, 622), (1210, 622), (1210, 232), (1280, 232)],
        kind="solid",
        label="后验粒子集",
        label_pos=(1210, 424),
    )

    # 底部砖红长程自适应反馈回路: (c.3) -> (b.4) & (a.2)
    d.add_edge(
        "e_fb_to_s2",
        source="s3_adapt", target="s2_resamp",
        points=[(1466, 658), (1466, 772), (836, 772), (836, 658)],
        kind="danger",
        label="在线调节过程噪声 Q(k) 与粒子数 N",
        label_pos=(1152, 772),
    )
    d.add_edge(
        "e_fb_to_s1",
        source="s3_adapt", target="s1_gate",
        points=[(1466, 658), (1466, 808), (254, 808), (254, 658)],
        kind="danger",
        label="自适应反馈：动态更新野值门限 γ² 与观测鲁棒权重",
        label_pos=(566, 808),
    )

    # =========================================================================
    # Bottom Legend Bar (y=886, h=46)
    # =========================================================================
    d.add_legend(
        items=[
            {"kind": "solid", "label": "前向状态与量测数据流"},
            {"kind": "async", "label": "递推先验 (z⁻¹) 与重采样触发"},
            {"kind": "danger", "label": "在线自适应反馈回路"},
            {"kind": "subtle", "label": "控制输入驱动"},
            {"kind": "swatch", "palette": "indigo", "label": "核心概率滤波模块"},
        ],
        x=46, y=886, w=1628, h=46,
        title="Legend",
        right_note="paper-overview.drawio.svg · academic-mono",
    )

    return d


def main() -> None:
    out_svg = HERE / "paper-overview.drawio.svg"
    diagram = build_diagram()
    res = diagram.save(out_svg)
    print(
        f"Saved {out_svg.name}: ok={res['ok']} "
        f"mx={res['mx_vertices']}v/{res['mx_edges']}e "
        f"svg={res['svg_nodes']}n/{res['svg_edges']}e "
        f"overflows={len(res['overflow_warnings'])}"
    )
    if not res["ok"]:
        for err in res["errors"]:
            print(f"  ERROR: {err}", file=sys.stderr)
        for ow in res["overflow_warnings"]:
            print(f"  OVERFLOW [{ow['id']}]: {ow['text']} (+{ow['overflow_px']}px)", file=sys.stderr)
        sys.exit(1)


if __name__ == "__main__":
    main()
