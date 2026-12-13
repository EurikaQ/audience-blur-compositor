from PySide6.QtCore import Signal
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QFrame,
    QHBoxLayout,
    QLabel,
    QProgressBar,
    QPushButton,
    QVBoxLayout,
)

from app.config.i18n import tr
from app.models.media_info import format_duration
from app.models.tracking import Sam2ModelSize
from app.ui.widgets.clickable_slider import install_no_wheel


class AiTrackPanel(QFrame):
    """Built-in SAM 2.1 click-to-track & matte generation panel."""

    mark_mode_toggled = Signal(bool)
    active_object_changed = Signal(int)
    undo_point_requested = Signal()
    clear_frame_points_requested = Signal()
    clear_points_requested = Signal()
    prev_marked_frame_requested = Signal()
    next_marked_frame_requested = Signal()
    start_tracking_requested = Signal()
    cancel_tracking_requested = Signal()

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self.setObjectName("SectionCard")

        self._num_objects = 1
        self._has_source = False
        self._has_points = False
        self._has_cur_frame_points = False
        self._ai_available = False
        self._running = False

        layout = QVBoxLayout(self)
        layout.setContentsMargins(12, 10, 12, 10)
        layout.setSpacing(8)

        header = QHBoxLayout()
        self._title_lbl = QLabel()
        self._title_lbl.setObjectName("SectionTitle")
        self._ai_status_lbl = QLabel("")
        self._ai_status_lbl.setObjectName("MutedText")
        header.addWidget(self._title_lbl)
        header.addStretch()
        header.addWidget(self._ai_status_lbl)
        layout.addLayout(header)

        # Toggle mark mode button
        self._mark_btn = QPushButton()
        self._mark_btn.setCheckable(True)
        self._mark_btn.setEnabled(False)
        self._mark_btn.setStyleSheet(
            "QPushButton:checked { background-color: #0369a1; border-color: #38bdf8; color: #ffffff; font-weight: 600; }"
        )
        self._mark_btn.toggled.connect(self.mark_mode_toggled.emit)
        layout.addWidget(self._mark_btn)

        # Object selector + Undo / Clear
        obj_row = QHBoxLayout()
        obj_row.setSpacing(6)
        self._obj_lbl = QLabel()
        self._obj_lbl.setFixedWidth(68)
        self._obj_combo = QComboBox()
        self._obj_combo.addItem("", 1)
        self._obj_combo.currentIndexChanged.connect(
            lambda _i: self.active_object_changed.emit(self.active_object_id())
        )

        self._add_obj_btn = QPushButton()
        self._add_obj_btn.setFixedWidth(64)
        self._add_obj_btn.clicked.connect(self._add_object)

        self._undo_btn = QPushButton()
        self._undo_btn.setFixedWidth(62)
        self._undo_btn.clicked.connect(self.undo_point_requested.emit)

        self._clear_btn = QPushButton()
        self._clear_btn.setFixedWidth(74)
        self._clear_btn.clicked.connect(self.clear_points_requested.emit)

        obj_row.addWidget(self._obj_lbl)
        obj_row.addWidget(self._obj_combo, 1)
        obj_row.addWidget(self._add_obj_btn)
        obj_row.addWidget(self._undo_btn)
        obj_row.addWidget(self._clear_btn)
        layout.addLayout(obj_row)

        # Multi-frame navigation & clear-current-frame row
        nav_row = QHBoxLayout()
        nav_row.setSpacing(6)
        self._prev_mark_btn = QPushButton()
        self._prev_mark_btn.setFixedHeight(26)
        self._prev_mark_btn.setEnabled(False)
        self._prev_mark_btn.clicked.connect(self.prev_marked_frame_requested.emit)

        self._next_mark_btn = QPushButton()
        self._next_mark_btn.setFixedHeight(26)
        self._next_mark_btn.setEnabled(False)
        self._next_mark_btn.clicked.connect(self.next_marked_frame_requested.emit)

        self._clear_frame_btn = QPushButton()
        self._clear_frame_btn.setFixedHeight(26)
        self._clear_frame_btn.setEnabled(False)
        self._clear_frame_btn.clicked.connect(self.clear_frame_points_requested.emit)

        nav_row.addWidget(self._prev_mark_btn, 1)
        nav_row.addWidget(self._next_mark_btn, 1)
        nav_row.addWidget(self._clear_frame_btn, 1)
        layout.addLayout(nav_row)

        # Model size selector
        model_row = QHBoxLayout()
        self._model_lbl = QLabel()
        self._model_lbl.setFixedWidth(68)
        self._model_combo = QComboBox()
        for size in (
            Sam2ModelSize.SMALL,
            Sam2ModelSize.TINY,
            Sam2ModelSize.BASE_PLUS,
            Sam2ModelSize.LARGE,
        ):
            self._model_combo.addItem("", size)
        model_row.addWidget(self._model_lbl)
        model_row.addWidget(self._model_combo, 1)
        layout.addLayout(model_row)

        self._fast_stride_chk = QCheckBox()
        self._fast_stride_chk.setChecked(False)
        layout.addWidget(self._fast_stride_chk)

        self._last_pts_counts = (0, 0, 0, 0)
        install_no_wheel(self._obj_combo, self._model_combo)
        self._points_summary_lbl = QLabel()
        self._points_summary_lbl.setObjectName("MutedText")
        self._points_summary_lbl.setWordWrap(True)
        layout.addWidget(self._points_summary_lbl)

        # Progress bar
        self._progress_bar = QProgressBar()
        self._progress_bar.setRange(0, 1000)
        self._progress_bar.setValue(0)
        self._progress_bar.hide()
        layout.addWidget(self._progress_bar)

        self._track_msg_lbl = QLabel("")
        self._track_msg_lbl.setObjectName("MutedText")
        self._track_msg_lbl.setWordWrap(True)
        self._track_msg_lbl.hide()
        layout.addWidget(self._track_msg_lbl)

        # Action buttons
        btn_row = QHBoxLayout()
        btn_row.setSpacing(8)
        self._track_btn = QPushButton()
        self._track_btn.setObjectName("PrimaryButton")
        self._track_btn.setEnabled(False)
        self._track_btn.clicked.connect(self.start_tracking_requested.emit)

        self._cancel_btn = QPushButton()
        self._cancel_btn.setObjectName("DangerButton")
        self._cancel_btn.setEnabled(False)
        self._cancel_btn.clicked.connect(self.cancel_tracking_requested.emit)

        btn_row.addWidget(self._track_btn, 2)
        btn_row.addWidget(self._cancel_btn, 1)
        layout.addLayout(btn_row)

        self.retranslate_ui()

    def retranslate_ui(self) -> None:
        self._title_lbl.setText(tr("sec15_title"))
        self._mark_btn.setText(tr("btn_mark_mode"))
        self._obj_lbl.setText(tr("lbl_track_obj"))
        for i in range(self._obj_combo.count()):
            oid = int(self._obj_combo.itemData(i) or (i + 1))
            self._obj_combo.setItemText(i, tr("obj_member", n=oid))
        self._add_obj_btn.setText(tr("btn_add_member"))
        self._add_obj_btn.setToolTip(tr("tip_add_member"))
        self._obj_combo.setToolTip(tr("tip_add_member"))
        self._undo_btn.setText(tr("btn_undo"))
        self._clear_btn.setText(tr("btn_clear_pts"))
        self._clear_frame_btn.setText(tr("btn_clear_frame_pts"))
        self._prev_mark_btn.setText(tr("btn_prev_mark"))
        self._next_mark_btn.setText(tr("btn_next_mark"))
        self._model_lbl.setText(tr("lbl_ai_model"))
        model_keys = ["model_small", "model_tiny", "model_base_plus", "model_large"]
        for i, key in enumerate(model_keys):
            if i < self._model_combo.count():
                self._model_combo.setItemText(i, tr(key))
        self._fast_stride_chk.setText(tr("chk_ai_fast_stride"))
        self._fast_stride_chk.setToolTip(tr("tip_ai_fast_stride"))
        self._track_btn.setText(tr("btn_start_track"))
        self._cancel_btn.setText(tr("btn_cancel_track"))
        self.update_points_summary(*self._last_pts_counts)

    def _add_object(self) -> None:
        self._num_objects += 1
        self._obj_combo.addItem(tr("obj_member", n=self._num_objects), self._num_objects)
        self._obj_combo.setCurrentIndex(self._obj_combo.count() - 1)

    def active_object_id(self) -> int:
        return int(self._obj_combo.currentData() or 1)

    def selected_model_size(self) -> Sam2ModelSize:
        return Sam2ModelSize(self._model_combo.currentData())

    def set_model_size(self, model_val: str) -> None:
        try:
            idx = self._model_combo.findData(Sam2ModelSize(model_val))
            if idx >= 0:
                self._model_combo.setCurrentIndex(idx)
        except ValueError:
            pass

    def is_fast_stride(self) -> bool:
        return self._fast_stride_chk.isChecked()

    def set_fast_stride(self, enabled: bool) -> None:
        self._fast_stride_chk.setChecked(bool(enabled))

    def reset_objects(self) -> None:
        """Reset object selector dropdown back to Subject 1."""
        self._num_objects = 1
        self._obj_combo.blockSignals(True)
        self._obj_combo.clear()
        self._obj_combo.addItem(tr("obj_member", n=1), 1)
        self._obj_combo.blockSignals(False)

    def is_mark_mode(self) -> bool:
        return self._mark_btn.isChecked()

    def set_mark_mode(self, checked: bool) -> None:
        self._mark_btn.setChecked(checked)

    def set_ai_availability(self, available: bool, status_text: str) -> None:
        self._ai_available = available
        self._ai_status_lbl.setText(status_text)
        self._refresh_buttons()

    def set_has_source(self, has_source: bool) -> None:
        self._has_source = has_source
        self._refresh_buttons()

    def reset_for_new_source(self) -> None:
        """Reset objects, mark mode, and status when a new source video is loaded."""
        self._mark_btn.blockSignals(True)
        self._mark_btn.setChecked(False)
        self._mark_btn.blockSignals(False)
        self._num_objects = 1
        self._obj_combo.blockSignals(True)
        self._obj_combo.clear()
        self._obj_combo.addItem(tr("obj_member", n=1), 1)
        self._obj_combo.blockSignals(False)
        self._progress_bar.setValue(0)
        self._progress_bar.hide()
        self._track_msg_lbl.setText("")
        self._track_msg_lbl.hide()
        self.update_points_summary(0, 0, 0, 0)

    def update_points_summary(
        self,
        num_points: int,
        num_objs: int,
        num_frames: int,
        cur_frame_points: int = 0,
    ) -> None:
        self._last_pts_counts = (num_points, num_objs, num_frames, cur_frame_points)
        self._has_points = num_points > 0
        self._has_cur_frame_points = cur_frame_points > 0
        if num_points == 0:
            self._points_summary_lbl.setText(tr("pts_empty"))
        else:
            summary = tr("pts_summary", objs=num_objs, pts=num_points, frames=num_frames)
            if num_objs >= 3:
                summary += "\n" + tr("pts_multi_hint")
            self._points_summary_lbl.setText(summary)
        self._refresh_buttons()

    def set_status_message(self, text: str) -> None:
        self._track_msg_lbl.setText(text)
        self._track_msg_lbl.setVisible(bool(text))

    def set_running(self, running: bool) -> None:
        self._running = running
        self._progress_bar.setVisible(running)
        if running:
            # Show indeterminate marquee animation while loading/downloading model weights
            self._progress_bar.setRange(0, 0)
            self._track_msg_lbl.setVisible(True)
        else:
            self._progress_bar.setRange(0, 1000)
            self._progress_bar.setValue(0)
        self._mark_btn.setEnabled(not running and self._has_source and self._ai_available)
        self._model_combo.setEnabled(not running)
        self._fast_stride_chk.setEnabled(not running)
        self._obj_combo.setEnabled(not running)
        self._add_obj_btn.setEnabled(not running)
        self._undo_btn.setEnabled(not running)
        self._clear_btn.setEnabled(not running)
        self._cancel_btn.setEnabled(running)
        self._refresh_buttons()

    def update_progress(self, done: int, total: int, fps: float, msg: str) -> None:
        if done > 0:
            if self._progress_bar.maximum() == 0:
                self._progress_bar.setRange(0, 1000)
            ratio = min(1.0, done / max(1, total))
            self._progress_bar.setValue(int(round(ratio * 1000)))
        if fps > 0.1 and done < total:
            eta = (total - done) / fps
            self._track_msg_lbl.setText(
                f"{msg} · {fps:.1f} fps · {tr('prog_eta', eta=format_duration(eta))}"
            )
        else:
            self._track_msg_lbl.setText(msg)

    def _refresh_buttons(self) -> None:
        can_mark = self._ai_available and self._has_source and not self._running
        self._mark_btn.setEnabled(can_mark)
        self._track_btn.setEnabled(can_mark and self._has_points)
        self._prev_mark_btn.setEnabled(not self._running and self._has_points)
        self._next_mark_btn.setEnabled(not self._running and self._has_points)
        self._clear_frame_btn.setEnabled(not self._running and self._has_cur_frame_points)
