import { useEffect, useState } from "react";
import { ChevronDown, ChevronRight, Plus, Save, SlidersHorizontal, X } from "lucide-react";
import type {
  PluginConfig,
  RecentSession,
  ScopeMode,
  TriggerMode,
  TtsProviderInfo,
} from "../types";

interface RulesCardProps {
  config: PluginConfig;
  providers: TtsProviderInfo[];
  recentSessions: RecentSession[];
  dirty: boolean;
  saving: boolean;
  onChange: (patch: Partial<PluginConfig>) => void;
  onSave: () => void;
  onReset: () => void;
}

interface NumberFieldProps {
  value: number;
  min: number;
  max: number;
  fallback: number;
  step?: number;
  className?: string;
  onCommit: (next: number) => void;
}

function NumberField({
  value,
  min,
  max,
  fallback,
  step,
  className,
  onCommit,
}: NumberFieldProps) {
  const [focused, setFocused] = useState(false);
  const [text, setText] = useState(() => String(value));

  useEffect(() => {
    if (!focused) {
      setText(String(value));
    }
  }, [value, focused]);

  const commit = (raw: string) => {
    const trimmed = raw.trim();
    if (!trimmed) {
      const clamped = Math.max(min, Math.min(max, fallback));
      setText(String(clamped));
      onCommit(clamped);
      return;
    }
    const parsed = Number(trimmed);
    const clamped = Number.isFinite(parsed)
      ? Math.max(min, Math.min(max, Math.round(parsed)))
      : Math.max(min, Math.min(max, fallback));
    setText(String(clamped));
    onCommit(clamped);
  };

  return (
    <input
      type="number"
      min={min}
      max={max}
      step={step}
      value={focused ? text : String(value)}
      onFocus={() => {
        setFocused(true);
        setText(String(value));
      }}
      onChange={(e) => {
        const next = e.target.value;
        setText(next);
        const parsed = Number(next);
        if (next.trim() !== "" && Number.isFinite(parsed)) {
          const rounded = Math.round(parsed);
          if (rounded >= min && rounded <= max) {
            onCommit(rounded);
          }
        }
      }}
      onBlur={() => {
        setFocused(false);
        commit(text);
      }}
      onKeyDown={(e) => {
        if (e.key === "Enter") {
          commit(text);
        }
      }}
      className={className}
    />
  );
}

interface SwitchRowProps {
  label: string;
  hint: string;
  checked: boolean;
  onChange: (next: boolean) => void;
}

function SwitchRow({ label, hint, checked, onChange }: SwitchRowProps) {
  return (
    <div className="min-h-[48px] flex items-center justify-between gap-3 py-2 border-b border-[var(--border-hairline)] last:border-b-0">
      <div className="min-w-0">
        <div className="text-xs sm:text-sm font-medium">{label}</div>
        <div className="text-[11px] text-[var(--text-muted)] mt-0.5">{hint}</div>
      </div>

      <button
        type="button"
        role="switch"
        aria-checked={checked}
        onClick={() => onChange(!checked)}
        className={`relative inline-flex h-6 w-11 shrink-0 cursor-pointer rounded-full border-2 border-transparent transition-colors duration-200 ${
          checked ? "" : "bg-slate-400/40"
        }`}
        style={checked ? { backgroundColor: "var(--accent)" } : undefined}
      >
        <span
          className={`pointer-events-none inline-block h-5 w-5 transform rounded-full bg-white shadow transition duration-200 ${
            checked ? "translate-x-5" : "translate-x-0"
          }`}
        />
      </button>
    </div>
  );
}

export function RulesCard({
  config,
  providers,
  recentSessions,
  dirty,
  saving,
  onChange,
  onSave,
  onReset,
}: RulesCardProps) {
  const [advancedOpen, setAdvancedOpen] = useState(false);
  const [umoInput, setUmoInput] = useState("");

  const setMode = (mode: TriggerMode) => {
    onChange({ trigger_mode: mode });
  };

  const setScope = (scope: ScopeMode) => {
    onChange({ scope_mode: scope });
  };

  const toggleAllowedUmo = (umo: string) => {
    const target = umo.trim();
    if (!target) return;
    const current = config.allowed_umos || [];
    if (current.includes(target)) {
      onChange({ allowed_umos: current.filter((item) => item !== target) });
    } else {
      onChange({ allowed_umos: [...current, target] });
    }
  };

  const addManualUmo = () => {
    const trimmed = umoInput.trim();
    if (!trimmed) return;
    if (!(config.allowed_umos || []).includes(trimmed)) {
      onChange({ allowed_umos: [...(config.allowed_umos || []), trimmed] });
    }
    setUmoInput("");
  };

  return (
    <section className="panel-card p-4 sm:p-5 space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="flex items-center gap-2">
          <SlidersHorizontal className="w-4 h-4 text-[var(--text-secondary)]" />
          <h2 className="text-sm sm:text-base font-semibold">触发策略与护栏设置</h2>
        </div>

        {dirty && (
          <div className="flex items-center gap-1.5">
            <span className="text-[11px] font-medium px-2 py-0.5 rounded-full bg-amber-500/10 text-amber-600 dark:text-amber-400 border border-amber-500/20">
              有未保存修改
            </span>
            <button
              type="button"
              onClick={onReset}
              disabled={saving}
              className="min-h-[30px] px-2.5 rounded-lg panel-subtle text-[11px] font-medium text-[var(--text-secondary)] hover:text-[var(--text-primary)]"
            >
              还原
            </button>
            <button
              type="button"
              onClick={onSave}
              disabled={saving}
              className="min-h-[30px] px-2.5 rounded-lg btn-accent text-[11px] font-medium"
            >
              {saving ? "保存中..." : "保存"}
            </button>
          </div>
        )}
      </div>

      {/* Trigger mode segmented control */}
      <div className="space-y-1.5">
        <label className="block text-xs font-medium text-[var(--text-secondary)]">
          AI 触发策略
        </label>
        <div className="grid grid-cols-2 gap-1.5 p-1 rounded-xl panel-subtle">
          <button
            type="button"
            onClick={() => setMode("ai_autonomous")}
            className={`min-h-[44px] px-3 rounded-lg text-xs font-medium transition ${
              config.trigger_mode === "ai_autonomous"
                ? "bg-[var(--bg-card)] text-[var(--text-primary)] shadow-sm border border-[var(--border-hairline)]"
                : "text-[var(--text-secondary)] hover:text-[var(--text-primary)]"
            }`}
          >
            AI 自主决定（默认）
          </button>
          <button
            type="button"
            onClick={() => setMode("explicit_only")}
            className={`min-h-[44px] px-3 rounded-lg text-xs font-medium transition ${
              config.trigger_mode === "explicit_only"
                ? "bg-[var(--bg-card)] text-[var(--text-primary)] shadow-sm border border-[var(--border-hairline)]"
                : "text-[var(--text-secondary)] hover:text-[var(--text-primary)]"
            }`}
          >
            仅明确要求时触发
          </button>
        </div>
      </div>

      {/* Scope control */}
      <div className="space-y-2">
        <label className="block text-xs font-medium text-[var(--text-secondary)]">
          生效范围
        </label>
        <div className="grid grid-cols-3 gap-1.5 p-1 rounded-xl panel-subtle">
          {[
            { id: "all" as ScopeMode, label: "全部会话" },
            { id: "private_only" as ScopeMode, label: "仅私聊" },
            { id: "whitelist" as ScopeMode, label: "白名单会话" },
          ].map((opt) => (
            <button
              key={opt.id}
              type="button"
              onClick={() => setScope(opt.id)}
              className={`min-h-[40px] px-2 rounded-lg text-xs font-medium transition ${
                config.scope_mode === opt.id
                  ? "bg-[var(--bg-card)] text-[var(--text-primary)] shadow-sm border border-[var(--border-hairline)]"
                  : "text-[var(--text-secondary)] hover:text-[var(--text-primary)]"
              }`}
            >
              {opt.label}
            </button>
          ))}
        </div>

        {config.scope_mode === "whitelist" && (
          <div className="panel-subtle rounded-xl p-3 space-y-2.5 border border-[var(--border-hairline)]">
            {recentSessions.length > 0 && (
              <div className="space-y-1.5">
                <div className="text-[11px] text-[var(--text-secondary)]">
                  点选最近活跃会话加入 / 移出白名单：
                </div>
                <div className="flex flex-wrap gap-1.5">
                  {recentSessions.map((session) => {
                    const active = (config.allowed_umos || []).includes(session.umo);
                    return (
                      <button
                        key={session.umo}
                        type="button"
                        onClick={() => toggleAllowedUmo(session.umo)}
                        className={`px-2.5 py-1 rounded-lg text-[11px] border transition ${
                          active
                            ? "btn-accent border-transparent"
                            : "bg-[var(--bg-card)] border-[var(--border-hairline)] text-[var(--text-secondary)] hover:text-[var(--text-primary)]"
                        }`}
                      >
                        {session.label}
                      </button>
                    );
                  })}
                </div>
              </div>
            )}

            <div className="flex items-center gap-2">
              <input
                type="text"
                value={umoInput}
                onChange={(e) => setUmoInput(e.target.value)}
                onKeyDown={(e) => {
                  if (e.key === "Enter") {
                    e.preventDefault();
                    addManualUmo();
                  }
                }}
                placeholder="手动输入会话 UMO，例如 telegram:FriendMessage:123456"
                className="flex-1 min-h-[38px] rounded-lg px-2.5 text-xs font-mono input-surface"
              />
              <button
                type="button"
                onClick={addManualUmo}
                className="min-h-[38px] px-3 rounded-lg panel-card border border-[var(--border-strong)] text-xs font-medium inline-flex items-center gap-1 hover:border-[var(--accent)]"
              >
                <Plus className="w-3.5 h-3.5" />
                <span>添加</span>
              </button>
            </div>

            {(config.allowed_umos || []).length > 0 ? (
              <div className="flex flex-wrap gap-1.5">
                {config.allowed_umos.map((umo) => (
                  <span
                    key={umo}
                    className="inline-flex items-center gap-1 px-2 py-1 rounded-lg bg-[var(--bg-card)] border border-[var(--border-hairline)] font-mono text-[11px]"
                  >
                    <span className="truncate max-w-[220px]">{umo}</span>
                    <button
                      type="button"
                      onClick={() => toggleAllowedUmo(umo)}
                      aria-label={`移除 ${umo}`}
                      className="text-[var(--text-muted)] hover:text-rose-500"
                    >
                      <X className="w-3 h-3" />
                    </button>
                  </span>
                ))}
              </div>
            ) : (
              <div className="text-[11px] text-amber-500">
                当前白名单为空，所有会话均不会触发 AI 主动发语音。
              </div>
            )}
          </div>
        )}
      </div>

      {/* Cooldown & daily quota */}
      <div className="space-y-1.5">
        <div className="flex items-center justify-between text-xs font-medium text-[var(--text-secondary)]">
          <span>防刷限流护栏</span>
          <span className="text-[11px] text-[var(--text-muted)]">填 0 表示不限制</span>
        </div>
        <div className="grid grid-cols-3 gap-2">
          <div className="space-y-1">
            <label className="block text-[11px] text-[var(--text-muted)]">
              单会话冷却 (秒)
            </label>
            <NumberField
              min={0}
              max={86400}
              fallback={0}
              value={config.session_cooldown_sec}
              onCommit={(v) => onChange({ session_cooldown_sec: v })}
              className="w-full min-h-[40px] rounded-xl px-2.5 text-xs font-mono input-surface"
            />
          </div>
          <div className="space-y-1">
            <label className="block text-[11px] text-[var(--text-muted)]">
              每日次数上限
            </label>
            <NumberField
              min={0}
              max={10000}
              fallback={0}
              value={config.daily_max_count}
              onCommit={(v) => onChange({ daily_max_count: v })}
              className="w-full min-h-[40px] rounded-xl px-2.5 text-xs font-mono input-surface"
            />
          </div>
          <div className="space-y-1">
            <label className="block text-[11px] text-[var(--text-muted)]">
              每日字数上限
            </label>
            <NumberField
              min={0}
              max={1000000}
              fallback={0}
              value={config.daily_max_chars}
              onCommit={(v) => onChange({ daily_max_chars: v })}
              className="w-full min-h-[40px] rounded-xl px-2.5 text-xs font-mono input-surface"
            />
          </div>
        </div>
      </div>

      {/* TTS Provider dropdown & max length */}
      <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
        <div className="space-y-1.5">
          <label className="block text-xs font-medium text-[var(--text-secondary)]">
            绑定 TTS 提供商（免手抄 ID）
          </label>
          <select
            value={config.tts_provider_id}
            onChange={(e) => onChange({ tts_provider_id: e.target.value })}
            className="w-full min-h-[44px] rounded-xl px-3 text-xs input-surface"
          >
            <option value="">自动回退取当前会话默认 TTS</option>
            {providers.map((p) => (
              <option key={p.id} value={p.id}>
                {p.id} {p.model ? `(${p.model})` : ""}
              </option>
            ))}
            {config.tts_provider_id &&
              !providers.some((p) => p.id === config.tts_provider_id) && (
                <option value={config.tts_provider_id}>
                  {config.tts_provider_id}（当前未加载）
                </option>
              )}
          </select>
        </div>

        <div className="space-y-1.5">
          <div className="flex items-center justify-between text-xs font-medium text-[var(--text-secondary)]">
            <span>单次最大字符数</span>
            <span className="font-mono text-[var(--text-primary)]">
              {config.max_text_length} 字
            </span>
          </div>
          <div className="flex items-center gap-2.5 min-h-[44px]">
            <input
              type="range"
              min={20}
              max={500}
              step={10}
              value={Math.min(500, Math.max(20, config.max_text_length))}
              onChange={(e) => onChange({ max_text_length: Number(e.target.value) })}
              className="flex-1 h-1.5 rounded-lg appearance-none cursor-pointer accent-[var(--accent)] bg-[var(--border-strong)]"
            />
            <NumberField
              min={10}
              max={1000}
              fallback={180}
              value={config.max_text_length}
              onCommit={(v) => onChange({ max_text_length: v })}
              className="w-20 min-h-[38px] rounded-lg px-2 text-xs font-mono text-center input-surface"
            />
          </div>
        </div>
      </div>

      {/* Cleaning & transcode switches */}
      <div className="panel-subtle rounded-xl px-3.5 py-1">
        <SwitchRow
          label="超长台词自动按句拆分发送（最多 2 条）"
          hint="开启后，超过单次最大字数时尝试沿句末标点自动拆分为最多 2 条语音连续发出"
          checked={config.auto_split_long_text}
          onChange={(v) => onChange({ auto_split_long_text: v })}
        />
        <SwitchRow
          label="剥离 Markdown 符号与 URL"
          hint="过滤代码块、粗体星号、链接网址与列表符号"
          checked={config.clean_markdown}
          onChange={(v) => onChange({ clean_markdown: v })}
        />
        <SwitchRow
          label="剥离动作与神态描写"
          hint="自动移除（轻笑）、*叹气*、【害羞】等括号旁白"
          checked={config.strip_stage_directions}
          onChange={(v) => onChange({ strip_stage_directions: v })}
        />
        <SwitchRow
          label="允许使用情绪提示词"
          hint="开启后保留 Fish Audio S3-Pro 自由方括号情绪标签（支持中英文描述，如 [轻柔安抚]、[sighing]）及 7 个局部成对标签（如 <whisper>...</whisper>、<slow>...</slow>），整条不限总数（单处连排最多 3 个）。"
          checked={config.allow_emotion_tags}
          onChange={(v) => onChange({ allow_emotion_tags: v })}
        />
        {config.allow_emotion_tags && (
          <SwitchRow
            label="仅 Fish Audio 生效（防误读保护）"
            hint="开启后仅在 Fish Audio 提供商下保留情绪标签；切换至其他 TTS 时自动剥离，避免机械念出英文标签。"
            checked={config.emotion_tags_fish_only}
            onChange={(v) => onChange({ emotion_tags_fish_only: v })}
          />
        )}
        <SwitchRow
          label="强制转为 OGG/Opus 语音气泡"
          hint="Telegram 仅对 OGG/Opus 单声道显示波形气泡"
          checked={config.enable_transcode_ogg}
          onChange={(v) => onChange({ enable_transcode_ogg: v })}
        />
      </div>

      {/* Collapsible advanced ops */}
      <div className="panel-subtle rounded-xl overflow-hidden">
        <button
          type="button"
          onClick={() => setAdvancedOpen((prev) => !prev)}
          className="w-full min-h-[44px] px-3.5 flex items-center justify-between text-xs font-medium text-[var(--text-secondary)] hover:text-[var(--text-primary)] transition"
        >
          <span>高级运维与转码参数</span>
          {advancedOpen ? (
            <ChevronDown className="w-4 h-4" />
          ) : (
            <ChevronRight className="w-4 h-4" />
          )}
        </button>

        {advancedOpen && (
          <div className="px-3.5 pb-3.5 pt-1 border-t border-[var(--border-hairline)] space-y-3">
            <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
              <div className="space-y-1">
                <label className="block text-[11px] font-medium text-[var(--text-secondary)]">
                  ffmpeg 路径
                </label>
                <input
                  type="text"
                  value={config.ffmpeg_path}
                  onChange={(e) => onChange({ ffmpeg_path: e.target.value })}
                  className="w-full min-h-[40px] rounded-lg px-2.5 text-xs font-mono input-surface"
                />
              </div>

              <div className="space-y-1">
                <label className="block text-[11px] font-medium text-[var(--text-secondary)]">
                  最大并发转码数
                </label>
                <NumberField
                  min={1}
                  max={8}
                  fallback={2}
                  value={config.max_concurrent_transcodes}
                  onCommit={(v) => onChange({ max_concurrent_transcodes: v })}
                  className="w-full min-h-[40px] rounded-lg px-2.5 text-xs font-mono input-surface"
                />
              </div>

              <div className="space-y-1">
                <label className="block text-[11px] font-medium text-[var(--text-secondary)]">
                  TTS 合成超时（秒）
                </label>
                <NumberField
                  min={3}
                  max={180}
                  fallback={30}
                  value={config.tts_timeout_sec}
                  onCommit={(v) => onChange({ tts_timeout_sec: v })}
                  className="w-full min-h-[40px] rounded-lg px-2.5 text-xs font-mono input-surface"
                />
              </div>

              <div className="space-y-1">
                <label className="block text-[11px] font-medium text-[var(--text-secondary)]">
                  ffmpeg 转码超时（秒）
                </label>
                <NumberField
                  min={3}
                  max={120}
                  fallback={20}
                  value={config.ffmpeg_timeout_sec}
                  onCommit={(v) => onChange({ ffmpeg_timeout_sec: v })}
                  className="w-full min-h-[40px] rounded-lg px-2.5 text-xs font-mono input-surface"
                />
              </div>

              <div className="space-y-1">
                <label className="block text-[11px] font-medium text-[var(--text-secondary)]">
                  Telegram 发送超时（秒）
                </label>
                <NumberField
                  min={5}
                  max={120}
                  fallback={30}
                  value={config.send_timeout_sec}
                  onCommit={(v) => onChange({ send_timeout_sec: v })}
                  className="w-full min-h-[40px] rounded-lg px-2.5 text-xs font-mono input-surface"
                />
              </div>

              <div className="space-y-1">
                <div className="flex items-center justify-between gap-2">
                  <label className="block text-[11px] font-medium text-[var(--text-secondary)]">
                    片头防爆音静音留白（ms）
                  </label>
                  <span className="text-[11px] text-[var(--text-muted)]">
                    默认 300ms + 15ms 微淡入，填 0 关闭
                  </span>
                </div>
                <NumberField
                  min={0}
                  max={1000}
                  step={50}
                  fallback={300}
                  value={config.leading_silence_ms}
                  onCommit={(v) => onChange({ leading_silence_ms: v })}
                  className="w-full min-h-[40px] rounded-lg px-2.5 text-xs font-mono input-surface"
                />
              </div>
            </div>

            <div className="pt-1">
              <SwitchRow
                label="发送前显示「正在录制语音...」状态"
                hint="向 Telegram 发送 record_voice 状态心跳，长台词合成期间更有沉浸感"
                checked={config.send_recording_action}
                onChange={(v) => onChange({ send_recording_action: v })}
              />
              <SwitchRow
                label="群聊自动引用回复触发消息"
                hint="在群聊发出语音气泡时自动引用对应消息，避免上下文错位"
                checked={config.reply_to_in_group}
                onChange={(v) => onChange({ reply_to_in_group: v })}
              />
              <SwitchRow
                label="缺少 ffmpeg 时降级直发原始音频"
                hint="开启后在无 ffmpeg 的容器中仍尝试直接发出原音频"
                checked={config.fallback_send_raw_on_no_ffmpeg}
                onChange={(v) => onChange({ fallback_send_raw_on_no_ffmpeg: v })}
              />
              <SwitchRow
                label="失败时向聊天窗发出轻提示"
                hint="默认关闭，交给大模型自然切回正常文字回复"
                checked={config.notify_user_on_failure}
                onChange={(v) => onChange({ notify_user_on_failure: v })}
              />
              <SwitchRow
                label="在发送账本中保存语音供回放与下载"
                hint="自动保留最近 30 条及星标收藏的语音文件"
                checked={config.save_history_audio}
                onChange={(v) => onChange({ save_history_audio: v })}
              />
            </div>
          </div>
        )}
      </div>

      <div className="flex justify-end pt-1">
        <button
          type="button"
          onClick={onSave}
          disabled={saving}
          className="w-full sm:w-auto min-h-[44px] px-5 rounded-xl btn-accent text-xs sm:text-sm font-medium flex items-center justify-center gap-2"
        >
          <Save className="w-4 h-4" />
          <span>{saving ? "保存中..." : "保存配置"}</span>
        </button>
      </div>
    </section>
  );
}
