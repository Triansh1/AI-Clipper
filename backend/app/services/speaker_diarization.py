from __future__ import annotations

import wave
from pathlib import Path
from typing import Dict, List, Tuple

import cv2
import numpy as np

from app.models import TranscriptSegment
from app.services.face_detector import create_face_detector, detect_faces_bgr


FUNNY_CUES = {"haha", "hilarious", "funny", "joke", "laugh", "awkward", "lmao", "roast", "ridiculous"}
EXCITED_CUES = {"amazing", "insane", "crazy", "unbelievable", "incredible", "wow", "breakthrough", "viral", "huge"}
TENSE_CUES = {"mistake", "warning", "danger", "scary", "disaster", "broken", "fail", "problem", "never", "stop"}
SURPRISED_CUES = {"wait", "what", "plot twist", "actually", "nobody", "turns out", "shocked", "wtf"}


def _classify_segment_emotion(text: str, rms_level: float, centroid: float) -> str:
    lower = text.lower()
    if any(k in lower for k in FUNNY_CUES):
        return "Funny / Amused"
    if any(k in lower for k in SURPRISED_CUES) or ("?!" in text):
        return "Surprised"
    if any(k in lower for k in TENSE_CUES):
        return "Urgent / Tense"
    if any(k in lower for k in EXCITED_CUES) or (rms_level > 0.68 and centroid > 1450):
        return "Excited"
    if "?" in text:
        return "Curious"
    if rms_level > 0.45:
        return "Passionate"
    return "Calm"


def assign_speakers_to_transcript(
    segments: List[TranscriptSegment],
    wav_path: Path,
    video_path: Path | None = None,
    max_speakers: int = 4,
) -> Tuple[List[TranscriptSegment], List[str], List[str]]:
    """
    Identify distinct speakers and vocal/lexical emotions for each segment.
    Returns (attributed_segments, unique_speakers, unique_emotions).
    """
    if not segments:
        return segments, [], []

    samples = np.array([], dtype=np.float32)
    sr = 16000
    if wav_path.exists():
        try:
            with wave.open(str(wav_path), "rb") as wf:
                sr = wf.getframerate()
                raw = wf.readframes(wf.getnframes())
                if wf.getsampwidth() == 2 and raw:
                    arr = np.frombuffer(raw, dtype=np.int16).astype(np.float32)
                    if wf.getnchannels() > 1:
                        arr = arr.reshape(-1, wf.getnchannels()).mean(axis=1)
                    samples = arr
        except Exception:
            samples = np.array([], dtype=np.float32)

    face_x_by_seg: Dict[int, float] = {}
    if video_path and video_path.exists() and len(segments) <= 60:
        cap = cv2.VideoCapture(str(video_path))
        if cap.isOpened():
            detector = create_face_detector((320, 180))
            for seg in segments[::3]:
                mid_t = (seg.start + seg.end) * 0.5
                cap.set(cv2.CAP_PROP_POS_MSEC, mid_t * 1000.0)
                ok, frame = cap.read()
                if ok and frame is not None:
                    small = cv2.resize(frame, (320, 180))
                    faces = detect_faces_bgr(detector, small)
                    if len(faces) >= 1:
                        largest = max(faces, key=lambda f: f[2] * f[3])
                        face_x_by_seg[seg.id] = (largest[0] + largest[2] * 0.5) / 320.0
            cap.release()

    centroids: List[float] = []
    rms_values: List[float] = []
    max_rms = 1.0
    for seg in segments:
        if len(samples) > 0:
            i0 = max(0, int(seg.start * sr))
            i1 = min(len(samples), max(i0 + 256, int(seg.end * sr)))
            chunk = samples[i0:i1]
            if len(chunk) >= 256:
                rms_val = float(np.sqrt(np.mean(np.square(chunk)) + 1e-9))
                rms_values.append(rms_val)
                max_rms = max(max_rms, rms_val)
                spec = np.abs(np.fft.rfft(chunk[: min(len(chunk), sr * 3)]))
                freqs = np.fft.rfftfreq(min(len(chunk), sr * 3), 1.0 / sr)
                denom = float(np.sum(spec)) + 1e-6
                centroids.append(float(np.sum(freqs * spec) / denom))
                continue
        rms_values.append(0.4)
        centroids.append(1200.0)

    speaker_profiles: List[Dict[str, float]] = []
    assigned: List[TranscriptSegment] = []
    prev_end = 0.0
    prev_speaker_idx = 0

    for idx, seg in enumerate(segments):
        c = centroids[idx]
        norm_rms = min(1.0, rms_values[idx] / max(max_rms, 1.0))
        emotion = _classify_segment_emotion(seg.text, norm_rms, c)
        fx = face_x_by_seg.get(seg.id, -1.0)
        gap = max(0.0, seg.start - prev_end)

        if not speaker_profiles:
            speaker_profiles.append({"centroid": c, "face_x": fx, "count": 1.0})
            sp_idx = 0
        else:
            best_idx = prev_speaker_idx
            best_dist = 1e9
            for s_i, prof in enumerate(speaker_profiles):
                c_dist = abs(c - prof["centroid"]) / 420.0
                x_dist = (
                    abs(fx - prof["face_x"]) * 3.5
                    if fx >= 0 and prof["face_x"] >= 0
                    else 0.0
                )
                turn_penalty = 0.0 if gap >= 0.55 or s_i == prev_speaker_idx else 0.45
                dist = c_dist + x_dist + turn_penalty
                if dist < best_dist:
                    best_dist = dist
                    best_idx = s_i

            if best_dist > 1.25 and len(speaker_profiles) < max_speakers and gap >= 0.35:
                speaker_profiles.append({"centroid": c, "face_x": fx, "count": 1.0})
                sp_idx = len(speaker_profiles) - 1
            else:
                sp_idx = best_idx
                prof = speaker_profiles[sp_idx]
                cnt = prof["count"] + 1.0
                prof["centroid"] = (prof["centroid"] * prof["count"] + c) / cnt
                if fx >= 0:
                    prof["face_x"] = fx if prof["face_x"] < 0 else (prof["face_x"] * 0.7 + fx * 0.3)
                prof["count"] = cnt

        prev_end = seg.end
        prev_speaker_idx = sp_idx
        assigned.append(
            seg.model_copy(update={"speaker": f"Speaker {sp_idx + 1}", "emotion": emotion})
        )

    unique_speakers = sorted(
        list({s.speaker for s in assigned}),
        key=lambda x: int(x.split()[-1]) if x.split()[-1].isdigit() else 99,
    )
    unique_emotions = sorted(list({s.emotion for s in assigned if s.emotion}))
    return assigned, unique_speakers, unique_emotions
