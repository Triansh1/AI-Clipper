import React, { useEffect, useState } from 'react';
import { CheckCircle2, KeyRound, Loader2, Sparkles, X, AlertTriangle } from 'lucide-react';
import type { SettingsPublic } from '../types';
import { saveSettings, testAiProviders } from '../api';

interface SettingsDrawerProps {
  open: boolean;
  settings: SettingsPublic | null;
  onClose: () => void;
  onUpdated: (s: SettingsPublic) => void;
}

export const SettingsDrawer: React.FC<SettingsDrawerProps> = ({
  open,
  settings,
  onClose,
  onUpdated,
}) => {
  const [geminiKey, setGeminiKey] = useState('');
  const [geminiModel, setGeminiModel] = useState(settings?.gemini_model || 'gemini-4-hydrogen');
  const [openaiKey, setOpenaiKey] = useState('');
  const [openaiModel, setOpenaiModel] = useState(settings?.openai_model || 'gpt-4o-mini');
  const [whisperModel, setWhisperModel] = useState(settings?.whisper_model || 'base');
  const [preferredProvider, setPreferredProvider] = useState(
    settings?.preferred_ai_provider || 'auto'
  );
  const [saving, setSaving] = useState(false);
  const [savedNotice, setSavedNotice] = useState(false);
  const [testing, setTesting] = useState(false);
  const [testResults, setTestResults] = useState<Record<
    string,
    { ok: boolean; reply?: string; error?: string }
  > | null>(null);

  useEffect(() => {
    if (!settings) return;
    setGeminiModel(settings.gemini_model || 'gemini-4-hydrogen');
    setOpenaiModel(settings.openai_model || 'gpt-4o-mini');
    setWhisperModel(settings.whisper_model || 'base');
    setPreferredProvider(settings.preferred_ai_provider || 'auto');
  }, [settings, open]);

  if (!open) return null;

  const handleSave = async (e: React.FormEvent) => {
    e.preventDefault();
    setSaving(true);
    setSavedNotice(false);
    try {
      const payload: Record<string, string> = {
        gemini_model: geminiModel,
        openai_model: openaiModel,
        whisper_model: whisperModel,
        preferred_ai_provider: preferredProvider,
      };
      if (geminiKey.trim()) payload.gemini_api_key = geminiKey.trim();
      if (openaiKey.trim()) payload.openai_api_key = openaiKey.trim();

      const updated = await saveSettings(payload);
      onUpdated(updated);
      setGeminiKey('');
      setOpenaiKey('');
      setSavedNotice(true);
      setTimeout(() => setSavedNotice(false), 2200);
    } finally {
      setSaving(false);
    }
  };

  const handleTest = async () => {
    setTesting(true);
    try {
      const res = await testAiProviders();
      setTestResults(res);
    } finally {
      setTesting(false);
    }
  };

  return (
    <div className="fixed inset-0 z-50 flex justify-end bg-black/75 backdrop-blur-sm">
      <div className="flex h-full w-full max-w-md flex-col border-l border-white/10 bg-[#111116] p-6 shadow-2xl">
        <div className="flex items-center justify-between border-b border-white/10 pb-4">
          <div className="flex items-center gap-2">
            <KeyRound className="h-5 w-5 text-[#d4ff00]" />
            <h2 className="text-base font-bold text-white">AI Engine & Studio Settings</h2>
          </div>
          <button
            type="button"
            onClick={onClose}
            className="rounded-lg p-1.5 text-zinc-400 hover:bg-white/10 hover:text-white"
          >
            <X className="h-5 w-5" />
          </button>
        </div>

        <form onSubmit={handleSave} className="mt-5 flex flex-1 flex-col gap-4 overflow-y-auto pr-1">
          <div className="rounded-xl border border-white/10 bg-[#09090b] p-3 text-xs text-zinc-400">
            <div className="mb-1 font-semibold text-zinc-200">Runtime Capabilities</div>
            <div className="flex flex-wrap gap-2">
              <span className="rounded-md bg-white/5 px-2 py-0.5 font-mono text-[11px]">
                FFmpeg: {settings?.ffmpeg_available ? 'Ready' : 'Missing'}
              </span>
              <span className="rounded-md bg-white/5 px-2 py-0.5 font-mono text-[11px]">
                Burn-in Captions (libass): {settings?.ffmpeg_libass ? 'Ready' : 'SRT only'}
              </span>
            </div>
          </div>

          <div>
            <label className="mb-1 block text-xs font-semibold text-zinc-300">
              AI Provider Mode
            </label>
            <select
              value={preferredProvider}
              onChange={(e) => setPreferredProvider(e.target.value)}
              className="w-full rounded-xl border border-white/10 bg-[#09090b] px-3 py-2 text-xs text-white"
            >
              <option value="auto">Auto (Gemini → OpenAI → Local Multimodal NLP)</option>
              <option value="gemini">Google Gemini</option>
              <option value="openai">OpenAI</option>
              <option value="local">Local Multimodal Signal + NLP (Offline/Zero-Key)</option>
            </select>
          </div>

          <div className="rounded-xl border border-white/10 bg-[#0b0b10] p-3.5 space-y-2.5">
            <div className="flex items-center justify-between">
              <span className="text-xs font-bold text-white">Google Gemini API</span>
              <span
                className={`rounded-full px-2 py-0.5 text-[10px] font-semibold ${
                  settings?.has_gemini_key
                    ? 'bg-emerald-500/15 text-emerald-300'
                    : 'bg-zinc-800 text-zinc-400'
                }`}
              >
                {settings?.has_gemini_key ? 'Key Configured' : 'Not Set'}
              </span>
            </div>
            <input
              type="password"
              value={geminiKey}
              onChange={(e) => setGeminiKey(e.target.value)}
              placeholder={settings?.has_gemini_key ? '•••••••• (leave blank to keep)' : 'Paste GEMINI_API_KEY...'}
              className="w-full rounded-lg border border-white/10 bg-[#09090b] px-3 py-2 text-xs text-white"
            />
            <select
              value={geminiModel}
              onChange={(e) => setGeminiModel(e.target.value)}
              className="w-full rounded-lg border border-white/10 bg-[#09090b] px-3 py-2 text-xs text-zinc-200"
            >
              <option value="gemini-4-hydrogen">gemini-4-hydrogen (Fast & Efficient)</option>
              <option value="gemini-4-argon">gemini-4-argon (Balanced Reasoning)</option>
              <option value="gemini-4-neon">gemini-4-neon (Frontier Intelligence)</option>
              <option value="gemini-2.5-flash">gemini-2.5-flash (Legacy GenerateContent)</option>
            </select>
          </div>

          <div className="rounded-xl border border-white/10 bg-[#0b0b10] p-3.5 space-y-2.5">
            <div className="flex items-center justify-between">
              <span className="text-xs font-bold text-white">OpenAI API (Optional)</span>
              <span
                className={`rounded-full px-2 py-0.5 text-[10px] font-semibold ${
                  settings?.has_openai_key
                    ? 'bg-emerald-500/15 text-emerald-300'
                    : 'bg-zinc-800 text-zinc-400'
                }`}
              >
                {settings?.has_openai_key ? 'Key Configured' : 'Not Set'}
              </span>
            </div>
            <input
              type="password"
              value={openaiKey}
              onChange={(e) => setOpenaiKey(e.target.value)}
              placeholder={settings?.has_openai_key ? '•••••••• (leave blank to keep)' : 'Paste sk-...'}
              className="w-full rounded-lg border border-white/10 bg-[#09090b] px-3 py-2 text-xs text-white"
            />
            <input
              type="text"
              value={openaiModel}
              onChange={(e) => setOpenaiModel(e.target.value)}
              className="w-full rounded-lg border border-white/10 bg-[#09090b] px-3 py-2 text-xs text-zinc-200"
            />
          </div>

          <div>
            <label className="mb-1 block text-xs font-semibold text-zinc-300">
              Local Whisper Speech-to-Text Model
            </label>
            <select
              value={whisperModel}
              onChange={(e) => setWhisperModel(e.target.value)}
              className="w-full rounded-xl border border-white/10 bg-[#09090b] px-3 py-2 text-xs text-white"
            >
              <option value="tiny">tiny (Fastest on CPU)</option>
              <option value="base">base (Recommended balance)</option>
              <option value="small">small (Higher accuracy)</option>
            </select>
          </div>

          {testResults && (
            <div className="space-y-2 rounded-xl border border-white/10 bg-[#09090b] p-3 text-xs">
              {Object.entries(testResults).map(([prov, res]) => (
                <div key={prov} className="flex items-start gap-2">
                  {res.ok ? (
                    <CheckCircle2 className="mt-0.5 h-4 w-4 text-emerald-400 shrink-0" />
                  ) : (
                    <AlertTriangle className="mt-0.5 h-4 w-4 text-amber-400 shrink-0" />
                  )}
                  <div>
                    <span className="font-bold uppercase text-white">{prov}: </span>
                    <span className="text-zinc-300">{res.ok ? res.reply : res.error}</span>
                  </div>
                </div>
              ))}
            </div>
          )}

          <div className="mt-auto flex gap-2 pt-3">
            <button
              type="button"
              disabled={testing}
              onClick={handleTest}
              className="flex items-center justify-center gap-1.5 rounded-xl border border-white/15 bg-white/5 px-4 py-2.5 text-xs font-bold text-white hover:bg-white/10"
            >
              {testing ? <Loader2 className="h-3.5 w-3.5 animate-spin" /> : <Sparkles className="h-3.5 w-3.5 text-[#d4ff00]" />}
              Test AI Keys
            </button>
            <button
              type="submit"
              disabled={saving}
              className="flex flex-1 items-center justify-center rounded-xl bg-[#d4ff00] py-2.5 text-xs font-extrabold text-black hover:bg-[#e1ff4d]"
            >
              {saving ? 'Saving...' : savedNotice ? 'Saved!' : 'Save Settings'}
            </button>
          </div>
        </form>
      </div>
    </div>
  );
};
