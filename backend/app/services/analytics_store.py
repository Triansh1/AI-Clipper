from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Dict, List

from app.config import settings
from app.models import ClipPerformance, ClipSegment


def _analytics_file() -> Path:
    return settings.data_path / "performance_analytics.json"


def _load_records() -> List[dict]:
    p = _analytics_file()
    if not p.exists():
        return []
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except Exception:
        return []


def _save_records(records: List[dict]) -> None:
    _analytics_file().write_text(json.dumps(records, indent=2), encoding="utf-8")


def record_clip_performance(
    job_id: str,
    clip: ClipSegment,
    perf: ClipPerformance,
) -> dict:
    """Persist clip engagement metrics & creator feedback for adaptive AI improvement."""
    records = _load_records()
    rec = {
        "job_id": job_id,
        "clip_id": clip.id,
        "title": clip.title,
        "category": clip.category,
        "duration": clip.duration,
        "viral_score": clip.scores.overall,
        "hook_strength": clip.scores.hook_strength,
        "views": perf.views,
        "likes": perf.likes,
        "shares": perf.shares,
        "avg_watch_pct": perf.avg_watch_pct,
        "feedback_rating": perf.feedback_rating,
        "notes": perf.notes,
        "updated_at": datetime.now(timezone.utc).isoformat(),
    }
    filtered = [r for r in records if not (r.get("job_id") == job_id and r.get("clip_id") == clip.id)]
    filtered.append(rec)
    _save_records(filtered)
    return rec


def get_learned_preferences() -> Dict[str, object]:
    """
    Derive feedback-based scoring boosts from prior rated/high-performing clips:
    - Upvoted clips (+1) or high watch-through (>= 70%) boost that category (+6 pts max)
    - Downvoted clips (-1) penalize that category (-6 pts max)
    """
    records = _load_records()
    cat_signals: Dict[str, float] = {}
    winner_durations: List[float] = []

    for r in records:
        cat = r.get("category") or "Highlight"
        rating = int(r.get("feedback_rating") or 0)
        watch_pct = float(r.get("avg_watch_pct") or 0.0)
        sig = float(rating * 3.0)
        if watch_pct >= 70.0:
            sig += 2.0
        elif 0 < watch_pct < 35.0:
            sig -= 1.5
        cat_signals[cat] = cat_signals.get(cat, 0.0) + sig
        if rating > 0 or watch_pct >= 70.0:
            winner_durations.append(float(r.get("duration") or 35.0))

    category_boosts = {
        cat: int(max(-8, min(8, round(val))))
        for cat, val in cat_signals.items()
        if abs(val) >= 0.5
    }
    preferred_dur = (
        round(sum(winner_durations) / len(winner_durations), 1)
        if winner_durations
        else 35.0
    )
    return {
        "category_boosts": category_boosts,
        "preferred_duration": preferred_dur,
        "rated_count": len(records),
    }


def get_analytics_summary(all_jobs: list) -> dict:
    """Aggregate clip performance, engagement, and feedback-learning metrics."""
    records = _load_records()
    total_clips = sum(len(j.clips) for j in all_jobs)
    scores = [c.scores.overall for j in all_jobs for c in j.clips]
    avg_viral = round(sum(scores) / len(scores), 1) if scores else 0.0

    total_views = sum(int(r.get("views") or 0) for r in records)
    total_likes = sum(int(r.get("likes") or 0) for r in records)
    total_shares = sum(int(r.get("shares") or 0) for r in records)
    watch_vals = [float(r["avg_watch_pct"]) for r in records if (r.get("avg_watch_pct") or 0) > 0]
    avg_watch = round(sum(watch_vals) / len(watch_vals), 1) if watch_vals else 0.0

    cat_counts: Dict[str, int] = {}
    for j in all_jobs:
        for c in j.clips:
            cat_counts[c.category] = cat_counts.get(c.category, 0) + 1

    learned = get_learned_preferences()
    return {
        "total_jobs": len(all_jobs),
        "total_clips": total_clips,
        "avg_viral_score": avg_viral,
        "tracked_clips": len(records),
        "total_views": total_views,
        "total_likes": total_likes,
        "total_shares": total_shares,
        "avg_watch_pct": avg_watch,
        "category_distribution": cat_counts,
        "learned_preferences": learned,
        "recent_records": list(reversed(records[-15:])),
    }
