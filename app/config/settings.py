import json
from dataclasses import asdict, dataclass
from pathlib import Path


SETTINGS_FILE = Path(__file__).resolve().parents[2] / "settings.json"


@dataclass
class AppSettings:
    language: str = "zh_TW"
    ffmpeg_path: str = ""
    ffprobe_path: str = ""
    last_output_dir: str = ""
    auto_preview: bool = True
    blur_strength: float = 20.0
    mask_feather: float = 3.0
    mask_expand: float = 0.0
    bg_dimming: float = 0.0
    bg_saturation: float = 0.0
    mask_range_mode: str = "auto"
    hdr_tonemap: bool = True
    chroma_precision: str = "yuv420p"
    ai_model_size: str = "facebook/sam2.1-hiera-small"
    ai_fast_stride: bool = False
    export_preset: str = "x_4k60"
    x_codec: str = "h264_nvenc"
    custom_codec: str = "h264_nvenc"
    custom_cq: int = 19
    custom_maxrate_mbps: int = 40
    custom_scale_short_side: int = 0
    window_width: int = 1320
    window_height: int = 860
    window_maximized: bool = False
    splitter_left: int = 740
    splitter_right: int = 560


def load_settings(path: Path = SETTINGS_FILE) -> AppSettings:
    if not path.exists():
        return AppSettings()
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        valid = {k: v for k, v in data.items() if k in AppSettings.__dataclass_fields__}
        return AppSettings(**valid)
    except Exception:
        return AppSettings()


def save_settings(settings: AppSettings, path: Path = SETTINGS_FILE) -> None:
    try:
        path.write_text(
            json.dumps(asdict(settings), ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
    except Exception:
        pass
