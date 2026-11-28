#!/usr/bin/env python3
"""
Seed Example 1: layered-arch (slate-light)
3D 资产图鉴与试玩系统 · 三层架构与模块依赖图（含结构债与 3B↔3C 零共享断层标注）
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
        width=1680,
        height=1172,
        title="3D 资产图鉴与试玩系统 · 三层架构与模块依赖图",
        subtitle="离线资产生产 → 统一资产与契约层 → 三大并列前端入口（标注典型结构债与 3B↔3C 零共享断层）",
        theme="slate-light",
        page_name="Layered Architecture",
        corner_badge={
            "badge_text": "4 处结构债",
            "lines": [
                "① 资产多份拷贝冗余    ② 相对路径硬编码",
                "③ 试玩单文件耦合膨胀  ④ 3B↔3C 零共享断层",
            ],
            "palette": "danger",
            "width": 448,
        },
    )

    # =========================================================================
    # Layer 1: 技能与离线生产层 (y=96, h=198)
    # =========================================================================
    d.add_swimlane(
        "layer_1",
        x=46, y=96, w=1588, h=198,
        title="第 1 层 · 技能与离线生产层",
        subtitle="chores/3d-viz  ·  规则驱动离线建模与多视角验收",
        palette="indigo",
        header_style="pill",
    )

    d.add_card(
        "l1_spec",
        x=68, y=148, w=346, h=124,
        title="SKILL.md 与坐标/契约规范",
        lines=[
            "统一 Y-Up 朝向、米制尺寸与骨骼命名",
            "约束原子 GLB 拆分粒度与挂载点元数据",
            "作为离线生成器与前端解析器的上游标准",
        ],
        palette="indigo",
        parent="layer_1",
        accent_stripe=True,
        status_tag="规范源",
    )
    d.add_stencil(
        "l1_cli",
        "infra/local-cli",
        x=444, y=150, w=352, h=120,
        title="build_glb.py（离线资产生成器）",
        lines=[
            "调用 Blender / Python 程序化构建部件",
            "自动导出轻量化 GLB 与 LOD 网格",
            "零运行时开销，仅在开发/CI 阶段执行",
        ],
        palette="indigo",
        parent="layer_1",
        mono_title=True,
    )
    d.add_card(
        "l1_indexer",
        x=826, y=148, w=366, h=124,
        title="manifest_builder.py（清单索引）",
        lines=[
            "扫描产出 GLB 并提取包围盒与面数",
            "校验 composition.json 节点层级合法性",
            "生成带标签与依赖关系的 manifest.json",
        ],
        palette="indigo",
        parent="layer_1",
        accent_stripe=True,
        mono_title=True,
    )
    d.add_stencil(
        "l1_qa",
        "agent/visual-qa",
        x=1222, y=150, w=390, h=120,
        title="visual_qa.py（多视角渲染门禁）",
        lines=[
            "无头渲染三视图 / 等轴测验收截图",
            "核查穿模、法线翻转与面数预算阈值",
            "通过后放行写入第 2 层统一资产池",
        ],
        palette="teal",
        parent="layer_1",
    )

    # Layer 1 内部流转
    d.add_edge("e_l1_1", source="l1_spec", target="l1_cli", kind="subtle")
    d.add_edge("e_l1_2", source="l1_cli", target="l1_indexer", kind="solid")
    d.add_edge("e_l1_3", source="l1_indexer", target="l1_qa", kind="solid")

    # =========================================================================
    # Layer 2: 资产与契约层 (y=358, h=222, header_style="bar" 避免跨层落线压副标题)
    # =========================================================================
    d.add_swimlane(
        "layer_2",
        x=46, y=358, w=1588, h=222,
        title="第 2 层 · 资产与契约层（SSOT）",
        subtitle=".agents/assets/3d-viz/",
        palette="teal",
        header_style="bar",
    )

    d.add_stencil(
        "l2_manifest",
        "infra/database",
        x=70, y=408, w=340, h=126,
        title="manifest.json（资产总目录）",
        lines=[
            "登记全部模型 ID、分类标签与物理尺寸",
            "提供统一检索索引与能力声明字段",
        ],
        palette="teal",
        parent="layer_2",
    )
    d.add_card(
        "l2_glb",
        x=442, y=408, w=388, h=126,
        title="原子 GLB 资产池（*.glb）",
        lines=[
            "底盘、炮塔、车轮、人形躯干独立拆分",
            "纯几何与 PBR 材质，不含业务控制代码",
            "约定被所有下游入口以只读方式加载",
        ],
        palette="teal",
        parent="layer_2",
        accent_stripe=True,
        status_tag="只读源",
    )
    d.add_card(
        "l2_comp",
        x=862, y=408, w=372, h=126,
        title="composition.json（声明式装配）",
        lines=[
            "描述部件父子挂接、局部坐标与枢轴点",
            "声明可动关节语义（turret / barrel / wheel）",
            "支撑图鉴预览与试玩装配双场景复用",
        ],
        palette="teal",
        parent="layer_2",
        accent_stripe=True,
        mono_title=True,
    )
    d.add_card(
        "l2_debt_copy",
        x=1266, y=408, w=346, h=126,
        title="散落副本（world/assets_copy/）",
        lines=[
            "外部入口手工复制了一份静态 GLB 副本",
            "上游更新后副本长期漂移，版本失步",
            "造成仓库体积膨胀与资产口径不一致",
        ],
        palette="danger",
        parent="layer_2",
        dashed=True,
        fill_mode="tint",
        badge_text="债① 冗余拷贝",
        badge_palette="danger",
    )

    # Layer 1 -> Layer 2 跨层边 (走廊 y=294..358，落点全部避开 bar 左右两侧文字)
    d.add_edge(
        "e_l1_to_l2_man",
        source="l1_indexer", target="l2_manifest",
        points=[(1009, 272), (1009, 314), (340, 314), (340, 408)],
        kind="solid",
        label="写入清单索引",
        label_pos=(468, 314),
    )
    d.add_edge(
        "e_l1_to_l2_glb",
        source="l1_cli", target="l2_glb",
        points=[(620, 270), (620, 336), (636, 336), (636, 408)],
        kind="solid",
        label="导出原子 GLB",
        label_pos=(636, 336),
    )
    d.add_edge(
        "e_l1_to_l2_comp",
        source="l1_qa", target="l2_comp",
        points=[(1417, 270), (1417, 328), (1048, 328), (1048, 408)],
        kind="success",
        label="验收通过放行",
        label_pos=(1232, 328),
    )
    # 债① 手工拷贝（位于 Layer 2 内部宽裕底部走廊 y=558）
    d.add_edge(
        "e_debt_copy_sync",
        source="l2_glb", target="l2_debt_copy",
        points=[(730, 534), (730, 558), (1380, 558), (1380, 534)],
        kind="danger",
        label="手工拷贝 · 版本漂移",
        label_pos=(1055, 558),
    )

    # =========================================================================
    # Layer 3: 并列三大运行入口 (y=662, h=420) + 3B↔3C 零共享断层墙
    # =========================================================================

    # 3A: 图鉴展示入口
    d.add_swimlane(
        "col_3a",
        x=46, y=662, w=456, h=420,
        title="3A · 图鉴展示入口",
        subtitle="gallery.html",
        palette="blue",
        header_style="bar",
    )
    d.add_card(
        "c3a_loader",
        x=68, y=714, w=412, h=96,
        title="ManifestLoader（清单检索器）",
        lines=[
            "通过标准契约读取 manifest.json 与标签树",
            "支持分类筛选、关键词搜索与元数据展示",
        ],
        palette="blue",
        parent="col_3a",
        accent_stripe=True,
        status_tag="解耦",
    )
    d.add_card(
        "c3a_viewer",
        x=68, y=830, w=412, h=104,
        title="Three.js 资产检视画布",
        lines=[
            "OrbitControls 交互预览 + 三点布光预设",
            "按 composition.json 自动拼装完整模型",
        ],
        palette="blue",
        parent="col_3a",
        accent_stripe=True,
    )
    d.add_card(
        "c3a_inspector",
        x=68, y=954, w=412, h=104,
        title="拓扑与挂载点只读检视器",
        lines=[
            "显示顶点数、包围盒与骨骼枢轴辅助线",
            "严格只读浏览，不携带任何交互玩法状态",
        ],
        palette="neutral",
        parent="col_3a",
    )
    d.add_edge("e_3a_1", source="c3a_loader", target="c3a_viewer", kind="subtle")
    d.add_edge("e_3a_2", source="c3a_viewer", target="c3a_inspector", kind="subtle")

    # 3B: 独立试玩入口（标题内含 playtest.html，避免右上角与浮动红标贴近）
    d.add_swimlane(
        "col_3b",
        x=526, y=662, w=504, h=420,
        title="3B · 独立试玩入口（playtest.html）",
        subtitle="",
        palette="amber",
        header_style="bar",
        badge_text="债③ 单文件膨胀",
        badge_palette="danger",
    )
    d.add_card(
        "c3b_mono",
        x=548, y=714, w=460, h=104,
        title="playtest_app.js（2400+ 行单文件巨石）",
        lines=[
            "输入监听、物理步进、相机跟随与开火混杂",
            "新增载具或人形动作需直接侵入主循环分支",
        ],
        palette="danger",
        parent="col_3b",
        dashed=True,
        fill_mode="tint",
        accent_stripe=True,
    )
    d.add_card(
        "c3b_ctrl",
        x=548, y=836, w=460, h=102,
        title="硬编码骨骼与控制逻辑",
        lines=[
            "直接按魔法字符串查找 Turret / Wheel 节点",
            "相对路径写死，换目录或嵌入大世界即失效",
        ],
        palette="amber",
        parent="col_3b",
        accent_stripe=True,
    )
    d.add_card(
        "c3b_arena",
        x=548, y=956, w=460, h=102,
        title="私有靶场、弹丸与特效混写",
        lines=[
            "测试地形、炮口焰与计分靶标硬绑定主入口",
            "与可复用试玩能力未隔离，难以对外输出",
        ],
        palette="amber",
        parent="col_3b",
    )
    d.add_edge("e_3b_1", source="c3b_mono", target="c3b_ctrl", kind="subtle")
    d.add_edge("e_3b_2", source="c3b_ctrl", target="c3b_arena", kind="subtle")

    # 3B <-> 3C 红色零共享断层墙
    d.add_fault_wall(
        "fault_3b_3c",
        x=1046, y=784, w=108, h=172,
        title="零共享",
        lines=["无插件契约", "3B↔3C", "逻辑无法复用"],
        badge_text="债④ 断层",
        top_y=668,
        bottom_y=1078,
        palette="danger",
    )

    # 3C: 外部大世界入口
    d.add_swimlane(
        "col_3c",
        x=1170, y=662, w=464, h=420,
        title="3C · 外部大世界入口",
        subtitle="world/index.html",
        palette="purple",
        header_style="bar",
    )
    d.add_card(
        "c3c_world",
        x=1192, y=714, w=420, h=96,
        title="大世界主循环与开放地形",
        lines=[
            "独立维护渲染管线、昼夜光照与区块加载",
            "需要安全挂载外部载具/角色而不被反向污染",
        ],
        palette="purple",
        parent="col_3c",
        accent_stripe=True,
    )
    d.add_card(
        "c3c_dup_ctrl",
        x=1192, y=830, w=420, h=104,
        title="重复实现的操控与物理脚本",
        lines=[
            "因无法复用 3B 逻辑，被迫重写移动与开火",
            "手感与参数长期分叉，双份维护成本高昂",
        ],
        palette="danger",
        parent="col_3c",
        dashed=True,
        fill_mode="tint",
    )
    d.add_card(
        "c3c_mount_gap",
        x=1192, y=954, w=420, h=104,
        title="缺失只读挂载适配接口",
        lines=[
            "未抽象 IWorldMount 地形/碰撞只读契约",
            "直接从本地副本加载 GLB，脱离 SSOT 管控",
        ],
        palette="purple",
        parent="col_3c",
    )
    d.add_edge("e_3c_1", source="c3c_world", target="c3c_dup_ctrl", kind="subtle")
    d.add_edge("e_3c_2", source="c3c_dup_ctrl", target="c3c_mount_gap", kind="subtle")

    # =========================================================================
    # Layer 2 -> Layer 3 跨层依赖总线 (宽敞走廊 y=580..662)
    # =========================================================================
    d.add_edge(
        "e_l2_to_3a",
        source="l2_manifest", target="col_3a",
        points=[(240, 534), (240, 622), (274, 622), (274, 662)],
        kind="async",
        label="按契约 fetch 清单与 GLB",
        label_pos=(258, 622),
    )
    d.add_edge(
        "e_l2_to_3b_debt",
        source="l2_glb", target="col_3b",
        points=[(600, 534), (600, 622), (710, 622), (710, 662)],
        kind="danger",
        label="债② 硬编码相对路径直读",
        label_pos=(660, 622),
    )
    d.add_edge(
        "e_l2_comp_to_3b",
        source="l2_comp", target="col_3b",
        points=[(1048, 534), (1048, 608), (850, 608), (850, 662)],
        kind="subtle",
        label="部分读取装配树",
        label_pos=(960, 608),
    )
    d.add_edge(
        "e_l2_copy_to_3c",
        source="l2_debt_copy", target="col_3c",
        points=[(1439, 534), (1439, 622), (1402, 622), (1402, 662)],
        kind="danger",
        label="债① 读本地拷贝（脱离 SSOT）",
        label_pos=(1420, 622),
    )

    # =========================================================================
    # Bottom Legend Bar (y=1104, h=46)
    # =========================================================================
    d.add_legend(
        items=[
            {"kind": "solid", "label": "离线构建与同步产物"},
            {"kind": "async", "label": "标准契约加载（解耦）"},
            {"kind": "success", "label": "门禁通过放行"},
            {"kind": "danger", "label": "结构债 / 硬编码耦合"},
            {"kind": "badge", "palette": "danger", "glyph": "✕", "label": "3B↔3C 零共享断层"},
        ],
        x=46, y=1104, w=1588, h=46,
        title="图例说明",
        right_note="layered-arch.drawio.svg · slate-light",
    )

    return d


def main() -> None:
    out_svg = HERE / "layered-arch.drawio.svg"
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
