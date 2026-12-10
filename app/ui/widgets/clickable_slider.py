from typing import Iterable, List

from PySide6.QtCore import QEvent, QObject, Qt
from PySide6.QtGui import QColor, QMouseEvent, QPainter, QPaintEvent, QPen, QWheelEvent
from PySide6.QtWidgets import QSlider, QStyle, QStyleOptionSlider, QWidget


class _NoWheelFilter(QObject):
    """Event filter that ignores wheel events so scrolling a parent ScrollArea never mutates inputs."""

    def eventFilter(self, watched: QObject, event: QEvent) -> bool:
        if event.type() == QEvent.Type.Wheel:
            event.ignore()
            return True
        return super().eventFilter(watched, event)


def install_no_wheel(*widgets: QWidget) -> None:
    """Disable mouse-wheel value changes on QComboBox / QSpinBox inside scrollable panels."""
    for w in widgets:
        f = _NoWheelFilter(w)
        w.installEventFilter(f)
        w.setFocusPolicy(Qt.FocusPolicy.StrongFocus)


class ClickJumpSlider(QSlider):
    """QSlider that jumps directly to the clicked position, ignores mouse wheel, and draws optional markers."""

    def __init__(self, orientation: Qt.Orientation, parent=None) -> None:
        super().__init__(orientation, parent)
        self._marker_values: List[int] = []

    def set_marker_values(self, values: Iterable[int]) -> None:
        self._marker_values = sorted(set(int(v) for v in values))
        self.update()

    def wheelEvent(self, event: QWheelEvent) -> None:
        # Ignore wheel events so scrolling the side panel never accidentally changes slider values
        event.ignore()

    def paintEvent(self, event: QPaintEvent) -> None:
        super().paintEvent(event)
        if not self._marker_values or self.orientation() != Qt.Orientation.Horizontal:
            return
        span_val = self.maximum() - self.minimum()
        if span_val <= 0:
            return

        opt = QStyleOptionSlider()
        self.initStyleOption(opt)
        groove = self.style().subControlRect(
            QStyle.ComplexControl.CC_Slider,
            opt,
            QStyle.SubControl.SC_SliderGroove,
            self,
        )
        handle = self.style().subControlRect(
            QStyle.ComplexControl.CC_Slider,
            opt,
            QStyle.SubControl.SC_SliderHandle,
            self,
        )
        slider_min = groove.x() + handle.width() // 2
        slider_max = groove.right() - handle.width() // 2
        pixel_span = max(1, slider_max - slider_min)

        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        cy = groove.center().y()
        for val in self._marker_values:
            clamped = max(self.minimum(), min(self.maximum(), val))
            ratio = (clamped - self.minimum()) / float(span_val)
            x = slider_min + ratio * pixel_span
            painter.setPen(QPen(QColor("#18181c"), 1.0))
            painter.setBrush(QColor("#facc15"))
            painter.drawEllipse(int(round(x)) - 3, cy - 3, 6, 6)
        painter.end()

    def mousePressEvent(self, event: QMouseEvent) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            opt = QStyleOptionSlider()
            self.initStyleOption(opt)
            groove = self.style().subControlRect(
                QStyle.ComplexControl.CC_Slider,
                opt,
                QStyle.SubControl.SC_SliderGroove,
                self,
            )
            handle = self.style().subControlRect(
                QStyle.ComplexControl.CC_Slider,
                opt,
                QStyle.SubControl.SC_SliderHandle,
                self,
            )

            if self.orientation() == Qt.Orientation.Horizontal:
                slider_min = groove.x() + handle.width() // 2
                slider_max = groove.right() - handle.width() // 2
                pos = int(event.position().x())
                span = max(1, slider_max - slider_min)
                val = QStyle.sliderValueFromPosition(
                    self.minimum(),
                    self.maximum(),
                    pos - slider_min,
                    span,
                    opt.upsideDown,
                )
            else:
                slider_min = groove.y() + handle.height() // 2
                slider_max = groove.bottom() - handle.height() // 2
                pos = int(event.position().y())
                span = max(1, slider_max - slider_min)
                val = QStyle.sliderValueFromPosition(
                    self.minimum(),
                    self.maximum(),
                    pos - slider_min,
                    span,
                    not opt.upsideDown,
                )

            self.setValue(val)
            self.setSliderDown(True)
            event.accept()
            return
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event: QMouseEvent) -> None:
        if self.isSliderDown() and (event.buttons() & Qt.MouseButton.LeftButton):
            opt = QStyleOptionSlider()
            self.initStyleOption(opt)
            groove = self.style().subControlRect(
                QStyle.ComplexControl.CC_Slider,
                opt,
                QStyle.SubControl.SC_SliderGroove,
                self,
            )
            handle = self.style().subControlRect(
                QStyle.ComplexControl.CC_Slider,
                opt,
                QStyle.SubControl.SC_SliderHandle,
                self,
            )
            if self.orientation() == Qt.Orientation.Horizontal:
                slider_min = groove.x() + handle.width() // 2
                slider_max = groove.right() - handle.width() // 2
                pos = int(event.position().x())
                span = max(1, slider_max - slider_min)
                val = QStyle.sliderValueFromPosition(
                    self.minimum(),
                    self.maximum(),
                    pos - slider_min,
                    span,
                    opt.upsideDown,
                )
                self.setValue(val)
                event.accept()
                return
        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event: QMouseEvent) -> None:
        if event.button() == Qt.MouseButton.LeftButton and self.isSliderDown():
            self.setSliderDown(False)
            event.accept()
            return
        super().mouseReleaseEvent(event)
