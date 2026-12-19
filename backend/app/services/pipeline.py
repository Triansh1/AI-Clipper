from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timezone
from pathlib import Path
import threading
import uuid
from typing import Dict, List, Optional

from app.config import load_runtime_secrets, settings
from app.models import (
    AspectRatio,
    ClipSegment,
    ClipUpdateRequest,
    ContentTemplate,
    CreateJobRequest,
    JobResponse,
    JobStage,
    ReframeMode,
    SubtitleStyle,
    TranslateDubRequest,
    VideoMetadata,
)
from app.services.ai_analyzer import _slice_transcript_for_clip, analyze_viral_moments
from app.services.audio_vision import compute_audio_energy_curve, compute_visual_activity
from app.services.brand_store import get_brand_template
from app.services.broll import generate_broll_for_clip
from app.services.ffmpeg_utils import extract_audio_wav, probe_video, render_clip_ffmpeg
from app.services.hook_banner import generate_hook_banner_png
from app.services.reframer import compute_crop_trajectory, get_target_dimensions
from app.services.speaker_diarization import assign_speakers_to_transcript
from app.services.subtitle_gen import compute_keep_ranges, generate_ass_file, generate_srt_file
from app.services.transcriber import transcribe_audio_or_captions
from app.services.translator_dubber import generate_dubbed_audio, translate_transcript_segments
from app.services.youtube import download_youtube_video, fetch_youtube_metadata


_EXECUTOR = ThreadPoolExecutor(max_workers=2, thread_name_prefix="clipper-job")
_LOCK = threading.Lock()
_JOBS: Dict[str, JobResponse] = {}


def _job_dir(job_id: str) -> Path:
    d = settings.jobs_dir / job_id
    d.mkdir(parents=True, exist_ok=True)
    return d


def _save_job(job: JobResponse) -> None:
    with _LOCK:
        _JOBS[job.job_id] = job
        (_job_dir(job.job_id) / "job.json").write_text(job.model_dump_json(indent=2), encoding="utf-8")


def _update_job(job_id: str, **fields) -> JobResponse:
    with _LOCK:
        job = _JOBS.get(job_id) or load_job(job_id)
        if not job:
            raise KeyError(f"Job {job_id} not found")
        updated = job.model_copy(update=fields)
        _JOBS[job_id] = updated
        (_job_dir(job.job_id) / "job.json").write_text(updated.model_dump_json(indent=2), encoding="utf-8")
        return updated


def load_job(job_id: str) -> Optional[JobResponse]:
    with _LOCK:
        if job_id in _JOBS:
            return _JOBS[job_id]
    path = settings.jobs_dir / job_id / "job.json"
    if path.exists():
        try:
            job = JobResponse.model_validate_json(path.read_text(encoding="utf-8"))
            with _LOCK:
                _JOBS[job_id] = job
            return job
        except Exception:
            return None
    return None


def list_jobs(limit: int = 20) -> List[JobResponse]:
    jobs: List[JobResponse] = []
    if settings.jobs_dir.exists():
        for d in settings.jobs_dir.iterdir():
            if d.is_dir() and (d / "job.json").exists():
                j = load_job(d.name)
                if j:
                    jobs.append(j)
    jobs.sort(key=lambda j: j.created_at, reverse=True)
    return jobs[:limit]


def delete_job(job_id: str) -> bool:
    import shutil

    with _LOCK:
        _JOBS.pop(job_id, None)
    jdir = settings.jobs_dir / job_id
    if jdir.exists():
        shutil.rmtree(jdir, ignore_errors=True)
        return True
    return False


def mark_interrupted_jobs_on_startup() -> None:
    """Any job still in an active stage at server startup was interrupted; mark resumable."""
    active_stages = {
        JobStage.QUEUED,
        JobStage.METADATA,
        JobStage.DOWNLOADING,
        JobStage.TRANSCRIBING,
        JobStage.ANALYZING_SIGNALS,
        JobStage.AI_HOOK_SCORING,
        JobStage.RENDERING_CLIPS,
    }
    for j in list_jobs(limit=50):
        if j.stage in active_stages:
            _update_job(
                j.job_id,
                stage=JobStage.FAILED,
                status_message="Interrupted — click Resume Fast to continue",
                error="Processing was interrupted before completion. Click 'Resume Fast' to finish without re-downloading.",
            )


def _find_source_video(job_id: str) -> Optional[Path]:
    jdir = _job_dir(job_id)
    candidates = sorted(jdir.glob("source.*"), key=lambda p: p.stat().st_size, reverse=True)
    return next((p for p in candidates if p.suffix.lower() in {".mp4", ".mkv", ".webm", ".mov", ".m4v"}), None)


def _render_single_clip(
    job_id: str,
    source_video: Path,
    video_meta: VideoMetadata,
    clip: ClipSegment,
    use_translated: bool = False,
    use_dubbing: bool = False,
    fast_preset: str = "veryfast",
) -> ClipSegment:
    jdir = _job_dir(job_id)
    clips_dir = jdir / "clips"
    clips_dir.mkdir(parents=True, exist_ok=True)

    target_size = get_target_dimensions(clip.aspect_ratio)
    crop_rects, focus_points, blur_fill, split_layout = compute_crop_trajectory(
        video_path=source_video,
        start=clip.start,
        end=clip.end,
        src_w=video_meta.width,
        src_h=video_meta.height,
        aspect_ratio=clip.aspect_ratio,
        reframe_mode=clip.reframe_mode,
        manual_pan_x=clip.manual_pan_x,
    )

    keep_ranges = compute_keep_ranges(clip.transcript_segments, clip.duration)
    active_subs = (
        clip.translated_segments
        if use_translated and clip.translated_segments
        else clip.transcript_segments
    )

    srt_path = clips_dir / f"{clip.id}.srt"
    ass_path = clips_dir / f"{clip.id}.ass"
    mp4_path = clips_dir / f"{clip.id}.mp4"
    thumb_path = clips_dir / f"{clip.id}.jpg"
    hook_png = clips_dir / f"{clip.id}_hook.png"
    dub_mp3 = jdir / "dubs" / f"{clip.id}_{clip.dubbed_language}.mp3" if clip.dubbed_language else None

    use_hook_png: Optional[Path] = None
    if clip.show_hook_banner and clip.title.strip():
        hook_y_ratio: Optional[float] = None
        if split_layout and split_layout.get("mode") in ("split_gameplay", "dual_cam_split") and int(split_layout.get("stack_y", 0)) == 0:
            # Place Hook Banner right along the Speaker/Gameplay seam (DgjI7egNNgE style)
            hook_y_ratio = float(split_layout["top_h"]) / max(target_size[1], 1)
        elif split_layout and split_layout.get("mode") in ("wide_split", "centered_gaming"):
            hook_y_ratio = 0.06
        generate_hook_banner_png(clip.title, target_size, hook_png, anchor_y_ratio=hook_y_ratio)
        use_hook_png = hook_png

    generate_srt_file(active_subs, srt_path, keep_ranges=keep_ranges)
    use_ass: Optional[Path] = None
    if (clip.subtitle_config.enabled and active_subs) or clip.watermark_text.strip():
        generate_ass_file(
            active_subs,
            clip.subtitle_config,
            target_size,
            ass_path,
            keep_ranges=keep_ranges,
            watermark_text=clip.watermark_text,
            total_duration=clip.duration,
        )
        use_ass = ass_path

    peak_times: List[float] = []
    parent_job = load_job(job_id)
    if parent_job and parent_job.audio_energy_curve:
        curve = parent_job.audio_energy_curve
        i0 = max(0, int((clip.start + 3.0) / 0.5))
        i1 = min(len(curve), int((clip.end - 1.5) / 0.5))
        scored_idx = sorted(
            [(curve[i], round(i * 0.5 - clip.start, 2)) for i in range(i0, i1)],
            key=lambda x: x[0],
            reverse=True,
        )
        for val, rel_t in scored_idx:
            if val >= 0.65 and all(abs(rel_t - p) >= 4.0 for p in peak_times):
                peak_times.append(rel_t)
            if len(peak_times) >= 2:
                break

    render_clip_ffmpeg(
        source_video=source_video,
        output_video=mp4_path,
        thumbnail_path=thumb_path,
        start=clip.start,
        end=clip.end,
        target_size=target_size,
        crop_rects=crop_rects,
        blur_fill=blur_fill,
        ass_subtitle_path=use_ass,
        keep_ranges=keep_ranges,
        broll_items=clip.broll_items,
        dubbed_audio_path=dub_mp3 if (use_dubbing and dub_mp3 and dub_mp3.exists()) else None,
        smart_zoom=clip.smart_zoom,
        split_layout=split_layout,
        hook_banner_path=use_hook_png,
        peak_times=sorted(peak_times),
        fast_preset=fast_preset,
    )

    ts = int(datetime.now(timezone.utc).timestamp())
    return clip.model_copy(
        update={
            "speaker_focus_points": focus_points,
            "video_url": f"/api/jobs/{job_id}/media/clips/{clip.id}.mp4?v={ts}",
            "srt_url": f"/api/jobs/{job_id}/media/clips/{clip.id}.srt?v={ts}",
            "ass_url": f"/api/jobs/{job_id}/media/clips/{clip.id}.ass?v={ts}",
            "thumbnail_url": f"/api/jobs/{job_id}/media/clips/{clip.id}.jpg?v={ts}" if thumb_path.exists() else video_meta.thumbnail,
            "rendering": False,
        }
    )


def _run_pipeline(
    job_id: str,
    youtube_url: Optional[str],
    local_video_path: Optional[Path],
    local_title: str,
    aspect_ratio: AspectRatio,
    reframe_mode: ReframeMode,
    subtitle_style: SubtitleStyle,
    content_template: ContentTemplate,
    brand_template_id: Optional[str],
    target_language: Optional[str],
    smart_zoom: bool,
    show_hook_banner: bool,
    auto_broll: bool,
    max_clips: int,
    min_clip_duration: int,
    max_clip_duration: int,
) -> None:
    jdir = _job_dir(job_id)
    secrets = load_runtime_secrets()

    try:
        existing_job = load_job(job_id)
        existing_source = _find_source_video(job_id)

        # Step 1 & 2: Metadata + Video Ingestion (skip if resuming with source already on disk)
        if existing_source and existing_job and existing_job.video:
            source_video = existing_source
            meta = existing_job.video
        elif youtube_url:
            _update_job(
                job_id,
                stage=JobStage.METADATA,
                progress=8,
                status_message="Fetching YouTube metadata & checking stream terms...",
            )
            meta = fetch_youtube_metadata(youtube_url)
            _update_job(
                job_id,
                video=meta,
                stage=JobStage.DOWNLOADING,
                progress=15,
                status_message=f"Downloading '{meta.title[:48]}' in HD...",
            )

            def dl_progress(pct: int, msg: str) -> None:
                mapped = 15 + int(pct * 0.22)
                _update_job(job_id, progress=mapped, status_message=msg)

            source_video, meta = download_youtube_video(youtube_url, jdir, progress_cb=dl_progress)
            _update_job(job_id, video=meta, progress=38)
        else:
            assert local_video_path is not None
            probe = probe_video(local_video_path)
            meta = VideoMetadata(
                video_id=job_id,
                source_type="upload",
                source_url="",
                title=local_title or local_video_path.stem,
                channel="Local Studio Upload",
                duration=probe["duration"],
                width=int(probe["width"]),
                height=int(probe["height"]),
                fps=float(probe["fps"]),
                thumbnail="",
                license_note="User-uploaded local source media.",
            )
            source_video = local_video_path
            _update_job(
                job_id,
                video=meta,
                stage=JobStage.DOWNLOADING,
                progress=38,
                status_message="Source video verified. Preparing audio & frames...",
            )

        # Step 3: Audio extraction + Transcription + Speaker Diarization
        wav_path = jdir / "audio.wav"
        if not wav_path.exists():
            _update_job(
                job_id,
                stage=JobStage.TRANSCRIBING,
                progress=42,
                status_message=f"Extracting audio & running speech-to-text ({secrets.whisper_model})...",
            )
            extract_audio_wav(source_video, wav_path, sample_rate=16000)

        if existing_job and existing_job.full_transcript:
            segments = existing_job.full_transcript
            transcript_source = existing_job.transcript_source or "cached-transcript"
        else:
            _update_job(
                job_id,
                stage=JobStage.TRANSCRIBING,
                progress=46,
                status_message=f"Running Whisper speech-to-text ({secrets.whisper_model})...",
            )
            segments, transcript_source = transcribe_audio_or_captions(
                audio_wav_path=wav_path,
                whisper_model=secrets.whisper_model,
                youtube_video_id=meta.video_id if meta.source_type == "youtube" else None,
            )

        _update_job(
            job_id,
            progress=56,
            status_message="Detecting speakers & emotional peaks across transcript...",
        )
        segments, speakers_detected, emotions_detected = assign_speakers_to_transcript(segments, wav_path, source_video)
        _update_job(
            job_id,
            full_transcript=segments,
            transcript_source=transcript_source,
            speakers_detected=speakers_detected,
            emotions_detected=emotions_detected,
            progress=60,
            status_message=f"Transcribed {len(segments)} segments ({max(1, len(speakers_detected))} speaker(s), {len(emotions_detected)} emotion states).",
        )

        # Step 4: Fast Parallel Audio Energy + Visual Activity (reuse if resuming with cached data)
        if existing_job and existing_job.audio_energy_curve and existing_job.clips:
            audio_curve = existing_job.audio_energy_curve
            clips = list(existing_job.clips)
            _update_job(
                job_id,
                stage=JobStage.RENDERING_CLIPS,
                progress=82,
                status_message=f"Resuming clip rendering ({sum(1 for c in clips if c.video_url)}/{len(clips)} already rendered)...",
            )
        else:
            _update_job(
                job_id,
                stage=JobStage.ANALYZING_SIGNALS,
                progress=63,
                status_message="Analyzing audio excitement spikes, pacing, and visual dynamics...",
            )
            with ThreadPoolExecutor(max_workers=2) as sig_pool:
                f_audio = sig_pool.submit(compute_audio_energy_curve, wav_path, 0.5)
                f_vis = sig_pool.submit(compute_visual_activity, source_video, meta.duration)
                audio_curve, audio_spikes = f_audio.result()
                visual_signals = f_vis.result()

            _update_job(job_id, audio_energy_curve=audio_curve, progress=71)

            # Step 5: AI Hook & Viral Moment Scoring
            _update_job(
                job_id,
                stage=JobStage.AI_HOOK_SCORING,
                progress=75,
                status_message=f"Running AI hook & {content_template.value} viral scoring...",
            )
            brand_tpl = get_brand_template(brand_template_id)
            clips, provider_used, video_context, duplicates_removed = analyze_viral_moments(
                video=meta,
                segments=segments,
                audio_curve=audio_curve,
                audio_spikes=audio_spikes,
                motion_scores=visual_signals.get("motion_scores", []),
                secrets=secrets,
                aspect_ratio=aspect_ratio,
                reframe_mode=reframe_mode,
                subtitle_style=subtitle_style,
                content_template=content_template,
                brand_template=brand_tpl,
                smart_zoom=smart_zoom,
                show_hook_banner=show_hook_banner,
                max_clips=max_clips,
                min_clip_duration=min_clip_duration,
                max_clip_duration=max_clip_duration,
            )

            # Optional initial caption translation & automatic B-roll across batch
            if target_language and target_language.lower() != "original":
                for i, c in enumerate(clips):
                    tr_segs = translate_transcript_segments(c.transcript_segments, target_language, secrets)
                    clips[i] = c.model_copy(
                        update={"translated_language": target_language, "translated_segments": tr_segs}
                    )

            if auto_broll:
                broll_dir = jdir / "broll"
                for i, c in enumerate(clips):
                    b_items = generate_broll_for_clip(
                        job_id=job_id,
                        clip_id=c.id,
                        segments=c.transcript_segments,
                        clip_duration=c.duration,
                        broll_dir=broll_dir,
                        max_items=2,
                    )
                    clips[i] = clips[i].model_copy(update={"broll_items": b_items})

            _update_job(
                job_id,
                clips=clips,
                ai_provider_used=provider_used,
                video_context=video_context,
                duplicates_removed=duplicates_removed,
                stage=JobStage.RENDERING_CLIPS,
                progress=82,
                status_message=f"Identified {len(clips)} unique viral clips ({duplicates_removed} duplicates removed). Rendering HD reels...",
            )

        # Step 6: Parallel Smart Reframing + Animated Subtitle Burn-in (skip clips already rendered cleanly on disk)
        fast_preset = "ultrafast" if (len(clips) >= 2 or meta.fps >= 45 or meta.width >= 1920) else "superfast"
        working_clips: List[ClipSegment] = list(clips)
        total_clips = max(1, len(working_clips))
        use_tr = bool(target_language and target_language.lower() != "original")

        pending_indices: List[int] = []
        done_count = 0
        for i, clip in enumerate(working_clips):
            existing_mp4 = jdir / "clips" / f"{clip.id}.mp4"
            existing_thumb = jdir / "clips" / f"{clip.id}.jpg"
            if clip.video_url and existing_mp4.exists() and existing_mp4.stat().st_size > 10000 and existing_thumb.exists():
                done_count += 1
            else:
                pending_indices.append(i)

        if pending_indices:
            _update_job(
                job_id,
                progress=82 + int((done_count / total_clips) * 17),
                status_message=f"Rendering {len(pending_indices)} HD clip(s) in parallel...",
            )
            max_workers = min(2, len(pending_indices))
            with ThreadPoolExecutor(max_workers=max_workers, thread_name_prefix="clip-render") as render_pool:
                future_map = {
                    render_pool.submit(
                        _render_single_clip,
                        job_id,
                        source_video,
                        meta,
                        working_clips[i],
                        use_tr,
                        False,
                        fast_preset,
                    ): i
                    for i in pending_indices
                }
                for fut in as_completed(future_map):
                    idx_i = future_map[fut]
                    rendered = fut.result()
                    working_clips[idx_i] = rendered
                    done_count += 1
                    pct_done = 82 + int((done_count / total_clips) * 17)
                    _update_job(
                        job_id,
                        clips=list(working_clips),
                        progress=pct_done,
                        status_message=f"Rendered {done_count}/{total_clips} HD clips (viewable now in gallery)...",
                    )

        rendered_clips = working_clips

        _update_job(
            job_id,
            clips=rendered_clips,
            stage=JobStage.COMPLETED,
            progress=100,
            status_message=f"Ready! Generated {len(rendered_clips)} ranked HD viral clips.",
        )

    except Exception as exc:
        _update_job(
            job_id,
            stage=JobStage.FAILED,
            status_message="Processing failed",
            error=str(exc),
        )


def start_youtube_job(req: CreateJobRequest) -> JobResponse:
    if not req.rights_confirmed:
        raise ValueError("Please confirm you hold rights or fair-use permission for the source video.")
    job_id = uuid.uuid4().hex[:12]
    job = JobResponse(
        job_id=job_id,
        stage=JobStage.QUEUED,
        progress=2,
        status_message="Job queued...",
        content_template=req.content_template,
        created_at=datetime.now(timezone.utc).isoformat(),
    )
    _save_job(job)
    _EXECUTOR.submit(
        _run_pipeline,
        job_id,
        req.youtube_url,
        None,
        "",
        req.aspect_ratio,
        req.reframe_mode,
        req.subtitle_style,
        req.content_template,
        req.brand_template_id,
        req.target_language,
        req.smart_zoom,
        req.show_hook_banner,
        req.auto_broll,
        req.max_clips,
        req.min_clip_duration,
        req.max_clip_duration,
    )
    return job


def start_upload_job(
    uploaded_path: Path,
    original_name: str,
    aspect_ratio: AspectRatio,
    reframe_mode: ReframeMode,
    subtitle_style: SubtitleStyle,
    max_clips: int,
    min_clip_duration: int,
    max_clip_duration: int,
    content_template: ContentTemplate = ContentTemplate.GENERAL,
    brand_template_id: Optional[str] = None,
    target_language: Optional[str] = None,
    smart_zoom: bool = True,
    show_hook_banner: bool = True,
    auto_broll: bool = False,
    job_id: Optional[str] = None,
) -> JobResponse:
    jid = job_id or uuid.uuid4().hex[:12]
    job = JobResponse(
        job_id=jid,
        stage=JobStage.QUEUED,
        progress=4,
        status_message="Upload received. Queuing analysis...",
        content_template=content_template,
        created_at=datetime.now(timezone.utc).isoformat(),
    )
    _save_job(job)
    _EXECUTOR.submit(
        _run_pipeline,
        jid,
        None,
        uploaded_path,
        original_name,
        aspect_ratio,
        reframe_mode,
        subtitle_style,
        content_template,
        brand_template_id,
        target_language,
        smart_zoom,
        show_hook_banner,
        auto_broll,
        max_clips,
        min_clip_duration,
        max_clip_duration,
    )
    return job


def resume_job(job_id: str, max_clips: int = 8) -> JobResponse:
    job = load_job(job_id)
    if not job:
        raise KeyError("Job not found")
    src = _find_source_video(job_id)
    yt_url = job.video.source_url if (job.video and job.video.source_type == "youtube") else None
    if not src and not yt_url:
        raise FileNotFoundError("Cannot resume job without source video or URL.")

    _update_job(
        job_id,
        stage=JobStage.QUEUED,
        progress=10,
        error=None,
        status_message="Resuming pipeline with fast engine...",
    )
    _EXECUTOR.submit(
        _run_pipeline,
        job_id,
        yt_url,
        src,
        job.video.title if job.video else job_id,
        AspectRatio.VERTICAL,
        ReframeMode.SPEAKER_TRACK,
        SubtitleStyle.HORMOZI_POP,
        job.content_template,
        None,
        None,
        True,
        True,
        False,
        max_clips,
        18,
        58,
    )
    return load_job(job_id)  # type: ignore


def re_render_clip(job_id: str, clip_id: str, update: ClipUpdateRequest) -> ClipSegment:
    job = load_job(job_id)
    if not job or not job.video:
        raise KeyError("Job or source video not found.")

    source_video = _find_source_video(job_id)
    if not source_video or not source_video.exists():
        raise FileNotFoundError("Original source video file is no longer on disk.")

    target_idx = next((i for i, c in enumerate(job.clips) if c.id == clip_id), None)
    if target_idx is None:
        raise KeyError(f"Clip {clip_id} not found.")

    clip = job.clips[target_idx]
    new_start = update.start if update.start is not None else clip.start
    new_end = update.end if update.end is not None else clip.end
    new_start = max(0.0, min(job.video.duration - 2.0, new_start))
    new_end = min(job.video.duration, max(new_start + 2.0, new_end))

    if update.transcript_segments is not None:
        new_segs = update.transcript_segments
    elif update.start is not None or update.end is not None:
        new_segs = _slice_transcript_for_clip(job.full_transcript, new_start, new_end)
    else:
        new_segs = clip.transcript_segments

    brand_tpl = get_brand_template(update.brand_template_id) if update.brand_template_id else None
    sub_cfg = update.subtitle_config or clip.subtitle_config
    wm_text = update.watermark_text if update.watermark_text is not None else clip.watermark_text
    if brand_tpl:
        sub_cfg = sub_cfg.model_copy(
            update={
                "style": brand_tpl.subtitle_style,
                "font_size": brand_tpl.font_size,
                "primary_color": brand_tpl.primary_color,
                "highlight_color": brand_tpl.highlight_color,
                "outline_color": brand_tpl.outline_color,
            }
        )
        wm_text = brand_tpl.watermark_text

    updated_clip = clip.model_copy(
        update={
            "start": round(new_start, 2),
            "end": round(new_end, 2),
            "duration": round(new_end - new_start, 2),
            "aspect_ratio": update.aspect_ratio or (brand_tpl.aspect_ratio if brand_tpl else clip.aspect_ratio),
            "reframe_mode": update.reframe_mode or clip.reframe_mode,
            "smart_zoom": update.smart_zoom if update.smart_zoom is not None else clip.smart_zoom,
            "show_hook_banner": update.show_hook_banner if update.show_hook_banner is not None else clip.show_hook_banner,
            "manual_pan_x": update.manual_pan_x if update.manual_pan_x is not None else clip.manual_pan_x,
            "brand_template_id": update.brand_template_id or clip.brand_template_id,
            "watermark_text": wm_text,
            "subtitle_config": sub_cfg,
            "transcript_segments": new_segs,
            "broll_items": update.broll_items if update.broll_items is not None else clip.broll_items,
            "rendering": True,
        }
    )

    rendered = _render_single_clip(
        job_id,
        source_video,
        job.video,
        updated_clip,
        use_translated=bool(update.use_translated_captions),
        use_dubbing=bool(update.apply_dubbing),
    )
    new_clips = list(job.clips)
    new_clips[target_idx] = rendered
    _update_job(job_id, clips=new_clips)
    return rendered


def translate_and_dub_clip(
    job_id: str,
    clip_id: str,
    req: TranslateDubRequest,
) -> ClipSegment:
    job = load_job(job_id)
    if not job or not job.video:
        raise KeyError("Job or video not found.")
    source_video = _find_source_video(job_id)
    if not source_video:
        raise FileNotFoundError("Source video file missing.")

    target_idx = next((i for i, c in enumerate(job.clips) if c.id == clip_id), None)
    if target_idx is None:
        raise KeyError("Clip not found.")

    clip = job.clips[target_idx]
    secrets = load_runtime_secrets()
    tr_segs = translate_transcript_segments(clip.transcript_segments, req.target_language, secrets)

    dub_url = clip.dubbed_audio_url
    dub_lang = clip.dubbed_language
    if req.generate_dub:
        dubs_dir = _job_dir(job_id) / "dubs"
        dubs_dir.mkdir(parents=True, exist_ok=True)
        dub_mp3 = dubs_dir / f"{clip.id}_{req.target_language}.mp3"
        generate_dubbed_audio(tr_segs, req.target_language, dub_mp3)
        dub_lang = req.target_language
        dub_url = f"/api/jobs/{job_id}/media/dubs/{dub_mp3.name}"

    updated = clip.model_copy(
        update={
            "translated_language": req.target_language,
            "translated_segments": tr_segs,
            "dubbed_language": dub_lang,
            "dubbed_audio_url": dub_url,
        }
    )

    if req.re_render:
        updated = _render_single_clip(
            job_id,
            source_video,
            job.video,
            updated,
            use_translated=True,
            use_dubbing=req.generate_dub,
        )

    new_clips = list(job.clips)
    new_clips[target_idx] = updated
    _update_job(job_id, clips=new_clips)
    return updated


def add_broll_to_clip(job_id: str, clip_id: str, max_items: int = 2) -> ClipSegment:
    job = load_job(job_id)
    if not job or not job.video:
        raise KeyError("Job or video not found.")
    source_video = _find_source_video(job_id)
    if not source_video:
        raise FileNotFoundError("Source video file missing.")

    target_idx = next((i for i, c in enumerate(job.clips) if c.id == clip_id), None)
    if target_idx is None:
        raise KeyError("Clip not found.")

    clip = job.clips[target_idx]
    broll_dir = _job_dir(job_id) / "broll"
    items = generate_broll_for_clip(
        job_id=job_id,
        clip_id=clip.id,
        segments=clip.transcript_segments,
        clip_duration=clip.duration,
        broll_dir=broll_dir,
        max_items=max_items,
    )
    updated = clip.model_copy(update={"broll_items": items})
    rendered = _render_single_clip(job_id, source_video, job.video, updated)

    new_clips = list(job.clips)
    new_clips[target_idx] = rendered
    _update_job(job_id, clips=new_clips)
    return rendered
