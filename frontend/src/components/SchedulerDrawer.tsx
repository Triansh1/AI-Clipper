import React from 'react';
import { CalendarClock, CheckCircle2, Clock, Trash2, X } from 'lucide-react';
import type { ScheduledPost } from '../types';
import { deleteScheduledPost } from '../api';

interface SchedulerDrawerProps {
  open: boolean;
  posts: ScheduledPost[];
  onClose: () => void;
  onUpdated: (posts: ScheduledPost[]) => void;
}

export const SchedulerDrawer: React.FC<SchedulerDrawerProps> = ({
  open,
  posts,
  onClose,
  onUpdated,
}) => {
  if (!open) return null;

  const handleDelete = async (id: string) => {
    const remaining = await deleteScheduledPost(id);
    onUpdated(remaining);
  };

  return (
    <div className="fixed inset-0 z-50 flex justify-end bg-black/75 backdrop-blur-sm">
      <div className="flex h-full w-full max-w-md flex-col border-l border-white/10 bg-[#111116] p-6 shadow-2xl">
        <div className="flex items-center justify-between border-b border-white/10 pb-4">
          <div className="flex items-center gap-2">
            <CalendarClock className="h-5 w-5 text-violet-400" />
            <h2 className="text-base font-bold text-white">Scheduled Publishing Queue</h2>
          </div>
          <button
            type="button"
            onClick={onClose}
            className="rounded-lg p-1.5 text-zinc-400 hover:bg-white/10 hover:text-white"
          >
            <X className="h-5 w-5" />
          </button>
        </div>

        <div className="mt-5 flex-1 space-y-3 overflow-y-auto pr-1">
          {posts.length === 0 ? (
            <div className="rounded-xl border border-dashed border-white/15 p-8 text-center text-xs text-zinc-500">
              No scheduled posts yet. Open any clip in <strong>Studio Editor → Publish</strong> to schedule posts for TikTok, Instagram Reels, YouTube Shorts, or Webhooks.
            </div>
          ) : (
            posts.map((p) => (
              <div
                key={p.id}
                className="rounded-xl border border-white/10 bg-[#0b0b10] p-3.5 space-y-2"
              >
                <div className="flex items-start justify-between gap-2">
                  <div className="min-w-0">
                    <div className="flex items-center gap-1.5">
                      <span className="rounded bg-white/10 px-1.5 py-0.5 font-mono text-[10px] font-bold uppercase text-white">
                        {p.platform}
                      </span>
                      <span
                        className={`inline-flex items-center gap-1 rounded px-1.5 py-0.5 text-[10px] font-semibold ${
                          p.status === 'published'
                            ? 'bg-emerald-500/20 text-emerald-300'
                            : p.status === 'ready'
                            ? 'bg-[#d4ff00]/20 text-[#d4ff00]'
                            : p.status === 'failed'
                            ? 'bg-red-500/20 text-red-300'
                            : 'bg-violet-500/20 text-violet-300'
                        }`}
                      >
                        {p.status === 'published' ? (
                          <CheckCircle2 className="h-3 w-3" />
                        ) : (
                          <Clock className="h-3 w-3" />
                        )}
                        {p.status}
                      </span>
                    </div>
                    <h3 className="mt-1 truncate text-xs font-bold text-white">{p.clip_title}</h3>
                  </div>
                  <button
                    type="button"
                    onClick={() => handleDelete(p.id)}
                    className="rounded p-1 text-zinc-500 hover:text-red-400"
                    title="Cancel scheduled post"
                  >
                    <Trash2 className="h-3.5 w-3.5" />
                  </button>
                </div>

                <div className="font-mono text-[10px] text-zinc-400">
                  Due: {new Date(p.scheduled_at).toLocaleString()} • Preset: {p.export_preset}
                </div>
                <div className="text-[11px] text-zinc-400">{p.result_message}</div>
              </div>
            ))
          )}
        </div>
      </div>
    </div>
  );
};
