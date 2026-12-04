import { useState } from "react";
import { ChevronDown, ChevronRight, Save, SlidersHorizontal } from "lucide-react";
import type { PluginConfig, TriggerMode, TtsProviderInfo } from "../types";

interface RulesCardProps {
  config: PluginConfig;
  providers: TtsProviderInfo[];
  dirty: boolean;
  saving: boolean;
  onChange: (patch: Partial<PluginConfig>) => void;
  onSave: () => void;
  onReset: () => void;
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
  dirty,
  saving,
  onChange,
  onSave,
  onReset,
}: RulesCardProps) {
  const [advancedOpen, setAdvancedOpen] = useState(false);

  const setMode = (mode: TriggerMode) => {
    onChange({ trigger_mode: mode });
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
            <input
              type="number"
              min={10}
              max={1000}
              value={config.max_text_length}
              onChange={(e) =>
                onChange({
                  max_text_length: Math.max(10, Math.min(1000, Number(e.target.value) || 180)),
                })
              }
              className="w-20 min-h-[38px] rounded-lg px-2 text-xs font-mono text-center input-surface"
            />
          </div>
        </div>
      </div>

      {/* Cleaning & transcode switches */}
      <div className="panel-subtle rounded-xl px-3.5 py-1">
        <SwitchRow
          label="剥离 Markdown 符号与 URL"
          hint="过滤代码块、粗体星号、链接网址与列表符号"
          checked={config.clean_markdown}
          onChange={(v) => onChange({ clean_markdown: v })}
        />
        <SwitchRow
          label="剥离动作与神态描写"
          hint="自动移除（轻笑）、*叹气*、[小声] 等括号旁白"
          checked={config.strip_stage_directions}
          onChange={(v) => onChange({ strip_stage_directions: v })}
        />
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
                <input
                  type="number"
                  min={1}
                  max={8}
                  value={config.max_concurrent_transcodes}
                  onChange={(e) =>
                    onChange({
                      max_concurrent_transcodes: Math.max(
                        1,
                        Math.min(8, Number(e.target.value) || 2)
                      ),
                    })
                  }
                  className="w-full min-h-[40px] rounded-lg px-2.5 text-xs font-mono input-surface"
                />
              </div>

              <div className="space-y-1">
                <label className="block text-[11px] font-medium text-[var(--text-secondary)]">
                  TTS 合成超时（秒）
                </label>
                <input
                  type="number"
                  min={3}
                  max={180}
                  value={config.tts_timeout_sec}
                  onChange={(e) =>
                    onChange({
                      tts_timeout_sec: Math.max(3, Math.min(180, Number(e.target.value) || 30)),
                    })
                  }
                  className="w-full min-h-[40px] rounded-lg px-2.5 text-xs font-mono input-surface"
                />
              </div>

              <div className="space-y-1">
                <label className="block text-[11px] font-medium text-[var(--text-secondary)]">
                  ffmpeg 转码超时（秒）
                </label>
                <input
                  type="number"
                  min={3}
                  max={120}
                  value={config.ffmpeg_timeout_sec}
                  onChange={(e) =>
                    onChange({
                      ffmpeg_timeout_sec: Math.max(
                        3,
                        Math.min(120, Number(e.target.value) || 20)
                      ),
                    })
                  }
                  className="w-full min-h-[40px] rounded-lg px-2.5 text-xs font-mono input-surface"
                />
              </div>
            </div>

            <div className="pt-1">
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
