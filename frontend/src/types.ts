export type TriggerMode = "ai_autonomous" | "explicit_only";
export type ScopeMode = "all" | "private_only" | "whitelist";

export interface PluginConfig {
  enabled: boolean;
  tts_provider_id: string;
  trigger_mode: TriggerMode;
  scope_mode: ScopeMode;
  allowed_umos: string[];
  session_cooldown_sec: number;
  daily_max_count: number;
  daily_max_chars: number;
  max_text_length: number;
  auto_split_long_text: boolean;
  clean_markdown: boolean;
  strip_stage_directions: boolean;
  allow_emotion_tags: boolean;
  emotion_tags_fish_only: boolean;
  enable_transcode_ogg: boolean;
  leading_silence_ms: number;
  ffmpeg_path: string;
  tts_timeout_sec: number;
  ffmpeg_timeout_sec: number;
  send_timeout_sec: number;
  max_concurrent_transcodes: number;
  fallback_send_raw_on_no_ffmpeg: boolean;
  send_recording_action: boolean;
  reply_to_in_group: boolean;
  notify_user_on_failure: boolean;
  save_history_audio: boolean;
}

export interface TtsProviderInfo {
  id: string;
  model: string;
  type: string;
  reference_id: string;
}

export interface ProviderStatus {
  state: "ready" | "auto_fallback" | "missing";
  bound_id: string;
  bound_provider: TtsProviderInfo | null;
}

export interface FfmpegStatus {
  available: boolean;
  engine?: "ffmpeg" | "pyav" | "none";
  configured_path: string;
  resolved_path: string;
  version: string;
  error: string;
}

export interface TempDirStatus {
  path: string;
  writable: boolean;
  leftover_files: number;
  error: string;
}

export interface RecentSession {
  umo: string;
  platform: string;
  label: string;
  last_seen: string;
}

export interface TodayUsage {
  date: string;
  count: number;
  chars: number;
}

export interface StatusResponse {
  ok: boolean;
  plugin_name: string;
  plugin_version: string;
  config: PluginConfig;
  providers: TtsProviderInfo[];
  provider_status: ProviderStatus;
  ffmpeg: FfmpegStatus;
  temp_dir: TempDirStatus;
  today_usage?: TodayUsage;
  recent_sessions: RecentSession[];
}

export interface CleanPreviewResponse {
  ok: boolean;
  original_text: string;
  cleaned_text: string;
  original_length: number;
  cleaned_length: number;
  max_length: number;
  exceeds_limit: boolean;
  is_empty: boolean;
  spoken_text?: string;
  preserved_emotion_tags?: string[];
  emotion_tags_active?: boolean;
  emotion_tags_blocked_reason?: string;
}

export interface SynthesizeResponse {
  ok: boolean;
  error?: string;
  audio_base64?: string;
  mime_type?: string;
  audio_format?: string;
  byte_size?: number;
  cleaned_text?: string;
  provider_id?: string;
  tts_ms?: number;
  transcoded?: boolean;
  transcode_ms?: number;
  fallback_reason?: string;
}

export interface HistoryRecord {
  id: string;
  timestamp: string;
  source: "llm_tool" | "panel_test_send" | "panel_resend" | string;
  umo: string;
  text_preview: string;
  full_text?: string;
  text_length: number;
  provider_id: string;
  status: "success" | "failed" | "blocked" | string;
  error_code: string;
  error_message: string;
  duration_ms: number;
  tts_ms: number;
  transcode_ms: number;
  send_ms: number;
  transcoded: boolean;
  audio_format: string;
  has_audio?: boolean;
  audio_mime_type?: string;
  audio_size_bytes?: number;
  audio_duration_sec?: number | null;
  emotion_tags?: string[];
  starred?: boolean;
}

export interface ArchiveStats {
  file_count: number;
  total_bytes: number;
}

export interface HistoryAudioResponse {
  ok: boolean;
  id?: string;
  audio_base64?: string;
  mime_type?: string;
  filename?: string;
  byte_size?: number;
  error?: string;
}

export interface TestSendResponse {
  ok: boolean;
  message?: string;
  error?: string;
  degraded?: boolean;
  degraded_reason?: string;
  record?: HistoryRecord;
}

export interface BridgeThemeColors {
  primary?: string;
  secondary?: string;
  accent?: string;
  background?: string;
  surface?: string;
  text?: string;
  border?: string;
  [key: string]: string | undefined;
}

export interface BridgeContext {
  isDark?: boolean;
  themeColors?: BridgeThemeColors;
  locale?: string;
  sessionId?: string;
}
