#!/usr/bin/env python3
"""
生成 ETPF 形式化证明（13 个 Lean 4 模块）的双态 .drawio.svg 架构图：
- 浅色版（slate-light）：etpf_arch_light.drawio.svg
- 深色版（x-dark）：etpf_arch_dark.drawio.svg
"""

from __future__ import annotations

import sys
from pathlib import Path


def _resolve_drawio_scripts() -> Path:
    for start in (Path(__file__).resolve().parent, Path.cwd().resolve()):
        cur = start
        while True:
            cand = cur / ".agents/skills/chores/drawio/scripts"
            if cand.is_dir():
                return cand
            if cur == cur.parent:
                break
            cur = cur.parent
    raise FileNotFoundError("未找到 .agents/skills/chores/drawio/scripts 目录")


_DRAWIO_SCRIPTS = _resolve_drawio_scripts()
if str(_DRAWIO_SCRIPTS) not in sys.path:
    sys.path.insert(0, str(_DRAWIO_SCRIPTS))

from drawio_lib import Diagram  # noqa: E402


def build_etpf_arch(theme: str = "slate-light") -> Diagram:
    d = Diagram(
        width=1600,
        height=1060,
        title="FilterFormalization.ETPF · 模块架构与定理依赖导图",
        subtitle="13 个 Lean 4 形式化模块全景 · 主线 A（确定性列重心与反例界限）与主线 B（按列独立抽样与大样本一致性）",
        theme=theme,
        page_name="ETPF Architecture",
        corner_badge={
            "badge_text": "形式化闭环",
            "lines": ["6 顶层模型/入口 + 7 证明模块", "7 个公开定理全部零 sorry 验证"],
            "palette": "emerald",
        },
    )

    # ------------------------------------------------------------------
    # Layer 1: 基础模型与数据结构层 (4 modules)
    # ------------------------------------------------------------------
    d.add_swimlane(
        "layer_models", 46, 98, 1508, 174,
        title="1. 基础定义与数学模型层（根目录 4 模块 · 零证明逻辑）",
        subtitle="Basic / TwoPointModel / SamplingModel / ConsistencyModel",
        palette="indigo",
    )
    d.add_card(
        "m_basic", 72, 156, 340, 96,
        title="Basic.lean",
        lines=[
            "概率向量 IsProbability · 耦合 IsCoupling",
            "乘积耦合 · 列重心 · 负熵与正则目标",
        ],
        palette="indigo", parent="layer_models", mono_title=True, accent_stripe=True,
    )
    d.add_card(
        "m_twopoint", 444, 156, 340, 96,
        title="TwoPointModel.lean",
        lines=[
            "偶数规模两点槽位 Slot n = Bool × Fin(n+1)",
            "均匀先验 (1/2, 1/2) · 后验 (9/10, 1/10)",
        ],
        palette="amber", parent="layer_models", mono_title=True, accent_stripe=True,
    )
    d.add_card(
        "m_sampling_m", 816, 156, 340, 96,
        title="SamplingModel.lean",
        lines=[
            "按列独立抽样联合质量 drawMass",
            "经验平均 drawAverage · 加权检验值",
        ],
        palette="teal", parent="layer_models", mono_title=True, accent_stripe=True,
    )
    d.add_card(
        "m_consist_m", 1188, 156, 340, 96,
        title="ConsistencyModel.lean",
        lines=[
            "可测随机粒子环境 ParticleEnvironment",
            "输入/输出尾概率 · TestwiseConsistency",
        ],
        palette="teal", parent="layer_models", mono_title=True, accent_stripe=True,
    )

    # Layer 1 internal edges
    d.add_edge("e_basic_tp", "m_basic", "m_twopoint", kind="solid")
    d.add_edge(
        "e_basic_sm", "m_basic", "m_sampling_m",
        points=[(242, 252), (242, 286), (986, 286), (986, 252)],
        kind="subtle", label="基础耦合定义", label_pos=(614, 286),
    )
    d.add_edge("e_sm_cm", "m_sampling_m", "m_consist_m", kind="solid")

    # ------------------------------------------------------------------
    # Layer 2A: 主线 A 证明实现层 (5 modules)
    # ------------------------------------------------------------------
    d.add_swimlane(
        "lane_proof_a", 46, 326, 1008, 428,
        title="2A. 主线 A（Proofs/ 5 模块）",
        subtitle="确定性列重心 · A1–A4 与反例界限",
        palette="blue",
    )
    d.add_card(
        "p_geo", 72, 386, 294, 144,
        title="Proofs/Geometry.lean",
        lines=[
            "column_sum_one · 凸包保持",
            "加权均值守恒 · 单点支撑退化",
            "二阶矩收缩不等式（任意中心）",
        ],
        palette="blue", parent="lane_proof_a", mono_title=True, status_tag="A1 / A2",
    )
    d.add_card(
        "p_optuniq", 396, 386, 300, 144,
        title="Proofs/OptimalUnique.lean",
        lines=[
            "正正则强度 ε > 0 严格凸性",
            "中点耦合反证法：最优耦合唯一",
            "定理：optimal_unique",
        ],
        palette="blue", parent="lane_proof_a", mono_title=True, status_tag="A3 唯一",
    )
    d.add_card(
        "p_entmin", 726, 386, 302, 144,
        title="Proofs/EntropyMinimum.lean",
        lines=[
            "乘积耦合可行性 productPlan_feasible",
            "正质量切线支撑界 + 势函数不变性",
            "乘积耦合唯一极小化负熵",
        ],
        palette="purple", parent="lane_proof_a", mono_title=True, status_tag="熵极小",
    )
    d.add_card(
        "p_counter", 72, 584, 454, 146,
        title="Proofs/Counterexample.lean",
        lines=[
            "等代价列对换对称性 optimal_equal_columns",
            "任意 ε > 0 下每个输出列重心 ≤ 1/5（center_le）",
            "显式检验函数 witness 证弱收敛失效（A 的界限）",
        ],
        palette="danger", parent="lane_proof_a", mono_title=True,
        badge_text="A 的界限", badge_palette="danger",
    )
    d.add_card(
        "p_entlim", 568, 584, 460, 146,
        title="Proofs/EntropyLimit.lean",
        lines=[
            "耦合多面体紧致性 → 最优解存在（exists_optimal_plan）",
            "邻域外严格负熵间隙 → ε → ∞ 趋于乘积耦合",
            "列重心坍缩至加权质心（A3 存在 / A4 极限）",
        ],
        palette="purple", parent="lane_proof_a", mono_title=True, status_tag="A3 / A4",
    )

    # Layer 2A internal edges
    d.add_edge(
        "e_entmin_entlim", "p_entmin", "p_entlim",
        points=[(877, 530), (877, 584)],
        kind="solid", label="严格负熵间隙", label_pos=(877, 557),
    )
    d.add_edge(
        "e_optuniq_ce", "p_optuniq", "p_counter",
        points=[(546, 530), (546, 558), (380, 558), (380, 584)],
        kind="danger", label="列对称唯一性", label_pos=(463, 558),
    )
    d.add_edge(
        "e_entlim_ce", "p_entlim", "p_counter",
        points=[(568, 657), (526, 657)],
        kind="subtle",
    )

    # ------------------------------------------------------------------
    # Layer 2B: 主线 B 证明实现层 (2 modules)
    # ------------------------------------------------------------------
    d.add_swimlane(
        "lane_proof_b", 1082, 326, 472, 428,
        title="2B. 主线 B（Proofs/ 2 模块）",
        subtitle="B1 抽样 · B2 一致性",
        palette="emerald",
    )
    d.add_card(
        "p_sampling", 1108, 386, 420, 144,
        title="Proofs/Sampling.lean",
        lines=[
            "乘积律期望分解 · 联合概率分布（drawMass）",
            "精确条件无偏性 · 条件方差上界 M² / |J|",
            "固定环境二阶矩尾概率界（drawAverage_tail_le）",
        ],
        palette="emerald", parent="lane_proof_b", mono_title=True, status_tag="B1",
    )
    d.add_card(
        "p_consist", 1108, 584, 420, 146,
        title="Proofs/Consistency.lean",
        lines=[
            "条件尾概率可测性（conditionalTail_measurable）",
            "坏环境事件 + 条件尾界双项分解（outputTail_le）",
            "夹逼定理证大样本一致性（testwise_consistency）",
        ],
        palette="emerald", parent="lane_proof_b", mono_title=True, status_tag="B2",
    )

    # Layer 2B internal edge
    d.add_edge(
        "e_samp_cons", "p_sampling", "p_consist",
        points=[(1318, 530), (1318, 584)],
        kind="success", label="固定环境尾概率界", label_pos=(1318, 557),
    )

    # ------------------------------------------------------------------
    # Cross-layer edges: Layer 1 -> Layer 2
    # ------------------------------------------------------------------
    d.add_edge(
        "e_basic_geo", "m_basic", "lane_proof_a",
        points=[(180, 252), (180, 326)],
        kind="solid",
    )
    d.add_edge(
        "e_tp_ce", "m_twopoint", "p_counter",
        points=[(614, 252), (614, 304), (58, 304), (58, 657), (72, 657)],
        kind="danger", label="两点反例数据", label_pos=(336, 304),
    )
    d.add_edge(
        "e_sm_psamp", "m_sampling_m", "p_sampling",
        points=[(1040, 252), (1040, 304), (1240, 304), (1240, 386)],
        kind="success", label="列积抽样律", label_pos=(1140, 304),
    )
    d.add_edge(
        "e_cm_pcons", "m_consist_m", "p_consist",
        points=[(1460, 252), (1460, 304), (1538, 304), (1538, 657), (1528, 657)],
        kind="async", label="随机环境测度", label_pos=(1496, 304),
    )

    # ------------------------------------------------------------------
    # Layer 3: 公开契约与验证入口层 (2 modules)
    # ------------------------------------------------------------------
    d.add_swimlane(
        "layer_public", 46, 810, 1508, 168,
        title="3. 公开命题契约与机器验证总装层（根目录 2 模块）",
        subtitle="Statement（只依赖模型层） → Solution（桥接全部 7 个公开定理）",
        palette="slate",
    )
    d.add_card(
        "m_statement", 72, 864, 672, 94,
        title="Statement.lean",
        lines=[
            "主线 A：Geometry (A1) · SinglePoint (A2) · Optimizer (A3) · EntropyCollapse (A4) · TwoPointFailure",
            "主线 B：ConditionalSampling (B1) · SamplingConsistency (B2)（仅依赖模型，不依赖 Proofs）",
        ],
        palette="slate", parent="layer_public", mono_title=True, accent_stripe=True,
    )
    d.add_card(
        "m_solution", 856, 864, 672, 94,
        title="Solution.lean",
        lines=[
            "geometry · singlePoint · optimizer · entropyCollapse · twoPointFailure",
            "conditionalSampling · samplingConsistency（端到端汇合全部 Proofs 证明）",
        ],
        palette="emerald", parent="layer_public", mono_title=True, status_tag="7/7 VERIFIED",
    )

    # Cross-layer edges: Layer 2 -> Layer 3
    d.add_edge(
        "e_stmt_sol", "m_statement", "m_solution",
        kind="solid", label="逐条证明实现",
    )
    d.add_edge(
        "e_proofa_sol", "lane_proof_a", "m_solution",
        points=[(550, 754), (550, 784), (1050, 784), (1050, 864)],
        kind="solid", label="主线 A 全部定理（A1–A4 + 反例）", label_pos=(800, 784),
    )
    d.add_edge(
        "e_proofb_sol", "lane_proof_b", "m_solution",
        points=[(1318, 754), (1318, 864)],
        kind="success", label="主线 B 全部定理（B1–B2）", label_pos=(1318, 784),
    )

    # Legend
    d.add_legend(
        [
            {"kind": "solid", "label": "直接模块导入 / 强定理依赖"},
            {"kind": "success", "label": "主线 B 随机抽样与一致性链路"},
            {"kind": "danger", "label": "两点离散反例链路（A 的界限）"},
            {"kind": "async", "label": "可测环境与跨层模型契约"},
        ],
        x=46,
        y=998,
        w=1508,
        h=46,
        title="图例说明",
    )
    return d


def main() -> int:
    figs_dir = Path(__file__).resolve().parent
    outputs = [
        ("slate-light", figs_dir / "etpf_arch_light.drawio.svg"),
        ("x-dark", figs_dir / "etpf_arch_dark.drawio.svg"),
    ]
    for theme, out_path in outputs:
        d = build_etpf_arch(theme=theme)
        issues = d.check_overflows()
        d.save(out_path)
        print(f"Generated {out_path.name} (theme={theme}, overflows={len(issues)})")
        for it in issues:
            print("  OVERFLOW:", it)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
