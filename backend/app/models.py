from __future__ import annotations

from enum import Enum
from typing import Dict, List, Literal, Optional
from pydantic import BaseModel, Field


class AspectRatio(str, Enum):
    VERTICAL = "9:16"
    SQUARE = "1:1"
    LANDSCAPE = "16:9"


class ReframeMode(str, Enum):
    SPEAKER_TRACK = "speaker_track"
    SPLIT_GAMEPLAY = "split_gameplay"
    DUAL_CAM_SPLIT = "dual_cam_split"
    WIDE_SPLIT = "wide_split"
    CENTER_CROP = "center_crop"
    BLUR_FILL = "blur_fill"


class SubtitleStyle(str, Enum):
    HORMOZI_POP = "hormozi_pop"
    KARAOKE_GLOW = "karaoke_glow"
    MINIMAL_CLEAN = "minimal_clean"
    NEON_KINETIC = "neon_kinetic"


class ContentTemplate(str, Enum):
    GENERAL = "general"
    PODCAST = "podcast"
    TUTORIAL = "tutorial"
    EXPLAINER = "explainer"
    PROMO = "promo"
    STORYTIME = "storytime"
    COMEDY = "comedy"


class JobStage(str, Enum):
    QUEUED = "queued"
    METADATA = "metadata"
    DOWNLOADING = "downloading"
    TRANSCRIBING = "transcribing"
    ANALYZING_SIGNALS = "analyzing_signals"
    AI_HOOK_SCORING = "ai_hook_scoring"
    RENDERING_CLIPS = "rendering_clips"
    COMPLETED = "completed"
    FAILED = "failed"


class WordTiming(BaseModel):
    word: str
    start: float
    end: float
    confidence: float = 1.0
    deleted: bool = False


class TranscriptSegment(BaseModel):
    id: int
    start: float
    end: float
    text: str
    speaker: str = "Speaker 1"
    emotion: str = "Neutral"
    deleted: bool = False
    words: List[WordTiming] = Field(default_factory=list)


class SubtitleCustomization(BaseModel):
    enabled: bool = True
    style: SubtitleStyle = SubtitleStyle.HORMOZI_POP
    font_size: int = 76
    position: Literal["bottom", "middle", "top"] = "bottom"
    primary_color: str = "#FFFFFF"
    highlight_color: str = "#FFE600"
    outline_color: str = "#000000"
    max_words_per_line: int = 3
    uppercase: bool = True
    show_speaker_label: bool = False
    highlight_keywords: bool = True


class BrandTemplate(BaseModel):
    id: str
    name: str
    primary_color: str = "#FFFFFF"
    highlight_color: str = "#D4FF00"
    outline_color: str = "#09090B"
    subtitle_style: SubtitleStyle = SubtitleStyle.HORMOZI_POP
    font_size: int = 64
    aspect_ratio: AspectRatio = AspectRatio.VERTICAL
    watermark_text: str = ""
    cta_badge: str = ""


class BRollOverlay(BaseModel):
    id: str
    start: float
    end: float
    keyword: str
    caption: str = ""
    media_path: str = ""
    media_url: str = ""
    mode: Literal["cutaway", "pip"] = "pip"


class VideoContextAnalysis(BaseModel):
    summary: str = ""
    tone: str = "Conversational"
    main_topics: List[str] = Field(default_factory=list)
    audience_persona: str = "General Creators & Viewers"
    story_arcs: List[str] = Field(default_factory=list)


class ViralScoreBreakdown(BaseModel):
    overall: int = Field(ge=0, le=100)
    hook_strength: int = Field(ge=0, le=100)
    engagement: int = Field(ge=0, le=100)
    curiosity_score: int = Field(default=72, ge=0, le=100)
    emotional_impact: int = Field(default=70, ge=0, le=100)
    retention_prediction: int = Field(default=74, ge=0, le=100)
    pacing: int = Field(ge=0, le=100)
    shareability: int = Field(ge=0, le=100)


class PlatformMetadata(BaseModel):
    tiktok_title: str
    tiktok_caption: str
    reels_caption: str
    shorts_title: str
    youtube_description: str = ""
    linkedin_caption: str = ""
    hook_variations: List[str] = Field(default_factory=list)
    hashtags: List[str] = Field(default_factory=list)
    cta_line: str = ""


class ClipPerformance(BaseModel):
    views: int = 0
    likes: int = 0
    shares: int = 0
    avg_watch_pct: float = 0.0
    feedback_rating: int = 0  # -1 = weak, 0 = unrated, 1 = winner
    notes: str = ""


class ClipSegment(BaseModel):
    id: str
    rank: int
    title: str
    category: str
    topic: str = ""
    emotion: str = "Engaging"
    story_arc: str = ""
    retention_note: str = ""
    start: float
    end: float
    duration: float
    hook_quote: str
    hook_analysis: str
    why_viral: str
    scores: ViralScoreBreakdown
    platform_metadata: PlatformMetadata
    aspect_ratio: AspectRatio = AspectRatio.VERTICAL
    reframe_mode: ReframeMode = ReframeMode.SPEAKER_TRACK
    smart_zoom: bool = True
    show_hook_banner: bool = True
    manual_pan_x: float = 0.0
    content_template: ContentTemplate = ContentTemplate.GENERAL
    brand_template_id: Optional[str] = None
    watermark_text: str = ""
    speakers: List[str] = Field(default_factory=list)
    broll_items: List[BRollOverlay] = Field(default_factory=list)
    translated_language: Optional[str] = None
    translated_segments: List[TranscriptSegment] = Field(default_factory=list)
    dubbed_language: Optional[str] = None
    dubbed_audio_url: str = ""
    performance: ClipPerformance = Field(default_factory=ClipPerformance)
    subtitle_config: SubtitleCustomization = Field(default_factory=SubtitleCustomization)
    transcript_segments: List[TranscriptSegment] = Field(default_factory=list)
    speaker_focus_points: List[Dict[str, float]] = Field(default_factory=list)
    video_url: str = ""
    srt_url: str = ""
    ass_url: str = ""
    thumbnail_url: str = ""
    rendering: bool = False


class VideoMetadata(BaseModel):
    video_id: str
    source_type: Literal["youtube", "upload"] = "youtube"
    source_url: str = ""
    title: str
    channel: str = "Unknown Creator"
    duration: float = 0.0
    width: int = 1920
    height: int = 1080
    fps: float = 30.0
    thumbnail: str = ""
    view_count: Optional[int] = None
    upload_date: Optional[str] = None
    license_note: str = "Ensure you hold rights or fair-use permission to repurpose this content."


class CreateJobRequest(BaseModel):
    youtube_url: str
    aspect_ratio: AspectRatio = AspectRatio.VERTICAL
    reframe_mode: ReframeMode = ReframeMode.SPEAKER_TRACK
    subtitle_style: SubtitleStyle = SubtitleStyle.HORMOZI_POP
    content_template: ContentTemplate = ContentTemplate.GENERAL
    brand_template_id: Optional[str] = None
    target_language: Optional[str] = None
    smart_zoom: bool = True
    show_hook_banner: bool = True
    auto_broll: bool = False
    max_clips: int = Field(default=8, ge=1, le=40)
    min_clip_duration: int = Field(default=18, ge=8, le=60)
    max_clip_duration: int = Field(default=58, ge=15, le=120)
    rights_confirmed: bool = True


class ClipUpdateRequest(BaseModel):
    start: Optional[float] = None
    end: Optional[float] = None
    aspect_ratio: Optional[AspectRatio] = None
    reframe_mode: Optional[ReframeMode] = None
    smart_zoom: Optional[bool] = None
    show_hook_banner: Optional[bool] = None
    manual_pan_x: Optional[float] = None
    watermark_text: Optional[str] = None
    brand_template_id: Optional[str] = None
    subtitle_config: Optional[SubtitleCustomization] = None
    transcript_segments: Optional[List[TranscriptSegment]] = None
    broll_items: Optional[List[BRollOverlay]] = None
    use_translated_captions: Optional[bool] = None
    apply_dubbing: Optional[bool] = None


class TranslateDubRequest(BaseModel):
    target_language: str
    generate_dub: bool = False
    re_render: bool = True


class PublishRequest(BaseModel):
    job_id: str
    clip_id: str
    platform: Literal["tiktok", "reels", "shorts", "linkedin", "webhook"] = "webhook"
    export_preset: str = "tiktok_hd"
    title: str = ""
    caption: str = ""
    hashtags: List[str] = Field(default_factory=list)
    webhook_url: str = ""


class SchedulePostRequest(BaseModel):
    job_id: str
    clip_id: str
    platform: Literal["tiktok", "reels", "shorts", "linkedin", "webhook"] = "tiktok"
    export_preset: str = "tiktok_hd"
    scheduled_at: str  # ISO 8601 UTC/local timestamp
    title: str = ""
    caption: str = ""
    hashtags: List[str] = Field(default_factory=list)
    webhook_url: str = ""


class ScheduledPost(BaseModel):
    id: str
    job_id: str
    clip_id: str
    clip_title: str
    platform: str
    export_preset: str
    scheduled_at: str
    status: Literal["scheduled", "published", "ready", "failed"] = "scheduled"
    title: str = ""
    caption: str = ""
    hashtags: List[str] = Field(default_factory=list)
    webhook_url: str = ""
    created_at: str
    result_message: str = ""


class PerformanceFeedbackRequest(BaseModel):
    views: Optional[int] = None
    likes: Optional[int] = None
    shares: Optional[int] = None
    avg_watch_pct: Optional[float] = None
    feedback_rating: Optional[int] = None  # -1, 0, 1
    notes: Optional[str] = None


class ExportSelectedRequest(BaseModel):
    clip_ids: List[str]


class JobResponse(BaseModel):
    job_id: str
    stage: JobStage
    progress: int = Field(ge=0, le=100)
    status_message: str
    ai_provider_used: str = ""
    transcript_source: str = ""
    content_template: ContentTemplate = ContentTemplate.GENERAL
    video_context: Optional[VideoContextAnalysis] = None
    speakers_detected: List[str] = Field(default_factory=list)
    emotions_detected: List[str] = Field(default_factory=list)
    duplicates_removed: int = 0
    created_at: str
    error: Optional[str] = None
    video: Optional[VideoMetadata] = None
    clips: List[ClipSegment] = Field(default_factory=list)
    audio_energy_curve: List[float] = Field(default_factory=list)
    full_transcript: List[TranscriptSegment] = Field(default_factory=list)


class SettingsPublicResponse(BaseModel):
    has_gemini_key: bool
    gemini_model: str
    has_openai_key: bool
    openai_model: str
    whisper_model: str
    preferred_ai_provider: str
    ffmpeg_available: bool
    ffmpeg_libass: bool
