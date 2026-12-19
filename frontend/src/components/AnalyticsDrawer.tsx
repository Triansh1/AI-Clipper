import React, { useEffect, useState } from 'react';
import { BarChart3, Brain, Eye, Heart, Loader2, ThumbsDown, ThumbsUp, TrendingUp, X } from 'lucide-react';
import type { AnalyticsSummary } from '../types';
import { fetchAnalytics } from '../api';

interface AnalyticsDrawerProps {
  open: boolean;
  onClose: () => void;
}

export const AnalyticsDrawer: React.FC<AnalyticsDrawerProps> = ({ open, onClose }) => {
  const [data, setData] = useState<AnalyticsSummary | null>(null);
  const [loading, setLoading] = useState(false);

  useEffect(() => {
    if (!open) return;
    setLoading(true);
    fetchAnalytics()
      .then(setData)
      .catch(() => {})
      .finally(() => setLoading(false));
  }, [open]);

  if (!open) return null;

  const catEntries = data ? Object.entries(data.category_distribution) : [];
  const maxCat = Math.max(1, ...catEntries.map(([, v]) => v));
  const boosts = data ? Object.entries(data.learned_preferences.category_boosts) : [];

  return (
    <div className="fixed inset-0 z-50 flex justify-end bg-black/75 backdrop-blur-sm">
      <div className="flex h-full w-full max-w-lg flex-col border-l border-white/10 bg-[#111116] p-6 shadow-2xl">
        <div className="flex items-center justify-between border-b border-white/10 pb-4">
          <div className="flex items-center gap-2">
            <BarChart3 className="h-5 w-5 text-cyan-400" />
            <h2 className="text-base font-bold text-white">Performance Intelligence & AI Learning</h2>
          </div>
          <button
            type="button"
            onClick={onClose}
            className="rounded-lg p-1.5 text-zinc-400 hover:bg-white/10 hover:text-white"
          >
            <X className="h-5 w-5" />
          </button>
        </div>

        <div className="mt-5 flex-1 space-y-4 overflow-y-auto pr-1">
          {loading || !data ? (
            <div className="flex items-center justify-center py-12 text-xs text-zinc-400">
              <Loader2 className="mr-2 h-4 w-4 animate-spin text-[#d4ff00]" />
              Loading analytics...
            </div>
          ) : (
            <>
              <div className="grid grid-cols-2 gap-3 sm:grid-cols-4">
                {[
                  { label: 'Total Clips', val: data.total_clips, icon: TrendingUp },
                  { label: 'Avg Viral Score', val: `${data.avg_viral_score}`, icon: BarChart3 },
                  { label: 'Tracked Views', val: data.total_views.toLocaleString(), icon: Eye },
                  { label: 'Avg Watch %', val: `${data.avg_watch_pct}%`, icon: Heart },
                ].map((stat) => {
                  const Icon = stat.icon;
                  return (
                    <div key={stat.label} className="rounded-xl border border-white/10 bg-[#0b0b10] p-3">
                      <div className="flex items-center gap-1.5 text-[10px] text-zinc-400">
                        <Icon className="h-3 w-3 text-[#d4ff00]" />
                        {stat.label}
                      </div>
                      <div className="mt-1 font-mono text-base font-extrabold text-white">
                        {stat.val}
                      </div>
                    </div>
                  );
                })}
              </div>

              {/* Feedback-Based AI Improvement */}
              <div className="rounded-xl border border-[#d4ff00]/25 bg-[#d4ff00]/5 p-4">
                <div className="mb-1.5 flex items-center gap-2 text-xs font-bold text-[#d4ff00]">
                  <Brain className="h-4 w-4" />
                  Feedback-Based AI Learning ({data.learned_preferences.rated_count} rated clips)
                </div>
                <p className="text-[11px] text-zinc-300">
                  Target optimal duration learned:{' '}
                  <strong className="font-mono text-white">
                    {data.learned_preferences.preferred_duration}s
                  </strong>
                  . Upvoting winners or logging watch % ≥ 70% automatically boosts those formats in future rankings.
                </p>
                {boosts.length > 0 ? (
                  <div className="mt-2.5 flex flex-wrap gap-1.5">
                    {boosts.map(([cat, boost]) => (
                      <span
                        key={cat}
                        className={`rounded-md px-2 py-0.5 font-mono text-[11px] font-bold ${
                          boost > 0
                            ? 'bg-emerald-500/15 text-emerald-300'
                            : 'bg-red-500/15 text-red-300'
                        }`}
                      >
                        {cat}: {boost > 0 ? `+${boost}` : boost} pts
                      </span>
                    ))}
                  </div>
                ) : (
                  <p className="mt-2 text-[11px] text-zinc-500">
                    Use 👍 / 👎 on any clip card or log performance metrics to train ranking weights.
                  </p>
                )}
              </div>

              {/* Category Breakdown */}
              <div className="rounded-xl border border-white/10 bg-[#0b0b10] p-4">
                <div className="mb-3 text-xs font-bold text-white">Clip Category Mix</div>
                {catEntries.length === 0 ? (
                  <p className="text-xs text-zinc-500">Generate clips to see category distribution.</p>
                ) : (
                  <div className="space-y-2">
                    {catEntries.map(([cat, count]) => (
                      <div key={cat}>
                        <div className="mb-1 flex justify-between text-[11px]">
                          <span className="text-zinc-300">{cat}</span>
                          <span className="font-mono text-zinc-400">{count}</span>
                        </div>
                        <div className="h-1.5 w-full overflow-hidden rounded-full bg-zinc-800">
                          <div
                            className="h-full rounded-full bg-gradient-to-r from-cyan-400 to-[#d4ff00]"
                            style={{ width: `${(count / maxCat) * 100}%` }}
                          />
                        </div>
                      </div>
                    ))}
                  </div>
                )}
              </div>

              {/* Tracked Clip Log */}
              <div className="rounded-xl border border-white/10 bg-[#0b0b10] p-4">
                <div className="mb-2 text-xs font-bold text-white">Recent Tracked Performance</div>
                {data.recent_records.length === 0 ? (
                  <p className="text-xs text-zinc-500">No tracked clip engagement records yet.</p>
                ) : (
                  <div className="space-y-2">
                    {data.recent_records.map((r) => (
                      <div
                        key={`${r.job_id}-${r.clip_id}`}
                        className="flex items-center justify-between rounded-lg bg-[#09090b] px-3 py-2 text-xs"
                      >
                        <div className="min-w-0 pr-2">
                          <div className="truncate font-semibold text-zinc-200">{r.title}</div>
                          <div className="font-mono text-[10px] text-zinc-500">
                            {r.category} • Score {r.viral_score} • {r.views} views • {r.avg_watch_pct}% watch
                          </div>
                        </div>
                        {r.feedback_rating > 0 ? (
                          <ThumbsUp className="h-4 w-4 shrink-0 text-emerald-400" />
                        ) : r.feedback_rating < 0 ? (
                          <ThumbsDown className="h-4 w-4 shrink-0 text-red-400" />
                        ) : null}
                      </div>
                    ))}
                  </div>
                )}
              </div>
            </>
          )}
        </div>
      </div>
    </div>
  );
};
