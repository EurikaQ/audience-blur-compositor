import time
from typing import List, Optional

from PySide6.QtCore import QObject, QProcess, Signal
from PySide6.QtGui import QImage


class PreviewEngine(QObject):
    """Runs single-frame FFmpeg preview asynchronously and decodes BMP from stdout pipe."""

    preview_ready = Signal(QImage, float)  # image, elapsed_ms
    preview_failed = Signal(str)
    preview_started = Signal()

    def __init__(self, parent: Optional[QObject] = None) -> None:
        super().__init__(parent)
        self._process: Optional[QProcess] = None
        self._stdout_buf = bytearray()
        self._stderr_buf = bytearray()
        self._started_at: float = 0.0
        self._pending_cmd: Optional[List[str]] = None

    def request_preview(self, cmd: List[str]) -> None:
        """Start a new preview render; if one is running, cancel it and run the latest."""
        if self._process is not None and self._process.state() != QProcess.ProcessState.NotRunning:
            self._pending_cmd = cmd
            self._process.kill()
            return
        self._launch(cmd)

    def cancel(self) -> None:
        self._pending_cmd = None
        if self._process is not None and self._process.state() != QProcess.ProcessState.NotRunning:
            self._process.kill()

    def _launch(self, cmd: List[str]) -> None:
        self._pending_cmd = None
        self._stdout_buf.clear()
        self._stderr_buf.clear()
        self._started_at = time.perf_counter()

        proc = QProcess(self)
        proc.setProcessChannelMode(QProcess.ProcessChannelMode.SeparateChannels)
        proc.readyReadStandardOutput.connect(self._on_stdout)
        proc.readyReadStandardError.connect(self._on_stderr)
        proc.finished.connect(self._on_finished)
        proc.errorOccurred.connect(self._on_error)

        self._process = proc
        self.preview_started.emit()
        proc.start(cmd[0], cmd[1:])

    def _on_stdout(self) -> None:
        if self._process is not None and self.sender() is self._process:
            self._stdout_buf.extend(bytes(self._process.readAllStandardOutput()))

    def _on_stderr(self) -> None:
        if self._process is not None and self.sender() is self._process:
            self._stderr_buf.extend(bytes(self._process.readAllStandardError()))

    def _on_error(self, err: QProcess.ProcessError) -> None:
        # Only handle FailedToStart here; other errors (e.g. Crashed after kill()) fire _on_finished
        if self._process is None or self.sender() is not self._process:
            return
        if err != QProcess.ProcessError.FailedToStart:
            return
        if self._pending_cmd is not None:
            nxt = self._pending_cmd
            self._launch(nxt)
            return
        self.preview_failed.emit(f"無法啟動 FFmpeg 預覽：{self._process.errorString()}")

    def _on_finished(self, exit_code: int, exit_status: QProcess.ExitStatus) -> None:
        proc = self.sender()
        if proc is not self._process:
            if isinstance(proc, QProcess):
                proc.deleteLater()
            return

        self._stdout_buf.extend(bytes(self._process.readAllStandardOutput()))
        self._stderr_buf.extend(bytes(self._process.readAllStandardError()))
        self._process.deleteLater()
        self._process = None

        # If a newer request superseded this one, immediately run it
        if self._pending_cmd is not None:
            nxt = self._pending_cmd
            self._launch(nxt)
            return

        if exit_status != QProcess.ExitStatus.NormalExit or exit_code != 0:
            err_text = self._stderr_buf.decode("utf-8", errors="replace").strip()
            if err_text:
                self.preview_failed.emit(err_text)
            return

        if not self._stdout_buf:
            self.preview_failed.emit("預覽未輸出影格（可能超過影片結尾時間點）。")
            return

        image = QImage()
        if not image.loadFromData(bytes(self._stdout_buf), "BMP"):
            self.preview_failed.emit("無法解碼預覽影像資料。")
            return

        elapsed_ms = (time.perf_counter() - self._started_at) * 1000.0
        self.preview_ready.emit(image, elapsed_ms)
