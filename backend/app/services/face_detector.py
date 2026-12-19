from __future__ import annotations

from pathlib import Path
from typing import List, Tuple

import cv2
import numpy as np


_YUNET_PATH = Path(__file__).resolve().parent.parent / "assets" / "face_detection_yunet_2023mar.onnx"


def create_face_detector(input_size: Tuple[int, int]):
    """
    Create an OpenCV YuNet FaceDetectorYN instance for (width, height),
    or return None if the ONNX model file is missing.
    """
    if not _YUNET_PATH.exists():
        return None
    w, h = input_size
    return cv2.FaceDetectorYN.create(
        str(_YUNET_PATH),
        "",
        (max(1, int(w)), max(1, int(h))),
        0.55,
        0.3,
        15,
    )


def detect_faces_bgr(
    detector,
    bgr_frame: np.ndarray,
) -> List[Tuple[int, int, int, int, float, Tuple[int, int, int, int]]]:
    """
    Detect faces on a BGR frame matching the detector's configured input size.
    Returns list of (x, y, w, h, score, (mx0, my0, mx1, my1)) where the inner tuple
    is the estimated mouth bounding box for active-speaker motion analysis.
    """
    if detector is None or bgr_frame is None:
        return []
    h, w = bgr_frame.shape[:2]
    detector.setInputSize((w, h))
    _, raw_faces = detector.detect(bgr_frame)
    if raw_faces is None or len(raw_faces) == 0:
        return []

    results: List[Tuple[int, int, int, int, float, Tuple[int, int, int, int]]] = []
    for row in raw_faces:
        fx, fy, fw, fh = int(row[0]), int(row[1]), int(row[2]), int(row[3])
        if fw <= 4 or fh <= 4:
            continue
        score = float(row[14]) if len(row) > 14 else 0.8
        # Use YuNet mouth corners (indices 10..13) to build a tight lip/jaw ROI
        if len(row) >= 14:
            rcm_x, rcm_y = float(row[10]), float(row[11])
            lcm_x, lcm_y = float(row[12]), float(row[13])
            pad_x = max(4, int(fw * 0.12))
            pad_y = max(4, int(fh * 0.10))
            mx0 = max(0, int(min(rcm_x, lcm_x)) - pad_x)
            mx1 = min(w, int(max(rcm_x, lcm_x)) + pad_x)
            my0 = max(0, int(min(rcm_y, lcm_y)) - pad_y)
            my1 = min(h, int(max(rcm_y, lcm_y)) + pad_y)
        else:
            mx0 = max(0, fx)
            mx1 = min(w, fx + fw)
            my0 = max(0, fy + int(fh * 0.55))
            my1 = min(h, fy + fh)

        results.append((fx, fy, fw, fh, score, (mx0, my0, mx1, my1)))
    return results
