from __future__ import annotations

import json
import os
import shutil
import subprocess
from pathlib import Path
from typing import Dict, List, Optional, Tuple

from app.models import BRollOverlay


def get_ffmpeg_exe() -> str:
    """Resolve FFmpeg binary: prefer system PATH, fallback to imageio-ffmpeg bundled binary."""
    sys_ffmpeg = shutil.which("ffmpeg")
    if sys_ffmpeg:
        return sys_ffmpeg
    try:
        import imageio_ffmpeg
        return imageio_ffmpeg.get_ffmpeg_exe()
    except Exception as exc:
        raise RuntimeError("FFmpeg not found in PATH and imageio-ffmpeg is unavailable.") from exc


def get_ytdlp_ffmpeg_location() -> str:
    """
    yt-dlp requires the executable to be named literally `ffmpeg.exe` (Windows) or `ffmpeg`.
    Materialize a cached `ffmpeg.exe` copy inside backend/data/bin when using imageio-ffmpeg.
    """
    sys_ffmpeg = shutil.which("ffmpeg")
    if sys_ffmpeg:
        return sys_ffmpeg

    src = Path(get_ffmpeg_exe())
    if src.name.lower() in ("ffmpeg.exe", "ffmpeg"):
        return str(src)

    from app.config import settings

    bin_dir = settings.data_path / "bin"
    bin_dir.mkdir(parents=True, exist_ok=True)
    target = bin_dir / ("ffmpeg.exe" if os.name == "nt" else "ffmpeg")
    if not target.exists() or target.stat().st_size != src.stat().st_size:
        shutil.copy2(src, target)
    return str(target)


def get_ffprobe_exe() -> Optional[str]:
    sys_ffprobe = shutil.which("ffprobe")
    if sys_ffprobe:
        return sys_ffprobe
    ffmpeg_path = Path(get_ffmpeg_exe())
    candidate = ffmpeg_path.with_name(ffmpeg_path.name.replace("ffmpeg", "ffprobe"))
    if candidate.exists():
        return str(candidate)
    return None


def check_ffmpeg_capabilities() -> Tuple[bool, bool]:
    """Return (ffmpeg_available, has_libass_filter)."""
    try:
        exe = get_ffmpeg_exe()
    except Exception:
        return False, False
    try:
        res = subprocess.run(
            [exe, "-hide_banner", "-filters"],
            capture_output=True,
            text=True,
            timeout=10,
        )
        out = (res.stdout or "") + (res.stderr or "")
        has_ass = (" ass " in out) or (" subtitles " in out)
        return True, has_ass
    except Exception:
        return True, False


def probe_video(video_path: Path) -> Dict[str, float]:
    """Extract duration, width, height, fps using ffprobe or OpenCV fallback."""
    ffprobe = get_ffprobe_exe()
    if ffprobe:
        try:
            cmd = [
                ffprobe,
                "-v",
                "quiet",
                "-print_format",
                "json",
                "-show_format",
                "-show_streams",
                str(video_path),
            ]
            res = subprocess.run(cmd, capture_output=True, text=True, timeout=20)
            if res.returncode == 0 and res.stdout:
                data = json.loads(res.stdout)
                vstream = next(
                    (s for s in data.get("streams", []) if s.get("codec_type") == "video"),
                    {},
                )
                duration = float(data.get("format", {}).get("duration") or vstream.get("duration") or 0.0)
                width = int(vstream.get("width") or 1920)
                height = int(vstream.get("height") or 1080)
                fps_raw = vstream.get("r_frame_rate") or "30/1"
                if "/" in fps_raw:
                    num, den = fps_raw.split("/", 1)
                    fps = float(num) / max(float(den), 1.0)
                else:
                    fps = float(fps_raw)
                return {"duration": duration, "width": width, "height": height, "fps": fps}
        except Exception:
            pass

    import cv2

    cap = cv2.VideoCapture(str(video_path))
    try:
        fps = float(cap.get(cv2.CAP_PROP_FPS) or 30.0)
        frames = float(cap.get(cv2.CAP_PROP_FRAME_COUNT) or 0.0)
        width = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH) or 1920)
        height = int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT) or 1080)
        duration = frames / fps if fps > 0 else 0.0
        return {"duration": duration, "width": width, "height": height, "fps": fps}
    finally:
        cap.release()


_AUDIO_STREAM_CACHE: Dict[Tuple[str, int], bool] = {}


def has_audio_stream(video_path: Path) -> bool:
    try:
        key = (str(video_path.resolve()), video_path.stat().st_mtime_ns)
        if key in _AUDIO_STREAM_CACHE:
            return _AUDIO_STREAM_CACHE[key]
    except Exception:
        key = None
    exe = get_ffmpeg_exe()
    res = subprocess.run(
        [exe, "-hide_banner", "-i", str(video_path)],
        capture_output=True,
        text=True,
        timeout=15,
    )
    has_a = "Audio:" in (res.stderr or "")
    if key is not None:
        _AUDIO_STREAM_CACHE[key] = has_a
    return has_a


def extract_audio_wav(video_path: Path, wav_path: Path, sample_rate: int = 16000) -> Path:
    """Extract mono 16kHz WAV for Whisper transcription & audio energy analysis."""
    exe = get_ffmpeg_exe()
    cmd = [
        exe,
        "-y",
        "-i",
        str(video_path),
        "-vn",
        "-acodec",
        "pcm_s16le",
        "-ar",
        str(sample_rate),
        "-ac",
        "1",
        str(wav_path),
    ]
    res = subprocess.run(cmd, capture_output=True, text=True, timeout=300)
    if res.returncode != 0:
        raise RuntimeError(f"FFmpeg audio extraction failed: {res.stderr[-600:]}")
    return wav_path


def _escape_ffmpeg_filter_path(p: Path) -> str:
    s = str(p.resolve()).replace("\\", "/")
    if len(s) >= 2 and s[1] == ":":
        s = s[0] + "\\:" + s[2:]
    return s.replace("'", "\\'")


def _build_punch_zoom_expr(peak_times: Optional[List[float]] = None) -> str:
    """Smooth AI beat-synced zoom factor combining opening hook pulse + up to 2 audio climax pulses."""
    terms = ["0.065*sin(min(1,max(0,(t-0.15)/1.7))*PI)"]
    for pt in (peak_times or [])[:2]:
        if pt >= 2.5:
            terms.append(f"0.055*sin(min(1,max(0,(t-{pt:.2f})/1.5))*PI)")
    return "1+" + "+".join(terms)


def render_clip_ffmpeg(
    source_video: Path,
    output_video: Path,
    thumbnail_path: Path,
    start: float,
    end: float,
    target_size: Tuple[int, int],
    crop_rects: Optional[List[Tuple[float, int, int, int, int]]] = None,
    blur_fill: bool = False,
    ass_subtitle_path: Optional[Path] = None,
    keep_ranges: Optional[List[Tuple[float, float]]] = None,
    broll_items: Optional[List[BRollOverlay]] = None,
    dubbed_audio_path: Optional[Path] = None,
    smart_zoom: bool = True,
    split_layout: Optional[Dict[str, object]] = None,
    hook_banner_path: Optional[Path] = None,
    peak_times: Optional[List[float]] = None,
    fast_preset: str = "veryfast",
) -> None:
    """
    Render an HD MP4 clip with:
    - Exact start/end cut + optional text-based editing `keep_ranges` splice cuts
    - Dynamic speaker-tracked crop expression OR center-fit blur-fill
    - Optional AI B-roll PiP / cutaway overlays
    - Optional burned-in animated ASS subtitles + brand watermark
    - Optional AI-dubbed multilingual voiceover mixing
    """
    exe = get_ffmpeg_exe()
    duration = max(1.0, end - start)
    out_w, out_h = target_size
    src_has_audio = has_audio_stream(source_video)

    inputs: List[str] = [
        "-ss",
        f"{start:.3f}",
        "-t",
        f"{duration:.3f}",
        "-i",
        str(source_video),
    ]

    valid_broll: List[BRollOverlay] = []
    if broll_items:
        for b in broll_items:
            bp = Path(b.media_path) if b.media_path else None
            if bp and bp.exists():
                valid_broll.append(b)
                inputs.extend(["-stream_loop", "-1", "-i", str(bp)])

    dub_input_idx: Optional[int] = None
    if dubbed_audio_path and dubbed_audio_path.exists():
        dub_input_idx = 1 + len(valid_broll)
        inputs.extend(["-i", str(dubbed_audio_path)])

    hook_input_idx: Optional[int] = None
    if hook_banner_path and hook_banner_path.exists():
        hook_input_idx = 1 + len(valid_broll) + (1 if dub_input_idx is not None else 0)
        inputs.extend(["-loop", "1", "-t", "4.3", "-i", str(hook_banner_path)])

    chains: List[str] = []

    # 1. Base framing / cropping / Split Speaker+Gameplay / Wide Split+Blur / Centered Gaming
    if split_layout:
        cx, cy, cw, ch = split_layout["top_rect"]  # type: ignore
        gx, gy, gw, gh = split_layout["bot_rect"]  # type: ignore
        top_w = int(split_layout.get("top_w", out_w))  # type: ignore
        top_h = int(split_layout["top_h"])  # type: ignore
        bot_w = int(split_layout.get("bot_w", out_w))  # type: ignore
        bot_h = int(split_layout["bot_h"])  # type: ignore
        stack_y = int(split_layout.get("stack_y", max(0, int(out_h * 0.112))))  # type: ignore
        mode_str = str(split_layout.get("mode", "split_gameplay"))
        zoom_expr = _build_punch_zoom_expr(peak_times)

        bg_w = max(160, (out_w // 4) - ((out_w // 4) % 2))
        bg_h = max(160, (out_h // 4) - ((out_h // 4) % 2))

        if mode_str == "dual_cam_split":
            # 2 Face Cams side-by-side on top + Large Gameplay cleanly below over 1/4-res blurred bg
            lx, ly, lw, lh = split_layout["left_rect"]  # type: ignore
            rx, ry, rw, rh = split_layout["right_rect"]  # type: ignore
            half_w = int(split_layout.get("half_w", out_w // 2))  # type: ignore
            chains.append("[0:v]fps=30,split=4[vsp_bg][vsp_l][vsp_r][vsp_bot]")
            chains.append(
                f"[vsp_bg]scale={bg_w}:{bg_h}:force_original_aspect_ratio=increase:flags=fast_bilinear,"
                f"crop={bg_w}:{bg_h},boxblur=7:2,scale={out_w}:{out_h}:flags=fast_bilinear,"
                f"eq=brightness=-0.08:saturation=1.08[vbg]"
            )
            chains.append(
                f"[vsp_l]crop=w={lw}:h={lh}:x={lx}:y={ly},scale={half_w}:{top_h}:flags=fast_bilinear,setsar=1,"
                f"eq=contrast=1.04:saturation=1.08,drawbox=x={half_w - 2}:y=0:w=2:h={top_h}:color=0xFFFFFF@0.85:t=fill[vcam_l]"
            )
            chains.append(
                f"[vsp_r]crop=w={rw}:h={rh}:x={rx}:y={ry},scale={out_w - half_w}:{top_h}:flags=fast_bilinear,setsar=1,"
                f"eq=contrast=1.04:saturation=1.08,drawbox=x=0:y=0:w=2:h={top_h}:color=0xFFFFFF@0.85:t=fill[vcam_r]"
            )
            chains.append("[vcam_l][vcam_r]hstack=inputs=2[vtop_done]")
            chains.append(
                f"[vsp_bot]crop=w={gw}:h={gh}:x={gx}:y={gy},scale={bot_w}:{bot_h}:flags=fast_bilinear,setsar=1,"
                f"eq=contrast=1.05:saturation=1.12,drawbox=x=0:y=0:w={bot_w}:h=4:color=0xFFFFFF@0.9:t=fill[vbot_done]"
            )
            chains.append(f"[vbg][vtop_done]overlay=0:{stack_y}[vsplit1]")
            chains.append(f"[vsplit1][vbot_done]overlay=(W-w)/2:{stack_y + top_h}:shortest=1,setsar=1[vbase]")
        elif mode_str == "centered_gaming":
            # Pure gameplay (no webcam): decimate early to 30fps, large centered game over 1/4-res blur
            chains.append("[0:v]fps=30,split=2[vsp_bg][vsp_bot]")
            chains.append(
                f"[vsp_bg]scale={bg_w}:{bg_h}:force_original_aspect_ratio=increase:flags=fast_bilinear,"
                f"crop={bg_w}:{bg_h},boxblur=7:2,scale={out_w}:{out_h}:flags=fast_bilinear,"
                f"eq=brightness=-0.09:saturation=1.10[vbg]"
            )
            gp_chain = f"[vsp_bot]crop=w={gw}:h={gh}:x={gx}:y={gy},scale={bot_w}:{bot_h}:flags=fast_bilinear,setsar=1,eq=contrast=1.05:saturation=1.12"
            if smart_zoom:
                gp_chain += (
                    f",scale=w='trunc(max(iw,iw*({zoom_expr}))/2)*2':"
                    f"h='trunc(max(ih,ih*({zoom_expr}))/2)*2':eval=frame:flags=fast_bilinear,"
                    f"crop={bot_w}:{bot_h}:(iw-{bot_w})/2:(ih-{bot_h})/2"
                )
            chains.append(f"{gp_chain}[vbot_done]")
            chains.append(f"[vbg][vbot_done]overlay=(W-w)/2:{stack_y}:shortest=1,setsar=1[vbase]")
        else:
            is_wide = mode_str == "wide_split"
            chains.append("[0:v]fps=30,split=3[vsp_bg][vsp_top][vsp_bot]")
            chains.append(
                f"[vsp_bg]scale={bg_w}:{bg_h}:force_original_aspect_ratio=increase:flags=fast_bilinear,"
                f"crop={bg_w}:{bg_h},boxblur=7:2,scale={out_w}:{out_h}:flags=fast_bilinear,"
                f"eq=brightness=-0.08:saturation=1.08[vbg]"
            )

            cam_chain = f"[vsp_top]crop=w={cw}:h={ch}:x={cx}:y={cy},scale={top_w}:{top_h}:flags=fast_bilinear,setsar=1,eq=contrast=1.04:saturation=1.08"
            if smart_zoom:
                # Pulse-zoom ONLY the speaker's reaction cam on audio spikes so gameplay HUD stays crisp & fast!
                cam_chain += (
                    f",scale=w='trunc(max(iw,iw*({zoom_expr}))/2)*2':"
                    f"h='trunc(max(ih,ih*({zoom_expr}))/2)*2':eval=frame:flags=fast_bilinear,"
                    f"crop={top_w}:{top_h}:(iw-{top_w})/2:(ih-{top_h})/2"
                )
            chains.append(f"{cam_chain}[vtop_done]")

            if is_wide:
                top_y = stack_y + bot_h
                bot_y = stack_y
                chains.append(
                    f"[vsp_bot]crop=w={gw}:h={gh}:x={gx}:y={gy},scale={bot_w}:{bot_h}:flags=fast_bilinear,setsar=1,"
                    f"eq=contrast=1.05:saturation=1.12,drawbox=x=0:y={bot_h - 4}:w={bot_w}:h=4:color=0xFFFFFF@0.9:t=fill[vbot_done]"
                )
            else:
                top_y = stack_y
                bot_y = stack_y + top_h
                chains.append(
                    f"[vsp_bot]crop=w={gw}:h={gh}:x={gx}:y={gy},scale={bot_w}:{bot_h}:flags=fast_bilinear,setsar=1,"
                    f"eq=contrast=1.05:saturation=1.12,drawbox=x=0:y=0:w={bot_w}:h=4:color=0xFFFFFF@0.9:t=fill[vbot_done]"
                )

            chains.append(f"[vbg][vtop_done]overlay=(W-w)/2:{top_y}[vsplit1]")
            chains.append(f"[vsplit1][vbot_done]overlay=(W-w)/2:{bot_y}:shortest=1,setsar=1[vbase]")
    elif blur_fill:
        bg_w = max(160, (out_w // 4) - ((out_w // 4) % 2))
        bg_h = max(160, (out_h // 4) - ((out_h // 4) % 2))
        chains.append("[0:v]fps=30,split=2[vbf_bg][vbf_fg]")
        chains.append(
            f"[vbf_bg]scale={bg_w}:{bg_h}:force_original_aspect_ratio=increase:flags=fast_bilinear,"
            f"crop={bg_w}:{bg_h},boxblur=6:2,scale={out_w}:{out_h}:flags=fast_bilinear[bg]"
        )
        chains.append(
            f"[vbf_fg]scale={out_w}:{out_h}:force_original_aspect_ratio=decrease:flags=fast_bilinear[fg]"
        )
        chains.append("[bg][fg]overlay=(W-w)/2:(H-h)/2,setsar=1[vbase]")
    else:
        if crop_rects and len(crop_rects) > 0:
            crop_w = crop_rects[0][3]
            crop_h = crop_rects[0][4]
            if len(crop_rects) == 1:
                x_expr = str(crop_rects[0][1])
                y_expr = str(crop_rects[0][2])
            else:
                x_expr = _build_piecewise_expr([(r[0], r[1]) for r in crop_rects])
                y_expr = _build_piecewise_expr([(r[0], r[2]) for r in crop_rects])
            crop_filter = f"crop=w={crop_w}:h={crop_h}:x='{x_expr}':y='{y_expr}'"
        else:
            crop_filter = f"crop='min(iw,ih*{out_w}/{out_h})':'min(ih,iw*{out_h}/{out_w})'"
        chains.append(f"[0:v]fps=30,{crop_filter},scale={out_w}:{out_h}:flags=fast_bilinear,setsar=1[vbase]")

    cur_v = "[vbase]"
    cur_a: Optional[str] = "0:a" if src_has_audio else None

    # 1b. Smart Zoom punch-in on the opening 0.2s-2.8s hook (when not already applied in split layout)
    if smart_zoom and not split_layout:
        chains.append(
            f"{cur_v}scale=w='trunc(max(iw,iw*(1+0.11*sin(min(1,max(0,(t-0.2)/2.6))*PI)))/2)*2':"
            f"h='trunc(max(ih,ih*(1+0.11*sin(min(1,max(0,(t-0.2)/2.6))*PI)))/2)*2':eval=frame:flags=bilinear,"
            f"crop={out_w}:{out_h}:(iw-{out_w})/2:(ih-{out_h})/2[vzoom]"
        )
        cur_v = "[vzoom]"

    # 2. Text-based editing timeline cuts (physically remove deleted segments/words)
    if keep_ranges and len(keep_ranges) >= 1:
        n_segs = len(keep_ranges)
        if n_segs == 1:
            ks, ke = keep_ranges[0]
            chains.append(f"{cur_v}trim=start={ks:.3f}:end={ke:.3f},setpts=PTS-STARTPTS[vcut]")
            if cur_a:
                chains.append(f"[{cur_a}]atrim=start={ks:.3f}:end={ke:.3f},asetpts=PTS-STARTPTS[acut]")
                cur_a = "acut"
            cur_v = "[vcut]"
        else:
            v_splits = "".join(f"[vsp{i}]" for i in range(n_segs))
            chains.append(f"{cur_v}split={n_segs}{v_splits}")
            if cur_a:
                a_splits = "".join(f"[asp{i}]" for i in range(n_segs))
                chains.append(f"[{cur_a}]asplit={n_segs}{a_splits}")
            for idx, (ks, ke) in enumerate(keep_ranges):
                chains.append(f"[vsp{idx}]trim=start={ks:.3f}:end={ke:.3f},setpts=PTS-STARTPTS[vk{idx}]")
                if cur_a:
                    chains.append(f"[asp{idx}]atrim=start={ks:.3f}:end={ke:.3f},asetpts=PTS-STARTPTS[ak{idx}]")
            if cur_a:
                concat_inputs = "".join(f"[vk{i}][ak{i}]" for i in range(n_segs))
                chains.append(f"{concat_inputs}concat=n={n_segs}:v=1:a=1[vcut][acut]")
                cur_v = "[vcut]"
                cur_a = "acut"
            else:
                concat_inputs = "".join(f"[vk{i}]" for i in range(n_segs))
                chains.append(f"{concat_inputs}concat=n={n_segs}:v=1:a=0[vcut]")
                cur_v = "[vcut]"

    # 3. AI B-Roll overlays (PiP card or Fullscreen Cutaway)
    for idx, b in enumerate(valid_broll):
        in_idx = 1 + idx
        if b.mode == "cutaway":
            chains.append(
                f"[{in_idx}:v]scale={out_w}:{out_h}:force_original_aspect_ratio=increase,"
                f"crop={out_w}:{out_h},setpts=PTS-STARTPTS+{b.start:.2f}/TB[br{idx}]"
            )
            ox, oy = "0", "0"
        else:
            pip_w = max(240, int(round(out_w * 0.56)))
            pip_h = max(140, int(round(pip_w * 9 / 16)))
            chains.append(
                f"[{in_idx}:v]scale={pip_w}:{pip_h}:force_original_aspect_ratio=decrease,"
                f"setpts=PTS-STARTPTS+{b.start:.2f}/TB[br{idx}]"
            )
            ox = f"(W-w)/2"
            oy = f"{int(out_h * 0.12)}"
        next_v = f"[vbr{idx}]"
        chains.append(
            f"{cur_v}[br{idx}]overlay=x={ox}:y={oy}:enable='between(t,{b.start:.2f},{b.end:.2f})':eof_action=pass{next_v}"
        )
        cur_v = next_v

    # 3b. Opening Hook Title Banner (0.0s - 4.2s white rounded pill card)
    if hook_input_idx is not None:
        chains.append(
            f"{cur_v}[{hook_input_idx}:v]overlay=0:0:enable='between(t,0,4.2)':eof_action=pass[vhook]"
        )
        cur_v = "[vhook]"

    # 4. Burn-in animated ASS subtitles + optional brand watermark
    if ass_subtitle_path and ass_subtitle_path.exists():
        sub_escaped = _escape_ffmpeg_filter_path(ass_subtitle_path)
        chains.append(f"{cur_v}ass='{sub_escaped}'[vout]")
    else:
        chains.append(f"{cur_v}null[vout]")

    # 5. Audio routing + AI Multilingual Dubbing mix
    audio_map: List[str] = []
    if dub_input_idx is not None:
        if cur_a:
            src_a_ref = f"[{cur_a}]"
            chains.append(f"{src_a_ref}volume=0.14[aorig]")
            chains.append(f"[{dub_input_idx}:a]volume=1.15[adub]")
            chains.append("[aorig][adub]amix=inputs=2:duration=first:dropout_transition=2[aout]")
            audio_map = ["-map", "[aout]"]
        else:
            audio_map = ["-map", f"{dub_input_idx}:a"]
    elif cur_a:
        if cur_a == "0:a":
            audio_map = ["-map", "0:a?"]
        else:
            audio_map = ["-map", f"[{cur_a}]"]

    filter_complex = ";".join(chains)

    cmd = [
        exe,
        "-y",
        *inputs,
        "-filter_complex_threads",
        "4",
        "-filter_complex",
        filter_complex,
        "-map",
        "[vout]",
        *audio_map,
        "-threads",
        "4",
        "-r",
        "30",
        "-c:v",
        "libx264",
        "-preset",
        fast_preset,
        "-crf",
        "24",
        "-pix_fmt",
        "yuv420p",
        "-c:a",
        "aac",
        "-b:a",
        "160k",
        "-shortest",
        "-movflags",
        "+faststart",
        str(output_video),
    ]

    res = subprocess.run(cmd, capture_output=True, text=True, timeout=600)
    if res.returncode != 0:
        if ass_subtitle_path and "ass" in res.stderr.lower():
            return render_clip_ffmpeg(
                source_video=source_video,
                output_video=output_video,
                thumbnail_path=thumbnail_path,
                start=start,
                end=end,
                target_size=target_size,
                crop_rects=crop_rects,
                blur_fill=blur_fill,
                ass_subtitle_path=None,
                keep_ranges=keep_ranges,
                broll_items=broll_items,
                dubbed_audio_path=dubbed_audio_path,
                smart_zoom=smart_zoom,
                split_layout=split_layout,
                hook_banner_path=hook_banner_path,
                peak_times=peak_times,
                fast_preset=fast_preset,
            )
        raise RuntimeError(f"FFmpeg clip render failed: {res.stderr[-800:]}")

    thumb_t = min(1.2, duration * 0.25)
    subprocess.run(
        [
            exe,
            "-y",
            "-ss",
            f"{thumb_t:.2f}",
            "-i",
            str(output_video),
            "-vframes",
            "1",
            "-q:v",
            "3",
            str(thumbnail_path),
        ],
        capture_output=True,
        text=True,
        timeout=30,
    )


def _build_piecewise_expr(points: List[Tuple[float, int]]) -> str:
    if len(points) == 1:
        return str(points[0][1])

    if len(points) > 16:
        step = (len(points) - 1) / 15.0
        sampled = [points[round(i * step)] for i in range(16)]
    else:
        sampled = points

    expr = str(sampled[-1][1])
    for i in range(len(sampled) - 2, -1, -1):
        t0, v0 = sampled[i]
        t1, v1 = sampled[i + 1]
        dt = max(t1 - t0, 0.01)
        if v0 == v1:
            seg = str(v0)
        else:
            seg = f"({v0}+({v1}-{v0})*(t-{t0:.2f})/{dt:.2f})"
        expr = f"if(lt(t,{t1:.2f}),{seg},{expr})"
    return expr
