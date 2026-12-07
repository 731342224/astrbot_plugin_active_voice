from __future__ import annotations

import asyncio
from collections.abc import MutableMapping
from dataclasses import dataclass as std_dataclass
from datetime import datetime
from pathlib import Path
import time
from typing import Any

from pydantic import Field
from pydantic.dataclasses import dataclass as pydantic_dataclass

from astrbot.api import AstrBotConfig, FunctionTool, ToolExecResult, logger
from astrbot.api.agents import AstrAgentContext, ContextWrapper
from astrbot.api.event import AstrMessageEvent, MessageChain, filter
from astrbot.api.message_components import Plain, Record
from astrbot.api.star import Context, Star, StarTools, register

try:
    from .audio_utils import (
        AudioManager,
        CleanTextResult,
        FfmpegMissingError,
        TranscodeError,
        TranscodeTimeoutError,
        clean_voice_text,
        detect_audio_format,
        probe_ogg_opus_duration_sec,
        split_voice_text,
    )
    from .history_store import HistoryStore
    from .tg_delivery import (
        RecordingActionHeartbeat,
        deliver_voice_bubble,
        is_group_session,
        is_telegram_session,
        resolve_telegram_target,
    )
    from .web_api import ActiveVoiceWebAPI
except ImportError:
    from audio_utils import (
        AudioManager,
        CleanTextResult,
        FfmpegMissingError,
        TranscodeError,
        TranscodeTimeoutError,
        clean_voice_text,
        detect_audio_format,
        probe_ogg_opus_duration_sec,
        split_voice_text,
    )
    from history_store import HistoryStore
    from tg_delivery import (
        RecordingActionHeartbeat,
        deliver_voice_bubble,
        is_group_session,
        is_telegram_session,
        resolve_telegram_target,
    )
    from web_api import ActiveVoiceWebAPI


PLUGIN_NAME = "astrbot_plugin_active_voice"
PLUGIN_VERSION = "1.1.0"
MAX_PREVIEW_AUDIO_BYTES = 10 * 1024 * 1024  # 10 MB

BASIC_KEYS = (
    "enabled",
    "tts_provider_id",
    "trigger_mode",
    "scope_mode",
    "allowed_umos",
    "session_cooldown_sec",
    "daily_max_count",
    "daily_max_chars",
    "max_text_length",
    "auto_split_long_text",
    "clean_markdown",
    "strip_stage_directions",
    "allow_emotion_tags",
    "emotion_tags_fish_only",
)

ADVANCED_KEYS = (
    "enable_transcode_ogg",
    "leading_silence_ms",
    "ffmpeg_path",
    "tts_timeout_sec",
    "ffmpeg_timeout_sec",
    "send_timeout_sec",
    "max_concurrent_transcodes",
    "fallback_send_raw_on_no_ffmpeg",
    "send_recording_action",
    "reply_to_in_group",
    "notify_user_on_failure",
    "save_history_audio",
)

DEFAULT_CONFIG: dict[str, Any] = {
    "enabled": True,
    "tts_provider_id": "",
    "trigger_mode": "ai_autonomous",
    "scope_mode": "all",
    "allowed_umos": [],
    "session_cooldown_sec": 0,
    "daily_max_count": 0,
    "daily_max_chars": 0,
    "max_text_length": 180,
    "auto_split_long_text": False,
    "clean_markdown": True,
    "strip_stage_directions": True,
    "allow_emotion_tags": True,
    "emotion_tags_fish_only": True,
    "enable_transcode_ogg": True,
    "leading_silence_ms": 300,
    "ffmpeg_path": "ffmpeg",
    "tts_timeout_sec": 30,
    "ffmpeg_timeout_sec": 20,
    "send_timeout_sec": 30,
    "max_concurrent_transcodes": 2,
    "fallback_send_raw_on_no_ffmpeg": True,
    "send_recording_action": True,
    "reply_to_in_group": True,
    "notify_user_on_failure": False,
    "save_history_audio": True,
}

TOOL_DESC_AI_AUTONOMOUS = (
    "向当前对话发送一条真实的人声语音气泡消息（Telegram 语音气泡）。\n"
    "使用原则：\n"
    "1. 自主选择时机：当用户要求听声音，或你认为当前对话氛围适合用语音表达情绪"
    "（例如晚安、早安、关心、安抚、撒娇、开心分享）时，可以主动调用本工具；"
    "常规信息问答、长段解释或不需要声音的日常交流请直接用文字回复，不要每句都发语音。\n"
    "2. 口语台词规范：参数 text 必须是自然流畅的口语台词，禁止包含 Markdown 符号、代码块、网址或括号/星号动作旁白。\n"
    "3. 禁止复读：一旦工具返回发送成功，语音气泡就已经送达用户，接下来的文字回复中绝对不要把刚才念过的台词再原样打字重复一遍（可简短接话或只发一条极简确认）。\n"
    "4. 平滑降级：如果工具返回功能关闭、限流或合成发送失败，请直接用正常文字回复用户，不要暴露内部报错，也不要尝试调用命令行或脚本合成音频。"
)

TOOL_DESC_EXPLICIT_ONLY = (
    "向当前对话发送一条真实的人声语音气泡消息（Telegram 语音气泡）。\n"
    "使用原则：\n"
    "1. 仅限明确要求：当前模式为 explicit_only，只有当用户明确要求发送语音、朗读或听你的声音时才允许调用本工具；"
    "平时请保持纯文字回复。\n"
    "2. 口语台词规范：参数 text 必须是自然流畅的口语台词，禁止包含 Markdown 符号、代码块、网址或括号/星号动作旁白。\n"
    "3. 禁止复读：一旦工具返回发送成功，语音气泡就已经送达用户，接下来的文字回复中绝对不要把刚才念过的台词再原样打字重复一遍。\n"
    "4. 平滑降级：如果工具返回功能关闭、限流或合成发送失败，请直接用正常文字回复用户，不要暴露内部报错，也不要尝试调用命令行或脚本合成音频。"
)

TOOL_EMOTION_GUIDANCE = (
    "\n5. Fish Audio S3-Pro 语音演技标签规范（两类语法各司其职）：\n"
    "   - 句级/转折基调 [自然语言描述]：从出现处持续生效到下一个 [...] 或句末，不限固定词表，可直接用中文或英文描述语气、呼吸或停顿（如 [轻柔安抚]、[忍着笑]、[sighing]、[chuckling]、[pause]、[soft, hesitant voice]）。同一位置最多连用 1~2 个，切勿堆砌。\n"
    "   - 局部精修 <tag>局部词句</tag>：仅作用于包裹的几个字，出标签自动恢复原语气，仅限 7 个官方成对标签（必须严格闭合、不要嵌套）：<whisper>耳语、<soft>轻柔、<slow>放慢、<fast>加快、<emphasis>强调、<stress>重读、<forceful>有力。\n"
    "   - 示范：[轻柔安抚] 今天已经很辛苦啦，<whisper>乖，早点闭眼睡吧。</whisper>\n"
    "   - 示范：[chuckling] 我才没偷看呢，[shy] 就是……<slow>稍微有点想你</slow>而已。\n"
    "   - 红线：表达语气请直接用 [...] 或 <tag>...</tag>，严禁写（轻声）、*叹气*、【害羞】等括号/星号旁白；严禁在发给用户的普通文字回复中输出任何 [...] 或 <...> 标签。"
)

_PLUGIN_REGISTRY: dict[str, "ActiveVoicePlugin"] = {}


@std_dataclass
class PipelineResult:
    ok: bool
    message: str
    record: dict[str, Any]
    degraded: bool = False
    degraded_reason: str = ""


def _coerce_bool(value: Any, default: bool) -> bool:
    if isinstance(value, bool):
        return value
    if isinstance(value, str):
        lowered = value.strip().lower()
        if lowered in ("true", "1", "yes", "on"):
            return True
        if lowered in ("false", "0", "no", "off"):
            return False
    if isinstance(value, (int, float)):
        return bool(value)
    return default


def _coerce_int(value: Any, default: int, minimum: int, maximum: int) -> int:
    try:
        parsed = int(value)
    except (TypeError, ValueError):
        return default
    return max(minimum, min(maximum, parsed))


def _coerce_umo_list(value: Any) -> list[str]:
    if isinstance(value, str):
        raw_items = value.replace("\r", "\n").replace(",", "\n").split("\n")
    elif isinstance(value, (list, tuple, set)):
        raw_items = list(value)
    else:
        return []
    seen: set[str] = set()
    out: list[str] = []
    for item in raw_items:
        text = str(item or "").strip()
        if text and text not in seen:
            seen.add(text)
            out.append(text)
    return out


def _elapsed_ms(start_ns: int) -> int:
    return max(0, int((time.perf_counter_ns() - start_ns) // 1_000_000))


def _extract_provider_id(provider: Any) -> str:
    if provider is None:
        return ""
    try:
        meta_attr = getattr(provider, "meta", None)
        meta = meta_attr() if callable(meta_attr) else meta_attr
        if meta is not None:
            meta_id = getattr(meta, "id", "")
            if meta_id:
                return str(meta_id)
    except Exception:
        pass

    cfg = getattr(provider, "provider_config", None)
    if isinstance(cfg, dict) and cfg.get("id"):
        return str(cfg["id"])
    return ""


async def _run_blocking(fn: Any, *args: Any, **kwargs: Any) -> Any:
    try:
        asyncio.get_running_loop()
    except RuntimeError:
        return fn(*args, **kwargs)
    return await asyncio.to_thread(fn, *args, **kwargs)


def _today_key() -> str:
    return datetime.now().astimezone().strftime("%Y-%m-%d")


def _is_voice_forbidden_error(exc: Exception) -> bool:
    text = str(exc or "").lower()
    return "voice_messages_forbidden" in text or "voice messages forbidden" in text


@pydantic_dataclass
class SendVoiceMessageTool(FunctionTool[AstrAgentContext]):
    name: str = "send_voice_message"
    description: str = TOOL_DESC_AI_AUTONOMOUS
    parameters: dict = Field(
        default_factory=lambda: {
            "type": "object",
            "properties": {
                "text": {
                    "type": "string",
                    "description": "要转化为语音气泡朗读的自然口语台词，不含 Markdown 符号、URL 或动作旁白。",
                }
            },
            "required": ["text"],
        }
    )
    plugin_key: str = PLUGIN_NAME

    async def call(
        self, context: ContextWrapper[AstrAgentContext], **kwargs
    ) -> ToolExecResult:
        plugin = _PLUGIN_REGISTRY.get(self.plugin_key)
        if plugin is None:
            return "语音插件当前未就绪，请改用正常文字回复。"

        agent_ctx = getattr(context, "context", None)
        event = getattr(agent_ctx, "event", None)
        text = kwargs.get("text", "")
        return await plugin.execute_llm_voice_tool(event=event, text=text)


@register(
    PLUGIN_NAME,
    "astrbot_plugin_active_voice",
    "仅支持 Telegram 的主动语音气泡插件，含双端响应式控制面板",
    PLUGIN_VERSION,
)
class ActiveVoicePlugin(Star):
    """AstrBot v4.30.2+ active Telegram voice bubble plugin with control panel."""

    def __init__(self, context: Context, config: AstrBotConfig | None = None) -> None:
        super().__init__(context)
        self.config: Any = config if config is not None else {}

        try:
            data_dir = Path(StarTools.get_data_dir(PLUGIN_NAME))
        except Exception:
            data_dir = Path.cwd() / "data" / PLUGIN_NAME
        data_dir.mkdir(parents=True, exist_ok=True)
        self.data_dir = data_dir

        self.history_store = HistoryStore(data_dir=data_dir, max_records=30, max_sessions=20)
        self._last_voice_ts: dict[str, float] = {}
        self._session_locks: dict[str, asyncio.Lock] = {}
        self._guard_lock = asyncio.Lock()
        self._inflight_quota: dict[str, Any] = {"date": "", "count": 0, "chars": 0}
        self._last_maintenance_ts: float = time.monotonic()

        eff = self.get_effective_config()
        self.audio_manager = AudioManager(
            fallback_dir=data_dir,
            max_concurrent_transcodes=eff["max_concurrent_transcodes"],
        )
        self.audio_manager.cleanup_expired_files(max_age_sec=600)

        _PLUGIN_REGISTRY[PLUGIN_NAME] = self
        self._voice_tool = SendVoiceMessageTool(
            description=self._build_tool_description(),
            plugin_key=PLUGIN_NAME,
        )
        self.context.add_llm_tools(self._voice_tool)

        self.web_api = ActiveVoiceWebAPI(
            plugin=self,
            plugin_name=PLUGIN_NAME,
            plugin_version=PLUGIN_VERSION,
            max_preview_bytes=MAX_PREVIEW_AUDIO_BYTES,
        )
        self.web_api.register_routes(self.context)

    def get_effective_config(self) -> dict[str, Any]:
        cfg: Any = self.config if isinstance(self.config, MutableMapping) else {}
        raw_adv = cfg.get("advanced")
        advanced: Any = raw_adv if isinstance(raw_adv, MutableMapping) else {}

        def _pick(key: str, from_adv: bool = False) -> Any:
            if from_adv:
                if key in advanced:
                    return advanced[key]
                if key in cfg:
                    return cfg[key]
                return DEFAULT_CONFIG[key]
            if key in cfg:
                return cfg[key]
            return DEFAULT_CONFIG[key]

        trigger_mode = str(_pick("trigger_mode") or "ai_autonomous").strip()
        if trigger_mode not in ("ai_autonomous", "explicit_only"):
            trigger_mode = "ai_autonomous"

        scope_mode = str(_pick("scope_mode") or "all").strip()
        if scope_mode not in ("all", "private_only", "whitelist"):
            scope_mode = "all"

        return {
            "enabled": _coerce_bool(_pick("enabled"), True),
            "tts_provider_id": str(_pick("tts_provider_id") or "").strip(),
            "trigger_mode": trigger_mode,
            "scope_mode": scope_mode,
            "allowed_umos": _coerce_umo_list(_pick("allowed_umos")),
            "session_cooldown_sec": _coerce_int(_pick("session_cooldown_sec"), 0, 0, 86400),
            "daily_max_count": _coerce_int(_pick("daily_max_count"), 0, 0, 10000),
            "daily_max_chars": _coerce_int(_pick("daily_max_chars"), 0, 0, 1000000),
            "max_text_length": _coerce_int(_pick("max_text_length"), 180, 10, 1000),
            "auto_split_long_text": _coerce_bool(_pick("auto_split_long_text"), False),
            "clean_markdown": _coerce_bool(_pick("clean_markdown"), True),
            "strip_stage_directions": _coerce_bool(_pick("strip_stage_directions"), True),
            "allow_emotion_tags": _coerce_bool(_pick("allow_emotion_tags"), True),
            "emotion_tags_fish_only": _coerce_bool(_pick("emotion_tags_fish_only"), True),
            "enable_transcode_ogg": _coerce_bool(_pick("enable_transcode_ogg", True), True),
            "leading_silence_ms": _coerce_int(_pick("leading_silence_ms", True), 300, 0, 1000),
            "ffmpeg_path": (str(_pick("ffmpeg_path", True) or "ffmpeg").strip() or "ffmpeg"),
            "tts_timeout_sec": _coerce_int(_pick("tts_timeout_sec", True), 30, 3, 180),
            "ffmpeg_timeout_sec": _coerce_int(_pick("ffmpeg_timeout_sec", True), 20, 3, 120),
            "send_timeout_sec": _coerce_int(_pick("send_timeout_sec", True), 30, 5, 120),
            "max_concurrent_transcodes": _coerce_int(
                _pick("max_concurrent_transcodes", True), 2, 1, 8
            ),
            "fallback_send_raw_on_no_ffmpeg": _coerce_bool(
                _pick("fallback_send_raw_on_no_ffmpeg", True), True
            ),
            "send_recording_action": _coerce_bool(
                _pick("send_recording_action", True), True
            ),
            "reply_to_in_group": _coerce_bool(
                _pick("reply_to_in_group", True), True
            ),
            "notify_user_on_failure": _coerce_bool(
                _pick("notify_user_on_failure", True), False
            ),
            "save_history_audio": _coerce_bool(
                _pick("save_history_audio", True), True
            ),
        }

    def update_config(self, payload: dict[str, Any]) -> dict[str, Any]:
        if not isinstance(payload, dict):
            raise ValueError("Configuration payload must be a JSON object")

        current = self.get_effective_config()
        merged = dict(current)

        for key in (*BASIC_KEYS, *ADVANCED_KEYS):
            if key in payload:
                merged[key] = payload[key]

        trigger_mode = str(merged.get("trigger_mode") or "ai_autonomous").strip()
        if trigger_mode not in ("ai_autonomous", "explicit_only"):
            raise ValueError("trigger_mode must be 'ai_autonomous' or 'explicit_only'")

        scope_mode = str(merged.get("scope_mode") or "all").strip()
        if scope_mode not in ("all", "private_only", "whitelist"):
            raise ValueError("scope_mode must be 'all', 'private_only', or 'whitelist'")

        normalized = {
            "enabled": _coerce_bool(merged["enabled"], current["enabled"]),
            "tts_provider_id": str(merged.get("tts_provider_id") or "").strip(),
            "trigger_mode": trigger_mode,
            "scope_mode": scope_mode,
            "allowed_umos": _coerce_umo_list(merged.get("allowed_umos")),
            "session_cooldown_sec": _coerce_int(
                merged["session_cooldown_sec"], current["session_cooldown_sec"], 0, 86400
            ),
            "daily_max_count": _coerce_int(
                merged["daily_max_count"], current["daily_max_count"], 0, 10000
            ),
            "daily_max_chars": _coerce_int(
                merged["daily_max_chars"], current["daily_max_chars"], 0, 1000000
            ),
            "max_text_length": _coerce_int(
                merged["max_text_length"], current["max_text_length"], 10, 1000
            ),
            "auto_split_long_text": _coerce_bool(
                merged["auto_split_long_text"], current["auto_split_long_text"]
            ),
            "clean_markdown": _coerce_bool(
                merged["clean_markdown"], current["clean_markdown"]
            ),
            "strip_stage_directions": _coerce_bool(
                merged["strip_stage_directions"], current["strip_stage_directions"]
            ),
            "allow_emotion_tags": _coerce_bool(
                merged["allow_emotion_tags"], current["allow_emotion_tags"]
            ),
            "emotion_tags_fish_only": _coerce_bool(
                merged["emotion_tags_fish_only"], current["emotion_tags_fish_only"]
            ),
            "enable_transcode_ogg": _coerce_bool(
                merged["enable_transcode_ogg"], current["enable_transcode_ogg"]
            ),
            "leading_silence_ms": _coerce_int(
                merged["leading_silence_ms"], current["leading_silence_ms"], 0, 1000
            ),
            "ffmpeg_path": (
                str(merged.get("ffmpeg_path") or "ffmpeg").strip() or "ffmpeg"
            ),
            "tts_timeout_sec": _coerce_int(
                merged["tts_timeout_sec"], current["tts_timeout_sec"], 3, 180
            ),
            "ffmpeg_timeout_sec": _coerce_int(
                merged["ffmpeg_timeout_sec"], current["ffmpeg_timeout_sec"], 3, 120
            ),
            "send_timeout_sec": _coerce_int(
                merged["send_timeout_sec"], current["send_timeout_sec"], 5, 120
            ),
            "max_concurrent_transcodes": _coerce_int(
                merged["max_concurrent_transcodes"],
                current["max_concurrent_transcodes"],
                1,
                8,
            ),
            "fallback_send_raw_on_no_ffmpeg": _coerce_bool(
                merged["fallback_send_raw_on_no_ffmpeg"],
                current["fallback_send_raw_on_no_ffmpeg"],
            ),
            "send_recording_action": _coerce_bool(
                merged["send_recording_action"], current["send_recording_action"]
            ),
            "reply_to_in_group": _coerce_bool(
                merged["reply_to_in_group"], current["reply_to_in_group"]
            ),
            "notify_user_on_failure": _coerce_bool(
                merged["notify_user_on_failure"], current["notify_user_on_failure"]
            ),
            "save_history_audio": _coerce_bool(
                merged["save_history_audio"], current["save_history_audio"]
            ),
        }

        if isinstance(self.config, MutableMapping):
            for key in BASIC_KEYS:
                self.config[key] = normalized[key]
            adv = self.config.get("advanced")
            if not isinstance(adv, MutableMapping):
                adv = {}
                self.config["advanced"] = adv
            for key in ADVANCED_KEYS:
                adv[key] = normalized[key]

            save_fn = getattr(self.config, "save_config", None)
            if callable(save_fn):
                save_fn()

        self.audio_manager.update_concurrency(normalized["max_concurrent_transcodes"])
        self._voice_tool.description = self._build_tool_description(normalized)
        return self.get_effective_config()

    def _sync_runtime_from_config(self, cfg: dict[str, Any] | None = None) -> dict[str, Any]:
        eff = cfg or self.get_effective_config()
        self.audio_manager.update_concurrency(eff["max_concurrent_transcodes"])
        self._voice_tool.description = self._build_tool_description(eff)
        return eff

    @staticmethod
    def _is_fish_audio_provider(provider: Any = None, provider_id: str = "") -> bool:
        tokens: list[str] = [str(provider_id or "")]
        if isinstance(provider, dict):
            tokens.extend(
                [
                    str(provider.get("id") or ""),
                    str(provider.get("type") or ""),
                    str(provider.get("model") or ""),
                    str(provider.get("provider") or ""),
                ]
            )
        elif provider is not None:
            tokens.append(type(provider).__name__)
            try:
                meta_attr = getattr(provider, "meta", None)
                meta = meta_attr() if callable(meta_attr) else meta_attr
                if meta is not None:
                    tokens.extend(
                        [
                            str(getattr(meta, "id", "") or ""),
                            str(getattr(meta, "type", "") or ""),
                            str(getattr(meta, "model", "") or ""),
                        ]
                    )
            except Exception:
                pass
            cfg = getattr(provider, "provider_config", None)
            if isinstance(cfg, dict):
                tokens.extend(
                    [
                        str(cfg.get("id") or ""),
                        str(cfg.get("type") or ""),
                        str(cfg.get("provider") or ""),
                        str(cfg.get("model") or ""),
                    ]
                )
        return any("fish" in token.lower() for token in tokens if token)

    def _should_keep_emotion_tags(
        self,
        cfg: dict[str, Any],
        *,
        provider: Any = None,
        provider_id: str = "",
        allow_override: bool | None = None,
        fish_only_override: bool | None = None,
    ) -> tuple[bool, str]:
        allow = cfg["allow_emotion_tags"] if allow_override is None else allow_override
        if not allow:
            return False, ""
        fish_only = (
            cfg["emotion_tags_fish_only"]
            if fish_only_override is None
            else fish_only_override
        )
        if not fish_only:
            return True, ""

        if provider is not None or provider_id:
            if self._is_fish_audio_provider(provider, provider_id):
                return True, ""
            label = provider_id or "当前 TTS"
            return False, f"当前所选 TTS ({label}) 非 Fish Audio，已自动剥离情绪标签以防误读"

        providers = self._list_tts_providers()
        if any(self._is_fish_audio_provider(p, p.get("id", "")) for p in providers):
            return True, ""
        return False, "未检测到 Fish Audio 提供商，已自动剥离情绪标签以防误读"

    def _build_tool_description(self, cfg: dict[str, Any] | None = None) -> str:
        eff = cfg or self.get_effective_config()
        base = (
            TOOL_DESC_EXPLICIT_ONLY
            if eff.get("trigger_mode") == "explicit_only"
            else TOOL_DESC_AI_AUTONOMOUS
        )
        max_len = _coerce_int(eff.get("max_text_length"), 180, 10, 1000)
        base = f"{base}\n当前单次台词上限：不超过 {max_len} 个纯口语字符。"
        bound_id = str(eff.get("tts_provider_id") or "")
        bound_provider = None
        if bound_id:
            for item in self._list_tts_providers():
                if item.get("id") == bound_id:
                    bound_provider = item
                    break
        keep_tags, _ = self._should_keep_emotion_tags(
            eff, provider=bound_provider, provider_id=bound_id
        )
        if keep_tags:
            return base + TOOL_EMOTION_GUIDANCE
        return base

    @filter.on_llm_request()
    async def _prepare_llm_voice_tool(self, event: AstrMessageEvent, req: Any) -> None:
        """Dynamically hide send_voice_message when disabled, unsupported, or rate-limited."""
        try:
            cfg = self._sync_runtime_from_config()
            umo = str(getattr(event, "unified_msg_origin", "") or "")
            should_hide = (
                not cfg["enabled"]
                or self._check_runtime_guards(cfg, event, umo, spoken_length=1) is not None
            )
            if should_hide and req is not None:
                func_tool = getattr(req, "func_tool", None)
                remove_fn = getattr(func_tool, "remove_tool", None)
                if callable(remove_fn):
                    remove_fn(self._voice_tool.name)
        except Exception:
            pass

    @filter.event_message_type(filter.EventMessageType.ALL)
    async def _observe_active_session(self, event: AstrMessageEvent) -> None:
        """Passively record recent Telegram session UMO & label without altering propagation."""
        try:
            umo = str(getattr(event, "unified_msg_origin", "") or "").strip()
            if not umo:
                return
            if not is_telegram_session(self.context, event, umo):
                return

            platform = ""
            get_platform = getattr(event, "get_platform_name", None)
            if callable(get_platform):
                platform = str(get_platform() or "")
            if not platform and ":" in umo:
                platform = umo.split(":", 1)[0]

            sender_name = ""
            get_sender_name = getattr(event, "get_sender_name", None)
            if callable(get_sender_name):
                sender_name = str(get_sender_name() or "").strip()

            group_id = ""
            get_group_id = getattr(event, "get_group_id", None)
            if callable(get_group_id):
                group_id = str(get_group_id() or "").strip()

            sender_id = ""
            get_sender_id = getattr(event, "get_sender_id", None)
            if callable(get_sender_id):
                sender_id = str(get_sender_id() or "").strip()

            if group_id and sender_name:
                label = f"{sender_name} · 群 {group_id}"
            elif sender_name and sender_id:
                label = f"{sender_name} ({sender_id})"
            else:
                label = sender_name or sender_id or umo

            await _run_blocking(
                self.history_store.record_session,
                umo=umo,
                platform=platform,
                label=label,
                min_interval_sec=60.0,
            )
        except Exception:
            pass

    def _list_tts_providers(self) -> list[dict[str, str]]:
        providers_raw = self.context.get_all_tts_providers() or []
        items: list[dict[str, str]] = []
        for provider in providers_raw:
            pid = _extract_provider_id(provider)
            if not pid:
                continue
            model = ""
            ptype = ""
            ref_id = ""
            try:
                meta_attr = getattr(provider, "meta", None)
                meta = meta_attr() if callable(meta_attr) else meta_attr
                if meta is not None:
                    model = str(getattr(meta, "model", "") or "")
                    ptype = str(getattr(meta, "type", "") or "")
            except Exception:
                pass

            cfg = getattr(provider, "provider_config", None)
            if isinstance(cfg, dict):
                if not model:
                    model = str(cfg.get("model", "") or "")
                if not ptype:
                    ptype = str(cfg.get("type", "") or "")
                ref_id = str(
                    cfg.get("reference_id")
                    or cfg.get("fish_audio_reference_id")
                    or ""
                )

            items.append(
                {
                    "id": pid,
                    "model": model,
                    "type": ptype,
                    "reference_id": ref_id,
                }
            )
        return items

    async def _resolve_tts_provider(
        self,
        umo: str | None = None,
        override_provider_id: str | None = None,
    ) -> tuple[Any, str]:
        cfg = self.get_effective_config()
        target_id = (
            override_provider_id.strip()
            if override_provider_id is not None
            else cfg["tts_provider_id"]
        )

        if target_id:
            providers = self.context.get_all_tts_providers() or []
            for provider in providers:
                if _extract_provider_id(provider) == target_id:
                    return provider, target_id
            raise LookupError(f"未找到指定 TTS 提供商：{target_id}")

        provider = await self.context.get_using_tts_provider_async(umo=umo)
        if provider is None:
            raise LookupError("当前会话未配置可用的 TTS 提供商，请在后台或面板中选定 Fish Audio。")
        resolved_id = _extract_provider_id(provider) or "session_default"
        return provider, resolved_id

    async def execute_llm_voice_tool(
        self, event: AstrMessageEvent | None, text: str
    ) -> str:
        if event is None:
            return "未获取到当前会话事件，请直接用文字回复用户。"

        umo = str(getattr(event, "unified_msg_origin", "") or "")
        result = await self._synthesize_and_send(
            text=text,
            source="llm_tool",
            event=event,
            umo=umo,
            enforce_enabled=True,
            enforce_guards=True,
        )
        return result.message

    async def _maybe_notify_user(
        self,
        cfg: dict[str, Any],
        event: AstrMessageEvent | None,
        notice: str,
    ) -> None:
        if not cfg.get("notify_user_on_failure") or event is None:
            return
        try:
            await event.send(MessageChain([Plain(notice)]))
        except Exception as exc:
            logger.debug(f"[{PLUGIN_NAME}] notify_user_on_failure skipped: {exc}")

    def _get_session_lock(self, target_umo: str) -> asyncio.Lock:
        key = target_umo or "__default__"
        lock = self._session_locks.get(key)
        if lock is None:
            lock = asyncio.Lock()
            self._session_locks[key] = lock
        return lock

    def _maybe_run_maintenance(self, cfg: dict[str, Any]) -> None:
        now = time.monotonic()
        if (now - self._last_maintenance_ts) < 600.0:
            return
        self._last_maintenance_ts = now
        try:
            self.audio_manager.cleanup_expired_files(max_age_sec=600)
        except Exception:
            pass
        ttl = max(int(cfg.get("session_cooldown_sec") or 0), 86400)
        for key in list(self._last_voice_ts.keys()):
            if (now - self._last_voice_ts[key]) > ttl:
                self._last_voice_ts.pop(key, None)
        if len(self._session_locks) > 200:
            for key in list(self._session_locks.keys()):
                lock = self._session_locks[key]
                if not lock.locked() and key not in self._last_voice_ts:
                    self._session_locks.pop(key, None)

    def _check_runtime_guards(
        self,
        cfg: dict[str, Any],
        event: AstrMessageEvent | None,
        target_umo: str,
        spoken_length: int,
        *,
        extra_count: int = 0,
        extra_chars: int = 0,
        needed_count: int = 1,
    ) -> tuple[str, str, str] | None:
        """Evaluate platform, scope, per-session cooldown and daily quota guards."""
        if not is_telegram_session(self.context, event, target_umo):
            return (
                "unsupported_platform",
                "当前平台不是 Telegram，暂不支持发送语音气泡，请直接用文字回复。",
                f"不支持的非 Telegram 平台：{target_umo or '(empty)'}",
            )

        scope = cfg["scope_mode"]
        if scope == "private_only" and is_group_session(event, target_umo):
            return (
                "scope_private_only",
                "当前语音工具配置为仅私聊生效，群聊请改用文字回复。",
                "当前仅允许私聊发送语音",
            )
        if scope == "whitelist":
            if not target_umo or target_umo not in cfg["allowed_umos"]:
                return (
                    "scope_not_whitelisted",
                    "当前会话不在主动语音白名单中，请改用正常文字回复。",
                    f"会话不在白名单：{target_umo or '(empty)'}",
                )

        cooldown = cfg["session_cooldown_sec"]
        if cooldown > 0 and target_umo:
            last_ts = self._last_voice_ts.get(target_umo)
            if last_ts is not None:
                elapsed = time.monotonic() - last_ts
                if elapsed < cooldown:
                    remain = max(1, int(round(cooldown - elapsed)))
                    return (
                        "cooldown_active",
                        f"语音冷却中（剩余约 {remain} 秒），请先直接用文字回复用户。",
                        f"单会话冷却中（{remain}s）",
                    )

        max_count = cfg["daily_max_count"]
        max_chars = cfg["daily_max_chars"]
        if max_count > 0 or max_chars > 0:
            usage = self.history_store.get_today_usage()
            used_count = usage["count"] + max(0, extra_count)
            used_chars = usage["chars"] + max(0, extra_chars)
            if max_count > 0 and (used_count + max(1, needed_count)) > max_count:
                return (
                    "daily_count_limit",
                    f"今日主动语音次数已达上限（{used_count}/{max_count} 次），请改用文字回复。",
                    f"已达今日发送次数上限 {used_count}/{max_count}",
                )
            if max_chars > 0 and (used_chars + spoken_length) > max_chars:
                return (
                    "daily_chars_limit",
                    f"今日语音字符额度不足（已用 {used_chars}/{max_chars} 字），请改用文字回复。",
                    f"超出今日字符上限 {used_chars}+{spoken_length}/{max_chars}",
                )

        return None

    async def _synthesize_and_send(
        self,
        *,
        text: str,
        source: str,
        event: AstrMessageEvent | None = None,
        umo: str = "",
        enforce_enabled: bool = True,
        enforce_guards: bool = True,
    ) -> PipelineResult:
        cfg = self._sync_runtime_from_config()
        target_umo = umo or (
            str(getattr(event, "unified_msg_origin", "") or "") if event else ""
        )
        self._maybe_run_maintenance(cfg)

        async with self._get_session_lock(target_umo):
            return await self._synthesize_and_send_locked(
                cfg=cfg,
                text=text,
                source=source,
                event=event,
                target_umo=target_umo,
                enforce_enabled=enforce_enabled,
                enforce_guards=enforce_guards,
            )

    async def _synthesize_and_send_locked(
        self,
        *,
        cfg: dict[str, Any],
        text: str,
        source: str,
        event: AstrMessageEvent | None,
        target_umo: str,
        enforce_enabled: bool,
        enforce_guards: bool,
    ) -> PipelineResult:
        total_start = time.perf_counter_ns()
        provider_id = cfg["tts_provider_id"]
        reserved_date = ""
        reserved_count = 0
        reserved_chars = 0

        def _release_reservation(dc: int, dch: int) -> None:
            nonlocal reserved_count, reserved_chars
            take_c = min(reserved_count, max(0, dc))
            take_ch = min(reserved_chars, max(0, dch))
            reserved_count -= take_c
            reserved_chars -= take_ch
            if self._inflight_quota.get("date") == reserved_date:
                self._inflight_quota["count"] = max(
                    0, int(self._inflight_quota.get("count") or 0) - take_c
                )
                self._inflight_quota["chars"] = max(
                    0, int(self._inflight_quota.get("chars") or 0) - take_ch
                )

        def _record_and_return(
            ok: bool,
            message: str,
            *,
            status: str,
            error_code: str = "",
            error_message: str = "",
            logged_text: str = "",
            tts_ms: int = 0,
            transcode_ms: int = 0,
            send_ms: int = 0,
            transcoded: bool = False,
            audio_format: str = "",
            archive_source_path: Path | None = None,
            archive_mime_type: str = "",
            archive_duration_sec: int | None = None,
            used_emotion_tags: list[str] | None = None,
            degraded: bool = False,
            degraded_reason: str = "",
            start_ns: int | None = None,
        ) -> PipelineResult:
            record = self.history_store.add_record(
                source=source,
                umo=target_umo,
                text=logged_text if logged_text else str(text or ""),
                provider_id=provider_id,
                status=status,
                error_code=error_code,
                error_message=error_message,
                duration_ms=_elapsed_ms(start_ns if start_ns is not None else total_start),
                tts_ms=tts_ms,
                transcode_ms=transcode_ms,
                send_ms=send_ms,
                transcoded=transcoded,
                audio_format=audio_format,
                audio_source_path=archive_source_path if cfg["save_history_audio"] else None,
                audio_mime_type=archive_mime_type,
                audio_duration_sec=archive_duration_sec,
                emotion_tags=used_emotion_tags,
            )
            return PipelineResult(
                ok=ok,
                message=message,
                record=record,
                degraded=degraded,
                degraded_reason=degraded_reason,
            )

        try:
            # Step 1: Master switch & spoken text cleaning
            if enforce_enabled and not cfg["enabled"]:
                return _record_and_return(
                    False,
                    "主动语音功能当前已暂停，请直接用文字回复用户。",
                    status="blocked",
                    error_code="disabled",
                    error_message="主动语音总开关已关闭",
                )

            cleaned = clean_voice_text(
                text,
                clean_markdown=cfg["clean_markdown"],
                strip_stage_directions=cfg["strip_stage_directions"],
                max_text_length=cfg["max_text_length"],
                allow_emotion_tags=cfg["allow_emotion_tags"],
            )
            if cleaned.is_empty:
                return _record_and_return(
                    False,
                    "台词清洗后为空，无法合成语音，请改用文字回复。",
                    status="failed",
                    error_code="empty_text",
                    error_message="清洗后无有效口语文本",
                )

            chunks: list[CleanTextResult]
            if cleaned.exceeds_limit:
                if cfg.get("auto_split_long_text"):
                    chunks = split_voice_text(
                        text,
                        max_text_length=cfg["max_text_length"],
                        max_chunks=2,
                        clean_markdown=cfg["clean_markdown"],
                        strip_stage_directions=cfg["strip_stage_directions"],
                        allow_emotion_tags=cfg["allow_emotion_tags"],
                    )
                else:
                    chunks = []
                if not chunks:
                    return _record_and_return(
                        False,
                        f"台词长度为 {cleaned.cleaned_length} 字，超过上限 {cleaned.max_length} 字；请精简台词重试或直接文字回复。",
                        status="failed",
                        error_code="text_too_long",
                        error_message=f"台词 {cleaned.cleaned_length}/{cleaned.max_length} 字超限",
                        logged_text=cleaned.spoken_text or cleaned.cleaned_text,
                    )
            else:
                chunks = [cleaned]

            total_spoken_chars = sum(c.cleaned_length for c in chunks)
            needed_count = len(chunks)
            full_spoken_log = cleaned.spoken_text or cleaned.cleaned_text

            if enforce_guards:
                async with self._guard_lock:
                    today = _today_key()
                    if self._inflight_quota.get("date") != today:
                        self._inflight_quota = {"date": today, "count": 0, "chars": 0}
                    blocked = self._check_runtime_guards(
                        cfg,
                        event,
                        target_umo,
                        total_spoken_chars,
                        extra_count=int(self._inflight_quota.get("count") or 0),
                        extra_chars=int(self._inflight_quota.get("chars") or 0),
                        needed_count=needed_count,
                    )
                    if blocked is not None:
                        err_code, llm_msg, log_msg = blocked
                        return _record_and_return(
                            False,
                            llm_msg,
                            status="blocked",
                            error_code=err_code,
                            error_message=log_msg,
                            logged_text=full_spoken_log,
                        )
                    reserved_date = today
                    reserved_count = needed_count
                    reserved_chars = total_spoken_chars
                    self._inflight_quota["count"] += needed_count
                    self._inflight_quota["chars"] += total_spoken_chars

            # Step 2: Dual-level TTS provider resolution
            try:
                provider, resolved_id = await self._resolve_tts_provider(umo=target_umo or None)
                provider_id = resolved_id
            except LookupError as exc:
                await self._maybe_notify_user(cfg, event, "语音服务暂未就绪，我先用文字回复你。")
                return _record_and_return(
                    False,
                    f"{exc} 请改用正常文字回复。",
                    status="failed",
                    error_code="tts_not_found",
                    error_message=str(exc),
                    logged_text=full_spoken_log,
                )

            keep_tags, _ = self._should_keep_emotion_tags(
                cfg, provider=provider, provider_id=resolved_id
            )
            resolved_tg = resolve_telegram_target(self.context, event, target_umo)
            tg_client, chat_id, thread_id, _ = resolved_tg

            sent_results: list[PipelineResult] = []
            any_degraded = False
            last_degraded_reason = ""
            total_chunks = len(chunks)

            async with RecordingActionHeartbeat(
                tg_client,
                chat_id,
                thread_id,
                enabled=cfg["send_recording_action"],
            ):
                for idx, chunk in enumerate(chunks):
                    chunk_start = time.perf_counter_ns()
                    chunk_spoken_log = chunk.spoken_text or chunk.cleaned_text
                    tts_text = chunk.cleaned_text if keep_tags else chunk_spoken_log
                    used_tags = list(chunk.preserved_emotion_tags) if keep_tags else []

                    raw_audio_path: Path | None = None
                    transcoded_path: Path | None = None
                    tts_ms = 0
                    transcode_ms = 0
                    send_ms = 0
                    transcoded = False
                    audio_format = ""
                    degraded = False
                    degraded_reason = ""
                    archive_source_path: Path | None = None
                    archive_mime_type = ""
                    archive_duration_sec: int | None = None

                    def _partial_fail(res: PipelineResult) -> PipelineResult:
                        if sent_results:
                            if source == "llm_tool" and target_umo:
                                self._last_voice_ts[target_umo] = time.monotonic()
                            return PipelineResult(
                                ok=False,
                                message=(
                                    f"第 1 段语音已发送成功，第 {idx + 1} 段发送失败，"
                                    "请仅用文字补充后半段内容，切勿重复已发送的前半段。"
                                ),
                                record=res.record,
                                degraded=res.degraded,
                                degraded_reason=res.degraded_reason,
                            )
                        return res

                    try:
                        # Step 3: Async TTS synthesis with timeout guard
                        tts_start = time.perf_counter_ns()
                        try:
                            audio_result = await asyncio.wait_for(
                                provider.get_audio(tts_text),
                                timeout=cfg["tts_timeout_sec"],
                            )
                        except asyncio.TimeoutError:
                            tts_ms = _elapsed_ms(tts_start)
                            await self._maybe_notify_user(
                                cfg, event, "语音合成超时，我先发文字给你。"
                            )
                            return _partial_fail(
                                _record_and_return(
                                    False,
                                    "语音合成超时，请直接改用正常文字回复。",
                                    status="failed",
                                    error_code="tts_timeout",
                                    error_message=f"TTS 合成超过 {cfg['tts_timeout_sec']}s 超时",
                                    logged_text=chunk_spoken_log,
                                    tts_ms=tts_ms,
                                    used_emotion_tags=used_tags,
                                    start_ns=chunk_start,
                                )
                            )
                        except Exception as exc:
                            tts_ms = _elapsed_ms(tts_start)
                            logger.warning(f"[{PLUGIN_NAME}] TTS synthesis failed: {exc}")
                            await self._maybe_notify_user(
                                cfg, event, "语音合成失败，我先发文字给你。"
                            )
                            return _partial_fail(
                                _record_and_return(
                                    False,
                                    "语音合成暂时失败，请直接改用正常文字回复。",
                                    status="failed",
                                    error_code="tts_error",
                                    error_message=str(exc),
                                    logged_text=chunk_spoken_log,
                                    tts_ms=tts_ms,
                                    used_emotion_tags=used_tags,
                                    start_ns=chunk_start,
                                )
                            )
                        tts_ms = _elapsed_ms(tts_start)

                        if not audio_result:
                            return _partial_fail(
                                _record_and_return(
                                    False,
                                    "TTS 未返回有效音频文件路径，请改用正常文字回复。",
                                    status="failed",
                                    error_code="tts_empty_output",
                                    error_message="TTS 返回空路径",
                                    logged_text=chunk_spoken_log,
                                    tts_ms=tts_ms,
                                    used_emotion_tags=used_tags,
                                    start_ns=chunk_start,
                                )
                            )

                        raw_audio_path = Path(str(audio_result))
                        if not raw_audio_path.exists() or raw_audio_path.stat().st_size == 0:
                            return _partial_fail(
                                _record_and_return(
                                    False,
                                    "TTS 生成的音频文件不存在或为空，请改用正常文字回复。",
                                    status="failed",
                                    error_code="tts_empty_output",
                                    error_message=f"音频文件不存在或为空: {raw_audio_path}",
                                    logged_text=chunk_spoken_log,
                                    tts_ms=tts_ms,
                                    used_emotion_tags=used_tags,
                                    start_ns=chunk_start,
                                )
                            )

                        probe = detect_audio_format(raw_audio_path)
                        final_path = raw_audio_path
                        audio_format = probe.fmt
                        final_is_ogg_opus = probe.is_ogg_opus
                        archive_source_path = raw_audio_path
                        archive_mime_type = probe.mime_type

                        # Step 4: Async OGG/Opus transcode (plus leading silence anti-pop padding)
                        need_transcode = cfg["enable_transcode_ogg"] and (
                            not probe.is_ogg_opus or cfg["leading_silence_ms"] > 0
                        )
                        if need_transcode:
                            tc_start = time.perf_counter_ns()
                            try:
                                transcoded_path = await self.audio_manager.transcode_to_ogg_opus(
                                    raw_audio_path,
                                    ffmpeg_path=cfg["ffmpeg_path"],
                                    timeout_sec=cfg["ffmpeg_timeout_sec"],
                                    leading_silence_ms=cfg["leading_silence_ms"],
                                )
                                transcode_ms = _elapsed_ms(tc_start)
                                final_path = transcoded_path
                                transcoded = True
                                audio_format = "ogg"
                                final_is_ogg_opus = True
                                archive_source_path = transcoded_path
                                archive_mime_type = "audio/ogg"
                            except FfmpegMissingError as exc:
                                transcode_ms = _elapsed_ms(tc_start)
                                if probe.is_ogg_opus:
                                    logger.debug(
                                        f"[{PLUGIN_NAME}] Skip leading silence padding because ffmpeg/PyAV missing; sending raw OGG"
                                    )
                                elif cfg["fallback_send_raw_on_no_ffmpeg"]:
                                    degraded = True
                                    degraded_reason = (
                                        f"未检测到 ffmpeg 或 PyAV，已降级发送原始 {probe.fmt.upper()} 音频"
                                        "（Telegram 客户端可能将其显示为文件而非语音气泡）"
                                    )
                                    logger.warning(
                                        f"[{PLUGIN_NAME}] ffmpeg/PyAV missing, falling back to raw audio ({probe.fmt})"
                                    )
                                else:
                                    await self._maybe_notify_user(
                                        cfg, event, "语音转码工具不可用，已切回文字。"
                                    )
                                    return _partial_fail(
                                        _record_and_return(
                                            False,
                                            "系统缺少 ffmpeg 转码环境，请改用正常文字回复。",
                                            status="failed",
                                            error_code="ffmpeg_missing",
                                            error_message=str(exc),
                                            logged_text=chunk_spoken_log,
                                            tts_ms=tts_ms,
                                            transcode_ms=transcode_ms,
                                            audio_format=audio_format,
                                            used_emotion_tags=used_tags,
                                            start_ns=chunk_start,
                                        )
                                    )
                            except TranscodeTimeoutError as exc:
                                transcode_ms = _elapsed_ms(tc_start)
                                if probe.is_ogg_opus:
                                    logger.warning(
                                        f"[{PLUGIN_NAME}] Leading silence padding timed out; falling back to raw OGG"
                                    )
                                else:
                                    await self._maybe_notify_user(
                                        cfg, event, "语音转码超时，我先发文字给你。"
                                    )
                                    return _partial_fail(
                                        _record_and_return(
                                            False,
                                            "语音转码超时，请直接改用正常文字回复。",
                                            status="failed",
                                            error_code="ffmpeg_timeout",
                                            error_message=str(exc),
                                            logged_text=chunk_spoken_log,
                                            tts_ms=tts_ms,
                                            transcode_ms=transcode_ms,
                                            audio_format=audio_format,
                                            used_emotion_tags=used_tags,
                                            start_ns=chunk_start,
                                        )
                                    )
                            except TranscodeError as exc:
                                transcode_ms = _elapsed_ms(tc_start)
                                if probe.is_ogg_opus:
                                    logger.warning(
                                        f"[{PLUGIN_NAME}] Leading silence padding failed; falling back to raw OGG: {exc}"
                                    )
                                else:
                                    logger.warning(f"[{PLUGIN_NAME}] ffmpeg transcode failed: {exc}")
                                    await self._maybe_notify_user(
                                        cfg, event, "语音转码失败，我先发文字给你。"
                                    )
                                    return _partial_fail(
                                        _record_and_return(
                                            False,
                                            "语音转码失败，请直接改用正常文字回复。",
                                            status="failed",
                                            error_code="ffmpeg_error",
                                            error_message=str(exc),
                                            logged_text=chunk_spoken_log,
                                            tts_ms=tts_ms,
                                            transcode_ms=transcode_ms,
                                            audio_format=audio_format,
                                            used_emotion_tags=used_tags,
                                            start_ns=chunk_start,
                                        )
                                    )

                        if final_is_ogg_opus and final_path.exists():
                            archive_duration_sec = probe_ogg_opus_duration_sec(final_path)

                        # Step 5: Send native Telegram voice bubble or Record component
                        send_start = time.perf_counter_ns()
                        try:
                            await deliver_voice_bubble(
                                context=self.context,
                                message_chain_cls=MessageChain,
                                record_cls=Record,
                                final_path=final_path,
                                is_ogg_opus=final_is_ogg_opus,
                                event=event,
                                target_umo=target_umo,
                                reply_to_in_group=cfg["reply_to_in_group"],
                                resolved_target=resolved_tg,
                                timeout_sec=cfg["send_timeout_sec"],
                            )
                        except asyncio.TimeoutError:
                            send_ms = _elapsed_ms(send_start)
                            logger.warning(
                                f"[{PLUGIN_NAME}] Sending voice bubble timed out after {cfg['send_timeout_sec']}s"
                            )
                            await self._maybe_notify_user(
                                cfg, event, "语音消息发送超时，我先用文字回复。"
                            )
                            return _partial_fail(
                                _record_and_return(
                                    False,
                                    "语音消息发送超时，请直接用正常文字回复。",
                                    status="failed",
                                    error_code="send_timeout",
                                    error_message=f"Telegram 发送超过 {cfg['send_timeout_sec']}s 超时",
                                    logged_text=chunk_spoken_log,
                                    tts_ms=tts_ms,
                                    transcode_ms=transcode_ms,
                                    send_ms=send_ms,
                                    transcoded=transcoded,
                                    audio_format=audio_format,
                                    archive_source_path=archive_source_path,
                                    archive_mime_type=archive_mime_type,
                                    archive_duration_sec=archive_duration_sec,
                                    used_emotion_tags=used_tags,
                                    start_ns=chunk_start,
                                )
                            )
                        except Exception as exc:
                            send_ms = _elapsed_ms(send_start)
                            if _is_voice_forbidden_error(exc):
                                await self._maybe_notify_user(
                                    cfg,
                                    event,
                                    "对方在 Telegram 隐私设置中限制了语音消息接收，我改用文字回复你。",
                                )
                                return _partial_fail(
                                    _record_and_return(
                                        False,
                                        "发送失败：对方 Telegram 隐私设置禁止接收语音消息（Voice_messages_forbidden）。请直接用文字回复，不要再尝试发送语音。",
                                        status="failed",
                                        error_code="Voice_messages_forbidden",
                                        error_message="对方 Telegram 隐私设置禁止接收语音消息 (Voice_messages_forbidden)",
                                        logged_text=chunk_spoken_log,
                                        tts_ms=tts_ms,
                                        transcode_ms=transcode_ms,
                                        send_ms=send_ms,
                                        transcoded=transcoded,
                                        audio_format=audio_format,
                                        archive_source_path=archive_source_path,
                                        archive_mime_type=archive_mime_type,
                                        archive_duration_sec=archive_duration_sec,
                                        used_emotion_tags=used_tags,
                                        start_ns=chunk_start,
                                    )
                                )
                            logger.warning(f"[{PLUGIN_NAME}] Failed to send voice bubble: {exc}")
                            await self._maybe_notify_user(
                                cfg, event, "语音消息发送失败，我先用文字回复。"
                            )
                            return _partial_fail(
                                _record_and_return(
                                    False,
                                    "语音消息发送失败，请直接用正常文字回复。",
                                    status="failed",
                                    error_code="send_error",
                                    error_message=str(exc),
                                    logged_text=chunk_spoken_log,
                                    tts_ms=tts_ms,
                                    transcode_ms=transcode_ms,
                                    send_ms=send_ms,
                                    transcoded=transcoded,
                                    audio_format=audio_format,
                                    archive_source_path=archive_source_path,
                                    archive_mime_type=archive_mime_type,
                                    archive_duration_sec=archive_duration_sec,
                                    used_emotion_tags=used_tags,
                                    start_ns=chunk_start,
                                )
                            )
                        send_ms = _elapsed_ms(send_start)

                        # Chunk delivered: record usage and history immediately
                        self.history_store.record_usage(chunk.cleaned_length)
                        _release_reservation(1, chunk.cleaned_length)

                        if degraded:
                            any_degraded = True
                            last_degraded_reason = degraded_reason

                        chunk_receipt = (
                            f"语音气泡已发送成功（{chunk.cleaned_length}字，"
                            f"{'OGG/Opus' if final_is_ogg_opus else audio_format.upper()}）。"
                            "请勿在后续文字回复中重复念过的台词。"
                        )
                        if (
                            total_chunks == 1
                            and source == "llm_tool"
                            and keep_tags
                            and chunk.stripped_stage_directions
                            and not used_tags
                        ):
                            chunk_receipt += (
                                "（提示：刚才台词中的括号/星号动作旁白已被自动过滤，"
                                "下次表达语气请直接用 [...] 或 <whisper>...</whisper> 标签。）"
                            )

                        chunk_res = _record_and_return(
                            True,
                            chunk_receipt,
                            status="success",
                            error_code="degraded_raw_audio" if degraded else "",
                            error_message=degraded_reason if degraded else "",
                            logged_text=chunk_spoken_log,
                            tts_ms=tts_ms,
                            transcode_ms=transcode_ms,
                            send_ms=send_ms,
                            transcoded=transcoded,
                            audio_format=audio_format,
                            archive_source_path=archive_source_path,
                            archive_mime_type=archive_mime_type,
                            archive_duration_sec=archive_duration_sec,
                            used_emotion_tags=used_tags,
                            degraded=degraded,
                            degraded_reason=degraded_reason,
                            start_ns=chunk_start,
                        )
                        sent_results.append(chunk_res)
                    finally:
                        self.audio_manager.safe_remove_file(
                            transcoded_path, allow_external_temp=True
                        )
                        self.audio_manager.safe_remove_file(
                            raw_audio_path, allow_external_temp=True
                        )

            # Step 6: Update AI-only cooldown & return final receipt
            if source == "llm_tool" and target_umo:
                self._last_voice_ts[target_umo] = time.monotonic()

            if total_chunks == 1:
                return sent_results[0]

            combined_msg = (
                f"语音气泡已拆分为 {total_chunks} 条发送成功（共 {total_spoken_chars} 字）。"
                "请勿在后续文字回复中重复念过的台词。"
            )
            return PipelineResult(
                ok=True,
                message=combined_msg,
                record=sent_results[-1].record,
                degraded=any_degraded,
                degraded_reason=last_degraded_reason,
            )
        finally:
            if reserved_count > 0 or reserved_chars > 0:
                _release_reservation(reserved_count, reserved_chars)

    async def resend_history_audio(
        self, record_id: str, target_umo: str = ""
    ) -> PipelineResult:
        """Resend an archived audio file to Telegram without re-synthesizing via TTS."""
        cfg = self.get_effective_config()
        rec = self.history_store.get_record(record_id)
        found = self.history_store.get_audio_file(record_id)
        if rec is None or found is None:
            return PipelineResult(
                ok=False,
                message="该记录未保存语音文件或已被清理",
                record={},
            )

        audio_path, _mime_type, _filename = found
        umo = (target_umo or str(rec.get("umo") or "")).strip()
        if not umo:
            return PipelineResult(
                ok=False,
                message="缺少目标会话 UMO",
                record={},
            )

        probe = detect_audio_format(audio_path)
        resolved_tg = resolve_telegram_target(self.context, None, umo)
        tg_client, chat_id, thread_id, _ = resolved_tg
        start_ns = time.perf_counter_ns()
        send_start = time.perf_counter_ns()
        logged_text = str(rec.get("full_text") or rec.get("text_preview") or "")
        provider_id = str(rec.get("provider_id") or "")
        emotion_tags = list(rec.get("emotion_tags") or [])

        try:
            async with RecordingActionHeartbeat(
                tg_client,
                chat_id,
                thread_id,
                enabled=cfg["send_recording_action"],
            ):
                await deliver_voice_bubble(
                    context=self.context,
                    message_chain_cls=MessageChain,
                    record_cls=Record,
                    final_path=audio_path,
                    is_ogg_opus=probe.is_ogg_opus,
                    event=None,
                    target_umo=umo,
                    reply_to_in_group=cfg["reply_to_in_group"],
                    resolved_target=resolved_tg,
                    timeout_sec=cfg["send_timeout_sec"],
                )
        except asyncio.TimeoutError:
            send_ms = _elapsed_ms(send_start)
            fail_rec = self.history_store.add_record(
                source="panel_resend",
                umo=umo,
                text=logged_text,
                provider_id=provider_id,
                status="failed",
                error_code="send_timeout",
                error_message=f"Telegram 发送超过 {cfg['send_timeout_sec']}s 超时",
                duration_ms=_elapsed_ms(start_ns),
                send_ms=send_ms,
                audio_format=probe.fmt,
                audio_source_path=None,
                emotion_tags=emotion_tags,
            )
            return PipelineResult(ok=False, message="存档语音重发超时", record=fail_rec)
        except Exception as exc:
            send_ms = _elapsed_ms(send_start)
            err_code = "Voice_messages_forbidden" if _is_voice_forbidden_error(exc) else "send_error"
            fail_rec = self.history_store.add_record(
                source="panel_resend",
                umo=umo,
                text=logged_text,
                provider_id=provider_id,
                status="failed",
                error_code=err_code,
                error_message=str(exc),
                duration_ms=_elapsed_ms(start_ns),
                send_ms=send_ms,
                audio_format=probe.fmt,
                audio_source_path=None,
                emotion_tags=emotion_tags,
            )
            return PipelineResult(ok=False, message=f"重发失败：{exc}", record=fail_rec)

        send_ms = _elapsed_ms(send_start)
        ok_rec = self.history_store.add_record(
            source="panel_resend",
            umo=umo,
            text=logged_text,
            provider_id=provider_id,
            status="success",
            duration_ms=_elapsed_ms(start_ns),
            send_ms=send_ms,
            transcoded=probe.is_ogg_opus,
            audio_format=probe.fmt,
            audio_source_path=None,
            emotion_tags=emotion_tags,
        )
        return PipelineResult(ok=True, message="存档语音已重发到目标会话", record=ok_rec)

    # Delegation wrappers for direct unit/integration testing
    async def api_status(self):
        return await self.web_api.api_status()

    async def api_config(self):
        return await self.web_api.api_config()

    async def api_preview_clean(self):
        return await self.web_api.api_preview_clean()

    async def api_test_synthesize(self):
        return await self.web_api.api_test_synthesize()

    async def api_test_send(self):
        return await self.web_api.api_test_send()

    async def api_history(self):
        return await self.web_api.api_history()

    async def api_history_audio(self):
        return await self.web_api.api_history_audio()

    async def api_history_star(self):
        return await self.web_api.api_history_star()

    async def api_history_delete(self):
        return await self.web_api.api_history_delete()

    async def api_history_clear(self):
        return await self.web_api.api_history_clear()

    async def api_history_resend(self):
        return await self.web_api.api_history_resend()

    async def terminate(self) -> None:
        if _PLUGIN_REGISTRY.get(PLUGIN_NAME) is self:
            _PLUGIN_REGISTRY.pop(PLUGIN_NAME, None)
        remove_fn = getattr(self.context, "remove_llm_tools", None)
        if callable(remove_fn):
            try:
                remove_fn(self._voice_tool.name)
            except Exception:
                pass
        self.audio_manager.cleanup_expired_files(max_age_sec=600)
