"""登记开合式四门整车及可分别查看的前后门样件。"""

from pathlib import Path

from modeling.chassis4x4.publish import VehiclePublication, main
from .publish import ASSEMBLY as OPEN_BODY

ASSEMBLY = "vehicles.four_door_4x4"
FRONT = "vehicles.front_door_4x4"
REAR = "vehicles.rear_door_4x4"

PUBLICATION = VehiclePublication(
    assembly=ASSEMBLY,
    products={
        ASSEMBLY: (
            "4×4 越野车 · 活动车门总成",
            "四扇侧门配有连续的 EPDM 门框密封条，试玩中可逐门开合、升降车窗并驾驶底盘。",
        ),
        FRONT: ("越野车前门总成", "左前门样件，包含弧形侧窗、内外门板、拉手、铰链及固定在门框上的 EPDM 密封条。"),
        REAR: ("越野车后门总成", "左后门下缘随轮罩收窄，配有独立玻璃导轨、固定小窗和连续的 EPDM 门框密封条。"),
    },
    media=Path("assets/vehicles/components/four_door_4x4"),
    subcategory="四驱越野车身",
    tags=("越野车", "侧门", "升降车窗"),
    external=OPEN_BODY,
    slots={"mounted_body": "车身与滚动底盘"},
    product_slots={
        "front_left": (FRONT, "左前门"),
        "front_right": (FRONT, "右前门（镜像）"),
        "rear_left": (REAR, "左后门"),
        "rear_right": (REAR, "右后门（镜像）"),
    },
)

if __name__ == "__main__":
    main(PUBLICATION)
