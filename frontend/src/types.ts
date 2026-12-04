export type TriggerMode = "ai_autonomous" | "explicit_only";

export interface PluginConfig {
  enabled: boolean;
  tts_provider_id: string;
  trigger_mode: TriggerMode;
  max_text_length: number;
  clean_markdown: boolean;
  strip_stage_directions: boolean;
  enable_transcode_ogg: boolean;
  ffmpeg_path: string;
  tts_timeout_sec: number;
  ffmpeg_timeout_sec: number;
  max_concurrent_transcodes: number;
  fallback_send_raw_on_no_ffmpeg: boolean;
  notify_user_on_failure: boolean;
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

export interface StatusResponse {
  ok: boolean;
  plugin_name: string;
  plugin_version: string;
  config: PluginConfig;
  providers: TtsProviderInfo[];
  provider_status: ProviderStatus;
  ffmpeg: FfmpegStatus;
  temp_dir: TempDirStatus;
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
}

export interface HistoryRecord {
  id: string;
  timestamp: string;
  source: "llm_tool" | "panel_test_send" | string;
  umo: string;
  text_preview: string;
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
