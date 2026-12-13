import threading
from pathlib import Path
from typing import List, Optional

import numpy as np
from PIL import Image
from PySide6.QtCore import QObject, QThread, Signal, Slot
from PySide6.QtGui import QImage

from app.core.ai_tracker import Sam2TrackerEngine
from app.models.media_info import MediaInfo
from app.models.tracking import Sam2ModelSize, TrackPoint


def _qimage_to_pil_rgb(qimg: QImage) -> Image.Image:
    converted = qimg.convertToFormat(QImage.Format.Format_RGB888)
    w, h = converted.width(), converted.height()
    bpl = converted.bytesPerLine()
    ptr = converted.constBits()
    arr = np.frombuffer(ptr, dtype=np.uint8).reshape((h, bpl))[:, : w * 3].reshape((h, w, 3))
    return Image.fromarray(arr.copy(), mode="RGB")


def _mask_u8_to_qimage(mask_u8: np.ndarray) -> QImage:
    h, w = mask_u8.shape
    contiguous = np.ascontiguousarray(mask_u8, dtype=np.uint8)
    qimg = QImage(contiguous.data, w, h, w, QImage.Format.Format_Grayscale8)
    return qimg.copy()


class _Sam2Worker(QObject):
    status_changed = Signal(str)
    single_mask_ready = Signal(QImage, int)     # mask_qimage, frame_idx
    single_mask_failed = Signal(str)

    track_progress = Signal(int, int, float, str)  # done, total, fps, message
    track_finished = Signal(str)                   # matte_path
    track_cancelled = Signal()
    track_failed = Signal(str)

    def __init__(self) -> None:
        super().__init__()
        self._engine = Sam2TrackerEngine()
        self._cancel_event = threading.Event()
        self._latest_single_req_id = 0
        self._req_lock = threading.Lock()

    def next_single_req_id(self) -> int:
        with self._req_lock:
            self._latest_single_req_id += 1
            return self._latest_single_req_id

    def request_cancel(self) -> None:
        self._cancel_event.set()

    @Slot(QImage, list, int, object, int)
    def run_single_frame(
        self,
        frame_qimage: QImage,
        frame_points: List[TrackPoint],
        frame_idx: int,
        model_size: Sam2ModelSize,
        req_id: int,
    ) -> None:
        # Skip stale queued click requests if a newer click already arrived
        with self._req_lock:
            if req_id != self._latest_single_req_id:
                return
        try:
            pil_img = _qimage_to_pil_rgb(frame_qimage)
            mask_u8 = self._engine.predict_single_frame(
                pil_img,
                frame_points,
                model_size,
                status_cb=self.status_changed.emit,
            )
            with self._req_lock:
                if req_id != self._latest_single_req_id:
                    return
            self.single_mask_ready.emit(_mask_u8_to_qimage(mask_u8), frame_idx)
        except Exception as exc:
            self.single_mask_failed.emit(str(exc))

    @Slot(str, object, list, str, object, str, bool, bool, int)
    def run_full_tracking(
        self,
        ffmpeg_path: str,
        source_info: MediaInfo,
        points: List[TrackPoint],
        output_matte_path: str,
        model_size: Sam2ModelSize,
        hw_backend: str,
        hdr_tonemap: bool,
        has_zscale: bool,
        frame_stride: int,
    ) -> None:
        self._cancel_event.clear()
        try:
            out_path = self._engine.track_video_to_matte(
                ffmpeg_path=ffmpeg_path,
                source_info=source_info,
                points=points,
                output_matte_path=Path(output_matte_path),
                model_size=model_size,
                hw_backend=hw_backend,
                hdr_tonemap=hdr_tonemap,
                has_zscale=has_zscale,
                frame_stride=frame_stride,
                progress_cb=self.track_progress.emit,
                cancel_check=self._cancel_event.is_set,
            )
            if out_path is None:
                self.track_cancelled.emit()
            else:
                self.track_finished.emit(str(out_path))
        except Exception as exc:
            self.track_failed.emit(str(exc))


class AiTrackingController(QObject):
    """Owns a persistent background QThread keeping SAM 2.1 warm in VRAM."""

    _sig_single = Signal(QImage, list, int, object, int)
    _sig_track = Signal(str, object, list, str, object, str, bool, bool, int)

    status_changed = Signal(str)
    single_mask_ready = Signal(QImage, int)
    single_mask_failed = Signal(str)
    track_progress = Signal(int, int, float, str)
    track_finished = Signal(str)
    track_cancelled = Signal()
    track_failed = Signal(str)

    def __init__(self, parent: Optional[QObject] = None) -> None:
        super().__init__(parent)
        self._thread = QThread(self)
        self._worker = _Sam2Worker()
        self._worker.moveToThread(self._thread)

        self._sig_single.connect(self._worker.run_single_frame)
        self._sig_track.connect(self._worker.run_full_tracking)

        self._worker.status_changed.connect(self.status_changed)
        self._worker.single_mask_ready.connect(self.single_mask_ready)
        self._worker.single_mask_failed.connect(self.single_mask_failed)
        self._worker.track_progress.connect(self.track_progress)
        self._worker.track_finished.connect(self.track_finished)
        self._worker.track_cancelled.connect(self.track_cancelled)
        self._worker.track_failed.connect(self.track_failed)

        self._thread.start()

    def predict_frame(
        self,
        frame_qimage: QImage,
        frame_points: List[TrackPoint],
        frame_idx: int,
        model_size: Sam2ModelSize,
    ) -> None:
        req_id = self._worker.next_single_req_id()
        self._sig_single.emit(frame_qimage, frame_points, frame_idx, model_size, req_id)

    def start_tracking(
        self,
        ffmpeg_path: str,
        source_info: MediaInfo,
        points: List[TrackPoint],
        output_matte_path: Path,
        model_size: Sam2ModelSize,
        hw_backend: str,
        hdr_tonemap: bool = True,
        has_zscale: bool = True,
        frame_stride: int = 1,
    ) -> None:
        self._sig_track.emit(
            ffmpeg_path,
            source_info,
            points,
            str(output_matte_path),
            model_size,
            hw_backend,
            hdr_tonemap,
            has_zscale,
            frame_stride,
        )

    def cancel_tracking(self) -> None:
        self._worker.request_cancel()

    def shutdown(self) -> None:
        self._worker.request_cancel()
        self._thread.quit()
        if not self._thread.wait(8000):
            self._thread.terminate()
            self._thread.wait(1000)
