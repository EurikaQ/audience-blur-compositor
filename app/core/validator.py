from dataclasses import dataclass
from typing import List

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
                text=(
                    f"幀率不一致：原片為 {sv.fps:.2f} fps，遮罩為 {mv.fps:.2f} fps，"
                    "可能造成時間軸不同步，請確認遮罩匯出設定。"
                ),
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
                    text=(
                        f"總幀數有落差：原片 {sv.frame_count} 幀、遮罩 {mv.frame_count} 幀"
                        f"（相差 {frame_diff} 幀），合成將以較短者為準。"
                    ),
                )
            )
    elif sv.duration > 0 and mv.duration > 0 and abs(sv.duration - mv.duration) > 0.25:
        messages.append(
            ValidationMessage(
                level="warning",
                text=(
                    f"影片長度有落差：原片 {sv.duration:.2f}s、遮罩 {mv.duration:.2f}s。"
                ),
            )
        )

    # 3. Orientation mismatch check
    if (sv.effective_width > sv.effective_height) != (mv.effective_width > mv.effective_height):
        messages.append(
            ValidationMessage(
                level="warning",
                text=(
                    f"畫面方向不一致：原片為 {sv.effective_width}×{sv.effective_height}，"
                    f"遮罩為 {mv.effective_width}×{mv.effective_height}，請確認旋轉方向。"
                ),
            )
        )
    elif (sv.effective_width, sv.effective_height) != (mv.effective_width, mv.effective_height):
        messages.append(
            ValidationMessage(
                level="info",
                text=(
                    f"遮罩解析度（{mv.effective_width}×{mv.effective_height}）與原片"
                    f"（{sv.effective_width}×{sv.effective_height}）不同，合成時將自動縮放對齊。"
                ),
            )
        )

    # 4. HDR detection notice
    if sv.is_hdr:
        messages.append(
            ValidationMessage(
                level="info",
                text=(
                    f"偵測到原片為 {sv.hdr_label}（{sv.color_primaries}/{sv.color_transfer}），"
                    "將自動套用 HDR → Rec.709 SDR 色調映射（Hable），避免輸出發灰。"
                ),
            )
        )

    # 5. Audio transcoding notice
    if source.audio and not source.audio.is_mp4_copy_safe:
        messages.append(
            ValidationMessage(
                level="info",
                text=(
                    f"原片音軌為 {source.audio.codec_name.upper()} ({source.audio.channels}ch)，"
                    "輸出 MP4 時將自動轉碼為 AAC 320kbps 確保 X / TikTok 播放相容。"
                ),
            )
        )

    return messages
