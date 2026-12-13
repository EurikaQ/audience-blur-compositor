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


def build_hdr_to_sdr_chain(
    source_info: MediaInfo,
    enabled: bool = True,
    has_zscale: bool = True,
) -> str:
    """Return FFmpeg zscale+tonemap chain if source is genuine HDR (PQ/HLG) and zscale is available."""
    if not enabled or not has_zscale or not source_info.video.is_hdr:
        return ""
    trc = source_info.video.color_transfer.lower()
    if trc == "arib-std-b67":
        tin = "arib-std-b67"
    elif trc == "smpte2084":
        tin = "smpte2084"
    else:
        return ""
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


def _compute_preview_size(src_w: int, src_h: int, max_preview_edge: int) -> Tuple[int, int, float]:
    """Compute even-aligned preview dimensions and scale ratio relative to source."""
    if max_preview_edge <= 0 or max(src_w, src_h) <= max_preview_edge:
        return _even(src_w), _even(src_h), 1.0
    ratio = max_preview_edge / float(max(src_w, src_h))
    pw = max(2, int(round(src_w * ratio / 2.0)) * 2)
    ph = max(2, int(round(src_h * ratio / 2.0)) * 2)
    return pw, ph, pw / float(max(1, src_w))


def _build_mask_luma_chain(
    target_w: int,
    target_h: int,
    mask_info: MediaInfo,
    params: VisualParams,
    scale_ratio: float = 1.0,
) -> str:
    """Build filter chain from [1:v] to single-plane 8-bit full-range gray [mask_y]."""
    steps: List[str] = [
        f"scale=w={target_w}:h={target_h}:flags=bilinear",
        "setsar=1",
        "format=yuv420p",
        "extractplanes=y",
    ]

    if _should_stretch_mask_range(mask_info, params.mask_range_mode):
        steps.append("lut=y='clip((val-16)*255/219,0,255)'")

    if params.invert_mask:
        steps.append("negate")

    # Smooth morphology for dilate (>0) / erode (<0), scaled proportionally for preview
    expand = float(params.mask_expand) * scale_ratio
    if abs(expand) >= 0.1:
        radius = abs(expand)
        sigma = max(0.4, radius * 0.85)
        steps.append(f"gblur=sigma={sigma:.2f}:steps=2")
        if expand > 0:
            steps.append("lut=y='clip((val-24)*255/32,0,255)'")
        else:
            steps.append("lut=y='clip((val-199)*255/32,0,255)'")

    feather = float(params.mask_feather) * scale_ratio
    if feather >= 0.1:
        sigma = max(0.3, feather * 0.6)
        steps.append(f"gblur=sigma={sigma:.2f}:steps=2")

    return "[1:v:0]" + ",".join(steps) + "[mask_y]"


def _build_mask_yuv_chains(
    target_w: int,
    target_h: int,
    work_fmt: str,
) -> List[str]:
    """Duplicate [mask_y] into Y, U, V planes so maskedmerge never bleeds chroma."""
    if work_fmt == "yuv444p":
        return [
            "[mask_y]split=3[my][mu][mv]",
            "[my][mu][mv]mergeplanes=0x001020:yuv444p[mask_yuv]",
        ]

    uv_w = max(2, target_w // 2)
    uv_h = max(2, target_h // 2)
    return [
        "[mask_y]split=2[my][my_uv_src]",
        f"[my_uv_src]scale=w={uv_w}:h={uv_h}:flags=bilinear[my_uv]",
        "[my_uv]split=2[mu][mv]",
        "[my][mu][mv]mergeplanes=0x001020:yuv420p[mask_yuv]",
    ]


def _build_background_chain(
    target_w: int,
    target_h: int,
    params: VisualParams,
    scale_ratio: float = 1.0,
) -> str:
    """Build [bg_src] -> [bg] using 1/4-res blur + dimming/saturation + bicubic upscale."""
    blur = float(params.blur_strength) * scale_ratio
    dim = float(params.bg_dimming)
    sat = float(params.bg_saturation)

    if blur < 0.1 and abs(dim) < 0.1 and abs(sat) < 0.1:
        return "[bg_src]null[bg]"

    # 1/4 width and height (even-aligned) for 16x fewer pixels during blur & dimming
    down_w = max(2, (target_w // 8) * 2)
    down_h = max(2, (target_h // 8) * 2)

    steps: List[str] = [f"scale=w={down_w}:h={down_h}:flags=area"]

    if blur >= 0.1:
        sigma = max(0.3, blur * 0.45)
        steps.append(f"gblur=sigma={sigma:.2f}:steps=2")

    if dim <= -0.1:
        mult = max(0.4, 1.0 + (dim / 100.0))
        steps.append(f"lut=y='clip(16+(val-16)*{mult:.3f},16,235)'")

    if abs(sat) >= 0.1:
        sat_val = max(0.0, 1.0 + (sat / 100.0))
        steps.append(f"eq=saturation={sat_val:.3f}")

    steps.append(f"scale=w={target_w}:h={target_h}:flags=bicubic")
    return "[bg_src]" + ",".join(steps) + "[bg]"


def build_composite_filtergraph(
    source_info: MediaInfo,
    mask_info: MediaInfo,
    params: VisualParams,
    out_label: str = "comp",
    target_w: int = 0,
    target_h: int = 0,
    scale_ratio: float = 1.0,
    has_zscale: bool = True,
) -> str:
    """Build the core [0:v:0]+[1:v:0] -> [out_label] yuv420p composite filter_complex."""
    work_fmt = params.chroma_precision.value
    w = _even(target_w) if target_w > 0 else _even(source_info.video.effective_width)
    h = _even(target_h) if target_h > 0 else _even(source_info.video.effective_height)

    scale_flags = "bilinear" if scale_ratio < 0.99 else "lanczos"
    src_steps = [f"scale=w={w}:h={h}:flags={scale_flags}", "setsar=1"]
    hdr_chain = build_hdr_to_sdr_chain(source_info, params.hdr_tonemap, has_zscale=has_zscale)
    if hdr_chain:
        src_steps.append(hdr_chain)
    src_steps.extend([f"format={work_fmt}", "split=2[fg][bg_src]"])

    chains: List[str] = [
        "[0:v:0]" + ",".join(src_steps),
        _build_background_chain(w, h, params, scale_ratio=scale_ratio),
        _build_mask_luma_chain(w, h, mask_info, params, scale_ratio=scale_ratio),
        *_build_mask_yuv_chains(w, h, work_fmt),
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
    has_zscale: bool = True,
) -> Tuple[str, str]:
    """Build filter_complex for single-frame preview, downscaling BEFORE heavy filters."""
    src_w = _even(source_info.video.effective_width)
    src_h = _even(source_info.video.effective_height)
    pw, ph, ratio = _compute_preview_size(src_w, src_h, max_preview_edge)
    hdr_chain = build_hdr_to_sdr_chain(source_info, params.hdr_tonemap, has_zscale=has_zscale)
    scale_flags = "bilinear" if ratio < 0.99 else "lanczos"

    if mode == PreviewMode.SOURCE:
        steps = [f"scale=w={pw}:h={ph}:flags={scale_flags}", "setsar=1"]
        if hdr_chain:
            steps.append(hdr_chain)
        steps.append("format=yuv420p")
        return "[0:v:0]" + ",".join(steps) + "[prev_out]", "[prev_out]"

    if mode == PreviewMode.MASK_ONLY:
        mask_chain = _build_mask_luma_chain(pw, ph, mask_info, params, scale_ratio=ratio)
        return f"{mask_chain};[mask_y]format=yuv420p[prev_out]", "[prev_out]"

    if mode == PreviewMode.MASK_OVERLAY:
        work_fmt = ChromaPrecision.YUV420.value
        src_steps = [f"scale=w={pw}:h={ph}:flags={scale_flags}", "setsar=1"]
        if hdr_chain:
            src_steps.append(hdr_chain)
        src_steps.extend([f"format={work_fmt}", "split=2[fg][tint_src]"])
        chains = [
            "[0:v:0]" + ",".join(src_steps),
            "[tint_src]lut=u='clip(val*0.5+45,16,240)':v='clip(val*0.5+120,16,240)'[tinted]",
            _build_mask_luma_chain(pw, ph, mask_info, params, scale_ratio=ratio),
            *_build_mask_yuv_chains(pw, ph, work_fmt),
            "[tinted][fg][mask_yuv]maskedmerge[prev_out]",
        ]
        return ";".join(chains), "[prev_out]"

    graph = build_composite_filtergraph(
        source_info,
        mask_info,
        params,
        out_label="prev_out",
        target_w=pw,
        target_h=ph,
        scale_ratio=ratio,
        has_zscale=has_zscale,
    )
    return graph, "[prev_out]"


def build_scale_short_side_filter(short_side: int) -> str:
    """Scale preserving aspect ratio so the shorter side equals short_side (even-aligned)."""
    return (
        f"scale=w='if(gt(iw,ih),-2,{short_side})':"
        f"h='if(gt(iw,ih),{short_side},-2)':flags=lanczos"
    )
