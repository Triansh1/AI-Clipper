export type AspectRatio = '9:16' | '1:1' | '16:9';
export type ReframeMode =
  | 'speaker_track'
  | 'split_gameplay'
  | 'dual_cam_split'
  | 'wide_split'
  | 'center_crop'
  | 'blur_fill';
export type SubtitleStyle = 'hormozi_pop' | 'karaoke_glow' | 'minimal_clean' | 'neon_kinetic';
export type ContentTemplate =
  | 'general'
  | 'podcast'
  | 'tutorial'
  | 'explainer'
  | 'promo'
  | 'storytime'
  | 'comedy';

export type JobStage =
  | 'queued'
  | 'metadata'
  | 'downloading'
  | 'transcribing'
  | 'analyzing_signals'
  | 'ai_hook_scoring'
  | 'rendering_clips'
  | 'completed'
  | 'failed';

export interface WordTiming {
  word: string;
  start: number;
  end: number;
  confidence: number;
  deleted?: boolean;
}

export interface TranscriptSegment {
  id: number;
  start: number;
  end: number;
  text: string;
  speaker?: string;
  emotion?: string;
  deleted?: boolean;
  words: WordTiming[];
}

export interface SubtitleCustomization {
  enabled: boolean;
  style: SubtitleStyle;
  font_size: number;
  position: 'bottom' | 'middle' | 'top';
  primary_color: string;
  highlight_color: string;
  outline_color: string;
  max_words_per_line: number;
  uppercase: boolean;
  show_speaker_label?: boolean;
  highlight_keywords?: boolean;
}

export interface BrandTemplate {
  id: string;
  name: string;
  primary_color: string;
  highlight_color: string;
  outline_color: string;
  subtitle_style: SubtitleStyle;
  font_size: number;
  aspect_ratio: AspectRatio;
  watermark_text: string;
  cta_badge: string;
}

export interface BRollOverlay {
  id: string;
  start: number;
  end: number;
  keyword: string;
  caption: string;
  media_path: string;
  media_url: string;
  mode: 'cutaway' | 'pip';
}

export interface VideoContextAnalysis {
  summary: string;
  tone: string;
  main_topics: string[];
  audience_persona: string;
  story_arcs: string[];
}

export interface ViralScoreBreakdown {
  overall: number;
  hook_strength: number;
  engagement: number;
  curiosity_score: number;
  emotional_impact: number;
  retention_prediction: number;
  pacing: number;
  shareability: number;
}

export interface PlatformMetadata {
  tiktok_title: string;
  tiktok_caption: string;
  reels_caption: string;
  shorts_title: string;
  youtube_description?: string;
  linkedin_caption?: string;
  hook_variations?: string[];
  hashtags: string[];
  cta_line: string;
}

export interface ClipPerformance {
  views: number;
  likes: number;
  shares: number;
  avg_watch_pct: number;
  feedback_rating: number;
  notes: string;
}

export interface ClipSegment {
  id: string;
  rank: number;
  title: string;
  category: string;
  topic?: string;
  emotion?: string;
  story_arc?: string;
  retention_note?: string;
  start: number;
  end: number;
  duration: number;
  hook_quote: string;
  hook_analysis: string;
  why_viral: string;
  scores: ViralScoreBreakdown;
  platform_metadata: PlatformMetadata;
  aspect_ratio: AspectRatio;
  reframe_mode: ReframeMode;
  smart_zoom?: boolean;
  show_hook_banner?: boolean;
  manual_pan_x: number;
  content_template?: ContentTemplate;
  brand_template_id?: string | null;
  watermark_text?: string;
  speakers?: string[];
  broll_items?: BRollOverlay[];
  translated_language?: string | null;
  translated_segments?: TranscriptSegment[];
  dubbed_language?: string | null;
  dubbed_audio_url?: string;
  performance?: ClipPerformance;
  subtitle_config: SubtitleCustomization;
  transcript_segments: TranscriptSegment[];
  speaker_focus_points: Array<{ t: number; x: number; y: number; faces: number }>;
  video_url: string;
  srt_url: string;
  ass_url: string;
  thumbnail_url: string;
  rendering: boolean;
}

export interface VideoMetadata {
  video_id: string;
  source_type: 'youtube' | 'upload';
  source_url: string;
  title: string;
  channel: string;
  duration: number;
  width: number;
  height: number;
  fps: number;
  thumbnail: string;
  view_count?: number;
  upload_date?: string;
  license_note: string;
}

export interface JobResponse {
  job_id: string;
  stage: JobStage;
  progress: number;
  status_message: string;
  ai_provider_used: string;
  transcript_source: string;
  content_template?: ContentTemplate;
  video_context?: VideoContextAnalysis | null;
  speakers_detected?: string[];
  emotions_detected?: string[];
  duplicates_removed?: number;
  created_at: string;
  error?: string | null;
  video?: VideoMetadata | null;
  clips: ClipSegment[];
  audio_energy_curve: number[];
  full_transcript: TranscriptSegment[];
}

export interface SettingsPublic {
  has_gemini_key: boolean;
  gemini_model: string;
  has_openai_key: boolean;
  openai_model: string;
  whisper_model: string;
  preferred_ai_provider: string;
  ffmpeg_available: boolean;
  ffmpeg_libass: boolean;
}

export interface LanguageOption {
  code: string;
  name: string;
  voice: string;
}

export interface ContentTemplateOption {
  id: ContentTemplate;
  label: string;
  description: string;
}

export interface ExportPreset {
  label: string;
  platform: 'tiktok' | 'reels' | 'shorts' | 'linkedin' | 'webhook';
  aspect_ratio: AspectRatio;
  max_duration: number;
  recommended_fps: number;
}

export interface ScheduledPost {
  id: string;
  job_id: string;
  clip_id: string;
  clip_title: string;
  platform: string;
  export_preset: string;
  scheduled_at: string;
  status: 'scheduled' | 'published' | 'ready' | 'failed';
  title: string;
  caption: string;
  hashtags: string[];
  webhook_url: string;
  created_at: string;
  result_message: string;
}

export interface AnalyticsSummary {
  total_jobs: number;
  total_clips: number;
  avg_viral_score: number;
  tracked_clips: number;
  total_views: number;
  total_likes: number;
  total_shares: number;
  avg_watch_pct: number;
  category_distribution: Record<string, number>;
  learned_preferences: {
    category_boosts: Record<string, number>;
    preferred_duration: number;
    rated_count: number;
  };
  recent_records: Array<{
    job_id: string;
    clip_id: string;
    title: string;
    category: string;
    viral_score: number;
    views: number;
    likes: number;
    avg_watch_pct: number;
    feedback_rating: number;
  }>;
}

export interface CreateYouTubeJobPayload {
  youtube_url: string;
  aspect_ratio: AspectRatio;
  reframe_mode: ReframeMode;
  subtitle_style: SubtitleStyle;
  content_template: ContentTemplate;
  brand_template_id?: string | null;
  target_language?: string | null;
  smart_zoom: boolean;
  show_hook_banner: boolean;
  auto_broll: boolean;
  max_clips: number;
  min_clip_duration: number;
  max_clip_duration: number;
  rights_confirmed: boolean;
}

export interface ClipUpdatePayload {
  start?: number;
  end?: number;
  aspect_ratio?: AspectRatio;
  reframe_mode?: ReframeMode;
  smart_zoom?: boolean;
  show_hook_banner?: boolean;
  manual_pan_x?: number;
  watermark_text?: string;
  brand_template_id?: string | null;
  subtitle_config?: SubtitleCustomization;
  transcript_segments?: TranscriptSegment[];
  broll_items?: BRollOverlay[];
  use_translated_captions?: boolean;
  apply_dubbing?: boolean;
}
