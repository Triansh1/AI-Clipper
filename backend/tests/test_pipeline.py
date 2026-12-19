from __future__ import annotations

import math
import struct
import subprocess
import wave
from pathlib import Path

import cv2
import numpy as np
from fastapi.testclient import TestClient

from app.config import RuntimeSecrets
from app.main import app
from app.models import (
    AspectRatio,
    ReframeMode,
    SubtitleCustomization,
    SubtitleStyle,
    TranscriptSegment,
    VideoMetadata,
    WordTiming,
)
from app.services.ai_analyzer import analyze_viral_moments
from app.services.audio_vision import compute_audio_energy_curve
from app.services.ffmpeg_utils import check_ffmpeg_capabilities, get_ffmpeg_exe, probe_video, render_clip_ffmpeg
from app.services.hook_banner import generate_hook_banner_png
from app.services.reframer import (
    _cluster_corner_faces,
    _compute_dual_cam_layout,
    compute_crop_trajectory,
    get_target_dimensions,
)
from app.services.subtitle_gen import generate_ass_file, generate_srt_file
from app.services.youtube import extract_youtube_video_id


def _create_synthetic_video(out_mp4: Path, duration_sec: float = 12.0, fps: int = 24) -> Path:
    """Create a real 1280x720 MP4 with moving subject + audio tone peaks using OpenCV & FFmpeg."""
    temp_avi = out_mp4.with_suffix(".raw.avi")
    temp_wav = out_mp4.with_suffix(".raw.wav")
    w, h = 1280, 720
    fourcc = cv2.VideoWriter_fourcc(*"MJPG")
    writer = cv2.VideoWriter(str(temp_avi), fourcc, fps, (w, h))

    total_frames = int(duration_sec * fps)
    for f in range(total_frames):
        frame = np.zeros((h, w, 3), dtype=np.uint8)
        frame[:] = (18, 18, 28)
        # Moving bright subject simulating speaker panning horizontally
        cx = int(w * (0.25 + 0.5 * (0.5 + 0.5 * math.sin(f / 20.0))))
        cy = h // 2
        cv2.circle(frame, (cx, cy), 95, (210, 180, 150), -1)
        cv2.circle(frame, (cx - 28, cy - 20), 12, (30, 30, 30), -1)
        cv2.circle(frame, (cx + 28, cy - 20), 12, (30, 30, 30), -1)
        cv2.ellipse(frame, (cx, cy + 30), (35, 16), 0, 0, 180, (40, 40, 60), 4)
        writer.write(frame)
    writer.release()

    # Generate 16kHz WAV with dynamic amplitude bursts
    sr = 16000
    n_samples = int(duration_sec * sr)
    t = np.linspace(0, duration_sec, n_samples, endpoint=False)
    envelope = np.where((t > 2.0) & (t < 4.5), 0.85, 0.25)
    envelope = np.where((t > 7.5) & (t < 9.5), 0.95, envelope)
    audio = (np.sin(2 * np.pi * 440.0 * t) * envelope * 20000).astype(np.int16)
    with wave.open(str(temp_wav), "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(sr)
        wf.writeframes(audio.tobytes())

    exe = get_ffmpeg_exe()
    subprocess.run(
        [
            exe,
            "-y",
            "-i",
            str(temp_avi),
            "-i",
            str(temp_wav),
            "-c:v",
            "libx264",
            "-pix_fmt",
            "yuv420p",
            "-c:a",
            "aac",
            "-shortest",
            str(out_mp4),
        ],
        check=True,
        capture_output=True,
    )
    temp_avi.unlink(missing_ok=True)
    temp_wav.unlink(missing_ok=True)
    return out_mp4


def test_youtube_url_parsing():
    assert extract_youtube_video_id("https://www.youtube.com/watch?v=dQw4w9WgXcQ") == "dQw4w9WgXcQ"
    assert extract_youtube_video_id("https://youtu.be/dQw4w9WgXcQ?t=10") == "dQw4w9WgXcQ"
    assert extract_youtube_video_id("https://www.youtube.com/shorts/abc123XYZ") == "abc123XYZ"


def test_ffmpeg_available():
    ok, _ = check_ffmpeg_capabilities()
    assert ok is True

    import yt_dlp
    from app.services.ffmpeg_utils import get_ytdlp_ffmpeg_location

    loc = get_ytdlp_ffmpeg_location()
    ydl = yt_dlp.YoutubeDL({"ffmpeg_location": loc, "quiet": True})
    pp = yt_dlp.postprocessor.FFmpegMergerPP(ydl)
    assert pp.available is True


def test_subtitle_and_reframe_and_render(tmp_path: Path):
    src = _create_synthetic_video(tmp_path / "sample.mp4", duration_sec=8.0)
    probe = probe_video(src)
    assert probe["width"] == 1280
    assert probe["height"] == 720
    assert probe["duration"] >= 7.0

    segs = [
        TranscriptSegment(
            id=1,
            start=0.5,
            end=3.5,
            text="Why nobody talks about this viral hook trick!",
            words=[
                WordTiming(word="Why", start=0.5, end=0.8),
                WordTiming(word="nobody", start=0.8, end=1.2),
                WordTiming(word="talks", start=1.2, end=1.6),
                WordTiming(word="about", start=1.6, end=2.0),
                WordTiming(word="this", start=2.0, end=2.4),
                WordTiming(word="viral", start=2.4, end=2.9),
                WordTiming(word="hook", start=2.9, end=3.2),
                WordTiming(word="trick!", start=3.2, end=3.5),
            ],
        )
    ]

    ass_path = generate_ass_file(
        segs,
        SubtitleCustomization(style=SubtitleStyle.HORMOZI_POP),
        get_target_dimensions(AspectRatio.VERTICAL),
        tmp_path / "clip.ass",
    )
    srt_path = generate_srt_file(segs, tmp_path / "clip.srt")
    assert ass_path.exists() and "Dialogue:" in ass_path.read_text(encoding="utf-8")
    assert srt_path.exists() and "Why nobody talks" in srt_path.read_text(encoding="utf-8")

    for ar in (AspectRatio.VERTICAL, AspectRatio.SQUARE, AspectRatio.LANDSCAPE):
        rects, focus, blur, split_layout = compute_crop_trajectory(
            src,
            start=0.0,
            end=5.0,
            src_w=1280,
            src_h=720,
            aspect_ratio=ar,
            reframe_mode=ReframeMode.SPEAKER_TRACK,
        )
        assert not blur
        assert len(focus) > 0
        if ar == AspectRatio.VERTICAL:
            assert split_layout is not None and split_layout.get("mode") == "centered_gaming"

        out_mp4 = tmp_path / f"out_{ar.value.replace(':', 'x')}.mp4"
        thumb = tmp_path / f"thumb_{ar.value.replace(':', 'x')}.jpg"
        render_clip_ffmpeg(
            source_video=src,
            output_video=out_mp4,
            thumbnail_path=thumb,
            start=0.0,
            end=5.0,
            target_size=get_target_dimensions(ar),
            crop_rects=rects,
            blur_fill=False,
            split_layout=split_layout,
            ass_subtitle_path=ass_path,
        )
        assert out_mp4.exists() and out_mp4.stat().st_size > 10000
        out_probe = probe_video(out_mp4)
        exp_w, exp_h = get_target_dimensions(ar)
        assert out_probe["width"] == exp_w
        assert out_probe["height"] == exp_h

    # Verify explicit Split Speaker-Top + Gameplay-Bottom layout + non-overlapping ASS subtitles
    overlap_segs = [
        TranscriptSegment(id=1, start=0.0, end=3.5, text="First overlapping YouTube caption line"),
        TranscriptSegment(id=2, start=1.2, end=4.8, text="Second overlapping YouTube caption line"),
        TranscriptSegment(id=3, start=3.0, end=6.0, text="Third overlapping YouTube caption line"),
    ]
    no_overlap_ass = generate_ass_file(
        overlap_segs,
        SubtitleCustomization(style=SubtitleStyle.HORMOZI_POP),
        (1080, 1920),
        tmp_path / "no_overlap.ass",
    )
    ass_lines = [
        ln for ln in no_overlap_ass.read_text(encoding="utf-8").splitlines()
        if ln.startswith("Dialogue: 0,")
    ]
    assert len(ass_lines) >= 3
    prev_e = 0.0
    for ln in ass_lines:
        parts = ln.split(",", 4)
        def _t(s):
            h, m, sec = s.split(":")
            return int(h) * 3600 + int(m) * 60 + float(sec)
        st, en = _t(parts[1]), _t(parts[2])
        assert st >= prev_e - 0.005, f"Overlapping ASS dialogue: {st} < {prev_e}"
        prev_e = en

    s_rects, s_focus, s_blur, s_split = compute_crop_trajectory(
        src,
        start=0.0,
        end=4.0,
        src_w=1280,
        src_h=720,
        aspect_ratio=AspectRatio.VERTICAL,
        reframe_mode=ReframeMode.SPLIT_GAMEPLAY,
    )
    assert s_split is not None
    assert s_split["top_h"] < s_split["bot_h"]  # Gameplay is the major chunk (~70%)
    split_mp4 = tmp_path / "split_out.mp4"
    render_clip_ffmpeg(
        source_video=src,
        output_video=split_mp4,
        thumbnail_path=tmp_path / "split_thumb.jpg",
        start=0.0,
        end=4.0,
        target_size=(1080, 1920),
        crop_rects=s_rects,
        blur_fill=s_blur,
        split_layout=s_split,
        ass_subtitle_path=no_overlap_ass,
    )
    sp_probe = probe_video(split_mp4)
    assert sp_probe["width"] == 1080 and sp_probe["height"] == 1920

    # Verify wide_split + Pillow opening hook banner PNG overlay
    banner_png = generate_hook_banner_png(
        "The crazy clutch nobody saw coming",
        (1080, 1920),
        tmp_path / "hook_banner.png",
    )
    assert banner_png.exists() and banner_png.stat().st_size > 1000
    w_rects, w_focus, w_blur, w_split = compute_crop_trajectory(
        src,
        start=0.0,
        end=4.0,
        src_w=1280,
        src_h=720,
        aspect_ratio=AspectRatio.VERTICAL,
        reframe_mode=ReframeMode.WIDE_SPLIT,
    )
    assert w_split is not None
    assert w_split.get("mode") == "wide_split"
    wide_mp4 = tmp_path / "wide_out.mp4"
    render_clip_ffmpeg(
        source_video=src,
        output_video=wide_mp4,
        thumbnail_path=tmp_path / "wide_thumb.jpg",
        start=0.0,
        end=4.0,
        target_size=(1080, 1920),
        crop_rects=w_rects,
        blur_fill=w_blur,
        split_layout=w_split,
        ass_subtitle_path=no_overlap_ass,
        hook_banner_path=banner_png,
        peak_times=[2.6],
    )
    wd_probe = probe_video(wide_mp4)
    assert wd_probe["width"] == 1080 and wd_probe["height"] == 1920

    # Verify spatial corner-face clustering + 2 Cams Top (dual_cam_split) rendering
    dual_boxes = (
        [(0.12, 0.18, 0.06, 0.12)] * 5
        + [(0.86, 0.18, 0.06, 0.12)] * 5
    )
    clusters = _cluster_corner_faces(dual_boxes, n_frames=6)
    assert len(clusters) == 2
    dual_cfg = _compute_dual_cam_layout(1280, 720, 1080, 1920, clusters[0], clusters[1])
    assert dual_cfg["mode"] == "dual_cam_split"
    assert dual_cfg["left_rect"][0] < dual_cfg["right_rect"][0]
    dual_mp4 = tmp_path / "dual_out.mp4"
    render_clip_ffmpeg(
        source_video=src,
        output_video=dual_mp4,
        thumbnail_path=tmp_path / "dual_thumb.jpg",
        start=0.0,
        end=4.0,
        target_size=(1080, 1920),
        split_layout=dual_cfg,
        ass_subtitle_path=no_overlap_ass,
        hook_banner_path=banner_png,
    )
    dl_probe = probe_video(dual_mp4)
    assert dl_probe["width"] == 1080 and dl_probe["height"] == 1920


def test_viral_hook_analyzer_ranking():
    meta = VideoMetadata(
        video_id="vid1",
        title="How I Built a Viral Channel",
        channel="CreatorLab",
        duration=60.0,
    )
    segs = [
        TranscriptSegment(id=1, start=0.0, end=8.0, text="Why do 99% of creators fail in the first 3 seconds? Watch this crazy breakdown!"),
        TranscriptSegment(id=2, start=8.2, end=20.0, text="The secret is opening with an immediate curiosity gap and fast pacing."),
        TranscriptSegment(id=3, start=25.0, end=36.0, text="Here is some routine background setup details about microphones."),
        TranscriptSegment(id=4, start=36.5, end=48.0, text="Nothing too wild happening in this middle section of the talk."),
    ]
    curve = [0.85 if i < 20 else 0.35 for i in range(100)]
    clips, provider, video_ctx, dups_removed = analyze_viral_moments(
        video=meta,
        segments=segs,
        audio_curve=curve,
        audio_spikes=[2.0, 5.0],
        motion_scores=[0.6] * 50,
        secrets=RuntimeSecrets(),
        aspect_ratio=AspectRatio.VERTICAL,
        reframe_mode=ReframeMode.SPEAKER_TRACK,
        subtitle_style=SubtitleStyle.HORMOZI_POP,
        max_clips=2,
        min_clip_duration=15,
        max_clip_duration=30,
    )
    assert provider == "local-multimodal-nlp"
    assert len(clips) >= 1
    assert clips[0].rank == 1
    assert clips[0].scores.hook_strength >= clips[-1].scores.hook_strength
    assert 0 <= clips[0].scores.curiosity_score <= 100
    assert 0 <= clips[0].scores.emotional_impact <= 100
    assert 0 <= clips[0].scores.retention_prediction <= 100
    assert len(clips[0].platform_metadata.hook_variations) >= 2
    assert video_ctx.summary and len(video_ctx.main_topics) >= 1
    assert len(clips[0].platform_metadata.hashtags) >= 3


def test_api_health_and_settings():
    client = TestClient(app)
    r = client.get("/api/health")
    assert r.status_code == 200
    assert r.json()["status"] == "ok"
    assert r.json()["ffmpeg"] is True

    s = client.get("/api/settings")
    assert s.status_code == 200
    assert "gemini_model" in s.json()


def test_end_to_end_upload_and_rerender(tmp_path: Path, monkeypatch):
    import time
    from app import config as cfg

    # Isolate job artifacts in tmp_path
    monkeypatch.setattr(cfg.settings, "data_dir", str(tmp_path / "data"))

    # Mock faster-whisper so CI/test doesn't download HuggingFace weights during unit test
    from app.services import pipeline as pl

    def fake_transcribe(audio_wav_path, whisper_model="base", youtube_video_id=None):
        segs = [
            TranscriptSegment(
                id=1,
                start=0.5,
                end=4.5,
                text="Why do 99% of creators miss this viral hook trick?",
                words=[
                    WordTiming(word="Why", start=0.5, end=0.9),
                    WordTiming(word="do", start=0.9, end=1.2),
                    WordTiming(word="99%", start=1.2, end=1.7),
                    WordTiming(word="of", start=1.7, end=2.0),
                    WordTiming(word="creators", start=2.0, end=2.7),
                    WordTiming(word="miss", start=2.7, end=3.1),
                    WordTiming(word="this", start=3.1, end=3.5),
                    WordTiming(word="viral", start=3.5, end=4.0),
                    WordTiming(word="trick?", start=4.0, end=4.5),
                ],
            ),
            TranscriptSegment(
                id=2,
                start=4.8,
                end=10.5,
                text="The secret is pairing high-energy pacing with kinetic captions!",
                words=[
                    WordTiming(word="The", start=4.8, end=5.1),
                    WordTiming(word="secret", start=5.1, end=5.7),
                    WordTiming(word="is", start=5.7, end=6.0),
                    WordTiming(word="pairing", start=6.0, end=6.7),
                    WordTiming(word="high-energy", start=6.7, end=7.8),
                    WordTiming(word="pacing", start=7.8, end=8.6),
                    WordTiming(word="with", start=8.6, end=9.1),
                    WordTiming(word="kinetic", start=9.1, end=9.8),
                    WordTiming(word="captions!", start=9.8, end=10.5),
                ],
            ),
        ]
        return segs, "test-word-transcript"

    monkeypatch.setattr(pl, "transcribe_audio_or_captions", fake_transcribe)

    sample = _create_synthetic_video(tmp_path / "e2e_input.mp4", duration_sec=11.0)
    client = TestClient(app)

    with sample.open("rb") as f:
        res = client.post(
            "/api/jobs/upload",
            files={"file": ("e2e_input.mp4", f, "video/mp4")},
            data={
                "aspect_ratio": "9:16",
                "reframe_mode": "speaker_track",
                "subtitle_style": "hormozi_pop",
                "max_clips": "2",
                "min_clip_duration": "8",
                "max_clip_duration": "15",
            },
        )
    assert res.status_code == 200
    job_id = res.json()["job_id"]

    job_data = None
    for _ in range(90):
        jr = client.get(f"/api/jobs/{job_id}")
        assert jr.status_code == 200
        job_data = jr.json()
        if job_data["stage"] in ("completed", "failed"):
            break
        time.sleep(0.5)

    assert job_data is not None
    assert job_data["stage"] == "completed", f"Job failed: {job_data.get('error')}"
    assert len(job_data["clips"]) >= 1
    assert len(job_data["audio_energy_curve"]) > 0

    clip = job_data["clips"][0]
    dl = client.get(f"/api/jobs/{job_id}/clips/{clip['id']}/download")
    assert dl.status_code == 200
    assert len(dl.content) > 10000

    # Re-render the clip to 1:1 square with blur_fill and karaoke_glow
    patch_res = client.patch(
        f"/api/jobs/{job_id}/clips/{clip['id']}",
        json={
            "aspect_ratio": "1:1",
            "reframe_mode": "blur_fill",
            "subtitle_config": {
                "enabled": True,
                "style": "karaoke_glow",
                "font_size": 58,
                "position": "middle",
                "primary_color": "#FFFFFF",
                "highlight_color": "#00F5D4",
                "outline_color": "#09090B",
                "max_words_per_line": 3,
                "uppercase": True,
            },
        },
    )
    assert patch_res.status_code == 200
    updated_clip = patch_res.json()
    assert updated_clip["aspect_ratio"] == "1:1"
    assert updated_clip["reframe_mode"] == "blur_fill"

    rerendered_mp4 = tmp_path / "data" / "jobs" / job_id / "clips" / f"{clip['id']}.mp4"
    assert rerendered_mp4.exists()
    p = probe_video(rerendered_mp4)
    assert p["width"] == 1080
    assert p["height"] == 1080

    # Test export-zip, export-selected-zip, feedback learning, schedule, publish, and delete
    zip_res = client.get(f"/api/jobs/{job_id}/export-zip")
    assert zip_res.status_code == 200
    assert len(zip_res.content) > 1000

    sel_zip_res = client.post(
        f"/api/jobs/{job_id}/export-selected-zip",
        json={"clip_ids": [clip["id"]]},
    )
    assert sel_zip_res.status_code == 200
    assert len(sel_zip_res.content) > 1000

    sel_get_res = client.get(f"/api/jobs/{job_id}/export-selected-zip?clip_ids={clip['id']}")
    assert sel_get_res.status_code == 200
    assert "attachment;" in (sel_get_res.headers.get("content-disposition") or "").lower()
    assert len(sel_get_res.content) > 1000
    import io, zipfile
    with zipfile.ZipFile(io.BytesIO(sel_get_res.content), "r") as zf:
        names = set(zf.namelist())
        assert "captions.txt" in names and "social_posts.json" in names
        assert "TikTok:" in zf.read("captions.txt").decode("utf-8")
    assert clip["platform_metadata"]["tiktok_caption"]
    assert clip["platform_metadata"]["reels_caption"]
    assert clip["platform_metadata"]["youtube_description"]
    assert len(clip["platform_metadata"]["hook_variations"]) >= 2

    fb_res = client.post(
        f"/api/jobs/{job_id}/clips/{clip['id']}/feedback",
        json={"views": 1200, "likes": 180, "avg_watch_pct": 82.5, "feedback_rating": 1},
    )
    assert fb_res.status_code == 200
    assert fb_res.json()["performance"]["feedback_rating"] == 1

    sched_res = client.post(
        "/api/schedule",
        json={
            "job_id": job_id,
            "clip_id": clip["id"],
            "platform": "tiktok",
            "export_preset": "tiktok_hd",
            "scheduled_at": "2099-01-01T12:00:00Z",
        },
    )
    assert sched_res.status_code == 200
    sched_id = sched_res.json()["id"]
    del_sched = client.delete(f"/api/schedule/{sched_id}")
    assert del_sched.status_code == 200

    pub_res = client.post(
        "/api/publish",
        json={"job_id": job_id, "clip_id": clip["id"], "platform": "tiktok"},
    )
    assert pub_res.status_code == 200
    assert pub_res.json()["ok"] is True

    del_job = client.delete(f"/api/jobs/{job_id}")
    assert del_job.status_code == 200
    assert del_job.json()["ok"] is True


def test_languages_templates_batch30_broll_and_text_cut(tmp_path: Path):
    from app.models import ContentTemplate
    from app.services.broll import generate_broll_for_clip
    from app.services.speaker_diarization import assign_speakers_to_transcript
    from app.services.subtitle_gen import compute_keep_ranges
    from app.services.translator_dubber import SUPPORTED_LANGUAGES

    client = TestClient(app)
    langs = client.get("/api/languages")
    assert langs.status_code == 200
    assert len(langs.json()) >= 100
    assert len(SUPPORTED_LANGUAGES) >= 100

    tpls = client.get("/api/templates")
    assert tpls.status_code == 200
    assert len(tpls.json()["content_templates"]) >= 6
    assert len(tpls.json()["brand_templates"]) >= 3

    # Test batch 30+ clipping on a 25-minute synthetic transcript with distinct topics
    topics_pool = [
        "camera lenses lighting", "startup fundraising pitch", "neural networks clusters",
        "marathon running nutrition", "cooking pasta sourdough", "electric vehicles battery",
        "architecture minimalist concrete", "podcast editing retention", "cybersecurity encryption zero",
        "travel photography drones", "chess tactics grandmaster", "guitar chords improvisation",
        "investing dividends compounding", "gardening tomatoes sunlight", "space rockets mars",
        "marine biology coral", "quantum computing qubits", "robotics actuators sensors",
        "typography editorial grids", "violin acoustics resonance", "glacier geology climate",
        "coffee roasting espresso", "origami geometric folds", "wind turbines offshore",
        "biotech crispr genomics", "cinema color grading", "pottery kiln glazing",
        "aerodynamics supersonic wings", "linguistics syntax phonetics", "astronomy exoplanets telescopes",
        "psychology habit loops", "history aqueducts bronze", "chemistry catalysis polymers",
        "boxing footwork cardio", "cycling peloton cadence", "piano counterpoint harmony",
    ]
    long_segs = [
        TranscriptSegment(
            id=i + 1,
            start=i * 22.0,
            end=i * 22.0 + 20.0,
            text=f"Tip {i + 1}: {topics_pool[i % len(topics_pool)]} breakthrough item_{i} code_{i * 17}",
            speaker=f"Speaker {(i % 2) + 1}",
        )
        for i in range(45)
    ]
    meta = VideoMetadata(video_id="long1", title="Long Podcast", channel="Host", duration=1050.0)
    batch_clips, _, _, _ = analyze_viral_moments(
        video=meta,
        segments=long_segs,
        audio_curve=[0.8] * 2100,
        audio_spikes=[10.0, 50.0, 120.0],
        motion_scores=[0.6] * 1050,
        secrets=RuntimeSecrets(),
        aspect_ratio=AspectRatio.VERTICAL,
        reframe_mode=ReframeMode.SPEAKER_TRACK,
        subtitle_style=SubtitleStyle.HORMOZI_POP,
        content_template=ContentTemplate.PODCAST,
        max_clips=32,
        min_clip_duration=15,
        max_clip_duration=30,
    )
    assert len(batch_clips) >= 30

    # Test speaker diarization + text-based cut range calculation + B-roll generation
    sample = _create_synthetic_video(tmp_path / "cut_src.mp4", duration_sec=8.0)
    wav = tmp_path / "audio.wav"
    from app.services.ffmpeg_utils import extract_audio_wav

    extract_audio_wav(sample, wav)
    segs = [
        TranscriptSegment(
            id=1,
            start=0.5,
            end=3.5,
            text="Keep this awesome opening hook",
            words=[
                WordTiming(word="Keep", start=0.5, end=1.1),
                WordTiming(word="this", start=1.1, end=1.6),
                WordTiming(word="awesome", start=1.6, end=2.5),
                WordTiming(word="hook", start=2.5, end=3.5),
            ],
        ),
        TranscriptSegment(
            id=2,
            start=3.6,
            end=6.0,
            text="Delete this filler tangent",
            deleted=True,
        ),
        TranscriptSegment(
            id=3,
            start=6.1,
            end=7.8,
            text="And keep the strong payoff ending",
        ),
    ]
    attributed, speakers, emotions = assign_speakers_to_transcript(segs, wav)
    assert len(attributed) == 3
    assert len(speakers) >= 1
    assert len(emotions) >= 1

    keeps = compute_keep_ranges(segs, 8.0)
    assert keeps is not None and len(keeps) >= 2

    out_cut = tmp_path / "cut_out.mp4"
    render_clip_ffmpeg(
        source_video=sample,
        output_video=out_cut,
        thumbnail_path=tmp_path / "cut_thumb.jpg",
        start=0.0,
        end=8.0,
        target_size=(720, 1280),
        keep_ranges=keeps,
    )
    cut_probe = probe_video(out_cut)
    assert cut_probe["duration"] < 6.5  # Filler segment was physically spliced out

    broll_items = generate_broll_for_clip(
        job_id="testjob",
        clip_id="c1",
        segments=segs,
        clip_duration=8.0,
        broll_dir=tmp_path / "broll",
        max_items=1,
    )
    assert len(broll_items) >= 1
    assert Path(broll_items[0].media_path).exists()


def test_duplicate_detection_analytics_and_scheduler(tmp_path: Path, monkeypatch):
    from app import config as cfg
    from app.models import ClipSegment, PlatformMetadata, ViralScoreBreakdown
    from app.services.ai_analyzer import deduplicate_clips
    from app.services.analytics_store import get_learned_preferences

    monkeypatch.setattr(cfg.settings, "data_dir", str(tmp_path / "data"))

    # Duplicate detection test
    base_meta = PlatformMetadata(
        tiktok_title="t", tiktok_caption="c", reels_caption="r", shorts_title="s"
    )
    base_scores = ViralScoreBreakdown(
        overall=85, hook_strength=85, engagement=85, curiosity_score=80,
        emotional_impact=80, retention_prediction=82, pacing=84, shareability=82
    )
    c1 = ClipSegment(
        id="c1", rank=1, title="Clip 1", category="Funny", start=10, end=35, duration=25,
        hook_quote="Why creators fail", hook_analysis="h", why_viral="w",
        scores=base_scores, platform_metadata=base_meta,
        transcript_segments=[TranscriptSegment(id=1, start=0, end=5, text="Why creators fail with viral hooks every single time")],
    )
    c2_dup = c1.model_copy(update={"id": "c2", "start": 100, "end": 125})  # identical text at different timestamp
    c3_unique = c1.model_copy(
        update={
            "id": "c3",
            "start": 200,
            "end": 225,
            "transcript_segments": [TranscriptSegment(id=1, start=0, end=5, text="Completely different storytelling twist about robots")],
        }
    )
    unique, removed = deduplicate_clips([c1, c2_dup, c3_unique])
    assert len(unique) == 2
    assert removed == 1

    # Export presets, analytics, feedback & scheduler API test
    client = TestClient(app)
    presets = client.get("/api/export-presets")
    assert presets.status_code == 200
    assert "tiktok_hd" in presets.json()

    analytics = client.get("/api/analytics")
    assert analytics.status_code == 200
    assert "learned_preferences" in analytics.json()
    assert get_learned_preferences()["rated_count"] == 0

    sched_list = client.get("/api/schedule")
    assert sched_list.status_code == 200
    assert isinstance(sched_list.json(), list)
