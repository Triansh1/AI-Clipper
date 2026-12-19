from __future__ import annotations

from pathlib import Path
import subprocess
from typing import Dict, List, Optional, Tuple

import cv2
import numpy as np

from app.models import AspectRatio, ReframeMode
from app.services.face_detector import create_face_detector, detect_faces_bgr
from app.services.ffmpeg_utils import get_ffmpeg_exe


ASPECT_DIMENSIONS: Dict[AspectRatio, Tuple[int, int]] = {
    AspectRatio.VERTICAL: (1080, 1920),
    AspectRatio.SQUARE: (1080, 1080),
    AspectRatio.LANDSCAPE: (1920, 1080),
}


def get_target_dimensions(aspect_ratio: AspectRatio) -> Tuple[int, int]:
    return ASPECT_DIMENSIONS[aspect_ratio]


def _make_even(val: int, min_val: int, max_val: int) -> int:
    v = max(min_val, min(max_val, val))
    v = v - (v % 2)
    return max(min_val, v)


def _detect_webcam_box(
    med_gray: Optional[np.ndarray],
    med_cx: float,
    med_cy: float,
    med_fw: float,
    med_fh: float,
    src_w: int,
    src_h: int,
) -> Optional[Tuple[int, int, int, int]]:
    """
    Detect exact static PiP webcam rectangle (wx0, wy0, wx1, wy1) in source pixels
    using persistent Sobel edges on the temporal median frame (where moving gameplay
    blurs out while the static webcam border stays sharp across the whole edge).
    """
    if med_gray is None or med_gray.size == 0:
        return None
    ph, pw = med_gray.shape[:2]
    fcx = int(round(med_cx * pw))
    fcy = int(round(med_cy * ph))
    fw_px = max(8, int(round(med_fw * pw)))
    fh_px = max(10, int(round(med_fh * ph)))

    gx = np.abs(cv2.Sobel(med_gray, cv2.CV_32F, 1, 0, ksize=3))
    gy = np.abs(cv2.Sobel(med_gray, cv2.CV_32F, 0, 1, ksize=3))

    y_band0 = max(0, fcy - int(fh_px * 1.25))
    y_band1 = min(ph, fcy + int(fh_px * 1.25))
    x_band0 = max(0, fcx - int(fw_px * 1.50))
    x_band1 = min(pw, fcx + int(fw_px * 1.50))

    col_med = np.percentile(gx[y_band0:y_band1, :], 45, axis=0) if y_band1 > y_band0 else np.zeros(pw)
    row_med = np.percentile(gy[:, x_band0:x_band1], 45, axis=1) if x_band1 > x_band0 else np.zeros(ph)

    f_left = max(0, int(round((med_cx - med_fw * 0.55) * pw)))
    f_right = min(pw - 1, int(round((med_cx + med_fw * 0.55) * pw)))
    f_top = max(0, int(round((med_cy - med_fh * 0.55) * ph)))
    f_bot = min(ph - 1, int(round((med_cy + med_fh * 0.55) * ph)))

    min_edge_strength = 42.0

    # Left boundary: snap to 0 if near left edge, else pick outermost strong continuous vertical edge
    if med_cx < 0.22 and f_left < int(pw * 0.08):
        lx = 0
    else:
        search_l0 = max(0, fcx - int(pw * 0.26))
        cands_l = [(x, float(col_med[x])) for x in range(search_l0, max(search_l0 + 1, f_left + 1))]
        strong_l = [kv for kv in cands_l if kv[1] >= min_edge_strength]
        best_l = max(cands_l, key=lambda kv: kv[1]) if cands_l else (0, 0.0)
        lx = strong_l[0][0] if strong_l else (best_l[0] if best_l[1] >= 28.0 else max(0, fcx - int(fw_px * 2.2)))

    # Right boundary: snap to pw if near right edge, else pick outermost strong continuous vertical edge
    if med_cx > 0.78 and (pw - f_right) < int(pw * 0.08):
        rx = pw
    else:
        search_r1 = min(pw, fcx + int(pw * 0.26))
        cands_r = [(x, float(col_med[x])) for x in range(f_right, max(f_right + 1, search_r1))]
        strong_r = [kv for kv in cands_r if kv[1] >= min_edge_strength]
        best_r = max(cands_r, key=lambda kv: kv[1]) if cands_r else (pw, 0.0)
        rx = strong_r[-1][0] if strong_r else (best_r[0] if best_r[1] >= 28.0 else min(pw, fcx + int(fw_px * 2.4)))

    # Top boundary: pick outermost strong horizontal edge within webcam span
    if med_cy < 0.16 and f_top < int(ph * 0.08):
        ty = 0
    else:
        search_t0 = max(0, fcy - int(ph * 0.22))
        cands_t = [(y, float(row_med[y])) for y in range(search_t0, max(search_t0 + 1, f_top + 1))]
        strong_t = [kv for kv in cands_t if kv[1] >= min_edge_strength]
        best_t = max(cands_t, key=lambda kv: kv[1]) if cands_t else (0, 0.0)
        ty = strong_t[0][0] if strong_t else (best_t[0] if best_t[1] >= 28.0 else max(0, fcy - int(fh_px * 1.4)))

    # Bottom boundary: pick outermost strong horizontal edge within webcam span
    if med_cy > 0.84 and (ph - f_bot) < int(ph * 0.08):
        by = ph
    else:
        search_b1 = min(ph, fcy + int(ph * 0.22))
        cands_b = [(y, float(row_med[y])) for y in range(f_bot, max(f_bot + 1, search_b1))]
        strong_b = [kv for kv in cands_b if kv[1] >= min_edge_strength]
        best_b = max(cands_b, key=lambda kv: kv[1]) if cands_b else (ph, 0.0)
        by = strong_b[-1][0] if strong_b else (best_b[0] if best_b[1] >= 28.0 else min(ph, fcy + int(fh_px * 1.4)))

    sx = src_w / max(pw, 1)
    sy = src_h / max(ph, 1)
    wx0 = int(round(lx * sx))
    wx1 = int(round(rx * sx))
    wy0 = int(round(ty * sy))
    wy1 = int(round(by * sy))

    # Small safety inset so static PiP border lines don't leak into crop
    pad_x = max(2, int(round((wx1 - wx0) * 0.025)))
    pad_y = max(2, int(round((wy1 - wy0) * 0.025)))
    if wx0 > 0:
        wx0 += pad_x
    if wx1 < src_w:
        wx1 -= pad_x
    if wy0 > 0:
        wy0 += pad_y
    if wy1 < src_h:
        wy1 -= pad_y

    if (wx1 - wx0) < max(100, int(med_fw * src_w * 1.6)) or (wy1 - wy0) < max(80, int(med_fh * src_h * 1.3)):
        return None
    return (wx0, wy0, wx1, wy1)


def _compute_centered_gaming_layout(
    src_w: int,
    src_h: int,
    out_w: int,
    out_h: int,
    manual_pan_x: float = 0.0,
) -> Dict[str, object]:
    """
    Instagram/Shorts immersive pure-gameplay framing (matching viral GTA/arcade reels
    without facecam): large ~1:1.05 center gameplay (~72% source width preserved so
    action/cars/players stay huge & crystal clear) over a blurred 9:16 backdrop.
    """
    gp_out_w = out_w
    gp_out_h = _make_even(int(round(out_h * 0.63)), 900, min(1240, int(out_h * 0.65)))  # ~1210 on 1920h (DgkUCI6SP0N match)
    gp_ratio = gp_out_w / max(gp_out_h, 1)
    gp_h = _make_even(src_h, 240, src_h)
    gp_w = _make_even(int(round(gp_h * gp_ratio)), 320, src_w)
    if gp_w > src_w:
        gp_w = _make_even(src_w, 320, src_w)
        gp_h = _make_even(int(round(gp_w / gp_ratio)), 240, src_h)
    max_gp_x = max(0, src_w - gp_w)
    gp_pan = int(round((manual_pan_x or 0.0) * (max_gp_x * 0.5)))
    gp_x = max(0, min(max_gp_x, (max_gp_x // 2) + gp_pan))
    gp_y = max(0, min(src_h - gp_h, (src_h - gp_h) // 2))
    stack_y = _make_even((out_h - gp_out_h) // 2, 180, 420)  # ~354px on 1920h (18.4% top/bottom blur)
    return {
        "mode": "centered_gaming",
        "top_rect": (0, 0, src_w, src_h),
        "bot_rect": (gp_x, gp_y, gp_w, gp_h),
        "top_w": out_w,
        "top_h": 0,
        "bot_w": gp_out_w,
        "bot_h": gp_out_h,
        "stack_y": stack_y,
        "out_w": out_w,
    }


def _cluster_corner_faces(
    corner_boxes: List[Tuple[float, float, float, float]],
    n_frames: int,
) -> List[List[Tuple[float, float, float, float]]]:
    """
    Spatially cluster corner face detections so two separate streamers (e.g., Top-Left
    and Top-Right co-op cams) never get averaged into empty center gameplay!
    Returns clusters ordered from largest/most-persistent, and keeps only persistent
    webcam positions appearing across frames.
    """
    if not corner_boxes:
        return []
    clusters: List[List[Tuple[float, float, float, float]]] = []
    for box in corner_boxes:
        placed = False
        for cl in clusters:
            mcx = sum(b[0] for b in cl) / len(cl)
            mcy = sum(b[1] for b in cl) / len(cl)
            if abs(box[0] - mcx) < 0.22 and abs(box[1] - mcy) < 0.22:
                cl.append(box)
                placed = True
                break
        if not placed:
            clusters.append([box])

    min_hits = max(2, n_frames // 5)
    persistent = [cl for cl in clusters if len(cl) >= min_hits]
    if not persistent:
        persistent = [max(clusters, key=len)]
    persistent.sort(key=lambda cl: (len(cl), float(np.median([b[2] * b[3] for b in cl]))), reverse=True)
    return persistent


def _extract_cam_crop_inside_box(
    src_w: int,
    src_h: int,
    target_w: int,
    target_h: int,
    face_boxes_norm: List[Tuple[float, float, float, float]],
    med_gray: Optional[np.ndarray],
) -> Tuple[Tuple[int, int, int, int], Tuple[int, int, int, int], int, int]:
    """Return (cam_rect, webcam_box, out_cam_w, out_cam_h) cleanly clamped inside PiP webcam."""
    if face_boxes_norm:
        med_cx = float(np.median([b[0] for b in face_boxes_norm]))
        med_cy = float(np.median([b[1] for b in face_boxes_norm]))
        med_fw = float(np.median([b[2] for b in face_boxes_norm]))
        med_fh = float(np.median([b[3] for b in face_boxes_norm]))
    else:
        med_cx, med_cy, med_fw, med_fh = 0.14, 0.18, 0.05, 0.12

    webcam_box = _detect_webcam_box(med_gray, med_cx, med_cy, med_fw, med_fh, src_w, src_h)
    if webcam_box is not None:
        wx0, wy0, wx1, wy1 = webcam_box
    else:
        est_h = max(int(med_fh * src_h * 2.3), int(src_h * 0.20))
        est_w = max(int(est_h * 1.35), int(med_fw * src_w * 3.8))
        wx0 = max(0, int(round(med_cx * src_w - est_w * 0.5)))
        wx1 = min(src_w, wx0 + est_w)
        wy0 = max(0, int(round(med_cy * src_h - est_h * 0.45)))
        wy1 = min(src_h, wy0 + est_h)

    box_w = max(80, wx1 - wx0)
    box_h = max(80, wy1 - wy0)
    box_aspect = box_w / max(box_h, 1)
    desired_ratio = target_w / max(target_h, 1)

    cam_out_w = target_w
    cam_out_h = target_h
    if box_aspect >= 1.12 or target_w <= 600:
        cam_w = _make_even(box_w, 80, box_w)
        cam_h = _make_even(int(round(cam_w / max(desired_ratio, 0.7))), 64, box_h)
        if cam_h > box_h:
            cam_h = _make_even(box_h, 64, box_h)
            cam_w = _make_even(int(round(cam_h * desired_ratio)), 80, box_w)
    else:
        cam_out_w = _make_even(int(round(target_h * box_aspect)), 480, target_w)
        cam_w = _make_even(box_w, 80, box_w)
        cam_h = _make_even(box_h, 64, box_h)

    face_px_x = int(round(med_cx * src_w))
    face_px_y = int(round(med_cy * src_h))
    cam_x = max(wx0, min(wx1 - cam_w, face_px_x - cam_w // 2))
    cam_y = max(wy0, min(wy1 - cam_h, int(round(face_px_y - cam_h * 0.44))))
    return (cam_x, cam_y, cam_w, cam_h), (wx0, wy0, wx1, wy1), cam_out_w, cam_out_h


def _compute_dual_cam_layout(
    src_w: int,
    src_h: int,
    out_w: int,
    out_h: int,
    cluster_a: List[Tuple[float, float, float, float]],
    cluster_b: List[Tuple[float, float, float, float]],
    manual_pan_x: float = 0.0,
    med_gray: Optional[np.ndarray] = None,
) -> Dict[str, object]:
    """
    2 Face Cams at Top side-by-side (`540x560` each -> `1080x560`, 29.2% height)
    + Large Centered Gameplay cleanly below (`1080x1120`, 58.3% height), avoiding
    corner webcam borders in the bottom gameplay panel.
    """
    # Order left-to-right by x coordinate
    med_xa = float(np.median([b[0] for b in cluster_a]))
    med_xb = float(np.median([b[0] for b in cluster_b]))
    left_cl, right_cl = (cluster_a, cluster_b) if med_xa <= med_xb else (cluster_b, cluster_a)

    half_w = _make_even(out_w // 2, 240, out_w // 2)
    top_h = _make_even(int(round(out_h * 0.292)), 420, 620)  # ~560 on 1920h

    left_rect, left_box, _, _ = _extract_cam_crop_inside_box(src_w, src_h, half_w, top_h, left_cl, med_gray)
    right_rect, right_box, _, _ = _extract_cam_crop_inside_box(src_w, src_h, half_w, top_h, right_cl, med_gray)

    gp_out_w = out_w
    gp_out_h = _make_even(int(round(out_h * 0.585)), 860, 1160)  # ~1124 on 1920h
    gp_ratio = gp_out_w / max(gp_out_h, 1)

    # Keep gameplay crop cleanly between left and right top-corner cams (with margin past colored PiP borders)
    border_pad = max(16, int(round(src_w * 0.024)))
    inner_left = min(int(src_w * 0.35), left_box[2] + border_pad) if left_box[0] < src_w * 0.25 else 0
    inner_right = max(int(src_w * 0.65), right_box[0] - border_pad) if right_box[2] > src_w * 0.75 else src_w
    clear_span = inner_right - inner_left
    if clear_span >= int(src_w * 0.45):
        gp_w = _make_even(clear_span, 320, src_w)
        gp_h = _make_even(int(round(gp_w / gp_ratio)), 240, src_h)
        if gp_h > src_h:
            gp_h = _make_even(src_h, 240, src_h)
            gp_w = _make_even(int(round(gp_h * gp_ratio)), 320, src_w)
        gp_x = max(0, min(src_w - gp_w, inner_left + (clear_span - gp_w) // 2))
    else:
        gp_h = _make_even(src_h, 240, src_h)
        gp_w = _make_even(int(round(gp_h * gp_ratio)), 320, src_w)
        gp_x = max(0, min(src_w - gp_w, (src_w - gp_w) // 2))

    max_gp_x = max(0, src_w - gp_w)
    gp_x = max(0, min(max_gp_x, gp_x + int(round((manual_pan_x or 0.0) * (max_gp_x * 0.5)))))
    gp_y = max(0, min(src_h - gp_h, src_h - gp_h))  # anchor toward lower gameplay away from top cams

    return {
        "mode": "dual_cam_split",
        "top_rect": left_rect,
        "left_rect": left_rect,
        "right_rect": right_rect,
        "bot_rect": (gp_x, gp_y, gp_w, gp_h),
        "half_w": half_w,
        "top_w": out_w,
        "top_h": top_h,
        "bot_w": gp_out_w,
        "bot_h": gp_out_h,
        "stack_y": 0,
        "out_w": out_w,
    }


def _compute_split_gameplay_layout(
    src_w: int,
    src_h: int,
    out_w: int,
    out_h: int,
    face_boxes_norm: List[Tuple[float, float, float, float]],  # (cx, cy, fw, fh)
    manual_pan_x: float = 0.0,
    wide_mode: bool = False,
    med_gray: Optional[np.ndarray] = None,
) -> Dict[str, object]:
    """
    Build clean non-cropped gaming + speaker layouts over blurred 9:16 backdrop:
      - `split_gameplay`: Hook safe header (0..205) -> Isolated Speaker Cam (~484px) ->
        Full-Width Uncropped 16:9 Gameplay (~608px) -> Captions & Shorts UI safe bottom
      - `wide_split`: Hook safe header -> Full-Width Uncropped 16:9 Gameplay (~608px) ->
        Isolated Speaker Cam below (~520px) -> Captions & Shorts UI safe bottom
    """
    # Isolate single primary cam cleanly without mixing dual corners
    med_cx = float(np.median([b[0] for b in face_boxes_norm])) if face_boxes_norm else 0.14
    cam_out_h = _make_even(int(round(out_h * (0.27 if wide_mode else 0.335))), 420, 680)
    (cam_x, cam_y, cam_w, cam_h), cam_box, cam_out_w, cam_out_h = _extract_cam_crop_inside_box(
        src_w, src_h, out_w, cam_out_h, face_boxes_norm, med_gray
    )

    # Bottom Gameplay Panel:
    # - `split_gameplay` (DgjI7egNNgE style): ~54% height (1080x1040 -> ~1.04:1, keeping ~1120px centered
    #   and shifting slightly past corner webcam so center game action fills screen cleanly)
    # - `wide_split`: full 100% 16:9 width (1080x608)
    gp_out_w = out_w
    if wide_mode:
        gp_out_h = _make_even(int(round(out_w * src_h / max(src_w, 1))), 420, 720)
        gp_x, gp_y, gp_w, gp_h = 0, 0, src_w, src_h
        if abs(manual_pan_x or 0.0) > 0.15:
            gp_w = _make_even(int(round(src_w * 0.88)), 320, src_w)
            gp_h = _make_even(int(round(gp_w * gp_out_h / max(gp_out_w, 1))), 240, src_h)
            max_gp_x = max(0, src_w - gp_w)
            gp_x = max(0, min(max_gp_x, (max_gp_x // 2) + int(round(manual_pan_x * (max_gp_x * 0.5)))))
            gp_y = max(0, min(src_h - gp_h, (src_h - gp_h) // 2))
        stack_y = _make_even(int(round(out_h * 0.112)), 180, 260)
    else:
        gp_out_h = _make_even(int(round(out_h * 0.545)), 800, 1120)  # ~1046 on 1920h
        gp_ratio = gp_out_w / max(gp_out_h, 1)
        gp_h = _make_even(src_h, 240, src_h)
        gp_w = _make_even(int(round(gp_h * gp_ratio)), 320, src_w)
        if gp_w > src_w:
            gp_w = _make_even(src_w, 320, src_w)
            gp_h = _make_even(int(round(gp_w / gp_ratio)), 240, src_h)
        # Shift center slightly away from corner webcam so gameplay excludes duplicate PiP box
        if med_cx < 0.35:
            default_gp_cx = 0.57
        elif med_cx > 0.65:
            default_gp_cx = 0.43
        else:
            default_gp_cx = 0.50
        max_gp_x = max(0, src_w - gp_w)
        gp_pan = int(round((manual_pan_x or 0.0) * (max_gp_x * 0.5)))
        gp_x = max(0, min(max_gp_x, int(round(default_gp_cx * src_w - gp_w * 0.5)) + gp_pan))
        gp_y = max(0, min(src_h - gp_h, (src_h - gp_h) // 2))
        stack_y = 0  # DgjI7egNNgE style: flush top speaker cam, soft bottom blur cushion (~11.5%)

    return {
        "mode": "wide_split" if wide_mode else "split_gameplay",
        "top_rect": (cam_x, cam_y, cam_w, cam_h),
        "bot_rect": (gp_x, gp_y, gp_w, gp_h),
        "top_w": cam_out_w,
        "top_h": cam_out_h,
        "bot_w": gp_out_w,
        "bot_h": gp_out_h,
        "stack_y": stack_y,
        "out_w": out_w,
    }


def _sample_frames_fast_ffmpeg(
    video_path: Path,
    start: float,
    end: float,
    pw: int,
    ph: int,
) -> List[Tuple[float, np.ndarray]]:
    """
    Fast keyframe-only frame extractor (~0.5s for a 55s 1080p@60fps clip) so
    reframing doesn't spend 10+ seconds decoding P/B inter-frames in OpenCV.
    """
    duration = max(1.0, end - start)
    exe = get_ffmpeg_exe()
    target_fps = max(0.35, min(1.0, 14.0 / duration))
    try:
        r = subprocess.run(
            [
                exe,
                "-hide_banner",
                "-loglevel",
                "error",
                "-skip_frame",
                "nokey",
                "-ss",
                f"{start:.3f}",
                "-t",
                f"{duration:.3f}",
                "-i",
                str(video_path),
                "-vf",
                f"fps={target_fps:.3f},scale={pw}:{ph}:flags=fast_bilinear",
                "-f",
                "rawvideo",
                "-pix_fmt",
                "bgr24",
                "pipe:1",
            ],
            capture_output=True,
            timeout=15,
        )
        frame_bytes = pw * ph * 3
        if r.returncode != 0 or frame_bytes <= 0 or len(r.stdout) < frame_bytes * 4:
            return []
        n = min(20, len(r.stdout) // frame_bytes)
        buf = np.frombuffer(r.stdout[: n * frame_bytes], dtype=np.uint8).reshape(n, ph, pw, 3)
        step_t = duration / max(1, n)
        return [(round(i * step_t, 2), buf[i]) for i in range(n)]
    except Exception:
        return []


def compute_crop_trajectory(
    video_path: Path,
    start: float,
    end: float,
    src_w: int,
    src_h: int,
    aspect_ratio: AspectRatio,
    reframe_mode: ReframeMode,
    manual_pan_x: float = 0.0,
    sample_step_sec: float = 0.85,
) -> Tuple[List[Tuple[float, int, int, int, int]], List[Dict[str, float]], bool, Optional[Dict[str, object]]]:
    """
    Compute speaker-tracked crop trajectory OR Split Speaker-Top + Gameplay-Bottom layout.

    Returns:
      - crop_rects: list of (rel_time, crop_x, crop_y, crop_w, crop_h)
      - focus_points: normalized [{"t": rel_t, "x": 0..1, "y": 0..1, "faces": n}] for UI preview
      - use_blur_fill: True if BLUR_FILL mode should be used in FFmpeg
      - split_layout: Dict for 30% speaker top + 70% gameplay bottom when active, else None
    """
    out_w, out_h = get_target_dimensions(aspect_ratio)
    target_ratio = out_w / out_h
    src_ratio = src_w / max(src_h, 1)

    if reframe_mode == ReframeMode.BLUR_FILL:
        return [], [{"t": 0.0, "x": 0.5, "y": 0.5, "faces": 0}], True, None

    if src_ratio > target_ratio:
        crop_h = src_h
        crop_w = int(round(src_h * target_ratio))
    else:
        crop_w = src_w
        crop_h = int(round(src_w / target_ratio))

    crop_w = max(64, min(src_w, crop_w - (crop_w % 2)))
    crop_h = max(64, min(src_h, crop_h - (crop_h % 2)))

    max_x = max(0, src_w - crop_w)
    max_y = max(0, src_h - crop_h)
    pan_offset_px = int(round((manual_pan_x or 0.0) * (max_x * 0.5)))

    if reframe_mode == ReframeMode.CENTER_CROP or max_x <= 4:
        cx = max(0, min(max_x, (max_x // 2) + pan_offset_px))
        cy = max(0, min(max_y, max_y // 2))
        norm_x = (cx + crop_w / 2.0) / max(src_w, 1)
        return (
            [(0.0, cx, cy, crop_w, crop_h)],
            [{"t": 0.0, "x": round(norm_x, 3), "y": 0.5, "faces": 0}],
            False,
            None,
        )

    scale_proc_w = 480.0
    proc_scale = min(1.0, scale_proc_w / max(src_w, 1))
    pw = max(160, int(round(src_w * proc_scale)))
    ph = max(90, int(round(src_h * proc_scale)))
    pw -= pw % 2
    ph -= ph % 2
    detector = create_face_detector((pw, ph))

    duration = max(1.0, end - start)
    sampled_frames: List[Tuple[float, np.ndarray]] = []
    if duration >= 8.0:
        sampled_frames = _sample_frames_fast_ffmpeg(video_path, start, end, pw, ph)

    if not sampled_frames:
        cap = cv2.VideoCapture(str(video_path))
        if not cap.isOpened():
            if reframe_mode in (ReframeMode.SPLIT_GAMEPLAY, ReframeMode.WIDE_SPLIT) and aspect_ratio == AspectRatio.VERTICAL:
                split_cfg = _compute_split_gameplay_layout(
                    src_w, src_h, out_w, out_h, [], manual_pan_x, wide_mode=(reframe_mode == ReframeMode.WIDE_SPLIT)
                )
                return [], [{"t": 0.0, "x": 0.5, "y": 0.5, "faces": 0}], False, split_cfg
            cx = max(0, min(max_x, (max_x // 2) + pan_offset_px))
            cy = max(0, min(max_y, max_y // 2))
            return [(0.0, cx, cy, crop_w, crop_h)], [{"t": 0.0, "x": 0.5, "y": 0.5, "faces": 0}], False, None

        fps = float(cap.get(cv2.CAP_PROP_FPS) or 30.0)
        step_frames = max(1, int(round(fps * sample_step_sec)))
        total_clip_frames = max(1, int(round(duration * fps)))
        cap.set(cv2.CAP_PROP_POS_MSEC, start * 1000.0)

        f_idx = 0
        while f_idx <= total_clip_frames:
            ok, frame = cap.read()
            if not ok or frame is None:
                break
            t_rel = round(f_idx / max(fps, 1.0), 2)
            sampled_frames.append((t_rel, cv2.resize(frame, (pw, ph))))
            for _ in range(step_frames - 1):
                if not cap.grab():
                    break
            f_idx += step_frames
        cap.release()

    raw_targets: List[Tuple[float, float, float, int]] = []
    observed_face_boxes: List[Tuple[float, float, float, float]] = []
    corner_face_boxes: List[Tuple[float, float, float, float]] = []
    all_corner_faces: List[Tuple[float, float, float, float]] = []
    sampled_grays: List[np.ndarray] = []
    prev_gray: Optional[np.ndarray] = None
    last_cx_norm = 0.5
    last_cy_norm = 0.45

    for t_rel, small in sampled_frames:
        gray = cv2.cvtColor(small, cv2.COLOR_BGR2GRAY)
        if len(sampled_grays) < 16:
            sampled_grays.append(gray.astype(np.float32))
        faces = detect_faces_bgr(detector, small)

        diff_gray = cv2.absdiff(gray, prev_gray) if prev_gray is not None else None
        prev_gray = gray

        if faces:
            best_score = -1.0
            best_cx = last_cx_norm
            best_cy = last_cy_norm
            best_box = (0.5, 0.45, 0.1, 0.15)
            for (fx, fy, fw, fh, conf, (mx0, my0, mx1, my1)) in faces:
                area_score = (fw * fh) / float(pw * ph)
                mouth_motion = 0.0
                if diff_gray is not None and my1 > my0 and mx1 > mx0:
                    mouth_motion = float(np.mean(diff_gray[my0:my1, mx0:mx1])) / 255.0

                cx_cand = (fx + fw * 0.5) / pw
                cy_cand = (fy + fh * 0.48) / ph
                b_norm = (cx_cand, cy_cand, fw / pw, fh / ph)
                if area_score < 0.068 and (cx_cand < 0.35 or cx_cand > 0.65 or cy_cand < 0.38 or cy_cand > 0.72):
                    all_corner_faces.append(b_norm)
                continuity = 1.0 - min(0.5, abs(cx_cand - last_cx_norm))
                score = (area_score * 3.0) + (mouth_motion * 5.0) + (conf * 0.3) + (continuity * 0.25)
                if score > best_score:
                    best_score = score
                    best_cx = cx_cand
                    best_cy = cy_cand
                    best_box = b_norm

            last_cx_norm = best_cx
            last_cy_norm = best_cy
            observed_face_boxes.append(best_box)
            b_area = best_box[2] * best_box[3]
            if b_area < 0.068 and (best_box[0] < 0.35 or best_box[0] > 0.65 or best_box[1] < 0.38 or best_box[1] > 0.72):
                corner_face_boxes.append(best_box)
            raw_targets.append((t_rel, best_cx, best_cy, len(faces)))
        elif diff_gray is not None:
            col_energy = np.mean(diff_gray, axis=0)
            total_e = float(np.sum(col_energy))
            if total_e > pw * 2.5:
                xs = np.arange(pw, dtype=np.float32) / pw
                motion_cx = float(np.sum(col_energy * xs) / total_e)
                last_cx_norm = 0.7 * last_cx_norm + 0.3 * motion_cx
            raw_targets.append((t_rel, last_cx_norm, last_cy_norm, 0))
        else:
            raw_targets.append((t_rel, last_cx_norm, last_cy_norm, 0))

    # Cluster corner face detections cleanly (keeps Left/Right cams separate!)
    corner_clusters = _cluster_corner_faces(all_corner_faces or corner_face_boxes, len(sampled_frames))
    has_two_corners = (
        len(corner_clusters) >= 2
        and abs(
            float(np.median([b[0] for b in corner_clusters[0]]))
            - float(np.median([b[0] for b in corner_clusters[1]]))
        ) >= 0.28
    )
    corner_ratio = len(corner_face_boxes) / max(1, len(observed_face_boxes))
    is_corner_facecam = bool(
        aspect_ratio == AspectRatio.VERTICAL
        and src_w > src_h
        and observed_face_boxes
        and (corner_ratio >= 0.35 or len(corner_face_boxes) >= 3 or len(corner_clusters) >= 1)
    )

    if (
        (
            reframe_mode in (ReframeMode.SPLIT_GAMEPLAY, ReframeMode.DUAL_CAM_SPLIT, ReframeMode.WIDE_SPLIT)
            or (reframe_mode == ReframeMode.SPEAKER_TRACK and is_corner_facecam)
        )
        and aspect_ratio == AspectRatio.VERTICAL
        and src_w > src_h
    ):
        med_gray = np.median(np.stack(sampled_grays, axis=0), axis=0) if sampled_grays else None
        use_dual = (
            (reframe_mode == ReframeMode.DUAL_CAM_SPLIT and has_two_corners)
            or (reframe_mode == ReframeMode.SPEAKER_TRACK and has_two_corners)
        )
        if use_dual:
            split_cfg = _compute_dual_cam_layout(
                src_w,
                src_h,
                out_w,
                out_h,
                corner_clusters[0],
                corner_clusters[1],
                manual_pan_x,
                med_gray=med_gray,
            )
        else:
            cam_faces = corner_clusters[0] if corner_clusters else (corner_face_boxes or observed_face_boxes)
            split_cfg = _compute_split_gameplay_layout(
                src_w,
                src_h,
                out_w,
                out_h,
                cam_faces,
                manual_pan_x,
                wide_mode=(reframe_mode == ReframeMode.WIDE_SPLIT),
                med_gray=med_gray,
            )
        focus_pts = [
            {"t": r[0], "x": round(r[1], 3), "y": round(r[2], 3), "faces": float(r[3])}
            for r in raw_targets
        ] or [{"t": 0.0, "x": 0.5, "y": 0.5, "faces": 0.0}]
        return [], focus_pts, False, split_cfg

    # Pure gameplay / screencast with no talking face detected on 16:9 -> Vertical 9:16:
    # use large centered arcade framing over blurred background (instead of thin 9:16 crop)
    if (
        reframe_mode == ReframeMode.SPEAKER_TRACK
        and aspect_ratio == AspectRatio.VERTICAL
        and src_w > src_h
        and not observed_face_boxes
    ):
        centered_cfg = _compute_centered_gaming_layout(src_w, src_h, out_w, out_h, manual_pan_x)
        return [], [{"t": 0.0, "x": 0.5, "y": 0.5, "faces": 0.0}], False, centered_cfg

    if not raw_targets:
        cx = max(0, min(max_x, (max_x // 2) + pan_offset_px))
        cy = max(0, min(max_y, max_y // 2))
        return [(0.0, cx, cy, crop_w, crop_h)], [{"t": 0.0, "x": 0.5, "y": 0.5, "faces": 0}], False, None

    smoothed_rects: List[Tuple[float, int, int, int, int]] = []
    focus_points: List[Dict[str, float]] = []

    ema_cx = raw_targets[0][1]
    ema_cy = raw_targets[0][2]
    alpha = 0.28

    for t_pt, tx, ty, n_faces in raw_targets:
        if abs(tx - ema_cx) > 0.035:
            ema_cx = (1.0 - alpha) * ema_cx + alpha * tx
        if abs(ty - ema_cy) > 0.045:
            ema_cy = (1.0 - alpha) * ema_cy + alpha * ty

        target_px_x = int(round(ema_cx * src_w - crop_w / 2.0)) + pan_offset_px
        target_px_y = int(round(ema_cy * src_h - crop_h / 2.0))
        crop_x = max(0, min(max_x, target_px_x))
        crop_y = max(0, min(max_y, target_px_y))

        smoothed_rects.append((t_pt, crop_x, crop_y, crop_w, crop_h))
        focus_points.append(
            {
                "t": t_pt,
                "x": round((crop_x + crop_w / 2.0) / max(src_w, 1), 3),
                "y": round((crop_y + crop_h / 2.0) / max(src_h, 1), 3),
                "faces": float(n_faces),
            }
        )

    return smoothed_rects, focus_points, False, None
