from __future__ import annotations

import asyncio
from contextlib import asynccontextmanager
import io
import json
import mimetypes
import re
import shutil
import tempfile
import uuid
import zipfile
from pathlib import Path
from typing import AsyncGenerator, List, Optional

import httpx
from fastapi import FastAPI, File, Form, HTTPException, Query, Request, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, Response, StreamingResponse
from fastapi.staticfiles import StaticFiles
from starlette.background import BackgroundTask

from app.config import RuntimeSecrets, load_runtime_secrets, save_runtime_secrets, settings
from app.models import (
    AspectRatio,
    BrandTemplate,
    ClipPerformance,
    ClipSegment,
    ClipUpdateRequest,
    ContentTemplate,
    CreateJobRequest,
    ExportSelectedRequest,
    JobResponse,
    JobStage,
    PerformanceFeedbackRequest,
    PublishRequest,
    ReframeMode,
    SchedulePostRequest,
    ScheduledPost,
    SettingsPublicResponse,
    SubtitleStyle,
    TranslateDubRequest,
)
from app.services.analytics_store import get_analytics_summary, record_clip_performance
from app.services.brand_store import (
    CONTENT_TEMPLATE_PROFILES,
    delete_brand_template,
    list_brand_templates,
    save_brand_template,
)
from app.services.ffmpeg_utils import check_ffmpeg_capabilities
from app.services.pipeline import (
    _update_job,
    add_broll_to_clip,
    delete_job,
    list_jobs,
    load_job,
    mark_interrupted_jobs_on_startup,
    re_render_clip,
    resume_job,
    start_upload_job,
    start_youtube_job,
    translate_and_dub_clip,
)
from app.services.scheduler_store import (
    PLATFORM_EXPORT_PRESETS,
    create_scheduled_post,
    delete_scheduled_post,
    list_scheduled_posts,
    start_scheduler_loop,
)
from app.services.translator_dubber import SUPPORTED_LANGUAGES


@asynccontextmanager
async def lifespan(_app: FastAPI):
    mark_interrupted_jobs_on_startup()
    start_scheduler_loop()
    yield


app = FastAPI(
    title="ViralClip Studio API",
    version="2.5.0",
    description="Smart video analysis, 6-metric viral intelligence, automated clipping, speaker+emotion tracking, captions, analytics & publishing.",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.get("/api/health")
def health() -> dict:
    ff_ok, libass_ok = check_ffmpeg_capabilities()
    secrets = load_runtime_secrets()
    return {
        "status": "ok",
        "ffmpeg": ff_ok,
        "libass": libass_ok,
        "has_gemini": bool(secrets.gemini_api_key),
        "has_openai": bool(secrets.openai_api_key),
        "whisper_model": secrets.whisper_model,
    }


@app.get("/api/languages")
def get_supported_languages() -> List[dict]:
    return SUPPORTED_LANGUAGES


@app.get("/api/export-presets")
def get_export_presets() -> dict:
    return PLATFORM_EXPORT_PRESETS


@app.get("/api/templates")
def get_templates() -> dict:
    return {
        "content_templates": [
            {
                "id": tpl.value,
                "label": info["label"],
                "description": info["description"],
            }
            for tpl, info in CONTENT_TEMPLATE_PROFILES.items()
        ],
        "brand_templates": [b.model_dump() for b in list_brand_templates()],
    }


@app.post("/api/brand-templates", response_model=BrandTemplate)
def create_or_update_brand_template(tpl: BrandTemplate) -> BrandTemplate:
    return save_brand_template(tpl)


@app.delete("/api/brand-templates/{brand_id}", response_model=List[BrandTemplate])
def remove_brand_template(brand_id: str) -> List[BrandTemplate]:
    return delete_brand_template(brand_id)


@app.get("/api/analytics")
def get_performance_analytics() -> dict:
    return get_analytics_summary(list_jobs(limit=50))


@app.post("/api/jobs/{job_id}/clips/{clip_id}/feedback", response_model=ClipSegment)
def submit_clip_feedback(
    job_id: str,
    clip_id: str,
    payload: PerformanceFeedbackRequest,
) -> ClipSegment:
    job = load_job(job_id)
    if not job:
        raise HTTPException(status_code=404, detail="Job not found")
    idx = next((i for i, c in enumerate(job.clips) if c.id == clip_id), None)
    if idx is None:
        raise HTTPException(status_code=404, detail="Clip not found")

    clip = job.clips[idx]
    perf = clip.performance.model_copy(
        update={
            k: v
            for k, v in payload.model_dump().items()
            if v is not None
        }
    )
    record_clip_performance(job_id, clip, perf)
    updated_clip = clip.model_copy(update={"performance": perf})
    new_clips = list(job.clips)
    new_clips[idx] = updated_clip
    _update_job(job_id, clips=new_clips)
    return updated_clip


@app.get("/api/schedule", response_model=List[ScheduledPost])
def get_scheduled_posts() -> List[ScheduledPost]:
    return list_scheduled_posts()


@app.post("/api/schedule", response_model=ScheduledPost)
def schedule_clip_post(req: SchedulePostRequest) -> ScheduledPost:
    job = load_job(req.job_id)
    if not job:
        raise HTTPException(status_code=404, detail="Job not found")
    clip = next((c for c in job.clips if c.id == req.clip_id), None)
    if not clip:
        raise HTTPException(status_code=404, detail="Clip not found")
    return create_scheduled_post(req, clip)


@app.delete("/api/schedule/{post_id}", response_model=List[ScheduledPost])
def cancel_scheduled_post(post_id: str) -> List[ScheduledPost]:
    return delete_scheduled_post(post_id)


@app.get("/api/settings", response_model=SettingsPublicResponse)
def get_settings() -> SettingsPublicResponse:
    s = load_runtime_secrets()
    ff_ok, libass_ok = check_ffmpeg_capabilities()
    return SettingsPublicResponse(
        has_gemini_key=bool(s.gemini_api_key),
        gemini_model=s.gemini_model,
        has_openai_key=bool(s.openai_api_key),
        openai_model=s.openai_model,
        whisper_model=s.whisper_model,
        preferred_ai_provider=s.preferred_ai_provider,
        ffmpeg_available=ff_ok,
        ffmpeg_libass=libass_ok,
    )


@app.put("/api/settings", response_model=SettingsPublicResponse)
def update_settings(payload: RuntimeSecrets) -> SettingsPublicResponse:
    saved = save_runtime_secrets(payload)
    ff_ok, libass_ok = check_ffmpeg_capabilities()
    return SettingsPublicResponse(
        has_gemini_key=bool(saved.gemini_api_key),
        gemini_model=saved.gemini_model,
        has_openai_key=bool(saved.openai_api_key),
        openai_model=saved.openai_model,
        whisper_model=saved.whisper_model,
        preferred_ai_provider=saved.preferred_ai_provider,
        ffmpeg_available=ff_ok,
        ffmpeg_libass=libass_ok,
    )


@app.post("/api/settings/test-ai")
def test_ai_connection() -> dict:
    s = load_runtime_secrets()
    results = {}

    if s.gemini_api_key:
        try:
            from google import genai

            client = genai.Client(api_key=s.gemini_api_key)
            try:
                res = client.interactions.create(model=s.gemini_model, input="Reply with exactly OK")
                results["gemini"] = {"ok": True, "reply": (res.output_text or "OK").strip()[:40]}
            except Exception:
                res = client.models.generate_content(model=s.gemini_model, contents="Reply with exactly OK")
                results["gemini"] = {"ok": True, "reply": (res.text or "OK").strip()[:40]}
        except Exception as err:
            results["gemini"] = {"ok": False, "error": str(err)[:180]}
    else:
        results["gemini"] = {"ok": False, "error": "No Gemini API key configured."}

    if s.openai_api_key:
        try:
            from openai import OpenAI

            client = OpenAI(api_key=s.openai_api_key)
            res = client.chat.completions.create(
                model=s.openai_model,
                messages=[{"role": "user", "content": "Reply with exactly OK"}],
                max_tokens=10,
            )
            results["openai"] = {"ok": True, "reply": (res.choices[0].message.content or "OK").strip()[:40]}
        except Exception as err:
            results["openai"] = {"ok": False, "error": str(err)[:180]}
    else:
        results["openai"] = {"ok": False, "error": "No OpenAI API key configured."}

    return results


@app.post("/api/jobs/youtube", response_model=JobResponse)
def create_youtube_job(req: CreateJobRequest) -> JobResponse:
    try:
        return start_youtube_job(req)
    except ValueError as err:
        raise HTTPException(status_code=400, detail=str(err))


@app.post("/api/jobs/upload", response_model=JobResponse)
async def create_upload_job(
    file: UploadFile = File(...),
    aspect_ratio: AspectRatio = Form(AspectRatio.VERTICAL),
    reframe_mode: ReframeMode = Form(ReframeMode.SPEAKER_TRACK),
    subtitle_style: SubtitleStyle = Form(SubtitleStyle.HORMOZI_POP),
    content_template: ContentTemplate = Form(ContentTemplate.GENERAL),
    brand_template_id: Optional[str] = Form(None),
    target_language: Optional[str] = Form(None),
    smart_zoom: bool = Form(True),
    show_hook_banner: bool = Form(True),
    auto_broll: bool = Form(False),
    max_clips: int = Form(8),
    min_clip_duration: int = Form(18),
    max_clip_duration: int = Form(58),
) -> JobResponse:
    ext = Path(file.filename or "video.mp4").suffix.lower()
    if ext not in {".mp4", ".mov", ".mkv", ".webm", ".m4v"}:
        raise HTTPException(status_code=400, detail="Unsupported video format. Upload MP4, MOV, MKV, or WebM.")

    job_id = uuid.uuid4().hex[:12]
    jdir = settings.jobs_dir / job_id
    jdir.mkdir(parents=True, exist_ok=True)
    dest = jdir / f"source{ext}"

    with dest.open("wb") as out:
        shutil.copyfileobj(file.file, out)

    return start_upload_job(
        uploaded_path=dest,
        original_name=Path(file.filename or "Uploaded Video").stem,
        aspect_ratio=aspect_ratio,
        reframe_mode=reframe_mode,
        subtitle_style=subtitle_style,
        max_clips=max(1, min(40, max_clips)),
        min_clip_duration=min_clip_duration,
        max_clip_duration=max_clip_duration,
        content_template=content_template,
        brand_template_id=brand_template_id,
        target_language=target_language,
        smart_zoom=smart_zoom,
        show_hook_banner=show_hook_banner,
        auto_broll=auto_broll,
        job_id=job_id,
    )


@app.post("/api/jobs/{job_id}/resume", response_model=JobResponse)
def resume_existing_job(job_id: str, max_clips: int = 8) -> JobResponse:
    try:
        return resume_job(job_id, max_clips=max(1, min(40, max_clips)))
    except KeyError as err:
        raise HTTPException(status_code=404, detail=str(err))
    except FileNotFoundError as err:
        raise HTTPException(status_code=400, detail=str(err))


@app.get("/api/jobs", response_model=List[JobResponse])
def get_all_jobs() -> List[JobResponse]:
    return list_jobs(limit=25)


@app.get("/api/jobs/{job_id}", response_model=JobResponse)
def get_job(job_id: str) -> JobResponse:
    job = load_job(job_id)
    if not job:
        raise HTTPException(status_code=404, detail="Job not found")
    return job


@app.delete("/api/jobs/{job_id}")
def remove_job(job_id: str) -> dict:
    if not delete_job(job_id):
        raise HTTPException(status_code=404, detail="Job not found")
    return {"ok": True, "deleted_job_id": job_id}


@app.get("/api/jobs/{job_id}/events")
async def stream_job_events(job_id: str) -> StreamingResponse:
    async def event_stream() -> AsyncGenerator[str, None]:
        last_payload = ""
        while True:
            job = load_job(job_id)
            if not job:
                yield f"event: error\ndata: {json.dumps({'error': 'Job not found'})}\n\n"
                break
            payload = job.model_dump_json()
            if payload != last_payload:
                yield f"data: {payload}\n\n"
                last_payload = payload
            if job.stage in (JobStage.COMPLETED, JobStage.FAILED):
                break
            await asyncio.sleep(0.8)

    return StreamingResponse(
        event_stream(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "Connection": "keep-alive"},
    )


@app.patch("/api/jobs/{job_id}/clips/{clip_id}", response_model=ClipSegment)
async def update_and_rerender_clip(
    job_id: str,
    clip_id: str,
    payload: ClipUpdateRequest,
) -> ClipSegment:
    try:
        return await asyncio.to_thread(re_render_clip, job_id, clip_id, payload)
    except (KeyError, FileNotFoundError) as err:
        raise HTTPException(status_code=404, detail=str(err))
    except Exception as err:
        raise HTTPException(status_code=500, detail=f"Re-render failed: {err}")


@app.post("/api/jobs/{job_id}/clips/{clip_id}/translate", response_model=ClipSegment)
async def translate_clip_endpoint(
    job_id: str,
    clip_id: str,
    payload: TranslateDubRequest,
) -> ClipSegment:
    try:
        return await asyncio.to_thread(translate_and_dub_clip, job_id, clip_id, payload)
    except (KeyError, FileNotFoundError) as err:
        raise HTTPException(status_code=404, detail=str(err))
    except Exception as err:
        raise HTTPException(status_code=500, detail=f"Translation/dubbing failed: {err}")


@app.post("/api/jobs/{job_id}/clips/{clip_id}/broll", response_model=ClipSegment)
async def generate_broll_endpoint(job_id: str, clip_id: str, max_items: int = 2) -> ClipSegment:
    try:
        return await asyncio.to_thread(add_broll_to_clip, job_id, clip_id, max_items)
    except (KeyError, FileNotFoundError) as err:
        raise HTTPException(status_code=404, detail=str(err))
    except Exception as err:
        raise HTTPException(status_code=500, detail=f"B-roll generation failed: {err}")


@app.get("/api/jobs/{job_id}/clips/{clip_id}/download")
def download_clip(job_id: str, clip_id: str) -> FileResponse:
    job = load_job(job_id)
    if not job:
        raise HTTPException(status_code=404, detail="Job not found")
    clip = next((c for c in job.clips if c.id == clip_id), None)
    if not clip:
        raise HTTPException(status_code=404, detail="Clip not found")

    mp4_path = settings.jobs_dir / job_id / "clips" / f"{clip_id}.mp4"
    if not mp4_path.exists():
        raise HTTPException(status_code=404, detail="Rendered clip file not found")

    safe_name = re.sub(r"[^a-zA-Z0-9_-]+", "_", clip.title)[:45].strip("_") or clip_id
    filename = f"viralclip_{clip.rank}_{safe_name}_{clip.aspect_ratio.value.replace(':', 'x')}.mp4"
    return FileResponse(path=str(mp4_path), media_type="video/mp4", filename=filename)


def _build_zip_stream(job: JobResponse, clip_ids: Optional[List[str]] = None) -> FileResponse:
    clips_dir = settings.jobs_dir / job.job_id / "clips"
    target_clips = (
        [c for c in job.clips if c.id in set(clip_ids)]
        if clip_ids
        else job.clips
    )
    if not target_clips:
        raise HTTPException(status_code=404, detail="No matching rendered clips found to export.")

    tmp = tempfile.NamedTemporaryFile(delete=False, suffix=".zip", dir=str(settings.data_path))
    tmp_path = Path(tmp.name)
    tmp.close()

    social_pack = []
    # Use ZIP_STORED because MP4 files are already H.264 compressed; avoids 30s+ CPU stall & gives instant Chrome download
    with zipfile.ZipFile(tmp_path, "w", compression=zipfile.ZIP_STORED) as zf:
        for clip in target_clips:
            mp4 = clips_dir / f"{clip.id}.mp4"
            srt = clips_dir / f"{clip.id}.srt"
            safe_name = re.sub(r"[^a-zA-Z0-9_-]+", "_", clip.title)[:40].strip("_") or clip.id
            prefix = f"{clip.rank:02d}_{safe_name}"
            if mp4.exists():
                zf.write(mp4, arcname=f"clips/{prefix}.mp4")
            if srt.exists():
                zf.write(srt, arcname=f"subtitles/{prefix}.srt")
            social_pack.append(
                {
                    "rank": clip.rank,
                    "title": clip.title,
                    "viral_score": clip.scores.overall,
                    "category": clip.category,
                    "topic": clip.topic,
                    "emotion": clip.emotion,
                    "platform_metadata": clip.platform_metadata.model_dump(),
                }
            )
        zf.writestr("social_posts.json", json.dumps(social_pack, indent=2))
        caption_blocks = []
        for entry in social_pack:
            pm = entry["platform_metadata"]
            tags = " ".join(pm.get("hashtags", []))
            caption_blocks.append(
                f"=== #{entry['rank']} {entry['title']} (Score: {entry['viral_score']}/100) ===\n"
                f"TikTok:\n{pm.get('tiktok_caption', '')}\n{tags}\n\n"
                f"Instagram Reels:\n{pm.get('reels_caption', '')}\n{pm.get('cta_line', '')}\n{tags}\n\n"
                f"YouTube Shorts:\n{pm.get('shorts_title', '')}\n{pm.get('youtube_description', '')}\n"
            )
        zf.writestr("captions.txt", "\n\n".join(caption_blocks))

    zip_name = (
        f"viralclip_selected_{job.job_id}.zip"
        if clip_ids
        else f"viralclip_batch_{job.job_id}.zip"
    )
    return FileResponse(
        path=str(tmp_path),
        media_type="application/zip",
        filename=zip_name,
        background=BackgroundTask(lambda p=tmp_path: p.unlink(missing_ok=True)),
    )


@app.get("/api/jobs/{job_id}/export-zip")
def export_job_zip(job_id: str) -> FileResponse:
    job = load_job(job_id)
    if not job:
        raise HTTPException(status_code=404, detail="Job not found")
    return _build_zip_stream(job)


@app.get("/api/jobs/{job_id}/export-selected-zip")
def export_selected_zip_get(
    job_id: str,
    clip_ids: str = Query(..., description="Comma-separated clip IDs"),
) -> FileResponse:
    job = load_job(job_id)
    if not job:
        raise HTTPException(status_code=404, detail="Job not found")
    ids = [cid.strip() for cid in clip_ids.split(",") if cid.strip()]
    if not ids:
        raise HTTPException(status_code=400, detail="Select at least one clip to export.")
    return _build_zip_stream(job, ids)


@app.post("/api/jobs/{job_id}/export-selected-zip")
def export_selected_zip(job_id: str, req: ExportSelectedRequest) -> FileResponse:
    job = load_job(job_id)
    if not job:
        raise HTTPException(status_code=404, detail="Job not found")
    if not req.clip_ids:
        raise HTTPException(status_code=400, detail="Select at least one clip to export.")
    return _build_zip_stream(job, req.clip_ids)


@app.post("/api/publish")
def publish_clip(req: PublishRequest) -> dict:
    job = load_job(req.job_id)
    if not job:
        raise HTTPException(status_code=404, detail="Job not found")
    clip = next((c for c in job.clips if c.id == req.clip_id), None)
    if not clip:
        raise HTTPException(status_code=404, detail="Clip not found")

    payload = {
        "job_id": req.job_id,
        "clip_id": req.clip_id,
        "platform": req.platform,
        "export_preset": req.export_preset,
        "title": req.title or clip.title,
        "caption": req.caption or clip.platform_metadata.tiktok_caption,
        "hashtags": req.hashtags or clip.platform_metadata.hashtags,
        "aspect_ratio": clip.aspect_ratio.value,
        "viral_score": clip.scores.overall,
        "download_path": f"/api/jobs/{req.job_id}/clips/{req.clip_id}/download",
    }

    if req.webhook_url.strip():
        try:
            r = httpx.post(req.webhook_url.strip(), json=payload, timeout=12.0)
            return {
                "ok": 200 <= r.status_code < 300,
                "status_code": r.status_code,
                "message": f"Published clip payload to webhook ({r.status_code}).",
                "payload": payload,
            }
        except Exception as err:
            raise HTTPException(status_code=502, detail=f"Webhook dispatch failed: {err}")

    platform_urls = {
        "tiktok": "https://www.tiktok.com/creator-center/upload",
        "reels": "https://www.instagram.com/",
        "shorts": "https://studio.youtube.com/",
        "linkedin": "https://www.linkedin.com/feed/",
        "webhook": "",
    }
    return {
        "ok": True,
        "message": f"Social publishing bundle prepared for {req.platform.upper()} ({req.export_preset}).",
        "upload_portal_url": platform_urls.get(req.platform, ""),
        "payload": payload,
    }


@app.get("/api/jobs/{job_id}/media/{subpath:path}")
def serve_job_media(job_id: str, subpath: str, request: Request) -> Response:
    base_dir = (settings.jobs_dir / job_id).resolve()
    target = (base_dir / subpath).resolve()
    if not str(target).startswith(str(base_dir)) or not target.exists() or not target.is_file():
        raise HTTPException(status_code=404, detail="Media file not found")

    mime, _ = mimetypes.guess_type(str(target))
    media_type = mime or "application/octet-stream"
    file_size = target.stat().st_size

    range_header = request.headers.get("range")
    if range_header and media_type.startswith("video/"):
        match = re.match(r"bytes=(\d+)-(\d*)", range_header)
        if match:
            start = int(match.group(1))
            end = int(match.group(2)) if match.group(2) else file_size - 1
            start = max(0, min(start, file_size - 1))
            end = max(start, min(end, file_size - 1))
            chunk_size = (end - start) + 1
            with target.open("rb") as f:
                f.seek(start)
                data = f.read(chunk_size)
            return Response(
                content=data,
                status_code=206,
                media_type=media_type,
                headers={
                    "Content-Range": f"bytes {start}-{end}/{file_size}",
                    "Accept-Ranges": "bytes",
                    "Content-Length": str(chunk_size),
                    "Cache-Control": "no-cache",
                },
            )

    return FileResponse(
        path=str(target),
        media_type=media_type,
        headers={"Accept-Ranges": "bytes", "Cache-Control": "no-cache"},
    )


_FRONTEND_DIST = Path(__file__).resolve().parent.parent.parent / "frontend" / "dist"
if _FRONTEND_DIST.exists() and _FRONTEND_DIST.is_dir():
    app.mount("/", StaticFiles(directory=str(_FRONTEND_DIST), html=True), name="frontend")
