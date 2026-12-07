import { useEffect, useId, useRef, useState } from "react";
import {
  AlertTriangle,
  ChevronDown,
  ChevronUp,
  Clock,
  CopyCheck,
  Download,
  Loader2,
  Pause,
  Play,
  RefreshCw,
  Send,
  Star,
  Trash2,
  Volume2,
} from "lucide-react";
import type { ArchiveStats, HistoryRecord } from "../types";

const AUDIO_PLAY_EVENT = "active-voice:audio-play";

export type HistoryFilter = "all" | "starred" | "failed";

export interface CachedHistoryAudio {
  url: string;
  filename: string;
  mimeType: string;
  byteSize: number;
}

interface HistoryLedgerProps {
  records: HistoryRecord[];
  archiveStats: ArchiveStats | null;
  filter: HistoryFilter;
  loading: boolean;
  clearing: boolean;
  audioCache: Record<string, CachedHistoryAudio>;
  loadingAudioId: string | null;
  activeAudioId: string | null;
  downloadingAudioId: string | null;
  starringId: string | null;
  deletingId: string | null;
  resendingId: string | null;
  defaultTargetUmo: string;
  onFilterChange: (next: HistoryFilter) => void;
  onRefresh: () => void;
  onClear: () => void;
  onToggleAudio: (rec: HistoryRecord) => void;
  onDownloadAudio: (rec: HistoryRecord) => void;
  onResendAudio: (rec: HistoryRecord) => void;
  onReuseText: (rec: HistoryRecord) => void;
  onToggleStar: (rec: HistoryRecord) => void;
  onDeleteRecord: (rec: HistoryRecord) => void;
}

function formatTime(iso: string): string {
  if (!iso) return "--:--:--";
  const dt = new Date(iso);
  if (Number.isNaN(dt.getTime())) return iso;
  return dt.toLocaleString("zh-CN", {
    month: "2-digit",
    day: "2-digit",
    hour: "2-digit",
    minute: "2-digit",
    second: "2-digit",
    hour12: false,
  });
}

function formatSeconds(sec: number): string {
  if (!Number.isFinite(sec) || sec < 0) return "0:00";
  const m = Math.floor(sec / 60);
  const s = Math.floor(sec % 60);
  return `${m}:${s.toString().padStart(2, "0")}`;
}

function formatSize(bytes: number): string {
  if (!bytes || bytes <= 0) return "";
  if (bytes < 1024) return `${bytes} B`;
  if (bytes < 1024 * 1024) return `${Math.max(1, Math.round(bytes / 1024))} KB`;
  return `${(bytes / (1024 * 1024)).toFixed(1)} MB`;
}

function statusMeta(status: string): { label: string; cls: string } {
  if (status === "success") {
    return {
      label: "成功",
      cls: "bg-emerald-500/10 text-emerald-600 dark:text-emerald-400 border-emerald-500/20",
    };
  }
  if (status === "blocked") {
    return {
      label: "已拦截",
      cls: "bg-amber-500/10 text-amber-600 dark:text-amber-400 border-amber-500/20",
    };
  }
  return {
    label: "失败",
    cls: "bg-rose-500/10 text-rose-600 dark:text-rose-400 border-rose-500/20",
  };
}

function InlineRecordPlayer({ src }: { src: string }) {
  const playerId = useId();
  const audioRef = useRef<HTMLAudioElement | null>(null);
  const [playing, setPlaying] = useState(false);
  const [currentTime, setCurrentTime] = useState(0);
  const [duration, setDuration] = useState(0);
  const [playError, setPlayError] = useState("");

  useEffect(() => {
    const onOtherPlay = (ev: Event) => {
      const detail = (ev as CustomEvent<string>).detail;
      if (detail !== playerId && audioRef.current && !audioRef.current.paused) {
        audioRef.current.pause();
        setPlaying(false);
      }
    };
    window.addEventListener(AUDIO_PLAY_EVENT, onOtherPlay);
    return () => window.removeEventListener(AUDIO_PLAY_EVENT, onOtherPlay);
  }, [playerId]);

  useEffect(() => {
    const el = audioRef.current;
    setCurrentTime(0);
    setDuration(0);
    setPlayError("");
    if (!el) return;
    el.load();
    window.dispatchEvent(new CustomEvent(AUDIO_PLAY_EVENT, { detail: playerId }));
    el.play()
      .then(() => setPlaying(true))
      .catch(() => {
        setPlaying(false);
        setPlayError("当前浏览器不支持直接播放此格式（如 iOS Safari 播放 OGG），请点击「下载」或「重发」。");
      });
  }, [src, playerId]);

  const togglePlay = async () => {
    const el = audioRef.current;
    if (!el) return;
    if (el.paused) {
      setPlayError("");
      window.dispatchEvent(new CustomEvent(AUDIO_PLAY_EVENT, { detail: playerId }));
      try {
        await el.play();
        setPlaying(true);
      } catch {
        setPlaying(false);
        setPlayError("当前浏览器不支持直接播放此格式（如 iOS Safari 播放 OGG），请点击「下载」或「重发」。");
      }
    } else {
      el.pause();
      setPlaying(false);
    }
  };

  return (
    <div className="space-y-1.5">
      <div className="rounded-lg px-2.5 py-2 bg-[var(--bg-card)] border border-[var(--border-hairline)] flex items-center gap-2.5">
        <audio
          ref={audioRef}
          src={src}
          preload="metadata"
          onLoadedMetadata={(e) => setDuration(e.currentTarget.duration || 0)}
          onTimeUpdate={(e) => setCurrentTime(e.currentTarget.currentTime || 0)}
          onEnded={() => {
            setPlaying(false);
            setCurrentTime(0);
          }}
          onPause={() => setPlaying(false)}
          onPlay={() => {
            setPlayError("");
            window.dispatchEvent(new CustomEvent(AUDIO_PLAY_EVENT, { detail: playerId }));
            setPlaying(true);
          }}
          onError={() => {
            setPlaying(false);
            setPlayError("当前浏览器无法解码该音频，请点击「下载」或「重发」。");
          }}
        />

        <button
          type="button"
          onClick={togglePlay}
          aria-label={playing ? "暂停播放" : "播放语音"}
          className="min-h-[34px] min-w-[34px] rounded-lg btn-accent flex items-center justify-center shrink-0"
        >
          {playing ? <Pause className="w-3.5 h-3.5" /> : <Play className="w-3.5 h-3.5 ml-0.5" />}
        </button>

        <input
          type="range"
          min={0}
          max={duration > 0 ? duration : 1}
          step={0.05}
          value={Math.min(currentTime, duration || 1)}
          onChange={(e) => {
            const val = Number(e.target.value);
            if (audioRef.current) {
              audioRef.current.currentTime = val;
            }
            setCurrentTime(val);
          }}
          className="flex-1 h-1.5 rounded-lg appearance-none cursor-pointer accent-[var(--accent)] bg-[var(--border-strong)]"
        />

        <span className="font-mono text-[11px] text-[var(--text-muted)] shrink-0">
          {formatSeconds(currentTime)} / {formatSeconds(duration)}
        </span>
      </div>

      {playError && (
        <div className="flex items-center gap-1.5 text-[11px] text-amber-600 dark:text-amber-400 bg-amber-500/10 border border-amber-500/20 rounded-lg px-2 py-1">
          <AlertTriangle className="w-3 h-3 shrink-0" />
          <span>{playError}</span>
        </div>
      )}
    </div>
  );
}

export function HistoryLedger({
  records,
  archiveStats,
  filter,
  loading,
  clearing,
  audioCache,
  loadingAudioId,
  activeAudioId,
  downloadingAudioId,
  starringId,
  deletingId,
  resendingId,
  defaultTargetUmo,
  onFilterChange,
  onRefresh,
  onClear,
  onToggleAudio,
  onDownloadAudio,
  onResendAudio,
  onReuseText,
  onToggleStar,
  onDeleteRecord,
}: HistoryLedgerProps) {
  const [confirmClear, setConfirmClear] = useState(false);
  const [expandedIds, setExpandedIds] = useState<Record<string, boolean>>({});

  const toggleExpand = (id: string) => {
    setExpandedIds((prev) => ({ ...prev, [id]: !prev[id] }));
  };

  const archiveSummary =
    archiveStats && archiveStats.file_count > 0
      ? ` · 已存语音 ${archiveStats.file_count} 条 (${formatSize(archiveStats.total_bytes)})`
      : "";

  return (
    <section className="panel-card p-4 sm:p-5 flex flex-col gap-3.5 h-full">
      <div className="flex items-center justify-between gap-2">
        <div>
          <h2 className="text-sm sm:text-base font-semibold">最近发送账本</h2>
          <p className="text-xs text-[var(--text-secondary)] mt-0.5">
            保留最近 30 条合成与投递记录{archiveSummary}
          </p>
        </div>

        <div className="flex items-center gap-1.5">
          <button
            type="button"
            onClick={onRefresh}
            disabled={loading}
            aria-label="刷新账本"
            className="min-h-[38px] min-w-[38px] rounded-lg panel-subtle flex items-center justify-center text-[var(--text-secondary)] hover:text-[var(--text-primary)] transition"
          >
            <RefreshCw className={`w-3.5 h-3.5 ${loading ? "animate-spin" : ""}`} />
          </button>

          {!confirmClear ? (
            <button
              type="button"
              onClick={() => setConfirmClear(true)}
              disabled={records.length === 0 || clearing}
              className="min-h-[38px] px-2.5 rounded-lg panel-subtle text-xs text-[var(--text-secondary)] hover:text-rose-500 flex items-center gap-1 transition disabled:opacity-45"
            >
              <Trash2 className="w-3.5 h-3.5" />
              <span>清空</span>
            </button>
          ) : (
            <div className="flex items-center gap-1">
              <button
                type="button"
                disabled={clearing}
                onClick={() => {
                  setConfirmClear(false);
                  onClear();
                }}
                className="min-h-[38px] px-2.5 rounded-lg bg-rose-500 text-white text-xs font-medium"
                title="清空非收藏记录并保留星标语音"
              >
                确认清空(留收藏)
              </button>
              <button
                type="button"
                onClick={() => setConfirmClear(false)}
                className="min-h-[38px] px-2 rounded-lg panel-subtle text-xs text-[var(--text-secondary)]"
              >
                取消
              </button>
            </div>
          )}
        </div>
      </div>

      {/* Filter pills */}
      <div className="flex flex-wrap items-center gap-1.5">
        <button
          type="button"
          onClick={() => onFilterChange("all")}
          className={`min-h-[36px] px-3 rounded-lg text-xs font-medium transition ${
            filter === "all"
              ? "btn-accent"
              : "panel-subtle text-[var(--text-secondary)]"
          }`}
        >
          全部记录
        </button>
        <button
          type="button"
          onClick={() => onFilterChange("starred")}
          className={`min-h-[36px] px-3 rounded-lg text-xs font-medium inline-flex items-center gap-1 transition ${
            filter === "starred"
              ? "btn-accent"
              : "panel-subtle text-[var(--text-secondary)]"
          }`}
        >
          <Star className="w-3 h-3" />
          <span>已收藏</span>
        </button>
        <button
          type="button"
          onClick={() => onFilterChange("failed")}
          className={`min-h-[36px] px-3 rounded-lg text-xs font-medium transition ${
            filter === "failed"
              ? "btn-accent"
              : "panel-subtle text-[var(--text-secondary)]"
          }`}
        >
          仅看失败 / 拦截
        </button>
      </div>

      {/* Records list */}
      {records.length === 0 ? (
        <div className="panel-subtle rounded-xl py-10 px-4 text-center space-y-1.5">
          <Clock className="w-5 h-5 mx-auto text-[var(--text-muted)]" />
          <div className="text-xs font-medium text-[var(--text-secondary)]">
            {filter === "starred"
              ? "暂无星标收藏记录"
              : filter === "failed"
              ? "暂无失败或拦截记录"
              : "还没有语音发送记录"}
          </div>
          <div className="text-[11px] text-[var(--text-muted)]">
            可以在左侧输入台词点击「测发到 TG」，或直接在聊天中让 AI 开口说话
          </div>
        </div>
      ) : (
        <div className="space-y-2.5 lg:max-h-[760px] lg:overflow-y-auto pr-0.5">
          {records.map((rec) => {
            const meta = statusMeta(rec.status);
            const sourceLabel =
              rec.source === "panel_test_send"
                ? "面板测发"
                : rec.source === "panel_resend"
                ? "面板重发"
                : "AI 工具";
            const isResending = resendingId === rec.id;
            const canResend = Boolean(rec.has_audio && (rec.umo || defaultTargetUmo.trim()));
            const canExpand = Boolean(
              rec.full_text && rec.full_text.length > (rec.text_preview || "").length
            );
            const expanded = Boolean(expandedIds[rec.id]);
            const displayText =
              expanded && rec.full_text
                ? rec.full_text
                : rec.text_preview || rec.full_text || "（空文本）";
            const cachedAudio = audioCache[rec.id];
            const isLoadingAudio = loadingAudioId === rec.id;
            const isActivePlayer = activeAudioId === rec.id && Boolean(cachedAudio);
            const isDownloading = downloadingAudioId === rec.id;
            const sizeLabel = rec.audio_size_bytes
              ? formatSize(rec.audio_size_bytes)
              : "";
            const durationLabel =
              typeof rec.audio_duration_sec === "number" && rec.audio_duration_sec > 0
                ? `${rec.audio_duration_sec}s`
                : "";

            return (
              <article
                key={rec.id}
                className="panel-subtle rounded-xl p-3 space-y-2 border border-[var(--border-hairline)]"
              >
                <div className="flex items-center justify-between gap-2">
                  <div className="flex items-center gap-1.5 min-w-0">
                    <span
                      className={`inline-flex items-center px-2 py-0.5 text-[11px] font-medium rounded-full border shrink-0 ${meta.cls}`}
                    >
                      {meta.label}
                    </span>
                    <span className="px-1.5 py-0.5 rounded text-[11px] bg-[var(--bg-card)] border border-[var(--border-hairline)] text-[var(--text-secondary)] shrink-0">
                      {sourceLabel}
                    </span>
                    <span className="font-mono text-[11px] text-[var(--text-muted)] truncate">
                      {formatTime(rec.timestamp)}
                    </span>
                  </div>

                  <div className="flex items-center gap-1.5 shrink-0">
                    <span className="font-mono text-[11px] text-[var(--text-secondary)]">
                      {rec.duration_ms} ms
                    </span>
                    <button
                      type="button"
                      onClick={() => onToggleStar(rec)}
                      disabled={starringId === rec.id}
                      aria-label={rec.starred ? "取消星标" : "星标收藏"}
                      title={rec.starred ? "已收藏（清空时保留）" : "星标收藏（永久保留）"}
                      className={`p-1 rounded-md transition ${
                        rec.starred
                          ? "text-amber-500"
                          : "text-[var(--text-muted)] hover:text-amber-500"
                      }`}
                    >
                      <Star className={`w-3.5 h-3.5 ${rec.starred ? "fill-amber-500" : ""}`} />
                    </button>
                    <button
                      type="button"
                      onClick={() => onDeleteRecord(rec)}
                      disabled={deletingId === rec.id}
                      aria-label="删除此记录"
                      title="删除此记录与存档语音"
                      className="p-1 rounded-md text-[var(--text-muted)] hover:text-rose-500 transition"
                    >
                      <Trash2 className="w-3.5 h-3.5" />
                    </button>
                  </div>
                </div>

                <div className="space-y-1">
                  <p className="text-xs leading-relaxed text-[var(--text-primary)] break-words">
                    {displayText}
                  </p>
                  {canExpand && (
                    <button
                      type="button"
                      onClick={() => toggleExpand(rec.id)}
                      className="inline-flex items-center gap-0.5 text-[11px] font-medium text-[var(--text-secondary)] hover:text-[var(--text-primary)]"
                    >
                      {expanded ? (
                        <>
                          <ChevronUp className="w-3 h-3" />
                          <span>收起全文</span>
                        </>
                      ) : (
                        <>
                          <ChevronDown className="w-3 h-3" />
                          <span>展开全文 ({rec.text_length} 字)</span>
                        </>
                      )}
                    </button>
                  )}
                </div>

                {rec.has_audio && (
                  <div className="space-y-2 pt-0.5">
                    <div className="flex flex-wrap items-center gap-1.5">
                      <button
                        type="button"
                        onClick={() => onToggleAudio(rec)}
                        disabled={isLoadingAudio}
                        className={`min-h-[34px] px-2.5 rounded-lg text-[11px] font-medium inline-flex items-center gap-1.5 border transition ${
                          isActivePlayer
                            ? "btn-accent border-transparent"
                            : "bg-[var(--bg-card)] border-[var(--border-hairline)] hover:border-[var(--accent)] text-[var(--text-primary)]"
                        }`}
                      >
                        {isLoadingAudio ? (
                          <Loader2 className="w-3.5 h-3.5 animate-spin" />
                        ) : (
                          <Volume2 className="w-3.5 h-3.5" />
                        )}
                        <span>
                          {isLoadingAudio
                            ? "加载语音..."
                            : isActivePlayer
                            ? "收起播放"
                            : "播放语音"}
                        </span>
                        {(durationLabel || sizeLabel) && (
                          <span className="font-mono opacity-80">
                            {[durationLabel, sizeLabel].filter(Boolean).join(" · ")}
                          </span>
                        )}
                      </button>

                      <button
                        type="button"
                        onClick={() => onDownloadAudio(rec)}
                        disabled={isDownloading}
                        aria-label="下载语音文件"
                        className="min-h-[34px] px-2.5 rounded-lg text-[11px] font-medium inline-flex items-center gap-1 bg-[var(--bg-card)] border border-[var(--border-hairline)] hover:border-[var(--border-strong)] text-[var(--text-secondary)] hover:text-[var(--text-primary)] transition"
                      >
                        {isDownloading ? (
                          <Loader2 className="w-3 h-3 animate-spin" />
                        ) : (
                          <Download className="w-3 h-3" />
                        )}
                        <span>下载</span>
                      </button>

                      {canResend && (
                        <button
                          type="button"
                          onClick={() => onResendAudio(rec)}
                          disabled={isResending}
                          aria-label="重发存档语音到 Telegram"
                          title="直接重发存档语音（不消耗 TTS 额度）"
                          className="min-h-[34px] px-2.5 rounded-lg text-[11px] font-medium inline-flex items-center gap-1 bg-[var(--bg-card)] border border-[var(--border-hairline)] hover:border-[var(--accent)] text-[var(--text-secondary)] hover:text-[var(--text-primary)] transition disabled:opacity-50"
                        >
                          {isResending ? (
                            <Loader2 className="w-3 h-3 animate-spin" />
                          ) : (
                            <Send className="w-3 h-3" />
                          )}
                          <span>{isResending ? "重发中..." : "重发"}</span>
                        </button>
                      )}

                      {(rec.full_text || rec.text_preview) && (
                        <button
                          type="button"
                          onClick={() => onReuseText(rec)}
                          aria-label="回填台词到工作台"
                          title="回填台词到左侧工作台"
                          className="min-h-[34px] px-2.5 rounded-lg text-[11px] font-medium inline-flex items-center gap-1 bg-[var(--bg-card)] border border-[var(--border-hairline)] hover:border-[var(--border-strong)] text-[var(--text-secondary)] hover:text-[var(--text-primary)] transition"
                        >
                          <CopyCheck className="w-3 h-3" />
                          <span>填入</span>
                        </button>
                      )}
                    </div>

                    {isActivePlayer && cachedAudio && (
                      <InlineRecordPlayer src={cachedAudio.url} />
                    )}
                  </div>
                )}

                {!rec.has_audio && (rec.full_text || rec.text_preview) && (
                  <div>
                    <button
                      type="button"
                      onClick={() => onReuseText(rec)}
                      aria-label="回填台词到工作台"
                      className="min-h-[30px] px-2 rounded-lg text-[11px] font-medium inline-flex items-center gap-1 bg-[var(--bg-card)] border border-[var(--border-hairline)] hover:border-[var(--border-strong)] text-[var(--text-secondary)] hover:text-[var(--text-primary)] transition"
                    >
                      <CopyCheck className="w-3 h-3" />
                      <span>填入工作台</span>
                    </button>
                  </div>
                )}

                <div className="flex flex-wrap items-center gap-x-2.5 gap-y-1 text-[11px] font-mono text-[var(--text-muted)]">
                  <span>{rec.provider_id || "default"}</span>
                  {rec.audio_format && <span>{rec.audio_format.toUpperCase()}</span>}
                  {rec.tts_ms > 0 && <span>TTS {rec.tts_ms}ms</span>}
                  {rec.transcode_ms > 0 && <span>转码 {rec.transcode_ms}ms</span>}
                  {rec.send_ms > 0 && <span>发送 {rec.send_ms}ms</span>}
                </div>

                {rec.emotion_tags && rec.emotion_tags.length > 0 && (
                  <div className="flex flex-wrap items-center gap-1">
                    {rec.emotion_tags.map((tag, idx) => {
                      const isPaired = tag.startsWith("<") && tag.endsWith(">");
                      return (
                        <span
                          key={`${rec.id}-${tag}-${idx}`}
                          className={`px-1.5 py-0.5 rounded font-mono text-[10px] ${
                            isPaired
                              ? "bg-emerald-500/12 text-emerald-600 dark:text-emerald-400"
                              : ""
                          }`}
                          style={
                            isPaired
                              ? undefined
                              : {
                                  backgroundColor: "rgb(var(--accent-rgb) / 0.12)",
                                  color: "var(--accent)",
                                }
                          }
                        >
                          {isPaired ? tag : `[${tag}]`}
                        </span>
                      );
                    })}
                  </div>
                )}

                {(rec.error_code || rec.error_message) && (
                  <div
                    className={`text-[11px] rounded-lg px-2.5 py-1.5 break-words border ${
                      rec.status === "success"
                        ? "text-amber-600 dark:text-amber-400 bg-amber-500/10 border-amber-500/20"
                        : "text-rose-500 bg-rose-500/10 border-rose-500/20"
                    }`}
                  >
                    <span className="font-mono font-semibold mr-1.5">
                      {rec.error_code}
                    </span>
                    <span>{rec.error_message}</span>
                  </div>
                )}
              </article>
            );
          })}
        </div>
      )}
    </section>
  );
}
