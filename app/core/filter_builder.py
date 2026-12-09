from typing import List, Tuple

from app.models.media_info import MediaInfo
from app.models.project_params import (
    ChromaPrecision,
    MaskRangeMode,
    PreviewMode,
    VisualParams,
)


def _even(value: int, minimum: int = 2) -> int:
    return max(minimum, (value // 2) * 2)


def build_hdr_to_sdr_chain(source_info: MediaInfo, enabled: bool = True) -> str:
    """Return FFmpeg zscale+tonemap chain if source is HDR and auto tone-mapping is enabled."""
    if not enabled or not source_info.video.is_hdr:
        return ""
    trc = source_info.video.color_transfer.lower()
    tin = "arib-std-b67" if trc == "arib-std-b67" else "smpte2084"
    rin = "pc" if source_info.video.color_range.lower() == "pc" else "tv"
    return (
        f"zscale=pin=bt2020:min=bt2020nc:tin={tin}:rin={rin}:p=bt709:m=gbr:t=linear:r=pc:npl=100,"
        "format=gbrpf32le,"
        "tonemap=tonemap=hable:desat=0,"
        "zscale=t=bt709:m=bt709:p=bt709:r=tv"
    )


def _should_stretch_mask_range(mask_info: MediaInfo, mode: MaskRangeMode) -> bool:
    if mode == MaskRangeMode.LIMITED_TO_FULL:
        return True
    if mode == MaskRangeMode.NONE:
        return False
    # AUTO: stretch unless explicitly flagged as full range ("pc")
    return mask_info.video.color_range.lower() != "pc"


def _build_mask_luma_chain(
    source_info: MediaInfo,
    mask_info: MediaInfo,
    params: VisualParams,
) -> str:
    """Build filter chain from [1:v] to single-plane 8-bit full-range gray [mask_y]."""
    src_w = _even(source_info.video.effective_width)
    src_h = _even(source_info.video.effective_height)

    steps: List[str] = [
        f"scale=w={src_w}:h={src_h}:flags=bilinear",
        "setsar=1",
        "format=yuv420p",
        "extractplanes=y",
    ]

    if _should_stretch_mask_range(mask_info, params.mask_range_mode):
        steps.append("lut=y='clip((val-16)*255/219,0,255)'")

    if params.invert_mask:
        steps.append("negate")

    # Smooth morphology for dilate (>0) / erode (<0)
    expand = float(params.mask_expand)
    if abs(expand) >= 0.1:
        radius = abs(expand)
        sigma = max(0.5, radius * 0.85)
        steps.append(f"gblur=sigma={sigma:.2f}:steps=2")
        if expand > 0:
            # Shift 50% contour outward with smooth anti-aliased edge
            steps.append("lut=y='clip((val-24)*255/32,0,255)'")
        else:
            # Shift 50% contour inward with smooth anti-aliased edge
            steps.append("lut=y='clip((val-199)*255/32,0,255)'")

    feather = float(params.mask_feather)
    if feather >= 0.1:
        sigma = max(0.3, feather * 0.6)
        steps.append(f"gblur=sigma={sigma:.2f}:steps=2")

    return "[1:v]" + ",".join(steps) + "[mask_y]"


def _build_mask_yuv_chains(
    source_info: MediaInfo,
    work_fmt: str,
) -> List[str]:
    """Duplicate [mask_y] into Y, U, V planes so maskedmerge never bleeds chroma."""
    src_w = _even(source_info.video.effective_width)
    src_h = _even(source_info.video.effective_height)

    if work_fmt == "yuv444p":
        return [
            "[mask_y]split=3[my][mu][mv]",
            "[my][mu][mv]mergeplanes=0x001020:yuv444p[mask_yuv]",
        ]

    uv_w = max(2, src_w // 2)
    uv_h = max(2, src_h // 2)
    return [
        "[mask_y]split=2[my][my_uv_src]",
        f"[my_uv_src]scale=w={uv_w}:h={uv_h}:flags=bilinear[my_uv]",
        "[my_uv]split=2[mu][mv]",
        "[my][mu][mv]mergeplanes=0x001020:yuv420p[mask_yuv]",
    ]


def _build_background_chain(
    source_info: MediaInfo,
    params: VisualParams,
) -> str:
    """Build [bg_src] -> [bg] using 1/4-res blur + dimming/saturation + bicubic upscale."""
    src_w = _even(source_info.video.effective_width)
    src_h = _even(source_info.video.effective_height)

    blur = float(params.blur_strength)
    dim = float(params.bg_dimming)
    sat = float(params.bg_saturation)

    if blur < 0.1 and abs(dim) < 0.1 and abs(sat) < 0.1:
        return "[bg_src]null[bg]"

    # 1/4 width and height (even-aligned) for 16x fewer pixels during blur & dimming
    down_w = max(2, (src_w // 8) * 2)
    down_h = max(2, (src_h // 8) * 2)

    steps: List[str] = [f"scale=w={down_w}:h={down_h}:flags=area"]

    if blur >= 0.1:
        sigma = max(0.3, blur * 0.45)
        steps.append(f"gblur=sigma={sigma:.2f}:steps=2")

    if dim <= -0.1:
        # Scale luma above limited-range black floor (16) to preserve dark contrast
        mult = max(0.4, 1.0 + (dim / 100.0))
        steps.append(f"lut=y='clip(16+(val-16)*{mult:.3f},16,235)'")

    if abs(sat) >= 0.1:
        sat_val = max(0.0, 1.0 + (sat / 100.0))
        steps.append(f"eq=saturation={sat_val:.3f}")

    steps.append(f"scale=w={src_w}:h={src_h}:flags=bicubic")
    return "[bg_src]" + ",".join(steps) + "[bg]"


def build_composite_filtergraph(
    source_info: MediaInfo,
    mask_info: MediaInfo,
    params: VisualParams,
    out_label: str = "comp",
) -> str:
    """Build the core [0:v]+[1:v] -> [out_label] yuv420p composite filter_complex."""
    work_fmt = params.chroma_precision.value
    src_w = _even(source_info.video.effective_width)
    src_h = _even(source_info.video.effective_height)

    src_steps = [f"scale=w={src_w}:h={src_h}:flags=lanczos", "setsar=1"]
    hdr_chain = build_hdr_to_sdr_chain(source_info, params.hdr_tonemap)
    if hdr_chain:
        src_steps.append(hdr_chain)
    src_steps.extend([f"format={work_fmt}", "split=2[fg][bg_src]"])

    chains: List[str] = [
        "[0:v]" + ",".join(src_steps),
        _build_background_chain(source_info, params),
        _build_mask_luma_chain(source_info, mask_info, params),
        *_build_mask_yuv_chains(source_info, work_fmt),
    ]

    if work_fmt == "yuv444p":
        chains.append("[bg][fg][mask_yuv]maskedmerge[comp_444]")
        chains.append(f"[comp_444]format=yuv420p[{out_label}]")
    else:
        chains.append(f"[bg][fg][mask_yuv]maskedmerge[{out_label}]")

    return ";".join(chains)


def build_preview_filtergraph(
    source_info: MediaInfo,
    mask_info: MediaInfo,
    params: VisualParams,
    mode: PreviewMode,
    max_preview_edge: int = 0,
) -> Tuple[str, str]:
    """Build filter_complex for single-frame preview. Returns (filtergraph, output_label)."""
    src_w = _even(source_info.video.effective_width)
    src_h = _even(source_info.video.effective_height)
    hdr_chain = build_hdr_to_sdr_chain(source_info, params.hdr_tonemap)

    if mode == PreviewMode.SOURCE:
        steps = [f"scale=w={src_w}:h={src_h}:flags=lanczos", "setsar=1"]
        if hdr_chain:
            steps.append(hdr_chain)
        steps.append("format=yuv420p")
        base = "[0:v]" + ",".join(steps) + "[prev_base]"
    elif mode == PreviewMode.MASK_ONLY:
        mask_chain = _build_mask_luma_chain(source_info, mask_info, params)
        base = f"{mask_chain};[mask_y]format=yuv420p[prev_base]"
    elif mode == PreviewMode.MASK_OVERLAY:
        work_fmt = ChromaPrecision.YUV420.value
        src_steps = [f"scale=w={src_w}:h={src_h}:flags=lanczos", "setsar=1"]
        if hdr_chain:
            src_steps.append(hdr_chain)
        src_steps.extend([f"format={work_fmt}", "split=2[fg][tint_src]"])
        chains = [
            "[0:v]" + ",".join(src_steps),
            # Tint masked-out audience region with vivid red/magenta for quick edge check
            "[tint_src]lut=u='clip(val*0.5+45,16,240)':v='clip(val*0.5+120,16,240)'[tinted]",
            _build_mask_luma_chain(source_info, mask_info, params),
            *_build_mask_yuv_chains(source_info, work_fmt),
            "[tinted][fg][mask_yuv]maskedmerge[prev_base]",
        ]
        base = ";".join(chains)
    else:
        base = build_composite_filtergraph(source_info, mask_info, params, out_label="prev_base")

    if max_preview_edge > 0 and max(src_w, src_h) > max_preview_edge:
        scale_expr = (
            f"scale=w='if(gt(iw,ih),{max_preview_edge},-2)':"
            f"h='if(gt(iw,ih),-2,{max_preview_edge})':flags=bilinear"
        )
        return f"{base};[prev_base]{scale_expr}[prev_out]", "[prev_out]"

    return base, "[prev_base]"


def build_scale_short_side_filter(short_side: int) -> str:
    """Scale preserving aspect ratio so the shorter side equals short_side (even-aligned)."""
    return (
        f"scale=w='if(gt(iw,ih),-2,{short_side})':"
        f"h='if(gt(iw,ih),{short_side},-2)':flags=lanczos"
    )
