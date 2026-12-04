import { useState } from "react";
import { Clock, RefreshCw, Trash2 } from "lucide-react";
import type { HistoryRecord } from "../types";

interface HistoryLedgerProps {
  records: HistoryRecord[];
  filter: "all" | "failed";
  loading: boolean;
  clearing: boolean;
  onFilterChange: (next: "all" | "failed") => void;
  onRefresh: () => void;
  onClear: () => void;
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

export function HistoryLedger({
  records,
  filter,
  loading,
  clearing,
  onFilterChange,
  onRefresh,
  onClear,
}: HistoryLedgerProps) {
  const [confirmClear, setConfirmClear] = useState(false);

  return (
    <section className="panel-card p-4 sm:p-5 flex flex-col gap-3.5 h-full">
      <div className="flex items-center justify-between gap-2">
        <div>
          <h2 className="text-sm sm:text-base font-semibold">最近发送账本</h2>
          <p className="text-xs text-[var(--text-secondary)] mt-0.5">
            保留最近 30 条合成与投递记录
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
              >
                确认清空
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
      <div className="flex items-center gap-1.5">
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
            {filter === "failed" ? "暂无失败或拦截记录" : "还没有语音发送记录"}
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
              rec.source === "panel_test_send" ? "面板测发" : "AI 工具";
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

                  <span className="font-mono text-[11px] text-[var(--text-secondary)] shrink-0">
                    {rec.duration_ms} ms
                  </span>
                </div>

                <p className="text-xs leading-relaxed text-[var(--text-primary)] break-words">
                  {rec.text_preview || "（空文本）"}
                </p>

                <div className="flex flex-wrap items-center gap-x-2.5 gap-y-1 text-[11px] font-mono text-[var(--text-muted)]">
                  <span>{rec.provider_id || "default"}</span>
                  {rec.audio_format && <span>{rec.audio_format.toUpperCase()}</span>}
                  {rec.tts_ms > 0 && <span>TTS {rec.tts_ms}ms</span>}
                  {rec.transcode_ms > 0 && <span>转码 {rec.transcode_ms}ms</span>}
                  {rec.send_ms > 0 && <span>发送 {rec.send_ms}ms</span>}
                </div>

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
