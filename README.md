# ViralClip Studio — AI Viral Video Clipping Platform

An end-to-end AI-powered clipping studio that transforms long-form YouTube videos (or local uploads) into ranked, ready-to-post short-form reels for **TikTok**, **Instagram Reels**, and **YouTube Shorts**.

## Core Capabilities

- **YouTube & Local Ingestion (`yt-dlp` + `FFmpeg`)**: Validates YouTube URLs, retrieves creator metadata & license notices, and downloads HD streams cleanly.
- **Word-Level Transcription (`faster-whisper` + YouTube Captions Fallback)**: Generates accurate word-by-word timestamps locally on CPU (`int8`), enabling frame-accurate animated subtitles.
- **Multimodal Viral Hook & Moment Detection**:
  - Computes real audio RMS energy curves, vocal excitement spikes, and OpenCV visual motion/face activity.
  - Supports **Google Gemini** (`gemini-4-hydrogen` / `gemini-4-neon` via `google-genai`), **OpenAI** (`gpt-4o-mini`), and a built-in **Local Multimodal NLP** fallback (works with zero API keys).
  - Ranks clips 0–100 on **Hook Strength (1–3s)**, **Engagement**, **Pacing**, and **Shareability**, and generates platform-native titles, captions, CTAs, and trending hashtags.
- **Active Speaker Tracking & Smart Reframing (`OpenCV` + `FFmpeg`)**:
  - Automatically detects faces and active speaker jaw/mouth motion to pan/center speakers across `9:16`, `1:1`, and `16:9` aspect ratios, with smoothed stabilization or `Blur Fill` mode.
- **Animated Subtitles & Interactive Studio Modal**:
  - Supports **Hormozi Pop**, **Karaoke Glow**, **Neon Kinetic**, and **Minimal Clean** styles rendered into `.ass` & `.srt` and burned into downloadable HD MP4s.
  - Live HTML5 video preview with real-time synchronized caption overlay, trim controls, horizontal pan adjustment, and inline transcript editor.

## Quick Start

### 1. Backend (FastAPI + Python 3.13)
```powershell
cd backend
.\.venv\Scripts\python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 8000 --reload
```

### 2. Frontend (React + Vite + Tailwind)
```powershell
cd frontend
npm run dev
```

Or run `.\start.ps1` from the project root, then open `http://localhost:5173`.

### 3. Configure AI Keys (Optional)
Open the **Settings** drawer in the top-right corner of the UI (or copy `backend/.env.example` to `backend/.env`) to add a `GEMINI_API_KEY` or `OPENAI_API_KEY` and test the connection. Without external keys, the local `faster-whisper` + Multimodal Signal & NLP engine remains fully functional.

## Copyright & Terms Notice
ViralClip Studio displays original creator attribution and requires rights/permission or fair-use confirmation before ingesting YouTube URLs. Always respect creator copyrights and platform terms of service.
