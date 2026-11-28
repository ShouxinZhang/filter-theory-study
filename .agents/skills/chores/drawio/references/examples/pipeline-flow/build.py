#!/usr/bin/env python3
"""
Seed Example 3: pipeline-flow (slate-light)
多 Agent 协作与质量门禁工程流水线（含静态体检、2x 视觉复核与迭代返工闭环）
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
        height=1052,
        title="多 Agent 协作与质量门禁工程流水线",
        subtitle="计划先对齐 → 主代理统筹拆解 → 子代理接力实现 → 静态体检 + 2x 视觉复核门禁 → 不通过打回返工闭环",
        theme="slate-light",
        page_name="Agent Engineering Pipeline",
        corner_badge={
            "badge_text": "门禁策略",
            "lines": [
                "先落盘计划并经人类审批，再执行多文件 CRUD",
                "静态 Lint + 单测 + 2x 视觉复核全部通过方提交",
            ],
            "palette": "emerald",
            "width": 444,
        },
    )

    # =========================================================================
    # 4 列宽敞布局（列间隙 72px/72px/84px，让所有跨阶段胶囊完全悬浮在空白走廊内）
    # Stage 1: x=46,  w=280  (right=326)
    # Stage 2: x=398, w=416  (right=814)
    # Stage 3: x=886, w=394  (right=1280)
    # Stage 4: x=1364, w=310 (right=1674, 右边距=46)
    # =========================================================================

    # Stage 1: 对齐与规划
    d.add_swimlane(
        "stage_1",
        x=46, y=96, w=280, h=640,
        title="阶段 1 · 对齐与规划",
        subtitle="Plan First",
        palette="indigo",
        header_style="bar",
    )
    d.add_stencil(
        "s1_human",
        "agent/human-gate",
        x=66, y=154, w=240, h=116,
        title="人类审批门禁",
        lines=["确认需求与计划书"],
        palette="amber",
        parent="stage_1",
    )
    d.add_stencil(
        "s1_coord",
        "agent/coordinator",
        x=66, y=334, w=240, h=124,
        title="主代理 Coordinator",
        lines=[
            "落盘 docs/plans/ 计划书",
            "拆解子任务与接口契约",
            "审阅汇总，把控质量门禁",
        ],
        palette="indigo",
        parent="stage_1",
    )
    d.add_stencil(
        "s1_router",
        "agent/skill-router",
        x=66, y=530, w=240, h=114,
        title="Skill 路由与规范注入",
        lines=[
            "加载 meta-skill / chores",
            "明确目录、命名与规范",
        ],
        palette="blue",
        parent="stage_1",
    )

    d.add_edge(
        "e_s1_1",
        source="s1_human", target="s1_coord",
        kind="success",
        label="批准计划",
        label_pos=(186, 302),
    )
    d.add_edge(
        "e_s1_2",
        source="s1_coord", target="s1_router",
        kind="solid",
        label="加载规范",
        label_pos=(186, 494),
    )

    # Stage 2: 子代理分工实现
    d.add_swimlane(
        "stage_2",
        x=398, y=96, w=416, h=640,
        title="阶段 2 · 子代理分工实现",
        subtitle="Subagent Swarm",
        palette="blue",
        header_style="bar",
    )
    d.add_stencil(
        "s2_dw1",
        "agent/subagent",
        x=418, y=156, w=376, h=136,
        title="DW-1 · 核心引擎与 CLI 代理",
        lines=[
            "落地 drawio_lib.py / drawio_cli.py",
            "构建 3 套主题包与 3 套原生 <mxlibrary>",
            "交付 API 契约文档供下游直接消费",
        ],
        palette="blue",
        parent="stage_2",
    )
    d.add_stencil(
        "s2_dw2",
        "agent/subagent",
        x=418, y=346, w=376, h=136,
        title="DW-2 · 范例图鉴与视觉精修代理",
        lines=[
            "编写 4 套种子范例脚本与 manifest.json",
            "覆盖架构图、暗色内核、流水线与论文框图",
            "自查溢出并完成 2x PNG 逐张核验闭环",
        ],
        palette="teal",
        parent="stage_2",
    )
    d.add_stencil(
        "s2_dw3",
        "agent/subagent",
        x=418, y=536, w=376, h=136,
        title="DW-3 · 静态图鉴页与测试代理",
        lines=[
            "打造 X Dark 风格 gallery.html.tmpl",
            "编写单元测试 test_drawio_skill.py",
            "串联全仓 skill_ctl 与前端样式体检",
        ],
        palette="purple",
        parent="stage_2",
    )

    d.add_edge(
        "e_s2_12",
        source="s2_dw1", target="s2_dw2",
        kind="solid",
        label="交付引擎 API",
        label_pos=(606, 319),
    )
    d.add_edge(
        "e_s2_23",
        source="s2_dw2", target="s2_dw3",
        kind="solid",
        label="交付 4 套图鉴与清单",
        label_pos=(606, 509),
    )

    # Stage 3: 自动化与视觉质量门禁
    d.add_swimlane(
        "stage_3",
        x=886, y=96, w=394, h=640,
        title="阶段 3 · 自动化与视觉质量门禁",
        subtitle="Quality Gates",
        palette="amber",
        header_style="bar",
    )
    d.add_stencil(
        "s3_lint",
        "agent/tool-node",
        x=906, y=156, w=354, h=112,
        title="静态双态与规范体检（Lint）",
        lines=[
            "drawio_cli.py lint --check-stencils",
            "校验外层 SVG / 内嵌 mxfile 1:1 一致",
        ],
        palette="slate",
        parent="stage_3",
    )
    d.add_stencil(
        "s3_test",
        "agent/tool-node",
        x=906, y=300, w=354, h=108,
        title="单元测试与前端样式门禁",
        lines=[
            "unittest 全套回归 + skill_ctl.py lint",
            "frontend_style.py lint 确保图鉴页 0 违规",
        ],
        palette="indigo",
        parent="stage_3",
    )
    d.add_stencil(
        "s3_visual",
        "agent/visual-qa",
        x=906, y=440, w=354, h=114,
        title="无头 Chrome 2x 视觉复核",
        lines=[
            "render --scale 2 输出高分 PNG 至 outputs/",
            "read_file 亲眼核查文字、连线与对比度",
        ],
        palette="amber",
        parent="stage_3",
    )
    d.add_stencil(
        "s3_gate",
        "agent/human-gate",
        x=958, y=586, w=250, h=118,
        title="门禁放行判定",
        lines=["Lint & 视觉全部 PASS?"],
        palette="danger",
        parent="stage_3",
    )

    d.add_edge("e_s3_1", source="s3_lint", target="s3_test", kind="solid")
    d.add_edge("e_s3_2", source="s3_test", target="s3_visual", kind="solid")
    d.add_edge("e_s3_3", source="s3_visual", target="s3_gate", kind="solid")

    # Stage 4: 归档与提交
    d.add_swimlane(
        "stage_4",
        x=1364, y=96, w=310, h=640,
        title="阶段 4 · 归档与提交",
        subtitle="Release",
        palette="emerald",
        header_style="bar",
    )
    d.add_card(
        "s4_gallery",
        x=1384, y=166, w=270, h=124,
        title="静态图鉴页成品生成",
        lines=[
            "执行 drawio_cli.py gallery",
            "输出自包含 index.html 与 SVG",
            "支持 file:// 离线零跨域浏览",
        ],
        palette="emerald",
        parent="stage_4",
        accent_stripe=True,
        status_tag="产物",
    )
    d.add_card(
        "s4_report",
        x=1384, y=346, w=270, h=124,
        title="汇总报告与署名落盘",
        lines=[
            "汇总各子代理报告与验收数据",
            "写入 docs/reports/ 附署名块",
            "PNG 仅留 .tmp，不污染 git",
        ],
        palette="teal",
        parent="stage_4",
        accent_stripe=True,
        status_tag="可审计",
    )
    d.add_card(
        "s4_commit",
        x=1384, y=526, w=270, h=124,
        title="按主题本地 Git Commit",
        lines=[
            "按功能模块拆分清晰提交历史",
            "核对 git status 与提交哈希",
            "严守约束：本地提交不主动 push",
        ],
        palette="emerald",
        parent="stage_4",
        accent_stripe=True,
        status_tag="不 Push",
    )

    d.add_edge("e_s4_1", source="s4_gallery", target="s4_report", kind="success")
    d.add_edge("e_s4_2", source="s4_report", target="s4_commit", kind="success")

    # =========================================================================
    # 跨阶段主连线 + 红色返工闭环走廊 (y=736..820)
    # =========================================================================
    d.add_edge(
        "e_s1_to_s2",
        source="s1_coord", target="s2_dw1",
        points=[(306, 396), (362, 396), (362, 224), (418, 224)],
        kind="async",
        label="派发",
        label_pos=(362, 308),
    )
    d.add_edge(
        "e_router_to_s2",
        source="s1_router", target="s2_dw2",
        points=[(306, 587), (362, 587), (362, 414), (418, 414)],
        kind="subtle",
    )
    d.add_edge(
        "e_s2_to_s3",
        source="s2_dw3", target="s3_lint",
        points=[(794, 604), (850, 604), (850, 212), (906, 212)],
        kind="solid",
        label="提测",
        label_pos=(850, 408),
    )
    d.add_edge(
        "e_gate_pass",
        source="s3_gate", target="s4_gallery",
        points=[(1208, 645), (1322, 645), (1322, 228), (1384, 228)],
        kind="success",
        label="PASS 放行",
        label_pos=(1322, 440),
    )
    # 失败打回返工红虚线闭环
    d.add_edge(
        "e_gate_rework",
        source="s3_gate", target="s2_dw2",
        points=[(1083, 704), (1083, 778), (606, 778), (606, 736)],
        kind="danger",
        label="FAIL 返工闭环：定位溢框 / 叠字 / 单测失败并打回修正",
        label_pos=(844, 778),
    )

    # =========================================================================
    # Bottom Shared Workspace & Memory Strip (y=820, h=148, bar 顶栏避免落线穿字)
    # =========================================================================
    d.add_swimlane(
        "layer_mem",
        x=46, y=820, w=1628, h=148,
        title="共享任务工作区与会话记忆",
        subtitle=".agents/.tmp/task/",
        palette="slate",
        header_style="bar",
    )
    d.add_stencil(
        "mem_plans",
        "agent/session-memory",
        x=72, y=868, w=472, h=86,
        title="docs/plans/（审批计划与里程碑）",
        lines=["记录架构影响面、文件清单与门禁项"],
        palette="indigo",
        parent="layer_mem",
    )
    d.add_stencil(
        "mem_reports",
        "agent/session-memory",
        x=624, y=868, w=472, h=86,
        title="docs/reports/（子代理交付报告）",
        lines=["传递 API 签名、数据协议与自测证据"],
        palette="teal",
        parent="layer_mem",
    )
    d.add_stencil(
        "mem_outputs",
        "agent/session-memory",
        x=1176, y=868, w=472, h=86,
        title="outputs/renders/ & gallery/（验收产出）",
        lines=["存放 2x Chrome PNG 与静态 HTML 图鉴页"],
        palette="amber",
        parent="layer_mem",
    )

    # 底部工作区弱连线（落点避开 bar 左侧标题与右侧 .agents/.tmp/task/）
    d.add_edge("e_mem_1", source="stage_1", target="mem_plans", points=[(288, 736), (288, 868)], kind="subtle")
    d.add_edge("e_mem_2", source="stage_2", target="mem_reports", points=[(760, 736), (760, 868)], kind="subtle")
    d.add_edge("e_mem_3", source="stage_4", target="mem_outputs", points=[(1420, 736), (1420, 868)], kind="subtle")

    # =========================================================================
    # Bottom Legend Bar (y=986, h=46)
    # =========================================================================
    d.add_legend(
        items=[
            {"kind": "solid", "label": "主执行流与交接"},
            {"kind": "async", "label": "任务派发与上下文注入"},
            {"kind": "success", "label": "审批/门禁通过放行"},
            {"kind": "danger", "label": "门禁不通过返工闭环"},
            {"kind": "subtle", "label": "持久化记录读写"},
        ],
        x=46, y=986, w=1628, h=46,
        title="图例说明",
        right_note="pipeline-flow.drawio.svg · slate-light",
    )

    return d


def main() -> None:
    out_svg = HERE / "pipeline-flow.drawio.svg"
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
