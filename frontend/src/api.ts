import type {
  AnalyticsSummary,
  AspectRatio,
  BrandTemplate,
  ClipSegment,
  ClipUpdatePayload,
  ContentTemplate,
  ContentTemplateOption,
  CreateYouTubeJobPayload,
  ExportPreset,
  JobResponse,
  LanguageOption,
  ReframeMode,
  ScheduledPost,
  SettingsPublic,
  SubtitleStyle,
} from './types';

async function requestJson<T>(url: string, init?: RequestInit): Promise<T> {
  const res = await fetch(url, { cache: 'no-store', ...init });
  if (!res.ok) {
    let message = `Request failed (${res.status})`;
    try {
      const data = await res.json();
      if (data?.detail) message = data.detail;
    } catch {
      // ignore non-json body
    }
    throw new Error(message);
  }
  return res.json() as Promise<T>;
}

export function fetchSettings(): Promise<SettingsPublic> {
  return requestJson<SettingsPublic>('/api/settings');
}

export function saveSettings(payload: {
  gemini_api_key?: string;
  gemini_model?: string;
  openai_api_key?: string;
  openai_model?: string;
  whisper_model?: string;
  preferred_ai_provider?: string;
}): Promise<SettingsPublic> {
  return requestJson<SettingsPublic>('/api/settings', {
    method: 'PUT',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(payload),
  });
}

export function testAiProviders(): Promise<Record<string, { ok: boolean; reply?: string; error?: string }>> {
  return requestJson('/api/settings/test-ai', { method: 'POST' });
}

export function fetchLanguages(): Promise<LanguageOption[]> {
  return requestJson<LanguageOption[]>('/api/languages');
}

export function fetchExportPresets(): Promise<Record<string, ExportPreset>> {
  return requestJson('/api/export-presets');
}

export function fetchTemplates(): Promise<{
  content_templates: ContentTemplateOption[];
  brand_templates: BrandTemplate[];
}> {
  return requestJson('/api/templates');
}

export function saveBrandTemplate(tpl: BrandTemplate): Promise<BrandTemplate> {
  return requestJson<BrandTemplate>('/api/brand-templates', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(tpl),
  });
}

export function deleteBrandTemplate(id: string): Promise<BrandTemplate[]> {
  return requestJson<BrandTemplate[]>(`/api/brand-templates/${id}`, {
    method: 'DELETE',
  });
}

export function fetchAnalytics(): Promise<AnalyticsSummary> {
  return requestJson<AnalyticsSummary>('/api/analytics');
}

export function submitClipFeedback(
  jobId: string,
  clipId: string,
  payload: {
    views?: number;
    likes?: number;
    shares?: number;
    avg_watch_pct?: number;
    feedback_rating?: number;
    notes?: string;
  }
): Promise<ClipSegment> {
  return requestJson<ClipSegment>(`/api/jobs/${jobId}/clips/${clipId}/feedback`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(payload),
  });
}

export function fetchScheduledPosts(): Promise<ScheduledPost[]> {
  return requestJson<ScheduledPost[]>('/api/schedule');
}

export function scheduleClipPost(payload: {
  job_id: string;
  clip_id: string;
  platform: 'tiktok' | 'reels' | 'shorts' | 'linkedin' | 'webhook';
  export_preset: string;
  scheduled_at: string;
  title?: string;
  caption?: string;
  hashtags?: string[];
  webhook_url?: string;
}): Promise<ScheduledPost> {
  return requestJson<ScheduledPost>('/api/schedule', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(payload),
  });
}

export function deleteScheduledPost(postId: string): Promise<ScheduledPost[]> {
  return requestJson<ScheduledPost[]>(`/api/schedule/${postId}`, {
    method: 'DELETE',
  });
}

export function listJobs(): Promise<JobResponse[]> {
  return requestJson<JobResponse[]>('/api/jobs');
}

export function fetchJob(jobId: string): Promise<JobResponse> {
  return requestJson<JobResponse>(`/api/jobs/${jobId}`);
}

export function resumeJob(jobId: string, maxClips = 8): Promise<JobResponse> {
  return requestJson<JobResponse>(`/api/jobs/${jobId}/resume?max_clips=${maxClips}`, {
    method: 'POST',
  });
}

export function deleteJob(jobId: string): Promise<{ ok: boolean; deleted_job_id: string }> {
  return requestJson(`/api/jobs/${jobId}`, { method: 'DELETE' });
}

export function createYouTubeJob(payload: CreateYouTubeJobPayload): Promise<JobResponse> {
  return requestJson<JobResponse>('/api/jobs/youtube', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(payload),
  });
}

export async function createUploadJob(params: {
  file: File;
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
}): Promise<JobResponse> {
  const fd = new FormData();
  fd.append('file', params.file);
  fd.append('aspect_ratio', params.aspect_ratio);
  fd.append('reframe_mode', params.reframe_mode);
  fd.append('subtitle_style', params.subtitle_style);
  fd.append('content_template', params.content_template);
  if (params.brand_template_id) fd.append('brand_template_id', params.brand_template_id);
  if (params.target_language) fd.append('target_language', params.target_language);
  fd.append('smart_zoom', String(params.smart_zoom));
  fd.append('show_hook_banner', String(params.show_hook_banner));
  fd.append('auto_broll', String(params.auto_broll));
  fd.append('max_clips', String(params.max_clips));
  fd.append('min_clip_duration', String(params.min_clip_duration));
  fd.append('max_clip_duration', String(params.max_clip_duration));
  return requestJson<JobResponse>('/api/jobs/upload', {
    method: 'POST',
    body: fd,
  });
}

export function updateAndRerenderClip(
  jobId: string,
  clipId: string,
  payload: ClipUpdatePayload
): Promise<ClipSegment> {
  return requestJson<ClipSegment>(`/api/jobs/${jobId}/clips/${clipId}`, {
    method: 'PATCH',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(payload),
  });
}

export function translateAndDubClip(
  jobId: string,
  clipId: string,
  payload: { target_language: string; generate_dub: boolean; re_render: boolean }
): Promise<ClipSegment> {
  return requestJson<ClipSegment>(`/api/jobs/${jobId}/clips/${clipId}/translate`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(payload),
  });
}

export function generateClipBroll(jobId: string, clipId: string, maxItems = 2): Promise<ClipSegment> {
  return requestJson<ClipSegment>(`/api/jobs/${jobId}/clips/${clipId}/broll?max_items=${maxItems}`, {
    method: 'POST',
  });
}

export function publishClip(payload: {
  job_id: string;
  clip_id: string;
  platform: 'tiktok' | 'reels' | 'shorts' | 'linkedin' | 'webhook';
  export_preset?: string;
  title?: string;
  caption?: string;
  hashtags?: string[];
  webhook_url?: string;
}): Promise<{ ok: boolean; message: string; upload_portal_url?: string }> {
  return requestJson('/api/publish', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(payload),
  });
}

function triggerNativeBrowserDownload(url: string, filename?: string): void {
  const a = document.createElement('a');
  a.href = url;
  a.download = filename || '';
  a.style.display = 'none';
  document.body.appendChild(a);
  a.click();
  window.setTimeout(() => {
    a.remove();
  }, 1500);
}

export async function downloadSelectedZip(jobId: string, clipIds: string[]): Promise<void> {
  if (clipIds.length === 0) return;
  // Single selected clip -> direct Chrome MP4 download; multiple -> native GET streaming ZIP
  if (clipIds.length === 1) {
    triggerNativeBrowserDownload(getClipDownloadUrl(jobId, clipIds[0]));
    return;
  }
  const params = new URLSearchParams({ clip_ids: clipIds.join(',') });
  triggerNativeBrowserDownload(
    `/api/jobs/${jobId}/export-selected-zip?${params.toString()}`,
    `viralclip_selected_${jobId}.zip`,
  );
}

export function getClipDownloadUrl(jobId: string, clipId: string): string {
  return `/api/jobs/${jobId}/clips/${clipId}/download`;
}

export function getExportZipUrl(jobId: string): string {
  return `/api/jobs/${jobId}/export-zip`;
}
