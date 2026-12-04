import {
  Activity,
  Cpu,
  HardDrive,
  Power,
  RefreshCw,
  Volume2,
} from "lucide-react";
import type { StatusResponse } from "../types";

interface StatusBentoProps {
  status: StatusResponse | null;
  enabled: boolean;
  togglingEnabled: boolean;
  refreshing: boolean;
  onToggleEnabled: (next: boolean) => void;
  onRefresh: () => void;
}

type Tone = "ok" | "warn" | "err" | "muted";

function toneClasses(tone: Tone): { dot: string; badge: string } {
  switch (tone) {
    case "ok":
      return {
        dot: "bg-emerald-500",
        badge:
          "bg-emerald-500/10 text-emerald-600 dark:text-emerald-400 border-emerald-500/20",
      };
    case "warn":
      return {
        dot: "bg-amber-500",
        badge:
          "bg-amber-500/10 text-amber-600 dark:text-amber-400 border-amber-500/20",
      };
    case "err":
      return {
        dot: "bg-rose-500",
        badge:
          "bg-rose-500/10 text-rose-600 dark:text-rose-400 border-rose-500/20",
      };
    default:
      return {
        dot: "bg-slate-400",
        badge:
          "bg-slate-500/10 text-[var(--text-secondary)] border-[var(--border-hairline)]",
      };
  }
}

export function StatusBento({
  status,
  enabled,
  togglingEnabled,
  refreshing,
  onToggleEnabled,
  onRefresh,
}: StatusBentoProps) {
  const providerState = status?.provider_status?.state ?? "missing";
  const boundProvider = status?.provider_status?.bound_provider;
  const providerTone: Tone =
    providerState === "ready"
      ? "ok"
      : providerState === "auto_fallback"
      ? "warn"
      : "err";
  const providerLabel =
    providerState === "ready"
      ? "已绑定就绪"
      : providerState === "auto_fallback"
      ? "跟随会话默认"
      : "未配置可用 TTS";
  const providerDetail =
    boundProvider?.id ||
    (status?.provider_status?.bound_id
      ? `未找到 ${status.provider_status.bound_id}`
      : status?.providers?.length
      ? `已发现 ${status.providers.length} 个可用 TTS`
      : "请在 AstrBot 后台添加 Fish Audio");

  const ffmpegOk = Boolean(status?.ffmpeg?.available);
  const ffmpegEngine = status?.ffmpeg?.engine;
  const fallbackRaw = Boolean(status?.config?.fallback_send_raw_on_no_ffmpeg);
  const ffmpegTone: Tone = ffmpegOk ? "ok" : fallbackRaw ? "warn" : "err";
  const ffmpegLabel = ffmpegOk
    ? ffmpegEngine === "pyav"
      ? "内置 PyAV 就绪"
      : "引擎就绪"
    : fallbackRaw
    ? "缺失（降级直发文件）"
    : "缺失不可用";
  const ffmpegDetail = ffmpegOk
    ? status?.ffmpeg?.version || status?.ffmpeg?.resolved_path || "ffmpeg ready"
    : status?.ffmpeg?.error || "未检测到 ffmpeg 或 PyAV";

  const tempOk = Boolean(status?.temp_dir?.writable);
  const leftover = status?.temp_dir?.leftover_files ?? 0;
  const tempTone: Tone = tempOk ? (leftover > 10 ? "warn" : "ok") : "err";
  const tempLabel = tempOk ? "读写正常" : "不可写";
  const tempDetail = status?.temp_dir?.path || "/tmp/astrbot_plugin_active_voice";

  const masterTone = toneClasses(enabled ? "ok" : "warn");
  const ttsTone = toneClasses(providerTone);
  const ffTone = toneClasses(ffmpegTone);
  const tmpTone = toneClasses(tempTone);

  return (
    <section className="space-y-3">
      {/* Mobile sticky compact header */}
      <div className="md:hidden sticky top-0 z-20 -mx-3 px-3 py-2.5 backdrop-blur-md bg-[var(--bg-canvas)]/90 border-b border-[var(--border-hairline)]">
        <div className="flex items-center justify-between gap-2">
          <div className="flex items-center gap-2.5 min-w-0">
            <div
              className="w-9 h-9 rounded-xl flex items-center justify-center shrink-0"
              style={{
                backgroundColor: "rgb(var(--accent-rgb) / 0.14)",
                color: "var(--accent)",
              }}
            >
              <Volume2 className="w-4 h-4" />
            </div>
            <div className="min-w-0">
              <div className="flex items-center gap-1.5">
                <span className="text-sm font-semibold truncate">主动语音控制台</span>
                <span
                  className={`inline-flex items-center gap-1 px-1.5 py-0.5 text-[11px] rounded-full border ${masterTone.badge}`}
                >
                  <span className={`w-1.5 h-1.5 rounded-full ${masterTone.dot}`} />
                  {enabled ? "运行中" : "已暂停"}
                </span>
              </div>
              <p className="text-[11px] text-[var(--text-muted)] truncate">
                {status?.config?.trigger_mode === "explicit_only"
                  ? "仅明确要求时触发"
                  : "AI 自主选择触发"}
              </p>
            </div>
          </div>

          <div className="flex items-center gap-1.5 shrink-0">
            <button
              type="button"
              onClick={onRefresh}
              disabled={refreshing}
              aria-label="重新体检"
              className="min-h-[44px] min-w-[44px] rounded-xl panel-subtle flex items-center justify-center text-[var(--text-secondary)] active:scale-95 transition"
            >
              <RefreshCw className={`w-4 h-4 ${refreshing ? "animate-spin" : ""}`} />
            </button>
            <button
              type="button"
              role="switch"
              aria-checked={enabled}
              disabled={togglingEnabled}
              onClick={() => onToggleEnabled(!enabled)}
              className={`min-h-[44px] px-3 rounded-xl font-medium text-xs flex items-center gap-1.5 border transition ${
                enabled
                  ? "btn-accent border-transparent"
                  : "panel-subtle text-[var(--text-secondary)]"
              }`}
            >
              <Power className="w-3.5 h-3.5" />
              <span>{enabled ? "开启" : "暂停"}</span>
            </button>
          </div>
        </div>
      </div>

      {/* Desktop title bar */}
      <div className="hidden md:flex items-center justify-between gap-4">
        <div className="flex items-center gap-3">
          <div
            className="w-10 h-10 rounded-2xl flex items-center justify-center shrink-0"
            style={{
              backgroundColor: "rgb(var(--accent-rgb) / 0.14)",
              color: "var(--accent)",
            }}
          >
            <Volume2 className="w-5 h-5" />
          </div>
          <div>
            <div className="flex items-center gap-2.5">
              <h1 className="text-lg font-semibold tracking-tight">
                Telegram 主动语音控制台
              </h1>
              <span className="font-mono text-[11px] px-2 py-0.5 rounded-md panel-subtle text-[var(--text-muted)]">
                v{status?.plugin_version || "1.0.10"}
              </span>
            </div>
            <p className="text-xs text-[var(--text-secondary)]">
              仅支持 Telegram · 独立原子工具 send_voice_message · 不干扰全局自动 TTS
            </p>
          </div>
        </div>

        <button
          type="button"
          onClick={onRefresh}
          disabled={refreshing}
          className="min-h-[40px] px-3.5 rounded-xl panel-card hover:border-[var(--border-strong)] text-xs font-medium text-[var(--text-secondary)] flex items-center gap-2 transition"
        >
          <RefreshCw className={`w-3.5 h-3.5 ${refreshing ? "animate-spin" : ""}`} />
          <span>{refreshing ? "体检中..." : "重新体检"}</span>
        </button>
      </div>

      {/* 4-column Bento on desktop / vertical cards on mobile */}
      <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-4 gap-3">
        {/* Card 1: Master Switch (desktop prominent; mobile summary) */}
        <div className="panel-card p-4 flex flex-col justify-between gap-3">
          <div className="flex items-center justify-between gap-2">
            <div className="flex items-center gap-2 text-xs font-medium text-[var(--text-secondary)]">
              <Power className="w-3.5 h-3.5" />
              <span>主动语音总开关</span>
            </div>
            <span
              className={`inline-flex items-center gap-1.5 px-2 py-0.5 text-[11px] font-medium rounded-full border ${masterTone.badge}`}
            >
              <span className={`w-1.5 h-1.5 rounded-full ${masterTone.dot}`} />
              {enabled ? "已开启" : "已暂停"}
            </span>
          </div>

          <div className="flex items-center justify-between gap-3">
            <div className="min-w-0">
              <div className="text-sm font-semibold">
                {enabled ? "允许 AI 发送语音" : "拦截 AI 语音调用"}
              </div>
              <div className="text-[11px] text-[var(--text-muted)] truncate mt-0.5">
                {status?.config?.trigger_mode === "explicit_only"
                  ? "仅明确要求"
                  : "AI 自主选择"}
                {status?.today_usage
                  ? ` · 今日 ${status.today_usage.count} 次 / ${status.today_usage.chars} 字`
                  : ""}
              </div>
            </div>

            <button
              type="button"
              role="switch"
              aria-checked={enabled}
              disabled={togglingEnabled}
              onClick={() => onToggleEnabled(!enabled)}
              className={`relative inline-flex h-7 w-12 shrink-0 cursor-pointer rounded-full border-2 border-transparent transition-colors duration-200 focus:outline-none ${
                enabled ? "" : "bg-slate-400/40"
              }`}
              style={enabled ? { backgroundColor: "var(--accent)" } : undefined}
            >
              <span
                className={`pointer-events-none inline-block h-6 w-6 transform rounded-full bg-white shadow transition duration-200 ${
                  enabled ? "translate-x-5" : "translate-x-0"
                }`}
              />
            </button>
          </div>
        </div>

        {/* Card 2: TTS Provider */}
        <div className="panel-card p-4 flex flex-col justify-between gap-2.5">
          <div className="flex items-center justify-between gap-2">
            <div className="flex items-center gap-2 text-xs font-medium text-[var(--text-secondary)]">
              <Activity className="w-3.5 h-3.5" />
              <span>TTS 语音底座</span>
            </div>
            <span
              className={`inline-flex items-center gap-1.5 px-2 py-0.5 text-[11px] font-medium rounded-full border ${ttsTone.badge}`}
            >
              <span className={`w-1.5 h-1.5 rounded-full ${ttsTone.dot}`} />
              {providerLabel}
            </span>
          </div>

          <div>
            <div className="text-sm font-semibold font-mono truncate">
              {boundProvider?.id ||
                status?.provider_status?.bound_id ||
                "session_default"}
            </div>
            <div className="text-[11px] text-[var(--text-muted)] truncate mt-0.5">
              {boundProvider?.model
                ? `${boundProvider.type || "tts"} · ${boundProvider.model}`
                : providerDetail}
            </div>
          </div>
        </div>

        {/* Card 3: ffmpeg */}
        <div className="panel-card p-4 flex flex-col justify-between gap-2.5">
          <div className="flex items-center justify-between gap-2">
            <div className="flex items-center gap-2 text-xs font-medium text-[var(--text-secondary)]">
              <Cpu className="w-3.5 h-3.5" />
              <span>ffmpeg 转码引擎</span>
            </div>
            <span
              className={`inline-flex items-center gap-1.5 px-2 py-0.5 text-[11px] font-medium rounded-full border ${ffTone.badge}`}
            >
              <span className={`w-1.5 h-1.5 rounded-full ${ffTone.dot}`} />
              {ffmpegLabel}
            </span>
          </div>

          <div>
            <div className="text-sm font-semibold font-mono truncate">
              {status?.config?.enable_transcode_ogg ? "OGG / libopus" : "直发原始音频"}
            </div>
            <div
              className="text-[11px] text-[var(--text-muted)] truncate mt-0.5 font-mono"
              title={ffmpegDetail}
            >
              {ffmpegDetail}
            </div>
          </div>
        </div>

        {/* Card 4: Temp Storage */}
        <div className="panel-card p-4 flex flex-col justify-between gap-2.5">
          <div className="flex items-center justify-between gap-2">
            <div className="flex items-center gap-2 text-xs font-medium text-[var(--text-secondary)]">
              <HardDrive className="w-3.5 h-3.5" />
              <span>临时存储健康度</span>
            </div>
            <span
              className={`inline-flex items-center gap-1.5 px-2 py-0.5 text-[11px] font-medium rounded-full border ${tmpTone.badge}`}
            >
              <span className={`w-1.5 h-1.5 rounded-full ${tmpTone.dot}`} />
              {tempLabel}
            </span>
          </div>

          <div>
            <div className="text-sm font-semibold font-mono">
              残留文件 {leftover} 个
            </div>
            <div
              className="text-[11px] text-[var(--text-muted)] truncate mt-0.5 font-mono"
              title={tempDetail}
            >
              {tempDetail}
            </div>
          </div>
        </div>
      </div>
    </section>
  );
}
