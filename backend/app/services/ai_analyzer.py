from __future__ import annotations

from collections import Counter
import json
import re
import uuid
from typing import Dict, List, Optional, Set, Tuple

from pydantic import BaseModel, Field

from app.config import RuntimeSecrets
from app.models import (
    AspectRatio,
    BrandTemplate,
    ClipSegment,
    ContentTemplate,
    PlatformMetadata,
    ReframeMode,
    SubtitleCustomization,
    SubtitleStyle,
    TranscriptSegment,
    VideoContextAnalysis,
    VideoMetadata,
    ViralScoreBreakdown,
)
from app.services.analytics_store import get_learned_preferences
from app.services.brand_store import CONTENT_TEMPLATE_PROFILES


class _LLMClipItem(BaseModel):
    title: str
    category: str = Field(description="One of: Funny, Emotional, Storytelling, Highlight, Debate, Insight")
    topic: str = Field(default="Core Highlight")
    emotion: str = Field(default="Engaging")
    story_arc: str = Field(default="Hook -> Insight -> Payoff")
    retention_note: str = Field(default="Strong early hook sustains watch-through.")
    start: float
    end: float
    hook_quote: str
    hook_analysis: str
    why_viral: str
    hook_strength: int = Field(ge=0, le=100)
    engagement: int = Field(ge=0, le=100)
    curiosity_score: int = Field(default=75, ge=0, le=100)
    emotional_impact: int = Field(default=75, ge=0, le=100)
    retention_prediction: int = Field(default=76, ge=0, le=100)
    pacing: int = Field(ge=0, le=100)
    shareability: int = Field(ge=0, le=100)
    hook_variations: List[str] = Field(default_factory=list)
    tiktok_title: str
    tiktok_caption: str
    reels_caption: str
    shorts_title: str
    youtube_description: str = ""
    linkedin_caption: str = ""
    hashtags: List[str]
    cta_line: str


class _LLMClipPlan(BaseModel):
    context_summary: str = ""
    context_tone: str = "Conversational"
    main_topics: List[str] = Field(default_factory=list)
    audience_persona: str = "Creators & Curious Viewers"
    story_arcs: List[str] = Field(default_factory=list)
    clips: List[_LLMClipItem]


HOOK_OPENERS = (
    "why ", "how ", "wait ", "stop ", "never ", "nobody ", "everyone ",
    "the secret", "here's why", "here is why", "you won't believe", "i tried",
    "this is why", "the truth", "imagine ", "listen ", "look ", "actually ",
    "do not ", "don't ", "what happens", "biggest mistake",
)

CURIOSITY_TRIGGERS = (
    "secret", "nobody", "truth", "why", "how", "hidden", "mistake",
    "turns out", "until", "wait", "actually", "myth", "surprising",
)

EMOTION_HUMOR_WORDS = {
    "hilarious", "funny", "laugh", "haha", "crazy", "insane", "unbelievable",
    "shocking", "wild", "wtf", "bro", "literally", "actually", "honestly",
    "secret", "mistake", "scary", "genius", "mindblown", "broken", "disaster",
    "awkward", "love", "hate", "obsessed", "brutal", "iconic", "plot twist",
    "never", "always", "everyone", "nobody", "million", "viral", "free",
}

STORY_TRANSITIONS = (
    "and then", "suddenly", "turns out", "the moment", "that's when",
    "so basically", "what happened", "after that", "at first", "until",
)

STOPWORDS = {
    "this", "that", "with", "from", "have", "what", "when", "your", "about",
    "they", "will", "just", "like", "into", "were", "been", "then", "than",
    "because", "really", "actually", "literally", "there", "their", "would",
    "could", "should", "which", "where", "something", "people", "every",
}


def _extract_topics_locally(video: VideoMetadata, segments: List[TranscriptSegment]) -> VideoContextAnalysis:
    all_text = (video.title + " " + " ".join(s.text for s in segments)).lower()
    tokens = [
        re.sub(r"[^a-z0-9]", "", w)
        for w in all_text.split()
    ]
    freq = Counter(t for t in tokens if len(t) >= 4 and t not in STOPWORDS)
    main_topics = [w.capitalize() for w, _ in freq.most_common(6)]

    emotions = Counter(s.emotion for s in segments if s.emotion and s.emotion != "Neutral")
    dominant_tone = emotions.most_common(1)[0][0] if emotions else "Informative & Conversational"

    story_arcs = []
    if segments:
        n = len(segments)
        for label, idx in [("Opening Hook", 0), ("Mid-Video Turn", n // 2), ("Closing Payoff", max(0, n - 1))]:
            story_arcs.append(f"{label} ({segments[idx].start:.0f}s): {segments[idx].text[:70]}")

    summary = (
        f"\"{video.title}\" by {video.channel} ({video.duration / 60:.1f} min) covers "
        + (", ".join(main_topics[:4]) if main_topics else "key creator insights")
        + f" with a {dominant_tone.lower()} tone."
    )
    return VideoContextAnalysis(
        summary=summary,
        tone=dominant_tone,
        main_topics=main_topics,
        audience_persona=f"Viewers interested in {', '.join(main_topics[:3]) or video.channel}",
        story_arcs=story_arcs,
    )


def _format_transcript_for_llm(
    segments: List[TranscriptSegment],
    audio_curve: List[float],
    max_chars: int = 36000,
) -> str:
    lines: List[str] = []
    total_len = 0
    for seg in segments:
        idx_start = int(seg.start / 0.5)
        idx_end = max(idx_start + 1, int(seg.end / 0.5))
        peak_e = 0.0
        if audio_curve and idx_start < len(audio_curve):
            peak_e = max(audio_curve[idx_start : min(len(audio_curve), idx_end)])
        energy_tag = " [HIGH-ENERGY]" if peak_e >= 0.72 else ""
        sp_tag = f"[{seg.speaker}|{seg.emotion}] " if seg.speaker else ""
        line = f"[{seg.start:.1f}s - {seg.end:.1f}s]{energy_tag} {sp_tag}{seg.text}"
        if total_len + len(line) > max_chars:
            break
        lines.append(line)
        total_len += len(line) + 1
    return "\n".join(lines)


def _build_llm_prompt(
    video: VideoMetadata,
    transcript_block: str,
    audio_spikes: List[float],
    content_template: ContentTemplate,
    learned_prefs: Dict[str, object],
    max_clips: int,
    min_dur: int,
    max_dur: int,
) -> str:
    spikes_str = ", ".join(f"{t:.1f}s" for t in audio_spikes[:35]) or "None"
    tpl_info = CONTENT_TEMPLATE_PROFILES.get(content_template, CONTENT_TEMPLATE_PROFILES[ContentTemplate.GENERAL])
    cat_boosts = learned_prefs.get("category_boosts") or {}
    pref_hint = f"\nCREATOR FEEDBACK PREFERENCES (boost high-performing formats): {json.dumps(cat_boosts)}" if cat_boosts else ""

    return f"""You are an elite viral short-form video strategist and retention editor.

CONTENT TEMPLATE FORMAT: {tpl_info['label']}
TEMPLATE GUIDANCE: {tpl_info['prompt_focus']}{pref_hint}

STEP 1 — SMART VIDEO CONTEXT ANALYSIS:
Analyze the full video first (`context_summary`, `context_tone`, `main_topics`, `audience_persona`, `story_arcs`).

STEP 2 — SELECT UP TO {max_clips} DISTINCT VIRAL CLIPS:
- Duration per clip: {min_dur}s to {max_dur}s, within [0, {max(video.duration, 10):.1f}].
- No duplicate or heavily overlapping clips.
- Score 0-100: `hook_strength`, `engagement`, `curiosity_score`, `emotional_impact`, `retention_prediction`, `pacing`, `shareability`.
- Identify `topic`, `emotion`, `story_arc`, and `retention_note` for each clip.
- Make `title` a punchy, scroll-stopping 4-8 word hook (no "..." mid-sentence cutoffs, no ">>" markers, no all-caps spam) suitable for an opening Hook Card.
- Align `start` cleanly right before the hook sentence begins and `end` right after the payoff sentence finishes.
- Provide 3 A/B `hook_variations` for the opening 1-3 seconds, plus `tiktok_title`, `tiktok_caption`, `reels_caption`, `shorts_title`, `youtube_description`, `linkedin_caption`, `hashtags`, and `cta_line`.

VIDEO METADATA:
- Title: {video.title} | Creator: {video.channel} | Duration: {video.duration:.1f}s
- Audio Energy Spikes: {spikes_str}

TRANSCRIPT:
{transcript_block}
"""


def _analyze_with_gemini(secrets: RuntimeSecrets, prompt: str) -> _LLMClipPlan:
    from google import genai

    client = genai.Client(api_key=secrets.gemini_api_key)
    model_name = secrets.gemini_model or "gemini-4-hydrogen"

    try:
        interaction = client.interactions.create(
            model=model_name,
            input=prompt,
            response_format={
                "type": "text",
                "mime_type": "application/json",
                "schema": _LLMClipPlan.model_json_schema(),
            },
        )
        return _LLMClipPlan.model_validate_json(interaction.output_text)
    except Exception as interactions_err:
        try:
            from google.genai import types

            resp = client.models.generate_content(
                model=model_name,
                contents=prompt,
                config=types.GenerateContentConfig(
                    response_mime_type="application/json",
                    response_schema=_LLMClipPlan,
                ),
            )
            return _LLMClipPlan.model_validate_json(resp.text)
        except Exception:
            raise interactions_err


def _analyze_with_openai(secrets: RuntimeSecrets, prompt: str) -> _LLMClipPlan:
    from openai import OpenAI

    client = OpenAI(api_key=secrets.openai_api_key)
    schema_hint = json.dumps(_LLMClipPlan.model_json_schema(), indent=2)
    resp = client.chat.completions.create(
        model=secrets.openai_model or "gpt-4o-mini",
        response_format={"type": "json_object"},
        messages=[
            {"role": "system", "content": f"Return valid JSON matching this schema:\n{schema_hint}"},
            {"role": "user", "content": prompt},
        ],
        temperature=0.5,
    )
    return _LLMClipPlan.model_validate_json(resp.choices[0].message.content or "{}")


def _build_hook_variations(hook_quote: str, category: str) -> List[str]:
    base = re.sub(r"\s+", " ", hook_quote.strip().rstrip(".!?"))
    short = base[:68]
    return [
        f"Wait until the last 5 seconds: \"{short}\"",
        f"How it started vs how it ended 💀 ({category})",
        f"Be honest — what would you do here? \"{short}\"",
    ]


def _build_smart_social_captions(
    video: VideoMetadata,
    short_title: str,
    hook_quote: str,
    category: str,
    emotion: str,
    topic: str,
    clip_text: str,
) -> Dict[str, object]:
    """Generate distinct, context-aware social captions, titles, CTA, and hashtags per clip."""
    combined_lower = f"{video.title} {video.channel} {topic} {clip_text}".lower()
    is_gaming = any(
        k in combined_lower
        for k in ("game", "gaming", "gta", "valorant", "fortnite", "minecraft", "clutch", "stars", "stream", "play", "lobby")
    )
    filler_tags = {
        "gosh", "okay", "right", "here", "come", "tried", "guys", "yeah", "wait",
        "look", "literally", "actually", "really", "bro", "dude", "thing", "shit", "fuck",
    }
    raw_words = [
        re.sub(r"[^a-zA-Z0-9]", "", w.lower())
        for w in f"{video.title} {topic} {short_title}".split()
    ]
    topic_tags: List[str] = []
    for tok in raw_words:
        if len(tok) >= 4 and tok not in STOPWORDS and tok not in filler_tags and f"#{tok}" not in topic_tags:
            topic_tags.append(f"#{tok}")
        if len(topic_tags) >= 3:
            break

    base_tags = ["#gaming", "#gameplay", "#reels", "#shorts"] if is_gaming else [f"#{category.lower()}", "#viralclips", "#reels", "#shorts"]
    hashtags: List[str] = []
    for t in topic_tags + base_tags + ["#fyp"]:
        if t not in hashtags:
            hashtags.append(t)
        if len(hashtags) >= 6:
            break

    creator = (video.channel or "Creator").strip()
    clean_hook = short_title.rstrip(" .")

    if is_gaming:
        cta_line = "Rate this play 1-10 in the comments! 👇"
        tiktok_caption = f"{clean_hook} 😭 Watch till the end! (via {creator})"
        reels_caption = f"Things went from 0 to 100 real quick 💀\n\n{clean_hook}\nClip via {creator}"
        shorts_title = f"{clean_hook[:50]} #shorts"
        yt_desc = f"{clean_hook}\n\nHighlight from {video.title} by {creator}.\n{cta_line}\n\n{' '.join(hashtags)}"
        hook_vars = [
            f"Wait for what happens next 💀 — {clean_hook}",
            f"1000 IQ or pure chaos? 😂 ({creator})",
            f"Tag your duo who would panic right here 👇",
        ]
    elif category in ("Funny", "Storytelling") or emotion in ("Excited", "Surprised", "Urgent / Tense"):
        cta_line = "Wait till the end — would you react the same way? 👇"
        tiktok_caption = f"Nobody saw this coming 👀 {clean_hook} (via {creator})"
        reels_caption = f"Wait for the plot twist at the end 😭\n\n{clean_hook}\nCredit: {creator}"
        shorts_title = f"{clean_hook[:50]} #shorts"
        yt_desc = f"{clean_hook}\n\nFrom \"{video.title}\" ({creator}).\n{cta_line}\n\n{' '.join(hashtags)}"
        hook_vars = [
            f"Wait for the ending on this one 👀 — {clean_hook}",
            f"The reaction says it all 💀 ({creator})",
            f"What would you have done right here? 👇",
        ]
    else:
        cta_line = "Do you agree with this take? Drop your thoughts below! 👇"
        tiktok_caption = f"Read that again 💡 {clean_hook} — via {creator}"
        reels_caption = f"Worth saving for later 📌\n\n{clean_hook}\nCreator: {creator} • Topic: {topic}"
        shorts_title = f"{clean_hook[:50]} #shorts"
        yt_desc = f"{clean_hook}\n\nTopic: {topic} | Creator: {creator}.\n{cta_line}\n\n{' '.join(hashtags)}"
        hook_vars = [
            f"Most people overlook this: {clean_hook}",
            f"Unpopular opinion? {clean_hook} 🤔",
            f"Save this breakdown on {topic} 📌",
        ]

    linkedin_caption = f"{clean_hook} — Key moment from {creator} on {topic}."
    return {
        "hashtags": hashtags,
        "cta_line": cta_line,
        "tiktok_caption": tiktok_caption,
        "reels_caption": reels_caption,
        "shorts_title": shorts_title,
        "youtube_description": yt_desc,
        "linkedin_caption": linkedin_caption,
        "hook_variations": hook_vars,
    }


def _score_window_locally(
    window_segs: List[TranscriptSegment],
    audio_curve: List[float],
    motion_scores: List[float],
    content_template: ContentTemplate = ContentTemplate.GENERAL,
    learned_boosts: Optional[Dict[str, int]] = None,
) -> Dict[str, object]:
    start = window_segs[0].start
    end = window_segs[-1].end
    dur = max(1.0, end - start)
    full_text = " ".join(s.text for s in window_segs).strip()
    lower = full_text.lower()
    words = full_text.split()
    wpm = (len(words) / dur) * 60.0

    hook_segs = [s for s in window_segs if s.start <= start + 3.5]
    hook_text = " ".join(s.text for s in hook_segs).strip() or window_segs[0].text
    hook_lower = hook_text.lower()

    hook_score = 52
    hook_reasons: List[str] = []
    if any(hook_lower.startswith(op) or f" {op}" in hook_lower[:55] for op in HOOK_OPENERS):
        hook_score += 18
        hook_reasons.append("Opens with a direct curiosity/pattern-interrupt phrase")
    if "?" in hook_text:
        hook_score += 12
        hook_reasons.append("Poses an immediate question in the first 3 seconds")
    if "!" in hook_text or re.search(r"\b\d+\b", hook_text):
        hook_score += 9
        hook_reasons.append("Uses concrete numbers or high vocal emphasis upfront")

    h_idx0 = int(start / 0.5)
    h_idx1 = min(len(audio_curve), max(h_idx0 + 1, int((start + 3.0) / 0.5)))
    hook_audio = max(audio_curve[h_idx0:h_idx1]) if audio_curve and h_idx0 < len(audio_curve) else 0.45
    if hook_audio >= 0.65:
        hook_score += 11
        hook_reasons.append("Strong opening vocal energy grabs scroll attention immediately")

    hits = sum(1 for w in EMOTION_HUMOR_WORDS if w in lower)
    curiosity_hits = sum(1 for c in CURIOSITY_TRIGGERS if c in lower)
    story_hits = sum(1 for p in STORY_TRANSITIONS if p in lower)
    exclamations = full_text.count("!") + full_text.count("?")
    unique_speakers = len({s.speaker for s in window_segs if s.speaker})

    c_idx0 = int(start / 0.5)
    c_idx1 = min(len(audio_curve), max(c_idx0 + 1, int(end / 0.5)))
    clip_audio = audio_curve[c_idx0:c_idx1] if audio_curve and c_idx0 < len(audio_curve) else [0.5]
    audio_peak = max(clip_audio) if clip_audio else 0.5
    audio_var = float(max(clip_audio) - min(clip_audio)) if len(clip_audio) > 1 else 0.2

    template_bonus = 0
    if content_template == ContentTemplate.PODCAST and unique_speakers >= 2:
        template_bonus += 8
    elif content_template == ContentTemplate.TUTORIAL and any(k in lower for k in ("step", "how to", "first", "tip")):
        template_bonus += 8
    elif content_template == ContentTemplate.COMEDY and any(k in lower for k in ("funny", "laugh", "haha", "joke")):
        template_bonus += 9

    engagement = int(min(97, 50 + hits * 6 + exclamations * 4 + audio_peak * 22 + template_bonus))
    curiosity_score = int(min(97, 50 + curiosity_hits * 7 + (12 if "?" in hook_text else 0) + story_hits * 6))
    emotional_impact = int(min(97, 48 + hits * 6 + audio_peak * 24 + (8 if unique_speakers > 1 else 0)))

    m_idx0 = int(start)
    m_idx1 = min(len(motion_scores), max(m_idx0 + 1, int(end)))
    avg_motion = (
        sum(motion_scores[m_idx0:m_idx1]) / max(1, m_idx1 - m_idx0)
        if motion_scores and m_idx0 < len(motion_scores)
        else 0.4
    )
    wpm_bonus = 18 if 135 <= wpm <= 215 else (10 if 100 <= wpm < 135 or 215 < wpm <= 250 else 3)
    pacing = int(min(96, 48 + wpm_bonus + audio_var * 18 + avg_motion * 16))
    retention_prediction = int(min(96, round(0.35 * hook_score + 0.30 * pacing + 0.20 * curiosity_score + 0.15 * emotional_impact)))
    shareability = int(min(95, 48 + hits * 4 + story_hits * 7 + (10 if "?" in full_text else 0) + (8 if 20 <= dur <= 48 else 2)))

    if any(k in lower for k in ("funny", "laugh", "haha", "hilarious", "joke", "awkward", "wtf")):
        category = "Funny"
    elif story_hits >= 1 or any(k in lower for k in ("remember when", "story", "happened", "years ago")):
        category = "Storytelling"
    elif any(k in lower for k in ("love", "scary", "crazy", "insane", "emotional", "cry", "shocked")):
        category = "Emotional"
    elif any(k in lower for k in ("unpopular", "wrong", "truth", "agree", "disagree", "debate")) or unique_speakers >= 2:
        category = "Debate"
    elif any(k in lower for k in ("how to", "secret", "tip", "step", "lesson", "mistake")):
        category = "Insight"
    else:
        category = "Highlight"

    if learned_boosts and category in learned_boosts:
        boost = learned_boosts[category]
        engagement = max(20, min(98, engagement + boost))

    # Extract clip topic & dominant emotion
    kw_freq = Counter(
        re.sub(r"[^a-z0-9]", "", w.lower())
        for w in words
        if len(w) >= 5 and re.sub(r"[^a-z0-9]", "", w.lower()) not in STOPWORDS
    )
    topic = " & ".join(k.capitalize() for k, _ in kw_freq.most_common(2)) or f"{category} Moment"
    emotions = Counter(s.emotion for s in window_segs if s.emotion and s.emotion != "Neutral")
    clip_emotion = emotions.most_common(1)[0][0] if emotions else ("Funny / Amused" if category == "Funny" else "Engaging")
    story_arc = "Setup → Escalation → Payoff" if story_hits or dur >= 28 else "Hook → Punchline"

    if not hook_reasons:
        hook_reasons.append("Direct statement opens mid-thought with clean pacing and zero dead air")

    hook_analysis = ". ".join(hook_reasons) + f" (Opening speech rate: {int(wpm)} WPM, audio energy: {int(hook_audio * 100)}%)."
    why_viral = (
        f"Strong {category.lower()} beat ({clip_emotion.lower()}) spanning {dur:.0f}s with {int(wpm)} WPM cadence, "
        f"{int(audio_peak * 100)}% peak vocal energy"
        + (f", and {unique_speakers}-speaker dynamics." if unique_speakers > 1 else ".")
    )
    retention_note = (
        f"Predicted ~{max(45, min(92, retention_prediction))}% watch-through; "
        + ("low drop-off risk thanks to brisk pacing." if pacing >= 75 else "strong hook offsets mid-clip dip.")
    )

    return {
        "hook_strength": min(98, hook_score),
        "engagement": engagement,
        "curiosity_score": curiosity_score,
        "emotional_impact": emotional_impact,
        "retention_prediction": retention_prediction,
        "pacing": pacing,
        "shareability": shareability,
        "category": category,
        "topic": topic,
        "emotion": clip_emotion,
        "story_arc": story_arc,
        "retention_note": retention_note,
        "hook_analysis": hook_analysis,
        "why_viral": why_viral,
    }


def _generate_local_clip_plan(
    video: VideoMetadata,
    segments: List[TranscriptSegment],
    audio_curve: List[float],
    motion_scores: List[float],
    content_template: ContentTemplate,
    learned_prefs: Dict[str, object],
    max_clips: int,
    min_dur: int,
    max_dur: int,
) -> _LLMClipPlan:
    total_dur = max(video.duration, segments[-1].end if segments else 30.0)
    ctx = _extract_topics_locally(video, segments)
    cat_boosts: Dict[str, int] = learned_prefs.get("category_boosts", {})  # type: ignore

    if not segments:
        items: List[_LLMClipItem] = []
        target_len = min(max_dur, max(min_dur, int(total_dur / max(1, max_clips))))
        step = max(float(min_dur) * 0.7, (total_dur - target_len) / max(1, max_clips))
        t = 0.0
        idx = 1
        while t + min_dur <= total_dur and len(items) < max_clips:
            end_t = min(total_dur, t + target_len)
            c0 = int(t / 0.5)
            c1 = min(len(audio_curve), max(c0 + 1, int(end_t / 0.5)))
            peak = max(audio_curve[c0:c1]) if audio_curve and c0 < len(audio_curve) else 0.6
            score_base = int(min(92, 62 + peak * 28))
            items.append(
                _LLMClipItem(
                    title=f"{video.title[:42]} — Highlight #{idx}",
                    category="Highlight",
                    topic=ctx.main_topics[0] if ctx.main_topics else "Visual Highlight",
                    emotion="High-Energy",
                    story_arc="Visual Build -> Peak",
                    retention_note=f"Predicted ~{score_base}% retention on dynamic audio/visual beat.",
                    start=round(t, 2),
                    end=round(end_t, 2),
                    hook_quote=f"High-energy visual & audio sequence at {t:.0f}s",
                    hook_analysis="Opens on peak audio/visual dynamics within the first 3 seconds.",
                    why_viral="High visual movement and audio RMS amplitude indicate an engaging highlight.",
                    hook_strength=score_base,
                    engagement=score_base - 3,
                    curiosity_score=score_base - 4,
                    emotional_impact=score_base - 2,
                    retention_prediction=score_base,
                    pacing=score_base + 2,
                    shareability=score_base - 5,
                    hook_variations=[f"Wait for second {int(t)}...", "Did you catch this moment?", "Peak moment breakdown"],
                    tiktok_title=f"Wait for the moment at {t:.0f}s",
                    tiktok_caption=f"Best part from {video.channel}!",
                    reels_caption=f"Clip #{idx} from \"{video.title[:50]}\" — save for later!",
                    shorts_title=f"{video.title[:45]} (Highlight #{idx})",
                    youtube_description=f"Clip from {video.title} by {video.channel}.",
                    linkedin_caption=f"Key highlight from {video.channel}: {video.title}",
                    hashtags=["#viral", "#highlights", "#shorts", "#reels", "#fyp"],
                    cta_line="Which second was your favorite? Comment below!",
                )
            )
            t += step
            idx += 1
        return _LLMClipPlan(
            context_summary=ctx.summary,
            context_tone=ctx.tone,
            main_topics=ctx.main_topics,
            audience_persona=ctx.audience_persona,
            story_arcs=ctx.story_arcs,
            clips=items,
        )

    candidates: List[Tuple[int, _LLMClipItem]] = []
    n = len(segments)
    for i in range(n):
        start_t = segments[i].start
        j = i
        while j < n and (segments[j].end - start_t) < min_dur:
            j += 1
        if j >= n:
            if (segments[-1].end - start_t) >= max(8.0, min_dur * 0.6):
                j = n - 1
            else:
                continue

        best_j = j
        while best_j + 1 < n and (segments[best_j + 1].end - start_t) <= max_dur:
            gap = segments[best_j + 1].start - segments[best_j].end
            best_j += 1
            if gap >= 0.75 and (segments[best_j].end - start_t) >= (min_dur + max_dur) * 0.45:
                break

        window = segments[i : best_j + 1]
        sc = _score_window_locally(window, audio_curve, motion_scores, content_template, cat_boosts)
        overall = int(
            round(
                0.24 * sc["hook_strength"]
                + 0.22 * sc["engagement"]
                + 0.16 * sc["curiosity_score"]
                + 0.14 * sc["emotional_impact"]
                + 0.14 * sc["retention_prediction"]
                + 0.10 * sc["shareability"]
            )
        )

        raw_hook = re.sub(r">>|&gt;&gt;|\[[^\]]+\]", "", window[0].text)
        hook_quote = re.sub(r"\s+", " ", raw_hook).strip()
        if len(hook_quote) < 35 and len(window) > 1:
            next_txt = re.sub(r">>|&gt;&gt;|\[[^\]]+\]", "", window[1].text)
            hook_quote = re.sub(r"\s+", " ", f"{hook_quote} {next_txt}").strip()
        hook_quote = hook_quote[:140].strip()

        clean_title = re.sub(r"[^\w\s'?!-]", "", hook_quote).strip()
        # Collapse repetitive filler words ("COME ON Come on") and keep clean 7-word punchy hook title
        title_words: List[str] = []
        for w in clean_title.split():
            if len(title_words) >= 2 and w.lower() == title_words[-1].lower():
                continue
            if len(title_words) >= 4 and " ".join(x.lower() for x in title_words[-2:]) == f"{title_words[-2].lower()} {w.lower()}":
                continue
            title_words.append(w)
        short_words = title_words[:8]
        short_title = " ".join(short_words)
        if short_title.isupper():
            short_title = short_title.capitalize()
        if len(short_title) > 54:
            short_title = " ".join(short_words[:6])
        if not short_title or len(short_title) < 8:
            short_title = f"{sc['category']} Moment from {video.channel}"

        clip_text = " ".join(s.text for s in window)
        social = _build_smart_social_captions(
            video=video,
            short_title=short_title,
            hook_quote=hook_quote,
            category=str(sc["category"]),
            emotion=str(sc["emotion"]),
            topic=str(sc["topic"]),
            clip_text=clip_text,
        )

        item = _LLMClipItem(
            title=short_title,
            category=str(sc["category"]),
            topic=str(sc["topic"]),
            emotion=str(sc["emotion"]),
            story_arc=str(sc["story_arc"]),
            retention_note=str(sc["retention_note"]),
            start=round(window[0].start, 2),
            end=round(window[-1].end, 2),
            hook_quote=hook_quote,
            hook_analysis=str(sc["hook_analysis"]),
            why_viral=str(sc["why_viral"]),
            hook_strength=int(sc["hook_strength"]),
            engagement=int(sc["engagement"]),
            curiosity_score=int(sc["curiosity_score"]),
            emotional_impact=int(sc["emotional_impact"]),
            retention_prediction=int(sc["retention_prediction"]),
            pacing=int(sc["pacing"]),
            shareability=int(sc["shareability"]),
            hook_variations=social["hook_variations"],
            tiktok_title=short_title,
            tiktok_caption=str(social["tiktok_caption"]),
            reels_caption=str(social["reels_caption"]),
            shorts_title=str(social["shorts_title"]),
            youtube_description=str(social["youtube_description"]),
            linkedin_caption=str(social["linkedin_caption"]),
            hashtags=social["hashtags"],
            cta_line=str(social["cta_line"]),
        )
        candidates.append((overall, item))

    candidates.sort(key=lambda x: x[0], reverse=True)
    selected: List[_LLMClipItem] = []
    overlap_tolerance = 2.0 if max_clips >= 15 else 4.0
    for _, cand in candidates:
        overlaps = any(
            max(cand.start, s.start) < min(cand.end, s.end) - overlap_tolerance
            for s in selected
        )
        if not overlaps:
            selected.append(cand)
        if len(selected) >= max_clips * 2:  # keep extra candidates for deduplication headroom
            break

    return _LLMClipPlan(
        context_summary=ctx.summary,
        context_tone=ctx.tone,
        main_topics=ctx.main_topics,
        audience_persona=ctx.audience_persona,
        story_arcs=ctx.story_arcs,
        clips=selected,
    )


def _token_set(text: str) -> Set[str]:
    return {
        re.sub(r"[^a-z0-9]", "", w.lower())
        for w in text.split()
        if len(w) >= 3 and re.sub(r"[^a-z0-9]", "", w.lower()) not in STOPWORDS
    }


def deduplicate_clips(clips: List[ClipSegment]) -> Tuple[List[ClipSegment], int]:
    """
    Remove near-duplicate clips based on semantic text Jaccard similarity (>= 0.58)
    or heavy timestamp overlap (> 35% of shorter clip duration).
    Returns (unique_clips, duplicates_removed).
    """
    unique: List[ClipSegment] = []
    unique_tokens: List[Set[str]] = []
    removed = 0

    for clip in clips:
        text = " ".join(s.text for s in clip.transcript_segments) or clip.hook_quote or clip.title
        toks = _token_set(text)
        is_dup = False
        for existing, ex_toks in zip(unique, unique_tokens):
            inter_t = max(0.0, min(clip.end, existing.end) - max(clip.start, existing.start))
            min_d = max(1.0, min(clip.duration, existing.duration))
            if (inter_t / min_d) > 0.35:
                is_dup = True
                break
            if toks and ex_toks:
                jaccard = len(toks & ex_toks) / max(1, len(toks | ex_toks))
                if jaccard >= 0.72:
                    is_dup = True
                    break
        if is_dup:
            removed += 1
        else:
            unique.append(clip)
            unique_tokens.append(toks)
    return unique, removed


def _slice_transcript_for_clip(
    segments: List[TranscriptSegment],
    clip_start: float,
    clip_end: float,
) -> List[TranscriptSegment]:
    clipped: List[TranscriptSegment] = []
    seg_id = 1
    for seg in segments:
        if seg.end <= clip_start or seg.start >= clip_end:
            continue
        words = []
        for w in seg.words:
            if w.end <= clip_start or w.start >= clip_end:
                continue
            rel_s = max(0.0, w.start - clip_start)
            rel_e = min(clip_end - clip_start, max(rel_s + 0.05, w.end - clip_start))
            words.append(w.model_copy(update={"start": round(rel_s, 3), "end": round(rel_e, 3)}))
        if not words and seg.words:
            continue

        if words:
            rel_seg_start = words[0].start
            rel_seg_end = words[-1].end
            rel_text = " ".join(w.word for w in words)
        else:
            rel_seg_start = round(max(0.0, seg.start - clip_start), 3)
            rel_seg_end = round(min(clip_end - clip_start, seg.end - clip_start), 3)
            rel_text = seg.text

        if rel_seg_end <= rel_seg_start:
            continue
        clipped.append(
            TranscriptSegment(
                id=seg_id,
                start=rel_seg_start,
                end=rel_seg_end,
                text=rel_text,
                speaker=seg.speaker or "Speaker 1",
                emotion=seg.emotion or "Neutral",
                words=words,
            )
        )
        seg_id += 1
    return clipped


def analyze_viral_moments(
    video: VideoMetadata,
    segments: List[TranscriptSegment],
    audio_curve: List[float],
    audio_spikes: List[float],
    motion_scores: List[float],
    secrets: RuntimeSecrets,
    aspect_ratio: AspectRatio,
    reframe_mode: ReframeMode,
    subtitle_style: SubtitleStyle,
    content_template: ContentTemplate = ContentTemplate.GENERAL,
    brand_template: Optional[BrandTemplate] = None,
    smart_zoom: bool = True,
    show_hook_banner: bool = True,
    max_clips: int = 8,
    min_clip_duration: int = 18,
    max_clip_duration: int = 58,
) -> Tuple[List[ClipSegment], str, VideoContextAnalysis, int]:
    """
    Returns (ranked_unique_clips, provider_label, video_context, duplicates_removed).
    """
    provider_used = "local-signal-nlp"
    plan: Optional[_LLMClipPlan] = None
    total_dur = max(video.duration, segments[-1].end if segments else 30.0)
    learned_prefs = get_learned_preferences()

    preferred = (secrets.preferred_ai_provider or "auto").lower()
    use_gemini = bool(secrets.gemini_api_key) and preferred in ("auto", "gemini")
    use_openai = bool(secrets.openai_api_key) and preferred in ("auto", "openai")

    if segments and (use_gemini or use_openai):
        transcript_block = _format_transcript_for_llm(segments, audio_curve)
        prompt = _build_llm_prompt(
            video=video,
            transcript_block=transcript_block,
            audio_spikes=audio_spikes,
            content_template=content_template,
            learned_prefs=learned_prefs,
            max_clips=max_clips,
            min_dur=min_clip_duration,
            max_dur=max_clip_duration,
        )

        if use_gemini:
            try:
                plan = _analyze_with_gemini(secrets, prompt)
                provider_used = f"gemini:{secrets.gemini_model}"
            except Exception as err:
                provider_used = f"gemini-error({type(err).__name__})->fallback"
                plan = None

        if plan is None and use_openai:
            try:
                plan = _analyze_with_openai(secrets, prompt)
                provider_used = f"openai:{secrets.openai_model}"
            except Exception as err:
                provider_used = f"openai-error({type(err).__name__})->local"
                plan = None

    if plan is None or not plan.clips:
        plan = _generate_local_clip_plan(
            video=video,
            segments=segments,
            audio_curve=audio_curve,
            motion_scores=motion_scores,
            content_template=content_template,
            learned_prefs=learned_prefs,
            max_clips=max_clips,
            min_dur=min_clip_duration,
            max_dur=max_clip_duration,
        )
        if "->" not in provider_used:
            provider_used = "local-multimodal-nlp"

    local_ctx = _extract_topics_locally(video, segments)
    video_context = VideoContextAnalysis(
        summary=plan.context_summary or local_ctx.summary,
        tone=plan.context_tone or local_ctx.tone,
        main_topics=plan.main_topics or local_ctx.main_topics,
        audience_persona=plan.audience_persona or local_ctx.audience_persona,
        story_arcs=plan.story_arcs or local_ctx.story_arcs,
    )

    eff_aspect = brand_template.aspect_ratio if brand_template else aspect_ratio
    eff_sub_cfg = (
        SubtitleCustomization(
            style=brand_template.subtitle_style,
            font_size=brand_template.font_size,
            primary_color=brand_template.primary_color,
            highlight_color=brand_template.highlight_color,
            outline_color=brand_template.outline_color,
        )
        if brand_template
        else SubtitleCustomization(style=subtitle_style)
    )

    clips: List[ClipSegment] = []
    for item in plan.clips:
        start_t = max(0.0, min(total_dur - 4.0, float(item.start)))
        end_t = min(total_dur, max(start_t + 5.0, float(item.end)))
        if end_t - start_t > max(max_clip_duration + 8, 125):
            end_t = start_t + max_clip_duration
        dur = round(end_t - start_t, 2)

        overall = int(
            round(
                0.24 * item.hook_strength
                + 0.22 * item.engagement
                + 0.16 * item.curiosity_score
                + 0.14 * item.emotional_impact
                + 0.14 * item.retention_prediction
                + 0.10 * item.shareability
            )
        )
        hashtags = [h if h.startswith("#") else f"#{h}" for h in item.hashtags][:8]
        clip_segs = _slice_transcript_for_clip(segments, start_t, end_t)
        clip_speakers = sorted(
            list({s.speaker for s in clip_segs if s.speaker}),
            key=lambda x: int(x.split()[-1]) if x.split()[-1].isdigit() else 99,
        )
        eff_sub_cfg_clip = eff_sub_cfg.model_copy(
            update={"show_speaker_label": (content_template == ContentTemplate.PODCAST and len(clip_speakers) > 1)}
        )

        clips.append(
            ClipSegment(
                id=uuid.uuid4().hex[:10],
                rank=1,
                title=item.title.strip(),
                category=item.category.strip() or "Highlight",
                topic=item.topic or (video_context.main_topics[0] if video_context.main_topics else "Highlight"),
                emotion=item.emotion or "Engaging",
                story_arc=item.story_arc or "Hook -> Insight -> Payoff",
                retention_note=item.retention_note or f"Predicted ~{item.retention_prediction}% watch-through.",
                start=round(start_t, 2),
                end=round(end_t, 2),
                duration=dur,
                hook_quote=item.hook_quote.strip(),
                hook_analysis=item.hook_analysis.strip(),
                why_viral=item.why_viral.strip(),
                scores=ViralScoreBreakdown(
                    overall=max(0, min(100, overall)),
                    hook_strength=item.hook_strength,
                    engagement=item.engagement,
                    curiosity_score=item.curiosity_score,
                    emotional_impact=item.emotional_impact,
                    retention_prediction=item.retention_prediction,
                    pacing=item.pacing,
                    shareability=item.shareability,
                ),
                platform_metadata=PlatformMetadata(
                    tiktok_title=item.tiktok_title,
                    tiktok_caption=item.tiktok_caption,
                    reels_caption=item.reels_caption,
                    shorts_title=item.shorts_title,
                    youtube_description=item.youtube_description or f"{item.title}\n\n{item.why_viral}",
                    linkedin_caption=item.linkedin_caption or f"{item.title} — via {video.channel}",
                    hook_variations=item.hook_variations or _build_hook_variations(item.hook_quote, item.category),
                    hashtags=hashtags,
                    cta_line=item.cta_line,
                ),
                aspect_ratio=eff_aspect,
                reframe_mode=reframe_mode,
                smart_zoom=smart_zoom,
                show_hook_banner=show_hook_banner,
                content_template=content_template,
                brand_template_id=brand_template.id if brand_template else None,
                watermark_text=brand_template.watermark_text if brand_template else "",
                speakers=clip_speakers,
                subtitle_config=eff_sub_cfg_clip,
                transcript_segments=clip_segs,
            )
        )

    clips.sort(key=lambda c: c.scores.overall, reverse=True)
    unique_clips, duplicates_removed = deduplicate_clips(clips)
    final_clips = unique_clips[:max_clips]
    for idx, clip in enumerate(final_clips, start=1):
        clip.rank = idx

    return final_clips, provider_used, video_context, duplicates_removed
