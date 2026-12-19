from __future__ import annotations

import re
import shutil
from pathlib import Path
from typing import Callable, Dict, Optional, Tuple
from urllib.parse import parse_qs, urlparse

from app.models import VideoMetadata
from app.services.ffmpeg_utils import get_ytdlp_ffmpeg_location, probe_video


def _get_js_runtimes() -> Dict[str, Dict[str, str]]:
    node_path = shutil.which("node")
    return {"node": {"path": node_path}} if node_path else {}


def _extract_with_chrome_fallback(url: str, ydl_opts: Dict[str, object], download: bool) -> dict:
    """Try anonymous yt-dlp first; on auth/bot/403 errors fall back to Chrome's browser cookies."""
    import yt_dlp

    try:
        with yt_dlp.YoutubeDL(ydl_opts) as ydl:
            info = ydl.extract_info(url, download=download)
        if info:
            return info
    except Exception as primary_err:
        err_lower = str(primary_err).lower()
        retry_hints = ("sign in", "bot", "403", "cookies", "age", "login", "unavailable", "forbidden")
        if any(h in err_lower for h in retry_hints):
            try:
                chrome_opts = dict(ydl_opts)
                chrome_opts["cookiesfrombrowser"] = ("chrome",)
                with yt_dlp.YoutubeDL(chrome_opts) as ydl:
                    info = ydl.extract_info(url, download=download)
                if info:
                    return info
            except Exception:
                pass
        raise primary_err
    raise RuntimeError("Unable to retrieve YouTube video information.")


YOUTUBE_REGEX = re.compile(
    r"^(https?://)?(www\.|m\.|music\.)?(youtube\.com|youtu\.be)/.+$",
    re.IGNORECASE,
)


def extract_youtube_video_id(url: str) -> str:
    url = url.strip()
    if not YOUTUBE_REGEX.match(url):
        raise ValueError("Please enter a valid YouTube video URL (youtube.com or youtu.be).")

    parsed = urlparse(url)
    host = (parsed.netloc or "").lower()

    if "youtu.be" in host:
        vid = parsed.path.strip("/").split("/")[0]
        if vid:
            return vid

    if "youtube.com" in host:
        if parsed.path.startswith("/watch"):
            qs = parse_qs(parsed.query)
            if "v" in qs and qs["v"]:
                return qs["v"][0]
        for prefix in ("/shorts/", "/embed/", "/live/", "/v/"):
            if parsed.path.startswith(prefix):
                vid = parsed.path[len(prefix):].split("/")[0]
                if vid:
                    return vid

    raise ValueError("Could not extract a valid YouTube video ID from the provided URL.")


def fetch_youtube_metadata(url: str) -> VideoMetadata:
    import yt_dlp

    video_id = extract_youtube_video_id(url)
    ydl_opts = {
        "quiet": True,
        "no_warnings": True,
        "skip_download": True,
        "noplaylist": True,
        "js_runtimes": _get_js_runtimes(),
    }
    info = _extract_with_chrome_fallback(url, ydl_opts, download=False)

    if not info:
        raise RuntimeError("Unable to retrieve metadata for this YouTube video.")

    if info.get("is_live"):
        raise ValueError("Live streams are not supported yet. Please use a finished VOD or video.")

    duration = float(info.get("duration") or 0.0)
    if duration > 7200:
        raise ValueError("Videos longer than 2 hours are capped to keep processing fast.")

    license_str = info.get("license") or ""
    channel = info.get("uploader") or info.get("channel") or "YouTube Creator"
    license_note = (
        f"Source license: {license_str}. " if license_str else ""
    ) + f"Credit original creator ({channel}). Only clip content you own or have permission / fair-use rights to transform."

    return VideoMetadata(
        video_id=info.get("id") or video_id,
        source_type="youtube",
        source_url=info.get("webpage_url") or url,
        title=info.get("title") or "Untitled YouTube Video",
        channel=channel,
        duration=duration,
        width=int(info.get("width") or 1920),
        height=int(info.get("height") or 1080),
        fps=float(info.get("fps") or 30.0),
        thumbnail=info.get("thumbnail") or f"https://i.ytimg.com/vi/{video_id}/hqdefault.jpg",
        view_count=info.get("view_count"),
        upload_date=info.get("upload_date"),
        license_note=license_note,
    )


def download_youtube_video(
    url: str,
    dest_dir: Path,
    progress_cb: Optional[Callable[[int, str], None]] = None,
) -> Tuple[Path, VideoMetadata]:
    """
    Download up to 1080p MP4 (prefer H.264/AAC for universal editing compatibility)
    using yt-dlp + bundled/system FFmpeg.
    """
    import yt_dlp

    dest_dir.mkdir(parents=True, exist_ok=True)
    ffmpeg_location = get_ytdlp_ffmpeg_location()
    out_template = str(dest_dir / "source.%(ext)s")

    def hook(d: dict) -> None:
        if not progress_cb:
            return
        status = d.get("status")
        if status == "downloading":
            total = d.get("total_bytes") or d.get("total_bytes_estimate") or 0
            downloaded = d.get("downloaded_bytes") or 0
            if total > 0:
                pct = int(min(99, (downloaded / total) * 100))
                progress_cb(pct, f"Downloading video stream ({pct}%)...")
        elif status == "finished":
            progress_cb(100, "Merging HD video and audio tracks...")

    ydl_opts = {
        "format": (
            "bestvideo[height<=1080][vcodec^=avc1]+bestaudio[ext=m4a]/"
            "bestvideo[height<=720][vcodec^=avc1]+bestaudio[ext=m4a]/"
            "bestvideo[height<=1080][ext=mp4]+bestaudio[ext=m4a]/"
            "bestvideo[height<=1080]+bestaudio/"
            "best[height<=1080][ext=mp4]/best"
        ),
        "merge_output_format": "mp4",
        "outtmpl": out_template,
        "ffmpeg_location": ffmpeg_location,
        "js_runtimes": _get_js_runtimes(),
        "noplaylist": True,
        "retries": 3,
        "fragment_retries": 3,
        "quiet": True,
        "no_warnings": True,
        "progress_hooks": [hook],
    }

    info = _extract_with_chrome_fallback(url, ydl_opts, download=True)

    # Locate downloaded mp4
    candidates = sorted(dest_dir.glob("source.*"), key=lambda p: p.stat().st_size, reverse=True)
    video_path = next((p for p in candidates if p.suffix.lower() in {".mp4", ".mkv", ".webm"}), None)
    if not video_path or not video_path.exists():
        raise RuntimeError("Video download completed but output file could not be located.")

    probe = probe_video(video_path)
    video_id = info.get("id") or extract_youtube_video_id(url)
    channel = info.get("uploader") or info.get("channel") or "YouTube Creator"
    license_str = info.get("license") or ""
    license_note = (
        f"Source license: {license_str}. " if license_str else ""
    ) + f"Credit original creator ({channel}). Only clip content you own or have permission / fair-use rights to transform."

    meta = VideoMetadata(
        video_id=video_id,
        source_type="youtube",
        source_url=info.get("webpage_url") or url,
        title=info.get("title") or "Untitled YouTube Video",
        channel=channel,
        duration=probe["duration"] or float(info.get("duration") or 0.0),
        width=int(probe["width"]),
        height=int(probe["height"]),
        fps=float(probe["fps"]),
        thumbnail=info.get("thumbnail") or f"https://i.ytimg.com/vi/{video_id}/hqdefault.jpg",
        view_count=info.get("view_count"),
        upload_date=info.get("upload_date"),
        license_note=license_note,
    )
    return video_path, meta
