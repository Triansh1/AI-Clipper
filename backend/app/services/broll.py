from __future__ import annotations

import re
import subprocess
import uuid
from pathlib import Path
from typing import List, Tuple

import cv2
import numpy as np

from app.models import BRollOverlay, TranscriptSegment
from app.services.ffmpeg_utils import get_ffmpeg_exe


STOPWORDS = {
    "this", "that", "with", "from", "have", "what", "when", "your", "about",
    "they", "will", "just", "like", "into", "were", "been", "then", "than",
    "because", "really", "actually", "literally", "going", "there", "their",
    "would", "could", "should", "which", "where", "something", "anything",
    "people", "every", "never", "always", "right", "think", "know", "make",
}


def extract_broll_cues(
    segments: List[TranscriptSegment],
    clip_duration: float,
    max_items: int = 3,
) -> List[Tuple[float, float, str, str]]:
    """
    Identify strong visual cue moments inside a clip and return
    [(rel_start, rel_end, keyword, caption_card_text), ...].
    """
    if not segments or clip_duration < 6.0:
        return []

    cues: List[Tuple[float, float, str, str]] = []
    min_spacing = max(4.5, clip_duration / max(1, max_items + 1))
    start_guard = min(2.0, clip_duration * 0.2)
    end_guard = min(2.0, clip_duration * 0.2)
    last_t = -10.0

    for seg in segments:
        if seg.deleted:
            continue
        if seg.start < start_guard or seg.start > clip_duration - end_guard:
            continue
        if seg.start - last_t < min_spacing:
            continue

        words = [
            re.sub(r"[^a-zA-Z0-9]", "", w)
            for w in seg.text.split()
        ]
        keywords = [w for w in words if len(w) >= 4 and w.lower() not in STOPWORDS]
        if not keywords:
            continue

        kw = max(keywords, key=len).capitalize()
        b_start = round(seg.start, 2)
        b_end = round(min(clip_duration - 0.5, b_start + 2.6), 2)
        if b_end - b_start < 1.5:
            continue

        snippet = " ".join(seg.text.split()[:6])
        cues.append((b_start, b_end, kw, snippet))
        last_t = b_start
        if len(cues) >= max_items:
            break

    if not cues:
        # Fallback for short clips: pick the best non-deleted segment mid-clip
        for seg in segments:
            if seg.deleted:
                continue
            words = [re.sub(r"[^a-zA-Z0-9]", "", w) for w in seg.text.split()]
            keywords = [w for w in words if len(w) >= 4 and w.lower() not in STOPWORDS]
            if not keywords:
                continue
            kw = max(keywords, key=len).capitalize()
            b_start = round(max(1.0, min(clip_duration - 2.2, seg.start)), 2)
            b_end = round(min(clip_duration - 0.3, b_start + 2.2), 2)
            if b_end - b_start >= 1.2:
                cues.append((b_start, b_end, kw, " ".join(seg.text.split()[:6])))
                break

    return cues


def _render_kinetic_broll_clip(
    keyword: str,
    caption: str,
    duration: float,
    size: Tuple[int, int],
    out_mp4: Path,
) -> Path:
    """
    Generate a smooth animated B-roll visual cutaway / card MP4 using OpenCV + FFmpeg
    (and optionally fetch a stock thumbnail via Wikimedia Commons API if online).
    """
    w, h = size
    # Try fetching a clean public-domain / CC image from Wikipedia/Wikimedia summary API
    bg_img: np.ndarray | None = None
    try:
        import httpx

        resp = httpx.get(
            f"https://en.wikipedia.org/api/rest_v1/page/summary/{keyword}",
            timeout=3.5,
            follow_redirects=True,
            headers={"User-Agent": "ViralClipStudio/1.0"},
        )
        if resp.status_code == 200:
            thumb_url = (resp.json().get("thumbnail") or {}).get("source")
            if thumb_url:
                img_resp = httpx.get(thumb_url, timeout=4.0, follow_redirects=True)
                if img_resp.status_code == 200:
                    arr = np.frombuffer(img_resp.content, dtype=np.uint8)
                    decoded = cv2.imdecode(arr, cv2.IMREAD_COLOR)
                    if decoded is not None:
                        bg_img = decoded
    except Exception:
        bg_img = None

    # Create animated frames with subtle zoom (Ken Burns) + kinetic badge
    fps = 24
    total_frames = max(12, int(round(duration * fps)))
    temp_avi = out_mp4.with_suffix(".raw.avi")
    fourcc = cv2.VideoWriter_fourcc(*"MJPG")
    writer = cv2.VideoWriter(str(temp_avi), fourcc, fps, (w, h))

    if bg_img is not None:
        bh, bw = bg_img.shape[:2]
        scale = max((w * 1.15) / max(bw, 1), (h * 1.15) / max(bh, 1))
        base = cv2.resize(bg_img, (int(bw * scale), int(bh * scale)))
    else:
        # Sleek dark geometric studio gradient visual
        base = np.zeros((int(h * 1.15), int(w * 1.15), 3), dtype=np.uint8)
        yy, xx = np.mgrid[0 : base.shape[0], 0 : base.shape[1]]
        base[:, :, 0] = np.clip(28 + (xx / base.shape[1]) * 55, 0, 255).astype(np.uint8)
        base[:, :, 1] = np.clip(18 + (yy / base.shape[0]) * 38, 0, 255).astype(np.uint8)
        base[:, :, 2] = np.clip(45 + ((xx + yy) / (base.shape[0] + base.shape[1])) * 60, 0, 255).astype(np.uint8)

    bh, bw = base.shape[:2]
    for f in range(total_frames):
        prog = f / max(1, total_frames - 1)
        zoom = 1.0 + 0.08 * prog
        crop_w = min(bw, int(w / zoom * (bw / w) if bw > w else w))
        crop_w = max(w, min(bw, int(bw - prog * (bw - w) * 0.7)))
        crop_h = max(h, min(bh, int(bh - prog * (bh - h) * 0.7)))
        x0 = max(0, (bw - crop_w) // 2)
        y0 = max(0, (bh - crop_h) // 2)
        frame = cv2.resize(base[y0 : y0 + crop_h, x0 : x0 + crop_w], (w, h))

        # Subtle dark tint + kinetic topic badge
        overlay = frame.copy()
        cv2.rectangle(overlay, (0, h - 130), (w, h), (10, 10, 16), -1)
        frame = cv2.addWeighted(overlay, 0.72, frame, 0.28, 0)

        cv2.putText(
            frame,
            keyword.upper(),
            (28, h - 72),
            cv2.FONT_HERSHEY_SIMPLEX,
            1.15,
            (0, 255, 212),
            3,
            cv2.LINE_AA,
        )
        if caption:
            cv2.putText(
                frame,
                caption[:42],
                (28, h - 32),
                cv2.FONT_HERSHEY_SIMPLEX,
                0.65,
                (240, 240, 245),
                2,
                cv2.LINE_AA,
            )
        writer.write(frame)

    writer.release()
    exe = get_ffmpeg_exe()
    subprocess.run(
        [
            exe,
            "-y",
            "-i",
            str(temp_avi),
            "-c:v",
            "libx264",
            "-preset",
            "ultrafast",
            "-pix_fmt",
            "yuv420p",
            str(out_mp4),
        ],
        check=True,
        capture_output=True,
        timeout=45,
    )
    temp_avi.unlink(missing_ok=True)
    return out_mp4


def generate_broll_for_clip(
    job_id: str,
    clip_id: str,
    segments: List[TranscriptSegment],
    clip_duration: float,
    broll_dir: Path,
    max_items: int = 2,
) -> List[BRollOverlay]:
    """Generate B-roll MP4 assets for a clip's key visual moments."""
    broll_dir.mkdir(parents=True, exist_ok=True)
    cues = extract_broll_cues(segments, clip_duration, max_items=max_items)
    items: List[BRollOverlay] = []

    for idx, (b_start, b_end, kw, snippet) in enumerate(cues, start=1):
        bid = f"{clip_id}_broll_{idx}_{uuid.uuid4().hex[:6]}"
        out_mp4 = broll_dir / f"{bid}.mp4"
        _render_kinetic_broll_clip(
            keyword=kw,
            caption=snippet,
            duration=max(1.5, b_end - b_start),
            size=(640, 360),
            out_mp4=out_mp4,
        )
        items.append(
            BRollOverlay(
                id=bid,
                start=b_start,
                end=b_end,
                keyword=kw,
                caption=snippet,
                media_path=str(out_mp4),
                media_url=f"/api/jobs/{job_id}/media/broll/{out_mp4.name}",
                mode="pip",
            )
        )
    return items
