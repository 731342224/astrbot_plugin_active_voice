import { useCallback, useEffect, useRef, useState } from "react";
import { AlertCircle, CheckCircle2 } from "lucide-react";
import { apiGet, apiPost, initBridge } from "./bridge";
import { HistoryLedger } from "./components/HistoryLedger";
import { RulesCard } from "./components/RulesCard";
import { StatusBento } from "./components/StatusBento";
import { WorkbenchCard } from "./components/WorkbenchCard";
import type {
  CleanPreviewResponse,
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
  max_text_length: 180,
  clean_markdown: true,
  strip_stage_directions: true,
  enable_transcode_ogg: true,
  ffmpeg_path: "ffmpeg",
  tts_timeout_sec: 30,
  ffmpeg_timeout_sec: 20,
  max_concurrent_transcodes: 2,
  fallback_send_raw_on_no_ffmpeg: true,
  notify_user_on_failure: false,
};

interface ToastState {
  type: "ok" | "warn" | "err";
  text: string;
}

const CONFIG_KEYS: (keyof PluginConfig)[] = [
  "enabled",
  "tts_provider_id",
  "trigger_mode",
  "max_text_length",
  "clean_markdown",
  "strip_stage_directions",
  "enable_transcode_ogg",
  "ffmpeg_path",
  "tts_timeout_sec",
  "ffmpeg_timeout_sec",
  "max_concurrent_transcodes",
  "fallback_send_raw_on_no_ffmpeg",
  "notify_user_on_failure",
];

function configsEqual(a: PluginConfig, b: PluginConfig): boolean {
  return CONFIG_KEYS.every((key) => a[key] === b[key]);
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
    "（轻笑）今天辛苦啦，早点盖好被子休息吧，晚安。"
  );
  const [preview, setPreview] = useState<CleanPreviewResponse | null>(null);
  const [previewLoading, setPreviewLoading] = useState(false);
  const [targetUmo, setTargetUmo] = useState("");
  const [synthesizing, setSynthesizing] = useState(false);
  const [sending, setSending] = useState(false);
  const [previewAudio, setPreviewAudio] = useState<PreviewAudioState | null>(null);

  const [historyFilter, setHistoryFilter] = useState<"all" | "failed">("all");
  const [historyRecords, setHistoryRecords] = useState<HistoryRecord[]>([]);
  const [historyLoading, setHistoryLoading] = useState(false);
  const [clearingHistory, setClearingHistory] = useState(false);

  const [toast, setToast] = useState<ToastState | null>(null);
  const [bridgeError, setBridgeError] = useState<string>("");
  const toastTimerRef = useRef<number | null>(null);
  const audioUrlRef = useRef<string | null>(null);

  const showToast = useCallback((type: "ok" | "warn" | "err", text: string) => {
    setToast({ type, text });
    if (toastTimerRef.current) {
      window.clearTimeout(toastTimerRef.current);
    }
    toastTimerRef.current = window.setTimeout(() => {
      setToast(null);
    }, 4200);
  }, []);

  const loadHistory = useCallback(async (filter: "all" | "failed") => {
    setHistoryLoading(true);
    try {
      const res = await apiGet<{ ok: boolean; records: HistoryRecord[] }>(
        "history",
        { status: filter }
      );
      setHistoryRecords(res.records || []);
    } catch (err) {
      showToast("err", err instanceof Error ? err.message : "加载账本失败");
    } finally {
      setHistoryLoading(false);
    }
  }, [showToast]);

  const loadStatus = useCallback(
    async (syncDraftConfig = true) => {
      setRefreshing(true);
      try {
        const res = await apiGet<StatusResponse>("status");
        setStatus(res);
        setSavedConfig(res.config);
        setBridgeError("");
        if (syncDraftConfig) {
          setDraftConfig(res.config);
        }
        setTargetUmo((prev) => {
          if (prev.trim()) return prev;
          return res.recent_sessions?.[0]?.umo ?? "";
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
      if (toastTimerRef.current) {
        window.clearTimeout(toastTimerRef.current);
      }
    };
  }, [loadHistory, loadStatus]);

  useEffect(() => {
    const onResume = () => {
      if (document.visibilityState === "visible" && !dirty) {
        void loadStatus(true);
        void loadHistory(historyFilter);
      }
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
    const timer = window.setTimeout(async () => {
      setPreviewLoading(true);
      try {
        const res = await apiPost<CleanPreviewResponse>("preview-clean", {
          text: draftText,
          clean_markdown: draftConfig.clean_markdown,
          strip_stage_directions: draftConfig.strip_stage_directions,
          max_text_length: draftConfig.max_text_length,
        });
        setPreview(res);
      } catch {
        // Fallback preview omitted on initial offline error; bridgeError banner informs user.
      } finally {
        setPreviewLoading(false);
      }
    }, 220);
    return () => window.clearTimeout(timer);
  }, [
    draftText,
    draftConfig.clean_markdown,
    draftConfig.strip_stage_directions,
    draftConfig.max_text_length,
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
      showToast("ok", "合成完成，可点击播放器试听");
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

  const handleFilterChange = (next: "all" | "failed") => {
    setHistoryFilter(next);
    void loadHistory(next);
  };

  const handleClearHistory = async () => {
    setClearingHistory(true);
    try {
      await apiPost("history/clear", {});
      setHistoryRecords([]);
      showToast("ok", "发送账本已清空");
    } catch (err) {
      showToast("err", err instanceof Error ? err.message : "清空账本失败");
    } finally {
      setClearingHistory(false);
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
            void loadStatus(!dirty);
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
              filter={historyFilter}
              loading={historyLoading}
              clearing={clearingHistory}
              onFilterChange={handleFilterChange}
              onRefresh={() => void loadHistory(historyFilter)}
              onClear={handleClearHistory}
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
