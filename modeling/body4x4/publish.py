"""登记可独立检视的四门车身骨架及装车后的试玩展品。"""

from pathlib import Path
from modeling.chassis4x4.publish import VehiclePublication, main

BODY = "vehicles.body_frame_4x4"
ASSEMBLY = "vehicles.body_on_chassis_4x4"

PUBLICATION = VehiclePublication(
    assembly=ASSEMBLY,
    products={
        ASSEMBLY: (
            "4×4 越野车身与底盘总成",
            "四门车身骨架经隔振座连接滚动底盘，可检视轮罩、门洞并试玩转向与悬挂。",
        ),
        BODY: (
            "四门越野车身骨架",
            "包含带加强筋的地板、轮罩、门槛、门柱、风挡框和车顶骨架。",
        ),
    },
    media=Path("assets/vehicles/components/body_frame_4x4"),
    subcategory="四驱越野车身",
    tags=("越野车", "车身骨架"),
    external="vehicles.rolling_chassis_4x4",
    slots={"chassis": "滚动底盘"},
)

if __name__ == "__main__":
    main(PUBLICATION)
