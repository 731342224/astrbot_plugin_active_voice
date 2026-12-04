import { Headphones, Send, Sparkles } from "lucide-react";
import type { CleanPreviewResponse, RecentSession } from "../types";
import { AudioPlayer } from "./AudioPlayer";

interface PreviewAudioState {
  url: string;
  format: string;
  byteSize: number;
  ttsMs: number;
  providerId: string;
}

interface WorkbenchCardProps {
  draftText: string;
  onDraftTextChange: (next: string) => void;
  preview: CleanPreviewResponse | null;
  previewLoading: boolean;
  targetUmo: string;
  onTargetUmoChange: (next: string) => void;
  recentSessions: RecentSession[];
  synthesizing: boolean;
  sending: boolean;
  previewAudio: PreviewAudioState | null;
  onSynthesize: () => void;
  onTestSend: () => void;
}

const SAMPLE_SCRIPTS = [
  {
    label: "晚安情绪示例",
    text: "（轻声叹气）*揉揉眼睛* 今天辛苦啦，早点盖好被子睡吧，**晚安**～ https://example.com",
  },
  {
    label: "撒娇互动示例",
    text: "哼，才不是特意等你的呢（小声嘟囔），不过你终于来找我说话啦。",
  },
];

export function WorkbenchCard({
  draftText,
  onDraftTextChange,
  preview,
  previewLoading,
  targetUmo,
  onTargetUmoChange,
  recentSessions,
  synthesizing,
  sending,
  previewAudio,
  onSynthesize,
  onTestSend,
}: WorkbenchCardProps) {
  const maxLen = preview?.max_length ?? 180;
  const cleanLen = preview?.cleaned_length ?? 0;
  const ratio = Math.min(100, Math.round((cleanLen / Math.max(1, maxLen)) * 100));
  const exceeds = Boolean(preview?.exceeds_limit);
  const nearLimit = !exceeds && ratio >= 85;

  const progressColor = exceeds
    ? "bg-rose-500"
    : nearLimit
    ? "bg-amber-500"
    : "bg-emerald-500";

  return (
    <section className="panel-card p-4 sm:p-5 space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div>
          <h2 className="text-sm sm:text-base font-semibold">台词清洗预览与双测工作台</h2>
          <p className="text-xs text-[var(--text-secondary)] mt-0.5">
            输入带动作描写或 Markdown 的台词，实时核对清洗结果并试听或测发到 Telegram
          </p>
        </div>

        <div className="flex flex-wrap items-center gap-1.5">
          {SAMPLE_SCRIPTS.map((sample) => (
            <button
              key={sample.label}
              type="button"
              onClick={() => onDraftTextChange(sample.text)}
              className="px-2.5 py-1 rounded-lg text-[11px] font-medium panel-subtle text-[var(--text-secondary)] hover:text-[var(--text-primary)] transition"
            >
              {sample.label}
            </button>
          ))}
        </div>
      </div>

      {/* Textarea */}
      <div className="space-y-1.5">
        <textarea
          rows={3}
          value={draftText}
          onChange={(e) => onDraftTextChange(e.target.value)}
          placeholder="输入待朗读台词，例如：（轻笑）今天也辛苦啦，早点休息哦，晚安。"
          className="w-full rounded-xl px-3.5 py-2.5 text-sm input-surface resize-y min-h-[88px]"
        />
      </div>

      {/* Live Clean Preview */}
      <div className="panel-subtle rounded-xl p-3 space-y-2">
        <div className="flex items-center justify-between gap-2 text-xs">
          <span className="flex items-center gap-1.5 font-medium text-[var(--text-secondary)]">
            <Sparkles className="w-3.5 h-3.5" style={{ color: "var(--accent)" }} />
            <span>清洗后纯口语预览</span>
            {previewLoading && (
              <span className="text-[11px] text-[var(--text-muted)]">更新中...</span>
            )}
          </span>
          <span
            className={`font-mono text-[11px] font-medium ${
              exceeds
                ? "text-rose-500"
                : nearLimit
                ? "text-amber-500"
                : "text-[var(--text-secondary)]"
            }`}
          >
            {cleanLen} / {maxLen} 字
          </span>
        </div>

        <div className="h-1.5 w-full rounded-full bg-[var(--bg-elevated)] overflow-hidden">
          <div
            className={`h-full transition-all duration-200 ${progressColor}`}
            style={{ width: `${ratio}%` }}
          />
        </div>

        <p className="text-sm leading-relaxed text-[var(--text-primary)] min-h-[22px] break-words">
          {preview?.cleaned_text ? (
            preview.cleaned_text
          ) : (
            <span className="text-[var(--text-muted)] text-xs">
              清洗后的口语台词将在此处实时显示…
            </span>
          )}
        </p>
      </div>

      {/* Target session selector */}
      <div className="grid grid-cols-1 sm:grid-cols-2 gap-2.5">
        <div className="space-y-1">
          <label className="block text-[11px] font-medium text-[var(--text-secondary)]">
            快速选择最近活跃会话
          </label>
          <select
            value={
              recentSessions.some((s) => s.umo === targetUmo) ? targetUmo : ""
            }
            onChange={(e) => {
              if (e.target.value) onTargetUmoChange(e.target.value);
            }}
            className="w-full min-h-[44px] rounded-xl px-3 text-xs input-surface"
          >
            <option value="">
              {recentSessions.length > 0
                ? "从最近会话中选择..."
                : "暂无活跃会话记录（可右侧手动输入 UMO）"}
            </option>
            {recentSessions.map((session) => (
              <option key={session.umo} value={session.umo}>
                [{session.platform || "unknown"}] {session.label}
              </option>
            ))}
          </select>
        </div>

        <div className="space-y-1">
          <label className="block text-[11px] font-medium text-[var(--text-secondary)]">
            目标会话 UMO（测发到 TG 时必填）
          </label>
          <input
            type="text"
            value={targetUmo}
            onChange={(e) => onTargetUmoChange(e.target.value)}
            placeholder="例如 telegram:FriendMessage:123456"
            className="w-full min-h-[44px] rounded-xl px-3 text-xs font-mono input-surface"
          />
        </div>
      </div>

      {/* Action buttons (>= 44px height; equal 2-col on mobile) */}
      <div className="grid grid-cols-2 sm:flex sm:items-center gap-2.5">
        <button
          type="button"
          onClick={onSynthesize}
          disabled={synthesizing || sending || !preview?.cleaned_text || exceeds}
          className="min-h-[44px] px-4 rounded-xl panel-subtle border border-[var(--border-strong)] hover:border-[var(--accent)] text-xs sm:text-sm font-medium flex items-center justify-center gap-2 transition disabled:opacity-50 disabled:cursor-not-allowed"
        >
          <Headphones className="w-4 h-4" />
          <span>{synthesizing ? "合成中..." : "网页试听"}</span>
        </button>

        <button
          type="button"
          onClick={onTestSend}
          disabled={
            sending ||
            synthesizing ||
            !preview?.cleaned_text ||
            exceeds ||
            !targetUmo.trim()
          }
          className="min-h-[44px] px-5 rounded-xl btn-accent text-xs sm:text-sm font-medium flex items-center justify-center gap-2"
        >
          <Send className="w-4 h-4" />
          <span>{sending ? "发送中..." : "测发到 TG"}</span>
        </button>
      </div>

      {previewAudio && (
        <AudioPlayer
          src={previewAudio.url}
          formatLabel={previewAudio.format}
          byteSize={previewAudio.byteSize}
          ttsMs={previewAudio.ttsMs}
          providerId={previewAudio.providerId}
        />
      )}
    </section>
  );
}
