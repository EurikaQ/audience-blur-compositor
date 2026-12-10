from PySide6.QtCore import Qt
from PySide6.QtGui import QMouseEvent, QWheelEvent
from PySide6.QtWidgets import QSlider, QStyle, QStyleOptionSlider


class ClickJumpSlider(QSlider):
    """QSlider that jumps directly to the clicked position and ignores mouse wheel scrolling."""

    def wheelEvent(self, event: QWheelEvent) -> None:
        # Ignore wheel events so scrolling the side panel never accidentally changes slider values
        event.ignore()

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
