from pathlib import Path
from typing import Optional

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QDragEnterEvent, QDragLeaveEvent, QDropEvent, QMouseEvent
from PySide6.QtWidgets import QFileDialog, QFrame, QHBoxLayout, QLabel, QPushButton, QVBoxLayout

from app.config.i18n import tr
from app.models.media_info import MediaInfo

VIDEO_EXTENSIONS = {".mp4", ".mov", ".mkv", ".avi", ".m4v", ".webm", ".ts", ".mxf"}


class FileDropCard(QFrame):
    """Drag-and-drop / click-to-browse video input card (reads in-place, never copies)."""

    file_selected = Signal(str)

    def __init__(self, role_title: str, hint_text: str, parent=None) -> None:
        super().__init__(parent)
        self.setObjectName("DropCard")
        self.setAcceptDrops(True)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setProperty("loaded", "false")
        self.setProperty("dragHover", "false")

        self._role_title = role_title
        self._hint_text = hint_text
        self._current_path: Optional[Path] = None

        layout = QVBoxLayout(self)
        layout.setContentsMargins(10, 8, 10, 8)
        layout.setSpacing(4)

        top_row = QHBoxLayout()
        top_row.setContentsMargins(0, 0, 0, 0)
        self._title_lbl = QLabel(role_title)
        self._title_lbl.setObjectName("SectionTitle")
        self._browse_btn = QPushButton(tr("drop_browse"))
        self._browse_btn.setFixedHeight(26)
        self._browse_btn.clicked.connect(self._open_dialog)
        top_row.addWidget(self._title_lbl)
        top_row.addStretch()
        top_row.addWidget(self._browse_btn)
        layout.addLayout(top_row)

        self._name_lbl = QLabel(hint_text)
        self._name_lbl.setObjectName("MutedText")
        self._name_lbl.setWordWrap(True)
        layout.addWidget(self._name_lbl)

        self._meta_lbl = QLabel("")
        self._meta_lbl.setStyleSheet("color: #93c5fd; font-size: 11px; background: transparent;")
        self._meta_lbl.setWordWrap(True)
        self._meta_lbl.hide()
        layout.addWidget(self._meta_lbl)

    def set_texts(self, role_title: str, hint_text: str) -> None:
        self._role_title = role_title
        self._hint_text = hint_text
        self._title_lbl.setText(role_title)
        self._browse_btn.setText(tr("drop_browse"))
        if self._current_path is None:
            self._name_lbl.setText(hint_text)

    def set_media_info(self, info: Optional[MediaInfo]) -> None:
        if info is None:
            self._current_path = None
            self._name_lbl.setText(self._hint_text)
            self._name_lbl.setStyleSheet("color: #9a9aa8; font-size: 12px; background: transparent;")
            self._meta_lbl.hide()
            self._set_prop("loaded", "false")
            return

        self._current_path = info.path
        self._name_lbl.setText(info.path.name)
        self._name_lbl.setToolTip(str(info.path))
        self._name_lbl.setStyleSheet("color: #f3f4f6; font-size: 12px; font-weight: 600; background: transparent;")
        self._meta_lbl.setText(info.summary_text)
        self._meta_lbl.show()
        self._set_prop("loaded", "true")

    def _set_prop(self, key: str, value: str) -> None:
        self.setProperty(key, value)
        self.style().unpolish(self)
        self.style().polish(self)

    def _open_dialog(self) -> None:
        if not self.isEnabled():
            return
        start_dir = str(self._current_path.parent) if self._current_path else ""
        file_path, _ = QFileDialog.getOpenFileName(
            self,
            tr("dlg_pick_video_title", role=self._role_title),
            start_dir,
            tr("dlg_pick_video_filter"),
        )
        if file_path:
            self.file_selected.emit(file_path)

    def mouseReleaseEvent(self, event: QMouseEvent) -> None:
        if self.isEnabled() and event.button() == Qt.MouseButton.LeftButton:
            self._open_dialog()
        super().mouseReleaseEvent(event)

    def dragEnterEvent(self, event: QDragEnterEvent) -> None:
        if not self.isEnabled():
            event.ignore()
            return
        if event.mimeData().hasUrls():
            for url in event.mimeData().urls():
                if url.isLocalFile() and Path(url.toLocalFile()).suffix.lower() in VIDEO_EXTENSIONS:
                    self._set_prop("dragHover", "true")
                    event.acceptProposedAction()
                    return
        event.ignore()

    def dragLeaveEvent(self, event: QDragLeaveEvent) -> None:
        self._set_prop("dragHover", "false")
        super().dragLeaveEvent(event)

    def dropEvent(self, event: QDropEvent) -> None:
        self._set_prop("dragHover", "false")
        if not self.isEnabled():
            event.ignore()
            return
        if event.mimeData().hasUrls():
            for url in event.mimeData().urls():
                if url.isLocalFile():
                    path = Path(url.toLocalFile())
                    if path.suffix.lower() in VIDEO_EXTENSIONS:
                        self.file_selected.emit(str(path))
                        event.acceptProposedAction()
                        return
        event.ignore()
