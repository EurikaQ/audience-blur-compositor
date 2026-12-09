from dataclasses import dataclass, field
from enum import Enum
from pathlib import Path
from typing import List, Optional

from app.models.project_params import ExportParams, VisualParams


class RenderJobStatus(str, Enum):
    PENDING = "pending"
    RUNNING = "running"
    COMPLETED = "completed"
    CANCELLED = "cancelled"
    FAILED = "failed"


@dataclass
class RenderProgress:
    frame: int = 0
    total_frames: int = 0
    fps: float = 0.0
    speed: float = 0.0
    out_time_sec: float = 0.0
    total_duration_sec: float = 0.0
    progress_ratio: float = 0.0
    eta_sec: Optional[float] = None


@dataclass
class RenderJob:
    source_path: Path
    mask_path: Path
    visual_params: VisualParams
    export_params: ExportParams
    output_paths: List[Path] = field(default_factory=list)
    status: RenderJobStatus = RenderJobStatus.PENDING
    error_message: str = ""
