from pathlib import Path

from app.core.prober import extract_rotation, parse_ffprobe_json
from app.core.render_runner import parse_progress_block
from app.core.validator import validate_pair


def _probe_payload(w: int, h: int, rot: int, fps: str, nb_frames: str, audio: str = "aac"):
    stream_v = {
        "codec_type": "video",
        "codec_name": "h264",
        "width": w,
        "height": h,
        "avg_frame_rate": fps,
        "r_frame_rate": fps,
        "nb_frames": nb_frames,
        "duration": "10.0",
        "pix_fmt": "yuv420p",
        "color_range": "tv",
        "side_data_list": [{"rotation": rot}] if rot else [],
    }
    streams = [stream_v]
    if audio:
        streams.append(
            {
                "codec_type": "audio",
                "codec_name": audio,
                "channels": 2,
                "sample_rate": "48000",
            }
        )
    return {
        "streams": streams,
        "format": {"format_name": "mov,mp4", "duration": "10.0", "size": "123456"},
    }


def test_rotation_extraction_and_effective_dimensions():
    assert extract_rotation({"side_data_list": [{"rotation": -90}]}) == 270
    assert extract_rotation({"tags": {"rotate": "90"}}) == 90

    info = parse_ffprobe_json(
        Path("test.mov"), _probe_payload(3840, 2160, -90, "60000/1001", "600")
    )
    assert info.video.effective_width == 2160
    assert info.video.effective_height == 3840
    assert info.video.is_portrait is True
    assert abs(info.video.fps - 59.94) < 0.01


def test_validator_detects_fps_frames_and_resolution_scale():
    src = parse_ffprobe_json(
        Path("src.mov"), _probe_payload(2160, 3840, 0, "60/1", "600", audio="pcm_s24le")
    )
    mask = parse_ffprobe_json(
        Path("mask.mp4"), _probe_payload(1080, 1920, 0, "30/1", "300", audio="")
    )

    msgs = validate_pair(src, mask)
    levels = [m.level for m in msgs]
    texts = "\n".join(m.text for m in msgs)

    assert "warning" in levels
    assert "幀率不一致" in texts
    assert "總幀數有落差" in texts
    assert "自動縮放對齊" in texts
    assert "AAC 320kbps" in texts


def test_progress_parser():
    block = {
        "frame": "300",
        "fps": "120.5",
        "out_time_us": "5000000",
        "speed": "2.00x",
        "progress": "continue",
    }
    prog = parse_progress_block(block, total_frames=600, total_duration=10.0, elapsed_wall_sec=2.5)
    assert prog.frame == 300
    assert abs(prog.progress_ratio - 0.5) < 1e-4
    assert abs(prog.fps - 120.5) < 1e-4
    assert prog.eta_sec is not None and abs(prog.eta_sec - 2.5) < 0.1


def test_prober_skips_attached_pic_cover_art():
    payload = _probe_payload(2160, 3840, 0, "60/1", "600")
    cover_stream = {
        "codec_type": "video",
        "codec_name": "mjpeg",
        "width": 300,
        "height": 300,
        "disposition": {"attached_pic": 1},
    }
    payload["streams"].insert(0, cover_stream)
    info = parse_ffprobe_json(Path("with_cover.mp4"), payload)
    assert info.video.coded_width == 2160
    assert info.video.coded_height == 3840
    assert info.video.codec_name == "h264"
