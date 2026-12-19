import React, { useEffect, useMemo, useState } from 'react';
import { Archive, ArrowUpDown, CheckSquare, Filter, Sparkles } from 'lucide-react';
import type { ClipSegment } from '../types';
import { downloadSelectedZip, getExportZipUrl } from '../api';
import { ClipCard } from './ClipCard';

interface ClipGalleryProps {
  jobId: string;
  clips: ClipSegment[];
  onOpenStudio: (clip: ClipSegment) => void;
  onClipUpdated: (clip: ClipSegment) => void;
}

export const ClipGallery: React.FC<ClipGalleryProps> = ({
  jobId,
  clips,
  onOpenStudio,
  onClipUpdated,
}) => {
  const storageKey = `viralclip_gallery_${jobId}`;
  const [selectedCategory, setSelectedCategory] = useState<string>(() => {
    try {
      const saved = window.localStorage.getItem(storageKey);
      return saved ? JSON.parse(saved).selectedCategory || 'All' : 'All';
    } catch {
      return 'All';
    }
  });
  const [sortBy, setSortBy] = useState<'score' | 'time'>(() => {
    try {
      const saved = window.localStorage.getItem(storageKey);
      return saved ? JSON.parse(saved).sortBy || 'score' : 'score';
    } catch {
      return 'score';
    }
  });
  const [selectedIds, setSelectedIds] = useState<string[]>(() => {
    try {
      const saved = window.localStorage.getItem(storageKey);
      return saved && Array.isArray(JSON.parse(saved).selectedIds)
        ? JSON.parse(saved).selectedIds
        : [];
    } catch {
      return [];
    }
  });
  const [downloadingMsg, setDownloadingMsg] = useState<string | null>(null);

  useEffect(() => {
    try {
      const saved = window.localStorage.getItem(storageKey);
      if (saved) {
        const parsed = JSON.parse(saved);
        setSelectedCategory(parsed.selectedCategory || 'All');
        setSortBy(parsed.sortBy || 'score');
        setSelectedIds(Array.isArray(parsed.selectedIds) ? parsed.selectedIds : []);
      } else {
        setSelectedCategory('All');
        setSortBy('score');
        setSelectedIds([]);
      }
    } catch {
      // ignore
    }
  }, [storageKey]);

  useEffect(() => {
    try {
      window.localStorage.setItem(
        storageKey,
        JSON.stringify({ selectedCategory, sortBy, selectedIds }),
      );
    } catch {
      // ignore
    }
  }, [storageKey, selectedCategory, sortBy, selectedIds]);

  const categories = useMemo(() => {
    const set = new Set(clips.map((c) => c.category));
    return ['All', ...Array.from(set)];
  }, [clips]);

  const filteredClips = useMemo(() => {
    const base =
      selectedCategory === 'All'
        ? clips
        : clips.filter((c) => c.category === selectedCategory);
    return [...base].sort((a, b) =>
      sortBy === 'score' ? b.scores.overall - a.scores.overall : a.start - b.start
    );
  }, [clips, selectedCategory, sortBy]);

  if (clips.length === 0) return null;

  const readyCount = clips.filter((c) => Boolean(c.video_url)).length;
  const toggleSelect = (id: string) => {
    setSelectedIds((prev) => (prev.includes(id) ? prev.filter((x) => x !== id) : [...prev, id]));
  };

  return (
    <section className="space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div className="flex items-center gap-2.5">
          <Sparkles className="h-5 w-5 text-[#d4ff00]" />
          <h2 className="text-xl font-extrabold tracking-tight text-white">
            Generated Viral Clips ({clips.length})
          </h2>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          <div className="flex flex-wrap items-center gap-1 rounded-xl border border-white/10 bg-[#111116] p-1">
            <Filter className="ml-2 h-3.5 w-3.5 text-zinc-500" />
            {categories.map((cat) => (
              <button
                key={cat}
                type="button"
                onClick={() => setSelectedCategory(cat)}
                className={`rounded-lg px-2.5 py-1 text-xs font-semibold transition ${
                  selectedCategory === cat
                    ? 'bg-[#d4ff00] text-black'
                    : 'text-zinc-400 hover:text-white'
                }`}
              >
                {cat}
              </button>
            ))}
          </div>

          <button
            type="button"
            onClick={() => setSortBy((s) => (s === 'score' ? 'time' : 'score'))}
            className="flex items-center gap-1.5 rounded-xl border border-white/10 bg-[#111116] px-3 py-1.5 text-xs font-semibold text-zinc-300 hover:border-white/25"
          >
            <ArrowUpDown className="h-3.5 w-3.5 text-[#d4ff00]" />
            Sort: {sortBy === 'score' ? 'Viral Score' : 'Timeline'}
          </button>

          {selectedIds.length > 0 && (
            <button
              type="button"
              onClick={async () => {
                setDownloadingMsg(
                  selectedIds.length === 1
                    ? 'Starting MP4 download in Chrome...'
                    : `Preparing ${selectedIds.length} clips ZIP...`,
                );
                try {
                  await downloadSelectedZip(jobId, selectedIds);
                } finally {
                  window.setTimeout(() => setDownloadingMsg(null), 2500);
                }
              }}
              className="flex items-center gap-1.5 rounded-xl bg-[#d4ff00] px-3 py-1.5 text-xs font-extrabold text-black hover:bg-[#e1ff4d]"
            >
              <CheckSquare className="h-3.5 w-3.5" />
              {downloadingMsg || `Download Selected (${selectedIds.length})`}
            </button>
          )}

          {readyCount > 0 && (
            <a
              href={getExportZipUrl(jobId)}
              download
              className="flex items-center gap-1.5 rounded-xl border border-[#d4ff00]/35 bg-[#d4ff00]/10 px-3 py-1.5 text-xs font-bold text-[#d4ff00] transition hover:bg-[#d4ff00] hover:text-black"
            >
              <Archive className="h-3.5 w-3.5" />
              Export All (.ZIP)
            </a>
          )}
        </div>
      </div>

      <div className="grid grid-cols-1 gap-5 md:grid-cols-2 xl:grid-cols-3">
        {filteredClips.map((clip) => (
          <ClipCard
            key={clip.id}
            jobId={jobId}
            clip={clip}
            selected={selectedIds.includes(clip.id)}
            onToggleSelect={toggleSelect}
            onOpenStudio={onOpenStudio}
            onClipUpdated={onClipUpdated}
          />
        ))}
      </div>
    </section>
  );
};
