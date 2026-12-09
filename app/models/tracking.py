from dataclasses import dataclass
from enum import Enum


class Sam2ModelSize(str, Enum):
    TINY = "facebook/sam2.1-hiera-tiny"
    SMALL = "facebook/sam2.1-hiera-small"
    BASE_PLUS = "facebook/sam2.1-hiera-base-plus"
    LARGE = "facebook/sam2.1-hiera-large"


SAM2_MODEL_LABELS = {
    Sam2ModelSize.TINY: "SAM 2.1 Tiny（最快，適合長片）",
    Sam2ModelSize.SMALL: "SAM 2.1 Small（速度與精度均衡，推薦）",
    Sam2ModelSize.BASE_PLUS: "SAM 2.1 Base+（高精度）",
    Sam2ModelSize.LARGE: "SAM 2.1 Large（最高精度，較耗時）",
}


@dataclass(frozen=True)
class TrackPoint:
    frame_idx: int
    obj_id: int       # 1-based object ID (1 = idol 1, 2 = idol 2, ...)
    x_norm: float     # 0.0 ~ 1.0 relative to frame width
    y_norm: float     # 0.0 ~ 1.0 relative to frame height
    label: int        # 1 = foreground (keep), 0 = background (exclude)
