"""登记带骨骼与开合动作的发动机舱、行李舱及其装车总成。"""

from pathlib import Path

from modeling.chassis4x4.publish import VehiclePublication, main
from .publish_doors import ASSEMBLY as FOUR_DOOR

ASSEMBLY = "vehicles.touring_4x4"
FRONT = "vehicles.engine_bay_4x4"
REAR = "vehicles.cargo_bay_4x4"

PUBLICATION = VehiclePublication(
    assembly=ASSEMBLY,
    products={
        ASSEMBLY: (
            "林地迷彩四驱越野车",
            "在四门越野车基础上装配动力舱和行李舱。引擎盖和尾门可独立开合，支持骨骼透视与驾驶试玩。",
        ),
        FRONT: (
            "越野车发动机舱",
            "可独立查看发动机、散热器和引擎盖内板。内嵌骨骼与开合动作。",
        ),
        REAR: (
            "越野车后备箱",
            "上掀式玻璃尾门带动两侧撑杆，开启后可查看轮罩间的载物空间、地垫及系物环。",
        ),
    },
    media=Path("assets/vehicles/components/touring_4x4"),
    subcategory="四驱越野车身",
    tags=("越野车", "发动机舱", "后备箱", "骨骼动画"),
    external=FOUR_DOOR,
    slots={"base_vehicle": "四门车身与底盘（前后舱改装基础）"},
    product_slots={"engine_bay": (FRONT, "发动机舱"), "cargo_bay": (REAR, "后备箱")},
)

if __name__ == "__main__":
    main(PUBLICATION)
