#!/usr/bin/env python3
"""
Seed Example 2: plugin-kernel (x-dark)
试玩微内核 + 正交能力插件 + 外部只读挂载目标架构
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
        height=1092,
        title="试玩微内核 + 正交能力插件 + 外部只读挂载目标架构",
        subtitle="以 PlaytestKernel 消除 3B↔3C 断层：外部本体资产与大世界严格只读挂载，能力通过契约正交组合",
        theme="x-dark",
        page_name="Plugin Kernel Architecture",
        corner_badge={
            "badge_text": "架构铁律",
            "lines": [
                "本体资产池与外部大世界严格只读挂载",
                "零反向侵入 · 能力插件按契约自由拼装",
            ],
            "palette": "blue",
            "width": 412,
        },
    )

    # =========================================================================
    # Top Swimlane: 外部只读挂载层 (y=98, h=190)
    # =========================================================================
    d.add_swimlane(
        "layer_mount",
        x=46, y=98, w=1588, h=190,
        title="外部只读挂载层（Read-Only External Mounts）",
        subtitle="Zero Reverse Invasion  ·  仅向下提供只读资产句柄与世界上下文",
        palette="slate",
        header_style="pill",
    )

    d.add_stencil(
        "ext_assets",
        "infra/external-mount",
        x=68, y=150, w=456, h=116,
        title=".agents/assets/3d-viz/（本体资产池）",
        lines=[
            "单一事实源：manifest.json + 原子 GLB + composition.json",
            "严格只读挂载：禁止写入试玩状态、弹丸或私有场景",
        ],
        palette="teal",
        parent="layer_mount",
        mono_title=True,
    )
    d.add_card(
        "mount_contract",
        x=556, y=150, w=452, h=116,
        title="IWorldMount & IAssetResolver",
        lines=[
            "最小只读适配契约：注入 scene / camera / clock",
            "暴露 getGroundHeight(x,z) 与碰撞射线查询",
            "保证微内核既可独立运行，也可零侵入嵌入大世界",
        ],
        palette="blue",
        parent="layer_mount",
        fill_mode="tint",
        dashed=True,
        mono_title=True,
        status_tag="只读契约",
    )
    d.add_stencil(
        "ext_world",
        "infra/browser-client",
        x=1100, y=148, w=512, h=120,
        title="外部大世界宿主（world/index.html）",
        lines=[
            "独立维护开放地形、昼夜光照与渲染主循环",
            "通过 IWorldMount 挂载微内核，共享同一套交互手感",
        ],
        palette="purple",
        parent="layer_mount",
    )

    # 外部层内部契约关联（92px 宽敞间距，胶囊不压两边边框）
    d.add_edge(
        "e_world_to_contract",
        source="ext_world", target="mount_contract",
        kind="async",
        label="实现适配",
        label_pos=(1054, 208),
    )

    # =========================================================================
    # Middle Swimlane: 微内核宿主层 PlaytestKernel (y=360, h=218)
    # 使用 bar 顶栏并精简右侧副标题，让上方 3 条落线 100% 从纯色空白穿过
    # =========================================================================
    d.add_swimlane(
        "layer_kernel",
        x=46, y=360, w=1588, h=218,
        title="微内核宿主层 · PlaytestKernel",
        subtitle="core/playtest-kernel.ts",
        palette="blue",
        header_style="bar",
    )

    d.add_card(
        "k_lifecycle",
        x=68, y=416, w=352, h=136,
        title="Lifecycle & Tick Scheduler",
        lines=[
            "统一管理 mount / start / pause / dispose",
            "固定时间步长驱动，按插件声明拓扑排序",
            "销毁时自动回收事件监听与私有场景对象",
        ],
        palette="blue",
        parent="layer_kernel",
        accent_stripe=True,
        mono_title=True,
        status_tag="核心",
    )
    d.add_stencil(
        "k_bus",
        "infra/message-queue",
        x=452, y=418, w=364, h=132,
        title="Input & Semantic Event Bus",
        lines=[
            "统一键鼠 / 手柄输入映射与焦点仲裁",
            "发布语义事件（move / aim / fire / jump）",
            "插件间仅通过事件解耦通信，禁止互相 import",
        ],
        palette="indigo",
        parent="layer_kernel",
        mono_title=True,
    )
    d.add_card(
        "k_camera",
        x=848, y=416, w=364, h=136,
        title="GTA Camera & Rig Controller",
        lines=[
            "弹簧臂第三人称跟随、自由环视与瞄准镜视角",
            "基于 IWorldMount 射线检测防地形穿墙",
            "支持载具与人形角色间平滑切换镜头锚点",
        ],
        palette="teal",
        parent="layer_kernel",
        accent_stripe=True,
        mono_title=True,
    )
    d.add_card(
        "k_assembler",
        x=1244, y=416, w=368, h=136,
        title="Declarative Rig Assembler",
        lines=[
            "只读解析 composition.json 组装 Three.js 节点树",
            "自动提取命名槽位（turret / wheel / foot）",
            "向已挂载插件暴露标准化的 RigHandle 句柄",
        ],
        palette="emerald",
        parent="layer_kernel",
        accent_stripe=True,
        mono_title=True,
    )

    # 内核模块间协作流
    d.add_edge("e_k_1", source="k_lifecycle", target="k_bus", kind="solid")
    d.add_edge("e_k_2", source="k_bus", target="k_camera", kind="solid")
    d.add_edge("e_k_3", source="k_camera", target="k_assembler", kind="subtle")

    # Top -> Middle 跨层只读契约总线 (走廊 y=288..360，落点全部避开 bar 左右文字)
    d.add_edge(
        "e_contract_to_kernel",
        source="mount_contract", target="k_lifecycle",
        points=[(730, 266), (730, 306), (344, 306), (344, 416)],
        kind="async",
        label="注入只读世界上下文",
        label_pos=(476, 306),
    )
    d.add_edge(
        "e_assets_to_assembler",
        source="ext_assets", target="k_assembler",
        points=[(268, 266), (268, 336), (1328, 336), (1328, 416)],
        kind="async",
        label="只读拉取 manifest & 原子 GLB（零反向写入）",
        label_pos=(630, 336),
    )
    d.add_edge(
        "e_contract_to_cam",
        source="mount_contract", target="k_camera",
        points=[(860, 266), (860, 314), (1030, 314), (1030, 416)],
        kind="async",
        label="地面高度与碰撞查询",
        label_pos=(1030, 314),
    )

    # =========================================================================
    # Bottom Left: 正交能力插件槽 (y=646, h=354, w=1084)
    # 留出 102px 中央走廊 (x=1130..1232) 让 cannon-fire -> 私有弹丸池直连不压框
    # =========================================================================
    d.add_swimlane(
        "layer_plugins",
        x=46, y=646, w=1084, h=354,
        title="正交能力插件槽（Composable Capability Plugins）",
        subtitle="plugins/*.ts  ·  单职责能力单元，按声明动态拼装",
        palette="indigo",
        header_style="pill",
    )

    # Row 1 (3 个插件)
    d.add_card(
        "plg_track",
        x=68, y=702, w=328, h=126,
        title="track-drive",
        lines=[
            "履带差速转向、坡度贴合与打滑阻尼",
            "订阅 move/turn → 驱动底盘刚体",
            "依赖句柄：chassis + groundQuery",
        ],
        palette="indigo",
        parent="layer_plugins",
        accent_stripe=True,
        mono_title=True,
        status_tag="载具移动",
    )
    d.add_card(
        "plg_wheel",
        x=424, y=702, w=328, h=126,
        title="wheel-spin",
        lines=[
            "多轴车轮转速与前轮阿克曼转向角",
            "监听速度标量 → 更新轮毂与悬架",
            "可与 track-drive 互斥或组合挂载",
        ],
        palette="blue",
        parent="layer_plugins",
        accent_stripe=True,
        mono_title=True,
        status_tag="轮系运动",
    )
    d.add_card(
        "plg_turret",
        x=780, y=702, w=328, h=126,
        title="turret-aim",
        lines=[
            "炮塔水平 360° 回转与炮管俯仰限位",
            "读取相机准星射线 → 平滑瞄准点",
            "发布 aimReady 供开火插件消费",
        ],
        palette="teal",
        parent="layer_plugins",
        accent_stripe=True,
        mono_title=True,
        status_tag="瞄准控制",
    )

    # Row 2 (biped-parkour | Capability Registry | cannon-fire 紧邻右侧私有资产空间)
    d.add_card(
        "plg_parkour",
        x=68, y=852, w=328, h=126,
        title="biped-parkour",
        lines=[
            "二足行走、冲刺、跳跃与落地缓冲 IK",
            "与载具插件共享同一套输入总线与镜头",
            "支持一键切换「人形 / 载具」控制权",
        ],
        palette="emerald",
        parent="layer_plugins",
        accent_stripe=True,
        mono_title=True,
        status_tag="人形跑酷",
    )
    d.add_stencil(
        "plg_router",
        "agent/skill-router",
        x=424, y=854, w=328, h=122,
        title="Capability Registry",
        lines=[
            "读取 manifest 能力声明（capabilities）",
            "按依赖顺序动态实例化对应插件组合",
        ],
        palette="purple",
        parent="layer_plugins",
        mono_title=True,
    )
    d.add_card(
        "plg_cannon",
        x=780, y=852, w=328, h=126,
        title="cannon-fire",
        lines=[
            "主炮冷却、车体后坐脉冲与弹道计算",
            "仅向右侧私有资产池申请弹丸与火光",
            "绝不修改或污染本体 GLB 资产目录",
        ],
        palette="amber",
        parent="layer_plugins",
        accent_stripe=True,
        mono_title=True,
        status_tag="武器开火",
    )

    # =========================================================================
    # Bottom Right: 试玩私有资产空间 (x=1232, y=646, w=402, h=354)
    # =========================================================================
    d.add_swimlane(
        "layer_private",
        x=1232, y=646, w=402, h=354,
        title="试玩私有资产空间",
        subtitle="playtest/private/",
        palette="amber",
        header_style="pill",
    )

    d.add_card(
        "priv_fx",
        x=1254, y=702, w=358, h=76,
        title="弹丸、炮口火光与命中粒子池",
        lines=[
            "对象池复用 · 严格隔离于本体 3D 资产库",
        ],
        palette="amber",
        parent="layer_private",
        accent_stripe=True,
        status_tag="对象池",
    )
    d.add_card(
        "priv_target",
        x=1254, y=794, w=358, h=76,
        title="可破坏靶标与试玩计分板",
        lines=[
            "仅独立试玩页加载，大世界挂载时可关闭",
        ],
        palette="amber",
        parent="layer_private",
        accent_stripe=True,
    )
    d.add_stencil(
        "priv_arena",
        "infra/database",
        x=1254, y=886, w=358, h=96,
        title="Demo 测试场地与调试预设",
        lines=[
            "斜坡 / 障碍物 / 物理参数热调试配置",
        ],
        palette="slate",
        parent="layer_private",
    )

    # =========================================================================
    # Middle -> Bottom 总线 (走廊 y=578..646)
    # =========================================================================
    d.add_edge(
        "e_kernel_to_plugins",
        source="k_lifecycle", target="layer_plugins",
        points=[(244, 552), (244, 612), (244, 646)],
        kind="solid",
        label="register(ctx) / tick(dt)",
        label_pos=(244, 612),
    )
    d.add_edge(
        "e_bus_to_plugins",
        source="k_bus", target="layer_plugins",
        points=[(634, 550), (634, 612), (634, 646)],
        kind="solid",
        label="语义事件广播",
        label_pos=(634, 612),
    )
    d.add_edge(
        "e_assembler_to_router",
        source="k_assembler", target="layer_plugins",
        points=[(1360, 552), (1360, 612), (944, 612), (944, 646)],
        kind="success",
        label="分发 RigHandle 与能力声明",
        label_pos=(1062, 612),
    )
    d.add_edge(
        "e_assembler_to_private",
        source="k_assembler", target="layer_private",
        points=[(1470, 552), (1470, 612), (1433, 612), (1433, 646)],
        kind="subtle",
        label="按需挂载 Demo 场",
        label_pos=(1456, 612),
    )
    # cannon-fire -> 私有弹丸池（穿过 102px 宽中央走廊，胶囊居中零压框）
    d.add_edge(
        "e_cannon_to_fx",
        source="plg_cannon", target="priv_fx",
        points=[(1108, 915), (1181, 915), (1181, 740), (1254, 740)],
        kind="success",
        label="申请弹丸/火光",
        label_pos=(1181, 826),
    )

    # =========================================================================
    # Bottom Legend Bar (y=1024, h=46)
    # =========================================================================
    d.add_legend(
        items=[
            {"kind": "async", "label": "只读挂载契约（零反向侵入）"},
            {"kind": "solid", "label": "微内核调度与事件总线"},
            {"kind": "success", "label": "RigHandle 分发 / 私有对象池"},
            {"kind": "swatch", "palette": "indigo", "label": "正交能力插件"},
            {"kind": "swatch", "palette": "amber", "label": "试玩私有隔离区"},
        ],
        x=46, y=1024, w=1588, h=46,
        title="图例说明",
        right_note="plugin-kernel.drawio.svg · x-dark",
    )

    return d


def main() -> None:
    out_svg = HERE / "plugin-kernel.drawio.svg"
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
