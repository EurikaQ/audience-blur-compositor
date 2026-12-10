import numpy as np
from PIL import Image, ImageEnhance, ImageFilter
from PySide6.QtGui import QImage

from app.models.project_params import PreviewMode, VisualParams


def _qimage_to_pil_rgb(qimg: QImage) -> Image.Image:
    conv = qimg.convertToFormat(QImage.Format.Format_RGB888)
    w, h = conv.width(), conv.height()
    bpl = conv.bytesPerLine()
    arr = np.frombuffer(conv.constBits(), dtype=np.uint8).reshape((h, bpl))[:, : w * 3].reshape((h, w, 3))
    return Image.fromarray(arr.copy(), mode="RGB")


def _qimage_to_pil_gray(qimg: QImage) -> Image.Image:
    conv = qimg.convertToFormat(QImage.Format.Format_Grayscale8)
    w, h = conv.width(), conv.height()
    bpl = conv.bytesPerLine()
    arr = np.frombuffer(conv.constBits(), dtype=np.uint8).reshape((h, bpl))[:, :w]
    return Image.fromarray(arr.copy(), mode="L")


def _pil_rgb_to_qimage(img: Image.Image) -> QImage:
    rgb = img.convert("RGB")
    data = rgb.tobytes("raw", "RGB")
    qimg = QImage(data, rgb.width, rgb.height, rgb.width * 3, QImage.Format.Format_RGB888)
    return qimg.copy()


def render_live_sam_preview(
    src_qimg: QImage,
    mask_qimg: QImage,
    params: VisualParams,
    mode: PreviewMode,
    source_full_width: int = 0,
) -> QImage:
    """Instant (~25-40 ms) in-memory preview of Mask/Blur/Feather/Dimming using the live SAM 2.1 mask."""
    if mode == PreviewMode.SOURCE:
        return src_qimg

    src_pil = _qimage_to_pil_rgb(src_qimg)
    w, h = src_pil.size
    mask_pil = _qimage_to_pil_gray(mask_qimg)
    if mask_pil.size != (w, h):
        mask_pil = mask_pil.resize((w, h), Image.Resampling.BILINEAR)

    ratio = (w / float(source_full_width)) if source_full_width > 0 else 1.0

    # 1. Process mask: invert -> smooth expand/erode -> feather
    m_arr = np.asarray(mask_pil, dtype=np.float32)
    if params.invert_mask:
        m_arr = 255.0 - m_arr

    expand = float(params.mask_expand) * ratio
    if abs(expand) >= 0.15:
        sigma = max(0.4, abs(expand) * 0.85)
        blurred_m = Image.fromarray(np.clip(m_arr, 0, 255).astype(np.uint8), mode="L").filter(
            ImageFilter.GaussianBlur(radius=sigma)
        )
        bm = np.asarray(blurred_m, dtype=np.float32)
        if expand > 0:
            m_arr = np.clip((bm - 24.0) * 255.0 / 32.0, 0.0, 255.0)
        else:
            m_arr = np.clip((bm - 199.0) * 255.0 / 32.0, 0.0, 255.0)

    mask_proc = Image.fromarray(np.clip(m_arr, 0, 255).astype(np.uint8), mode="L")
    feather = float(params.mask_feather) * ratio
    if feather >= 0.15:
        mask_proc = mask_proc.filter(ImageFilter.GaussianBlur(radius=max(0.3, feather * 0.6)))

    if mode == PreviewMode.MASK_ONLY:
        return _pil_rgb_to_qimage(mask_proc.convert("RGB"))

    if mode == PreviewMode.MASK_OVERLAY:
        # Red-tinted background vs crisp subject
        red_tint = Image.blend(src_pil, Image.new("RGB", (w, h), (220, 40, 90)), 0.45)
        out = Image.composite(src_pil, red_tint, mask_proc)
        return _pil_rgb_to_qimage(out)

    # COMPOSITE mode: 1/4-res Gaussian blur + dimming + saturation
    bg = src_pil
    blur = float(params.blur_strength) * ratio
    dim = float(params.bg_dimming)
    sat = float(params.bg_saturation)

    if blur >= 0.1 or abs(dim) >= 0.1 or abs(sat) >= 0.1:
        dw, dh = max(2, w // 4), max(2, h // 4)
        bg_small = src_pil.resize((dw, dh), Image.Resampling.BOX)
        if blur >= 0.1:
            bg_small = bg_small.filter(ImageFilter.GaussianBlur(radius=max(0.3, blur * 0.45)))
        if dim <= -0.1:
            bg_small = ImageEnhance.Brightness(bg_small).enhance(max(0.4, 1.0 + dim / 100.0))
        if abs(sat) >= 0.1:
            bg_small = ImageEnhance.Color(bg_small).enhance(max(0.0, 1.0 + sat / 100.0))
        bg = bg_small.resize((w, h), Image.Resampling.BICUBIC)

    out = Image.composite(src_pil, bg, mask_proc)
    return _pil_rgb_to_qimage(out)
