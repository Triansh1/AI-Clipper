import React, { useState } from 'react';
import {
  Check,
  Clock,
  Copy,
  Download,
  Flame,
  Globe2,
  Layers,
  Loader2,
  Play,
  Sliders,
  Sparkles,
  ThumbsDown,
  ThumbsUp,
  Users,
} from 'lucide-react';
import type { ClipSegment } from '../types';
import { getClipDownloadUrl, submitClipFeedback } from '../api';

interface ClipCardProps {
  jobId: string;
  clip: ClipSegment;
  selected: boolean;
  onToggleSelect: (clipId: string) => void;
  onOpenStudio: (clip: ClipSegment) => void;
  onClipUpdated: (clip: ClipSegment) => void;
}

function fmtTime(sec: number): string {
  const m = Math.floor(sec / 60);
  const s = Math.floor(sec % 60);
  return `${m}:${String(s).padStart(2, '0')}`;
}

export const ClipCard: React.FC<ClipCardProps> = ({
  jobId,
  clip,
  selected,
  onToggleSelect,
  onOpenStudio,
  onClipUpdated,
}) => {
  const [platform, setPlatform] = useState<'tiktok' | 'reels' | 'shorts'>('tiktok');
  const [copied, setCopied] = useState(false);
  const [playingInline, setPlayingInline] = useState(false);

  const scoreColor =
    clip.scores.overall >= 85
      ? 'text-[#d4ff00] border-[#d4ff00]/40 bg-[#d4ff00]/10'
      : clip.scores.overall >= 70
      ? 'text-emerald-300 border-emerald-500/30 bg-emerald-500/10'
      : 'text-amber-300 border-amber-500/30 bg-amber-500/10';

  const activeSocialText =
    platform === 'tiktok'
      ? `${clip.platform_metadata.tiktok_caption}\n\n${clip.platform_metadata.hashtags.join(' ')}`
      : platform === 'reels'
      ? `${clip.platform_metadata.reels_caption}\n\n${clip.platform_metadata.cta_line}\n\n${clip.platform_metadata.hashtags.join(' ')}`
      : `${clip.platform_metadata.shorts_title}\n\n${
          clip.platform_metadata.youtube_description || clip.platform_metadata.tiktok_caption
        }\n\n${clip.platform_metadata.hashtags.join(' ')}`;

  const handleCopy = async () => {
    await navigator.clipboard.writeText(activeSocialText);
    setCopied(true);
    setTimeout(() => setCopied(false), 1800);
  };

  const handleVote = async (rating: number) => {
    const nextRating = clip.performance?.feedback_rating === rating ? 0 : rating;
    const updated = await submitClipFeedback(jobId, clip.id, { feedback_rating: nextRating });
    onClipUpdated(updated);
  };

  const aspectBoxClass =
    clip.aspect_ratio === '9:16'
      ? 'aspect-[9/16] max-h-[340px]'
      : clip.aspect_ratio === '1:1'
      ? 'aspect-square max-h-[300px]'
      : 'aspect-video';

  return (
    <article
      className={`flex flex-col overflow-hidden rounded-2xl border bg-[#121218] transition ${
        selected ? 'border-[#d4ff00]/60 ring-1 ring-[#d4ff00]/30' : 'border-white/10 hover:border-white/20'
      }`}
    >
      {/* Top Bar */}
      <div className="flex items-center justify-between border-b border-white/5 px-4 py-3">
        <div className="flex flex-wrap items-center gap-1.5">
          <input
            type="checkbox"
            checked={selected}
            onChange={() => onToggleSelect(clip.id)}
            title="Select clip for batch ZIP export"
            className="h-3.5 w-3.5 cursor-pointer rounded accent-[#d4ff00]"
          />
          <span className="rounded-md bg-white/10 px-2 py-0.5 font-mono text-xs font-bold text-white">
            #{clip.rank}
          </span>
          <span className="rounded-full border border-violet-500/30 bg-violet-500/10 px-2 py-0.5 text-[11px] font-semibold text-violet-300">
            {clip.category}
          </span>
          {clip.emotion && (
            <span className="rounded-md border border-white/10 bg-white/5 px-1.5 py-0.5 text-[10px] text-amber-300">
              {clip.emotion}
            </span>
          )}
          {clip.speakers && clip.speakers.length > 0 && (
            <span className="inline-flex items-center gap-1 rounded-md border border-emerald-500/20 bg-emerald-500/10 px-1.5 py-0.5 text-[10px] text-emerald-300">
              <Users className="h-2.5 w-2.5" />
              {clip.speakers.length}
            </span>
          )}
          {clip.translated_language && (
            <span className="inline-flex items-center gap-1 rounded-md border border-cyan-500/25 bg-cyan-500/10 px-1.5 py-0.5 font-mono text-[10px] uppercase text-cyan-300">
              <Globe2 className="h-2.5 w-2.5" />
              {clip.translated_language}
            </span>
          )}
          {clip.broll_items && clip.broll_items.length > 0 && (
            <span className="inline-flex items-center gap-1 rounded-md border border-amber-500/25 bg-amber-500/10 px-1.5 py-0.5 text-[10px] text-amber-300">
              <Layers className="h-2.5 w-2.5" />
              B-Roll
            </span>
          )}
        </div>

        <div
          className={`flex items-center gap-1 rounded-full border px-2.5 py-1 font-mono text-xs font-extrabold ${scoreColor}`}
          title="Overall Viral Potential Score"
        >
          <Flame className="h-3.5 w-3.5" />
          <span>{clip.scores.overall}</span>
        </div>
      </div>

      {/* Video / Thumbnail Stage */}
      <div className="flex justify-center bg-[#09090b] px-4 py-3">
        <div className={`relative w-full overflow-hidden rounded-xl border border-white/10 bg-black ${aspectBoxClass} mx-auto`}>
          {clip.video_url && playingInline ? (
            <video
              src={clip.video_url}
              controls
              autoPlay
              playsInline
              className="h-full w-full object-contain"
            />
          ) : clip.video_url ? (
            <div className="group relative h-full w-full cursor-pointer" onClick={() => setPlayingInline(true)}>
              {clip.thumbnail_url ? (
                <img
                  src={clip.thumbnail_url}
                  alt={clip.title}
                  className="h-full w-full object-cover transition duration-300 group-hover:scale-[1.02]"
                />
              ) : (
                <video src={clip.video_url} className="h-full w-full object-cover" muted />
              )}
              <div className="absolute inset-0 flex items-center justify-center bg-black/35 transition group-hover:bg-black/20">
                <div className="flex h-12 w-12 items-center justify-center rounded-full bg-[#d4ff00] text-black shadow-lg transition group-hover:scale-110">
                  <Play className="ml-0.5 h-5 w-5 fill-current" />
                </div>
              </div>
              <div className="absolute bottom-2 left-2 flex items-center gap-1.5 rounded-md bg-black/75 px-2 py-0.5 font-mono text-[11px] text-zinc-200 backdrop-blur">
                <Clock className="h-3 w-3 text-[#d4ff00]" />
                {fmtTime(clip.start)} – {fmtTime(clip.end)} ({Math.round(clip.duration)}s)
              </div>
            </div>
          ) : (
            <div className="flex h-48 flex-col items-center justify-center gap-2 text-xs text-zinc-400">
              <Loader2 className="h-5 w-5 animate-spin text-[#d4ff00]" />
              <span>Rendering HD clip...</span>
            </div>
          )}
        </div>
      </div>

      {/* Content & 6-Metric Viral Intelligence */}
      <div className="flex flex-1 flex-col gap-3 p-4">
        <div>
          <div className="mb-1 flex items-center justify-between gap-2">
            {clip.topic && (
              <span className="truncate font-mono text-[10px] font-semibold uppercase tracking-wider text-cyan-400">
                {clip.topic}
              </span>
            )}
            <div className="flex items-center gap-1">
              <button
                type="button"
                onClick={() => handleVote(1)}
                title="Mark strong clip (trains AI ranking)"
                className={`rounded p-1 transition ${
                  clip.performance?.feedback_rating === 1
                    ? 'bg-emerald-500/20 text-emerald-300'
                    : 'text-zinc-500 hover:text-emerald-300'
                }`}
              >
                <ThumbsUp className="h-3.5 w-3.5" />
              </button>
              <button
                type="button"
                onClick={() => handleVote(-1)}
                title="Mark weak clip (trains AI ranking)"
                className={`rounded p-1 transition ${
                  clip.performance?.feedback_rating === -1
                    ? 'bg-red-500/20 text-red-300'
                    : 'text-zinc-500 hover:text-red-300'
                }`}
              >
                <ThumbsDown className="h-3.5 w-3.5" />
              </button>
            </div>
          </div>
          <h3 className="line-clamp-2 text-sm font-bold leading-snug text-white">{clip.title}</h3>
          <div className="mt-2 rounded-xl border border-[#d4ff00]/20 bg-[#d4ff00]/[0.05] p-2.5">
            <div className="mb-1 flex items-center gap-1 text-[10px] font-bold uppercase tracking-wider text-[#d4ff00]">
              <Sparkles className="h-3 w-3" />
              1–3s Hook Analysis
            </div>
            <p className="text-xs italic text-zinc-200">“{clip.hook_quote}”</p>
            <p className="mt-1 text-[11px] leading-relaxed text-zinc-400">{clip.hook_analysis}</p>
          </div>
        </div>

        {/* 6-Metric Viral Intelligence Grid */}
        <div className="grid grid-cols-3 gap-1.5">
          {[
            { label: 'Hook', val: clip.scores.hook_strength },
            { label: 'Engage', val: clip.scores.engagement },
            { label: 'Curiosity', val: clip.scores.curiosity_score ?? 72 },
            { label: 'Emotion', val: clip.scores.emotional_impact ?? 70 },
            { label: 'Retention', val: clip.scores.retention_prediction ?? 74 },
            { label: 'Share', val: clip.scores.shareability },
          ].map((m) => (
            <div key={m.label} className="rounded-lg bg-white/[0.03] px-2 py-1.5">
              <div className="flex items-center justify-between text-[10px]">
                <span className="text-zinc-400">{m.label}</span>
                <span className="font-mono font-bold text-zinc-200">{m.val}</span>
              </div>
              <div className="mt-1 h-1 w-full overflow-hidden rounded-full bg-zinc-800">
                <div
                  className="h-full rounded-full bg-gradient-to-r from-cyan-400 to-[#d4ff00]"
                  style={{ width: `${m.val}%` }}
                />
              </div>
            </div>
          ))}
        </div>

        {/* Suggested Captions & Hashtags */}
        <div className="rounded-xl border border-white/10 bg-[#0b0b10] p-2.5">
          <div className="mb-1.5 flex items-center justify-between gap-2">
            <span className="inline-flex items-center gap-1 text-[10px] font-bold uppercase tracking-wider text-[#d4ff00]">
              <Sparkles className="h-3 w-3" />
              Suggested Caption
            </span>
            <button
              type="button"
              onClick={handleCopy}
              className="inline-flex items-center gap-1 rounded-md border border-white/10 px-2 py-0.5 text-[10px] font-semibold text-zinc-300 transition hover:border-[#d4ff00]/40 hover:text-[#d4ff00]"
            >
              {copied ? <Check className="h-3 w-3 text-emerald-400" /> : <Copy className="h-3 w-3" />}
              {copied ? 'Copied' : 'Copy Caption'}
            </button>
          </div>
          <div className="mb-2 flex gap-1">
            {(['tiktok', 'reels', 'shorts'] as const).map((p) => (
              <button
                key={p}
                type="button"
                onClick={() => setPlatform(p)}
                className={`rounded-md px-2 py-0.5 text-[10px] font-bold uppercase tracking-wide transition ${
                  platform === p ? 'bg-white/15 text-white' : 'text-zinc-500 hover:text-zinc-300'
                }`}
              >
                {p}
              </button>
            ))}
          </div>
          <p className="whitespace-pre-line line-clamp-3 text-[11px] font-medium leading-relaxed text-zinc-200">
            {platform === 'tiktok'
              ? clip.platform_metadata.tiktok_caption
              : platform === 'reels'
              ? `${clip.platform_metadata.reels_caption}${
                  clip.platform_metadata.cta_line ? `\n${clip.platform_metadata.cta_line}` : ''
                }`
              : clip.platform_metadata.youtube_description || clip.platform_metadata.shorts_title}
          </p>
          {clip.platform_metadata.hook_variations && clip.platform_metadata.hook_variations.length > 0 && (
            <div className="mt-1.5 rounded-lg border border-white/5 bg-white/[0.02] px-2 py-1 text-[10px] text-zinc-400">
              <span className="font-semibold text-zinc-300">Alt hook: </span>
              {clip.platform_metadata.hook_variations[0]}
            </div>
          )}
          <div className="mt-1.5 flex flex-wrap gap-1">
            {clip.platform_metadata.hashtags.slice(0, 5).map((tag) => (
              <span key={tag} className="font-mono text-[10px] text-cyan-400">
                {tag}
              </span>
            ))}
          </div>
        </div>

        {/* Actions */}
        <div className="mt-auto flex gap-2 pt-1">
          <button
            type="button"
            disabled={!clip.video_url}
            onClick={() => onOpenStudio(clip)}
            className="flex flex-1 items-center justify-center gap-1.5 rounded-xl border border-white/15 bg-white/5 px-3 py-2.5 text-xs font-bold text-white transition hover:border-[#d4ff00]/50 hover:bg-white/10 disabled:opacity-40"
          >
            <Sliders className="h-3.5 w-3.5 text-[#d4ff00]" />
            Studio Editor
          </button>
          <a
            href={clip.video_url ? getClipDownloadUrl(jobId, clip.id) : undefined}
            download
            className={`flex items-center justify-center gap-1.5 rounded-xl px-4 py-2.5 text-xs font-extrabold transition ${
              clip.video_url
                ? 'bg-[#d4ff00] text-black hover:bg-[#e1ff4d]'
                : 'pointer-events-none bg-zinc-800 text-zinc-500'
            }`}
          >
            <Download className="h-3.5 w-3.5" />
            HD MP4
          </a>
        </div>
      </div>
    </article>
  );
};
