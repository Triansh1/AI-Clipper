import React from 'react';
import { BarChart3, CalendarClock, History, RotateCcw, Scissors, Settings2, Sparkles } from 'lucide-react';
import type { JobResponse, SettingsPublic } from '../types';

interface HeaderProps {
  settings: SettingsPublic | null;
  recentJobs: JobResponse[];
  activeJobId: string | null;
  scheduledCount: number;
  onGoHome: () => void;
  onResetPlatform: () => void;
  onSelectJob: (job: JobResponse) => void;
  onOpenSettings: () => void;
  onOpenAnalytics: () => void;
  onOpenScheduler: () => void;
}

export const Header: React.FC<HeaderProps> = ({
  settings,
  recentJobs,
  activeJobId,
  scheduledCount,
  onGoHome,
  onResetPlatform,
  onSelectJob,
  onOpenSettings,
  onOpenAnalytics,
  onOpenScheduler,
}) => {
  const activeEngineLabel = settings?.has_gemini_key
    ? `Gemini (${settings.gemini_model})`
    : settings?.has_openai_key
    ? `OpenAI (${settings.openai_model})`
    : 'Local Multimodal AI';

  return (
    <header className="sticky top-0 z-30 border-b border-white/10 bg-[#09090b]/85 backdrop-blur-xl">
      <div className="mx-auto flex max-w-7xl items-center justify-between px-4 py-3.5 sm:px-6">
        <button
          type="button"
          onClick={onGoHome}
          title="Back to Home — Paste YouTube Link"
          className="flex items-center gap-3 text-left transition hover:opacity-90"
        >
          <div className="flex h-10 w-10 items-center justify-center rounded-xl bg-[#d4ff00] text-black shadow-[0_0_24px_rgba(212,255,0,0.35)]">
            <Scissors className="h-5 w-5 stroke-[2.5]" />
          </div>
          <div>
            <div className="flex items-center gap-2">
              <span className="text-lg font-extrabold tracking-tight text-white">
                ViralClip <span className="text-[#d4ff00]">Studio</span>
              </span>
              <span className="rounded-full border border-white/10 bg-white/5 px-2 py-0.5 font-mono text-[10px] font-semibold uppercase tracking-wider text-zinc-400">
                Viral Intelligence
              </span>
            </div>
            <p className="text-xs text-zinc-400">
              Long-form YouTube → Ranked Shorts, Reels & TikToks
            </p>
          </div>
        </button>

        <div className="flex items-center gap-2">
          <button
            type="button"
            onClick={onResetPlatform}
            title="Clear current workspace & start fresh"
            className="inline-flex items-center gap-1.5 rounded-lg border border-[#d4ff00]/35 bg-[#d4ff00]/10 px-2.5 py-1.5 text-xs font-bold text-[#d4ff00] transition hover:bg-[#d4ff00] hover:text-black"
          >
            <RotateCcw className="h-3.5 w-3.5" />
            Reset
          </button>
          {recentJobs.length > 0 && (
            <div className="hidden items-center gap-1.5 rounded-lg border border-white/10 bg-[#111116] px-2.5 py-1.5 lg:flex">
              <History className="h-3.5 w-3.5 text-zinc-400" />
              <select
                aria-label="Recent projects"
                value={activeJobId ?? ''}
                onChange={(e) => {
                  if (!e.target.value) {
                    onResetPlatform();
                    return;
                  }
                  const found = recentJobs.find((j) => j.job_id === e.target.value);
                  if (found) onSelectJob(found);
                }}
                className="max-w-[180px] bg-transparent text-xs font-medium text-zinc-200 focus:outline-none"
              >
                <option value="" className="bg-zinc-900">
                  Reset (New Video)
                </option>
                {recentJobs.map((j) => (
                  <option key={j.job_id} value={j.job_id} className="bg-zinc-900">
                    {j.video?.title ? j.video.title.slice(0, 32) : j.job_id} ({j.clips.length})
                  </option>
                ))}
              </select>
            </div>
          )}

          <button
            type="button"
            onClick={onOpenAnalytics}
            className="flex items-center gap-1.5 rounded-lg border border-white/10 bg-[#14141b] px-2.5 py-1.5 text-xs font-medium text-zinc-200 transition hover:border-cyan-400/40 hover:bg-[#1a1a23]"
          >
            <BarChart3 className="h-3.5 w-3.5 text-cyan-400" />
            <span className="hidden sm:inline">Analytics</span>
          </button>

          <button
            type="button"
            onClick={onOpenScheduler}
            className="flex items-center gap-1.5 rounded-lg border border-white/10 bg-[#14141b] px-2.5 py-1.5 text-xs font-medium text-zinc-200 transition hover:border-violet-400/40 hover:bg-[#1a1a23]"
          >
            <CalendarClock className="h-3.5 w-3.5 text-violet-400" />
            <span className="hidden sm:inline">Schedule</span>
            {scheduledCount > 0 && (
              <span className="rounded-full bg-violet-500/20 px-1.5 font-mono text-[10px] font-bold text-violet-300">
                {scheduledCount}
              </span>
            )}
          </button>

          <button
            type="button"
            onClick={onOpenSettings}
            className="flex items-center gap-2 rounded-lg border border-white/10 bg-[#14141b] px-3 py-1.5 text-xs font-medium text-zinc-200 transition hover:border-[#d4ff00]/40 hover:bg-[#1a1a23]"
          >
            <Sparkles className="h-3.5 w-3.5 text-[#d4ff00]" />
            <span className="hidden md:inline">{activeEngineLabel}</span>
            <Settings2 className="h-3.5 w-3.5 text-zinc-400" />
          </button>
        </div>
      </div>
    </header>
  );
};
