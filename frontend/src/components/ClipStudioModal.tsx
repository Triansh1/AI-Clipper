import React, { useMemo, useRef, useState } from 'react';
import {
  CalendarClock,
  Captions,
  Check,
  Copy,
  Crop,
  Download,
  ExternalLink,
  FileText,
  Globe2,
  Layers,
  Loader2,
  RefreshCw,
  Scissors,
  Send,
  Share2,
  Sparkles,
  Trash2,
  Volume2,
  X,
  ZoomIn,
} from 'lucide-react';
import type {
  AspectRatio,
  BrandTemplate,
  BRollOverlay,
  ClipSegment,
  ExportPreset,
  LanguageOption,
  ReframeMode,
  ScheduledPost,
  SubtitleCustomization,
  SubtitleStyle,
  TranscriptSegment,
  WordTiming,
} from '../types';
import {
  generateClipBroll,
  getClipDownloadUrl,
  publishClip,
  scheduleClipPost,
  submitClipFeedback,
  translateAndDubClip,
  updateAndRerenderClip,
} from '../api';

interface ClipStudioModalProps {
  jobId: string;
  clip: ClipSegment;
  maxSourceDuration: number;
  brandTemplates: BrandTemplate[];
  languages: LanguageOption[];
  exportPresets: Record<string, ExportPreset>;
  onClose: () => void;
  onClipUpdated: (updated: ClipSegment) => void;
  onScheduled: (post: ScheduledPost) => void;
}

const HIGHLIGHT_PRESETS = ['#FFE600', '#D4FF00', '#00F5D4', '#FF3B9A', '#60A5FA', '#FFFFFF'];
const POWER_KEYWORDS = new Set([
  'secret', 'viral', 'why', 'never', 'always', 'crazy', 'insane', 'truth',
  'mistake', 'million', 'billion', 'free', 'nobody', 'everyone', 'shocking',
  'hilarious', 'money', 'stop', 'wait', 'actually', 'literally', 'best', 'worst',
]);

export const ClipStudioModal: React.FC<ClipStudioModalProps> = ({
  jobId,
  clip,
  maxSourceDuration,
  brandTemplates,
  languages,
  exportPresets,
  onClose,
  onClipUpdated,
  onScheduled,
}) => {
  const [tab, setTab] = useState<
    'captions' | 'frame' | 'transcript' | 'broll' | 'translate' | 'publish'
  >('captions');
  const [start, setStart] = useState(clip.start);
  const [end, setEnd] = useState(clip.end);
  const [aspectRatio, setAspectRatio] = useState<AspectRatio>(clip.aspect_ratio);
  const [reframeMode, setReframeMode] = useState<ReframeMode>(clip.reframe_mode);
  const [smartZoom, setSmartZoom] = useState<boolean>(clip.smart_zoom ?? true);
  const [showHookBanner, setShowHookBanner] = useState<boolean>(clip.show_hook_banner ?? true);
  const [manualPanX, setManualPanX] = useState(clip.manual_pan_x);
  const [brandId, setBrandId] = useState(clip.brand_template_id || '');
  const [watermarkText, setWatermarkText] = useState(clip.watermark_text || '');
  const [subConfig, setSubConfig] = useState<SubtitleCustomization>(clip.subtitle_config);
  const [segments, setSegments] = useState<TranscriptSegment[]>(clip.transcript_segments);
  const [brollItems, setBrollItems] = useState<BRollOverlay[]>(clip.broll_items || []);
  const [useTranslated, setUseTranslated] = useState<boolean>(Boolean(clip.translated_language));
  const [targetLang, setTargetLang] = useState<string>(clip.translated_language || 'es');
  const [langSearch, setLangSearch] = useState('');
  const [generateDub, setGenerateDub] = useState(true);

  const [webhookUrl, setWebhookUrl] = useState('');
  const [publishPlatform, setPublishPlatform] = useState<'tiktok' | 'reels' | 'shorts' | 'linkedin' | 'webhook'>('tiktok');
  const [exportPreset, setExportPreset] = useState<string>('tiktok_hd');
  const [scheduleAt, setScheduleAt] = useState<string>(() => {
    const d = new Date(Date.now() + 3600 * 1000);
    return d.toISOString().slice(0, 16);
  });
  const [publishStatus, setPublishStatus] = useState<string | null>(null);
  const [perfViews, setPerfViews] = useState<number>(clip.performance?.views ?? 0);
  const [perfLikes, setPerfLikes] = useState<number>(clip.performance?.likes ?? 0);
  const [perfWatch, setPerfWatch] = useState<number>(clip.performance?.avg_watch_pct ?? 0);
  const [perfSaved, setPerfSaved] = useState(false);

  const [currentTime, setCurrentTime] = useState(0);
  const [isRendering, setIsRendering] = useState(false);
  const [isTranslating, setIsTranslating] = useState(false);
  const [isBrollBusy, setIsBrollBusy] = useState(false);
  const [isPublishing, setIsPublishing] = useState(false);
  const [renderSaved, setRenderSaved] = useState(false);
  const [renderErr, setRenderErr] = useState<string | null>(null);
  const [copiedKey, setCopiedKey] = useState<string | null>(null);
  const videoRef = useRef<HTMLVideoElement>(null);

  const clipDur = Math.max(1, end - start);

  const activeSegmentsForPreview =
    useTranslated && clip.translated_segments && clip.translated_segments.length > 0
      ? clip.translated_segments
      : segments;

  const phrases = useMemo(() => {
    const out: WordTiming[][] = [];
    for (const seg of activeSegmentsForPreview) {
      if (seg.deleted) continue;
      const words: WordTiming[] = (
        seg.words.length > 0
          ? seg.words
          : seg.text
              .split(/\s+/)
              .filter(Boolean)
              .map((w, i, arr): WordTiming => {
                const dur = Math.max(0.2, seg.end - seg.start);
                const step = dur / Math.max(1, arr.length);
                return {
                  word: w,
                  start: seg.start + i * step,
                  end: seg.start + (i + 1) * step,
                  confidence: 1,
                  deleted: false,
                };
              })
      ).filter((w) => !w.deleted);

      const maxW = Math.max(1, subConfig.max_words_per_line);
      for (let i = 0; i < words.length; i += maxW) {
        out.push(words.slice(i, i + maxW));
      }
    }
    return out;
  }, [activeSegmentsForPreview, subConfig.max_words_per_line]);

  const activePhrase = useMemo(() => {
    return phrases.find(
      (p) =>
        p.length > 0 &&
        currentTime >= p[0].start - 0.05 &&
        currentTime <= p[p.length - 1].end + 0.1
    );
  }, [phrases, currentTime]);

  const activeFocus = useMemo(() => {
    if (!clip.speaker_focus_points.length) return null;
    let best = clip.speaker_focus_points[0];
    for (const pt of clip.speaker_focus_points) {
      if (pt.t <= currentTime) best = pt;
      else break;
    }
    return best;
  }, [clip.speaker_focus_points, currentTime]);

  const filteredLanguages = useMemo(() => {
    const q = langSearch.trim().toLowerCase();
    if (!q) return languages;
    return languages.filter(
      (l) => l.name.toLowerCase().includes(q) || l.code.toLowerCase().includes(q)
    );
  }, [languages, langSearch]);

  const seekTo = (relTime: number) => {
    const clamped = Math.max(0, Math.min(clipDur, relTime));
    setCurrentTime(clamped);
    if (videoRef.current) {
      videoRef.current.currentTime = clamped;
    }
  };

  const applyBrandPreset = (id: string) => {
    setBrandId(id);
    const found = brandTemplates.find((b) => b.id === id);
    if (found) {
      setAspectRatio(found.aspect_ratio);
      setWatermarkText(found.watermark_text);
      setSubConfig((prev) => ({
        ...prev,
        style: found.subtitle_style,
        font_size: found.font_size,
        primary_color: found.primary_color,
        highlight_color: found.highlight_color,
        outline_color: found.outline_color,
      }));
    }
  };

  const handleRenderUpdate = async () => {
    setIsRendering(true);
    setRenderErr(null);
    setRenderSaved(false);
    try {
      const updated = await updateAndRerenderClip(jobId, clip.id, {
        start,
        end,
        aspect_ratio: aspectRatio,
        reframe_mode: reframeMode,
        smart_zoom: smartZoom,
        show_hook_banner: showHookBanner,
        manual_pan_x: manualPanX,
        brand_template_id: brandId || null,
        watermark_text: watermarkText,
        subtitle_config: subConfig,
        transcript_segments: segments,
        broll_items: brollItems,
        use_translated_captions: useTranslated,
        apply_dubbing: Boolean(clip.dubbed_audio_url),
      });
      onClipUpdated(updated);
      setSegments(updated.transcript_segments);
      setBrollItems(updated.broll_items || []);
      setRenderSaved(true);
      setTimeout(() => setRenderSaved(false), 2500);
      if (videoRef.current) videoRef.current.load();
    } catch (err) {
      setRenderErr(err instanceof Error ? err.message : 'Failed to re-render clip');
    } finally {
      setIsRendering(false);
    }
  };

  const handleTranslateDub = async () => {
    setIsTranslating(true);
    setRenderErr(null);
    try {
      const updated = await translateAndDubClip(jobId, clip.id, {
        target_language: targetLang,
        generate_dub: generateDub,
        re_render: true,
      });
      onClipUpdated(updated);
      setUseTranslated(true);
      if (videoRef.current) videoRef.current.load();
    } catch (err) {
      setRenderErr(err instanceof Error ? err.message : 'Translation/dubbing failed');
    } finally {
      setIsTranslating(false);
    }
  };

  const handleGenerateBroll = async () => {
    setIsBrollBusy(true);
    setRenderErr(null);
    try {
      const updated = await generateClipBroll(jobId, clip.id, 2);
      onClipUpdated(updated);
      setBrollItems(updated.broll_items || []);
      if (videoRef.current) videoRef.current.load();
    } catch (err) {
      setRenderErr(err instanceof Error ? err.message : 'B-roll generation failed');
    } finally {
      setIsBrollBusy(false);
    }
  };

  const handlePublish = async () => {
    setIsPublishing(true);
    setPublishStatus(null);
    try {
      const res = await publishClip({
        job_id: jobId,
        clip_id: clip.id,
        platform: publishPlatform,
        export_preset: exportPreset,
        title: clip.title,
        caption: clip.platform_metadata.tiktok_caption,
        hashtags: clip.platform_metadata.hashtags,
        webhook_url: publishPlatform === 'webhook' ? webhookUrl : '',
      });
      setPublishStatus(res.message);
      if (res.upload_portal_url) {
        window.open(res.upload_portal_url, '_blank', 'noopener,noreferrer');
      }
    } catch (err) {
      setPublishStatus(err instanceof Error ? err.message : 'Publish failed');
    } finally {
      setIsPublishing(false);
    }
  };

  const handleSchedule = async () => {
    setIsPublishing(true);
    setPublishStatus(null);
    try {
      const post = await scheduleClipPost({
        job_id: jobId,
        clip_id: clip.id,
        platform: publishPlatform,
        export_preset: exportPreset,
        scheduled_at: new Date(scheduleAt).toISOString(),
        title: clip.title,
        caption: clip.platform_metadata.tiktok_caption,
        hashtags: clip.platform_metadata.hashtags,
        webhook_url: webhookUrl,
      });
      onScheduled(post);
      setPublishStatus(`Scheduled for ${new Date(post.scheduled_at).toLocaleString()}!`);
    } catch (err) {
      setPublishStatus(err instanceof Error ? err.message : 'Schedule failed');
    } finally {
      setIsPublishing(false);
    }
  };

  const handleSaveMetrics = async () => {
    const updated = await submitClipFeedback(jobId, clip.id, {
      views: perfViews,
      likes: perfLikes,
      avg_watch_pct: perfWatch,
    });
    onClipUpdated(updated);
    setPerfSaved(true);
    setTimeout(() => setPerfSaved(false), 1800);
  };

  const handleNativeShare = async () => {
    if (navigator.share) {
      await navigator.share({
        title: clip.title,
        text: `${clip.platform_metadata.tiktok_caption}\n\n${clip.platform_metadata.hashtags.join(' ')}`,
        url: window.location.origin + getClipDownloadUrl(jobId, clip.id),
      });
    }
  };

  const handleEditSegmentText = (segId: number, newText: string) => {
    setSegments((prev) =>
      prev.map((seg) => {
        if (seg.id !== segId) return seg;
        const tokens = newText.split(/\s+/).filter(Boolean);
        const dur = Math.max(0.2, seg.end - seg.start);
        const step = dur / Math.max(1, tokens.length);
        const words: WordTiming[] = tokens.map((tok, i) => ({
          word: tok,
          start: Number((seg.start + i * step).toFixed(3)),
          end: Number((seg.start + (i + 1) * step).toFixed(3)),
          confidence: 1.0,
          deleted: false,
        }));
        return { ...seg, text: newText, words };
      })
    );
  };

  const toggleSegmentDeleted = (segId: number) => {
    setSegments((prev) =>
      prev.map((seg) => (seg.id === segId ? { ...seg, deleted: !seg.deleted } : seg))
    );
  };

  const toggleWordDeleted = (segId: number, wordIdx: number) => {
    setSegments((prev) =>
      prev.map((seg) => {
        if (seg.id !== segId) return seg;
        const words = seg.words.map((w, idx) =>
          idx === wordIdx ? { ...w, deleted: !w.deleted } : w
        );
        return { ...seg, words };
      })
    );
  };

  const copyText = async (key: string, txt: string) => {
    await navigator.clipboard.writeText(txt);
    setCopiedKey(key);
    setTimeout(() => setCopiedKey(null), 1600);
  };

  const posClass =
    subConfig.position === 'top'
      ? 'top-[12%]'
      : subConfig.position === 'middle'
      ? 'top-1/2 -translate-y-1/2'
      : 'bottom-[14%]';

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/80 p-3 backdrop-blur-md sm:p-5">
      <div className="flex max-h-[94vh] w-full max-w-6xl flex-col overflow-hidden rounded-2xl border border-white/15 bg-[#111116] shadow-2xl">
        {/* Header */}
        <div className="flex items-center justify-between border-b border-white/10 px-5 py-3">
          <div className="flex min-w-0 items-center gap-3">
            <span className="rounded-md bg-[#d4ff00] px-2 py-0.5 font-mono text-xs font-extrabold text-black">
              #{clip.rank} • {clip.scores.overall}/100
            </span>
            <h2 className="truncate text-sm font-bold text-white sm:text-base">{clip.title}</h2>
          </div>
          <button
            type="button"
            onClick={onClose}
            className="rounded-lg p-1.5 text-zinc-400 transition hover:bg-white/10 hover:text-white"
          >
            <X className="h-5 w-5" />
          </button>
        </div>

        {/* Body */}
        <div className="grid flex-1 grid-cols-1 overflow-y-auto lg:grid-cols-12">
          {/* Left Video Preview + Precision Timeline */}
          <div className="flex flex-col justify-between border-b border-white/10 bg-[#08080b] p-4 lg:col-span-5 lg:border-b-0 lg:border-r">
            <div className="relative flex max-h-[430px] w-full items-center justify-center overflow-hidden rounded-2xl border border-white/10 bg-black">
              <video
                ref={videoRef}
                src={clip.video_url}
                controls
                playsInline
                onTimeUpdate={(e) => setCurrentTime(e.currentTarget.currentTime)}
                className="max-h-[430px] w-full object-contain"
              />

              {watermarkText && (
                <div className="pointer-events-none absolute right-3 top-3 rounded bg-black/50 px-2 py-0.5 font-mono text-[10px] font-bold text-white/80">
                  {watermarkText}
                </div>
              )}

              {showHookBanner && currentTime <= 4.2 && (
                <div
                  className={`pointer-events-none absolute inset-x-6 flex justify-center ${
                    reframeMode === 'split_gameplay' || reframeMode === 'dual_cam_split'
                      ? 'top-[31%]'
                      : 'top-[5%]'
                  }`}
                >
                  <div className="rounded-xl bg-white px-3.5 py-1.5 text-center text-xs font-extrabold leading-snug text-black shadow-xl">
                    {clip.title}
                  </div>
                </div>
              )}

              {subConfig.enabled && activePhrase && (
                <div
                  className={`pointer-events-none absolute inset-x-4 flex flex-wrap justify-center gap-x-1.5 gap-y-0.5 text-center ${posClass}`}
                >
                  <div
                    className={`rounded-lg px-2.5 py-1 font-extrabold leading-tight tracking-tight ${
                      subConfig.style === 'minimal_clean' ? 'bg-black/75' : ''
                    }`}
                    style={{
                      fontSize: `${Math.max(14, Math.round(subConfig.font_size * 0.34))}px`,
                      textShadow:
                        subConfig.style === 'minimal_clean'
                          ? 'none'
                          : `0 2px 10px ${subConfig.outline_color}, 0 0 4px #000`,
                    }}
                  >
                    {activePhrase.map((w, idx) => {
                      const isActive = currentTime >= w.start && currentTime <= w.end + 0.08;
                      const cleanToken = w.word.toLowerCase().replace(/[^a-z0-9]/g, '');
                      const isKeyword =
                        (subConfig.highlight_keywords ?? true) &&
                        (POWER_KEYWORDS.has(cleanToken) || /^\d+$/.test(cleanToken));
                      const useHighlight =
                        subConfig.style === 'minimal_clean' ? isKeyword : isActive;
                      const label = subConfig.uppercase ? w.word.toUpperCase() : w.word;
                      return (
                        <span
                          key={`${w.start}-${idx}`}
                          className="inline-block px-0.5 transition-transform duration-75"
                          style={{
                            color: useHighlight ? subConfig.highlight_color : subConfig.primary_color,
                            transform:
                              isActive && subConfig.style === 'hormozi_pop'
                                ? 'scale(1.12)'
                                : 'scale(1)',
                          }}
                        >
                          {label}
                        </span>
                      );
                    })}
                  </div>
                </div>
              )}
            </div>

            {/* Precision Multi-Track Timeline Scrubber */}
            <div className="mt-3 rounded-xl border border-white/10 bg-[#121218] p-3">
              <div className="mb-1.5 flex items-center justify-between font-mono text-[10px] text-zinc-400">
                <span>TIMELINE ({currentTime.toFixed(1)}s / {clipDur.toFixed(1)}s)</span>
                {activeFocus && (
                  <span>
                    Focus X={Math.round(activeFocus.x * 100)}% • Faces={activeFocus.faces}
                  </span>
                )}
              </div>
              <div
                className="relative h-9 cursor-pointer overflow-hidden rounded-lg border border-white/10 bg-[#09090b]"
                onClick={(e) => {
                  const rect = e.currentTarget.getBoundingClientRect();
                  const pct = (e.clientX - rect.left) / Math.max(1, rect.width);
                  seekTo(pct * clipDur);
                }}
              >
                {/* Speech blocks */}
                {segments.map((seg) => {
                  const left = Math.max(0, (seg.start / clipDur) * 100);
                  const width = Math.max(1.5, ((seg.end - seg.start) / clipDur) * 100);
                  return (
                    <div
                      key={seg.id}
                      title={`${seg.speaker || 'Speaker 1'}: ${seg.text}`}
                      className={`absolute top-1 h-4 rounded-sm ${
                        seg.deleted
                          ? 'bg-red-500/40 line-through'
                          : seg.speaker?.includes('2')
                          ? 'bg-cyan-400/50'
                          : 'bg-[#d4ff00]/45'
                      }`}
                      style={{ left: `${left}%`, width: `${Math.min(100 - left, width)}%` }}
                    />
                  );
                })}
                {/* B-roll blocks */}
                {brollItems.map((b) => {
                  const left = Math.max(0, (b.start / clipDur) * 100);
                  const width = Math.max(2, ((b.end - b.start) / clipDur) * 100);
                  return (
                    <div
                      key={b.id}
                      title={`B-Roll: ${b.keyword}`}
                      className="absolute bottom-1 h-2.5 rounded-sm bg-amber-400/75"
                      style={{ left: `${left}%`, width: `${Math.min(100 - left, width)}%` }}
                    />
                  );
                })}
                {/* Playhead */}
                <div
                  className="absolute inset-y-0 w-0.5 bg-white shadow-[0_0_8px_#fff]"
                  style={{ left: `${Math.min(100, (currentTime / clipDur) * 100)}%` }}
                />
              </div>
            </div>

            <div className="mt-3 flex w-full gap-2">
              <a
                href={getClipDownloadUrl(jobId, clip.id)}
                download
                className="flex flex-1 items-center justify-center gap-2 rounded-xl bg-[#d4ff00] py-2.5 text-xs font-extrabold text-black transition hover:bg-[#e1ff4d]"
              >
                <Download className="h-4 w-4" />
                Download HD MP4
              </a>
              {clip.srt_url && (
                <a
                  href={clip.srt_url}
                  download={`${clip.id}.srt`}
                  className="flex items-center justify-center gap-1.5 rounded-xl border border-white/15 bg-white/5 px-3 py-2.5 text-xs font-bold text-zinc-200 hover:bg-white/10"
                >
                  <FileText className="h-3.5 w-3.5" />
                  .SRT
                </a>
              )}
            </div>
          </div>

          {/* Right Controls */}
          <div className="flex flex-col p-4 sm:p-5 lg:col-span-7">
            <div className="mb-4 grid grid-cols-3 gap-1 rounded-xl border border-white/10 bg-[#09090b] p-1 sm:grid-cols-6">
              {[
                { id: 'captions', label: 'Captions', icon: Captions },
                { id: 'frame', label: 'Timeline', icon: Crop },
                { id: 'transcript', label: 'Text Edit', icon: Scissors },
                { id: 'broll', label: 'AI B-Roll', icon: Layers },
                { id: 'translate', label: '100+ Lang', icon: Globe2 },
                { id: 'publish', label: 'Publish', icon: Send },
              ].map((t) => {
                const Icon = t.icon;
                return (
                  <button
                    key={t.id}
                    type="button"
                    onClick={() => setTab(t.id as typeof tab)}
                    className={`flex items-center justify-center gap-1 rounded-lg px-2 py-2 text-[11px] font-semibold transition ${
                      tab === t.id ? 'bg-[#d4ff00] text-black' : 'text-zinc-400 hover:text-white'
                    }`}
                  >
                    <Icon className="h-3.5 w-3.5 shrink-0" />
                    <span className="truncate">{t.label}</span>
                  </button>
                );
              })}
            </div>

            <div className="flex-1 space-y-3.5 overflow-y-auto pr-1">
              {tab === 'captions' && (
                <div className="space-y-3.5">
                  <div className="grid grid-cols-1 gap-2 sm:grid-cols-3">
                    <label className="flex items-center justify-between rounded-xl border border-white/10 bg-[#0b0b10] p-3">
                      <span className="text-xs font-semibold text-white">Burn-in Captions</span>
                      <input
                        type="checkbox"
                        checked={subConfig.enabled}
                        onChange={(e) => setSubConfig({ ...subConfig, enabled: e.target.checked })}
                        className="h-4 w-4 accent-[#d4ff00]"
                      />
                    </label>
                    <label className="flex items-center justify-between rounded-xl border border-white/10 bg-[#0b0b10] p-3">
                      <span className="text-xs font-semibold text-white">Speaker Labels</span>
                      <input
                        type="checkbox"
                        checked={Boolean(subConfig.show_speaker_label)}
                        onChange={(e) =>
                          setSubConfig({ ...subConfig, show_speaker_label: e.target.checked })
                        }
                        className="h-4 w-4 accent-[#d4ff00]"
                      />
                    </label>
                    <label className="flex items-center justify-between rounded-xl border border-white/10 bg-[#0b0b10] p-3">
                      <span className="text-xs font-semibold text-white">Keyword Highlight</span>
                      <input
                        type="checkbox"
                        checked={subConfig.highlight_keywords ?? true}
                        onChange={(e) =>
                          setSubConfig({ ...subConfig, highlight_keywords: e.target.checked })
                        }
                        className="h-4 w-4 accent-[#d4ff00]"
                      />
                    </label>
                  </div>

                  {/* Brand Kit + Watermark */}
                  <div className="grid grid-cols-1 gap-3 rounded-xl border border-white/10 bg-[#0b0b10] p-3 sm:grid-cols-2">
                    <div>
                      <label className="mb-1 block text-[11px] text-zinc-400">Apply Brand Kit</label>
                      <select
                        value={brandId}
                        onChange={(e) => applyBrandPreset(e.target.value)}
                        className="w-full rounded-lg border border-white/10 bg-[#09090b] px-2.5 py-1.5 text-xs text-white"
                      >
                        <option value="">Custom Styling</option>
                        {brandTemplates.map((b) => (
                          <option key={b.id} value={b.id}>
                            {b.name}
                          </option>
                        ))}
                      </select>
                    </div>
                    <div>
                      <label className="mb-1 block text-[11px] text-zinc-400">Corner Watermark</label>
                      <input
                        type="text"
                        value={watermarkText}
                        onChange={(e) => setWatermarkText(e.target.value)}
                        placeholder="@YourBrand"
                        className="w-full rounded-lg border border-white/10 bg-[#09090b] px-2.5 py-1.5 text-xs text-white"
                      />
                    </div>
                  </div>

                  <div className="grid grid-cols-2 gap-2">
                    {(
                      [
                        { id: 'hormozi_pop', label: 'Hormozi Pop' },
                        { id: 'karaoke_glow', label: 'Karaoke Glow' },
                        { id: 'neon_kinetic', label: 'Neon Kinetic' },
                        { id: 'minimal_clean', label: 'Minimal Clean' },
                      ] as Array<{ id: SubtitleStyle; label: string }>
                    ).map((st) => (
                      <button
                        key={st.id}
                        type="button"
                        onClick={() => setSubConfig({ ...subConfig, style: st.id })}
                        className={`rounded-xl border px-3 py-2 text-left text-xs font-semibold transition ${
                          subConfig.style === st.id
                            ? 'border-[#d4ff00] bg-[#d4ff00]/10 text-[#d4ff00]'
                            : 'border-white/10 bg-[#0b0b10] text-zinc-300'
                        }`}
                      >
                        {st.label}
                      </button>
                    ))}
                  </div>

                  <div className="grid grid-cols-2 gap-3">
                    <div className="rounded-xl border border-white/10 bg-[#0b0b10] p-3">
                      <div className="mb-1 flex justify-between text-xs">
                        <span className="text-zinc-400">Font Size</span>
                        <span className="font-mono font-bold text-white">{subConfig.font_size}px</span>
                      </div>
                      <input
                        type="range"
                        min={36}
                        max={92}
                        value={subConfig.font_size}
                        onChange={(e) =>
                          setSubConfig({ ...subConfig, font_size: Number(e.target.value) })
                        }
                        className="w-full accent-[#d4ff00]"
                      />
                    </div>
                    <div className="rounded-xl border border-white/10 bg-[#0b0b10] p-3">
                      <div className="mb-1 flex justify-between text-xs">
                        <span className="text-zinc-400">Words / Line</span>
                        <span className="font-mono font-bold text-white">
                          {subConfig.max_words_per_line}
                        </span>
                      </div>
                      <input
                        type="range"
                        min={1}
                        max={7}
                        value={subConfig.max_words_per_line}
                        onChange={(e) =>
                          setSubConfig({
                            ...subConfig,
                            max_words_per_line: Number(e.target.value),
                          })
                        }
                        className="w-full accent-[#d4ff00]"
                      />
                    </div>
                  </div>

                  <div className="grid grid-cols-2 gap-3">
                    <div className="rounded-xl border border-white/10 bg-[#0b0b10] p-3">
                      <div className="mb-2 text-xs text-zinc-400">Position</div>
                      <div className="grid grid-cols-3 gap-1">
                        {(['top', 'middle', 'bottom'] as const).map((pos) => (
                          <button
                            key={pos}
                            type="button"
                            onClick={() => setSubConfig({ ...subConfig, position: pos })}
                            className={`rounded-lg border py-1 text-xs font-semibold capitalize ${
                              subConfig.position === pos
                                ? 'border-[#d4ff00] bg-[#d4ff00]/10 text-[#d4ff00]'
                                : 'border-white/10 text-zinc-400'
                            }`}
                          >
                            {pos}
                          </button>
                        ))}
                      </div>
                    </div>
                    <div className="rounded-xl border border-white/10 bg-[#0b0b10] p-3">
                      <div className="mb-2 flex items-center justify-between text-xs text-zinc-400">
                        <span>Highlight</span>
                        <label className="flex items-center gap-1 text-[11px] text-zinc-300">
                          <input
                            type="checkbox"
                            checked={subConfig.uppercase}
                            onChange={(e) =>
                              setSubConfig({ ...subConfig, uppercase: e.target.checked })
                            }
                            className="accent-[#d4ff00]"
                          />
                          CAPS
                        </label>
                      </div>
                      <div className="flex items-center gap-1.5">
                        {HIGHLIGHT_PRESETS.map((hex) => (
                          <button
                            key={hex}
                            type="button"
                            onClick={() => setSubConfig({ ...subConfig, highlight_color: hex })}
                            className={`h-5 w-5 rounded-full border-2 ${
                              subConfig.highlight_color.toUpperCase() === hex
                                ? 'scale-110 border-white'
                                : 'border-transparent'
                            }`}
                            style={{ backgroundColor: hex }}
                          />
                        ))}
                      </div>
                    </div>
                  </div>
                </div>
              )}

              {tab === 'frame' && (
                <div className="space-y-4">
                  <div className="rounded-xl border border-white/10 bg-[#0b0b10] p-3.5">
                    <div className="mb-2 text-xs font-semibold text-zinc-300">Aspect Ratio</div>
                    <div className="grid grid-cols-3 gap-2">
                      {(['9:16', '1:1', '16:9'] as AspectRatio[]).map((ar) => (
                        <button
                          key={ar}
                          type="button"
                          onClick={() => setAspectRatio(ar)}
                          className={`rounded-xl border py-2 font-mono text-xs font-bold ${
                            aspectRatio === ar
                              ? 'border-[#d4ff00] bg-[#d4ff00]/10 text-[#d4ff00]'
                              : 'border-white/10 text-zinc-400'
                          }`}
                        >
                          {ar}
                        </button>
                      ))}
                    </div>
                  </div>

                  <div className="rounded-xl border border-white/10 bg-[#0b0b10] p-3.5">
                    <div className="mb-2 flex flex-wrap items-center justify-between gap-2">
                      <span className="text-xs font-semibold text-zinc-300">Smart Reframing</span>
                      <div className="flex items-center gap-3">
                        <label className="flex cursor-pointer items-center gap-1.5 text-xs text-zinc-200">
                          <input
                            type="checkbox"
                            checked={showHookBanner}
                            onChange={(e) => setShowHookBanner(e.target.checked)}
                            className="accent-[#d4ff00]"
                          />
                          Hook Card (0–4s)
                        </label>
                        <label className="flex cursor-pointer items-center gap-1.5 text-xs text-zinc-200">
                          <input
                            type="checkbox"
                            checked={smartZoom}
                            onChange={(e) => setSmartZoom(e.target.checked)}
                            className="accent-[#d4ff00]"
                          />
                          <ZoomIn className="h-3.5 w-3.5 text-[#d4ff00]" />
                          Smart Zoom
                        </label>
                      </div>
                    </div>
                    <div className="grid grid-cols-2 gap-2 sm:grid-cols-3">
                      {(
                        [
                          { id: 'speaker_track', label: 'Auto Track / Split' },
                          { id: 'split_gameplay', label: '1 Cam Top + Game' },
                          { id: 'dual_cam_split', label: '2 Cams Top + Game' },
                          { id: 'wide_split', label: 'Wide Game + Blur' },
                          { id: 'center_crop', label: 'Center Crop' },
                          { id: 'blur_fill', label: 'Blur Fill' },
                        ] as Array<{ id: ReframeMode; label: string }>
                      ).map((rm) => (
                        <button
                          key={rm.id}
                          type="button"
                          onClick={() => setReframeMode(rm.id)}
                          className={`rounded-xl border px-2 py-2 text-xs font-semibold ${
                            reframeMode === rm.id
                              ? 'border-[#d4ff00] bg-[#d4ff00]/10 text-[#d4ff00]'
                              : 'border-white/10 text-zinc-400'
                          }`}
                        >
                          {rm.label}
                        </button>
                      ))}
                    </div>

                    <div className="mt-3">
                      <div className="mb-1 flex justify-between text-xs">
                        <span className="text-zinc-400">Horizontal Framing Nudge</span>
                        <span className="font-mono text-zinc-200">
                          {Math.round(manualPanX * 100)}%
                        </span>
                      </div>
                      <input
                        type="range"
                        min={-1}
                        max={1}
                        step={0.05}
                        value={manualPanX}
                        onChange={(e) => setManualPanX(Number(e.target.value))}
                        className="w-full accent-[#d4ff00]"
                      />
                    </div>
                  </div>

                  <div className="rounded-xl border border-white/10 bg-[#0b0b10] p-3.5">
                    <div className="mb-2 flex justify-between text-xs font-semibold text-zinc-300">
                      <span>Precision Timeline Trim (0.1s)</span>
                      <span className="font-mono text-[#d4ff00]">
                        {start.toFixed(1)}s → {end.toFixed(1)}s ({(end - start).toFixed(1)}s)
                      </span>
                    </div>
                    <div className="grid grid-cols-2 gap-3">
                      <div>
                        <label className="text-[11px] text-zinc-400">Start (sec)</label>
                        <div className="mt-1 flex gap-1">
                          <button
                            type="button"
                            onClick={() => setStart((s) => Math.max(0, Number((s - 0.5).toFixed(1))))}
                            className="rounded border border-white/10 px-2 text-xs text-zinc-300"
                          >
                            -0.5
                          </button>
                          <input
                            type="number"
                            step={0.1}
                            min={0}
                            max={Math.max(0, end - 2)}
                            value={start}
                            onChange={(e) => setStart(Number(e.target.value))}
                            className="w-full rounded-lg border border-white/10 bg-[#09090b] px-2 py-1.5 font-mono text-xs text-white"
                          />
                          <button
                            type="button"
                            onClick={() => setStart((s) => Math.min(end - 2, Number((s + 0.5).toFixed(1))))}
                            className="rounded border border-white/10 px-2 text-xs text-zinc-300"
                          >
                            +0.5
                          </button>
                        </div>
                      </div>
                      <div>
                        <label className="text-[11px] text-zinc-400">End (sec)</label>
                        <div className="mt-1 flex gap-1">
                          <button
                            type="button"
                            onClick={() => setEnd((v) => Math.max(start + 2, Number((v - 0.5).toFixed(1))))}
                            className="rounded border border-white/10 px-2 text-xs text-zinc-300"
                          >
                            -0.5
                          </button>
                          <input
                            type="number"
                            step={0.1}
                            min={start + 2}
                            max={maxSourceDuration || end + 60}
                            value={end}
                            onChange={(e) => setEnd(Number(e.target.value))}
                            className="w-full rounded-lg border border-white/10 bg-[#09090b] px-2 py-1.5 font-mono text-xs text-white"
                          />
                          <button
                            type="button"
                            onClick={() => setEnd((v) => Math.min(maxSourceDuration || v + 60, Number((v + 0.5).toFixed(1))))}
                            className="rounded border border-white/10 px-2 text-xs text-zinc-300"
                          >
                            +0.5
                          </button>
                        </div>
                      </div>
                    </div>
                  </div>
                </div>
              )}

              {tab === 'transcript' && (
                <div className="space-y-2.5">
                  <div className="rounded-xl border border-[#d4ff00]/20 bg-[#d4ff00]/5 p-2.5 text-[11px] text-zinc-300">
                    <strong>Text-Based Video Editing:</strong> Click any word to strike it out (or click the trash icon on a whole line). Deleted segments are physically cut from the video when you click <strong>Re-Render HD Clip</strong>!
                  </div>
                  {segments.length === 0 ? (
                    <div className="rounded-xl border border-white/10 bg-[#0b0b10] p-4 text-xs text-zinc-500">
                      No speech segments detected in this clip.
                    </div>
                  ) : (
                    segments.map((seg) => (
                      <div
                        key={seg.id}
                        className={`rounded-xl border p-2.5 transition ${
                          seg.deleted
                            ? 'border-red-500/30 bg-red-500/5 opacity-60'
                            : 'border-white/10 bg-[#0b0b10]'
                        }`}
                      >
                        <div className="mb-1.5 flex items-center justify-between">
                          <div className="flex items-center gap-2">
                            <button
                              type="button"
                              onClick={() => seekTo(seg.start)}
                              className="font-mono text-[10px] text-[#d4ff00] hover:underline"
                            >
                              {seg.start.toFixed(2)}s – {seg.end.toFixed(2)}s
                            </button>
                            <span className="rounded bg-white/10 px-1.5 py-0.5 text-[10px] font-semibold text-cyan-300">
                              {seg.speaker || 'Speaker 1'}
                            </span>
                          </div>
                          <button
                            type="button"
                            onClick={() => toggleSegmentDeleted(seg.id)}
                            className={`inline-flex items-center gap-1 rounded px-2 py-0.5 text-[10px] font-semibold ${
                              seg.deleted
                                ? 'bg-emerald-500/20 text-emerald-300'
                                : 'bg-red-500/15 text-red-300'
                            }`}
                          >
                            <Trash2 className="h-3 w-3" />
                            {seg.deleted ? 'Restore' : 'Cut Segment'}
                          </button>
                        </div>

                        {seg.words.length > 0 && !seg.deleted && (
                          <div className="mb-2 flex flex-wrap gap-1">
                            {seg.words.map((w, wIdx) => (
                              <button
                                key={`${seg.id}-${wIdx}`}
                                type="button"
                                onClick={() => toggleWordDeleted(seg.id, wIdx)}
                                className={`rounded px-1.5 py-0.5 text-[11px] transition ${
                                  w.deleted
                                    ? 'bg-red-500/25 text-red-300 line-through'
                                    : 'bg-white/5 text-zinc-200 hover:bg-white/15'
                                }`}
                              >
                                {w.word}
                              </button>
                            ))}
                          </div>
                        )}

                        <input
                          type="text"
                          value={seg.text}
                          onChange={(e) => handleEditSegmentText(seg.id, e.target.value)}
                          className="w-full rounded-lg border border-white/5 bg-[#09090b] px-2.5 py-1.5 text-xs text-zinc-200 focus:border-[#d4ff00] focus:outline-none"
                        />
                      </div>
                    ))
                  )}
                </div>
              )}

              {tab === 'broll' && (
                <div className="space-y-3">
                  <div className="flex items-center justify-between rounded-xl border border-white/10 bg-[#0b0b10] p-3.5">
                    <div>
                      <div className="text-xs font-bold text-white">AI Visual B-Roll Engine</div>
                      <p className="text-[11px] text-zinc-400">
                        Extracts visual keywords from speech & generates kinetic B-roll cutaways.
                      </p>
                    </div>
                    <button
                      type="button"
                      disabled={isBrollBusy}
                      onClick={handleGenerateBroll}
                      className="flex items-center gap-1.5 rounded-xl bg-[#d4ff00] px-3.5 py-2 text-xs font-extrabold text-black hover:bg-[#e1ff4d] disabled:opacity-50"
                    >
                      {isBrollBusy ? <Loader2 className="h-3.5 w-3.5 animate-spin" /> : <Layers className="h-3.5 w-3.5" />}
                      {isBrollBusy ? 'Generating...' : 'Auto-Add B-Roll'}
                    </button>
                  </div>

                  {brollItems.length === 0 ? (
                    <div className="rounded-xl border border-dashed border-white/15 p-6 text-center text-xs text-zinc-500">
                      No B-roll overlays yet. Click <strong>Auto-Add B-Roll</strong> above.
                    </div>
                  ) : (
                    brollItems.map((b) => (
                      <div
                        key={b.id}
                        className="flex items-center justify-between rounded-xl border border-white/10 bg-[#0b0b10] p-3"
                      >
                        <div>
                          <div className="text-xs font-bold text-cyan-300">{b.keyword}</div>
                          <div className="font-mono text-[10px] text-zinc-400">
                            {b.start.toFixed(1)}s – {b.end.toFixed(1)}s • {b.caption}
                          </div>
                        </div>
                        <div className="flex items-center gap-2">
                          <select
                            value={b.mode}
                            onChange={(e) =>
                              setBrollItems((prev) =>
                                prev.map((it) =>
                                  it.id === b.id
                                    ? { ...it, mode: e.target.value as 'pip' | 'cutaway' }
                                    : it
                                )
                              )
                            }
                            className="rounded border border-white/10 bg-[#09090b] px-2 py-1 text-[11px] text-white"
                          >
                            <option value="pip">PiP Card</option>
                            <option value="cutaway">Fullscreen Cutaway</option>
                          </select>
                          <button
                            type="button"
                            onClick={() =>
                              setBrollItems((prev) => prev.filter((it) => it.id !== b.id))
                            }
                            className="rounded p-1 text-zinc-400 hover:text-red-400"
                          >
                            <Trash2 className="h-3.5 w-3.5" />
                          </button>
                        </div>
                      </div>
                    ))
                  )}
                </div>
              )}

              {tab === 'translate' && (
                <div className="space-y-3">
                  <div className="rounded-xl border border-white/10 bg-[#0b0b10] p-3.5 space-y-3">
                    <div className="flex items-center justify-between">
                      <span className="text-xs font-bold text-white">
                        105+ Language Translation & Neural AI Dubbing
                      </span>
                      {clip.translated_language && (
                        <span className="rounded bg-cyan-500/20 px-2 py-0.5 font-mono text-[10px] uppercase text-cyan-300">
                          Active: {clip.translated_language}
                        </span>
                      )}
                    </div>

                    <input
                      type="text"
                      value={langSearch}
                      onChange={(e) => setLangSearch(e.target.value)}
                      placeholder="Search 105+ languages (Spanish, Hindi, Japanese, Arabic...)"
                      className="w-full rounded-lg border border-white/10 bg-[#09090b] px-3 py-2 text-xs text-white"
                    />

                    <select
                      value={targetLang}
                      onChange={(e) => setTargetLang(e.target.value)}
                      className="w-full rounded-lg border border-white/10 bg-[#09090b] px-3 py-2 text-xs text-white"
                    >
                      {filteredLanguages.map((l) => (
                        <option key={l.code} value={l.code}>
                          {l.name} ({l.code}) — {l.voice}
                        </option>
                      ))}
                    </select>

                    <label className="flex items-center gap-2 text-xs text-zinc-300">
                      <input
                        type="checkbox"
                        checked={generateDub}
                        onChange={(e) => setGenerateDub(e.target.checked)}
                        className="accent-[#d4ff00]"
                      />
                      <Volume2 className="h-3.5 w-3.5 text-[#d4ff00]" />
                      <span>Generate Neural AI Dubbed Voiceover & Mix Audio</span>
                    </label>

                    <button
                      type="button"
                      disabled={isTranslating}
                      onClick={handleTranslateDub}
                      className="flex w-full items-center justify-center gap-2 rounded-xl bg-[#d4ff00] py-2.5 text-xs font-extrabold text-black hover:bg-[#e1ff4d] disabled:opacity-50"
                    >
                      {isTranslating ? (
                        <Loader2 className="h-4 w-4 animate-spin" />
                      ) : (
                        <Globe2 className="h-4 w-4" />
                      )}
                      {isTranslating
                        ? 'Translating & Dubbing...'
                        : 'Translate Captions & Render Dub'}
                    </button>
                  </div>

                  {clip.translated_segments && clip.translated_segments.length > 0 && (
                    <div className="space-y-1.5 rounded-xl border border-white/10 bg-[#0b0b10] p-3">
                      <div className="flex items-center justify-between text-xs font-semibold text-zinc-300">
                        <span>Translated Subtitles ({clip.translated_language})</span>
                        <label className="flex items-center gap-1.5 text-[11px]">
                          <input
                            type="checkbox"
                            checked={useTranslated}
                            onChange={(e) => setUseTranslated(e.target.checked)}
                            className="accent-[#d4ff00]"
                          />
                          Show Translated
                        </label>
                      </div>
                      <div className="max-h-40 overflow-y-auto space-y-1 text-xs text-zinc-300">
                        {clip.translated_segments.map((s) => (
                          <div key={s.id} className="rounded bg-[#09090b] px-2 py-1">
                            {s.text}
                          </div>
                        ))}
                      </div>
                    </div>
                  )}
                </div>
              )}

              {tab === 'publish' && (
                <div className="space-y-3">
                  <div className="rounded-xl border border-[#d4ff00]/25 bg-[#d4ff00]/5 p-3">
                    <div className="flex items-center justify-between">
                      <span className="text-[11px] font-bold uppercase tracking-wider text-[#d4ff00]">
                        Viral Intelligence & Retention
                      </span>
                      {clip.story_arc && (
                        <span className="font-mono text-[10px] text-zinc-300">{clip.story_arc}</span>
                      )}
                    </div>
                    <p className="mt-1 text-xs text-zinc-200">{clip.why_viral}</p>
                    {clip.retention_note && (
                      <p className="mt-1 text-xs text-cyan-300">{clip.retention_note}</p>
                    )}
                    {clip.platform_metadata.hook_variations && clip.platform_metadata.hook_variations.length > 0 && (
                      <div className="mt-2 border-t border-white/10 pt-2">
                        <div className="mb-1 text-[10px] font-bold uppercase text-zinc-400">
                          A/B Hook Variations
                        </div>
                        <ul className="space-y-1 text-[11px] text-zinc-300">
                          {clip.platform_metadata.hook_variations.map((hv, idx) => (
                            <li
                              key={idx}
                              className="flex items-center justify-between gap-2 rounded bg-black/30 px-2 py-1"
                            >
                              <span>{hv}</span>
                              <button
                                type="button"
                                onClick={() => copyText(`hv-${idx}`, hv)}
                                className="shrink-0 rounded border border-white/10 px-1.5 py-0.5 text-[10px] text-zinc-400 hover:text-[#d4ff00]"
                              >
                                {copiedKey === `hv-${idx}` ? 'Copied' : 'Copy'}
                              </button>
                            </li>
                          ))}
                        </ul>
                      </div>
                    )}
                  </div>

                  {/* Direct Publishing & Post Scheduler */}
                  <div className="rounded-xl border border-white/10 bg-[#0b0b10] p-3.5 space-y-2.5">
                    <div className="flex items-center justify-between">
                      <span className="text-xs font-bold text-white">Direct Publishing & Schedule</span>
                      {typeof navigator !== 'undefined' && 'share' in navigator && (
                        <button
                          type="button"
                          onClick={handleNativeShare}
                          className="inline-flex items-center gap-1 rounded-lg border border-white/15 px-2.5 py-1 text-[11px] text-zinc-200 hover:border-[#d4ff00]/40"
                        >
                          <Share2 className="h-3 w-3" />
                          Share
                        </button>
                      )}
                    </div>

                    <div className="grid grid-cols-5 gap-1">
                      {(['tiktok', 'reels', 'shorts', 'linkedin', 'webhook'] as const).map((p) => (
                        <button
                          key={p}
                          type="button"
                          onClick={() => setPublishPlatform(p)}
                          className={`rounded-lg border py-1.5 text-[10px] font-bold uppercase ${
                            publishPlatform === p
                              ? 'border-[#d4ff00] bg-[#d4ff00]/10 text-[#d4ff00]'
                              : 'border-white/10 text-zinc-400'
                          }`}
                        >
                          {p}
                        </button>
                      ))}
                    </div>

                    <div className="grid grid-cols-1 gap-2 sm:grid-cols-2">
                      <div>
                        <label className="mb-1 flex items-center justify-between text-[10px] text-zinc-400">
                          <span>Platform Export Preset</span>
                          <button
                            type="button"
                            onClick={() => {
                              const p = exportPresets[exportPreset];
                              if (p) {
                                setAspectRatio(p.aspect_ratio);
                                if (clip.duration > p.max_duration) {
                                  setEnd(Number((start + p.max_duration).toFixed(1)));
                                }
                              }
                            }}
                            className="font-semibold text-[#d4ff00] hover:underline"
                          >
                            Apply Ratio/Limit
                          </button>
                        </label>
                        <select
                          value={exportPreset}
                          onChange={(e) => setExportPreset(e.target.value)}
                          className="w-full rounded-lg border border-white/10 bg-[#09090b] px-2.5 py-1.5 text-xs text-white"
                        >
                          {Object.entries(exportPresets).map(([key, p]) => (
                            <option key={key} value={key}>
                              {p.label}
                            </option>
                          ))}
                        </select>
                      </div>
                      <div>
                        <label className="mb-1 block text-[10px] text-zinc-400">
                          Schedule Date & Time
                        </label>
                        <input
                          type="datetime-local"
                          value={scheduleAt}
                          onChange={(e) => setScheduleAt(e.target.value)}
                          className="w-full rounded-lg border border-white/10 bg-[#09090b] px-2.5 py-1.5 font-mono text-xs text-white"
                        />
                      </div>
                    </div>

                    {publishPlatform === 'webhook' && (
                      <input
                        type="url"
                        value={webhookUrl}
                        onChange={(e) => setWebhookUrl(e.target.value)}
                        placeholder="https://hooks.zapier.com/... or Make/Buffer webhook URL"
                        className="w-full rounded-lg border border-white/10 bg-[#09090b] px-3 py-2 text-xs text-white"
                      />
                    )}

                    <div className="flex gap-2">
                      <button
                        type="button"
                        disabled={isPublishing}
                        onClick={handlePublish}
                        className="flex flex-1 items-center justify-center gap-1.5 rounded-xl bg-[#d4ff00] py-2 text-xs font-extrabold text-black hover:bg-[#e1ff4d]"
                      >
                        {isPublishing ? (
                          <Loader2 className="h-3.5 w-3.5 animate-spin" />
                        ) : publishPlatform === 'webhook' ? (
                          <Send className="h-3.5 w-3.5" />
                        ) : (
                          <ExternalLink className="h-3.5 w-3.5" />
                        )}
                        {publishPlatform === 'webhook'
                          ? 'Publish Now'
                          : `Open ${publishPlatform.toUpperCase()}`}
                      </button>
                      <button
                        type="button"
                        disabled={isPublishing}
                        onClick={handleSchedule}
                        className="flex items-center justify-center gap-1.5 rounded-xl border border-violet-500/40 bg-violet-500/15 px-3.5 py-2 text-xs font-bold text-violet-200 hover:bg-violet-500/25"
                      >
                        <CalendarClock className="h-3.5 w-3.5" />
                        Schedule Post
                      </button>
                    </div>

                    {publishStatus && (
                      <div className="text-[11px] text-emerald-300">{publishStatus}</div>
                    )}
                  </div>

                  {/* Performance Tracking & Feedback Learning */}
                  <div className="rounded-xl border border-white/10 bg-[#0b0b10] p-3 space-y-2">
                    <div className="flex items-center justify-between">
                      <span className="text-xs font-bold text-white">Log Performance & Engagement</span>
                      <button
                        type="button"
                        onClick={handleSaveMetrics}
                        className="rounded-lg border border-white/15 px-2.5 py-1 text-[11px] font-semibold text-[#d4ff00] hover:bg-white/5"
                      >
                        {perfSaved ? 'Saved!' : 'Save Metrics'}
                      </button>
                    </div>
                    <div className="grid grid-cols-3 gap-2">
                      <div>
                        <label className="text-[10px] text-zinc-400">Views</label>
                        <input
                          type="number"
                          min={0}
                          value={perfViews}
                          onChange={(e) => setPerfViews(Number(e.target.value))}
                          className="mt-0.5 w-full rounded border border-white/10 bg-[#09090b] px-2 py-1 font-mono text-xs text-white"
                        />
                      </div>
                      <div>
                        <label className="text-[10px] text-zinc-400">Likes</label>
                        <input
                          type="number"
                          min={0}
                          value={perfLikes}
                          onChange={(e) => setPerfLikes(Number(e.target.value))}
                          className="mt-0.5 w-full rounded border border-white/10 bg-[#09090b] px-2 py-1 font-mono text-xs text-white"
                        />
                      </div>
                      <div>
                        <label className="text-[10px] text-zinc-400">Watch %</label>
                        <input
                          type="number"
                          min={0}
                          max={100}
                          value={perfWatch}
                          onChange={(e) => setPerfWatch(Number(e.target.value))}
                          className="mt-0.5 w-full rounded border border-white/10 bg-[#09090b] px-2 py-1 font-mono text-xs text-white"
                        />
                      </div>
                    </div>
                  </div>

                  <div className="space-y-2">
                    <div className="text-[11px] font-bold uppercase tracking-wider text-[#d4ff00]">
                      Suggested Post Captions (Ready to Copy)
                    </div>
                    {[
                      {
                        key: 'tt',
                        label: 'TikTok Suggested Caption',
                        text: `${clip.platform_metadata.tiktok_caption}\n\n${clip.platform_metadata.hashtags.join(' ')}`,
                      },
                      {
                        key: 'ig',
                        label: 'Instagram Reels Suggested Caption',
                        text: `${clip.platform_metadata.reels_caption}\n\n${clip.platform_metadata.cta_line}\n\n${clip.platform_metadata.hashtags.join(' ')}`,
                      },
                      {
                        key: 'yt',
                        label: 'YouTube Shorts Title & Suggested Caption',
                        text: `${clip.platform_metadata.shorts_title}\n\n${clip.platform_metadata.youtube_description || ''}\n\n${clip.platform_metadata.hashtags.join(' ')}`,
                      },
                      {
                        key: 'li',
                        label: 'LinkedIn / X Suggested Caption',
                        text: `${clip.platform_metadata.linkedin_caption || clip.title}\n\n${clip.platform_metadata.hashtags.join(' ')}`,
                      },
                    ].map((item) => (
                      <div key={item.key} className="rounded-xl border border-white/10 bg-[#0b0b10] p-3">
                        <div className="mb-1 flex items-center justify-between">
                          <span className="text-xs font-bold text-white">{item.label}</span>
                          <button
                            type="button"
                            onClick={() => copyText(item.key, item.text)}
                            className="inline-flex items-center gap-1 rounded border border-white/10 px-2 py-0.5 text-[10px] text-zinc-300 hover:border-[#d4ff00]/40 hover:text-[#d4ff00]"
                          >
                            {copiedKey === item.key ? (
                              <Check className="h-3 w-3 text-emerald-400" />
                            ) : (
                              <Copy className="h-3 w-3" />
                            )}
                            {copiedKey === item.key ? 'Copied' : 'Copy'}
                          </button>
                        </div>
                        <pre className="whitespace-pre-wrap font-sans text-xs text-zinc-300">
                          {item.text}
                        </pre>
                      </div>
                    ))}
                  </div>
                </div>
              )}
            </div>

            {renderErr && (
              <div className="mt-3 rounded-xl border border-red-500/30 bg-red-500/10 px-3 py-2 text-xs text-red-300">
                {renderErr}
              </div>
            )}

            <div className="mt-4 flex items-center justify-between border-t border-white/10 pt-3.5">
              <span className="text-[11px] text-zinc-400">
                Re-render applies trim, text cuts, captions, brand kit & B-roll to MP4.
              </span>
              <button
                type="button"
                disabled={isRendering}
                onClick={handleRenderUpdate}
                className="flex items-center gap-2 rounded-xl bg-white px-4 py-2.5 text-xs font-extrabold text-black transition hover:bg-[#d4ff00] disabled:opacity-50"
              >
                {isRendering ? (
                  <Loader2 className="h-4 w-4 animate-spin" />
                ) : (
                  <RefreshCw className="h-4 w-4" />
                )}
                {isRendering ? 'Rendering HD...' : renderSaved ? 'HD Clip Updated!' : 'Re-Render HD Clip'}
              </button>
            </div>
          </div>
        </div>
      </div>
    </div>
  );
};
