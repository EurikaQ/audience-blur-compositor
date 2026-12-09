from dataclasses import dataclass
from typing import List

from app.config.i18n import tr
from app.models.media_info import MediaInfo


@dataclass(frozen=True)
class ValidationMessage:
    level: str  # "info" or "warning"
    text: str


def validate_pair(source: MediaInfo, mask: MediaInfo) -> List[ValidationMessage]:
    messages: List[ValidationMessage] = []
    sv = source.video
    mv = mask.video

    # 1. FPS mismatch check (> 0.5 fps difference)
    if sv.fps > 0 and mv.fps > 0 and abs(sv.fps - mv.fps) > 0.5:
        messages.append(
            ValidationMessage(
                level="warning",
                text=tr("val_fps_mismatch", sfps=sv.fps, mfps=mv.fps),
            )
        )

    # 2. Frame count / duration mismatch check
    if sv.frame_count > 0 and mv.frame_count > 0:
        frame_diff = abs(sv.frame_count - mv.frame_count)
        rel_diff = frame_diff / max(sv.frame_count, 1)
        if frame_diff > 5 and rel_diff > 0.005:
            messages.append(
                ValidationMessage(
                    level="warning",
                    text=tr("val_frame_mismatch", sf=sv.frame_count, mf=mv.frame_count, diff=frame_diff),
                )
            )
    elif sv.duration > 0 and mv.duration > 0 and abs(sv.duration - mv.duration) > 0.25:
        messages.append(
            ValidationMessage(
                level="warning",
                text=tr("val_dur_mismatch", sd=sv.duration, md=mv.duration),
            )
        )

    # 3. Orientation / resolution check
    if (sv.effective_width > sv.effective_height) != (mv.effective_width > mv.effective_height):
        messages.append(
            ValidationMessage(
                level="warning",
                text=tr(
                    "val_orient_mismatch",
                    sw=sv.effective_width,
                    sh=sv.effective_height,
                    mw=mv.effective_width,
                    mh=mv.effective_height,
                ),
            )
        )
    elif (sv.effective_width, sv.effective_height) != (mv.effective_width, mv.effective_height):
        messages.append(
            ValidationMessage(
                level="info",
                text=tr(
                    "val_res_scale",
                    sw=sv.effective_width,
                    sh=sv.effective_height,
                    mw=mv.effective_width,
                    mh=mv.effective_height,
                ),
            )
        )

    # 4. HDR detection notice
    if sv.is_hdr:
        messages.append(
            ValidationMessage(
                level="info",
                text=tr(
                    "val_hdr_notice",
                    hdr=sv.hdr_label,
                    prim=sv.color_primaries,
                    trc=sv.color_transfer,
                ),
            )
        )

    # 5. Audio transcoding notice
    if source.audio and not source.audio.is_mp4_copy_safe:
        messages.append(
            ValidationMessage(
                level="info",
                text=tr(
                    "val_audio_transcode",
                    codec=source.audio.codec_name.upper(),
                    ch=source.audio.channels,
                ),
            )
        )

    return messages
