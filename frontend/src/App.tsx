import { useCallback, useEffect, useRef, useState } from "react";
import { AlertCircle, CheckCircle2 } from "lucide-react";
import { apiGet, apiPost, initBridge } from "./bridge";
import {
  HistoryLedger,
  type CachedHistoryAudio,
  type HistoryFilter,
} from "./components/HistoryLedger";
import { RulesCard } from "./components/RulesCard";
import { StatusBento } from "./components/StatusBento";
import { WorkbenchCard } from "./components/WorkbenchCard";
import type {
  ArchiveStats,
  CleanPreviewResponse,
  HistoryAudioResponse,
  HistoryRecord,
  PluginConfig,
  StatusResponse,
  SynthesizeResponse,
  TestSendResponse,
} from "./types";

const DEFAULT_CONFIG: PluginConfig = {
  enabled: true,
  tts_provider_id: "",
  trigger_mode: "ai_autonomous",
  scope_mode: "all",
  allowed_umos: [],
  session_cooldown_sec: 0,
  daily_max_count: 0,
  daily_max_chars: 0,
  max_text_length: 180,
  auto_split_long_text: false,
  clean_markdown: true,
  strip_stage_directions: true,
  allow_emotion_tags: true,
  emotion_tags_fish_only: true,
  enable_transcode_ogg: true,
  leading_silence_ms: 300,
  ffmpeg_path: "ffmpeg",
  tts_timeout_sec: 30,
  ffmpeg_timeout_sec: 20,
  send_timeout_sec: 30,
  max_concurrent_transcodes: 2,
  fallback_send_raw_on_no_ffmpeg: true,
  send_recording_action: true,
  reply_to_in_group: true,
  notify_user_on_failure: false,
  save_history_audio: true,
};

interface ToastState {
  type: "ok" | "warn" | "err";
  text: string;
}

const CONFIG_KEYS: (keyof PluginConfig)[] = [
  "enabled",
  "tts_provider_id",
  "trigger_mode",
  "scope_mode",
  "allowed_umos",
  "session_cooldown_sec",
  "daily_max_count",
  "daily_max_chars",
  "max_text_length",
  "auto_split_long_text",
  "clean_markdown",
  "strip_stage_directions",
  "allow_emotion_tags",
  "emotion_tags_fish_only",
  "enable_transcode_ogg",
  "leading_silence_ms",
  "ffmpeg_path",
  "tts_timeout_sec",
  "ffmpeg_timeout_sec",
  "send_timeout_sec",
  "max_concurrent_transcodes",
  "fallback_send_raw_on_no_ffmpeg",
  "send_recording_action",
  "reply_to_in_group",
  "notify_user_on_failure",
  "save_history_audio",
];

function configsEqual(a: PluginConfig, b: PluginConfig): boolean {
  return CONFIG_KEYS.every((key) => {
    const va = a[key];
    const vb = b[key];
    if (Array.isArray(va) && Array.isArray(vb)) {
      return va.length === vb.length && va.every((item, idx) => item === vb[idx]);
    }
    return va === vb;
  });
}

interface PreviewAudioState {
  url: string;
  format: string;
  byteSize: number;
  ttsMs: number;
  providerId: string;
}

function base64ToBlobUrl(base64: string, mimeType: string): string {
  const binary = atob(base64);
  const bytes = new Uint8Array(binary.length);
  for (let i = 0; i < binary.length; i += 1) {
    bytes[i] = binary.charCodeAt(i);
  }
  const blob = new Blob([bytes], { type: mimeType || "audio/ogg" });
  return URL.createObjectURL(blob);
}

export function App() {
  const [status, setStatus] = useState<StatusResponse | null>(null);
  const [savedConfig, setSavedConfig] = useState<PluginConfig>(DEFAULT_CONFIG);
  const [draftConfig, setDraftConfig] = useState<PluginConfig>(DEFAULT_CONFIG);
  const [refreshing, setRefreshing] = useState(false);
  const [togglingEnabled, setTogglingEnabled] = useState(false);
  const [savingConfig, setSavingConfig] = useState(false);

  const dirty = !configsEqual(draftConfig, savedConfig);

  const [draftText, setDraftText] = useState(
    "[soft tone] （轻笑）今天辛苦啦，早点盖好被子休息吧，[whispering] 晚安。"
  );
  const [preview, setPreview] = useState<CleanPreviewResponse | null>(null);
  const [previewLoading, setPreviewLoading] = useState(false);
  const [targetUmo, setTargetUmo] = useState("");
  const [synthesizing, setSynthesizing] = useState(false);
  const [sending, setSending] = useState(false);
  const [previewAudio, setPreviewAudio] = useState<PreviewAudioState | null>(null);

  const [historyFilter, setHistoryFilter] = useState<HistoryFilter>("all");
  const [historyRecords, setHistoryRecords] = useState<HistoryRecord[]>([]);
  const [archiveStats, setArchiveStats] = useState<ArchiveStats | null>(null);
  const [historyLoading, setHistoryLoading] = useState(false);
  const [clearingHistory, setClearingHistory] = useState(false);
  const [audioCache, setAudioCache] = useState<Record<string, CachedHistoryAudio>>({});
  const [loadingAudioId, setLoadingAudioId] = useState<string | null>(null);
  const [activeAudioId, setActiveAudioId] = useState<string | null>(null);
  const [downloadingAudioId, setDownloadingAudioId] = useState<string | null>(null);
  const [starringId, setStarringId] = useState<string | null>(null);
  const [deletingId, setDeletingId] = useState<string | null>(null);
  const [resendingId, setResendingId] = useState<string | null>(null);

  const [toast, setToast] = useState<ToastState | null>(null);
  const [bridgeError, setBridgeError] = useState<string>("");
  const toastTimerRef = useRef<number | null>(null);
  const audioUrlRef = useRef<string | null>(null);
  const historyAudioUrlsRef = useRef<Record<string, string>>({});
  const previewSeqRef = useRef(0);
  const historySeqRef = useRef(0);
  const lastResumeRef = useRef(0);

  const showToast = useCallback((type: "ok" | "warn" | "err", text: string) => {
    setToast({ type, text });
    if (toastTimerRef.current) {
      window.clearTimeout(toastTimerRef.current);
    }
    toastTimerRef.current = window.setTimeout(() => {
      setToast(null);
    }, 4200);
  }, []);

  const loadHistory = useCallback(async (filter: HistoryFilter) => {
    const seq = ++historySeqRef.current;
    setHistoryLoading(true);
    try {
      const res = await apiGet<{
        ok: boolean;
        records: HistoryRecord[];
        archive_stats?: ArchiveStats;
        today_usage?: { date: string; count: number; chars: number };
      }>("history", { status: filter });
      if (seq !== historySeqRef.current) return;
      setHistoryRecords(res.records || []);
      if (res.archive_stats) {
        setArchiveStats(res.archive_stats);
      }
      if (res.today_usage) {
        setStatus((prev) => (prev ? { ...prev, today_usage: res.today_usage } : prev));
      }
    } catch (err) {
      if (seq === historySeqRef.current) {
        showToast("err", err instanceof Error ? err.message : "加载账本失败");
      }
    } finally {
      if (seq === historySeqRef.current) {
        setHistoryLoading(false);
      }
    }
  }, [showToast]);

  const loadStatus = useCallback(
    async (syncDraftConfig = true, forceCheck = false) => {
      setRefreshing(true);
      try {
        const res = await apiGet<StatusResponse>(
          "status",
          forceCheck ? { force: 1 } : undefined
        );
        setStatus(res);
        setSavedConfig(res.config);
        setBridgeError("");
        if (syncDraftConfig) {
          setDraftConfig(res.config);
        }
        setTargetUmo((prev) => {
          if (prev.trim()) return prev;
          const tgSession = res.recent_sessions?.find(
            (s) => (s.platform || "").toLowerCase() === "telegram"
          );
          return tgSession?.umo ?? res.recent_sessions?.[0]?.umo ?? "";
        });
      } catch (err) {
        const msg = err instanceof Error ? err.message : "无法连接到插件后端";
        setBridgeError(msg);
      } finally {
        setRefreshing(false);
      }
    },
    []
  );

  useEffect(() => {
    let cleanup = () => {};
    let mounted = true;
    initBridge(() => {})
      .then((unsub) => {
        if (!mounted) {
          unsub();
          return;
        }
        cleanup = unsub;
        void loadStatus(true);
        void loadHistory("all");
      })
      .catch((err) => {
        if (mounted) {
          setBridgeError(err instanceof Error ? err.message : "Bridge 初始化失败");
        }
      });

    return () => {
      mounted = false;
      cleanup();
      if (audioUrlRef.current) {
        URL.revokeObjectURL(audioUrlRef.current);
      }
      Object.values(historyAudioUrlsRef.current).forEach((url) => {
        URL.revokeObjectURL(url);
      });
      historyAudioUrlsRef.current = {};
      if (toastTimerRef.current) {
        window.clearTimeout(toastTimerRef.current);
      }
    };
  }, [loadHistory, loadStatus]);

  useEffect(() => {
    const onResume = () => {
      if (document.visibilityState !== "visible" || dirty) return;
      const now = Date.now();
      if (now - lastResumeRef.current < 1500) return;
      lastResumeRef.current = now;
      void loadStatus(true, false);
      void loadHistory(historyFilter);
    };
    window.addEventListener("focus", onResume);
    document.addEventListener("visibilitychange", onResume);
    return () => {
      window.removeEventListener("focus", onResume);
      document.removeEventListener("visibilitychange", onResume);
    };
  }, [dirty, historyFilter, loadHistory, loadStatus]);

  // Debounced preview-clean call using backend single source of truth
  useEffect(() => {
    const seq = ++previewSeqRef.current;
    const timer = window.setTimeout(async () => {
      setPreviewLoading(true);
      try {
        const res = await apiPost<CleanPreviewResponse>("preview-clean", {
          text: draftText,
          clean_markdown: draftConfig.clean_markdown,
          strip_stage_directions: draftConfig.strip_stage_directions,
          max_text_length: draftConfig.max_text_length,
          allow_emotion_tags: draftConfig.allow_emotion_tags,
          emotion_tags_fish_only: draftConfig.emotion_tags_fish_only,
          tts_provider_id: draftConfig.tts_provider_id,
        });
        if (seq === previewSeqRef.current) {
          setPreview(res);
        }
      } catch {
        // Fallback preview omitted on initial offline error; bridgeError banner informs user.
      } finally {
        if (seq === previewSeqRef.current) {
          setPreviewLoading(false);
        }
      }
    }, 220);
    return () => window.clearTimeout(timer);
  }, [
    draftText,
    draftConfig.clean_markdown,
    draftConfig.strip_stage_directions,
    draftConfig.max_text_length,
    draftConfig.allow_emotion_tags,
    draftConfig.emotion_tags_fish_only,
    draftConfig.tts_provider_id,
  ]);

  const handleToggleEnabled = async (next: boolean) => {
    setTogglingEnabled(true);
    try {
      const res = await apiPost<{ ok: boolean; config: PluginConfig }>("config", {
        enabled: next,
      });
      if (!res?.config) {
        throw new Error("后端未返回更新后的配置");
      }
      setSavedConfig((prev) => ({ ...prev, enabled: res.config.enabled }));
      setDraftConfig((prev) => ({ ...prev, enabled: res.config.enabled }));
      setStatus((prev) =>
        prev ? { ...prev, config: { ...prev.config, enabled: res.config.enabled } } : prev
      );
      showToast("ok", next ? "已开启主动语音工具" : "已暂停主动语音工具");
    } catch (err) {
      showToast("err", err instanceof Error ? err.message : "切换总开关失败");
    } finally {
      setTogglingEnabled(false);
    }
  };

  const handleSaveConfig = async () => {
    setSavingConfig(true);
    try {
      const res = await apiPost<{ ok: boolean; config: PluginConfig }>(
        "config",
        draftConfig
      );
      if (!res?.config) {
        throw new Error("后端未返回保存后的配置");
      }
      setSavedConfig(res.config);
      setDraftConfig(res.config);
      await loadStatus(true);
      showToast("ok", "配置已保存并立即生效");
    } catch (err) {
      showToast("err", err instanceof Error ? err.message : "保存配置失败");
    } finally {
      setSavingConfig(false);
    }
  };

  const handleResetDraft = () => {
    setDraftConfig(savedConfig);
    showToast("ok", "已还原为当前已保存配置");
  };

  const handleSynthesize = async () => {
    setSynthesizing(true);
    try {
      const res = await apiPost<SynthesizeResponse>("test-synthesize", {
        text: draftText,
        tts_provider_id: draftConfig.tts_provider_id,
        clean_markdown: draftConfig.clean_markdown,
        strip_stage_directions: draftConfig.strip_stage_directions,
        max_text_length: draftConfig.max_text_length,
        allow_emotion_tags: draftConfig.allow_emotion_tags,
        emotion_tags_fish_only: draftConfig.emotion_tags_fish_only,
        leading_silence_ms: draftConfig.leading_silence_ms,
        enable_transcode_ogg: draftConfig.enable_transcode_ogg,
      });
      if (!res.ok || !res.audio_base64) {
        throw new Error(res.error || "试听合成失败");
      }
      if (audioUrlRef.current) {
        URL.revokeObjectURL(audioUrlRef.current);
      }
      const nextUrl = base64ToBlobUrl(
        res.audio_base64,
        res.mime_type || "audio/ogg"
      );
      audioUrlRef.current = nextUrl;
      setPreviewAudio({
        url: nextUrl,
        format: res.audio_format || "audio",
        byteSize: res.byte_size || 0,
        ttsMs: res.tts_ms || 0,
        providerId: res.provider_id || "",
      });
      if (res.fallback_reason) {
        showToast("warn", res.fallback_reason);
      } else {
        showToast("ok", "合成完成，可点击播放器试听");
      }
    } catch (err) {
      showToast("err", err instanceof Error ? err.message : "网页试听合成失败");
    } finally {
      setSynthesizing(false);
    }
  };

  const handleTestSend = async () => {
    if (!targetUmo.trim()) {
      showToast("err", "请先选择或填写目标会话 UMO");
      return;
    }
    setSending(true);
    try {
      const res = await apiPost<TestSendResponse>("test-send", {
        text: draftText,
        umo: targetUmo.trim(),
      });
      await loadHistory(historyFilter);
      if (res.ok) {
        if (res.degraded && res.degraded_reason) {
          showToast("warn", res.degraded_reason);
        } else {
          showToast("ok", "测试语音气泡已发送到目标会话");
        }
      } else {
        showToast("err", res.message || res.error || "发送失败");
      }
    } catch (err) {
      await loadHistory(historyFilter);
      showToast("err", err instanceof Error ? err.message : "测发请求失败");
    } finally {
      setSending(false);
    }
  };

  const handleFilterChange = (next: HistoryFilter) => {
    setHistoryFilter(next);
    void loadHistory(next);
  };

  const handleClearHistory = async () => {
    setClearingHistory(true);
    try {
      const res = await apiPost<{
        ok: boolean;
        cleared: number;
        kept_starred: number;
        archive_stats?: ArchiveStats;
      }>("history/clear", { keep_starred: true });
      Object.values(historyAudioUrlsRef.current).forEach((url) => {
        URL.revokeObjectURL(url);
      });
      historyAudioUrlsRef.current = {};
      setAudioCache({});
      setActiveAudioId(null);
      await loadHistory(historyFilter);
      if (res.archive_stats) {
        setArchiveStats(res.archive_stats);
      }
      showToast(
        "ok",
        res.kept_starred > 0
          ? `已清空 ${res.cleared} 条普通记录（保留 ${res.kept_starred} 条星标收藏）`
          : "发送账本与存档语音已清空"
      );
    } catch (err) {
      showToast("err", err instanceof Error ? err.message : "清空账本失败");
    } finally {
      setClearingHistory(false);
    }
  };

  const handleToggleStar = async (rec: HistoryRecord) => {
    setStarringId(rec.id);
    try {
      const res = await apiPost<{
        ok: boolean;
        record: HistoryRecord | null;
        evicted?: boolean;
        archive_stats?: ArchiveStats;
      }>("history/star", { id: rec.id });
      if (res.archive_stats) {
        setArchiveStats(res.archive_stats);
      }
      await loadHistory(historyFilter);
      if (res.evicted) {
        showToast("ok", "已取消收藏，该旧记录已移出滚动窗口");
      } else if (res.record) {
        showToast("ok", res.record.starred ? "已星标收藏（清空时自动保留）" : "已取消收藏");
      }
    } catch (err) {
      showToast("err", err instanceof Error ? err.message : "收藏操作失败");
    } finally {
      setStarringId(null);
    }
  };

  const handleResendHistoryAudio = async (rec: HistoryRecord) => {
    const destUmo = (rec.umo || targetUmo).trim();
    if (!destUmo) {
      showToast("err", "请先填写目标会话 UMO");
      return;
    }
    setResendingId(rec.id);
    try {
      const res = await apiPost<{
        ok: boolean;
        message?: string;
        error?: string;
      }>("history/resend", { id: rec.id, umo: destUmo });
      await loadHistory(historyFilter);
      if (res.ok) {
        showToast("ok", "存档语音已直接重发到 Telegram（未消耗 TTS）");
      } else {
        showToast("err", res.message || res.error || "重发失败");
      }
    } catch (err) {
      await loadHistory(historyFilter);
      showToast("err", err instanceof Error ? err.message : "重发请求失败");
    } finally {
      setResendingId(null);
    }
  };

  const handleReuseHistoryText = (rec: HistoryRecord) => {
    const text = (rec.full_text || rec.text_preview || "").trim();
    if (!text) return;
    setDraftText(text);
    showToast("ok", "已将台词填入左侧工作台");
  };

  const handleDeleteRecord = async (rec: HistoryRecord) => {
    setDeletingId(rec.id);
    try {
      const res = await apiPost<{
        ok: boolean;
        archive_stats?: ArchiveStats;
      }>("history/delete", { id: rec.id });
      if (historyAudioUrlsRef.current[rec.id]) {
        URL.revokeObjectURL(historyAudioUrlsRef.current[rec.id]);
        delete historyAudioUrlsRef.current[rec.id];
      }
      setAudioCache((prev) => {
        const next = { ...prev };
        delete next[rec.id];
        return next;
      });
      if (activeAudioId === rec.id) {
        setActiveAudioId(null);
      }
      if (res.archive_stats) {
        setArchiveStats(res.archive_stats);
      }
      await loadHistory(historyFilter);
      showToast("ok", "已删除该条记录与存档音频");
    } catch (err) {
      showToast("err", err instanceof Error ? err.message : "删除记录失败");
    } finally {
      setDeletingId(null);
    }
  };

  const fetchAndCacheHistoryAudio = async (
    rec: HistoryRecord
  ): Promise<CachedHistoryAudio> => {
    const existing = audioCache[rec.id];
    if (existing) {
      return existing;
    }
    const res = await apiGet<HistoryAudioResponse>("history/audio", {
      id: rec.id,
    });
    if (!res.ok || !res.audio_base64) {
      throw new Error(res.error || "获取存档语音失败");
    }
    const mimeType = res.mime_type || rec.audio_mime_type || "audio/ogg";
    const url = base64ToBlobUrl(res.audio_base64, mimeType);
    const cached: CachedHistoryAudio = {
      url,
      filename: res.filename || `voice_${rec.id}.${rec.audio_format || "ogg"}`,
      mimeType,
      byteSize: res.byte_size || rec.audio_size_bytes || 0,
    };
    historyAudioUrlsRef.current[rec.id] = url;
    setAudioCache((prev) => ({ ...prev, [rec.id]: cached }));
    return cached;
  };

  const handleToggleHistoryAudio = async (rec: HistoryRecord) => {
    if (activeAudioId === rec.id) {
      setActiveAudioId(null);
      return;
    }
    if (audioCache[rec.id]) {
      setActiveAudioId(rec.id);
      return;
    }
    setLoadingAudioId(rec.id);
    try {
      await fetchAndCacheHistoryAudio(rec);
      setActiveAudioId(rec.id);
    } catch (err) {
      showToast("err", err instanceof Error ? err.message : "加载存档语音失败");
    } finally {
      setLoadingAudioId(null);
    }
  };

  const handleDownloadHistoryAudio = async (rec: HistoryRecord) => {
    setDownloadingAudioId(rec.id);
    try {
      const cached = await fetchAndCacheHistoryAudio(rec);
      const anchor = document.createElement("a");
      anchor.href = cached.url;
      anchor.download = cached.filename;
      document.body.appendChild(anchor);
      anchor.click();
      document.body.removeChild(anchor);
    } catch (err) {
      showToast("err", err instanceof Error ? err.message : "下载语音失败");
    } finally {
      setDownloadingAudioId(null);
    }
  };

  return (
    <div className="min-h-screen w-full px-3 pb-8 pt-1 md:px-6 md:py-6">
      <div className="mx-auto max-w-6xl space-y-4">
        {bridgeError && (
          <div className="rounded-xl px-4 py-3 bg-rose-500/10 border border-rose-500/20 text-rose-600 dark:text-rose-400 text-xs flex items-center gap-2">
            <AlertCircle className="w-4 h-4 shrink-0" />
            <span>{bridgeError}</span>
          </div>
        )}

        <StatusBento
          status={status}
          enabled={draftConfig.enabled}
          togglingEnabled={togglingEnabled}
          refreshing={refreshing}
          onToggleEnabled={handleToggleEnabled}
          onRefresh={() => {
            void loadStatus(!dirty, true);
            void loadHistory(historyFilter);
          }}
        />

        <div className="grid grid-cols-1 lg:grid-cols-12 gap-4 items-start">
          <div className="lg:col-span-7 space-y-4">
            <WorkbenchCard
              draftText={draftText}
              onDraftTextChange={setDraftText}
              preview={preview}
              previewLoading={previewLoading}
              allowEmotionTags={draftConfig.allow_emotion_tags}
              configDirty={dirty}
              targetUmo={targetUmo}
              onTargetUmoChange={setTargetUmo}
              recentSessions={status?.recent_sessions || []}
              synthesizing={synthesizing}
              sending={sending}
              previewAudio={previewAudio}
              onSynthesize={handleSynthesize}
              onTestSend={handleTestSend}
            />

            <RulesCard
              config={draftConfig}
              providers={status?.providers || []}
              recentSessions={status?.recent_sessions || []}
              dirty={dirty}
              saving={savingConfig}
              onChange={(patch) => {
                setDraftConfig((prev) => ({ ...prev, ...patch }));
              }}
              onSave={handleSaveConfig}
              onReset={handleResetDraft}
            />
          </div>

          <div className="lg:col-span-5">
            <HistoryLedger
              records={historyRecords}
              archiveStats={archiveStats}
              filter={historyFilter}
              loading={historyLoading}
              clearing={clearingHistory}
              audioCache={audioCache}
              loadingAudioId={loadingAudioId}
              activeAudioId={activeAudioId}
              downloadingAudioId={downloadingAudioId}
              starringId={starringId}
              deletingId={deletingId}
              resendingId={resendingId}
              defaultTargetUmo={targetUmo}
              onFilterChange={handleFilterChange}
              onRefresh={() => void loadHistory(historyFilter)}
              onClear={handleClearHistory}
              onToggleAudio={handleToggleHistoryAudio}
              onDownloadAudio={handleDownloadHistoryAudio}
              onResendAudio={handleResendHistoryAudio}
              onReuseText={handleReuseHistoryText}
              onToggleStar={handleToggleStar}
              onDeleteRecord={handleDeleteRecord}
            />
          </div>
        </div>
      </div>

      {toast && (
        <div className="fixed bottom-4 right-4 left-4 sm:left-auto z-50 flex justify-center sm:justify-end pointer-events-none">
          <div
            className={`pointer-events-auto flex items-center gap-2 px-4 py-2.5 rounded-xl shadow-lg border text-xs font-medium backdrop-blur-md ${
              toast.type === "ok"
                ? "bg-emerald-500/15 border-emerald-500/30 text-emerald-700 dark:text-emerald-300"
                : toast.type === "warn"
                ? "bg-amber-500/15 border-amber-500/30 text-amber-700 dark:text-amber-300"
                : "bg-rose-500/15 border-rose-500/30 text-rose-700 dark:text-rose-300"
            }`}
          >
            {toast.type === "ok" ? (
              <CheckCircle2 className="w-4 h-4 shrink-0" />
            ) : (
              <AlertCircle className="w-4 h-4 shrink-0" />
            )}
            <span>{toast.text}</span>
          </div>
        </div>
      )}
    </div>
  );
}

export default App;
