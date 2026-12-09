from dataclasses import dataclass
from typing import Dict

from app.models.project_params import ExportPresetId, VideoCodec


@dataclass(frozen=True)
class EncodeSpec:
    label: str
    suffix: str
    codec: VideoCodec
    cq: int
    maxrate_mbps: int
    bufsize_mbps: int
    preset: str = "p6"
    tune: str = "hq"
    scale_short_side: int = 0  # 0 means keep original resolution
    level: str = ""
    hvc1_tag: bool = False


PRESET_DESCRIPTIONS: Dict[ExportPresetId, str] = {
    ExportPresetId.X_4K60: (
        "維持原片 4K / 60fps、Rec.709 色彩標記與 faststart。"
        "H.264 NVENC 相容性最穩；HEVC NVENC (hvc1) 檔案較小、散景抗色帶更佳。"
    ),
    ExportPresetId.TIKTOK_1080P60: (
        "等比例縮放短邊至 1080（直拍 1080×1920，Lanczos）、60fps、"
        "H.264 NVENC 18 Mbps 上限。"
    ),
    ExportPresetId.DUAL_X_TIKTOK: (
        "單次濾鏡合成 + split 雙路 NVENC 同步編碼，一次輸出 X 4K60 與 TikTok 1080p60 兩個檔案。"
    ),
    ExportPresetId.CUSTOM: (
        "自訂編碼器、CQ 品質值、碼率上限與輸出短邊解析度。"
    ),
}


def build_x_spec(codec: VideoCodec) -> EncodeSpec:
    if codec == VideoCodec.HEVC_NVENC:
        return EncodeSpec(
            label="X 4K 60fps (HEVC)",
            suffix="_X_4K60_HEVC",
            codec=VideoCodec.HEVC_NVENC,
            cq=21,
            maxrate_mbps=35,
            bufsize_mbps=50,
            level="",
            hvc1_tag=True,
        )
    return EncodeSpec(
        label="X 4K 60fps (H.264)",
        suffix="_X_4K60",
        codec=VideoCodec.H264_NVENC,
        cq=19,
        maxrate_mbps=40,
        bufsize_mbps=60,
        level="5.2",
        hvc1_tag=False,
    )


def build_tiktok_spec() -> EncodeSpec:
    return EncodeSpec(
        label="TikTok 1080p 60fps",
        suffix="_TikTok_1080p60",
        codec=VideoCodec.H264_NVENC,
        cq=19,
        maxrate_mbps=18,
        bufsize_mbps=30,
        scale_short_side=1080,
        level="4.2",
        hvc1_tag=False,
    )


def build_custom_spec(
    codec: VideoCodec,
    cq: int,
    maxrate_mbps: int,
    scale_short_side: int,
) -> EncodeSpec:
    is_hevc = codec == VideoCodec.HEVC_NVENC
    return EncodeSpec(
        label="自訂輸出",
        suffix="_blur_custom",
        codec=codec,
        cq=cq,
        maxrate_mbps=maxrate_mbps,
        bufsize_mbps=max(maxrate_mbps + 10, int(maxrate_mbps * 1.5)),
        scale_short_side=scale_short_side,
        level="" if is_hevc else ("4.2" if 0 < scale_short_side <= 1080 else "5.2"),
        hvc1_tag=is_hevc,
    )
