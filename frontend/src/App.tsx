import React, { useEffect, useState } from 'react';
import { Sparkles, Scissors, Shield, Zap } from 'lucide-react';
import {
  createUploadJob,
  createYouTubeJob,
  deleteJob,
  fetchExportPresets,
  fetchJob,
  fetchLanguages,
  fetchScheduledPosts,
  fetchSettings,
  fetchTemplates,
  listJobs,
  resumeJob,
} from './api';
import type {
  BrandTemplate,
  ClipSegment,
  ContentTemplateOption,
  ExportPreset,
  JobResponse,
  LanguageOption,
  ScheduledPost,
  SettingsPublic,
} from './types';
import { Header } from './components/Header';
import { UrlIngestPanel } from './components/UrlIngestPanel';
import { PipelineProgress } from './components/PipelineProgress';
import { ClipGallery } from './components/ClipGallery';
import { ClipStudioModal } from './components/ClipStudioModal';
import { SettingsDrawer } from './components/SettingsDrawer';
import { AnalyticsDrawer } from './components/AnalyticsDrawer';
import { SchedulerDrawer } from './components/SchedulerDrawer';

const ACTIVE_JOB_KEY = 'viralclip_active_job_id';
const STUDIO_CLIP_KEY = 'viralclip_studio_clip_id';
const INGEST_DRAFT_KEY = 'viralclip_ingest_draft';

export function App() {
  const [settings, setSettings] = useState<SettingsPublic | null>(null);
  const [recentJobs, setRecentJobs] = useState<JobResponse[]>([]);
  const [activeJob, setActiveJob] = useState<JobResponse | null>(null);
  const [studioClip, setStudioClip] = useState<ClipSegment | null>(null);
  const [resetNonce, setResetNonce] = useState(0);
  const [settingsOpen, setSettingsOpen] = useState(false);
  const [analyticsOpen, setAnalyticsOpen] = useState(false);
  const [schedulerOpen, setSchedulerOpen] = useState(false);
  const [contentTemplates, setContentTemplates] = useState<ContentTemplateOption[]>([]);
  const [brandTemplates, setBrandTemplates] = useState<BrandTemplate[]>([]);
  const [languages, setLanguages] = useState<LanguageOption[]>([]);
  const [exportPresets, setExportPresets] = useState<Record<string, ExportPreset>>({});
  const [scheduledPosts, setScheduledPosts] = useState<ScheduledPost[]>([]);

  const refreshSidebarJobs = async (): Promise<JobResponse[]> => {
    try {
      const jobs = await listJobs();
      setRecentJobs(jobs);
      return jobs;
    } catch {
      return [];
    }
  };

  const selectJobPersisted = (job: JobResponse | null) => {
    setActiveJob(job);
    try {
      if (job) {
        window.localStorage.setItem(ACTIVE_JOB_KEY, job.job_id);
      }
    } catch {
      // ignore storage errors
    }
  };

  const resetPlatform = () => {
    setStudioClip(null);
    setActiveJob(null);
    setResetNonce((n) => n + 1);
    try {
      window.localStorage.setItem(ACTIVE_JOB_KEY, '__RESET__');
      window.localStorage.removeItem(STUDIO_CLIP_KEY);
      window.localStorage.removeItem(INGEST_DRAFT_KEY);
      Object.keys(window.localStorage)
        .filter((k) => k.startsWith('viralclip_gallery_'))
        .forEach((k) => window.localStorage.removeItem(k));
    } catch {
      // ignore storage errors
    }
    refreshSidebarJobs();
  };

  useEffect(() => {
    fetchSettings().then(setSettings).catch(() => {});
    fetchTemplates()
      .then((res) => {
        setContentTemplates(res.content_templates);
        setBrandTemplates(res.brand_templates);
      })
      .catch(() => {});
    fetchLanguages().then(setLanguages).catch(() => {});
    fetchExportPresets().then(setExportPresets).catch(() => {});
    fetchScheduledPosts().then(setScheduledPosts).catch(() => {});

    // Persist active job across reloads/reopens; only reset when user explicitly clicks Reset
    refreshSidebarJobs().then(async (jobs) => {
      let savedJobId: string | null = null;
      let savedClipId: string | null = null;
      try {
        savedJobId = window.localStorage.getItem(ACTIVE_JOB_KEY);
        savedClipId = window.localStorage.getItem(STUDIO_CLIP_KEY);
      } catch {
        // ignore storage errors
      }
      if (savedJobId === '__RESET__') return;

      const targetId = savedJobId || jobs[0]?.job_id || null;
      if (!targetId) return;

      let restored: JobResponse | null = null;
      try {
        restored = await fetchJob(targetId);
      } catch {
        restored = jobs.find((j) => j.job_id === targetId) ?? jobs[0] ?? null;
      }
      if (restored) {
        selectJobPersisted(restored);
        if (savedClipId) {
          const matchClip = restored.clips.find((c) => c.id === savedClipId) ?? null;
          if (matchClip) setStudioClip(matchClip);
        }
      }
    });
  }, []);

  useEffect(() => {
    if (!activeJob) return;
    if (activeJob.stage === 'completed' || activeJob.stage === 'failed') return;

    let closed = false;
    let pollTimer: number | null = null;

    const startPolling = () => {
      if (closed || pollTimer !== null) return;
      pollTimer = window.setInterval(() => {
        fetchJob(activeJob.job_id)
          .then((updated) => {
            if (closed) return;
            setActiveJob(updated);
            if (updated.stage === 'completed' || updated.stage === 'failed') {
              if (pollTimer !== null) window.clearInterval(pollTimer);
              refreshSidebarJobs();
            }
          })
          .catch(() => {});
      }, 1500);
    };

    const es = new EventSource(`/api/jobs/${activeJob.job_id}/events`);
    es.onmessage = (ev) => {
      try {
        const updated = JSON.parse(ev.data) as JobResponse;
        setActiveJob(updated);
        if (updated.stage === 'completed' || updated.stage === 'failed') {
          es.close();
          refreshSidebarJobs();
        }
      } catch {
        // ignore parse errors
      }
    };
    es.onerror = () => {
      es.close();
      startPolling();
    };

    return () => {
      closed = true;
      es.close();
      if (pollTimer !== null) window.clearInterval(pollTimer);
    };
  }, [activeJob?.job_id, activeJob?.stage]);

  const isBusy =
    !!activeJob && activeJob.stage !== 'completed' && activeJob.stage !== 'failed';

  const handleClipUpdated = (updated: ClipSegment) => {
    if (studioClip?.id === updated.id) setStudioClip(updated);
    setActiveJob((prev) =>
      prev
        ? {
            ...prev,
            clips: prev.clips.map((c) => (c.id === updated.id ? updated : c)),
          }
        : prev
    );
  };

  return (
    <div className="min-h-screen bg-[#09090b] text-zinc-100">
      <Header
        settings={settings}
        recentJobs={recentJobs}
        activeJobId={activeJob?.job_id ?? null}
        scheduledCount={scheduledPosts.filter((p) => p.status === 'scheduled').length}
        onGoHome={() => {
          // Clicking logo returns view without wiping saved settings unless user resets
          setStudioClip(null);
          try {
            window.localStorage.removeItem(STUDIO_CLIP_KEY);
          } catch {
            // ignore
          }
        }}
        onResetPlatform={resetPlatform}
        onSelectJob={(job) => {
          setStudioClip(null);
          try {
            window.localStorage.removeItem(STUDIO_CLIP_KEY);
          } catch {
            // ignore
          }
          selectJobPersisted(job);
        }}
        onOpenSettings={() => setSettingsOpen(true)}
        onOpenAnalytics={() => setAnalyticsOpen(true)}
        onOpenScheduler={() => {
          fetchScheduledPosts().then(setScheduledPosts).catch(() => {});
          setSchedulerOpen(true);
        }}
      />

      <main className="mx-auto max-w-7xl space-y-6 px-4 py-6 sm:px-6 sm:py-8">
        <UrlIngestPanel
          isBusy={isBusy}
          resetNonce={resetNonce}
          contentTemplates={contentTemplates}
          brandTemplates={brandTemplates}
          languages={languages}
          onBrandCreated={(tpl) => setBrandTemplates((prev) => [...prev, tpl])}
          onSubmitYouTube={async (payload) => {
            const job = await createYouTubeJob(payload);
            selectJobPersisted(job);
            setRecentJobs((prev) => [job, ...prev]);
          }}
          onSubmitUpload={async (payload) => {
            const job = await createUploadJob(payload);
            selectJobPersisted(job);
            setRecentJobs((prev) => [job, ...prev]);
          }}
        />

        {activeJob && (
          <PipelineProgress
            job={activeJob}
            onResumeJob={async (jid) => {
              const resumed = await resumeJob(jid, activeJob.clips.length || 8);
              selectJobPersisted(resumed);
            }}
            onDeleteJob={async (jid) => {
              await deleteJob(jid);
              const remaining = recentJobs.filter((j) => j.job_id !== jid);
              setRecentJobs(remaining);
              const nextJob = remaining[0] ?? null;
              setActiveJob(nextJob);
              try {
                window.localStorage.setItem(ACTIVE_JOB_KEY, nextJob ? nextJob.job_id : '__RESET__');
              } catch {
                // ignore
              }
            }}
          />
        )}

        {activeJob && activeJob.clips.length > 0 && (
          <ClipGallery
            jobId={activeJob.job_id}
            clips={activeJob.clips}
            onOpenStudio={(clip) => {
              setStudioClip(clip);
              try {
                window.localStorage.setItem(STUDIO_CLIP_KEY, clip.id);
              } catch {
                // ignore
              }
            }}
            onClipUpdated={handleClipUpdated}
          />
        )}

        {!activeJob && (
          <section className="grid grid-cols-1 gap-4 pt-2 md:grid-cols-3">
            {[
              {
                icon: Sparkles,
                title: 'Smart Video & Viral Intelligence',
                desc: 'Full-video context analysis, emotion & funny moment detection, 6-metric viral scoring, and automatic duplicate filtering.',
              },
              {
                icon: Scissors,
                title: 'Speaker Tracking, Smart Zoom & B-Roll',
                desc: 'Active speaker reframing in 9:16/1:1/16:9, dynamic hook zoom, text-based video cutting, and auto B-roll overlays.',
              },
              {
                icon: Zap,
                title: 'Analytics, Feedback AI & Scheduling',
                desc: 'Learns from your ratings & watch-through analytics, generates 3 hook variations, and schedules multi-platform posts.',
              },
            ].map((feat) => {
              const Icon = feat.icon;
              return (
                <div key={feat.title} className="rounded-2xl border border-white/10 bg-[#111116] p-5">
                  <div className="mb-3 flex h-9 w-9 items-center justify-center rounded-xl bg-[#d4ff00]/10 text-[#d4ff00]">
                    <Icon className="h-4 w-4" />
                  </div>
                  <h3 className="text-sm font-bold text-white">{feat.title}</h3>
                  <p className="mt-1.5 text-xs leading-relaxed text-zinc-400">{feat.desc}</p>
                </div>
              );
            })}
          </section>
        )}
      </main>

      <footer className="border-t border-white/5 py-6 text-center text-xs text-zinc-500">
        <span className="inline-flex items-center gap-1.5">
          <Shield className="h-3.5 w-3.5 text-zinc-400" />
          ViralClip Studio • Please respect creator copyrights, YouTube Terms of Service, and fair-use attribution.
        </span>
      </footer>

      {studioClip && activeJob && (
        <ClipStudioModal
          jobId={activeJob.job_id}
          clip={studioClip}
          maxSourceDuration={activeJob.video?.duration || studioClip.end + 30}
          brandTemplates={brandTemplates}
          languages={languages}
          exportPresets={exportPresets}
          onClose={() => {
            setStudioClip(null);
            try {
              window.localStorage.removeItem(STUDIO_CLIP_KEY);
            } catch {
              // ignore
            }
          }}
          onClipUpdated={handleClipUpdated}
          onScheduled={(post) => setScheduledPosts((prev) => [...prev, post])}
        />
      )}

      <SettingsDrawer
        open={settingsOpen}
        settings={settings}
        onClose={() => setSettingsOpen(false)}
        onUpdated={(s) => setSettings(s)}
      />

      <AnalyticsDrawer open={analyticsOpen} onClose={() => setAnalyticsOpen(false)} />

      <SchedulerDrawer
        open={schedulerOpen}
        posts={scheduledPosts}
        onClose={() => setSchedulerOpen(false)}
        onUpdated={(posts) => setScheduledPosts(posts)}
      />
    </div>
  );
}

export default App;
