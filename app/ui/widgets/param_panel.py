from typing import Callable

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QFrame,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QSlider,
    QVBoxLayout,
    QWidget,
)

from app.config.i18n import tr
from app.models.project_params import ChromaPrecision, MaskRangeMode, VisualParams
from app.ui.widgets.clickable_slider import ClickJumpSlider, install_no_wheel


class _SliderRow(QWidget):
    value_changed = Signal(float)

    def __init__(
        self,
        label: str,
        min_val: float,
        max_val: float,
        step: float,
        default_val: float,
        fmt: Callable[[float], str],
        tooltip: str = "",
        parent=None,
    ) -> None:
        super().__init__(parent)
        self._min = min_val
        self._step = step
        self._default = default_val
        self._fmt = fmt

        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(8)

        self._label = QLabel(label)
        self._label.setFixedWidth(144)
        self._label.setStyleSheet("background: transparent;")
        if tooltip:
            self._label.setToolTip(tooltip)

        self._slider = ClickJumpSlider(Qt.Orientation.Horizontal)
        steps = int(round((max_val - min_val) / step))
        self._slider.setRange(0, steps)
        self._slider.setValue(self._to_int(default_val))
        if tooltip:
            self._slider.setToolTip(tooltip)

        self._val_lbl = QLabel(fmt(default_val))
        self._val_lbl.setFixedWidth(56)
        self._val_lbl.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        self._val_lbl.setStyleSheet("color: #93c5fd; font-weight: 600; background: transparent;")

        self._slider.valueChanged.connect(self._on_changed)

        layout.addWidget(self._label)
        layout.addWidget(self._slider, 1)
        layout.addWidget(self._val_lbl)

    def _to_int(self, val: float) -> int:
        return int(round((val - self._min) / self._step))

    def _to_float(self, idx: int) -> float:
        return round(self._min + idx * self._step, 4)

    def _on_changed(self, idx: int) -> None:
        val = self._to_float(idx)
        self._val_lbl.setText(self._fmt(val))
        self.value_changed.emit(val)

    def value(self) -> float:
        return self._to_float(self._slider.value())

    def set_value(self, val: float) -> None:
        self._slider.blockSignals(True)
        self._slider.setValue(self._to_int(val))
        self._val_lbl.setText(self._fmt(self.value()))
        self._slider.blockSignals(False)

    def set_label_text(self, text: str) -> None:
        self._label.setText(text)

    def set_tooltip_text(self, text: str) -> None:
        self._label.setToolTip(text)
        self._slider.setToolTip(text)

    def reset(self) -> None:
        self.set_value(self._default)


class ParamPanel(QFrame):
    """Visual compositing parameter controls."""

    params_changed = Signal()

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self.setObjectName("SectionCard")

        layout = QVBoxLayout(self)
        layout.setContentsMargins(12, 10, 12, 10)
        layout.setSpacing(8)

        header = QHBoxLayout()
        self._title_lbl = QLabel()
        self._title_lbl.setObjectName("SectionTitle")
        self._reset_btn = QPushButton()
        self._reset_btn.setFixedHeight(24)
        self._reset_btn.clicked.connect(self.reset_defaults)
        header.addWidget(self._title_lbl)
        header.addStretch()
        header.addWidget(self._reset_btn)
        layout.addLayout(header)

        self._blur = _SliderRow(
            "背景模糊強度", 0, 50, 1, 20,
            lambda v: f"{int(round(v))}",
            "於 1/4 解析度套用高斯模糊後雙三次放大，兼具柔順散景與高速算圖。",
        )
        self._feather = _SliderRow(
            "遮罩邊緣羽化", 0, 15, 0.5, 3.0,
            lambda v: f"{v:.1f} px",
            "柔化人物邊緣避免剪紙感。",
        )
        self._expand = _SliderRow(
            "遮罩擴張／收縮", -10, 10, 0.5, 0.0,
            lambda v: f"{v:+.1f} px",
            "正值擴張遮罩（保髮絲），負值收縮遮罩（去白邊）。",
        )
        self._dimming = _SliderRow(
            "客席微壓暗", -35, 0, 1, 0,
            lambda v: f"{int(round(v))}%",
            "於背景層壓低亮度，讓舞台／通道上的偶像更突出。",
        )
        self._saturation = _SliderRow(
            "背景飽和度", -50, 20, 1, 0,
            lambda v: f"{int(round(v)):+d}%",
            "微調模糊客席的色彩飽和度。",
        )

        for row in (self._blur, self._feather, self._expand, self._dimming, self._saturation):
            row.value_changed.connect(lambda _v: self.params_changed.emit())
            layout.addWidget(row)

        # Compact advanced row
        adv_row = QHBoxLayout()
        adv_row.setSpacing(10)

        self._invert_chk = QCheckBox("反轉遮罩")
        self._invert_chk.setToolTip("若遮罩為黑人物／白背景，勾選即可一鍵反轉。")
        self._invert_chk.stateChanged.connect(lambda _s: self.params_changed.emit())
        adv_row.addWidget(self._invert_chk)

        self._hdr_chk = QCheckBox("自動 HDR→Rec.709")
        self._hdr_chk.setChecked(True)
        self._hdr_chk.setToolTip("偵測到 HLG / PQ / BT.2020 HDR 原片時自動做色調映射，SDR 影片不影響。")
        self._hdr_chk.stateChanged.connect(lambda _s: self.params_changed.emit())
        adv_row.addWidget(self._hdr_chk)

        self._range_lbl = QLabel()
        self._range_lbl.setObjectName("MutedText")
        self._range_combo = QComboBox()
        self._range_combo.addItem("", MaskRangeMode.AUTO)
        self._range_combo.addItem("", MaskRangeMode.LIMITED_TO_FULL)
        self._range_combo.addItem("", MaskRangeMode.NONE)
        self._range_combo.currentIndexChanged.connect(lambda _i: self.params_changed.emit())
        adv_row.addWidget(self._range_lbl)
        adv_row.addWidget(self._range_combo, 1)

        layout.addLayout(adv_row)

        chroma_row = QHBoxLayout()
        chroma_row.setSpacing(10)
        self._chroma_lbl = QLabel()
        self._chroma_lbl.setObjectName("MutedText")
        self._chroma_combo = QComboBox()
        self._chroma_combo.addItem("", ChromaPrecision.YUV420)
        self._chroma_combo.addItem("", ChromaPrecision.YUV444)
        self._chroma_combo.currentIndexChanged.connect(lambda _i: self.params_changed.emit())
        chroma_row.addWidget(self._chroma_lbl)
        chroma_row.addWidget(self._chroma_combo, 1)
        layout.addLayout(chroma_row)
        install_no_wheel(self._range_combo, self._chroma_combo)

        self.retranslate_ui()

    def retranslate_ui(self) -> None:
        self._title_lbl.setText(tr("sec2_title"))
        self._reset_btn.setText(tr("btn_reset_defaults"))
        self._blur.set_label_text(tr("lbl_blur"))
        self._blur.set_tooltip_text(tr("tip_blur"))
        self._feather.set_label_text(tr("lbl_feather"))
        self._feather.set_tooltip_text(tr("tip_feather"))
        self._expand.set_label_text(tr("lbl_expand"))
        self._expand.set_tooltip_text(tr("tip_expand"))
        self._dimming.set_label_text(tr("lbl_dimming"))
        self._dimming.set_tooltip_text(tr("tip_dimming"))
        self._saturation.set_label_text(tr("lbl_saturation"))
        self._saturation.set_tooltip_text(tr("tip_saturation"))
        self._invert_chk.setText(tr("chk_invert_mask"))
        self._invert_chk.setToolTip(tr("tip_invert"))
        self._hdr_chk.setText(tr("chk_hdr_tonemap"))
        self._hdr_chk.setToolTip(tr("tip_hdr"))
        self._range_lbl.setText(tr("lbl_mask_range"))
        for i, key in enumerate(("range_auto", "range_force", "range_none")):
            self._range_combo.setItemText(i, tr(key))
        self._chroma_lbl.setText(tr("lbl_chroma"))
        for i, key in enumerate(("chroma_420", "chroma_444")):
            self._chroma_combo.setItemText(i, tr(key))

    def get_params(self) -> VisualParams:
        return VisualParams(
            blur_strength=self._blur.value(),
            mask_feather=self._feather.value(),
            mask_expand=self._expand.value(),
            invert_mask=self._invert_chk.isChecked(),
            bg_dimming=self._dimming.value(),
            bg_saturation=self._saturation.value(),
            mask_range_mode=MaskRangeMode(self._range_combo.currentData()),
            chroma_precision=ChromaPrecision(self._chroma_combo.currentData()),
            hdr_tonemap=self._hdr_chk.isChecked(),
        )

    def set_params(self, params: VisualParams) -> None:
        self._blur.set_value(params.blur_strength)
        self._feather.set_value(params.mask_feather)
        self._expand.set_value(params.mask_expand)
        self._dimming.set_value(params.bg_dimming)
        self._saturation.set_value(params.bg_saturation)
        self._invert_chk.blockSignals(True)
        self._invert_chk.setChecked(params.invert_mask)
        self._invert_chk.blockSignals(False)
        self._hdr_chk.blockSignals(True)
        self._hdr_chk.setChecked(params.hdr_tonemap)
        self._hdr_chk.blockSignals(False)
        r_idx = self._range_combo.findData(params.mask_range_mode)
        if r_idx >= 0:
            self._range_combo.blockSignals(True)
            self._range_combo.setCurrentIndex(r_idx)
            self._range_combo.blockSignals(False)
        c_idx = self._chroma_combo.findData(params.chroma_precision)
        if c_idx >= 0:
            self._chroma_combo.blockSignals(True)
            self._chroma_combo.setCurrentIndex(c_idx)
            self._chroma_combo.blockSignals(False)

    def reset_defaults(self) -> None:
        for row in (self._blur, self._feather, self._expand, self._dimming, self._saturation):
            row.reset()
        self._invert_chk.blockSignals(True)
        self._invert_chk.setChecked(False)
        self._invert_chk.blockSignals(False)
        self._range_combo.blockSignals(True)
        self._range_combo.setCurrentIndex(0)
        self._range_combo.blockSignals(False)
        self._chroma_combo.blockSignals(True)
        self._chroma_combo.setCurrentIndex(0)
        self._chroma_combo.blockSignals(False)
        self.params_changed.emit()
