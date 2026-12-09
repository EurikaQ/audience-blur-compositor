from dataclasses import dataclass
from enum import Enum


class MaskRangeMode(str, Enum):
    AUTO = "auto"
    LIMITED_TO_FULL = "limited_to_full"
    NONE = "none"


class PreviewMode(str, Enum):
    COMPOSITE = "composite"
    SOURCE = "source"
    MASK_OVERLAY = "mask_overlay"
    MASK_ONLY = "mask_only"


class ExportPresetId(str, Enum):
    X_4K60 = "x_4k60"
    TIKTOK_1080P60 = "tiktok_1080p60"
    DUAL_X_TIKTOK = "dual_x_tiktok"
    CUSTOM = "custom"


class VideoCodec(str, Enum):
    H264_NVENC = "h264_nvenc"
    HEVC_NVENC = "hevc_nvenc"


class ChromaPrecision(str, Enum):
    YUV420 = "yuv420p"
    YUV444 = "yuv444p"


@dataclass
class VisualParams:
    blur_strength: float = 20.0          # 0.0 ~ 50.0
    mask_feather: float = 3.0            # 0.0 ~ 15.0 px
    mask_expand: float = 0.0             # -10.0 ~ +10.0 px (negative=erode, positive=dilate)
    invert_mask: bool = False
    bg_dimming: float = 0.0              # -35.0 ~ 0.0 (%)
    bg_saturation: float = 0.0           # -50.0 ~ +20.0 (%)
    mask_range_mode: MaskRangeMode = MaskRangeMode.AUTO
    chroma_precision: ChromaPrecision = ChromaPrecision.YUV420
    hdr_tonemap: bool = True             # Auto tone-map HDR (HLG/PQ/BT.2020) to Rec.709 SDR


@dataclass
class ExportParams:
    preset: ExportPresetId = ExportPresetId.X_4K60
    x_codec: VideoCodec = VideoCodec.H264_NVENC
    custom_codec: VideoCodec = VideoCodec.H264_NVENC
    custom_cq: int = 19
    custom_maxrate_mbps: int = 40
    custom_scale_short_side: int = 0     # 0 = keep source resolution
    output_dir: str = ""
    base_name: str = ""
