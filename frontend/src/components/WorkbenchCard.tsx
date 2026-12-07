import { useRef, type ReactNode } from "react";
import { AlertTriangle, Headphones, Send, Sparkles } from "lucide-react";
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
  allowEmotionTags: boolean;
  configDirty: boolean;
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
    label: "S3 自由+成对示例",
    text: "[轻柔安抚] （轻声叹气）今天辛苦啦，<whisper>乖，早点闭眼睡吧</whisper>，**晚安**～ https://example.com",
  },
  {
    label: "撒娇互动示例",
    text: "[shy] 哼，才不是特意等你的呢（小声嘟囔），[chuckling] 不过你<slow>终于来找我说话</slow>啦。",
  },
];

const QUICK_EMOTION_CHIPS = [
  { tag: "soft tone", label: "轻柔" },
  { tag: "whispering", label: "耳语" },
  { tag: "happy", label: "开心" },
  { tag: "chuckling", label: "轻笑" },
  { tag: "sighing", label: "轻叹" },
  { tag: "shy", label: "害羞" },
  { tag: "excited", label: "兴奋" },
  { tag: "sad", label: "低落" },
  { tag: "pause", label: "停顿" },
];

const QUICK_PAIRED_CHIPS = [
  { tag: "whisper", label: "耳语" },
  { tag: "soft", label: "轻柔" },
  { tag: "slow", label: "放慢" },
  { tag: "fast", label: "加快" },
  { tag: "emphasis", label: "强调" },
  { tag: "stress", label: "重读" },
  { tag: "forceful", label: "有力" },
];

const HIGHLIGHT_TOKEN_RE =
  /(<(whisper|soft|emphasis|stress|forceful|slow|fast)>([^<>]+?)<\/\2>|\[[^\[\]]+\])/gi;
const BRACKET_ONLY_RE = /(\[[^\[\]]+\])/g;

function renderBracketHighlight(text: string, keyPrefix: string): ReactNode {
  const parts = text.split(BRACKET_ONLY_RE);
  return parts.map((part, idx) => {
    if (part.startsWith("[") && part.endsWith("]") && part.length > 2) {
      return (
        <span
          key={`${keyPrefix}-emo-${idx}`}
          className="inline-flex items-center mx-0.5 px-1.5 py-0.5 rounded-md font-mono text-[11px] font-medium align-baseline"
          style={{
            backgroundColor: "rgb(var(--accent-rgb) / 0.14)",
            color: "var(--accent)",
          }}
        >
          {part}
        </span>
      );
    }
    return <span key={`${keyPrefix}-txt-${idx}`}>{part}</span>;
  });
}

function renderHighlightedPreview(cleanedText: string): ReactNode {
  const nodes: ReactNode[] = [];
  let lastIndex = 0;
  let seq = 0;
  HIGHLIGHT_TOKEN_RE.lastIndex = 0;

  let match: RegExpExecArray | null;
  while ((match = HIGHLIGHT_TOKEN_RE.exec(cleanedText)) !== null) {
    if (match.index > lastIndex) {
      nodes.push(
        <span key={`plain-${seq++}`}>
          {cleanedText.slice(lastIndex, match.index)}
        </span>
      );
    }
    const full = match[0];
    const pairedTag = match[2];
    const pairedInner = match[3];
    if (pairedTag && pairedInner !== undefined) {
      const tagLower = pairedTag.toLowerCase();
      nodes.push(
        <span
          key={`paired-${seq++}`}
          className="inline rounded px-1 py-0.5 mx-0.5 bg-emerald-500/[0.08] border border-emerald-500/20"
        >
          <span className="font-mono text-[11px] font-semibold text-emerald-600 dark:text-emerald-400">
            &lt;{tagLower}&gt;
          </span>
          {renderBracketHighlight(pairedInner, `inner-${seq}`)}
          <span className="font-mono text-[11px] font-semibold text-emerald-600 dark:text-emerald-400">
            &lt;/{tagLower}&gt;
          </span>
        </span>
      );
    } else if (full.startsWith("[") && full.endsWith("]") && full.length > 2) {
      nodes.push(
        <span
          key={`bracket-${seq++}`}
          className="inline-flex items-center mx-0.5 px-1.5 py-0.5 rounded-md font-mono text-[11px] font-medium align-baseline"
          style={{
            backgroundColor: "rgb(var(--accent-rgb) / 0.14)",
            color: "var(--accent)",
          }}
        >
          {full}
        </span>
      );
    } else {
      nodes.push(<span key={`raw-${seq++}`}>{full}</span>);
    }
    lastIndex = HIGHLIGHT_TOKEN_RE.lastIndex;
  }

  if (lastIndex < cleanedText.length) {
    nodes.push(
      <span key={`tail-${seq++}`}>{cleanedText.slice(lastIndex)}</span>
    );
  }
  return nodes;
}

export function WorkbenchCard({
  draftText,
  onDraftTextChange,
  preview,
  previewLoading,
  allowEmotionTags,
  configDirty,
  targetUmo,
  onTargetUmoChange,
  recentSessions,
  synthesizing,
  sending,
  previewAudio,
  onSynthesize,
  onTestSend,
}: WorkbenchCardProps) {
  const textareaRef = useRef<HTMLTextAreaElement | null>(null);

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

  const insertEmotionTag = (tag: string) => {
    const token = `[${tag}] `;
    const el = textareaRef.current;
    if (!el) {
      onDraftTextChange(`${token}${draftText}`);
      return;
    }
    const start = el.selectionStart ?? draftText.length;
    const end = el.selectionEnd ?? draftText.length;
    const before = draftText.slice(0, start);
    const after = draftText.slice(end);
    const spacerBefore =
      before.length > 0 && !before.endsWith(" ") && !before.endsWith("\n") ? " " : "";
    const nextValue = `${before}${spacerBefore}${token}${after}`;
    onDraftTextChange(nextValue);

    const nextCaret = before.length + spacerBefore.length + token.length;
    window.requestAnimationFrame(() => {
      el.focus();
      el.setSelectionRange(nextCaret, nextCaret);
    });
  };

  const insertPairedTag = (tag: string) => {
    const open = `<${tag}>`;
    const close = `</${tag}>`;
    const el = textareaRef.current;
    if (!el) {
      onDraftTextChange(`${draftText}${open}${close}`);
      return;
    }
    const start = el.selectionStart ?? draftText.length;
    const end = el.selectionEnd ?? draftText.length;
    const before = draftText.slice(0, start);
    const selected = draftText.slice(start, end);
    const after = draftText.slice(end);
    const nextValue = `${before}${open}${selected}${close}${after}`;
    onDraftTextChange(nextValue);

    const nextStart = before.length + open.length;
    const nextEnd = nextStart + selected.length;
    window.requestAnimationFrame(() => {
      el.focus();
      el.setSelectionRange(nextStart, nextEnd);
    });
  };

  return (
    <section className="panel-card p-4 sm:p-5 space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div>
          <h2 className="text-sm sm:text-base font-semibold">台词清洗预览与双测工作台</h2>
          <p className="text-xs text-[var(--text-secondary)] mt-0.5">
            输入台词与情绪标签，实时核对过滤效果并试听或测发到 Telegram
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

      {/* Quick Emotion Tag Chips */}
      <div className="space-y-2">
        <div className="space-y-1.5">
          <div className="flex items-center justify-between gap-2 text-[11px] text-[var(--text-secondary)]">
            <span>快捷插入 S3-Pro 句级情绪标签（支持任意中英文描述，点击在光标处插入）</span>
            {!allowEmotionTags && (
              <span className="text-amber-500">当前已关闭「允许使用情绪提示词」</span>
            )}
          </div>
          <div className="flex flex-wrap items-center gap-1.5">
            {QUICK_EMOTION_CHIPS.map((chip) => (
              <button
                key={chip.tag}
                type="button"
                onClick={() => insertEmotionTag(chip.tag)}
                className="min-h-[30px] px-2.5 py-1 rounded-lg text-[11px] panel-subtle border border-[var(--border-hairline)] hover:border-[var(--accent)] text-[var(--text-secondary)] hover:text-[var(--text-primary)] flex items-center gap-1 transition active:scale-95"
              >
                <span className="font-mono text-[var(--accent)]">[{chip.tag}]</span>
                <span>{chip.label}</span>
              </button>
            ))}
          </div>
        </div>

        <div className="space-y-1.5">
          <div className="text-[11px] text-[var(--text-secondary)]">
            局部成对标签（选中文字点击即可包裹，仅改变包裹词句的语气/语速）
          </div>
          <div className="flex flex-wrap items-center gap-1.5">
            {QUICK_PAIRED_CHIPS.map((chip) => (
              <button
                key={chip.tag}
                type="button"
                onClick={() => insertPairedTag(chip.tag)}
                className="min-h-[30px] px-2.5 py-1 rounded-lg text-[11px] panel-subtle border border-[var(--border-hairline)] hover:border-emerald-500/60 text-[var(--text-secondary)] hover:text-[var(--text-primary)] flex items-center gap-1 transition active:scale-95"
              >
                <span className="font-mono text-emerald-600 dark:text-emerald-400">
                  &lt;{chip.tag}&gt;
                </span>
                <span>{chip.label}</span>
              </button>
            ))}
          </div>
        </div>
      </div>

      {/* Textarea */}
      <div className="space-y-1.5">
        <textarea
          ref={textareaRef}
          rows={3}
          value={draftText}
          onChange={(e) => onDraftTextChange(e.target.value)}
          placeholder="输入待朗读台词，例如：[轻柔安抚] 今天也辛苦啦，<whisper>早点休息哦，晚安。</whisper>"
          className="w-full rounded-xl px-3.5 py-2.5 text-sm input-surface resize-y min-h-[88px]"
        />
      </div>

      {/* Live Clean Preview */}
      <div className="panel-subtle rounded-xl p-3 space-y-2">
        <div className="flex items-center justify-between gap-2 text-xs">
          <span className="flex items-center gap-1.5 font-medium text-[var(--text-secondary)]">
            <Sparkles className="w-3.5 h-3.5" style={{ color: "var(--accent)" }} />
            <span>合成文本实时预览</span>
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
            纯口语 {cleanLen} / {maxLen} 字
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
            renderHighlightedPreview(preview.cleaned_text)
          ) : (
            <span className="text-[var(--text-muted)] text-xs">
              清洗后的口语台词将在此处实时显示…
            </span>
          )}
        </p>

        {preview?.emotion_tags_blocked_reason && (
          <div className="flex items-center gap-1.5 text-[11px] text-amber-600 dark:text-amber-400 bg-amber-500/10 border border-amber-500/20 rounded-lg px-2.5 py-1.5">
            <AlertTriangle className="w-3.5 h-3.5 shrink-0" />
            <span>{preview.emotion_tags_blocked_reason}</span>
          </div>
        )}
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

      {configDirty && (
        <div className="flex items-center gap-1.5 text-[11px] text-amber-600 dark:text-amber-400 bg-amber-500/10 border border-amber-500/20 rounded-lg px-2.5 py-1.5">
          <AlertTriangle className="w-3.5 h-3.5 shrink-0" />
          <span>检测到下方规则有未保存修改；「测发到 TG」将按当前已保存配置执行。</span>
        </div>
      )}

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
