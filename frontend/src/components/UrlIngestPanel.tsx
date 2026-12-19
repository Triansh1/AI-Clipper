import React, { useEffect, useRef, useState } from 'react';
import {
  Film,
  Globe2,
  Layers,
  Link2,
  Palette,
  Plus,
  ShieldCheck,
  SlidersHorizontal,
  Sparkles,
  Upload,
  Wand2,
  ZoomIn,
} from 'lucide-react';
import type {
  AspectRatio,
  BrandTemplate,
  ContentTemplate,
  ContentTemplateOption,
  LanguageOption,
  ReframeMode,
  SubtitleStyle,
} from '../types';
import { saveBrandTemplate } from '../api';

interface UrlIngestPanelProps {
  isBusy: boolean;
  resetNonce?: number;
  contentTemplates: ContentTemplateOption[];
  brandTemplates: BrandTemplate[];
  languages: LanguageOption[];
  onBrandCreated: (tpl: BrandTemplate) => void;
  onSubmitYouTube: (data: {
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
  }) => Promise<void>;
  onSubmitUpload: (data: {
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
  }) => Promise<void>;
}

const ASPECT_OPTIONS: Array<{ value: AspectRatio; label: string; sub: string }> = [
  { value: '9:16', label: '9:16 Vertical', sub: 'Shorts / Reels / TikTok' },
  { value: '1:1', label: '1:1 Square', sub: 'IG / LinkedIn Feed' },
  { value: '16:9', label: '16:9 Landscape', sub: 'YouTube / X' },
];

const REFRAME_OPTIONS: Array<{ value: ReframeMode; label: string }> = [
  { value: 'speaker_track', label: 'Auto Track / Split' },
  { value: 'split_gameplay', label: '1 Cam Top + Game' },
  { value: 'dual_cam_split', label: '2 Cams Top + Game' },
  { value: 'wide_split', label: 'Wide Game + Blur' },
  { value: 'center_crop', label: 'Center Crop' },
  { value: 'blur_fill', label: 'Blur Fill' },
];

const SUBTITLE_OPTIONS: Array<{ value: SubtitleStyle; label: string }> = [
  { value: 'hormozi_pop', label: 'Hormozi Pop' },
  { value: 'karaoke_glow', label: 'Karaoke Glow' },
  { value: 'neon_kinetic', label: 'Neon Kinetic' },
  { value: 'minimal_clean', label: 'Minimal Clean' },
];

const INGEST_DRAFT_KEY = 'viralclip_ingest_draft';

interface IngestDraft {
  mode?: 'youtube' | 'upload';
  youtubeUrl?: string;
  aspectRatio?: AspectRatio;
  reframeMode?: ReframeMode;
  subtitleStyle?: SubtitleStyle;
  contentTemplate?: ContentTemplate;
  brandId?: string;
  targetLang?: string;
  smartZoom?: boolean;
  showHookBanner?: boolean;
  autoBroll?: boolean;
  maxClips?: number;
  minDur?: number;
  maxDur?: number;
}

function loadIngestDraft(): IngestDraft {
  try {
    const raw = window.localStorage.getItem(INGEST_DRAFT_KEY);
    return raw ? (JSON.parse(raw) as IngestDraft) : {};
  } catch {
    return {};
  }
}

export const UrlIngestPanel: React.FC<UrlIngestPanelProps> = ({
  isBusy,
  resetNonce = 0,
  contentTemplates,
  brandTemplates,
  languages,
  onBrandCreated,
  onSubmitYouTube,
  onSubmitUpload,
}) => {
  const [initialDraft] = useState<IngestDraft>(() => loadIngestDraft());
  const [mode, setMode] = useState<'youtube' | 'upload'>(initialDraft.mode ?? 'youtube');
  const [youtubeUrl, setYoutubeUrl] = useState(initialDraft.youtubeUrl ?? '');
  const [selectedFile, setSelectedFile] = useState<File | null>(null);
  const [aspectRatio, setAspectRatio] = useState<AspectRatio>(initialDraft.aspectRatio ?? '9:16');
  const [reframeMode, setReframeMode] = useState<ReframeMode>(initialDraft.reframeMode ?? 'speaker_track');
  const [subtitleStyle, setSubtitleStyle] = useState<SubtitleStyle>(initialDraft.subtitleStyle ?? 'hormozi_pop');
  const [contentTemplate, setContentTemplate] = useState<ContentTemplate>(initialDraft.contentTemplate ?? 'general');
  const [brandId, setBrandId] = useState<string>(initialDraft.brandId ?? '');
  const [targetLang, setTargetLang] = useState<string>(initialDraft.targetLang ?? 'original');
  const [smartZoom, setSmartZoom] = useState(initialDraft.smartZoom ?? true);
  const [showHookBanner, setShowHookBanner] = useState(initialDraft.showHookBanner ?? true);
  const [autoBroll, setAutoBroll] = useState(initialDraft.autoBroll ?? false);
  const [maxClips, setMaxClips] = useState(initialDraft.maxClips ?? 8);
  const [minDur, setMinDur] = useState(initialDraft.minDur ?? 18);
  const [maxDur, setMaxDur] = useState(initialDraft.maxDur ?? 55);
  const [rightsConfirmed, setRightsConfirmed] = useState(true);
  const [showAdvanced, setShowAdvanced] = useState(true);
  const [showNewBrand, setShowNewBrand] = useState(false);
  const [newBrandName, setNewBrandName] = useState('');
  const [newBrandWatermark, setNewBrandWatermark] = useState('@MyBrand');
  const [newBrandColor, setNewBrandColor] = useState('#D4FF00');
  const [error, setError] = useState<string | null>(null);
  const fileRef = useRef<HTMLInputElement>(null);

  useEffect(() => {
    try {
      window.localStorage.setItem(
        INGEST_DRAFT_KEY,
        JSON.stringify({
          mode,
          youtubeUrl,
          aspectRatio,
          reframeMode,
          subtitleStyle,
          contentTemplate,
          brandId,
          targetLang,
          smartZoom,
          showHookBanner,
          autoBroll,
          maxClips,
          minDur,
          maxDur,
        }),
      );
    } catch {
      // ignore storage errors
    }
  }, [
    mode,
    youtubeUrl,
    aspectRatio,
    reframeMode,
    subtitleStyle,
    contentTemplate,
    brandId,
    targetLang,
    smartZoom,
    showHookBanner,
    autoBroll,
    maxClips,
    minDur,
    maxDur,
  ]);

  useEffect(() => {
    if (resetNonce === 0) return;
    setMode('youtube');
    setYoutubeUrl('');
    setSelectedFile(null);
    setAspectRatio('9:16');
    setReframeMode('speaker_track');
    setSubtitleStyle('hormozi_pop');
    setContentTemplate('general');
    setBrandId('');
    setTargetLang('original');
    setSmartZoom(true);
    setShowHookBanner(true);
    setAutoBroll(false);
    setMaxClips(8);
    setMinDur(18);
    setMaxDur(55);
    setError(null);
    if (fileRef.current) fileRef.current.value = '';
    try {
      window.localStorage.removeItem(INGEST_DRAFT_KEY);
    } catch {
      // ignore
    }
  }, [resetNonce]);

  const handleCreateBrand = async () => {
    if (!newBrandName.trim()) return;
    const saved = await saveBrandTemplate({
      id: '',
      name: newBrandName.trim(),
      primary_color: '#FFFFFF',
      highlight_color: newBrandColor,
      outline_color: '#09090B',
      subtitle_style: subtitleStyle,
      font_size: 64,
      aspect_ratio: aspectRatio,
      watermark_text: newBrandWatermark.trim(),
      cta_badge: 'FOLLOW FOR MORE',
    });
    onBrandCreated(saved);
    setBrandId(saved.id);
    setShowNewBrand(false);
    setNewBrandName('');
  };

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    setError(null);
    try {
      const payloadCommon = {
        aspect_ratio: aspectRatio,
        reframe_mode: reframeMode,
        subtitle_style: subtitleStyle,
        content_template: contentTemplate,
        brand_template_id: brandId || null,
        target_language: targetLang === 'original' ? null : targetLang,
        smart_zoom: smartZoom,
        show_hook_banner: showHookBanner,
        auto_broll: autoBroll,
        max_clips: maxClips,
        min_clip_duration: Math.max(8, Math.min(60, minDur)),
        max_clip_duration: Math.max(minDur + 5, Math.min(120, maxDur)),
      };
      if (mode === 'youtube') {
        if (!youtubeUrl.trim()) {
          setError('Paste a YouTube video URL to analyze.');
          return;
        }
        if (!rightsConfirmed) {
          setError('Please confirm copyright / fair-use permission before processing.');
          return;
        }
        await onSubmitYouTube({
          youtube_url: youtubeUrl.trim(),
          rights_confirmed: rightsConfirmed,
          ...payloadCommon,
        });
      } else {
        if (!selectedFile) {
          setError('Choose a local MP4, MOV, MKV, or WebM file.');
          return;
        }
        await onSubmitUpload({
          file: selectedFile,
          ...payloadCommon,
        });
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to start clipping job.');
    }
  };

  return (
    <section className="relative overflow-hidden rounded-2xl border border-white/10 bg-gradient-to-b from-[#13131b] to-[#0d0d12] p-6 shadow-2xl sm:p-8">
      <div className="pointer-events-none absolute -right-24 -top-24 h-72 w-72 rounded-full bg-[#d4ff00]/10 blur-3xl" />
      <div className="pointer-events-none absolute -bottom-24 -left-24 h-72 w-72 rounded-full bg-violet-600/10 blur-3xl" />

      <div className="relative z-10">
        <div className="mb-5 flex flex-wrap items-center justify-between gap-3">
          <div>
            <div className="mb-1.5 inline-flex items-center gap-1.5 rounded-full border border-[#d4ff00]/25 bg-[#d4ff00]/10 px-3 py-1 text-[11px] font-semibold text-[#d4ff00]">
              <Sparkles className="h-3.5 w-3.5" />
              Context & Emotion AI • 6-Metric Viral Engine • Smart Zoom • Auto B-Roll
            </div>
            <h1 className="text-2xl font-black tracking-tight text-white sm:text-3xl">
              Turn long-form YouTube videos into viral short-form reels
            </h1>
          </div>

          <div className="inline-flex rounded-xl border border-white/10 bg-[#09090b] p-1">
            <button
              type="button"
              onClick={() => setMode('youtube')}
              className={`flex items-center gap-1.5 rounded-lg px-3 py-1.5 text-xs font-semibold transition ${
                mode === 'youtube' ? 'bg-[#d4ff00] text-black' : 'text-zinc-400 hover:text-white'
              }`}
            >
              <Link2 className="h-3.5 w-3.5" />
              YouTube URL
            </button>
            <button
              type="button"
              onClick={() => setMode('upload')}
              className={`flex items-center gap-1.5 rounded-lg px-3 py-1.5 text-xs font-semibold transition ${
                mode === 'upload' ? 'bg-[#d4ff00] text-black' : 'text-zinc-400 hover:text-white'
              }`}
            >
              <Upload className="h-3.5 w-3.5" />
              Upload Video
            </button>
          </div>
        </div>

        <form onSubmit={handleSubmit} className="space-y-4">
          {mode === 'youtube' ? (
            <div className="flex flex-col gap-3 sm:flex-row">
              <div className="relative flex-1">
                <Link2 className="pointer-events-none absolute left-4 top-1/2 h-4 w-4 -translate-y-1/2 text-zinc-400" />
                <input
                  type="url"
                  value={youtubeUrl}
                  onChange={(e) => setYoutubeUrl(e.target.value)}
                  placeholder="https://www.youtube.com/watch?v=..."
                  className="w-full rounded-xl border border-white/15 bg-[#09090b] py-3.5 pl-11 pr-4 text-sm text-white placeholder-zinc-500 transition focus:border-[#d4ff00] focus:outline-none focus:ring-2 focus:ring-[#d4ff00]/20"
                />
              </div>
              <button
                type="submit"
                disabled={isBusy}
                className="flex items-center justify-center gap-2 rounded-xl bg-[#d4ff00] px-6 py-3.5 text-sm font-extrabold text-black shadow-[0_0_24px_rgba(212,255,0,0.28)] transition hover:bg-[#e1ff4d] disabled:cursor-not-allowed disabled:opacity-50"
              >
                <Wand2 className="h-4 w-4" />
                {isBusy ? 'Processing...' : `Generate ${maxClips} Viral Clips`}
              </button>
            </div>
          ) : (
            <div className="flex flex-col gap-3 sm:flex-row">
              <div
                onClick={() => fileRef.current?.click()}
                className="flex flex-1 cursor-pointer items-center justify-between rounded-xl border border-dashed border-white/20 bg-[#09090b] px-4 py-3 text-sm transition hover:border-[#d4ff00]/60"
              >
                <div className="flex items-center gap-3">
                  <Film className="h-5 w-5 text-[#d4ff00]" />
                  <span className="text-zinc-300">
                    {selectedFile ? selectedFile.name : 'Click to select MP4, MOV, MKV, or WebM'}
                  </span>
                </div>
                {selectedFile && (
                  <span className="font-mono text-xs text-zinc-500">
                    {(selectedFile.size / (1024 * 1024)).toFixed(1)} MB
                  </span>
                )}
                <input
                  ref={fileRef}
                  type="file"
                  accept="video/mp4,video/quicktime,video/x-matroska,video/webm"
                  className="hidden"
                  onChange={(e) => setSelectedFile(e.target.files?.[0] ?? null)}
                />
              </div>
              <button
                type="submit"
                disabled={isBusy}
                className="flex items-center justify-center gap-2 rounded-xl bg-[#d4ff00] px-6 py-3.5 text-sm font-extrabold text-black shadow-[0_0_24px_rgba(212,255,0,0.28)] transition hover:bg-[#e1ff4d] disabled:cursor-not-allowed disabled:opacity-50"
              >
                <Wand2 className="h-4 w-4" />
                {isBusy ? 'Processing...' : `Clip (${maxClips} Reels)`}
              </button>
            </div>
          )}

          <div className="grid grid-cols-1 gap-3 pt-1 md:grid-cols-3">
            <div className="rounded-xl border border-white/10 bg-[#0b0b10] p-3">
              <div className="mb-2 text-[11px] font-semibold uppercase tracking-wider text-zinc-400">
                Aspect Ratio
              </div>
              <div className="grid grid-cols-3 gap-1.5">
                {ASPECT_OPTIONS.map((opt) => (
                  <button
                    key={opt.value}
                    type="button"
                    onClick={() => setAspectRatio(opt.value)}
                    className={`rounded-lg border px-2 py-1.5 text-left transition ${
                      aspectRatio === opt.value
                        ? 'border-[#d4ff00] bg-[#d4ff00]/10 text-[#d4ff00]'
                        : 'border-white/5 bg-white/[0.02] text-zinc-300 hover:border-white/15'
                    }`}
                  >
                    <div className="font-mono text-xs font-bold">{opt.value}</div>
                    <div className="truncate text-[10px] text-zinc-400">{opt.sub.split('/')[0]}</div>
                  </button>
                ))}
              </div>
            </div>

            <div className="rounded-xl border border-white/10 bg-[#0b0b10] p-3">
              <div className="mb-2 flex items-center justify-between text-[11px] font-semibold uppercase tracking-wider text-zinc-400">
                <span>Reframing</span>
                <div className="flex items-center gap-2 text-[10px] normal-case">
                  <label className="flex cursor-pointer items-center gap-1 text-zinc-300">
                    <input
                      type="checkbox"
                      checked={smartZoom}
                      onChange={(e) => setSmartZoom(e.target.checked)}
                      className="accent-[#d4ff00]"
                    />
                    <ZoomIn className="h-3 w-3 text-[#d4ff00]" />
                    Zoom
                  </label>
                  <label className="flex cursor-pointer items-center gap-1 text-zinc-300">
                    <input
                      type="checkbox"
                      checked={showHookBanner}
                      onChange={(e) => setShowHookBanner(e.target.checked)}
                      className="accent-[#d4ff00]"
                    />
                    Hook Card
                  </label>
                  <label className="flex cursor-pointer items-center gap-1 text-zinc-300">
                    <input
                      type="checkbox"
                      checked={autoBroll}
                      onChange={(e) => setAutoBroll(e.target.checked)}
                      className="accent-[#d4ff00]"
                    />
                    B-Roll
                  </label>
                </div>
              </div>
              <div className="grid grid-cols-2 gap-1.5">
                {REFRAME_OPTIONS.map((opt) => (
                  <button
                    key={opt.value}
                    type="button"
                    onClick={() => setReframeMode(opt.value)}
                    className={`rounded-lg border px-2 py-2 text-center text-[11px] font-semibold transition ${
                      reframeMode === opt.value
                        ? 'border-[#d4ff00] bg-[#d4ff00]/10 text-[#d4ff00]'
                        : 'border-white/5 bg-white/[0.02] text-zinc-300 hover:border-white/15'
                    }`}
                  >
                    {opt.label}
                  </button>
                ))}
              </div>
            </div>

            <div className="rounded-xl border border-white/10 bg-[#0b0b10] p-3">
              <div className="mb-2 flex items-center justify-between text-[11px] font-semibold uppercase tracking-wider text-zinc-400">
                <span>Animated Captions</span>
                <button
                  type="button"
                  onClick={() => setShowAdvanced((v) => !v)}
                  className="inline-flex items-center gap-1 text-[10px] text-zinc-300 hover:text-[#d4ff00]"
                >
                  <SlidersHorizontal className="h-3 w-3" />
                  {showAdvanced ? 'Less Options' : 'Batch & Templates'}
                </button>
              </div>
              <div className="grid grid-cols-2 gap-1.5">
                {SUBTITLE_OPTIONS.map((opt) => (
                  <button
                    key={opt.value}
                    type="button"
                    onClick={() => setSubtitleStyle(opt.value)}
                    className={`rounded-lg border px-2 py-1.5 text-center text-[11px] font-semibold transition ${
                      subtitleStyle === opt.value
                        ? 'border-[#d4ff00] bg-[#d4ff00]/10 text-[#d4ff00]'
                        : 'border-white/5 bg-white/[0.02] text-zinc-300 hover:border-white/15'
                    }`}
                  >
                    {opt.label}
                  </button>
                ))}
              </div>
            </div>
          </div>

          {showAdvanced && (
            <div className="grid grid-cols-1 gap-3 rounded-xl border border-white/10 bg-[#0b0b10] p-4 sm:grid-cols-2 lg:grid-cols-4">
              <div>
                <label className="mb-1.5 flex items-center justify-between text-xs font-medium text-zinc-300">
                  <span>Batch Clip Count</span>
                  <span className="font-mono font-bold text-[#d4ff00]">{maxClips} clips</span>
                </label>
                <input
                  type="range"
                  min={1}
                  max={40}
                  value={maxClips}
                  onChange={(e) => setMaxClips(Number(e.target.value))}
                  className="w-full accent-[#d4ff00]"
                />
                <div className="mt-1.5 flex gap-1">
                  {[5, 15, 30, 40].map((preset) => (
                    <button
                      key={preset}
                      type="button"
                      onClick={() => setMaxClips(preset)}
                      className={`flex-1 rounded border py-0.5 font-mono text-[10px] font-bold ${
                        maxClips === preset
                          ? 'border-[#d4ff00] bg-[#d4ff00]/15 text-[#d4ff00]'
                          : 'border-white/10 text-zinc-400'
                      }`}
                    >
                      {preset === 30 ? '30+' : preset}
                    </button>
                  ))}
                </div>
              </div>

              <div>
                <label className="mb-1.5 flex items-center gap-1.5 text-xs font-medium text-zinc-300">
                  <Layers className="h-3.5 w-3.5 text-[#d4ff00]" />
                  Template & Custom Duration
                </label>
                <select
                  value={contentTemplate}
                  onChange={(e) => setContentTemplate(e.target.value as ContentTemplate)}
                  className="w-full rounded-lg border border-white/10 bg-[#09090b] px-2.5 py-1.5 text-xs text-white"
                >
                  {contentTemplates.length > 0 ? (
                    contentTemplates.map((t) => (
                      <option key={t.id} value={t.id}>
                        {t.label}
                      </option>
                    ))
                  ) : (
                    <>
                      <option value="general">General Viral</option>
                      <option value="podcast">Podcast / Interview</option>
                      <option value="tutorial">Tutorial / How-To</option>
                      <option value="explainer">Deep Explainer</option>
                      <option value="promo">Promo / Launch</option>
                      <option value="storytime">Storytime</option>
                      <option value="comedy">Comedy / Reactions</option>
                    </>
                  )}
                </select>
                <div className="mt-1.5 flex items-center gap-1.5 font-mono text-[10px] text-zinc-400">
                  <span>Min</span>
                  <input
                    type="number"
                    min={8}
                    max={60}
                    value={minDur}
                    onChange={(e) => setMinDur(Number(e.target.value))}
                    className="w-14 rounded border border-white/10 bg-[#09090b] px-1.5 py-0.5 text-white"
                  />
                  <span>s — Max</span>
                  <input
                    type="number"
                    min={15}
                    max={120}
                    value={maxDur}
                    onChange={(e) => setMaxDur(Number(e.target.value))}
                    className="w-14 rounded border border-white/10 bg-[#09090b] px-1.5 py-0.5 text-white"
                  />
                  <span>s</span>
                </div>
              </div>

              <div>
                <label className="mb-1.5 flex items-center justify-between text-xs font-medium text-zinc-300">
                  <span className="inline-flex items-center gap-1.5">
                    <Palette className="h-3.5 w-3.5 text-cyan-400" />
                    Brand Kit
                  </span>
                  <button
                    type="button"
                    onClick={() => setShowNewBrand((v) => !v)}
                    className="inline-flex items-center gap-0.5 text-[10px] text-[#d4ff00]"
                  >
                    <Plus className="h-3 w-3" /> New
                  </button>
                </label>
                <select
                  value={brandId}
                  onChange={(e) => setBrandId(e.target.value)}
                  className="w-full rounded-lg border border-white/10 bg-[#09090b] px-2.5 py-2 text-xs text-white"
                >
                  <option value="">No Brand Kit (Custom)</option>
                  {brandTemplates.map((b) => (
                    <option key={b.id} value={b.id}>
                      {b.name} ({b.watermark_text || b.aspect_ratio})
                    </option>
                  ))}
                </select>
                {showNewBrand && (
                  <div className="mt-2 space-y-1.5 rounded-lg border border-white/10 bg-[#09090b] p-2">
                    <input
                      type="text"
                      placeholder="Brand Name"
                      value={newBrandName}
                      onChange={(e) => setNewBrandName(e.target.value)}
                      className="w-full rounded border border-white/10 bg-zinc-950 px-2 py-1 text-[11px] text-white"
                    />
                    <div className="flex gap-1">
                      <input
                        type="text"
                        placeholder="@Watermark"
                        value={newBrandWatermark}
                        onChange={(e) => setNewBrandWatermark(e.target.value)}
                        className="flex-1 rounded border border-white/10 bg-zinc-950 px-2 py-1 text-[11px] text-white"
                      />
                      <input
                        type="color"
                        value={newBrandColor}
                        onChange={(e) => setNewBrandColor(e.target.value)}
                        className="h-6 w-8 rounded bg-transparent"
                      />
                    </div>
                    <button
                      type="button"
                      onClick={handleCreateBrand}
                      className="w-full rounded bg-[#d4ff00] py-1 text-[11px] font-bold text-black"
                    >
                      Save Brand Kit
                    </button>
                  </div>
                )}
              </div>

              <div>
                <label className="mb-1.5 flex items-center gap-1.5 text-xs font-medium text-zinc-300">
                  <Globe2 className="h-3.5 w-3.5 text-violet-400" />
                  Caption Translation (100+)
                </label>
                <select
                  value={targetLang}
                  onChange={(e) => setTargetLang(e.target.value)}
                  className="w-full rounded-lg border border-white/10 bg-[#09090b] px-2.5 py-2 text-xs text-white"
                >
                  <option value="original">Original Language</option>
                  {languages.map((lang) => (
                    <option key={lang.code} value={lang.code}>
                      {lang.name} ({lang.code})
                    </option>
                  ))}
                </select>
                <p className="mt-1.5 text-[10px] text-zinc-500">
                  AI Dubbing per clip also available in Studio Editor.
                </p>
              </div>
            </div>
          )}

          {mode === 'youtube' && (
            <label className="flex cursor-pointer items-center gap-2 text-xs text-zinc-400">
              <input
                type="checkbox"
                checked={rightsConfirmed}
                onChange={(e) => setRightsConfirmed(e.target.checked)}
                className="h-4 w-4 rounded border-white/20 bg-zinc-900 accent-[#d4ff00]"
              />
              <ShieldCheck className="h-3.5 w-3.5 text-emerald-400" />
              <span>
                I confirm I hold content rights, creator permission, or fair-use rights and will credit the original creator.
              </span>
            </label>
          )}

          {error && (
            <div className="rounded-xl border border-red-500/30 bg-red-500/10 px-4 py-2.5 text-xs font-medium text-red-300">
              {error}
            </div>
          )}
        </form>
      </div>
    </section>
  );
};
