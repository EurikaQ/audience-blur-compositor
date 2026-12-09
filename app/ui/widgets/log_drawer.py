from PySide6.QtWidgets import (
    QApplication,
    QFrame,
    QHBoxLayout,
    QLabel,
    QPlainTextEdit,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from app.config.i18n import tr


class LogDrawer(QFrame):
    """Collapsible panel for inspecting the generated FFmpeg command and live stderr log."""

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self.setObjectName("SectionCard")

        layout = QVBoxLayout(self)
        layout.setContentsMargins(10, 8, 10, 8)
        layout.setSpacing(6)

        header = QHBoxLayout()
        self._toggle_btn = QPushButton("▸ 展開 FFmpeg 指令與日誌")
        self._toggle_btn.setFlat(True)
        self._toggle_btn.setStyleSheet(
            "QPushButton { border: none; background: transparent; text-align: left; "
            "font-weight: 600; color: #c4c4d0; padding: 2px; }"
            "QPushButton:hover { color: #ffffff; }"
        )
        self._toggle_btn.clicked.connect(self._toggle)

        self._copy_cmd_btn = QPushButton("複製指令")
        self._copy_cmd_btn.setFixedHeight(24)
        self._copy_cmd_btn.clicked.connect(self._copy_command)
        self._copy_cmd_btn.hide()

        self._clear_btn = QPushButton("清除日誌")
        self._clear_btn.setFixedHeight(24)
        self._clear_btn.clicked.connect(self.clear_log)
        self._clear_btn.hide()

        header.addWidget(self._toggle_btn, 1)
        header.addWidget(self._copy_cmd_btn)
        header.addWidget(self._clear_btn)
        layout.addLayout(header)

        self._body = QWidget()
        self._body.setStyleSheet("background: transparent;")
        body_layout = QVBoxLayout(self._body)
        body_layout.setContentsMargins(0, 2, 0, 0)
        body_layout.setSpacing(4)

        self._cmd_lbl = QLabel(tr("lbl_cmd_preview"))
        self._cmd_lbl.setObjectName("MutedText")
        self._cmd_edit = QPlainTextEdit()
        self._cmd_edit.setReadOnly(True)
        self._cmd_edit.setMaximumHeight(68)

        self._log_lbl = QLabel(tr("lbl_exec_log"))
        self._log_lbl.setObjectName("MutedText")
        self._log_edit = QPlainTextEdit()
        self._log_edit.setReadOnly(True)
        self._log_edit.setMinimumHeight(96)
        self._log_edit.setMaximumHeight(150)

        body_layout.addWidget(self._cmd_lbl)
        body_layout.addWidget(self._cmd_edit)
        body_layout.addWidget(self._log_lbl)
        body_layout.addWidget(self._log_edit)

        self._body.hide()
        layout.addWidget(self._body)
        self._expanded = False
        self.retranslate_ui()

    def retranslate_ui(self) -> None:
        self._toggle_btn.setText(tr("log_collapse") if self._expanded else tr("log_expand"))
        self._copy_cmd_btn.setText(tr("btn_copy_cmd"))
        self._clear_btn.setText(tr("btn_clear_log"))
        self._cmd_lbl.setText(tr("lbl_cmd_preview"))
        self._log_lbl.setText(tr("lbl_exec_log"))

    def _toggle(self) -> None:
        self.set_expanded(not self._expanded)

    def set_expanded(self, expanded: bool) -> None:
        self._expanded = expanded
        self._body.setVisible(expanded)
        self._copy_cmd_btn.setVisible(expanded)
        self._clear_btn.setVisible(expanded)
        self._toggle_btn.setText(tr("log_collapse") if expanded else tr("log_expand"))

    def set_command_preview(self, cmd_str: str) -> None:
        self._cmd_edit.setPlainText(cmd_str)

    def append_log(self, line: str) -> None:
        self._log_edit.appendPlainText(line)

    def clear_log(self) -> None:
        self._log_edit.clear()

    def _copy_command(self) -> None:
        text = self._cmd_edit.toPlainText().strip()
        if text:
            QApplication.clipboard().setText(text)
