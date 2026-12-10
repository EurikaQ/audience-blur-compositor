import os
import sys
import traceback
from pathlib import Path

# Prevent crashes in libraries (tqdm / huggingface_hub) when launched via pythonw.exe (no console)
if sys.stdout is None:
    sys.stdout = open(os.devnull, "w", encoding="utf-8")
if sys.stderr is None:
    sys.stderr = open(os.devnull, "w", encoding="utf-8")
os.environ.setdefault("HF_HUB_DISABLE_SYMLINKS_WARNING", "1")


def _report_fatal_error(exc: BaseException) -> None:
    tb = traceback.format_exc()
    log_path = Path(__file__).resolve().parent / "crash.log"
    try:
        log_path.write_text(tb, encoding="utf-8")
    except Exception:
        pass
    msg = (
        f"Audience Blur Compositor failed to start:\n\n{exc}\n\n"
        f"Full traceback saved to:\n{log_path}\n\n"
        "If this is your first run, please run install.bat (Windows) or ./install_mac.sh (macOS)."
    )
    if sys.platform == "win32":
        try:
            import ctypes
            ctypes.windll.user32.MessageBoxW(0, msg, "Audience Blur Compositor - Startup Error", 0x10)
            return
        except Exception:
            pass
    sys.stderr.write(msg + "\n")


def main() -> int:
    try:
        from PySide6.QtWidgets import QApplication
        from app.ui.main_window import MainWindow

        app = QApplication(sys.argv)
        app.setApplicationName("Audience Blur Compositor")

        qss_path = Path(__file__).resolve().parent / "app" / "ui" / "styles" / "dark_theme.qss"
        if qss_path.is_file():
            app.setStyleSheet(qss_path.read_text(encoding="utf-8"))

        window = MainWindow()
        if window._settings.window_maximized:
            window.showMaximized()
        else:
            window.show()
        return app.exec()
    except Exception as exc:
        _report_fatal_error(exc)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
