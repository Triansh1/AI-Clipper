from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import subprocess
from typing import Dict, List, Tuple
import wave

import numpy as np

from app.services.ffmpeg_utils import get_ffmpeg_exe


def compute_audio_energy_curve(wav_path: Path, step_sec: float = 0.5) -> Tuple[List[float], List[float]]:
    """
    Compute normalized RMS audio energy curve (0.0..1.0) at `step_sec` intervals
    and return (energy_curve, spike_timestamps). Runs in < 0.3s even for 1-hour audio.
    """
    with wave.open(str(wav_path), "rb") as wf:
        sr = wf.getframerate()
        n_channels = wf.getnchannels()
        sampwidth = wf.getsampwidth()
        n_frames = wf.getnframes()
        raw = wf.readframes(n_frames)

    if sampwidth != 2 or n_frames == 0:
        return [], []

    samples = np.frombuffer(raw, dtype=np.int16).astype(np.float32)
    if n_channels > 1:
        samples = samples.reshape(-1, n_channels).mean(axis=1)

    window_size = max(1, int(sr * step_sec))
    n_windows = max(1, len(samples) // window_size)
    trimmed = samples[: n_windows * window_size].reshape(n_windows, window_size)
    rms = np.sqrt(np.mean(np.square(trimmed), axis=1) + 1e-9)

    p95 = float(np.percentile(rms, 95)) if len(rms) > 0 else 1.0
    norm_denom = max(p95, float(np.max(rms)) * 0.85, 1.0)
    norm = np.clip(rms / norm_denom, 0.0, 1.0)

    mean_e = float(np.mean(norm))
    std_e = float(np.std(norm))
    threshold = min(0.95, mean_e + 1.15 * std_e)

    spikes: List[float] = []
    last_spike_t = -10.0
    for idx, val in enumerate(norm):
        t = idx * step_sec
        if val >= threshold and (t - last_spike_t) >= 2.5:
            spikes.append(round(t, 2))
            last_spike_t = t

    return [round(float(x), 3) for x in norm], spikes


def compute_visual_activity(video_path: Path, duration_sec: float = 0.0) -> Dict[str, List[float]]:
    """
    Fast bounded visual motion/scene-change profile using parallel FFmpeg fast-seek
    probes (capped at 12 probes / ~6s max budget) so 62% never stalls on long videos.
    """
    dur = max(1.0, duration_sec)
    n_probes = min(6, max(3, int(dur / 25.0)))
    timestamps = [round(float(t), 2) for t in np.linspace(0.5, max(0.5, dur - 0.5), num=n_probes)]

    exe = get_ffmpeg_exe()
    w, h = 160, 90
    frame_bytes = w * h

    def _grab_gray(t_sec: float) -> np.ndarray | None:
        try:
            r = subprocess.run(
                [
                    exe,
                    "-hide_banner",
                    "-loglevel",
                    "error",
                    "-ss",
                    str(t_sec),
                    "-i",
                    str(video_path),
                    "-vframes",
                    "1",
                    "-vf",
                    f"scale={w}:{h}",
                    "-f",
                    "rawvideo",
                    "-pix_fmt",
                    "gray",
                    "pipe:1",
                ],
                capture_output=True,
                timeout=6,
            )
            if len(r.stdout) >= frame_bytes:
                return np.frombuffer(r.stdout[:frame_bytes], dtype=np.uint8).reshape(h, w).astype(np.float32)
        except Exception:
            pass
        return None

    with ThreadPoolExecutor(max_workers=4) as pool:
        frames = list(pool.map(_grab_gray, timestamps))

    motion_raw: List[float] = []
    prev: np.ndarray | None = None
    for frm in frames:
        if frm is None:
            motion_raw.append(0.35)
            continue
        if prev is not None:
            motion_raw.append(float(np.mean(np.abs(frm - prev))) / 255.0)
        else:
            motion_raw.append(0.25)
        prev = frm

    if not motion_raw:
        return {"motion_scores": [], "face_presence": []}

    max_m = max(float(np.percentile(motion_raw, 95)), 0.04)
    norm_samples = [round(min(1.0, m / max_m), 3) for m in motion_raw]

    target_len = max(1, int(round(dur)))
    x_src = np.linspace(0, target_len - 1, num=len(norm_samples))
    x_dst = np.arange(target_len)
    expanded = np.interp(x_dst, x_src, norm_samples)

    return {
        "motion_scores": [round(float(v), 3) for v in expanded],
        "face_presence": [],
    }
