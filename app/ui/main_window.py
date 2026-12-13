import os
import shlex
import subprocess
import sys
from pathlib import Path
from typing import List, Optional

from PySide6.QtCore import Qt, QThread, QTimer, Signal
from PySide6.QtGui import QImage, QKeyEvent
from PySide6.QtWidgets import (
    QApplication,
    QButtonGroup,
    QCheckBox,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QFileDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMainWindow,
    QMessageBox,
    QPlainTextEdit,
    QPushButton,
    QScrollArea,
    QSlider,
    QSpinBox,
    QSplitter,
    QVBoxLayout,
    QWidget,
)

from app.config.i18n import SUPPORTED_LANGUAGES, set_language, tr
from app.config.settings import AppSettings, load_settings, save_settings
from app.core.ai_tracker import check_ai_environment
from app.core.ai_worker import AiTrackingController
from app.core.command_builder import (
    build_preview_command,
    build_render_command,
    build_source_frame_command,
    resolve_output_specs,
)
from app.core.ffmpeg_env import FFmpegEnvironment, detect_ffmpeg_environment
from app.core.live_compositor import render_live_sam_preview
from app.core.preview_engine import PreviewEngine
from app.core.prober import probe_media
from app.core.render_runner import RenderRunner
from app.core.validator import ValidationMessage, validate_pair
from app.models.media_info import MediaInfo, format_duration
from app.models.project_params import (
    ChromaPrecision,
    MaskRangeMode,
    PreviewMode,
    VisualParams,
)
from app.models.render_job import RenderProgress
from app.models.tracking import TrackPoint
from app.ui.widgets.ai_track_panel import AiTrackPanel
from app.ui.widgets.clickable_slider import ClickJumpSlider
from app.ui.widgets.drop_zone import FileDropCard
from app.ui.widgets.export_panel import ExportPanel
from app.ui.widgets.log_drawer import LogDrawer
from app.ui.widgets.param_panel import ParamPanel
from app.ui.widgets.preview_canvas import PreviewCanvas


def _format_cli(cmd: List[str]) -> str:
    if sys.platform == "win32":
        return subprocess.list2cmdline(cmd)
    return shlex.join(cmd)


class _StartupProbeThread(QThread):
    """Probes FFmpeg/NVENC and PyTorch/CUDA/MPS in background so UI opens instantly."""

    probe_done = Signal(object, bool, str)  # FFmpegEnvironment, ai_ok, ai_msg

    def __init__(self, custom_ffmpeg: str, custom_ffprobe: str, parent=None) -> None:
        super().__init__(parent)
        self._custom_ffmpeg = custom_ffmpeg
        self._custom_ffprobe = custom_ffprobe

    def run(self) -> None:
        env = detect_ffmpeg_environment(self._custom_ffmpeg, self._custom_ffprobe)
        ai_ok, ai_msg = check_ai_environment()
        self.probe_done.emit(env, ai_ok, ai_msg)


class _SettingsDialog(QDialog):
    def __init__(self, settings: AppSettings, env: FFmpegEnvironment, parent=None) -> None:
        super().__init__(parent)
        self.setWindowTitle(tr("dlg_settings_title"))
        self.setMinimumWidth(520)

        layout = QVBoxLayout(self)
        layout.setSpacing(10)

        if env.has_nvenc:
            nv_status = tr(
                "dlg_nv_ok",
                h264=tr("dlg_yes") if env.has_h264_nvenc else tr("dlg_no"),
                hevc=tr("dlg_yes") if env.has_hevc_nvenc else tr("dlg_no"),
            )
        elif env.has_videotoolbox:
            nv_status = tr("dlg_vt_ok")
        else:
            nv_status = tr("dlg_nv_err", err=env.nvenc_error or tr("dlg_no"))
        info_lbl = QLabel(
            tr(
                "dlg_detected",
                ver=env.version_line or tr("dlg_not_detected"),
                nv=nv_status,
            )
        )
        info_lbl.setObjectName("MutedText")
        info_lbl.setWordWrap(True)
        layout.addWidget(info_lbl)

        self._ffmpeg_edit = QLineEdit(settings.ffmpeg_path)
        self._ffmpeg_edit.setPlaceholderText(env.ffmpeg_path or tr("dlg_placeholder_auto"))
        ff_row = QHBoxLayout()
        ff_row.addWidget(QLabel("ffmpeg:"))
        ff_row.addWidget(self._ffmpeg_edit, 1)
        ff_btn = QPushButton(tr("dlg_browse"))
        ff_btn.clicked.connect(lambda: self._pick_exe(self._ffmpeg_edit, "ffmpeg"))
        ff_row.addWidget(ff_btn)
        layout.addLayout(ff_row)

        self._ffprobe_edit = QLineEdit(settings.ffprobe_path)
        self._ffprobe_edit.setPlaceholderText(env.ffprobe_path or tr("dlg_placeholder_auto"))
        fp_row = QHBoxLayout()
        fp_row.addWidget(QLabel("ffprobe:"))
        fp_row.addWidget(self._ffprobe_edit, 1)
        fp_btn = QPushButton(tr("dlg_browse"))
        fp_btn.clicked.connect(lambda: self._pick_exe(self._ffprobe_edit, "ffprobe"))
        fp_row.addWidget(fp_btn)
        layout.addLayout(fp_row)

        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel
        )
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)

    def _pick_exe(self, target: QLineEdit, name: str) -> None:
        flt = tr("dlg_pick_exe_filter") if sys.platform == "win32" else "All Files (*)"
        path, _ = QFileDialog.getOpenFileName(
            self, tr("dlg_pick_exe_title", name=name), target.text(), flt
        )
        if path:
            target.setText(path)

    def get_paths(self) -> tuple[str, str]:
        return self._ffmpeg_edit.text().strip(), self._ffprobe_edit.text().strip()


class MainWindow(QMainWindow):
    def __init__(self) -> None:
        super().__init__()
        self._settings: AppSettings = load_settings()
        set_language(self._settings.language)
        self.setWindowTitle(tr("window_title"))
        self.resize(
            max(1024, int(self._settings.window_width)),
            max(680, int(self._settings.window_height)),
        )
        self.setMinimumSize(1024, 680)
        self._env: FFmpegEnvironment = FFmpegEnvironment(ffmpeg_path=None, ffprobe_path=None)
        self._env_probing: bool = True
        self._source_info: Optional[MediaInfo] = None
        self._mask_info: Optional[MediaInfo] = None
        self._preview_mode: PreviewMode = PreviewMode.COMPOSITE
        self._last_output_paths: List[Path] = []
        self._track_points: List[TrackPoint] = []
        self._ai_tracking_active: bool = False
        self._live_src_frame: Optional[QImage] = None
        self._live_sam_mask: Optional[QImage] = None
        self._live_sam_frame_idx: int = -1

        self._preview_engine = PreviewEngine(self)
        self._preview_engine.preview_started.connect(self._on_preview_started)
        self._preview_engine.preview_ready.connect(self._on_preview_ready)
        self._preview_engine.preview_failed.connect(self._on_preview_failed)

        self._ai_controller = AiTrackingController(self)
        self._ai_controller.status_changed.connect(self._on_ai_status)
        self._ai_controller.single_mask_ready.connect(self._on_ai_single_mask_ready)
        self._ai_controller.single_mask_failed.connect(self._on_ai_single_mask_failed)
        self._ai_controller.track_progress.connect(self._on_ai_track_progress)
        self._ai_controller.track_finished.connect(self._on_ai_track_finished)
        self._ai_controller.track_cancelled.connect(self._on_ai_track_cancelled)
        self._ai_controller.track_failed.connect(self._on_ai_track_failed)

        self._render_runner = RenderRunner(self)
        self._render_runner.started.connect(self._on_render_started)
        self._render_runner.progress_updated.connect(self._on_render_progress)
        self._render_runner.log_line.connect(self._on_render_log)
        self._render_runner.finished_ok.connect(self._on_render_finished_ok)
        self._render_runner.finished_cancelled.connect(self._on_render_cancelled)
        self._render_runner.finished_error.connect(self._on_render_error)

        self._preview_debounce = QTimer(self)
        self._preview_debounce.setSingleShot(True)
        self._preview_debounce.setInterval(150)
        self._preview_debounce.timeout.connect(self._trigger_preview_now)

        self._build_ui()
        self._apply_saved_settings()
        self._refresh_env_badge()
        self._ai_panel.set_ai_availability(False, tr("ai_checking"))

        # Run FFmpeg + PyTorch GPU detection in background so window appears immediately
        self._startup_probe = _StartupProbeThread(
            self._settings.ffmpeg_path, self._settings.ffprobe_path, self
        )
        self._startup_probe.probe_done.connect(self._on_startup_probe_done)
        self._startup_probe.start()

    def _on_startup_probe_done(self, env: FFmpegEnvironment, ai_ok: bool, ai_msg: str) -> None:
        self._env = env
        self._env_probing = False
        self._refresh_env_badge()
        self._ai_panel.set_ai_availability(ai_ok, ai_msg)

    def _build_ui(self) -> None:
        root = QWidget()
        self.setCentralWidget(root)
        root_layout = QVBoxLayout(root)
        root_layout.setContentsMargins(0, 0, 0, 0)
        root_layout.setSpacing(0)

        # Top bar
        top_bar = QFrame()
        top_bar.setObjectName("TopBar")
        top_bar.setFixedHeight(48)
        top_layout = QHBoxLayout(top_bar)
        top_layout.setContentsMargins(16, 0, 16, 0)

        app_title = QLabel("Audience Blur Compositor")
        app_title.setStyleSheet("font-size: 15px; font-weight: 700; color: #f8fafc; background: transparent;")
        self._subtitle_lbl = QLabel(tr("app_subtitle"))
        self._subtitle_lbl.setObjectName("MutedText")

        self._env_pill = QLabel("...")

        self._lang_combo = QComboBox()
        self._lang_combo.setFixedHeight(30)
        self._lang_combo.setFixedWidth(104)
        for code, name in SUPPORTED_LANGUAGES:
            self._lang_combo.addItem(name, code)
        idx = self._lang_combo.findData(self._settings.language)
        if idx >= 0:
            self._lang_combo.setCurrentIndex(idx)
        self._lang_combo.currentIndexChanged.connect(self._on_language_changed)

        self._settings_btn = QPushButton(tr("btn_settings"))
        self._settings_btn.setFixedHeight(30)
        self._settings_btn.clicked.connect(self._open_settings)

        top_layout.addWidget(app_title)
        top_layout.addSpacing(8)
        top_layout.addWidget(self._subtitle_lbl)
        top_layout.addStretch()
        top_layout.addWidget(self._env_pill)
        top_layout.addSpacing(8)
        top_layout.addWidget(self._lang_combo)
        top_layout.addSpacing(6)
        top_layout.addWidget(self._settings_btn)
        root_layout.addWidget(top_bar)

        # Main splitter: Left preview (58%) / Right controls (42%)
        self._splitter = QSplitter(Qt.Orientation.Horizontal)
        self._splitter.setHandleWidth(6)
        root_layout.addWidget(self._splitter, 1)

        # --- Left pane: Preview & Timeline ---
        left_pane = QWidget()
        left_layout = QVBoxLayout(left_pane)
        left_layout.setContentsMargins(12, 12, 6, 12)
        left_layout.setSpacing(8)

        # Preview toolbar
        toolbar = QHBoxLayout()
        toolbar.setSpacing(6)

        self._mode_group = QButtonGroup(self)
        self._mode_group.setExclusive(True)
        self._mode_buttons: List[tuple[QPushButton, str]] = []
        mode_defs = [
            ("mode_composite", PreviewMode.COMPOSITE),
            ("mode_source", PreviewMode.SOURCE),
            ("mode_mask_overlay", PreviewMode.MASK_OVERLAY),
            ("mode_mask_only", PreviewMode.MASK_ONLY),
        ]
        for idx, (key, mode) in enumerate(mode_defs):
            btn = QPushButton(tr(key))
            btn.setObjectName("SegButton")
            btn.setCheckable(True)
            if idx == 0:
                btn.setChecked(True)
            btn.clicked.connect(lambda _c, m=mode: self._set_preview_mode(m))
            self._mode_group.addButton(btn)
            self._mode_buttons.append((btn, key))
            toolbar.addWidget(btn)

        toolbar.addStretch()

        self._fit_btn = QPushButton(tr("btn_fit"))
        self._fit_btn.setObjectName("SegButton")
        self._fit_btn.setCheckable(True)
        self._fit_btn.setChecked(True)
        self._fit_btn.clicked.connect(self._on_fit_clicked)

        self._zoom100_btn = QPushButton(tr("btn_zoom100"))
        self._zoom100_btn.setObjectName("SegButton")
        self._zoom100_btn.setCheckable(True)
        self._zoom100_btn.setToolTip(tr("tip_zoom100"))
        self._zoom100_btn.clicked.connect(self._on_zoom100_clicked)

        self._zoom_group = QButtonGroup(self)
        self._zoom_group.setExclusive(True)
        self._zoom_group.addButton(self._fit_btn)
        self._zoom_group.addButton(self._zoom100_btn)

        toolbar.addWidget(self._fit_btn)
        toolbar.addWidget(self._zoom100_btn)
        left_layout.addLayout(toolbar)

        self._canvas = PreviewCanvas()
        self._canvas.zoom_mode_changed.connect(self._on_canvas_zoom_changed)
        self._canvas.point_clicked.connect(self._on_canvas_point_clicked)
        self._canvas.point_delete_requested.connect(self._on_canvas_point_deleted)
        left_layout.addWidget(self._canvas, 1)

        # Timeline bar
        timeline_card = QFrame()
        timeline_card.setObjectName("SectionCard")
        tl_layout = QVBoxLayout(timeline_card)
        tl_layout.setContentsMargins(10, 8, 10, 8)
        tl_layout.setSpacing(6)

        slider_row = QHBoxLayout()
        self._time_cur_lbl = QLabel("00:00.00")
        self._time_cur_lbl.setFixedWidth(68)
        self._time_cur_lbl.setStyleSheet("font-family: Consolas, monospace; background: transparent;")
        self._timeline_slider = ClickJumpSlider(Qt.Orientation.Horizontal)
        self._timeline_slider.setRange(0, 1000)
        self._timeline_slider.setSingleStep(100)
        self._timeline_slider.setPageStep(1000)
        self._timeline_slider.setEnabled(False)
        self._timeline_slider.valueChanged.connect(self._on_timeline_moved)
        self._time_dur_lbl = QLabel("00:00.00")
        self._time_dur_lbl.setFixedWidth(68)
        self._time_dur_lbl.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        self._time_dur_lbl.setStyleSheet("font-family: Consolas, monospace; color: #9a9aa8; background: transparent;")

        slider_row.addWidget(self._time_cur_lbl)
        slider_row.addWidget(self._timeline_slider, 1)
        slider_row.addWidget(self._time_dur_lbl)
        tl_layout.addLayout(slider_row)

        ctrl_row = QHBoxLayout()
        self._step_back_btn = QPushButton("-1s")
        self._step_back_btn.setFixedWidth(44)
        self._step_back_btn.setEnabled(False)
        self._step_back_btn.clicked.connect(lambda: self._step_timeline(-1.0))

        self._step_prev_f_btn = QPushButton("-1f")
        self._step_prev_f_btn.setFixedWidth(42)
        self._step_prev_f_btn.setEnabled(False)
        self._step_prev_f_btn.clicked.connect(lambda: self._step_frames(-1))

        self._step_next_f_btn = QPushButton("+1f")
        self._step_next_f_btn.setFixedWidth(42)
        self._step_next_f_btn.setEnabled(False)
        self._step_next_f_btn.clicked.connect(lambda: self._step_frames(1))

        self._step_fwd_btn = QPushButton("+1s")
        self._step_fwd_btn.setFixedWidth(44)
        self._step_fwd_btn.setEnabled(False)
        self._step_fwd_btn.clicked.connect(lambda: self._step_timeline(1.0))

        self._refresh_btn = QPushButton(tr("btn_refresh_preview"))
        self._refresh_btn.setEnabled(False)
        self._refresh_btn.clicked.connect(self._trigger_preview_now)

        self._auto_preview_chk = QCheckBox(tr("chk_auto_preview"))
        self._auto_preview_chk.setChecked(True)

        self._preview_info_lbl = QLabel("")
        self._preview_info_lbl.setObjectName("MutedText")

        ctrl_row.addWidget(self._step_back_btn)
        ctrl_row.addWidget(self._step_prev_f_btn)
        ctrl_row.addWidget(self._step_next_f_btn)
        ctrl_row.addWidget(self._step_fwd_btn)
        ctrl_row.addSpacing(8)
        ctrl_row.addWidget(self._refresh_btn)
        ctrl_row.addWidget(self._auto_preview_chk)
        ctrl_row.addStretch()
        ctrl_row.addWidget(self._preview_info_lbl)
        tl_layout.addLayout(ctrl_row)

        left_layout.addWidget(timeline_card)
        self._splitter.addWidget(left_pane)

        # --- Right pane: Scrollable Controls ---
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        right_container = QWidget()
        right_layout = QVBoxLayout(right_container)
        right_layout.setContentsMargins(6, 12, 12, 12)
        right_layout.setSpacing(10)

        # 1. File input section
        input_card = QFrame()
        input_card.setObjectName("SectionCard")
        in_layout = QVBoxLayout(input_card)
        in_layout.setContentsMargins(12, 10, 12, 10)
        in_layout.setSpacing(8)

        self._in_title_lbl = QLabel(tr("sec1_title"))
        self._in_title_lbl.setObjectName("SectionTitle")
        in_layout.addWidget(self._in_title_lbl)

        self._source_card = FileDropCard(tr("src_title"), tr("src_hint"))
        self._source_card.file_selected.connect(self._load_source_file)

        self._mask_card = FileDropCard(tr("mask_title"), tr("mask_hint"))
        self._mask_card.file_selected.connect(self._load_mask_file)

        in_layout.addWidget(self._source_card)
        in_layout.addWidget(self._mask_card)

        self._banner_layout = QVBoxLayout()
        self._banner_layout.setSpacing(4)
        in_layout.addLayout(self._banner_layout)

        right_layout.addWidget(input_card)

        # 1.5 Built-in SAM 2.1 AI Tracking panel
        self._ai_panel = AiTrackPanel()
        self._ai_panel.mark_mode_toggled.connect(self._on_mark_mode_toggled)
        self._ai_panel.undo_point_requested.connect(self._undo_last_point)
        self._ai_panel.clear_frame_points_requested.connect(self._clear_current_frame_points)
        self._ai_panel.clear_points_requested.connect(self._clear_all_points)
        self._ai_panel.prev_marked_frame_requested.connect(lambda: self._jump_marked_frame(-1))
        self._ai_panel.next_marked_frame_requested.connect(lambda: self._jump_marked_frame(1))
        self._ai_panel.start_tracking_requested.connect(self._start_ai_tracking)
        self._ai_panel.cancel_tracking_requested.connect(self._ai_controller.cancel_tracking)
        right_layout.addWidget(self._ai_panel)

        # 2. Visual parameters
        self._param_panel = ParamPanel()
        self._param_panel.params_changed.connect(self._on_visual_params_changed)
        right_layout.addWidget(self._param_panel)

        # 3. Export settings & progress
        self._export_panel = ExportPanel()
        self._export_panel.export_params_changed.connect(self._update_command_preview)
        self._export_panel.start_render_requested.connect(self._start_render)
        self._export_panel.cancel_render_requested.connect(self._render_runner.cancel)
        self._export_panel.open_output_dir_requested.connect(self._open_output_dir)
        right_layout.addWidget(self._export_panel)

        # 4. Collapsible log drawer
        self._log_drawer = LogDrawer()
        right_layout.addWidget(self._log_drawer)

        right_layout.addStretch()
        scroll.setWidget(right_container)
        self._splitter.addWidget(scroll)
        self._splitter.setSizes([
            max(320, int(self._settings.splitter_left)),
            max(320, int(self._settings.splitter_right)),
        ])

    def _apply_saved_settings(self) -> None:
        self._auto_preview_chk.setChecked(self._settings.auto_preview)
        try:
            chroma = ChromaPrecision(self._settings.chroma_precision)
        except ValueError:
            chroma = ChromaPrecision.YUV420
        try:
            mask_range = MaskRangeMode(self._settings.mask_range_mode)
        except ValueError:
            mask_range = MaskRangeMode.AUTO
        self._param_panel.set_params(
            VisualParams(
                blur_strength=self._settings.blur_strength,
                mask_feather=self._settings.mask_feather,
                mask_expand=self._settings.mask_expand,
                bg_dimming=self._settings.bg_dimming,
                bg_saturation=self._settings.bg_saturation,
                mask_range_mode=mask_range,
                hdr_tonemap=self._settings.hdr_tonemap,
                chroma_precision=chroma,
            )
        )
        self._ai_panel.set_model_size(self._settings.ai_model_size)
        self._ai_panel.set_fast_stride(self._settings.ai_fast_stride)
        if self._settings.last_output_dir:
            self._export_panel.set_output_dir(self._settings.last_output_dir)
        self._export_panel.set_saved_preset(
            self._settings.export_preset,
            self._settings.x_codec,
            custom_codec_val=self._settings.custom_codec,
            custom_cq=self._settings.custom_cq,
            custom_maxrate_mbps=self._settings.custom_maxrate_mbps,
            custom_scale_short_side=self._settings.custom_scale_short_side,
        )

    def _save_current_settings(self) -> None:
        vp = self._param_panel.get_params()
        ep = self._export_panel.get_params()
        self._settings.auto_preview = self._auto_preview_chk.isChecked()
        self._settings.blur_strength = vp.blur_strength
        self._settings.mask_feather = vp.mask_feather
        self._settings.mask_expand = vp.mask_expand
        self._settings.bg_dimming = vp.bg_dimming
        self._settings.bg_saturation = vp.bg_saturation
        self._settings.mask_range_mode = vp.mask_range_mode.value
        self._settings.hdr_tonemap = vp.hdr_tonemap
        self._settings.chroma_precision = vp.chroma_precision.value
        self._settings.ai_model_size = self._ai_panel.selected_model_size().value
        self._settings.ai_fast_stride = self._ai_panel.is_fast_stride()
        self._settings.export_preset = ep.preset.value
        self._settings.x_codec = ep.x_codec.value
        self._settings.custom_codec = ep.custom_codec.value
        self._settings.custom_cq = ep.custom_cq
        self._settings.custom_maxrate_mbps = ep.custom_maxrate_mbps
        self._settings.custom_scale_short_side = ep.custom_scale_short_side
        if ep.output_dir:
            self._settings.last_output_dir = ep.output_dir
        self._settings.window_maximized = self.isMaximized()
        geom = self.normalGeometry() if self.isMaximized() else self.geometry()
        if geom.width() >= 640 and geom.height() >= 480:
            self._settings.window_width = geom.width()
            self._settings.window_height = geom.height()
        sizes = self._splitter.sizes()
        if len(sizes) == 2 and sizes[0] > 100 and sizes[1] > 100:
            self._settings.splitter_left = sizes[0]
            self._settings.splitter_right = sizes[1]
        save_settings(self._settings)

    def closeEvent(self, event) -> None:
        if self._render_runner.is_running:
            reply = QMessageBox.question(
                self,
                tr("msg_closing_title"),
                tr("msg_closing_body"),
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            )
            if reply != QMessageBox.StandardButton.Yes:
                event.ignore()
                return
            self._render_runner.cancel()
        if self._ai_tracking_active:
            reply = QMessageBox.question(
                self,
                tr("msg_closing_ai_title"),
                tr("msg_closing_ai_body"),
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            )
            if reply != QMessageBox.StandardButton.Yes:
                event.ignore()
                return
            self._ai_controller.cancel_tracking()
        if hasattr(self, "_startup_probe") and self._startup_probe.isRunning():
            self._startup_probe.wait(3000)
        self._preview_engine.cancel()
        self._ai_controller.shutdown()
        self._save_current_settings()
        super().closeEvent(event)

    def _on_language_changed(self) -> None:
        lang = str(self._lang_combo.currentData() or "zh_TW")
        set_language(lang)
        self._settings.language = lang
        save_settings(self._settings)
        self.retranslate_ui()

    def retranslate_ui(self) -> None:
        self.setWindowTitle(tr("window_title"))
        self._subtitle_lbl.setText(tr("app_subtitle"))
        self._settings_btn.setText(tr("btn_settings"))
        for btn, key in self._mode_buttons:
            btn.setText(tr(key))
        self._fit_btn.setText(tr("btn_fit"))
        self._zoom100_btn.setText(tr("btn_zoom100"))
        self._zoom100_btn.setToolTip(tr("tip_zoom100"))
        self._refresh_btn.setText(tr("btn_refresh_preview"))
        self._auto_preview_chk.setText(tr("chk_auto_preview"))
        self._in_title_lbl.setText(tr("sec1_title"))
        self._source_card.set_texts(tr("src_title"), tr("src_hint"))
        self._mask_card.set_texts(tr("mask_title"), tr("mask_hint"))
        if self._source_info is not None:
            self._source_card.set_media_info(self._source_info)
        if self._mask_info is not None:
            self._mask_card.set_media_info(self._mask_info)
        self._refresh_validation()
        self._ai_panel.set_ai_availability(*check_ai_environment())
        self._canvas.retranslate_ui()
        self._ai_panel.retranslate_ui()
        self._param_panel.retranslate_ui()
        self._export_panel.retranslate_ui()
        self._log_drawer.retranslate_ui()
        self._refresh_env_badge()

    def _refresh_env_badge(self) -> None:
        if self._env_probing:
            self._env_pill.setObjectName("StatusPillWarn")
            self._env_pill.setText(tr("pill_detecting"))
            self._env_pill.setToolTip("")
        elif self._env.is_ready and self._env.has_nvenc:
            self._env_pill.setObjectName("StatusPillOk")
            self._env_pill.setText(tr("pill_ready"))
            self._env_pill.setToolTip(f"{self._env.version_line}\n{self._env.ffmpeg_path}")
        elif self._env.is_ready and self._env.has_videotoolbox:
            self._env_pill.setObjectName("StatusPillOk")
            self._env_pill.setText(tr("pill_ready_vt"))
            self._env_pill.setToolTip(f"{self._env.version_line}\n{self._env.ffmpeg_path}")
        elif self._env.is_ready and self._env.nvenc_error:
            self._env_pill.setObjectName("StatusPillWarn")
            self._env_pill.setText(tr("pill_nvenc_mismatch"))
            self._env_pill.setToolTip(
                f"{self._env.version_line}\n{self._env.ffmpeg_path}\n\n{self._env.nvenc_error}"
            )
        elif self._env.is_ready:
            self._env_pill.setObjectName("StatusPillWarn")
            self._env_pill.setText(tr("pill_no_nvenc"))
            self._env_pill.setToolTip(f"{self._env.version_line}\n{self._env.ffmpeg_path}")
        else:
            self._env_pill.setObjectName("StatusPillErr")
            self._env_pill.setText(tr("pill_not_ready"))
            self._env_pill.setToolTip(self._env.error)

        self._env_pill.style().unpolish(self._env_pill)
        self._env_pill.style().polish(self._env_pill)
        self._update_ready_state()

    def _open_settings(self) -> None:
        dlg = _SettingsDialog(self._settings, self._env, self)
        if dlg.exec() == QDialog.DialogCode.Accepted:
            ff, fp = dlg.get_paths()
            self._settings.ffmpeg_path = ff
            self._settings.ffprobe_path = fp
            save_settings(self._settings)
            self._env = detect_ffmpeg_environment(ff, fp)
            self._refresh_env_badge()

    def _load_source_file(self, path: str) -> None:
        if not self._env.ffprobe_path:
            QMessageBox.warning(
                self, tr("msg_no_ffprobe_title"), self._env.error or tr("msg_no_ffprobe_body")
            )
            return
        try:
            info = probe_media(self._env.ffprobe_path, path)
        except Exception as exc:
            QMessageBox.critical(self, tr("msg_load_src_err"), str(exc))
            return

        self._preview_engine.cancel()
        self._source_info = info
        self._source_card.set_media_info(info)

        # Clear previous video's matte, tracking points, live AI cache, and export progress
        self._mask_info = None
        self._mask_card.set_media_info(None)
        self._last_output_paths = []
        self._live_src_frame = None
        self._live_sam_mask = None
        self._live_sam_frame_idx = -1
        self._track_points.clear()
        self._canvas.set_mark_mode(False)
        self._canvas.set_frame_points([])
        self._canvas.set_ai_mask_grayscale(None)
        self._ai_panel.reset_for_new_source()
        self._ai_panel.set_has_source(True)
        self._export_panel.reset_for_new_source()
        self._sync_points_ui()

        # Configure timeline to source duration
        dur_ms = max(1, int(round(info.duration * 1000)))
        self._timeline_slider.blockSignals(True)
        self._timeline_slider.setRange(0, dur_ms)
        # Jump to 10% into the clip so initial preview isn't a black fade-in frame
        self._timeline_slider.setValue(min(dur_ms // 10, dur_ms))
        self._timeline_slider.blockSignals(False)
        self._timeline_slider.setEnabled(True)
        self._step_back_btn.setEnabled(True)
        self._step_prev_f_btn.setEnabled(True)
        self._step_next_f_btn.setEnabled(True)
        self._step_fwd_btn.setEnabled(True)
        self._time_dur_lbl.setText(format_duration(info.duration))
        self._time_cur_lbl.setText(format_duration(self._current_timestamp()))

        self._refresh_validation()
        self._update_ready_state()
        self._schedule_preview(immediate=True)

    def _load_mask_file(self, path: str) -> None:
        if not self._env.ffprobe_path:
            QMessageBox.warning(
                self, tr("msg_no_ffprobe_title"), self._env.error or tr("msg_no_ffprobe_body")
            )
            return
        try:
            info = probe_media(self._env.ffprobe_path, path)
        except Exception as exc:
            QMessageBox.critical(self, tr("msg_load_mask_err"), str(exc))
            return

        self._mask_info = info
        self._mask_card.set_media_info(info)
        self._refresh_validation()
        self._update_ready_state()
        self._schedule_preview(immediate=True)

    def _refresh_validation(self) -> None:
        while self._banner_layout.count():
            item = self._banner_layout.takeAt(0)
            w = item.widget()
            if w is not None:
                w.deleteLater()

        if self._source_info is None or self._mask_info is None:
            return

        msgs: List[ValidationMessage] = validate_pair(self._source_info, self._mask_info)
        for msg in msgs:
            lbl = QLabel(("⚠ " if msg.level == "warning" else "ℹ ") + msg.text)
            lbl.setObjectName("BannerWarn" if msg.level == "warning" else "BannerInfo")
            lbl.setWordWrap(True)
            self._banner_layout.addWidget(lbl)

    def _set_busy_lock(self, busy: bool) -> None:
        """Prevent loading new videos, scrubbing timeline, or changing settings during AI tracking / rendering."""
        self._source_card.setEnabled(not busy)
        self._mask_card.setEnabled(not busy)
        self._settings_btn.setEnabled(not busy)
        self._lang_combo.setEnabled(not busy)
        has_src = self._source_info is not None
        self._timeline_slider.setEnabled(has_src and not busy)
        self._step_back_btn.setEnabled(has_src and not busy)
        self._step_prev_f_btn.setEnabled(has_src and not busy)
        self._step_next_f_btn.setEnabled(has_src and not busy)
        self._step_fwd_btn.setEnabled(has_src and not busy)

    def _update_ready_state(self) -> None:
        busy = self._render_runner.is_running or self._ai_tracking_active
        self._set_busy_lock(busy)
        can_preview = self._env.is_ready and self._source_info is not None and not busy
        ready = (
            self._env.is_ready
            and self._source_info is not None
            and self._mask_info is not None
            and not busy
        )
        self._refresh_btn.setEnabled(can_preview)
        self._export_panel.set_can_start(ready)
        self._update_command_preview()

    def _update_command_preview(self) -> None:
        if not self._env.ffmpeg_path or not self._source_info or not self._mask_info:
            self._export_panel.set_output_preview([])
            self._log_drawer.set_command_preview("")
            return
        vp = self._param_panel.get_params()
        ep = self._export_panel.get_params()
        cmd, out_paths = build_render_command(
            self._env.ffmpeg_path,
            self._source_info,
            self._mask_info,
            vp,
            ep,
            hw_backend=self._env.hw_backend,
            hevc_bframes_ok=self._env.hevc_bframes_ok,
            has_zscale=self._env.has_zscale,
        )
        self._export_panel.set_output_preview(out_paths)
        self._log_drawer.set_command_preview(_format_cli(cmd))

    def _current_timestamp(self) -> float:
        return self._timeline_slider.value() / 1000.0

    def _current_frame_idx(self) -> int:
        if self._source_info is None:
            return 0
        fps = self._source_info.video.fps if self._source_info.video.fps > 0 else 60.0
        idx = int(round(self._current_timestamp() * fps))
        if self._source_info.video.frame_count > 0:
            return max(0, min(idx, self._source_info.video.frame_count - 1))
        return max(0, idx)

    def _on_timeline_moved(self, _val: int) -> None:
        self._time_cur_lbl.setText(format_duration(self._current_timestamp()))
        self._live_sam_mask = None
        self._live_sam_frame_idx = -1
        self._canvas.set_ai_mask_grayscale(None)
        self._sync_points_ui()
        self._schedule_preview()

    def _step_timeline(self, delta_sec: float) -> None:
        new_ms = int(round((self._current_timestamp() + delta_sec) * 1000))
        new_ms = max(0, min(self._timeline_slider.maximum(), new_ms))
        self._timeline_slider.setValue(new_ms)

    def _step_frames(self, delta_frames: int) -> None:
        if not self._source_info:
            return
        fps = self._source_info.video.fps if self._source_info.video.fps > 0 else 60.0
        self._step_timeline(delta_frames / fps)

    def _set_preview_mode(self, mode: PreviewMode) -> None:
        self._preview_mode = mode
        if self._try_render_live_sam_composite():
            return
        self._schedule_preview(immediate=True)

    def _on_fit_clicked(self) -> None:
        self._canvas.set_fit_mode()

    def _on_zoom100_clicked(self) -> None:
        self._canvas.set_actual_size_mode()

    def keyPressEvent(self, event: QKeyEvent) -> None:
        """Convenient shortcuts for timeline stepping, undo point, and quick Composite/Source toggle."""
        focused = QApplication.focusWidget()
        if isinstance(focused, (QLineEdit, QSpinBox, QPlainTextEdit)):
            super().keyPressEvent(event)
            return

        busy = self._render_runner.is_running or self._ai_tracking_active
        key = event.key()
        mods = event.modifiers()

        if not busy and self._source_info is not None:
            if key == Qt.Key.Key_Left:
                if mods & Qt.KeyboardModifier.ShiftModifier:
                    self._step_timeline(-1.0)
                else:
                    self._step_frames(-1)
                event.accept()
                return
            if key == Qt.Key.Key_Right:
                if mods & Qt.KeyboardModifier.ShiftModifier:
                    self._step_timeline(1.0)
                else:
                    self._step_frames(1)
                event.accept()
                return
            if (
                key == Qt.Key.Key_Z
                and (mods & Qt.KeyboardModifier.ControlModifier)
                and self._ai_panel.is_mark_mode()
                and self._track_points
            ):
                self._undo_last_point()
                event.accept()
                return
            if key == Qt.Key.Key_Space and not mods:
                new_mode = (
                    PreviewMode.SOURCE
                    if self._preview_mode == PreviewMode.COMPOSITE
                    else PreviewMode.COMPOSITE
                )
                target_idx = 1 if new_mode == PreviewMode.SOURCE else 0
                buttons = self._mode_group.buttons()
                if target_idx < len(buttons):
                    buttons[target_idx].setChecked(True)
                self._set_preview_mode(new_mode)
                event.accept()
                return

        super().keyPressEvent(event)

    def _needs_native_preview(self) -> bool:
        """Only render full native 4K preview when zoomed in (>= 50%); keep fast 1280px when zoomed out."""
        return (not self._canvas.is_fit_mode) and (self._canvas.display_scale >= 0.5)

    def _on_canvas_zoom_changed(self, is_zoomed: bool) -> None:
        self._zoom100_btn.blockSignals(True)
        self._fit_btn.blockSignals(True)
        self._zoom100_btn.setChecked(is_zoomed)
        self._fit_btn.setChecked(not is_zoomed)
        self._zoom100_btn.blockSignals(False)
        self._fit_btn.blockSignals(False)
        # Upgrade preview image to native 4K only when genuinely zoomed in (>= 50%)
        if self._needs_native_preview():
            self._schedule_preview(immediate=True)

    def _on_visual_params_changed(self) -> None:
        self._update_command_preview()
        if self._try_render_live_sam_composite():
            return
        self._schedule_preview()

    def _try_render_live_sam_composite(self) -> bool:
        """If in AI mark mode with a live SAM mask on current frame, render instant preview in memory."""
        if (
            not self._ai_panel.is_mark_mode()
            or self._live_src_frame is None
            or self._live_sam_mask is None
            or self._live_sam_frame_idx != self._current_frame_idx()
            or self._source_info is None
        ):
            return False

        if self._preview_mode == PreviewMode.MASK_OVERLAY:
            # Show clean source + translucent cyan SAM mask (click-friendly default)
            self._canvas.set_image(
                self._live_src_frame,
                badge_text=f"{self._live_src_frame.width()}×{self._live_src_frame.height()} · Live AI",
            )
            self._canvas.set_ai_mask_grayscale(self._live_sam_mask)
            return True

        # Render live Composite / Mask Only / Source instantly (~30ms) with current sliders!
        rendered = render_live_sam_preview(
            src_qimg=self._live_src_frame,
            mask_qimg=self._live_sam_mask,
            params=self._param_panel.get_params(),
            mode=self._preview_mode,
            source_full_width=self._source_info.video.effective_width,
        )
        self._canvas.set_ai_mask_grayscale(None)
        self._canvas.set_image(
            rendered,
            badge_text=f"{rendered.width()}×{rendered.height()} · Live AI",
        )
        return True

    def _schedule_preview(self, immediate: bool = False) -> None:
        if not self._env.ffmpeg_path or not self._source_info:
            return
        if not immediate and not self._auto_preview_chk.isChecked():
            return
        if immediate:
            self._preview_debounce.stop()
            self._trigger_preview_now()
        else:
            self._preview_debounce.start()

    def _trigger_preview_now(self) -> None:
        if (
            not self._env.ffmpeg_path
            or not self._source_info
            or self._ai_tracking_active
            or self._render_runner.is_running
        ):
            return
        native_hi_res = self._needs_native_preview()
        # When in AI mark mode OR when no matte is loaded yet, render clean source frame
        if self._ai_panel.is_mark_mode() or self._mask_info is None:
            max_edge = 1280 if self._ai_panel.is_mark_mode() else (0 if native_hi_res else 1600)
            cmd = build_source_frame_command(
                ffmpeg_path=self._env.ffmpeg_path,
                source_info=self._source_info,
                timestamp_sec=self._current_timestamp(),
                max_preview_edge=max_edge,
                hdr_tonemap=self._param_panel.get_params().hdr_tonemap,
                has_zscale=self._env.has_zscale,
            )
            self._preview_engine.request_preview(cmd)
            return

        # Fast 1280px max-edge in Fit/zoomed-out view (~9x faster than 4K); full native 4K when zoomed >= 50%
        max_edge = 0 if native_hi_res else 1280
        cmd = build_preview_command(
            ffmpeg_path=self._env.ffmpeg_path,
            source_info=self._source_info,
            mask_info=self._mask_info,
            visual_params=self._param_panel.get_params(),
            timestamp_sec=self._current_timestamp(),
            mode=self._preview_mode,
            max_preview_edge=max_edge,
            has_zscale=self._env.has_zscale,
        )
        self._preview_engine.request_preview(cmd)

    def _on_preview_started(self) -> None:
        self._preview_info_lbl.setText(tr("preview_rendering"))

    def _on_preview_ready(self, image: QImage, elapsed_ms: float) -> None:
        res_note = f"{image.width()}×{image.height()}"
        if self._ai_panel.is_mark_mode() or self._mask_info is None:
            self._live_src_frame = image
        self._canvas.set_image(image, badge_text=f"{res_note} · {elapsed_ms:.0f} ms")
        self._preview_info_lbl.setText(tr("preview_elapsed", ms=elapsed_ms))
        # If in mark mode (and not currently full-tracking), refresh SAM 2.1 overlay
        if self._ai_panel.is_mark_mode() and not self._ai_tracking_active:
            f_idx = self._current_frame_idx()
            pts = [p for p in self._track_points if p.frame_idx == f_idx]
            if pts:
                self._ai_controller.predict_frame(
                    image, pts, f_idx, self._ai_panel.selected_model_size()
                )

    def _on_preview_failed(self, err: str) -> None:
        self._preview_info_lbl.setText(tr("preview_failed"))
        self._log_drawer.append_log(f"[Preview Error] {err}")

    # --- Built-in SAM 2.1 AI Tracking ---

    def _on_mark_mode_toggled(self, enabled: bool) -> None:
        self._canvas.set_mark_mode(enabled)
        if not enabled:
            self._canvas.set_ai_mask_grayscale(None)
        self._sync_points_ui()
        self._schedule_preview(immediate=True)

    def _on_canvas_point_clicked(self, x_norm: float, y_norm: float, label: int) -> None:
        if not self._source_info or self._ai_tracking_active:
            return
        f_idx = self._current_frame_idx()
        obj_id = self._ai_panel.active_object_id()
        self._track_points.append(
            TrackPoint(
                frame_idx=f_idx,
                obj_id=obj_id,
                x_norm=x_norm,
                y_norm=y_norm,
                label=label,
            )
        )
        self._sync_points_ui()
        self._request_ai_single_mask()

    def _on_canvas_point_deleted(self, pt: TrackPoint) -> None:
        if self._ai_tracking_active:
            return
        try:
            self._track_points.remove(pt)
        except ValueError:
            return
        self._sync_points_ui()
        self._request_ai_single_mask()

    def _undo_last_point(self) -> None:
        if not self._track_points:
            return
        # Prefer undoing the last point on the current frame first so Undo always has visual feedback
        cur_f = self._current_frame_idx()
        for idx in range(len(self._track_points) - 1, -1, -1):
            if self._track_points[idx].frame_idx == cur_f:
                self._track_points.pop(idx)
                self._sync_points_ui()
                self._request_ai_single_mask()
                return
        self._track_points.pop()
        self._sync_points_ui()
        self._request_ai_single_mask()

    def _clear_current_frame_points(self) -> None:
        cur_f = self._current_frame_idx()
        before = len(self._track_points)
        self._track_points = [p for p in self._track_points if p.frame_idx != cur_f]
        if len(self._track_points) == before:
            return
        self._live_sam_mask = None
        self._live_sam_frame_idx = -1
        self._canvas.set_ai_mask_grayscale(None)
        if self._live_src_frame is not None:
            self._canvas.set_image(self._live_src_frame)
        self._sync_points_ui()

    def _clear_all_points(self) -> None:
        self._track_points.clear()
        self._live_sam_mask = None
        self._live_sam_frame_idx = -1
        self._canvas.set_ai_mask_grayscale(None)
        self._ai_panel.reset_objects()
        if self._live_src_frame is not None:
            self._canvas.set_image(self._live_src_frame)
        self._sync_points_ui()

    def _jump_marked_frame(self, direction: int) -> None:
        if not self._track_points or self._source_info is None:
            return
        marked_frames = sorted({p.frame_idx for p in self._track_points})
        cur_f = self._current_frame_idx()
        if direction < 0:
            earlier = [f for f in marked_frames if f < cur_f]
            target_f = earlier[-1] if earlier else marked_frames[-1]
        else:
            later = [f for f in marked_frames if f > cur_f]
            target_f = later[0] if later else marked_frames[0]
        fps = self._source_info.video.fps if self._source_info.video.fps > 0 else 60.0
        target_ms = int(round((target_f / fps) * 1000.0))
        target_ms = max(0, min(self._timeline_slider.maximum(), target_ms))
        self._timeline_slider.setValue(target_ms)

    def _sync_points_ui(self) -> None:
        cur_f = self._current_frame_idx()
        cur_pts = [p for p in self._track_points if p.frame_idx == cur_f]
        self._canvas.set_frame_points(cur_pts)
        num_objs = len({p.obj_id for p in self._track_points})
        marked_frames = sorted({p.frame_idx for p in self._track_points})
        self._ai_panel.update_points_summary(
            len(self._track_points), num_objs, len(marked_frames), len(cur_pts)
        )
        # Update golden keyframe markers on the timeline slider
        if self._source_info is not None and marked_frames:
            fps = self._source_info.video.fps if self._source_info.video.fps > 0 else 60.0
            marker_ms = [int(round((f / fps) * 1000.0)) for f in marked_frames]
            self._timeline_slider.set_marker_values(marker_ms)
        else:
            self._timeline_slider.set_marker_values([])

    def _request_ai_single_mask(self) -> None:
        img = self._live_src_frame or self._canvas.current_image
        if img is None or img.isNull():
            return
        cur_f = self._current_frame_idx()
        cur_pts = [p for p in self._track_points if p.frame_idx == cur_f]
        if not cur_pts:
            self._live_sam_mask = None
            self._live_sam_frame_idx = -1
            self._canvas.set_ai_mask_grayscale(None)
            if self._live_src_frame is not None:
                self._canvas.set_image(self._live_src_frame)
            return
        self._ai_panel.set_status_message(tr("ai_predicting"))
        self._ai_controller.predict_frame(
            img, cur_pts, cur_f, self._ai_panel.selected_model_size()
        )

    def _on_ai_status(self, msg: str) -> None:
        self._ai_panel.set_status_message(msg)
        self._log_drawer.append_log(f"[AI] {msg}")

    def _on_ai_single_mask_ready(self, mask_qimg: QImage, frame_idx: int) -> None:
        if frame_idx == self._current_frame_idx() and self._ai_panel.is_mark_mode():
            self._live_sam_mask = mask_qimg
            self._live_sam_frame_idx = frame_idx
            self._try_render_live_sam_composite()
            self._ai_panel.set_status_message(tr("ai_mask_updated"))

    def _on_ai_single_mask_failed(self, err: str) -> None:
        self._ai_panel.set_status_message(f"{tr('ai_track_failed')}: {err}")
        self._log_drawer.append_log(f"[AI Preview Error] {err}")
        self._log_drawer.set_expanded(True)

    def _start_ai_tracking(self) -> None:
        if not self._env.ffmpeg_path:
            QMessageBox.warning(
                self, tr("msg_no_ffprobe_title"), self._env.error or tr("msg_no_ffprobe_body")
            )
            return
        if not self._source_info or not self._track_points:
            return
        ep = self._export_panel.get_params()
        out_dir = Path(ep.output_dir) if ep.output_dir else self._source_info.path.parent
        matte_path = out_dir / f"{self._source_info.path.stem}_sam2_matte.mp4"

        self._ai_tracking_active = True
        self._preview_engine.cancel()
        self._ai_panel.set_running(True)
        self._ai_panel.set_status_message(
            tr("ai_loading_model", name=self._ai_panel.selected_model_size().name)
        )
        self._update_ready_state()
        self._log_drawer.append_log(
            f"=== 開始 SAM 2.1 AI 全片追蹤 → {matte_path.name} ==="
        )
        self._ai_controller.start_tracking(
            ffmpeg_path=self._env.ffmpeg_path,
            source_info=self._source_info,
            points=list(self._track_points),
            output_matte_path=matte_path,
            model_size=self._ai_panel.selected_model_size(),
            hw_backend=self._env.hw_backend,
            hdr_tonemap=self._param_panel.get_params().hdr_tonemap,
            has_zscale=self._env.has_zscale,
            frame_stride=2 if self._ai_panel.is_fast_stride() else 1,
        )

    def _on_ai_track_progress(self, done: int, total: int, fps: float, msg: str) -> None:
        self._ai_panel.update_progress(done, total, fps, msg)

    def _on_ai_track_finished(self, matte_path_str: str) -> None:
        self._ai_tracking_active = False
        self._ai_panel.set_running(False)
        self._ai_panel.set_mark_mode(False)
        self._ai_panel.set_status_message(tr("ai_track_done", name=Path(matte_path_str).name))
        self._log_drawer.append_log(f"=== AI Matte Ready: {matte_path_str} ===")
        # Automatically load generated matte and switch to Composite preview
        self._preview_mode = PreviewMode.COMPOSITE
        buttons = self._mode_group.buttons()
        if buttons:
            buttons[0].setChecked(True)
        self._load_mask_file(matte_path_str)

    def _on_ai_track_cancelled(self) -> None:
        self._ai_tracking_active = False
        self._ai_panel.set_running(False)
        self._ai_panel.set_status_message(tr("ai_track_cancelled"))
        self._update_ready_state()

    def _on_ai_track_failed(self, err: str) -> None:
        self._ai_tracking_active = False
        self._ai_panel.set_running(False)
        self._ai_panel.set_status_message(tr("ai_track_failed"))
        self._log_drawer.append_log(f"[AI Track Error] {err}")
        self._log_drawer.set_expanded(True)
        self._update_ready_state()
        QMessageBox.critical(self, tr("msg_ai_err"), err)

    def _start_render(self) -> None:
        if not self._env.ffmpeg_path or not self._source_info or not self._mask_info:
            return

        vp = self._param_panel.get_params()
        ep = self._export_panel.get_params()
        targets = resolve_output_specs(self._source_info, ep)

        # Prevent in-place overwrite of source or matte input files
        input_resolved = {
            self._source_info.path.resolve(),
            self._mask_info.path.resolve(),
        }
        for _, out_path in targets:
            if out_path.resolve() in input_resolved:
                QMessageBox.warning(
                    self, tr("msg_same_path_title"), tr("msg_same_path_body")
                )
                return

        # Ensure output directory exists
        for _, out_path in targets:
            out_path.parent.mkdir(parents=True, exist_ok=True)

        existing = [p for _, p in targets if p.exists()]
        if existing:
            names = "\n".join(p.name for p in existing)
            reply = QMessageBox.question(
                self,
                tr("msg_overwrite_title"),
                tr("msg_overwrite_body", names=names),
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            )
            if reply != QMessageBox.StandardButton.Yes:
                return

        cmd, out_paths = build_render_command(
            self._env.ffmpeg_path,
            self._source_info,
            self._mask_info,
            vp,
            ep,
            hw_backend=self._env.hw_backend,
            hevc_bframes_ok=self._env.hevc_bframes_ok,
            has_zscale=self._env.has_zscale,
        )
        self._last_output_paths = out_paths
        self._log_drawer.clear_log()
        self._log_drawer.set_command_preview(_format_cli(cmd))
        self._log_drawer.append_log("=== Start Render ===")
        self._save_current_settings()

        total_duration = min(
            d for d in (self._source_info.duration, self._mask_info.duration) if d > 0
        ) if (self._source_info.duration > 0 or self._mask_info.duration > 0) else 0.0
        total_frames = min(
            f for f in (self._source_info.video.frame_count, self._mask_info.video.frame_count) if f > 0
        ) if (self._source_info.video.frame_count > 0 or self._mask_info.video.frame_count > 0) else 0

        self._render_runner.start_render(cmd, out_paths, total_frames, total_duration)

    def _on_render_started(self) -> None:
        self._export_panel.set_running(True)
        self._update_ready_state()

    def _on_render_progress(self, prog: RenderProgress) -> None:
        self._export_panel.update_progress(prog)

    def _on_render_log(self, line: str) -> None:
        self._log_drawer.append_log(line)

    def _on_render_finished_ok(self, out_paths: List[Path], elapsed_sec: float) -> None:
        self._export_panel.set_running(False)
        self._update_ready_state()
        names = " / ".join(p.name for p in out_paths)
        self._export_panel.set_finished_status(
            tr("status_done", dur=format_duration(elapsed_sec), names=names),
            enable_open_dir=True,
        )
        self._log_drawer.append_log(f"=== Render complete in {elapsed_sec:.2f}s ===")

    def _on_render_cancelled(self) -> None:
        self._export_panel.set_running(False)
        self._update_ready_state()
        self._export_panel.set_finished_status(tr("status_cancelled"))

    def _on_render_error(self, message: str) -> None:
        self._export_panel.set_running(False)
        self._update_ready_state()
        self._export_panel.set_finished_status(tr("status_failed"))
        self._log_drawer.set_expanded(True)
        QMessageBox.critical(self, tr("msg_render_err"), message)

    def _open_output_dir(self) -> None:
        if not self._last_output_paths:
            return
        first = self._last_output_paths[0]
        if sys.platform == "win32":
            if first.exists():
                subprocess.Popen(["explorer", "/select,", str(first)])
            elif first.parent.exists():
                os.startfile(str(first.parent))
        elif sys.platform == "darwin":
            if first.exists():
                subprocess.Popen(["open", "-R", str(first)])
            elif first.parent.exists():
                subprocess.Popen(["open", str(first.parent)])
        else:
            target = first.parent if first.parent.exists() else first
            subprocess.Popen(["xdg-open", str(target)])
