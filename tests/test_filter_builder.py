from pathlib import Path

from app.core.command_builder import build_preview_command, build_render_command
from app.core.filter_builder import (
    build_composite_filtergraph,
    build_preview_filtergraph,
)
from app.models.media_info import AudioStreamInfo, MediaInfo, VideoStreamInfo
from app.models.project_params import (
    ChromaPrecision,
    ExportParams,
    ExportPresetId,
    MaskRangeMode,
    PreviewMode,
    VideoCodec,
    VisualParams,
)


def _make_media(
    name: str,
    w: int,
    h: int,
    rot: int = 0,
    fps: float = 60.0,
    color_range: str = "tv",
    audio_codec: str | None = "aac",
) -> MediaInfo:
    return MediaInfo(
        path=Path(f"D:/footage/{name}"),
        format_name="mov,mp4",
        duration=10.0,
        size_bytes=100_000,
        video=VideoStreamInfo(
            codec_name="h264",
            coded_width=w,
            coded_height=h,
            rotation=rot,
            fps=fps,
            fps_str="60/1",
            frame_count=600,
            duration=10.0,
            color_range=color_range,
        ),
        audio=(
            AudioStreamInfo(codec_name=audio_codec, channels=2, sample_rate=48000)
            if audio_codec
            else None
        ),
    )


def test_portrait_4k_composite_with_1080p_mask_and_range_stretch():
    # Source is landscape coded 3840x2160 with rotation 90 -> effective 2160x3840
    src = _make_media("fancam.mov", 3840, 2160, rot=90)
    mask = _make_media("matte.mp4", 1080, 1920, rot=0, color_range="tv", audio_codec=None)
    params = VisualParams(
        blur_strength=25.0,
        mask_feather=4.0,
        mask_expand=-2.0,
        invert_mask=True,
        bg_dimming=-15.0,
        bg_saturation=-10.0,
        mask_range_mode=MaskRangeMode.AUTO,
    )

    fg = build_composite_filtergraph(src, mask, params)

    # Effective dimensions 2160x3840 used for scaling & 1/4 blur (540x960)
    assert "scale=w=2160:h=3840" in fg
    assert "scale=w=540:h=960:flags=area" in fg
    assert "scale=w=2160:h=3840:flags=bicubic" in fg
    # Mask range stretch, invert, erode, feather, and UV plane sync
    assert "clip((val-16)*255/219,0,255)" in fg
    assert "negate" in fg
    assert "clip((val-199)*255/32,0,255)" in fg
    assert "mergeplanes=0x001020:yuv420p" in fg
    assert "maskedmerge" in fg


def test_yuv444_precision_and_pc_range_skip():
    src = _make_media("fancam.mp4", 2160, 3840)
    mask = _make_media("matte.mp4", 2160, 3840, color_range="pc", audio_codec=None)
    params = VisualParams(
        mask_range_mode=MaskRangeMode.AUTO,
        chroma_precision=ChromaPrecision.YUV444,
    )

    fg = build_composite_filtergraph(src, mask, params)
    assert "clip((val-16)*255/219,0,255)" not in fg
    assert "mergeplanes=0x001020:yuv444p" in fg
    assert "[comp_444]format=yuv420p[comp]" in fg


def test_dual_x_tiktok_split_command_and_pcm_audio_transcode():
    src = _make_media("live.mov", 2160, 3840, audio_codec="pcm_s16le")
    mask = _make_media("live_mask.mp4", 2160, 3840, audio_codec=None)
    vp = VisualParams()
    ep = ExportParams(
        preset=ExportPresetId.DUAL_X_TIKTOK,
        x_codec=VideoCodec.HEVC_NVENC,
    )

    cmd, outputs = build_render_command("ffmpeg", src, mask, vp, ep)
    joined = " ".join(cmd)

    assert len(outputs) == 2
    assert outputs[0].name == "live_X_4K60_HEVC.mp4"
    assert outputs[1].name == "live_TikTok_1080p60.mp4"
    assert "[comp]split=2[s0][s1]" in joined
    assert "hevc_nvenc" in joined
    assert "-tag:v hvc1" in joined
    assert "h264_nvenc" in joined
    assert "-c:a aac -b:a 320k" in joined
    assert "-movflags +faststart" in joined


def test_preview_modes_and_downscale():
    src = _make_media("fancam.mp4", 2160, 3840)
    mask = _make_media("matte.mp4", 1080, 1920, audio_codec=None)
    vp = VisualParams()

    for mode in PreviewMode:
        fg, label = build_preview_filtergraph(src, mask, vp, mode, max_preview_edge=1600)
        assert label == "[prev_out]"
        assert "1600" in fg

    cmd = build_preview_command("ffmpeg", src, mask, vp, 3.5, PreviewMode.MASK_OVERLAY, 0)
    assert "-vcodec" in cmd and "bmp" in cmd
    assert "pipe:1" in cmd


def test_macos_videotoolbox_and_cpu_fallback_encoders():
    src = _make_media("concert.mov", 2160, 3840)
    mask = _make_media("matte.mp4", 2160, 3840, audio_codec=None)
    vp = VisualParams()
    ep = ExportParams(preset=ExportPresetId.DUAL_X_TIKTOK, x_codec=VideoCodec.HEVC_NVENC)

    vt_cmd, _ = build_render_command("ffmpeg", src, mask, vp, ep, hw_backend="videotoolbox")
    vt_str = " ".join(vt_cmd)
    assert "hevc_videotoolbox" in vt_str
    assert "h264_videotoolbox" in vt_str
    assert "-tag:v hvc1" in vt_str

    cpu_cmd, _ = build_render_command("ffmpeg", src, mask, vp, ep, hw_backend="cpu")
    cpu_str = " ".join(cpu_cmd)
    assert "libx265" in cpu_str
    assert "libx264" in cpu_str
    assert "-tag:v hvc1" in cpu_str


def test_hevc_nvenc_disables_bframes_on_pascal_gpus():
    src = _make_media("concert.mov", 2160, 3840)
    mask = _make_media("matte.mp4", 2160, 3840, audio_codec=None)
    vp = VisualParams()
    ep = ExportParams(preset=ExportPresetId.X_4K60, x_codec=VideoCodec.HEVC_NVENC)

    cmd, _ = build_render_command(
        "ffmpeg", src, mask, vp, ep, hw_backend="nvenc", hevc_bframes_ok=False
    )
    joined = " ".join(cmd)
    assert "-c:v hevc_nvenc" in joined
    assert "-bf 0" in joined
    assert "-bf 3" not in joined


def test_hdr_chain_skips_bt2020_sdr_and_missing_zscale():
    from app.core.filter_builder import build_hdr_to_sdr_chain

    # BT.2020 primaries with bt709 transfer (SDR wide-gamut) must NOT be tone-mapped as PQ
    bt2020_sdr = MediaInfo(
        path=Path("D:/footage/sdr2020.mp4"),
        format_name="mp4",
        duration=10.0,
        size_bytes=100,
        video=VideoStreamInfo(
            codec_name="hevc",
            coded_width=2160,
            coded_height=3840,
            rotation=0,
            fps=60.0,
            fps_str="60/1",
            frame_count=600,
            duration=10.0,
            color_primaries="bt2020",
            color_space="bt2020nc",
            color_transfer="bt709",
        ),
    )
    assert bt2020_sdr.video.is_hdr is False
    assert build_hdr_to_sdr_chain(bt2020_sdr, enabled=True, has_zscale=True) == ""

    # Genuine HLG HDR produces zscale chain only when has_zscale=True
    hlg = MediaInfo(
        path=Path("D:/footage/hlg.mp4"),
        format_name="mp4",
        duration=10.0,
        size_bytes=100,
        video=VideoStreamInfo(
            codec_name="hevc",
            coded_width=2160,
            coded_height=3840,
            rotation=0,
            fps=60.0,
            fps_str="60/1",
            frame_count=600,
            duration=10.0,
            color_primaries="bt2020",
            color_space="bt2020nc",
            color_transfer="arib-std-b67",
        ),
    )
    assert hlg.video.is_hdr is True
    assert "tin=arib-std-b67" in build_hdr_to_sdr_chain(hlg, enabled=True, has_zscale=True)
    assert build_hdr_to_sdr_chain(hlg, enabled=True, has_zscale=False) == ""
