import time
from pathlib import Path
from typing import Dict, List, Optional

from PySide6.QtCore import QObject, QProcess, Signal

from app.models.render_job import RenderProgress


def parse_progress_block(
    block: Dict[str, str],
    total_frames: int,
    total_duration: float,
    elapsed_wall_sec: float,
) -> RenderProgress:
    frame = 0
    try:
        frame = int(block.get("frame", "0").strip())
    except ValueError:
        pass

    fps = 0.0
    try:
        fps = float(block.get("fps", "0").strip())
    except ValueError:
        pass

    speed = 0.0
    speed_raw = block.get("speed", "").strip().rstrip("x")
    try:
        if speed_raw and speed_raw != "N/A":
            speed = float(speed_raw)
    except ValueError:
        pass

    out_time_sec = 0.0
    out_us = block.get("out_time_us") or block.get("out_time_ms")
    if out_us and out_us.strip().lstrip("-").isdigit():
        # Both out_time_us and out_time_ms in FFmpeg -progress are microseconds
        out_time_sec = max(0.0, int(out_us.strip()) / 1_000_000.0)

    progress_ratio = 0.0
    if total_duration > 0 and out_time_sec > 0:
        progress_ratio = min(1.0, out_time_sec / total_duration)
    elif total_frames > 0 and frame > 0:
        progress_ratio = min(1.0, frame / total_frames)

    if block.get("progress") == "end":
        progress_ratio = 1.0

    eta_sec: Optional[float] = None
    if progress_ratio >= 1.0:
        eta_sec = 0.0
    elif speed > 0.01 and total_duration > 0 and out_time_sec >= 0:
        remaining_media = max(0.0, total_duration - out_time_sec)
        eta_sec = remaining_media / speed
    elif progress_ratio > 0.02 and elapsed_wall_sec > 0.5:
        eta_sec = elapsed_wall_sec * (1.0 - progress_ratio) / progress_ratio

    return RenderProgress(
        frame=frame,
        total_frames=total_frames,
        fps=fps,
        speed=speed,
        out_time_sec=out_time_sec,
        total_duration_sec=total_duration,
        progress_ratio=progress_ratio,
        eta_sec=eta_sec,
    )


class RenderRunner(QObject):
    """Executes full FFmpeg render via QProcess and parses -progress pipe:1."""

    started = Signal()
    progress_updated = Signal(RenderProgress)
    log_line = Signal(str)
    finished_ok = Signal(list, float)   # List[Path], elapsed_sec
    finished_cancelled = Signal()
    finished_error = Signal(str)

    def __init__(self, parent: Optional[QObject] = None) -> None:
        super().__init__(parent)
        self._process: Optional[QProcess] = None
        self._output_paths: List[Path] = []
        self._total_frames: int = 0
        self._total_duration: float = 0.0
        self._started_at: float = 0.0
        self._cancelled: bool = False
        self._stdout_partial: str = ""
        self._stderr_partial: str = ""
        self._stderr_tail: List[str] = []
        self._progress_kv: Dict[str, str] = {}

    @property
    def is_running(self) -> bool:
        return (
            self._process is not None
            and self._process.state() != QProcess.ProcessState.NotRunning
        )

    def start_render(
        self,
        cmd: List[str],
        output_paths: List[Path],
        total_frames: int,
        total_duration: float,
    ) -> None:
        if self.is_running:
            return

        self._output_paths = output_paths
        self._total_frames = total_frames
        self._total_duration = total_duration
        self._started_at = time.perf_counter()
        self._cancelled = False
        self._stdout_partial = ""
        self._stderr_partial = ""
        self._stderr_tail.clear()
        self._progress_kv.clear()

        proc = QProcess(self)
        proc.setProcessChannelMode(QProcess.ProcessChannelMode.SeparateChannels)
        proc.readyReadStandardOutput.connect(self._on_stdout)
        proc.readyReadStandardError.connect(self._on_stderr)
        proc.finished.connect(self._on_finished)
        proc.errorOccurred.connect(self._on_error)

        self._process = proc
        self.started.emit()
        proc.start(cmd[0], cmd[1:])

    def cancel(self) -> None:
        if not self.is_running or self._process is None:
            return
        self._cancelled = True
        self.log_line.emit("[使用者取消算圖，正在終止 FFmpeg...]")
        self._process.kill()

    def _on_stdout(self) -> None:
        if self._process is None or (self.sender() is not None and self.sender() is not self._process):
            return
        chunk = bytes(self._process.readAllStandardOutput()).decode("utf-8", errors="replace")
        text = self._stdout_partial + chunk
        lines = text.splitlines(keepends=True)
        self._stdout_partial = ""
        for line in lines:
            if not line.endswith(("\n", "\r")):
                self._stdout_partial = line
                continue
            stripped = line.strip()
            if "=" not in stripped:
                continue
            key, val = stripped.split("=", 1)
            self._progress_kv[key.strip()] = val.strip()
            if key.strip() == "progress":
                elapsed = time.perf_counter() - self._started_at
                prog = parse_progress_block(
                    self._progress_kv,
                    self._total_frames,
                    self._total_duration,
                    elapsed,
                )
                self.progress_updated.emit(prog)
                self._progress_kv.clear()

    def _on_stderr(self) -> None:
        if self._process is None or (self.sender() is not None and self.sender() is not self._process):
            return
        chunk = bytes(self._process.readAllStandardError()).decode("utf-8", errors="replace")
        text = self._stderr_partial + chunk
        lines = text.splitlines(keepends=True)
        self._stderr_partial = ""
        for line in lines:
            if not line.endswith(("\n", "\r")):
                self._stderr_partial = line
                continue
            cleaned = line.rstrip("\r\n")
            if cleaned:
                self._stderr_tail.append(cleaned)
                if len(self._stderr_tail) > 40:
                    self._stderr_tail.pop(0)
                self.log_line.emit(cleaned)

    def _on_error(self, err: QProcess.ProcessError) -> None:
        if self._process is None or self.sender() is not self._process:
            return
        if not self._cancelled and err == QProcess.ProcessError.FailedToStart:
            msg = f"無法啟動 FFmpeg：{self._process.errorString()}"
            self._process.deleteLater()
            self._process = None
            self.finished_error.emit(msg)

    def _on_finished(self, exit_code: int, exit_status: QProcess.ExitStatus) -> None:
        proc = self.sender()
        if proc is not self._process:
            if isinstance(proc, QProcess):
                proc.deleteLater()
            return
        self._on_stdout()
        self._on_stderr()
        self._process.deleteLater()
        self._process = None
        elapsed = time.perf_counter() - self._started_at

        if self._cancelled:
            # Clean up incomplete output files on cancel
            for out_p in self._output_paths:
                try:
                    if out_p.exists():
                        out_p.unlink()
                except Exception:
                    pass
            self.finished_cancelled.emit()
            return

        if exit_status == QProcess.ExitStatus.NormalExit and exit_code == 0:
            self.finished_ok.emit(self._output_paths, elapsed)
            return

        tail = "\n".join(self._stderr_tail[-10:])
        self.finished_error.emit(
            f"FFmpeg 算圖失敗（exit code {exit_code}）：\n{tail}" if tail else f"FFmpeg 算圖失敗（exit code {exit_code}）"
        )
