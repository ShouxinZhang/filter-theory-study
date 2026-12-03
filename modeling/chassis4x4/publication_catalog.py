"""Gallery identifiers, titles and placements for the rolling chassis."""

from pathlib import Path

ASSEMBLY = "vehicles.rolling_chassis_4x4"
WHEEL = "vehicles.all_terrain_wheel_17"
MEDIA = Path("assets/vehicles/components/rolling_chassis_4x4")
SUBCATEGORY = "四驱越野底盘"

PRODUCTS = {
    ASSEMBLY: (
        "4×4 越野滚动底盘",
        "梯形车架、前双叉臂悬挂、后整体桥与四个全地形车轮的装配模型。",
    ),
    "vehicles.ladder_frame_4x4": ("梯形车架", "纵梁、横梁及悬挂安装座。"),
    "vehicles.front_suspension_4x4": (
        "双叉臂前悬挂",
        "左右控制臂、转向节、半轴、制动器与弹性元件。",
    ),
    "vehicles.rear_axle_4x4": (
        "四驱后整体桥",
        "桥壳、差速器壳体、定位连杆与轮端制动器。",
    ),
}

WHEEL_SLOTS = {"FL": "左前轮", "FR": "右前轮", "RL": "左后轮", "RR": "右后轮"}
