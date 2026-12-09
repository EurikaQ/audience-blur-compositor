from dataclasses import dataclass
from pathlib import Path
from typing import Optional

from app.config.i18n import tr


@dataclass(frozen=True)
class VideoStreamInfo:
    codec_name: str
    coded_width: int
    coded_height: int
    rotation: int  # Normalized to 0, 90, 180, 270
    fps: float
    fps_str: str
    frame_count: int
    duration: float
    pix_fmt: str = "yuv420p"
    color_range: str = "unknown"  # "tv", "pc", or "unknown"
    color_space: str = "unknown"
    color_primaries: str = "unknown"
    color_transfer: str = "unknown"

    @property
    def effective_width(self) -> int:
        return self.coded_height if self.rotation in (90, 270) else self.coded_width

    @property
    def effective_height(self) -> int:
        return self.coded_width if self.rotation in (90, 270) else self.coded_height

    @property
    def is_portrait(self) -> bool:
        return self.effective_height > self.effective_width

    @property
    def orientation_label(self) -> str:
        if self.effective_height > self.effective_width:
            return tr("media_portrait")
        if self.effective_width > self.effective_height:
            return tr("media_landscape")
        return tr("media_square")

    @property
    def resolution_label(self) -> str:
        rot_note = tr("media_rot", deg=self.rotation) if self.rotation else ""
        return f"{self.effective_width}×{self.effective_height} {self.orientation_label}{rot_note}"

    @property
    def is_hdr(self) -> bool:
        trc = self.color_transfer.lower()
        prim = self.color_primaries.lower()
        cs = self.color_space.lower()
        return (
            trc in ("smpte2084", "arib-std-b67")
            or prim == "bt2020"
            or cs in ("bt2020nc", "bt2020c")
        )

    @property
    def hdr_label(self) -> str:
        trc = self.color_transfer.lower()
        if trc == "arib-std-b67":
            return "HLG HDR"
        if trc == "smpte2084":
            return "HDR10 (PQ)"
        if self.is_hdr:
            return "BT.2020 HDR"
        return ""


@dataclass(frozen=True)
class AudioStreamInfo:
    codec_name: str
    channels: int
    sample_rate: int
    bit_rate: Optional[int] = None

    @property
    def is_mp4_copy_safe(self) -> bool:
        return self.codec_name.lower() == "aac" and 1 <= self.channels <= 2


@dataclass(frozen=True)
class MediaInfo:
    path: Path
    format_name: str
    duration: float
    size_bytes: int
    video: VideoStreamInfo
    audio: Optional[AudioStreamInfo] = None

    @property
    def summary_text(self) -> str:
        v = self.video
        audio_txt = (
            f"{self.audio.codec_name.upper()} {self.audio.channels}ch"
            if self.audio
            else tr("media_no_audio")
        )
        hdr_part = f" · {v.hdr_label}" if v.is_hdr else ""
        frames_txt = tr("media_frames", n=v.frame_count)
        return (
            f"{v.resolution_label}{hdr_part} · {v.fps:.2f} fps · "
            f"{format_duration(self.duration)} ({frames_txt}) · {audio_txt}"
        )


def format_duration(seconds: float) -> str:
    if seconds < 0:
        seconds = 0.0
    total_ms = int(round(seconds * 1000))
    ms = total_ms % 1000
    total_sec = total_ms // 1000
    s = total_sec % 60
    total_min = total_sec // 60
    m = total_min % 60
    h = total_min // 60
    if h > 0:
        return f"{h:02d}:{m:02d}:{s:02d}.{ms // 10:02d}"
    return f"{m:02d}:{s:02d}.{ms // 10:02d}"
