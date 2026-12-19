from __future__ import annotations

import json
import threading
import time
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Dict, List

import httpx

from app.config import settings
from app.models import ClipSegment, SchedulePostRequest, ScheduledPost


PLATFORM_EXPORT_PRESETS: Dict[str, Dict[str, object]] = {
    "tiktok_hd": {
        "label": "TikTok HD (9:16 • 60s)",
        "platform": "tiktok",
        "aspect_ratio": "9:16",
        "max_duration": 60,
        "recommended_fps": 30,
    },
    "ig_reels": {
        "label": "Instagram Reels (9:16 • 90s)",
        "platform": "reels",
        "aspect_ratio": "9:16",
        "max_duration": 90,
        "recommended_fps": 30,
    },
    "yt_shorts": {
        "label": "YouTube Shorts (9:16 • 60s)",
        "platform": "shorts",
        "aspect_ratio": "9:16",
        "max_duration": 60,
        "recommended_fps": 30,
    },
    "linkedin_square": {
        "label": "LinkedIn / IG Feed (1:1 • 90s)",
        "platform": "linkedin",
        "aspect_ratio": "1:1",
        "max_duration": 90,
        "recommended_fps": 30,
    },
    "youtube_landscape": {
        "label": "YouTube / X Highlight (16:9)",
        "platform": "webhook",
        "aspect_ratio": "16:9",
        "max_duration": 120,
        "recommended_fps": 30,
    },
}

_LOCK = threading.Lock()
_SCHEDULER_STARTED = False


def _sched_file() -> Path:
    return settings.data_path / "scheduled_posts.json"


def list_scheduled_posts() -> List[ScheduledPost]:
    with _LOCK:
        p = _sched_file()
        if not p.exists():
            return []
        try:
            raw = json.loads(p.read_text(encoding="utf-8"))
            posts = [ScheduledPost.model_validate(item) for item in raw]
            posts.sort(key=lambda x: x.scheduled_at)
            return posts
        except Exception:
            return []


def _save_posts(posts: List[ScheduledPost]) -> None:
    with _LOCK:
        _sched_file().write_text(
            json.dumps([p.model_dump() for p in posts], indent=2),
            encoding="utf-8",
        )


def create_scheduled_post(req: SchedulePostRequest, clip: ClipSegment) -> ScheduledPost:
    post = ScheduledPost(
        id=f"post_{uuid.uuid4().hex[:8]}",
        job_id=req.job_id,
        clip_id=req.clip_id,
        clip_title=req.title or clip.title,
        platform=req.platform,
        export_preset=req.export_preset,
        scheduled_at=req.scheduled_at,
        status="scheduled",
        title=req.title or clip.title,
        caption=req.caption or clip.platform_metadata.tiktok_caption,
        hashtags=req.hashtags or clip.platform_metadata.hashtags,
        webhook_url=req.webhook_url.strip(),
        created_at=datetime.now(timezone.utc).isoformat(),
        result_message="Queued for scheduled dispatch.",
    )
    posts = list_scheduled_posts()
    posts.append(post)
    _save_posts(posts)
    return post


def delete_scheduled_post(post_id: str) -> List[ScheduledPost]:
    posts = [p for p in list_scheduled_posts() if p.id != post_id]
    _save_posts(posts)
    return posts


def process_due_scheduled_posts() -> None:
    posts = list_scheduled_posts()
    if not posts:
        return
    now = datetime.now(timezone.utc)
    changed = False

    updated: List[ScheduledPost] = []
    for p in posts:
        if p.status != "scheduled":
            updated.append(p)
            continue
        try:
            dt = datetime.fromisoformat(p.scheduled_at.replace("Z", "+00:00"))
            if dt.tzinfo is None:
                dt = dt.replace(tzinfo=timezone.utc)
        except Exception:
            updated.append(p)
            continue

        if dt <= now:
            changed = True
            if p.webhook_url:
                try:
                    r = httpx.post(
                        p.webhook_url,
                        json={
                            "job_id": p.job_id,
                            "clip_id": p.clip_id,
                            "platform": p.platform,
                            "export_preset": p.export_preset,
                            "title": p.title,
                            "caption": p.caption,
                            "hashtags": p.hashtags,
                            "download_path": f"/api/jobs/{p.job_id}/clips/{p.clip_id}/download",
                        },
                        timeout=10.0,
                    )
                    ok = 200 <= r.status_code < 300
                    updated.append(
                        p.model_copy(
                            update={
                                "status": "published" if ok else "failed",
                                "result_message": f"Webhook HTTP {r.status_code}",
                            }
                        )
                    )
                except Exception as err:
                    updated.append(
                        p.model_copy(update={"status": "failed", "result_message": str(err)[:120]})
                    )
            else:
                updated.append(
                    p.model_copy(
                        update={
                            "status": "ready",
                            "result_message": "Due time reached — ready for direct upload.",
                        }
                    )
                )
        else:
            updated.append(p)

    if changed:
        _save_posts(updated)


def start_scheduler_loop() -> None:
    global _SCHEDULER_STARTED
    if _SCHEDULER_STARTED:
        return
    _SCHEDULER_STARTED = True

    def _worker() -> None:
        while True:
            try:
                process_due_scheduled_posts()
            except Exception:
                pass
            time.sleep(15)

    t = threading.Thread(target=_worker, daemon=True, name="post-scheduler")
    t.start()
