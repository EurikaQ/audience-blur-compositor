from pathlib import Path
from typing import List, Tuple

from app.config.presets import (
    EncodeSpec,
    build_custom_spec,
    build_tiktok_spec,
    build_x_spec,
)
from app.core.filter_builder import (
    build_composite_filtergraph,
    build_hdr_to_sdr_chain,
    build_preview_filtergraph,
    build_scale_short_side_filter,
)
from app.models.media_info import MediaInfo
from app.models.project_params import (
    ExportParams,
    ExportPresetId,
    PreviewMode,
    VideoCodec,
    VisualParams,
)


def resolve_output_specs(
    source_info: MediaInfo,
    export_params: ExportParams,
) -> List[Tuple[EncodeSpec, Path]]:
    """Resolve one or two (EncodeSpec, output_path) targets from ExportParams."""
    out_dir = Path(export_params.output_dir) if export_params.output_dir else source_info.path.parent
    base_name = (export_params.base_name or source_info.path.stem).strip()
    if not base_name:
        base_name = source_info.path.stem

    specs: List[EncodeSpec] = []
    if export_params.preset == ExportPresetId.X_4K60:
        specs.append(build_x_spec(export_params.x_codec))
    elif export_params.preset == ExportPresetId.TIKTOK_1080P60:
        specs.append(build_tiktok_spec())
    elif export_params.preset == ExportPresetId.DUAL_X_TIKTOK:
        specs.append(build_x_spec(export_params.x_codec))
        specs.append(build_tiktok_spec())
    else:
        specs.append(
            build_custom_spec(
                codec=export_params.custom_codec,
                cq=export_params.custom_cq,
                maxrate_mbps=export_params.custom_maxrate_mbps,
                scale_short_side=export_params.custom_scale_short_side,
            )
        )

    return [(spec, out_dir / f"{base_name}{spec.suffix}.mp4") for spec in specs]


def _build_video_encode_args(
    spec: EncodeSpec,
    source_fps: float,
    hw_backend: str = "nvenc",
    hevc_bframes_ok: bool = True,
) -> List[str]:
    gop = max(30, int(round((source_fps if source_fps > 0 else 60.0) * 2.0)))
    is_hevc = spec.codec == VideoCodec.HEVC_NVENC
    common_color = [
        "-g", str(gop),
        "-pix_fmt", "yuv420p",
        "-colorspace", "bt709",
        "-color_primaries", "bt709",
        "-color_trc", "bt709",
        "-color_range", "tv",
    ]

    if hw_backend == "videotoolbox":
        vt_codec = "hevc_videotoolbox" if is_hevc else "h264_videotoolbox"
        target_br = max(8, int(round(spec.maxrate_mbps * 0.8)))
        args: List[str] = [
            "-c:v", vt_codec,
            "-allow_sw", "1",
            "-b:v", f"{target_br}M",
            "-maxrate", f"{spec.maxrate_mbps}M",
            "-bufsize", f"{spec.bufsize_mbps}M",
        ]
        if is_hevc:
            args += ["-profile:v", "main"]
            if spec.hvc1_tag:
                args += ["-tag:v", "hvc1"]
        else:
            args += ["-profile:v", "high"]
            if spec.level:
                args += ["-level:v", spec.level]
        args += common_color
        return args

    if hw_backend == "cpu":
        sw_codec = "libx265" if is_hevc else "libx264"
        args = [
            "-c:v", sw_codec,
            "-preset", "medium",
            "-crf", str(spec.cq),
            "-maxrate", f"{spec.maxrate_mbps}M",
            "-bufsize", f"{spec.bufsize_mbps}M",
        ]
        if is_hevc and spec.hvc1_tag:
            args += ["-tag:v", "hvc1"]
        elif not is_hevc:
            args += ["-profile:v", "high"]
            if spec.level:
                args += ["-level:v", spec.level]
        args += common_color
        return args

    # Default: NVIDIA NVENC
    args = [
        "-c:v", spec.codec.value,
        "-preset", spec.preset,
        "-tune", spec.tune,
    ]
    if is_hevc:
        args += ["-profile:v", "main", "-tier", "high"]
        if spec.hvc1_tag:
            args += ["-tag:v", "hvc1"]
    else:
        args += ["-profile:v", "high"]
        if spec.level:
            args += ["-level:v", spec.level]

    b_frames = "0" if (is_hevc and not hevc_bframes_ok) else "3"
    args += [
        "-rc", "vbr",
        "-cq", str(spec.cq),
        "-b:v", "0",
        "-maxrate", f"{spec.maxrate_mbps}M",
        "-bufsize", f"{spec.bufsize_mbps}M",
        "-bf", b_frames,
        "-rc-lookahead", "32",
        "-spatial-aq", "1",
        "-temporal-aq", "1",
        "-aq-strength", "8",
    ]
    args += common_color
    return args


def _build_audio_args(source_info: MediaInfo) -> List[str]:
    if source_info.audio is None:
        return ["-an"]
    if source_info.audio.is_mp4_copy_safe:
        return ["-map", "0:a:0?", "-c:a", "copy"]
    return ["-map", "0:a:0?", "-c:a", "aac", "-b:a", "320k", "-ar", "48000", "-ac", "2"]


def build_render_command(
    ffmpeg_path: str,
    source_info: MediaInfo,
    mask_info: MediaInfo,
    visual_params: VisualParams,
    export_params: ExportParams,
    hw_backend: str = "nvenc",
    hevc_bframes_ok: bool = True,
    has_zscale: bool = True,
) -> Tuple[List[str], List[Path]]:
    """Build complete FFmpeg render CLI supporting single or dual split outputs."""
    targets = resolve_output_specs(source_info, export_params)
    base_graph = build_composite_filtergraph(
        source_info,
        mask_info,
        visual_params,
        out_label="comp",
        has_zscale=has_zscale,
    )

    extra_chains: List[str] = []
    output_labels: List[str] = []

    if len(targets) == 1:
        spec = targets[0][0]
        if spec.scale_short_side > 0:
            extra_chains.append(
                f"[comp]{build_scale_short_side_filter(spec.scale_short_side)}[vout0]"
            )
            output_labels.append("[vout0]")
        else:
            output_labels.append("[comp]")
    else:
        split_labels = [f"[s{i}]" for i in range(len(targets))]
        extra_chains.append(f"[comp]split={len(targets)}{''.join(split_labels)}")
        for i, (spec, _) in enumerate(targets):
            if spec.scale_short_side > 0:
                extra_chains.append(
                    f"[s{i}]{build_scale_short_side_filter(spec.scale_short_side)}[vout{i}]"
                )
                output_labels.append(f"[vout{i}]")
            else:
                output_labels.append(f"[s{i}]")

    full_graph = ";".join([base_graph, *extra_chains]) if extra_chains else base_graph

    cmd: List[str] = [
        ffmpeg_path,
        "-hide_banner",
        "-y",
        "-nostdin",
        "-progress", "pipe:1",
        "-stats_period", "0.25",
        "-i", str(source_info.path),
        "-i", str(mask_info.path),
        "-filter_complex", full_graph,
    ]

    audio_args = _build_audio_args(source_info)
    output_paths: List[Path] = []
    for (spec, out_path), v_label in zip(targets, output_labels):
        cmd += ["-map", v_label]
        cmd += audio_args
        cmd += _build_video_encode_args(
            spec,
            source_info.video.fps,
            hw_backend=hw_backend,
            hevc_bframes_ok=hevc_bframes_ok,
        )
        cmd += ["-shortest", "-movflags", "+faststart", str(out_path)]
        output_paths.append(out_path)

    return cmd, output_paths


def _safe_seek_timestamp(source_info: MediaInfo, timestamp_sec: float) -> float:
    fps = source_info.video.fps if source_info.video.fps > 0 else 60.0
    margin = max(0.05, 1.5 / fps)
    max_ts = max(0.0, source_info.duration - margin)
    return max(0.0, min(timestamp_sec, max_ts))


def build_preview_command(
    ffmpeg_path: str,
    source_info: MediaInfo,
    mask_info: MediaInfo,
    visual_params: VisualParams,
    timestamp_sec: float,
    mode: PreviewMode,
    max_preview_edge: int = 0,
    has_zscale: bool = True,
) -> List[str]:
    """Build single-frame preview FFmpeg CLI writing BMP directly to stdout."""
    ts = _safe_seek_timestamp(source_info, timestamp_sec)
    filtergraph, out_label = build_preview_filtergraph(
        source_info=source_info,
        mask_info=mask_info,
        params=visual_params,
        mode=mode,
        max_preview_edge=max_preview_edge,
        has_zscale=has_zscale,
    )

    return [
        ffmpeg_path,
        "-hide_banner",
        "-loglevel", "error",
        "-nostdin",
        "-ss", f"{ts:.3f}",
        "-i", str(source_info.path),
        "-ss", f"{ts:.3f}",
        "-i", str(mask_info.path),
        "-filter_complex", filtergraph,
        "-map", out_label,
        "-frames:v", "1",
        "-f", "image2pipe",
        "-vcodec", "bmp",
        "pipe:1",
    ]


def build_source_frame_command(
    ffmpeg_path: str,
    source_info: MediaInfo,
    timestamp_sec: float,
    max_preview_edge: int = 1600,
    hdr_tonemap: bool = True,
    has_zscale: bool = True,
) -> List[str]:
    """Extract a single frame from source video only (used before a matte exists / during AI marking)."""
    ts = _safe_seek_timestamp(source_info, timestamp_sec)
    src_w = source_info.video.effective_width
    src_h = source_info.video.effective_height

    vf_parts = ["setsar=1"]
    if max_preview_edge > 0 and max(src_w, src_h) > max_preview_edge:
        vf_parts.append(
            f"scale=w='if(gt(iw,ih),{max_preview_edge},-2)':"
            f"h='if(gt(iw,ih),-2,{max_preview_edge})':flags=bilinear"
        )
    elif (src_w % 2) or (src_h % 2):
        # Ensure even dimensions before zscale on odd-sized HDR clips
        vf_parts.append("scale=w='trunc(iw/2)*2':h='trunc(ih/2)*2':flags=bilinear")
    hdr_chain = build_hdr_to_sdr_chain(source_info, hdr_tonemap, has_zscale=has_zscale)
    if hdr_chain:
        vf_parts.append(hdr_chain)

    return [
        ffmpeg_path,
        "-hide_banner",
        "-loglevel", "error",
        "-nostdin",
        "-ss", f"{ts:.3f}",
        "-i", str(source_info.path),
        "-map", "0:v:0",
        "-vf", ",".join(vf_parts),
        "-frames:v", "1",
        "-f", "image2pipe",
        "-vcodec", "bmp",
        "pipe:1",
    ]
