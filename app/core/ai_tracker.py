import io
import os
import subprocess
import threading
import time
from collections import defaultdict
from pathlib import Path
from typing import Callable, Dict, List, Optional, Tuple

import numpy as np
from PIL import Image

from app.config.i18n import tr
from app.core.filter_builder import build_hdr_to_sdr_chain
from app.models.media_info import MediaInfo
from app.models.tracking import Sam2ModelSize, TrackPoint


def check_ai_environment() -> Tuple[bool, str]:
    """Check if PyTorch + CUDA/MPS + Transformers SAM 2.1 are available."""
    try:
        import torch
    except ImportError:
        return False, tr("ai_no_torch")

    try:
        from transformers import Sam2VideoModel, Sam2VideoProcessor  # noqa: F401
    except ImportError:
        return False, tr("ai_no_transformers")

    if torch.cuda.is_available():
        gpu_name = torch.cuda.get_device_name(0)
        return True, tr("ai_cuda_ready", gpu=gpu_name)
    if hasattr(torch.backends, "mps") and torch.backends.mps.is_available():
        return True, tr("ai_mps_ready")
    return True, tr("ai_cpu_mode")


def compute_work_size(src_w: int, src_h: int, max_edge: int = 1024) -> Tuple[int, int]:
    """Compute even-aligned working resolution preserving aspect ratio."""
    long_edge = max(src_w, src_h)
    if long_edge <= max_edge:
        return max(2, (src_w // 2) * 2), max(2, (src_h // 2) * 2)
    scale = max_edge / float(long_edge)
    w = max(2, int(round(src_w * scale / 2.0)) * 2)
    h = max(2, int(round(src_h * scale / 2.0)) * 2)
    return w, h


def _hidden_subprocess_kwargs() -> dict:
    kwargs: dict = {}
    if hasattr(subprocess, "STARTUPINFO"):
        si = subprocess.STARTUPINFO()
        si.dwFlags |= subprocess.STARTF_USESHOWWINDOW
        kwargs["startupinfo"] = si
        kwargs["creationflags"] = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    return kwargs


def _read_exact(stream, nbytes: int) -> Optional[bytes]:
    buf = bytearray()
    while len(buf) < nbytes:
        chunk = stream.read(nbytes - len(buf))
        if not chunk:
            return None
        buf.extend(chunk)
    return bytes(buf)


def _start_stderr_drain(stream, tail: List[str], limit: int = 30) -> threading.Thread:
    """Continuously drain subprocess stderr in a daemon thread to prevent OS pipe deadlocks."""
    def _reader() -> None:
        try:
            for raw_line in iter(stream.readline, b""):
                text = raw_line.decode("utf-8", errors="replace").strip()
                if text:
                    tail.append(text)
                    if len(tail) > limit:
                        tail.pop(0)
        except Exception:
            pass

    t = threading.Thread(target=_reader, daemon=True)
    t.start()
    return t


def _group_prompts_for_frame(
    points: List[TrackPoint],
    frame_w: int,
    frame_h: int,
) -> Tuple[List[int], List[List[List[float]]], List[List[List[int]]]]:
    """Convert TrackPoints for a single frame into Sam2VideoProcessor inputs.

    Returns (obj_ids, input_points, input_labels) where:
      - obj_ids: [obj1, obj2, ...]
      - input_points: [[[ [x1, y1], [x2, y2] ], [ [x3, y3] ]]]  (batch=1, num_objs, num_pts, 2)
      - input_labels: [[[ [1, 0], [1] ]]]                       (batch=1, num_objs, num_pts)
    """
    by_obj: Dict[int, List[TrackPoint]] = defaultdict(list)
    for p in points:
        by_obj[p.obj_id].append(p)

    obj_ids = sorted(by_obj.keys())
    per_obj_pts: List[List[List[float]]] = []
    per_obj_lbls: List[List[int]] = []

    for oid in obj_ids:
        pts_xy = [[p.x_norm * frame_w, p.y_norm * frame_h] for p in by_obj[oid]]
        lbls = [int(p.label) for p in by_obj[oid]]
        per_obj_pts.append(pts_xy)
        per_obj_lbls.append(lbls)

    # Batch dimension = 1
    return obj_ids, [per_obj_pts], [per_obj_lbls]


def _combine_masks_to_u8(video_res_masks, target_h: int, target_w: int) -> np.ndarray:
    """Merge multi-object mask logits tensor into a single HxW uint8 (0 or 255) matte."""
    import torch

    if isinstance(video_res_masks, (list, tuple)):
        tensor = video_res_masks[0]
    else:
        tensor = video_res_masks

    # tensor shape is typically (num_objs, 1, H, W) or (num_objs, H, W)
    if tensor.ndim == 4:
        merged = (tensor > 0.0).any(dim=(0, 1))
    elif tensor.ndim == 3:
        merged = (tensor > 0.0).any(dim=0)
    else:
        merged = tensor > 0.0

    mask_u8 = (merged.to(torch.uint8) * 255).detach().cpu().numpy()
    if mask_u8.shape != (target_h, target_w):
        pil_m = Image.fromarray(mask_u8, mode="L").resize((target_w, target_h), Image.Resampling.BILINEAR)
        mask_u8 = np.asarray(pil_m, dtype=np.uint8)
    return mask_u8


class Sam2TrackerEngine:
    """Manages cached SAM 2.1 model for instant click preview & O(1)-VRAM video tracking."""

    def __init__(self) -> None:
        self._loaded_model_id: Optional[str] = None
        self._model = None
        self._processor = None
        self._device: str = "cpu"
        self._dtype = None

    def _release_device_cache(self) -> None:
        """Return freed GPU blocks to the allocator after a tracking pass."""
        try:
            import torch

            if self._device == "cuda" and torch.cuda.is_available():
                torch.cuda.empty_cache()
            elif self._device == "mps" and hasattr(torch, "mps") and hasattr(torch.mps, "empty_cache"):
                torch.mps.empty_cache()
        except Exception:
            pass

    def ensure_loaded(
        self,
        model_size: Sam2ModelSize | str,
        status_cb: Optional[Callable[[str], None]] = None,
    ) -> None:
        if not isinstance(model_size, Sam2ModelSize):
            model_size = Sam2ModelSize(model_size)
        model_id = model_size.value
        if self._loaded_model_id == model_id and self._model is not None:
            return

        import torch
        from transformers import Sam2VideoModel, Sam2VideoProcessor

        # Release previous model VRAM if switching sizes
        if self._model is not None:
            del self._model
            self._model = None
            if torch.cuda.is_available():
                torch.cuda.empty_cache()

        if torch.cuda.is_available():
            self._device = "cuda"
            self._dtype = torch.bfloat16
        elif hasattr(torch.backends, "mps") and torch.backends.mps.is_available():
            self._device = "mps"
            self._dtype = torch.float32
        else:
            self._device = "cpu"
            self._dtype = torch.float32

        if status_cb:
            status_cb(tr("ai_loading_model", name=model_size.name))

        try:
            self._processor = Sam2VideoProcessor.from_pretrained(model_id)
            self._model = Sam2VideoModel.from_pretrained(model_id).to(
                self._device, dtype=self._dtype
            )
        except Exception:
            # Fallback: disable hf_xet (which can fail behind certain firewalls/antivirus) and retry via HTTPS
            os.environ["HF_HUB_DISABLE_XET"] = "1"
            self._processor = Sam2VideoProcessor.from_pretrained(model_id)
            self._model = Sam2VideoModel.from_pretrained(model_id).to(
                self._device, dtype=self._dtype
            )
        self._model.eval()
        self._loaded_model_id = model_id

        if status_cb:
            status_cb(tr("ai_loaded_device", dev=self._device.upper()))

    def predict_single_frame(
        self,
        pil_image: Image.Image,
        frame_points: List[TrackPoint],
        model_size: Sam2ModelSize,
        status_cb: Optional[Callable[[str], None]] = None,
    ) -> np.ndarray:
        """Run single-frame SAM 2.1 prediction for instant interactive clicking."""
        import torch

        self.ensure_loaded(model_size, status_cb=status_cb)
        rgb = pil_image.convert("RGB")
        w, h = rgb.size

        if not frame_points:
            return np.zeros((h, w), dtype=np.uint8)

        session = self._processor.init_video_session(
            inference_device=self._device,
            dtype=self._dtype,
        )
        inputs = self._processor(images=rgb, device=self._device, return_tensors="pt")
        obj_ids, in_pts, in_lbls = _group_prompts_for_frame(frame_points, w, h)

        self._processor.add_inputs_to_inference_session(
            inference_session=session,
            frame_idx=0,
            obj_ids=obj_ids,
            input_points=in_pts,
            input_labels=in_lbls,
            original_size=inputs.original_sizes[0],
        )

        with torch.inference_mode():
            out = self._model(
                inference_session=session,
                frame_idx=0,
                frame=inputs.pixel_values[0].to(self._device, dtype=self._dtype),
            )
            video_res_masks = self._processor.post_process_masks(
                [out.pred_masks],
                original_sizes=inputs.original_sizes,
                binarize=False,
            )[0]

        mask_u8 = _combine_masks_to_u8(video_res_masks, h, w)
        del video_res_masks, out, session
        return mask_u8

    def _prune_streaming_session(self, session, current_frame_idx: int) -> None:
        """Keep streaming VRAM strictly O(1) with zero accuracy loss.

        SAM 2.1 streaming inference only ever reads:
        - `processed_frames[current_frame_idx]` during the current step
        - `non_cond_frame_outputs` spatial memory from the last `num_maskmem - 1` frames
        - `non_cond_frame_outputs` object pointers from the last `max_object_pointers_in_encoder - 1` frames
        - `cond_frame_outputs` spatial memory + object pointers from user-marked keyframes
        Dropping consumed frames, unused `high_res_masks`/`pred_masks`, and out-of-window
        non-conditioning outputs prevents unbounded VRAM growth (~28 MB/frame with 7 objects).
        """
        if session.processed_frames is not None:
            session.processed_frames.pop(current_frame_idx, None)

        num_maskmem = int(getattr(self._model, "num_maskmem", 7) or 7)
        cfg = getattr(self._model, "config", None)
        max_obj_ptrs = int(getattr(cfg, "max_object_pointers_in_encoder", 16) or 16)

        spatial_cutoff = current_frame_idx - num_maskmem
        pointer_cutoff = current_frame_idx - max(num_maskmem, max_obj_ptrs)

        for obj_dict in session.output_dict_per_obj.values():
            cond = obj_dict.get("cond_frame_outputs")
            if cond and current_frame_idx in cond:
                cur_cond = cond[current_frame_idx]
                cur_cond.pop("high_res_masks", None)
                cur_cond.pop("pred_masks", None)
                # Clone slices out of batched multi-object memory tensors so one
                # conditioning frame cannot pin all objects' batched storage in VRAM.
                for key in ("maskmem_features", "maskmem_pos_enc"):
                    tensor = cur_cond.get(key)
                    if tensor is not None and hasattr(tensor, "clone"):
                        cur_cond[key] = tensor.contiguous().clone()

            non_cond = obj_dict.get("non_cond_frame_outputs")
            if not non_cond:
                continue

            cur_non_cond = non_cond.get(current_frame_idx)
            if cur_non_cond is not None:
                cur_non_cond.pop("high_res_masks", None)
                cur_non_cond.pop("pred_masks", None)

            stale_full = [idx for idx in non_cond if idx <= pointer_cutoff]
            for idx in stale_full:
                non_cond.pop(idx, None)

            for idx, entry in non_cond.items():
                if idx <= spatial_cutoff:
                    entry.pop("maskmem_features", None)
                    entry.pop("maskmem_pos_enc", None)

    def _run_step(
        self,
        session,
        pil_rgb: Image.Image,
        session_frame_idx: int,
        frame_points: Optional[List[TrackPoint]],
        work_w: int,
        work_h: int,
    ) -> np.ndarray:
        import torch

        inputs = self._processor(images=pil_rgb, device=self._device, return_tensors="pt")
        if frame_points:
            obj_ids, in_pts, in_lbls = _group_prompts_for_frame(frame_points, work_w, work_h)
            self._processor.add_inputs_to_inference_session(
                inference_session=session,
                frame_idx=session_frame_idx,
                obj_ids=obj_ids,
                input_points=in_pts,
                input_labels=in_lbls,
                original_size=inputs.original_sizes[0],
            )

        with torch.inference_mode():
            out = self._model(
                inference_session=session,
                frame_idx=session_frame_idx,
                frame=inputs.pixel_values[0].to(self._device, dtype=self._dtype),
            )
            video_res_masks = self._processor.post_process_masks(
                [out.pred_masks],
                original_sizes=inputs.original_sizes,
                binarize=False,
            )[0]

        mask_u8 = _combine_masks_to_u8(video_res_masks, work_h, work_w)
        del video_res_masks, out
        self._prune_streaming_session(session, session_frame_idx)
        return mask_u8

    def track_video_to_matte(
        self,
        ffmpeg_path: str,
        source_info: MediaInfo,
        points: List[TrackPoint],
        output_matte_path: Path,
        model_size: Sam2ModelSize,
        hw_backend: str = "nvenc",
        hdr_tonemap: bool = True,
        work_max_edge: int = 1024,
        progress_cb: Optional[Callable[[int, int, float, str], None]] = None,
        cancel_check: Optional[Callable[[], bool]] = None,
    ) -> Optional[Path]:
        """Stream-decode source, track all frames with SAM 2.1, pipe directly to matte MP4."""
        if not points:
            raise ValueError("請至少在畫面上點擊一個目標人物位置。")

        self.ensure_loaded(
            model_size,
            status_cb=(lambda msg: progress_cb(0, source_info.video.frame_count, 0.0, msg))
            if progress_cb
            else None,
        )

        src_w = source_info.video.effective_width
        src_h = source_info.video.effective_height
        work_w, work_h = compute_work_size(src_w, src_h, max_edge=work_max_edge)
        total_frames = max(1, source_info.video.frame_count)
        fps_arg = source_info.video.fps_str if "/" in source_info.video.fps_str else f"{source_info.video.fps:.6f}"

        points_by_frame: Dict[int, List[TrackPoint]] = defaultdict(list)
        for p in points:
            clamped_idx = max(0, min(p.frame_idx, total_frames - 1))
            points_by_frame[clamped_idx].append(p)

        anchor_frame = min(points_by_frame.keys())
        output_matte_path.parent.mkdir(parents=True, exist_ok=True)

        # Decoder: reads source in-place, auto-rotates, normalizes to CFR to prevent VFR drift
        dec_vf = [f"scale=w={work_w}:h={work_h}:flags=bilinear", "setsar=1"]
        hdr_chain = build_hdr_to_sdr_chain(source_info, enabled=hdr_tonemap)
        if hdr_chain:
            dec_vf.append(hdr_chain)
        dec_cmd = [
            ffmpeg_path,
            "-hide_banner",
            "-loglevel", "error",
            "-nostdin",
            "-i", str(source_info.path),
            "-vf", ",".join(dec_vf),
            "-fps_mode", "cfr",
            "-r", fps_arg,
            "-f", "rawvideo",
            "-pix_fmt", "rgb24",
            "pipe:1",
        ]

        # Encoder: accepts 8-bit full-range grayscale masks directly from stdin
        enc_cmd = [
            ffmpeg_path,
            "-hide_banner",
            "-loglevel", "error",
            "-y",
            "-nostdin",
            "-f", "rawvideo",
            "-pix_fmt", "gray",
            "-s", f"{work_w}x{work_h}",
            "-r", fps_arg,
            "-i", "pipe:0",
            "-vf", "scale=in_range=pc:out_range=pc,format=yuv420p",
        ]
        if hw_backend == "nvenc":
            enc_cmd += [
                "-c:v", "h264_nvenc",
                "-preset", "p4",
                "-rc", "vbr",
                "-cq", "14",
                "-b:v", "0",
            ]
        elif hw_backend == "videotoolbox":
            enc_cmd += [
                "-c:v", "h264_videotoolbox",
                "-allow_sw", "1",
                "-b:v", "12M",
            ]
        else:
            enc_cmd += [
                "-c:v", "libx264",
                "-preset", "fast",
                "-crf", "14",
            ]
        enc_cmd += [
            "-color_range", "pc",
            "-movflags", "+faststart",
            str(output_matte_path),
        ]

        frame_bytes = work_w * work_h * 3
        sub_kwargs = _hidden_subprocess_kwargs()
        dec_proc = subprocess.Popen(dec_cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, **sub_kwargs)
        enc_proc = subprocess.Popen(enc_cmd, stdin=subprocess.PIPE, stderr=subprocess.PIPE, **sub_kwargs)
        dec_err_tail: List[str] = []
        enc_err_tail: List[str] = []
        dec_err_thread = _start_stderr_drain(dec_proc.stderr, dec_err_tail)
        enc_err_thread = _start_stderr_drain(enc_proc.stderr, enc_err_tail)

        t_start = time.perf_counter()
        processed = 0
        cancelled = False
        had_error = False
        bwd_session = None
        fwd_session = None

        try:
            # Step 1: If anchor_frame > 0, buffer frames 0..anchor_frame-1 as compact JPEGs
            pre_frames_jpeg: List[bytes] = []
            anchor_img: Optional[Image.Image] = None

            for f_idx in range(anchor_frame + 1):
                if cancel_check and cancel_check():
                    cancelled = True
                    break
                raw = _read_exact(dec_proc.stdout, frame_bytes)
                if raw is None:
                    break
                img = Image.frombytes("RGB", (work_w, work_h), raw)
                if f_idx < anchor_frame:
                    buf = io.BytesIO()
                    img.save(buf, format="JPEG", quality=92)
                    pre_frames_jpeg.append(buf.getvalue())
                    if progress_cb and (f_idx % 15 == 0):
                        progress_cb(0, total_frames, 0.0, tr("ai_prog_read_pre", cur=f_idx, tot=anchor_frame))
                else:
                    anchor_img = img

            if cancelled:
                return None
            if anchor_img is None:
                had_error = True
                dec_err_thread.join(timeout=1.0)
                dec_err = "\n".join(dec_err_tail[-5:])
                raise RuntimeError(
                    f"FFmpeg 無法解碼影片影格（anchor={anchor_frame}）：{dec_err or 'EOF'}"
                )

            # Step 2: Backward pass (anchor_frame -> 0) if anchor_frame > 0
            if anchor_frame > 0 and pre_frames_jpeg:
                bwd_session = self._processor.init_video_session(
                    inference_device=self._device,
                    dtype=self._dtype,
                )
                # Seed backward session on anchor_img (session idx 0)
                self._run_step(
                    bwd_session, anchor_img, 0, points_by_frame.get(anchor_frame), work_w, work_h
                )

                # Track backwards from anchor_frame-1 down to 0
                bwd_masks: List[bytes] = []
                for step_i, jpeg_bytes in enumerate(reversed(pre_frames_jpeg), start=1):
                    if cancel_check and cancel_check():
                        cancelled = True
                        break
                    prev_img = Image.open(io.BytesIO(jpeg_bytes)).convert("RGB")
                    mask_u8 = self._run_step(bwd_session, prev_img, step_i, None, work_w, work_h)
                    bwd_masks.append(mask_u8.tobytes())
                    processed += 1
                    if progress_cb and (processed % 5 == 0 or processed == anchor_frame):
                        elapsed = max(0.01, time.perf_counter() - t_start)
                        progress_cb(
                            processed,
                            total_frames,
                            processed / elapsed,
                            tr("ai_prog_bwd", cur=processed, tot=total_frames),
                        )

                bwd_session = None
                self._release_device_cache()
                pre_frames_jpeg.clear()

                if cancelled:
                    return None

                # Write frames 0..anchor_frame-1 in chronological order to encoder
                for raw_mask in reversed(bwd_masks):
                    enc_proc.stdin.write(raw_mask)
                bwd_masks.clear()

            # Step 3: Forward streaming pass (anchor_frame -> end)
            fwd_session = self._processor.init_video_session(
                inference_device=self._device,
                dtype=self._dtype,
            )

            # Process anchor frame (session idx 0)
            anchor_mask = self._run_step(
                fwd_session, anchor_img, 0, points_by_frame.get(anchor_frame), work_w, work_h
            )
            enc_proc.stdin.write(anchor_mask.tobytes())
            processed += 1

            # Stream remaining frames
            cur_frame_idx = anchor_frame + 1
            session_idx = 1
            while True:
                if cancel_check and cancel_check():
                    cancelled = True
                    break
                raw = _read_exact(dec_proc.stdout, frame_bytes)
                if raw is None:
                    break
                img = Image.frombytes("RGB", (work_w, work_h), raw)
                mask_u8 = self._run_step(
                    fwd_session,
                    img,
                    session_idx,
                    points_by_frame.get(cur_frame_idx),
                    work_w,
                    work_h,
                )
                enc_proc.stdin.write(mask_u8.tobytes())
                processed += 1
                cur_frame_idx += 1
                session_idx += 1

                if progress_cb and (processed % 5 == 0 or processed >= total_frames):
                    elapsed = max(0.01, time.perf_counter() - t_start)
                    progress_cb(
                        min(processed, total_frames),
                        total_frames,
                        processed / elapsed,
                        tr("ai_prog_fwd", cur=processed, tot=total_frames),
                    )

            fwd_session = None
            self._release_device_cache()

        except Exception:
            had_error = True
            raise
        finally:
            bwd_session = None
            fwd_session = None
            self._release_device_cache()
            if enc_proc.stdin:
                try:
                    enc_proc.stdin.close()
                except Exception:
                    pass
            if cancelled or had_error:
                for p in (dec_proc, enc_proc):
                    try:
                        p.kill()
                    except Exception:
                        pass
            if dec_proc.stdout:
                try:
                    dec_proc.stdout.close()
                except Exception:
                    pass
            dec_proc.wait()
            enc_proc.wait()
            dec_err_thread.join(timeout=1.0)
            enc_err_thread.join(timeout=1.0)

        if cancelled:
            try:
                if output_matte_path.exists():
                    output_matte_path.unlink()
            except Exception:
                pass
            return None

        if enc_proc.returncode != 0:
            err = "\n".join(enc_err_tail[-10:])
            raise RuntimeError(f"遮罩影片編碼失敗：{err or f'exit {enc_proc.returncode}'}")

        return output_matte_path
