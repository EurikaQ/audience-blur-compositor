from pathlib import Path
from typing import List, Optional

from PySide6.QtCore import Signal
from PySide6.QtWidgets import (
    QComboBox,
    QFileDialog,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QProgressBar,
    QPushButton,
    QSpinBox,
    QVBoxLayout,
    QWidget,
)

from app.config.i18n import tr
from app.models.media_info import format_duration
from app.models.project_params import ExportParams, ExportPresetId, VideoCodec
from app.models.render_job import RenderProgress
from app.ui.widgets.clickable_slider import install_no_wheel


class ExportPanel(QFrame):
    """Export presets, output path selection, render trigger, and progress display."""

    export_params_changed = Signal()
    start_render_requested = Signal()
    cancel_render_requested = Signal()
    open_output_dir_requested = Signal()

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self.setObjectName("SectionCard")

        layout = QVBoxLayout(self)
        layout.setContentsMargins(12, 10, 12, 10)
        layout.setSpacing(8)

        self._title_lbl = QLabel()
        self._title_lbl.setObjectName("SectionTitle")
        layout.addWidget(self._title_lbl)

        # Preset row
        preset_row = QHBoxLayout()
        self._preset_lbl = QLabel()
        self._preset_lbl.setFixedWidth(78)
        self._preset_combo = QComboBox()
        self._preset_combo.addItem("", ExportPresetId.X_4K60)
        self._preset_combo.addItem("", ExportPresetId.TIKTOK_1080P60)
        self._preset_combo.addItem("", ExportPresetId.DUAL_X_TIKTOK)
        self._preset_combo.addItem("", ExportPresetId.CUSTOM)
        self._preset_combo.currentIndexChanged.connect(self._on_preset_changed)
        preset_row.addWidget(self._preset_lbl)
        preset_row.addWidget(self._preset_combo, 1)
        layout.addLayout(preset_row)

        self._preset_hint = QLabel("")
        self._preset_hint.setObjectName("MutedText")
        self._preset_hint.setWordWrap(True)
        layout.addWidget(self._preset_hint)

        # X Codec row (shown for X_4K60 and DUAL_X_TIKTOK)
        self._x_codec_container = QWidget()
        self._x_codec_container.setStyleSheet("background: transparent;")
        x_row = QHBoxLayout(self._x_codec_container)
        x_row.setContentsMargins(0, 0, 0, 0)
        self._x_lbl = QLabel()
        self._x_lbl.setFixedWidth(78)
        self._x_codec_combo = QComboBox()
        self._x_codec_combo.addItem("", VideoCodec.H264_NVENC)
        self._x_codec_combo.addItem("", VideoCodec.HEVC_NVENC)
        self._x_codec_combo.currentIndexChanged.connect(lambda _i: self.export_params_changed.emit())
        x_row.addWidget(self._x_lbl)
        x_row.addWidget(self._x_codec_combo, 1)
        layout.addWidget(self._x_codec_container)

        # Custom settings grid (shown only for CUSTOM)
        self._custom_container = QWidget()
        self._custom_container.setStyleSheet("background: transparent;")
        c_grid = QGridLayout(self._custom_container)
        c_grid.setContentsMargins(0, 2, 0, 2)
        c_grid.setHorizontalSpacing(8)
        c_grid.setVerticalSpacing(6)

        self._custom_codec = QComboBox()
        self._custom_codec.addItem("H.264", VideoCodec.H264_NVENC)
        self._custom_codec.addItem("HEVC (hvc1)", VideoCodec.HEVC_NVENC)
        self._custom_codec.currentIndexChanged.connect(lambda _i: self.export_params_changed.emit())

        self._custom_cq = QSpinBox()
        self._custom_cq.setRange(12, 34)
        self._custom_cq.setValue(19)
        self._custom_cq.valueChanged.connect(lambda _v: self.export_params_changed.emit())

        self._custom_maxrate = QSpinBox()
        self._custom_maxrate.setRange(5, 120)
        self._custom_maxrate.setValue(40)
        self._custom_maxrate.setSuffix(" Mbps")
        self._custom_maxrate.valueChanged.connect(lambda _v: self.export_params_changed.emit())

        self._custom_res = QComboBox()
        self._custom_res.addItem("", 0)
        self._custom_res.addItem("", 1440)
        self._custom_res.addItem("", 1080)
        self._custom_res.addItem("", 720)
        self._custom_res.currentIndexChanged.connect(lambda _i: self.export_params_changed.emit())

        self._c_codec_lbl = QLabel()
        self._c_res_lbl = QLabel()
        self._c_cq_lbl = QLabel()
        self._c_rate_lbl = QLabel()
        c_grid.addWidget(self._c_codec_lbl, 0, 0)
        c_grid.addWidget(self._custom_codec, 0, 1)
        c_grid.addWidget(self._c_res_lbl, 0, 2)
        c_grid.addWidget(self._custom_res, 0, 3)
        c_grid.addWidget(self._c_cq_lbl, 1, 0)
        c_grid.addWidget(self._custom_cq, 1, 1)
        c_grid.addWidget(self._c_rate_lbl, 1, 2)
        c_grid.addWidget(self._custom_maxrate, 1, 3)
        layout.addWidget(self._custom_container)

        # Output directory & base filename
        dir_row = QHBoxLayout()
        self._dir_lbl = QLabel()
        self._dir_lbl.setFixedWidth(78)
        self._dir_edit = QLineEdit()
        self._dir_edit.textChanged.connect(lambda _t: self.export_params_changed.emit())
        self._browse_btn = QPushButton()
        self._browse_btn.setFixedWidth(84)
        self._browse_btn.clicked.connect(self._browse_dir)
        dir_row.addWidget(self._dir_lbl)
        dir_row.addWidget(self._dir_edit, 1)
        dir_row.addWidget(self._browse_btn)
        layout.addLayout(dir_row)

        name_row = QHBoxLayout()
        self._name_lbl = QLabel()
        self._name_lbl.setFixedWidth(78)
        self._name_edit = QLineEdit()
        self._name_edit.textChanged.connect(lambda _t: self.export_params_changed.emit())
        name_row.addWidget(self._name_lbl)
        name_row.addWidget(self._name_edit, 1)
        layout.addLayout(name_row)

        self._last_preview_paths: List[Path] = []
        self._output_preview_lbl = QLabel("")
        self._output_preview_lbl.setObjectName("MutedText")
        self._output_preview_lbl.setWordWrap(True)
        layout.addWidget(self._output_preview_lbl)

        # Progress bar & telemetry
        self._progress_bar = QProgressBar()
        self._progress_bar.setRange(0, 1000)
        self._progress_bar.setValue(0)
        self._progress_bar.setFormat("%p%")
        layout.addWidget(self._progress_bar)

        self._telemetry_lbl = QLabel()
        self._telemetry_lbl.setObjectName("MutedText")
        layout.addWidget(self._telemetry_lbl)

        # Action buttons
        btn_row = QHBoxLayout()
        btn_row.setSpacing(8)
        self._start_btn = QPushButton()
        self._start_btn.setObjectName("PrimaryButton")
        self._start_btn.setEnabled(False)
        self._start_btn.clicked.connect(self.start_render_requested.emit)

        self._cancel_btn = QPushButton()
        self._cancel_btn.setObjectName("DangerButton")
        self._cancel_btn.setEnabled(False)
        self._cancel_btn.clicked.connect(self.cancel_render_requested.emit)

        self._open_dir_btn = QPushButton()
        self._open_dir_btn.setEnabled(False)
        self._open_dir_btn.clicked.connect(self.open_output_dir_requested.emit)

        btn_row.addWidget(self._start_btn, 2)
        btn_row.addWidget(self._cancel_btn, 1)
        btn_row.addWidget(self._open_dir_btn, 1)
        layout.addLayout(btn_row)

        install_no_wheel(
            self._preset_combo,
            self._x_codec_combo,
            self._custom_codec,
            self._custom_cq,
            self._custom_maxrate,
            self._custom_res,
        )
        self.retranslate_ui()
        self._on_preset_changed()

    def retranslate_ui(self) -> None:
        self._title_lbl.setText(tr("sec3_title"))
        self._preset_lbl.setText(tr("lbl_preset"))
        for i, key in enumerate(("preset_x", "preset_tiktok", "preset_dual", "preset_custom")):
            self._preset_combo.setItemText(i, tr(key))
        self._x_lbl.setText(tr("lbl_x_codec"))
        for i, key in enumerate(("codec_h264_rec", "codec_hevc_rec")):
            self._x_codec_combo.setItemText(i, tr(key))
        self._c_codec_lbl.setText(tr("lbl_codec"))
        self._c_res_lbl.setText(tr("lbl_res"))
        self._c_cq_lbl.setText(tr("lbl_cq"))
        self._c_rate_lbl.setText(tr("lbl_maxrate"))
        for i, key in enumerate(("res_orig", "res_1440", "res_1080", "res_720")):
            self._custom_res.setItemText(i, tr(key))
        self._dir_lbl.setText(tr("lbl_out_dir"))
        self._dir_edit.setPlaceholderText(tr("ph_out_dir"))
        self._browse_btn.setText(tr("btn_choose"))
        self._name_lbl.setText(tr("lbl_out_name"))
        self._name_edit.setPlaceholderText(tr("ph_out_name"))
        self._start_btn.setText(tr("btn_start_render"))
        self._cancel_btn.setText(tr("btn_cancel_render"))
        self._open_dir_btn.setText(tr("btn_open_dir"))
        if not self._cancel_btn.isEnabled() and self._progress_bar.value() == 0:
            self._telemetry_lbl.setText(tr("status_idle"))
        self._update_preset_hint()
        self.set_output_preview(self._last_preview_paths)

    def _update_preset_hint(self) -> None:
        preset = ExportPresetId(self._preset_combo.currentData())
        desc_map = {
            ExportPresetId.X_4K60: "desc_x",
            ExportPresetId.TIKTOK_1080P60: "desc_tiktok",
            ExportPresetId.DUAL_X_TIKTOK: "desc_dual",
            ExportPresetId.CUSTOM: "desc_custom",
        }
        self._preset_hint.setText(tr(desc_map[preset]))

    def _on_preset_changed(self) -> None:
        preset = ExportPresetId(self._preset_combo.currentData())
        self._update_preset_hint()
        self._x_codec_container.setVisible(
            preset in (ExportPresetId.X_4K60, ExportPresetId.DUAL_X_TIKTOK)
        )
        self._custom_container.setVisible(preset == ExportPresetId.CUSTOM)
        self.export_params_changed.emit()

    def _browse_dir(self) -> None:
        chosen = QFileDialog.getExistingDirectory(self, tr("dlg_choose_out_dir"), self._dir_edit.text())
        if chosen:
            self._dir_edit.setText(chosen)

    def get_params(self) -> ExportParams:
        return ExportParams(
            preset=ExportPresetId(self._preset_combo.currentData()),
            x_codec=VideoCodec(self._x_codec_combo.currentData()),
            custom_codec=VideoCodec(self._custom_codec.currentData()),
            custom_cq=self._custom_cq.value(),
            custom_maxrate_mbps=self._custom_maxrate.value(),
            custom_scale_short_side=int(self._custom_res.currentData() or 0),
            output_dir=self._dir_edit.text().strip(),
            base_name=self._name_edit.text().strip(),
        )

    def set_output_dir(self, path: str) -> None:
        self._dir_edit.setText(path)

    def set_saved_preset(
        self,
        preset_val: str,
        x_codec_val: str,
        custom_codec_val: str = "h264_nvenc",
        custom_cq: int = 19,
        custom_maxrate_mbps: int = 40,
        custom_scale_short_side: int = 0,
    ) -> None:
        try:
            p_idx = self._preset_combo.findData(ExportPresetId(preset_val))
            if p_idx >= 0:
                self._preset_combo.setCurrentIndex(p_idx)
        except ValueError:
            pass
        try:
            c_idx = self._x_codec_combo.findData(VideoCodec(x_codec_val))
            if c_idx >= 0:
                self._x_codec_combo.setCurrentIndex(c_idx)
        except ValueError:
            pass
        try:
            cc_idx = self._custom_codec.findData(VideoCodec(custom_codec_val))
            if cc_idx >= 0:
                self._custom_codec.setCurrentIndex(cc_idx)
        except ValueError:
            pass
        self._custom_cq.setValue(max(12, min(34, int(custom_cq))))
        self._custom_maxrate.setValue(max(5, min(120, int(custom_maxrate_mbps))))
        res_idx = self._custom_res.findData(int(custom_scale_short_side))
        if res_idx >= 0:
            self._custom_res.setCurrentIndex(res_idx)

    def set_output_preview(self, paths: List[Path]) -> None:
        self._last_preview_paths = list(paths)
        if not paths:
            self._output_preview_lbl.setText("")
            return
        names = "  /  ".join(p.name for p in paths)
        self._output_preview_lbl.setText(tr("lbl_out_preview", names=names))

    def set_can_start(self, enabled: bool) -> None:
        self._start_btn.setEnabled(enabled)

    def set_running(self, running: bool) -> None:
        self._start_btn.setEnabled(not running)
        self._cancel_btn.setEnabled(running)
        self._preset_combo.setEnabled(not running)
        self._x_codec_combo.setEnabled(not running)
        self._custom_container.setEnabled(not running)
        self._dir_edit.setEnabled(not running)
        self._browse_btn.setEnabled(not running)
        self._name_edit.setEnabled(not running)
        if running:
            self._progress_bar.setValue(0)
            self._telemetry_lbl.setText(tr("status_init_nvenc"))

    def update_progress(self, prog: RenderProgress) -> None:
        self._progress_bar.setValue(int(round(prog.progress_ratio * 1000)))
        eta_str = format_duration(prog.eta_sec) if prog.eta_sec is not None else "--:--"
        frame_part = (
            tr("prog_frames_of", cur=prog.frame, tot=prog.total_frames)
            if prog.total_frames > 0
            else tr("prog_frames", cur=prog.frame)
        )
        self._telemetry_lbl.setText(
            f"{frame_part} · {prog.fps:.1f} fps · {prog.speed:.2f}x · {tr('prog_eta', eta=eta_str)}"
        )

    def set_finished_status(self, message: str, enable_open_dir: bool = False) -> None:
        self._telemetry_lbl.setText(message)
        if enable_open_dir:
            self._progress_bar.setValue(1000)
            self._open_dir_btn.setEnabled(True)

    def set_open_dir_enabled(self, enabled: bool) -> None:
        self._open_dir_btn.setEnabled(enabled)

    def reset_for_new_source(self) -> None:
        """Reset progress, base filename, and status when switching to a new source video."""
        self._name_edit.clear()
        self._progress_bar.setValue(0)
        self._telemetry_lbl.setText(tr("status_idle"))
        self._open_dir_btn.setEnabled(False)
