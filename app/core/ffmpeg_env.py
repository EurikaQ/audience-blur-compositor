import shutil
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Optional


@dataclass(frozen=True)
class FFmpegEnvironment:
    ffmpeg_path: Optional[str]
    ffprobe_path: Optional[str]
    version_line: str = ""
    has_h264_nvenc: bool = False
    has_hevc_nvenc: bool = False
    has_h264_videotoolbox: bool = False
    has_hevc_videotoolbox: bool = False
    has_maskedmerge: bool = False
    has_zscale: bool = True
    nvenc_runtime_ok: bool = False
    hevc_nvenc_runtime_ok: bool = False
    hevc_bframes_ok: bool = True
    videotoolbox_runtime_ok: bool = False
    nvenc_error: str = ""
    error: str = ""

    @property
    def is_ready(self) -> bool:
        return bool(self.ffmpeg_path and self.ffprobe_path and self.has_maskedmerge)

    @property
    def has_nvenc(self) -> bool:
        return (self.has_h264_nvenc or self.has_hevc_nvenc) and self.nvenc_runtime_ok

    @property
    def has_videotoolbox(self) -> bool:
        return (
            self.has_h264_videotoolbox or self.has_hevc_videotoolbox
        ) and self.videotoolbox_runtime_ok

    @property
    def hw_backend(self) -> str:
        """Returns 'nvenc', 'videotoolbox', or 'cpu'."""
        if self.has_nvenc:
            return "nvenc"
        if self.has_videotoolbox:
            return "videotoolbox"
        return "cpu"


def _run_hidden(cmd: list[str], timeout: float = 8.0) -> subprocess.CompletedProcess:
    startupinfo = None
    creationflags = 0
    if hasattr(subprocess, "STARTUPINFO"):
        startupinfo = subprocess.STARTUPINFO()
        startupinfo.dwFlags |= subprocess.STARTF_USESHOWWINDOW
        creationflags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    return subprocess.run(
        cmd,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=timeout,
        startupinfo=startupinfo,
        creationflags=creationflags,
    )


PROJECT_ROOT = Path(__file__).resolve().parents[2]


def _exe_name(name: str) -> str:
    return f"{name}.exe" if sys.platform == "win32" else name


def _resolve_binary(custom_path: str, name: str, sibling_of: Optional[str] = None) -> Optional[str]:
    bin_name = _exe_name(name)
    if custom_path:
        p = Path(custom_path)
        if p.is_file():
            return str(p)
    if sibling_of:
        sib = Path(sibling_of).with_name(bin_name)
        if sib.is_file():
            return str(sib)
    # Prefer project-bundled binaries (./bin/ffmpeg or ./ffmpeg) over system PATH
    candidates = [
        PROJECT_ROOT / "bin" / bin_name,
        PROJECT_ROOT / bin_name,
    ]
    if sys.platform == "win32":
        candidates.append(Path.home() / "AppData" / "Local" / "Microsoft" / "WinGet" / "Links" / bin_name)
    elif sys.platform == "darwin":
        candidates.extend([
            Path("/opt/homebrew/bin") / name,
            Path("/usr/local/bin") / name,
        ])
    for local_candidate in candidates:
        if local_candidate.is_file():
            return str(local_candidate)
    found = shutil.which(name)
    return found


def detect_ffmpeg_environment(
    custom_ffmpeg: str = "",
    custom_ffprobe: str = "",
) -> FFmpegEnvironment:
    ffmpeg_path = _resolve_binary(custom_ffmpeg, "ffmpeg")
    ffprobe_path = _resolve_binary(custom_ffprobe, "ffprobe", sibling_of=ffmpeg_path)

    if not ffmpeg_path:
        return FFmpegEnvironment(
            ffmpeg_path=None,
            ffprobe_path=ffprobe_path,
            error="找不到 ffmpeg，請確認已加入系統 PATH 或在設定中手動指定路徑。",
        )
    if not ffprobe_path:
        return FFmpegEnvironment(
            ffmpeg_path=ffmpeg_path,
            ffprobe_path=None,
            error="找不到 ffprobe，請確認已加入系統 PATH 或在設定中手動指定路徑。",
        )

    try:
        ver_res = _run_hidden([ffmpeg_path, "-version"])
        version_line = (
            ver_res.stdout.splitlines()[0].strip() if ver_res.stdout else ""
        )

        enc_res = _run_hidden([ffmpeg_path, "-hide_banner", "-encoders"])
        enc_text = enc_res.stdout or ""
        has_h264_nvenc = "h264_nvenc" in enc_text
        has_hevc_nvenc = "hevc_nvenc" in enc_text
        has_h264_vt = "h264_videotoolbox" in enc_text
        has_hevc_vt = "hevc_videotoolbox" in enc_text

        flt_res = _run_hidden([ffmpeg_path, "-hide_banner", "-filters"])
        flt_text = flt_res.stdout or ""
        has_maskedmerge = "maskedmerge" in flt_text
        has_zscale = "zscale" in flt_text

        def _probe_encoder(codec: str, extra_args: Optional[list[str]] = None) -> tuple[bool, str]:
            cmd = [
                ffmpeg_path,
                "-hide_banner",
                "-loglevel", "error",
                "-f", "lavfi",
                "-i", "color=c=black:s=256x256:r=30:d=0.1",
                "-frames:v", "3",
                "-c:v", codec,
            ]
            if extra_args:
                cmd.extend(extra_args)
            cmd.extend(["-f", "null", "-"])
            res = _run_hidden(cmd, timeout=10.0)
            if res.returncode == 0:
                return True, ""
            lines = [ln.strip() for ln in (res.stderr or "").splitlines() if ln.strip()]
            return False, "\n".join(lines[:3]) or f"{codec} 執行測試失敗"

        nvenc_runtime_ok = False
        hevc_nvenc_runtime_ok = False
        hevc_bframes_ok = True
        nvenc_error = ""
        if has_h264_nvenc:
            nvenc_runtime_ok, nvenc_error = _probe_encoder("h264_nvenc")
        if has_hevc_nvenc:
            # Probe HEVC NVENC with B-frames first (fails on Pascal GTX 10-series / GTX 1650)
            hevc_bf_ok, hevc_err = _probe_encoder("hevc_nvenc", ["-bf", "3"])
            if hevc_bf_ok:
                hevc_nvenc_runtime_ok = True
                hevc_bframes_ok = True
            else:
                hevc_no_bf_ok, hevc_err2 = _probe_encoder("hevc_nvenc", ["-bf", "0"])
                if hevc_no_bf_ok:
                    hevc_nvenc_runtime_ok = True
                    hevc_bframes_ok = False
                elif not nvenc_runtime_ok:
                    nvenc_error = nvenc_error or hevc_err2 or hevc_err
        if not nvenc_runtime_ok and hevc_nvenc_runtime_ok:
            nvenc_runtime_ok = True

        vt_runtime_ok = False
        if sys.platform == "darwin" and (has_h264_vt or has_hevc_vt):
            probe_codec = "h264_videotoolbox" if has_h264_vt else "hevc_videotoolbox"
            vt_runtime_ok, _ = _probe_encoder(probe_codec)

        return FFmpegEnvironment(
            ffmpeg_path=ffmpeg_path,
            ffprobe_path=ffprobe_path,
            version_line=version_line,
            has_h264_nvenc=has_h264_nvenc,
            has_hevc_nvenc=has_hevc_nvenc,
            has_h264_videotoolbox=has_h264_vt,
            has_hevc_videotoolbox=has_hevc_vt,
            has_maskedmerge=has_maskedmerge,
            has_zscale=has_zscale,
            nvenc_runtime_ok=nvenc_runtime_ok,
            hevc_nvenc_runtime_ok=hevc_nvenc_runtime_ok,
            hevc_bframes_ok=hevc_bframes_ok,
            videotoolbox_runtime_ok=vt_runtime_ok,
            nvenc_error=nvenc_error,
            error="" if has_maskedmerge else "FFmpeg 缺少 maskedmerge 濾鏡。",
        )
    except Exception as exc:
        return FFmpegEnvironment(
            ffmpeg_path=ffmpeg_path,
            ffprobe_path=ffprobe_path,
            error=f"偵測 FFmpeg 失敗：{exc}",
        )
