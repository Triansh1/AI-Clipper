from __future__ import annotations

import re
from pathlib import Path
from typing import List, Optional, Tuple

from app.models import TranscriptSegment, WordTiming


_WHISPER_CACHE = {}


def _get_whisper_model(model_size: str):
    import os
    from faster_whisper import WhisperModel

    if model_size not in _WHISPER_CACHE:
        # CPU int8 with multi-thread optimization for rapid transcription
        _WHISPER_CACHE[model_size] = WhisperModel(
            model_size,
            device="cpu",
            compute_type="int8",
            cpu_threads=min(8, os.cpu_count() or 4),
        )
    return _WHISPER_CACHE[model_size]


def transcribe_with_whisper(
    audio_wav_path: Path,
    model_size: str = "base",
) -> Tuple[List[TranscriptSegment], str]:
    """
    Transcribe local WAV audio using faster-whisper with genuine word-level timestamps.
    Uses beam_size=1 for 3-4x faster CPU throughput with crisp word alignments.
    """
    model = _get_whisper_model(model_size)
    segments_iter, info = model.transcribe(
        str(audio_wav_path),
        beam_size=1,
        best_of=1,
        word_timestamps=True,
        vad_filter=True,
        vad_parameters={"min_silence_duration_ms": 400},
    )

    results: List[TranscriptSegment] = []
    for idx, seg in enumerate(segments_iter, start=1):
        words: List[WordTiming] = []
        if seg.words:
            for w in seg.words:
                token = (w.word or "").strip()
                if not token:
                    continue
                words.append(
                    WordTiming(
                        word=token,
                        start=round(float(w.start), 3),
                        end=round(max(float(w.end), float(w.start) + 0.05), 3),
                        confidence=round(float(getattr(w, "probability", 1.0) or 1.0), 3),
                    )
                )
        text = (seg.text or "").strip()
        if not text and words:
            text = " ".join(w.word for w in words)
        if not text:
            continue
        if not words:
            words = _synthesize_word_timings(text, float(seg.start), float(seg.end))

        results.append(
            TranscriptSegment(
                id=idx,
                start=round(float(seg.start), 3),
                end=round(float(seg.end), 3),
                text=text,
                words=words,
            )
        )

    lang = getattr(info, "language", "en") or "en"
    return results, f"faster-whisper ({model_size}, {lang})"


def fetch_youtube_captions_fallback(video_id: str) -> Optional[List[TranscriptSegment]]:
    """
    Fetch YouTube transcript via youtube-transcript-api as fast fallback
    if Whisper produces zero speech (or fails) on a YouTube video.
    """
    try:
        from youtube_transcript_api import YouTubeTranscriptApi

        ytt_api = YouTubeTranscriptApi()
        transcript_list = ytt_api.list(video_id)
        transcript = None
        for lang_codes in (["en", "en-US", "en-GB"],):
            try:
                transcript = transcript_list.find_transcript(lang_codes)
                break
            except Exception:
                pass
        if transcript is None:
            for t in transcript_list:
                transcript = t
                break
        if transcript is None:
            return None

        raw = transcript.fetch()
        parsed_items: List[Tuple[float, float, str]] = []
        for item in raw:
            text = re.sub(r"\s+", " ", getattr(item, "text", None) or item["text"]).strip()
            text = re.sub(r"\[[^\]]+\]", "", text).strip()
            if not text:
                continue
            start = float(getattr(item, "start", None) if hasattr(item, "start") else item["start"])
            dur = float(getattr(item, "duration", None) if hasattr(item, "duration") else item["duration"])
            parsed_items.append((start, start + max(dur, 0.3), text))

        segments: List[TranscriptSegment] = []
        for idx, (start, raw_end, text) in enumerate(parsed_items, start=1):
            # Clamp YouTube rolling caption overlap strictly before next segment starts
            if idx < len(parsed_items):
                next_start = parsed_items[idx][0]
                end = min(raw_end, max(start + 0.15, next_start - 0.02))
            else:
                end = raw_end
            end = round(max(start + 0.12, end), 3)
            segments.append(
                TranscriptSegment(
                    id=idx,
                    start=round(start, 3),
                    end=end,
                    text=text,
                    words=_synthesize_word_timings(text, start, end),
                )
            )
        return segments if segments else None
    except Exception:
        return None


def _synthesize_word_timings(text: str, start: float, end: float) -> List[WordTiming]:
    tokens = [t for t in text.split() if t]
    if not tokens:
        return []
    total_chars = sum(max(len(t), 1) for t in tokens)
    dur = max(end - start, 0.2 * len(tokens))
    cursor = start
    words: List[WordTiming] = []
    for tok in tokens:
        share = (max(len(tok), 1) / total_chars) * dur
        w_end = min(end, cursor + max(share, 0.06))
        words.append(
            WordTiming(
                word=tok,
                start=round(cursor, 3),
                end=round(max(w_end, cursor + 0.05), 3),
                confidence=0.85,
            )
        )
        cursor = w_end
    return words


def transcribe_audio_or_captions(
    audio_wav_path: Path,
    whisper_model: str = "base",
    youtube_video_id: Optional[str] = None,
) -> Tuple[List[TranscriptSegment], str]:
    """
    Primary: real faster-whisper word-level transcription.
    Fallback: YouTube captions if Whisper fails or returns empty.
    """
    try:
        segs, label = transcribe_with_whisper(audio_wav_path, model_size=whisper_model)
        if segs:
            return segs, label
    except Exception as whisper_err:
        if youtube_video_id:
            yt_segs = fetch_youtube_captions_fallback(youtube_video_id)
            if yt_segs:
                return yt_segs, "youtube-captions-fallback"
        raise RuntimeError(f"Transcription failed: {whisper_err}") from whisper_err

    if youtube_video_id:
        yt_segs = fetch_youtube_captions_fallback(youtube_video_id)
        if yt_segs:
            return yt_segs, "youtube-captions-fallback"

    return [], "no-speech-detected"
