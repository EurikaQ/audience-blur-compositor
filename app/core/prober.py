import json
import subprocess
from pathlib import Path
from typing import Any, Dict, Optional

from app.models.media_info import AudioStreamInfo, MediaInfo, VideoStreamInfo


def parse_fraction(frac_str: str) -> float:
    if not frac_str or frac_str in ("0/0", "N/A"):
        return 0.0
    if "/" in frac_str:
        num, den = frac_str.split("/", 1)
        try:
            d = float(den)
            return float(num) / d if d != 0 else 0.0
        except ValueError:
            return 0.0
    try:
        return float(frac_str)
    except ValueError:
        return 0.0


def extract_rotation(stream: Dict[str, Any]) -> int:
    """Extract normalized rotation (0, 90, 180, 270) from stream tags or side_data."""
    raw_rot: Optional[float] = None

    tags = stream.get("tags") or {}
    if "rotate" in tags:
        try:
            raw_rot = float(tags["rotate"])
        except (TypeError, ValueError):
            pass

    if raw_rot is None:
        for side in stream.get("side_data_list") or []:
            if "rotation" in side:
                try:
                    raw_rot = float(side["rotation"])
                    break
                except (TypeError, ValueError):
                    pass

    if raw_rot is None:
        return 0

    normalized = int(round(raw_rot)) % 360
    if normalized in (90, 180, 270):
        return normalized
    # Snap to nearest 90 degrees just in case
    return (int(round(normalized / 90.0)) * 90) % 360


def parse_ffprobe_json(path: Path, data: Dict[str, Any]) -> MediaInfo:
    streams = data.get("streams") or []
    fmt = data.get("format") or {}

    video_stream = next(
        (
            s
            for s in streams
            if s.get("codec_type") == "video"
            and not (s.get("disposition") or {}).get("attached_pic")
        ),
        None,
    )
    if video_stream is None:
        video_stream = next((s for s in streams if s.get("codec_type") == "video"), None)
    if video_stream is None:
        raise ValueError(f"檔案中找不到視訊軌：{path.name}")

    audio_stream = next((s for s in streams if s.get("codec_type") == "audio"), None)

    coded_width = int(video_stream.get("width") or 0)
    coded_height = int(video_stream.get("height") or 0)
    if coded_width <= 0 or coded_height <= 0:
        raise ValueError(f"無法解析視訊解析度：{path.name}")

    rotation = extract_rotation(video_stream)

    fps_str = video_stream.get("avg_frame_rate") or video_stream.get("r_frame_rate") or "0/0"
    fps = parse_fraction(fps_str)
    if fps <= 0.0:
        fps_str = video_stream.get("r_frame_rate") or "0/0"
        fps = parse_fraction(fps_str)

    duration = 0.0
    for candidate in (video_stream.get("duration"), fmt.get("duration")):
        if candidate not in (None, "N/A", ""):
            try:
                duration = float(candidate)
                if duration > 0:
                    break
            except ValueError:
                pass

    frame_count = 0
    nb_frames = video_stream.get("nb_frames")
    if nb_frames not in (None, "N/A", ""):
        try:
            frame_count = int(nb_frames)
        except ValueError:
            frame_count = 0
    if frame_count <= 0 and duration > 0 and fps > 0:
        frame_count = int(round(duration * fps))

    size_bytes = 0
    if fmt.get("size") not in (None, "N/A", ""):
        try:
            size_bytes = int(fmt["size"])
        except ValueError:
            size_bytes = 0

    video_info = VideoStreamInfo(
        codec_name=str(video_stream.get("codec_name") or "unknown"),
        coded_width=coded_width,
        coded_height=coded_height,
        rotation=rotation,
        fps=fps,
        fps_str=fps_str,
        frame_count=frame_count,
        duration=duration,
        pix_fmt=str(video_stream.get("pix_fmt") or "yuv420p"),
        color_range=str(video_stream.get("color_range") or "unknown"),
        color_space=str(video_stream.get("color_space") or "unknown"),
        color_primaries=str(video_stream.get("color_primaries") or "unknown"),
        color_transfer=str(video_stream.get("color_transfer") or "unknown"),
    )

    audio_info: Optional[AudioStreamInfo] = None
    if audio_stream is not None:
        br = None
        if audio_stream.get("bit_rate") not in (None, "N/A", ""):
            try:
                br = int(audio_stream["bit_rate"])
            except ValueError:
                br = None
        audio_info = AudioStreamInfo(
            codec_name=str(audio_stream.get("codec_name") or "unknown"),
            channels=int(audio_stream.get("channels") or 0),
            sample_rate=int(audio_stream.get("sample_rate") or 0),
            bit_rate=br,
        )

    return MediaInfo(
        path=path,
        format_name=str(fmt.get("format_name") or ""),
        duration=duration,
        size_bytes=size_bytes,
        video=video_info,
        audio=audio_info,
    )


def probe_media(ffprobe_path: str, file_path: str | Path) -> MediaInfo:
    path = Path(file_path)
    if not path.is_file():
        raise FileNotFoundError(f"找不到檔案：{path}")

    cmd = [
        ffprobe_path,
        "-v", "error",
        "-print_format", "json",
        "-show_format",
        "-show_streams",
        str(path),
    ]

    startupinfo = None
    creationflags = 0
    if hasattr(subprocess, "STARTUPINFO"):
        startupinfo = subprocess.STARTUPINFO()
        startupinfo.dwFlags |= subprocess.STARTF_USESHOWWINDOW
        creationflags = getattr(subprocess, "CREATE_NO_WINDOW", 0)

    proc = subprocess.run(
        cmd,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=15.0,
        startupinfo=startupinfo,
        creationflags=creationflags,
    )
    if proc.returncode != 0:
        err = (proc.stderr or "").strip()
        raise RuntimeError(f"ffprobe 解析失敗：{err or f'exit {proc.returncode}'}")

    data = json.loads(proc.stdout)
    return parse_ffprobe_json(path, data)
