import React from 'react';
import {
  Activity,
  AlertCircle,
  BrainCircuit,
  Captions,
  CheckCircle2,
  Cpu,
  Loader2,
  RotateCcw,
  Smile,
  Trash2,
  Users,
} from 'lucide-react';
import type { JobResponse, JobStage } from '../types';

interface PipelineProgressProps {
  job: JobResponse;
  onResumeJob?: (jobId: string) => void;
  onDeleteJob?: (jobId: string) => void;
}

const STAGES: Array<{ id: JobStage; label: string }> = [
  { id: 'metadata', label: 'Metadata' },
  { id: 'downloading', label: 'HD Ingest' },
  { id: 'transcribing', label: 'Whisper + Emotion' },
  { id: 'analyzing_signals', label: 'Audio/Vision' },
  { id: 'ai_hook_scoring', label: 'Viral Intelligence' },
  { id: 'rendering_clips', label: 'Reframe & Render' },
];

const STAGE_ORDER: Record<JobStage, number> = {
  queued: 0,
  metadata: 1,
  downloading: 2,
  transcribing: 3,
  analyzing_signals: 4,
  ai_hook_scoring: 5,
  rendering_clips: 6,
  completed: 7,
  failed: -1,
};

function formatDuration(sec: number): string {
  const m = Math.floor(sec / 60);
  const s = Math.floor(sec % 60);
  return `${m}:${String(s).padStart(2, '0')}`;
}

export const PipelineProgress: React.FC<PipelineProgressProps> = ({
  job,
  onResumeJob,
  onDeleteJob,
}) => {
  const currentOrd = STAGE_ORDER[job.stage];
  const isDone = job.stage === 'completed';
  const isFailed = job.stage === 'failed';
  const isStalledOrFailed =
    isFailed || (job.stage === 'analyzing_signals' && job.progress === 62);

  const curve = job.audio_energy_curve;
  const bars: number[] = [];
  if (curve.length > 0) {
    const targetBars = 72;
    const step = Math.max(1, Math.floor(curve.length / targetBars));
    for (let i = 0; i < curve.length && bars.length < targetBars; i += step) {
      bars.push(curve[i]);
    }
  }

  return (
    <section className="rounded-2xl border border-white/10 bg-[#111116] p-5 shadow-xl">
      <div className="flex flex-col gap-5 lg:flex-row lg:items-center lg:justify-between">
        <div className="flex items-center gap-4">
          {job.video?.thumbnail ? (
            <img
              src={job.video.thumbnail}
              alt={job.video.title}
              className="h-16 w-28 rounded-xl border border-white/10 object-cover"
            />
          ) : (
            <div className="flex h-16 w-28 items-center justify-center rounded-xl border border-white/10 bg-zinc-900">
              <Loader2 className="h-5 w-5 animate-spin text-[#d4ff00]" />
            </div>
          )}
          <div className="min-w-0">
            <div className="flex flex-wrap items-center gap-2">
              <h2 className="truncate text-base font-bold text-white">
                {job.video?.title || 'Initializing video pipeline...'}
              </h2>
              {job.video?.duration ? (
                <span className="rounded-md bg-white/5 px-2 py-0.5 font-mono text-[11px] text-zinc-300">
                  {formatDuration(job.video.duration)}
                </span>
              ) : null}
              {job.content_template && (
                <span className="rounded-md border border-violet-500/30 bg-violet-500/10 px-2 py-0.5 text-[10px] font-semibold uppercase text-violet-300">
                  {job.content_template}
                </span>
              )}
            </div>
            <div className="mt-1 flex flex-wrap items-center gap-3 text-xs text-zinc-400">
              <span>{job.video?.channel || 'Fetching creator info...'}</span>
              {job.transcript_source && (
                <span className="inline-flex items-center gap-1 text-zinc-300">
                  <Captions className="h-3.5 w-3.5 text-cyan-400" />
                  {job.transcript_source}
                </span>
              )}
              {job.speakers_detected && job.speakers_detected.length > 0 && (
                <span className="inline-flex items-center gap-1 text-zinc-300">
                  <Users className="h-3.5 w-3.5 text-emerald-400" />
                  {job.speakers_detected.length} speaker(s)
                </span>
              )}
              {job.emotions_detected && job.emotions_detected.length > 0 && (
                <span className="inline-flex items-center gap-1 text-zinc-300">
                  <Smile className="h-3.5 w-3.5 text-amber-400" />
                  {job.emotions_detected.slice(0, 3).join(', ')}
                </span>
              )}
              {job.ai_provider_used && (
                <span className="inline-flex items-center gap-1 text-zinc-300">
                  <Cpu className="h-3.5 w-3.5 text-[#d4ff00]" />
                  {job.ai_provider_used}
                </span>
              )}
              {typeof job.duplicates_removed === 'number' && job.duplicates_removed > 0 && (
                <span className="rounded bg-white/5 px-1.5 py-0.5 font-mono text-[10px] text-zinc-300">
                  {job.duplicates_removed} duplicate(s) filtered
                </span>
              )}
            </div>
          </div>
        </div>

        <div className="flex flex-wrap items-center gap-2.5">
          {isFailed ? (
            <div className="flex items-center gap-2 rounded-xl border border-red-500/30 bg-red-500/10 px-3.5 py-2 text-xs font-semibold text-red-300">
              <AlertCircle className="h-4 w-4" />
              <span>{job.error || 'Processing failed'}</span>
            </div>
          ) : isDone ? (
            <div className="flex items-center gap-2 rounded-xl border border-emerald-500/30 bg-emerald-500/10 px-3.5 py-2 text-xs font-semibold text-emerald-300">
              <CheckCircle2 className="h-4 w-4" />
              <span>{job.status_message}</span>
            </div>
          ) : (
            <div className="flex items-center gap-2.5 rounded-xl border border-[#d4ff00]/30 bg-[#d4ff00]/10 px-3.5 py-2 text-xs font-semibold text-[#d4ff00]">
              <Loader2 className="h-4 w-4 animate-spin" />
              <span>{job.status_message}</span>
              <span className="font-mono font-bold">{job.progress}%</span>
            </div>
          )}

          {isStalledOrFailed && onResumeJob && (
            <button
              type="button"
              onClick={() => onResumeJob(job.job_id)}
              className="flex items-center gap-1.5 rounded-xl bg-[#d4ff00] px-3.5 py-2 text-xs font-extrabold text-black hover:bg-[#e1ff4d]"
            >
              <RotateCcw className="h-3.5 w-3.5" />
              Resume Fast
            </button>
          )}
          {onDeleteJob && (isDone || isFailed) && (
            <button
              type="button"
              onClick={() => onDeleteJob(job.job_id)}
              title="Remove project"
              className="rounded-xl border border-white/10 bg-white/5 p-2 text-zinc-400 transition hover:border-red-500/40 hover:text-red-300"
            >
              <Trash2 className="h-4 w-4" />
            </button>
          )}
        </div>
      </div>

      <div className="mt-5">
        <div className="h-1.5 w-full overflow-hidden rounded-full bg-zinc-800">
          <div
            className={`h-full transition-all duration-500 ${
              isFailed ? 'bg-red-500' : isDone ? 'bg-emerald-400' : 'bg-[#d4ff00]'
            }`}
            style={{ width: `${Math.max(4, job.progress)}%` }}
          />
        </div>

        <div className="mt-3 grid grid-cols-3 gap-2 sm:grid-cols-6">
          {STAGES.map((st, idx) => {
            const ord = idx + 1;
            const completed = isDone || (currentOrd > ord && !isFailed);
            const active = currentOrd === ord && !isFailed && !isDone;
            return (
              <div
                key={st.id}
                className={`flex items-center gap-1.5 rounded-lg border px-2.5 py-1.5 text-[11px] font-medium transition ${
                  completed
                    ? 'border-emerald-500/25 bg-emerald-500/10 text-emerald-300'
                    : active
                    ? 'border-[#d4ff00]/40 bg-[#d4ff00]/10 text-[#d4ff00]'
                    : 'border-white/5 bg-white/[0.02] text-zinc-500'
                }`}
              >
                <span
                  className={`h-1.5 w-1.5 rounded-full ${
                    completed
                      ? 'bg-emerald-400'
                      : active
                      ? 'animate-pulse bg-[#d4ff00]'
                      : 'bg-zinc-600'
                  }`}
                />
                <span className="truncate">{st.label}</span>
              </div>
            );
          })}
        </div>
      </div>

      {/* Smart Video Context Understanding Brief */}
      {job.video_context && (
        <div className="mt-4 rounded-xl border border-violet-500/20 bg-violet-500/[0.04] p-3.5">
          <div className="mb-1.5 flex flex-wrap items-center justify-between gap-2">
            <span className="inline-flex items-center gap-1.5 text-[11px] font-bold uppercase tracking-wider text-violet-300">
              <BrainCircuit className="h-3.5 w-3.5" />
              Smart Video Context Analysis
            </span>
            <span className="rounded bg-white/5 px-2 py-0.5 text-[10px] text-zinc-300">
              Tone: {job.video_context.tone} • Audience: {job.video_context.audience_persona}
            </span>
          </div>
          <p className="text-xs text-zinc-300">{job.video_context.summary}</p>
          {job.video_context.main_topics.length > 0 && (
            <div className="mt-2 flex flex-wrap gap-1.5">
              {job.video_context.main_topics.map((topic) => (
                <span
                  key={topic}
                  className="rounded-md border border-white/10 bg-white/5 px-2 py-0.5 text-[10px] font-semibold text-cyan-300"
                >
                  #{topic}
                </span>
              ))}
            </div>
          )}
        </div>
      )}

      {bars.length > 0 && (
        <div className="mt-4 rounded-xl border border-white/5 bg-[#09090b] p-3">
          <div className="mb-1.5 flex items-center justify-between text-[11px] text-zinc-400">
            <span className="inline-flex items-center gap-1.5 font-medium">
              <Activity className="h-3.5 w-3.5 text-[#d4ff00]" />
              Audio Excitement & Vocal Energy Profile
            </span>
            <span className="font-mono text-[10px] text-zinc-500">
              Peaks feed Hook & Retention AI scoring
            </span>
          </div>
          <div className="flex h-8 items-end gap-[2px]">
            {bars.map((val, i) => (
              <div
                key={i}
                className="flex-1 rounded-t-sm transition-all"
                style={{
                  height: `${Math.max(12, Math.round(val * 100))}%`,
                  backgroundColor: val >= 0.72 ? '#d4ff00' : val >= 0.45 ? '#71717a' : '#27272a',
                }}
              />
            ))}
          </div>
        </div>
      )}

      {job.video?.license_note && (
        <p className="mt-3 text-[11px] text-zinc-500">{job.video.license_note}</p>
      )}
    </section>
  );
};
