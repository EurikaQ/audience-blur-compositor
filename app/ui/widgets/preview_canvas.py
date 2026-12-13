from typing import List, Optional

from PySide6.QtCore import QPointF, QRectF, Qt, Signal
from PySide6.QtGui import (
    QBrush,
    QColor,
    QImage,
    QMouseEvent,
    QPainter,
    QPaintEvent,
    QPen,
    QWheelEvent,
)
from PySide6.QtWidgets import QWidget

from app.config.i18n import tr
from app.models.tracking import TrackPoint

OBJ_RING_COLORS = [
    QColor("#38bdf8"),  # Obj 1: Sky blue
    QColor("#f472b6"),  # Obj 2: Pink
    QColor("#facc15"),  # Obj 3: Yellow
    QColor("#a78bfa"),  # Obj 4: Violet
    QColor("#fb923c"),  # Obj 5: Orange
]


class PreviewCanvas(QWidget):
    """Interactive frame preview canvas supporting Fit/100% zoom, pan, and AI click-to-mark."""

    zoom_mode_changed = Signal(bool)           # True when 1:1 / zoomed-in detail inspection is active
    point_clicked = Signal(float, float, int)  # x_norm, y_norm, label (1=pos, 0=neg)
    point_delete_requested = Signal(object)    # TrackPoint to remove

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self.setMinimumSize(320, 420)
        self.setMouseTracking(True)

        self._image: Optional[QImage] = None
        self._ai_mask_overlay: Optional[QImage] = None  # RGBA translucent mask for live SAM2 click preview
        self._frame_points: List[TrackPoint] = []
        self._mark_mode: bool = False

        self._fit_mode: bool = True
        self._zoom: float = 1.0
        self._pan_offset = QPointF(0.0, 0.0)
        self._dragging: bool = False
        self._last_mouse = QPointF(0.0, 0.0)
        self._status_overlay: str = ""
        self._placeholder: str = tr("canvas_placeholder")

    def retranslate_ui(self) -> None:
        self._placeholder = tr("canvas_placeholder")
        self.update()

    @property
    def is_fit_mode(self) -> bool:
        return self._fit_mode

    @property
    def display_scale(self) -> float:
        """Current rendered scale ratio relative to the displayed image."""
        return self._compute_fit_scale() if self._fit_mode else self._zoom

    @property
    def current_image(self) -> Optional[QImage]:
        return self._image

    def set_mark_mode(self, enabled: bool) -> None:
        self._mark_mode = enabled
        if enabled:
            self.setCursor(Qt.CursorShape.CrossCursor)
        else:
            self.setCursor(
                Qt.CursorShape.ArrowCursor if self._fit_mode else Qt.CursorShape.OpenHandCursor
            )
        self.update()

    def set_frame_points(self, points: List[TrackPoint]) -> None:
        self._frame_points = list(points)
        self.update()

    def set_ai_mask_grayscale(self, gray_mask: Optional[QImage]) -> None:
        """Convert 8-bit grayscale mask into a translucent cyan/emerald overlay QImage."""
        if gray_mask is None or gray_mask.isNull():
            self._ai_mask_overlay = None
            self.update()
            return

        w, h = gray_mask.width(), gray_mask.height()
        overlay = QImage(w, h, QImage.Format.Format_ARGB32_Premultiplied)
        overlay.fill(Qt.GlobalColor.transparent)
        # Tint white pixels with bright translucent cyan-green
        color_fill = QImage(w, h, QImage.Format.Format_ARGB32_Premultiplied)
        color_fill.fill(QColor(34, 211, 238, 125))

        p = QPainter(overlay)
        p.drawImage(0, 0, color_fill)
        p.setCompositionMode(QPainter.CompositionMode.CompositionMode_DestinationIn)
        alpha_mask = gray_mask.convertToFormat(QImage.Format.Format_Alpha8)
        p.drawImage(0, 0, alpha_mask)
        p.end()

        self._ai_mask_overlay = overlay
        self.update()

    def set_image(self, image: QImage, badge_text: str = "") -> None:
        self._image = image
        self._status_overlay = badge_text
        self.update()

    def set_status_overlay(self, text: str) -> None:
        self._status_overlay = text
        self.update()

    def clear_image(self, message: str = "") -> None:
        self._image = None
        self._ai_mask_overlay = None
        if message:
            self._placeholder = message
        self._status_overlay = ""
        self.update()

    def set_fit_mode(self) -> None:
        changed = not self._fit_mode
        self._fit_mode = True
        self._pan_offset = QPointF(0.0, 0.0)
        if not self._mark_mode:
            self.setCursor(Qt.CursorShape.ArrowCursor)
        self.update()
        if changed:
            self.zoom_mode_changed.emit(False)

    def set_actual_size_mode(self) -> None:
        changed = self._fit_mode
        self._fit_mode = False
        self._zoom = 1.0
        self._pan_offset = QPointF(0.0, 0.0)
        if not self._mark_mode:
            self.setCursor(Qt.CursorShape.OpenHandCursor)
        self.update()
        if changed:
            self.zoom_mode_changed.emit(True)

    def _current_target_rect(self) -> Optional[QRectF]:
        if self._image is None or self._image.isNull():
            return None
        scale = self._compute_fit_scale() if self._fit_mode else self._zoom
        draw_w = self._image.width() * scale
        draw_h = self._image.height() * scale
        cx = self.width() / 2.0 + (0.0 if self._fit_mode else self._pan_offset.x())
        cy = self.height() / 2.0 + (0.0 if self._fit_mode else self._pan_offset.y())
        return QRectF(cx - draw_w / 2.0, cy - draw_h / 2.0, draw_w, draw_h)

    def wheelEvent(self, event: QWheelEvent) -> None:
        if self._image is None:
            return
        delta = event.angleDelta().y()
        if delta == 0:
            return
        was_fit = self._fit_mode
        if self._fit_mode:
            self._zoom = self._compute_fit_scale()
            self._fit_mode = False
            self._pan_offset = QPointF(0.0, 0.0)
            if not self._mark_mode:
                self.setCursor(Qt.CursorShape.OpenHandCursor)

        factor = 1.15 if delta > 0 else 1.0 / 1.15
        self._zoom = max(0.15, min(4.0, self._zoom * factor))
        self.update()
        if was_fit:
            self.zoom_mode_changed.emit(True)

    def mousePressEvent(self, event: QMouseEvent) -> None:
        if self._image is not None and self._mark_mode:
            # Middle button or Shift+Left still allows panning when zoomed in
            if event.button() == Qt.MouseButton.MiddleButton or (
                event.button() == Qt.MouseButton.LeftButton
                and event.modifiers() & Qt.KeyboardModifier.ShiftModifier
            ):
                if not self._fit_mode:
                    self._dragging = True
                    self._last_mouse = event.position()
                    self.setCursor(Qt.CursorShape.ClosedHandCursor)
                    event.accept()
                    return

            if event.button() in (Qt.MouseButton.LeftButton, Qt.MouseButton.RightButton):
                rect = self._current_target_rect()
                if rect is not None and rect.contains(event.position()):
                    # Alt + Left-click near an existing control point deletes that specific point
                    if (
                        event.button() == Qt.MouseButton.LeftButton
                        and (event.modifiers() & Qt.KeyboardModifier.AltModifier)
                        and self._frame_points
                    ):
                        best_pt = None
                        best_dist2 = 14.0 * 14.0
                        ex, ey = event.position().x(), event.position().y()
                        for pt in self._frame_points:
                            px = rect.left() + pt.x_norm * rect.width()
                            py = rect.top() + pt.y_norm * rect.height()
                            d2 = (ex - px) ** 2 + (ey - py) ** 2
                            if d2 <= best_dist2:
                                best_dist2 = d2
                                best_pt = pt
                        if best_pt is not None:
                            self.point_delete_requested.emit(best_pt)
                            event.accept()
                            return

                    x_norm = (event.position().x() - rect.left()) / rect.width()
                    y_norm = (event.position().y() - rect.top()) / rect.height()
                    x_norm = max(0.0, min(1.0, x_norm))
                    y_norm = max(0.0, min(1.0, y_norm))
                    label = 1 if event.button() == Qt.MouseButton.LeftButton else 0
                    self.point_clicked.emit(x_norm, y_norm, label)
                    event.accept()
                    return

        if event.button() == Qt.MouseButton.LeftButton and not self._fit_mode and self._image is not None:
            self._dragging = True
            self._last_mouse = event.position()
            self.setCursor(Qt.CursorShape.ClosedHandCursor)
            event.accept()
            return
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event: QMouseEvent) -> None:
        if self._dragging:
            delta = event.position() - self._last_mouse
            self._last_mouse = event.position()
            self._pan_offset += delta
            self.update()
            event.accept()
            return
        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event: QMouseEvent) -> None:
        if self._dragging and event.button() in (Qt.MouseButton.LeftButton, Qt.MouseButton.MiddleButton):
            self._dragging = False
            self.setCursor(
                Qt.CursorShape.CrossCursor if self._mark_mode else Qt.CursorShape.OpenHandCursor
            )
            event.accept()
            return
        super().mouseReleaseEvent(event)

    def _compute_fit_scale(self) -> float:
        if self._image is None or self._image.isNull():
            return 1.0
        pad = 16.0
        avail_w = max(1.0, self.width() - pad * 2)
        avail_h = max(1.0, self.height() - pad * 2)
        return min(avail_w / self._image.width(), avail_h / self._image.height())

    def paintEvent(self, _event: QPaintEvent) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, True)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)

        painter.fillRect(self.rect(), QColor("#181818"))
        painter.setPen(QPen(QColor("#2a2a32"), 1))
        painter.drawRect(self.rect().adjusted(0, 0, -1, -1))

        target_rect = self._current_target_rect()
        if self._image is None or self._image.isNull() or target_rect is None:
            painter.setPen(QColor("#7e7e8c"))
            painter.drawText(self.rect(), Qt.AlignmentFlag.AlignCenter, self._placeholder)
            return

        painter.drawImage(target_rect, self._image)

        # Draw live SAM 2.1 mask overlay when in mark mode
        if self._mark_mode and self._ai_mask_overlay is not None:
            painter.drawImage(target_rect, self._ai_mask_overlay)

        # Draw tracking points for current frame
        if self._mark_mode and self._frame_points:
            for pt in self._frame_points:
                px = target_rect.left() + pt.x_norm * target_rect.width()
                py = target_rect.top() + pt.y_norm * target_rect.height()
                ring_color = OBJ_RING_COLORS[(pt.obj_id - 1) % len(OBJ_RING_COLORS)]
                fill_color = QColor("#22c55e") if pt.label == 1 else QColor("#ef4444")

                painter.setPen(QPen(ring_color, 2.0))
                painter.setBrush(QBrush(fill_color))
                painter.drawEllipse(QPointF(px, py), 5.0, 5.0)

                # Draw + or - symbol inside point
                painter.setPen(QPen(QColor("#ffffff"), 1.5))
                painter.drawLine(QPointF(px - 2.5, py), QPointF(px + 2.5, py))
                if pt.label == 1:
                    painter.drawLine(QPointF(px, py - 2.5), QPointF(px, py + 2.5))

        # Top-left hint pill when in mark mode
        if self._mark_mode:
            hint = tr("canvas_mark_hint")
            fm = painter.fontMetrics()
            hw = fm.horizontalAdvance(hint) + 18
            hh = fm.height() + 8
            h_rect = QRectF(10, 10, hw, hh)
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(QColor(20, 45, 70, 215))
            painter.drawRoundedRect(h_rect, 5, 5)
            painter.setPen(QColor("#7dd3fc"))
            painter.drawText(h_rect, Qt.AlignmentFlag.AlignCenter, hint)

        # Top-right HUD badge
        if self._status_overlay:
            scale = self._compute_fit_scale() if self._fit_mode else self._zoom
            zoom_txt = tr("canvas_fit_tag") if self._fit_mode else f"{int(round(scale * 100))}%"
            hud = f"{self._status_overlay} · {zoom_txt}"
            fm = painter.fontMetrics()
            tw = fm.horizontalAdvance(hud) + 16
            th = fm.height() + 8
            hud_rect = QRectF(self.width() - tw - 10, 10, tw, th)
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(QColor(18, 18, 22, 200))
            painter.drawRoundedRect(hud_rect, 5, 5)
            painter.setPen(QColor("#d4d4dc"))
            painter.drawText(hud_rect, Qt.AlignmentFlag.AlignCenter, hud)
