from __future__ import annotations

import asyncio
import base64
from collections.abc import MutableMapping
from dataclasses import dataclass as std_dataclass
import json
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
from astrbot.api.web import json_response, request

try:
    from astrbot.api.web import error_response
except ImportError:
    error_response = None

try:
    from .audio_utils import (
        AudioManager,
        FfmpegMissingError,
        TranscodeError,
        TranscodeTimeoutError,
        clean_voice_text,
        detect_audio_format,
        probe_ogg_opus_duration_sec,
    )
    from .history_store import HistoryStore
except ImportError:
    from audio_utils import (
        AudioManager,
        FfmpegMissingError,
        TranscodeError,
        TranscodeTimeoutError,
        clean_voice_text,
        detect_audio_format,
        probe_ogg_opus_duration_sec,
    )
    from history_store import HistoryStore


PLUGIN_NAME = "astrbot_plugin_active_voice"
PLUGIN_VERSION = "1.0.3"
MAX_PREVIEW_AUDIO_BYTES = 10 * 1024 * 1024  # 10 MB

BASIC_KEYS = (
    "enabled",
    "tts_provider_id",
    "trigger_mode",
    "max_text_length",
    "clean_markdown",
    "strip_stage_directions",
)

ADVANCED_KEYS = (
    "enable_transcode_ogg",
    "ffmpeg_path",
    "tts_timeout_sec",
    "ffmpeg_timeout_sec",
    "max_concurrent_transcodes",
    "fallback_send_raw_on_no_ffmpeg",
    "notify_user_on_failure",
)

DEFAULT_CONFIG: dict[str, Any] = {
    "enabled": True,
    "tts_provider_id": "",
    "trigger_mode": "ai_autonomous",
    "max_text_length": 180,
    "clean_markdown": True,
    "strip_stage_directions": True,
    "enable_transcode_ogg": True,
    "ffmpeg_path": "ffmpeg",
    "tts_timeout_sec": 30,
    "ffmpeg_timeout_sec": 20,
    "max_concurrent_transcodes": 2,
    "fallback_send_raw_on_no_ffmpeg": True,
    "notify_user_on_failure": False,
}

TOOL_DESC_AI_AUTONOMOUS = (
    "向当前对话发送一条真实的人声语音气泡消息（Telegram 语音气泡）。\n"
    "使用原则：\n"
    "1. 自主选择时机：当用户要求听声音，或你认为当前对话氛围适合用语音表达情绪"
    "（例如晚安、早安、关心、安抚、撒娇、开心分享）时，可以主动调用本工具；"
    "常规信息问答、长段解释或不需要声音的日常交流请直接用文字回复，不要每句都发语音。\n"
    "2. 口语台词规范：参数 text 必须是自然流畅的口语台词，禁止包含 Markdown 符号、代码块、网址或括号/星号动作旁白。\n"
    "3. 禁止复读：一旦工具返回发送成功，语音气泡就已经送达用户，接下来的文字回复中绝对不要把刚才念过的台词再原样打字重复一遍（可简短接话或只发一条极简确认）。\n"
    "4. 平滑降级：如果工具返回功能关闭、超长或合成发送失败，请直接用正常文字回复用户，不要暴露内部报错，也不要尝试调用命令行或脚本合成音频。"
)

TOOL_DESC_EXPLICIT_ONLY = (
    "向当前对话发送一条真实的人声语音气泡消息（Telegram 语音气泡）。\n"
    "使用原则：\n"
    "1. 仅限明确要求：当前模式为 explicit_only，只有当用户明确要求发送语音、朗读或听你的声音时才允许调用本工具；"
    "平时请保持纯文字回复。\n"
    "2. 口语台词规范：参数 text 必须是自然流畅的口语台词，禁止包含 Markdown 符号、代码块、网址或括号/星号动作旁白。\n"
    "3. 禁止复读：一旦工具返回发送成功，语音气泡就已经送达用户，接下来的文字回复中绝对不要把刚才念过的台词再原样打字重复一遍。\n"
    "4. 平滑降级：如果工具返回功能关闭、超长或合成发送失败，请直接用正常文字回复用户，不要暴露内部报错，也不要尝试调用命令行或脚本合成音频。"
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


def _build_record_component(file_path: Path) -> Record:
    from_fs = getattr(Record, "fromFileSystem", None)
    if callable(from_fs):
        return from_fs(str(file_path))
    return Record(file=str(file_path))


def _parse_tg_chat_and_thread(raw_id: str) -> tuple[str | int | None, int | None]:
    raw = str(raw_id or "").strip()
    if not raw:
        return None, None
    thread_id: int | None = None
    chat_part = raw
    if "#" in raw:
        chat_part, thread_part = raw.split("#", 1)
        chat_part = chat_part.strip()
        thread_part = thread_part.strip()
        if thread_part:
            try:
                thread_id = int(thread_part)
            except ValueError:
                thread_id = None
    if not chat_part:
        return None, thread_id
    try:
        return int(chat_part), thread_id
    except ValueError:
        return chat_part, thread_id


def _is_voice_forbidden_error(exc: Exception) -> bool:
    text = str(exc or "").lower()
    return "voice_messages_forbidden" in text or "voice messages forbidden" in text


def _respond_json(payload: dict[str, Any], status_code: int = 200):
    """Return an AstrBot Web API JSON response without relying on unsupported kwargs."""
    if status_code == 200:
        return json_response(payload)
    try:
        return json_response(payload, status_code=status_code)
    except TypeError:
        if callable(error_response):
            err_msg = str(
                payload.get("error") or payload.get("message") or "Request failed"
            )
            try:
                return error_response(err_msg, status_code=status_code)
            except TypeError:
                return error_response(err_msg)
        return json_response(payload)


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
        self._register_web_apis()

    def _register_web_apis(self) -> None:
        routes = [
            (f"/{PLUGIN_NAME}/status", self.api_status, ["GET"], "Active voice status"),
            (f"/{PLUGIN_NAME}/config", self.api_config, ["POST"], "Update active voice config"),
            (f"/{PLUGIN_NAME}/preview-clean", self.api_preview_clean, ["POST"], "Preview cleaned spoken text"),
            (f"/{PLUGIN_NAME}/test-synthesize", self.api_test_synthesize, ["POST"], "Synthesize preview audio"),
            (f"/{PLUGIN_NAME}/test-send", self.api_test_send, ["POST"], "Test send voice bubble to session"),
            (f"/{PLUGIN_NAME}/history", self.api_history, ["GET"], "List voice history ledger"),
            (f"/{PLUGIN_NAME}/history/clear", self.api_history_clear, ["POST"], "Clear voice history ledger"),
        ]
        for route, handler, methods, desc in routes:
            self.context.register_web_api(route, handler, methods, desc)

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

        return {
            "enabled": _coerce_bool(_pick("enabled"), True),
            "tts_provider_id": str(_pick("tts_provider_id") or "").strip(),
            "trigger_mode": trigger_mode,
            "max_text_length": _coerce_int(_pick("max_text_length"), 180, 10, 1000),
            "clean_markdown": _coerce_bool(_pick("clean_markdown"), True),
            "strip_stage_directions": _coerce_bool(_pick("strip_stage_directions"), True),
            "enable_transcode_ogg": _coerce_bool(_pick("enable_transcode_ogg", True), True),
            "ffmpeg_path": (str(_pick("ffmpeg_path", True) or "ffmpeg").strip() or "ffmpeg"),
            "tts_timeout_sec": _coerce_int(_pick("tts_timeout_sec", True), 30, 3, 180),
            "ffmpeg_timeout_sec": _coerce_int(_pick("ffmpeg_timeout_sec", True), 20, 3, 120),
            "max_concurrent_transcodes": _coerce_int(
                _pick("max_concurrent_transcodes", True), 2, 1, 8
            ),
            "fallback_send_raw_on_no_ffmpeg": _coerce_bool(
                _pick("fallback_send_raw_on_no_ffmpeg", True), True
            ),
            "notify_user_on_failure": _coerce_bool(
                _pick("notify_user_on_failure", True), False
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

        normalized = {
            "enabled": _coerce_bool(merged["enabled"], current["enabled"]),
            "tts_provider_id": str(merged.get("tts_provider_id") or "").strip(),
            "trigger_mode": trigger_mode,
            "max_text_length": _coerce_int(
                merged["max_text_length"], current["max_text_length"], 10, 1000
            ),
            "clean_markdown": _coerce_bool(
                merged["clean_markdown"], current["clean_markdown"]
            ),
            "strip_stage_directions": _coerce_bool(
                merged["strip_stage_directions"], current["strip_stage_directions"]
            ),
            "enable_transcode_ogg": _coerce_bool(
                merged["enable_transcode_ogg"], current["enable_transcode_ogg"]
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
            "notify_user_on_failure": _coerce_bool(
                merged["notify_user_on_failure"], current["notify_user_on_failure"]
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

    def _build_tool_description(self, cfg: dict[str, Any] | None = None) -> str:
        eff = cfg or self.get_effective_config()
        if eff.get("trigger_mode") == "explicit_only":
            return TOOL_DESC_EXPLICIT_ONLY
        return TOOL_DESC_AI_AUTONOMOUS

    @filter.event_message_type(filter.EventMessageType.ALL)
    async def _observe_active_session(self, event: AstrMessageEvent) -> None:
        """Passively record recent session UMO & label without altering propagation."""
        try:
            umo = str(getattr(event, "unified_msg_origin", "") or "").strip()
            if not umo:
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

            self.history_store.record_session(umo=umo, platform=platform, label=label)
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

    def _resolve_telegram_target(
        self,
        event: AstrMessageEvent | None,
        target_umo: str,
    ) -> tuple[Any | None, str | int | None, int | None]:
        """Resolve (tg_client, chat_id, message_thread_id) for direct send_voice."""
        umo_str = str(target_umo or "").strip()
        is_tg = umo_str.lower().startswith("telegram")
        if not is_tg and event is not None:
            get_plat = getattr(event, "get_platform_name", None)
            if callable(get_plat) and str(get_plat() or "").lower() == "telegram":
                is_tg = True
        if not is_tg:
            return None, None, None

        chat_id: str | int | None = None
        thread_id: int | None = None

        if event is not None:
            for attr in ("get_group_id", "get_sender_id"):
                getter = getattr(event, attr, None)
                if callable(getter):
                    raw = str(getter() or "").strip()
                    if raw:
                        chat_id, thread_id = _parse_tg_chat_and_thread(raw)
                        if chat_id is not None:
                            break
            client = getattr(event, "client", None)
            if client is not None and callable(getattr(client, "send_voice", None)) and chat_id is not None:
                return client, chat_id, thread_id

        parts = umo_str.split(":", 2)
        platform_id = parts[0] if len(parts) >= 1 else ""
        if chat_id is None and len(parts) == 3:
            chat_id, thread_id = _parse_tg_chat_and_thread(parts[2])

        if chat_id is None:
            return None, None, None

        candidates: list[Any] = []
        get_plat_fn = getattr(self.context, "get_platform", None)
        if callable(get_plat_fn) and platform_id:
            try:
                inst = get_plat_fn(platform_id)
                if inst is not None:
                    candidates.append(inst)
            except Exception:
                pass

        pm = getattr(self.context, "platform_manager", None)
        if pm is not None:
            get_insts = getattr(pm, "get_insts", None)
            if callable(get_insts):
                try:
                    for inst in get_insts() or []:
                        candidates.append(inst)
                except Exception:
                    pass

        for inst in candidates:
            meta_fn = getattr(inst, "meta", None)
            inst_pid = ""
            inst_pname = ""
            try:
                meta = meta_fn() if callable(meta_fn) else meta_fn
                if meta is not None:
                    inst_pid = str(getattr(meta, "id", "") or "")
                    inst_pname = str(getattr(meta, "name", "") or "").lower()
            except Exception:
                pass

            if platform_id and inst_pid and inst_pid != platform_id and inst_pname != "telegram":
                continue

            client = getattr(inst, "client", None)
            if client is not None and callable(getattr(client, "send_voice", None)):
                return client, chat_id, thread_id

        return None, None, None

    async def _deliver_voice_bubble(
        self,
        *,
        final_path: Path,
        is_ogg_opus: bool,
        event: AstrMessageEvent | None,
        target_umo: str,
    ) -> None:
        tg_client, chat_id, thread_id = self._resolve_telegram_target(event, target_umo)
        if tg_client is not None and chat_id is not None and is_ogg_opus:
            duration_sec = probe_ogg_opus_duration_sec(final_path)
            send_kwargs: dict[str, Any] = {}
            if duration_sec is not None:
                send_kwargs["duration"] = duration_sec
            if thread_id is not None:
                send_kwargs["message_thread_id"] = thread_id
            with final_path.open("rb") as fh:
                await tg_client.send_voice(chat_id=chat_id, voice=fh, **send_kwargs)
            return

        chain = MessageChain([_build_record_component(final_path)])
        if event is not None:
            await event.send(chain)
        elif target_umo:
            await self.context.send_message(target_umo, chain)
        else:
            raise ValueError("缺少目标会话 event 或 umo")

    async def _synthesize_and_send(
        self,
        *,
        text: str,
        source: str,
        event: AstrMessageEvent | None = None,
        umo: str = "",
        enforce_enabled: bool = True,
    ) -> PipelineResult:
        total_start = time.perf_counter_ns()
        cfg = self.get_effective_config()
        target_umo = umo or (
            str(getattr(event, "unified_msg_origin", "") or "") if event else ""
        )

        raw_audio_path: Path | None = None
        transcoded_path: Path | None = None
        provider_id = cfg["tts_provider_id"]
        tts_ms = 0
        transcode_ms = 0
        send_ms = 0
        transcoded = False
        audio_format = ""
        degraded = False
        degraded_reason = ""

        def _record_and_return(
            ok: bool,
            message: str,
            *,
            status: str,
            error_code: str = "",
            error_message: str = "",
            logged_text: str = "",
        ) -> PipelineResult:
            record = self.history_store.add_record(
                source=source,
                umo=target_umo,
                text=logged_text if logged_text else str(text or ""),
                provider_id=provider_id,
                status=status,
                error_code=error_code,
                error_message=error_message,
                duration_ms=_elapsed_ms(total_start),
                tts_ms=tts_ms,
                transcode_ms=transcode_ms,
                send_ms=send_ms,
                transcoded=transcoded,
                audio_format=audio_format,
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
            )
            if cleaned.is_empty:
                return _record_and_return(
                    False,
                    "台词清洗后为空，无法合成语音，请改用文字回复。",
                    status="failed",
                    error_code="empty_text",
                    error_message="清洗后无有效口语文本",
                )
            if cleaned.exceeds_limit:
                return _record_and_return(
                    False,
                    f"台词长度为 {cleaned.cleaned_length} 字，超过上限 {cleaned.max_length} 字；请精简台词重试或直接文字回复。",
                    status="failed",
                    error_code="text_too_long",
                    error_message=f"台词 {cleaned.cleaned_length}/{cleaned.max_length} 字超限",
                    logged_text=cleaned.cleaned_text,
                )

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
                    logged_text=cleaned.cleaned_text,
                )

            # Step 3: Async TTS synthesis with timeout guard
            tts_start = time.perf_counter_ns()
            try:
                audio_result = await asyncio.wait_for(
                    provider.get_audio(cleaned.cleaned_text),
                    timeout=cfg["tts_timeout_sec"],
                )
            except asyncio.TimeoutError:
                tts_ms = _elapsed_ms(tts_start)
                await self._maybe_notify_user(cfg, event, "语音合成超时，我先发文字给你。")
                return _record_and_return(
                    False,
                    "语音合成超时，请直接改用正常文字回复。",
                    status="failed",
                    error_code="tts_timeout",
                    error_message=f"TTS 合成超过 {cfg['tts_timeout_sec']}s 超时",
                    logged_text=cleaned.cleaned_text,
                )
            except Exception as exc:
                tts_ms = _elapsed_ms(tts_start)
                logger.warning(f"[{PLUGIN_NAME}] TTS synthesis failed: {exc}")
                await self._maybe_notify_user(cfg, event, "语音合成失败，我先发文字给你。")
                return _record_and_return(
                    False,
                    "语音合成暂时失败，请直接改用正常文字回复。",
                    status="failed",
                    error_code="tts_error",
                    error_message=str(exc),
                    logged_text=cleaned.cleaned_text,
                )
            tts_ms = _elapsed_ms(tts_start)

            if not audio_result:
                return _record_and_return(
                    False,
                    "TTS 未返回有效音频文件路径，请改用正常文字回复。",
                    status="failed",
                    error_code="tts_empty_output",
                    error_message="TTS 返回空路径",
                    logged_text=cleaned.cleaned_text,
                )

            raw_audio_path = Path(str(audio_result))
            if not raw_audio_path.exists() or raw_audio_path.stat().st_size == 0:
                return _record_and_return(
                    False,
                    "TTS 生成的音频文件不存在或为空，请改用正常文字回复。",
                    status="failed",
                    error_code="tts_empty_output",
                    error_message=f"音频文件不存在或为空: {raw_audio_path}",
                    logged_text=cleaned.cleaned_text,
                )

            probe = detect_audio_format(raw_audio_path)
            final_path = raw_audio_path
            audio_format = probe.fmt
            final_is_ogg_opus = probe.is_ogg_opus

            # Step 4: Async OGG/Opus transcode under semaphore & timeout
            if cfg["enable_transcode_ogg"] and not probe.is_ogg_opus:
                tc_start = time.perf_counter_ns()
                try:
                    transcoded_path = await self.audio_manager.transcode_to_ogg_opus(
                        raw_audio_path,
                        ffmpeg_path=cfg["ffmpeg_path"],
                        timeout_sec=cfg["ffmpeg_timeout_sec"],
                    )
                    transcode_ms = _elapsed_ms(tc_start)
                    final_path = transcoded_path
                    transcoded = True
                    audio_format = "ogg"
                    final_is_ogg_opus = True
                except FfmpegMissingError as exc:
                    transcode_ms = _elapsed_ms(tc_start)
                    if cfg["fallback_send_raw_on_no_ffmpeg"]:
                        degraded = True
                        degraded_reason = (
                            f"未检测到 ffmpeg 或 PyAV，已降级发送原始 {probe.fmt.upper()} 音频"
                            "（Telegram 客户端可能将其显示为文件而非语音气泡）"
                        )
                        logger.warning(
                            f"[{PLUGIN_NAME}] ffmpeg/PyAV missing, falling back to raw audio ({probe.fmt})"
                        )
                    else:
                        await self._maybe_notify_user(cfg, event, "语音转码工具不可用，已切回文字。")
                        return _record_and_return(
                            False,
                            "系统缺少 ffmpeg 转码环境，请改用正常文字回复。",
                            status="failed",
                            error_code="ffmpeg_missing",
                            error_message=str(exc),
                            logged_text=cleaned.cleaned_text,
                        )
                except TranscodeTimeoutError as exc:
                    transcode_ms = _elapsed_ms(tc_start)
                    await self._maybe_notify_user(cfg, event, "语音转码超时，我先发文字给你。")
                    return _record_and_return(
                        False,
                        "语音转码超时，请直接改用正常文字回复。",
                        status="failed",
                        error_code="ffmpeg_timeout",
                        error_message=str(exc),
                        logged_text=cleaned.cleaned_text,
                    )
                except TranscodeError as exc:
                    transcode_ms = _elapsed_ms(tc_start)
                    logger.warning(f"[{PLUGIN_NAME}] ffmpeg transcode failed: {exc}")
                    await self._maybe_notify_user(cfg, event, "语音转码失败，我先发文字给你。")
                    return _record_and_return(
                        False,
                        "语音转码失败，请直接改用正常文字回复。",
                        status="failed",
                        error_code="ffmpeg_error",
                        error_message=str(exc),
                        logged_text=cleaned.cleaned_text,
                    )

            # Step 5: Send native Telegram voice bubble or Record component
            send_start = time.perf_counter_ns()
            try:
                await self._deliver_voice_bubble(
                    final_path=final_path,
                    is_ogg_opus=final_is_ogg_opus,
                    event=event,
                    target_umo=target_umo,
                )
            except Exception as exc:
                send_ms = _elapsed_ms(send_start)
                if _is_voice_forbidden_error(exc):
                    await self._maybe_notify_user(
                        cfg,
                        event,
                        "对方在 Telegram 隐私设置中限制了语音消息接收，我改用文字回复你。",
                    )
                    return _record_and_return(
                        False,
                        "发送失败：对方 Telegram 隐私设置禁止接收语音消息（Voice_messages_forbidden）。请直接用文字回复，不要再尝试发送语音。",
                        status="failed",
                        error_code="Voice_messages_forbidden",
                        error_message="对方 Telegram 隐私设置禁止接收语音消息 (Voice_messages_forbidden)",
                        logged_text=cleaned.cleaned_text,
                    )
                logger.warning(f"[{PLUGIN_NAME}] Failed to send voice bubble: {exc}")
                await self._maybe_notify_user(cfg, event, "语音消息发送失败，我先用文字回复。")
                return _record_and_return(
                    False,
                    "语音消息发送失败，请直接用正常文字回复。",
                    status="failed",
                    error_code="send_error",
                    error_message=str(exc),
                    logged_text=cleaned.cleaned_text,
                )
            send_ms = _elapsed_ms(send_start)

            # Step 6: Record ledger & return concise receipt
            receipt = (
                f"语音气泡已发送成功（{cleaned.cleaned_length}字，"
                f"{'OGG/Opus' if final_is_ogg_opus else audio_format.upper()}）。"
                "请勿在后续文字回复中重复念过的台词。"
            )
            return _record_and_return(
                True,
                receipt,
                status="success",
                error_code="degraded_raw_audio" if degraded else "",
                error_message=degraded_reason if degraded else "",
                logged_text=cleaned.cleaned_text,
            )
        finally:
            self.audio_manager.safe_remove_file(transcoded_path, allow_external_temp=True)
            self.audio_manager.safe_remove_file(raw_audio_path, allow_external_temp=True)

    @staticmethod
    async def _read_json_body() -> dict[str, Any]:
        json_reader = getattr(request, "json", None)
        if callable(json_reader):
            try:
                data = await json_reader(default={})
            except TypeError:
                data = await json_reader()
            if isinstance(data, dict):
                return data

        get_json = getattr(request, "get_json", None)
        if callable(get_json):
            try:
                data = await get_json(silent=True)
                if isinstance(data, dict):
                    return data
            except Exception:
                pass

        data_attr = getattr(request, "data", None)
        if isinstance(data_attr, (bytes, bytearray)):
            parsed = json.loads(data_attr.decode("utf-8"))
            return parsed if isinstance(parsed, dict) else {}
        if isinstance(data_attr, str) and data_attr.strip():
            parsed = json.loads(data_attr)
            return parsed if isinstance(parsed, dict) else {}
        return {}

    async def api_status(self):
        try:
            cfg = self.get_effective_config()
            providers = self._list_tts_providers()
            ffmpeg_info = await self.audio_manager.check_ffmpeg(cfg["ffmpeg_path"])
            temp_info = self.audio_manager.check_temp_dir()

            bound_id = cfg["tts_provider_id"]
            bound_provider = next((p for p in providers if p["id"] == bound_id), None)
            if bound_id:
                provider_state = "ready" if bound_provider is not None else "missing"
            else:
                provider_state = "auto_fallback" if providers else "missing"

            return _respond_json(
                {
                    "ok": True,
                    "plugin_name": PLUGIN_NAME,
                    "plugin_version": PLUGIN_VERSION,
                    "config": cfg,
                    "providers": providers,
                    "provider_status": {
                        "state": provider_state,
                        "bound_id": bound_id,
                        "bound_provider": bound_provider,
                    },
                    "ffmpeg": ffmpeg_info,
                    "temp_dir": temp_info,
                    "recent_sessions": self.history_store.list_sessions(),
                }
            )
        except Exception as exc:
            logger.exception(f"[{PLUGIN_NAME}] api_status failed: {exc}")
            return _respond_json(
                {"ok": False, "error": f"{type(exc).__name__}: {exc}"},
                status_code=500,
            )

    async def api_config(self):
        try:
            body = await self._read_json_body()
            updated = self.update_config(body)
            return _respond_json({"ok": True, "config": updated})
        except ValueError as exc:
            return _respond_json({"ok": False, "error": str(exc)}, status_code=400)
        except Exception as exc:
            logger.exception(f"[{PLUGIN_NAME}] Failed to save config: {exc}")
            return _respond_json(
                {"ok": False, "error": f"{type(exc).__name__}: {exc}"},
                status_code=500,
            )

    async def api_preview_clean(self):
        try:
            try:
                body = await self._read_json_body()
            except Exception:
                body = {}
            cfg = self.get_effective_config()
            text = str(body.get("text") or "")
            clean_md = _coerce_bool(body.get("clean_markdown"), cfg["clean_markdown"])
            strip_stage = _coerce_bool(
                body.get("strip_stage_directions"), cfg["strip_stage_directions"]
            )
            max_len = _coerce_int(body.get("max_text_length"), cfg["max_text_length"], 10, 1000)

            result = clean_voice_text(
                text,
                clean_markdown=clean_md,
                strip_stage_directions=strip_stage,
                max_text_length=max_len,
            )
            return _respond_json({"ok": True, **result.to_dict()})
        except Exception as exc:
            logger.exception(f"[{PLUGIN_NAME}] api_preview_clean failed: {exc}")
            return _respond_json(
                {"ok": False, "error": f"{type(exc).__name__}: {exc}"},
                status_code=500,
            )

    async def api_test_synthesize(self):
        try:
            try:
                body = await self._read_json_body()
            except Exception:
                return _respond_json(
                    {"ok": False, "error": "Invalid JSON body"},
                    status_code=400,
                )

            cfg = self.get_effective_config()
            raw_text = str(body.get("text") or "")
            clean_md = _coerce_bool(body.get("clean_markdown"), cfg["clean_markdown"])
            strip_stage = _coerce_bool(
                body.get("strip_stage_directions"), cfg["strip_stage_directions"]
            )
            max_len = _coerce_int(body.get("max_text_length"), cfg["max_text_length"], 10, 1000)
            override_pid = body.get("tts_provider_id")
            if override_pid is not None:
                override_pid = str(override_pid).strip()

            cleaned = clean_voice_text(
                raw_text,
                clean_markdown=clean_md,
                strip_stage_directions=strip_stage,
                max_text_length=max_len,
            )
            if cleaned.is_empty:
                return _respond_json(
                    {"ok": False, "error": "清洗后没有可朗读的口语文本"},
                    status_code=400,
                )
            if cleaned.exceeds_limit:
                return _respond_json(
                    {
                        "ok": False,
                        "error": f"台词长度为 {cleaned.cleaned_length} 字，超过上限 {cleaned.max_length} 字",
                    },
                    status_code=400,
                )

            try:
                provider, resolved_id = await self._resolve_tts_provider(
                    override_provider_id=override_pid
                )
            except LookupError as exc:
                return _respond_json({"ok": False, "error": str(exc)}, status_code=400)

            raw_audio_path: Path | None = None
            tts_start = time.perf_counter_ns()
            try:
                audio_result = await asyncio.wait_for(
                    provider.get_audio(cleaned.cleaned_text),
                    timeout=cfg["tts_timeout_sec"],
                )
                tts_ms = _elapsed_ms(tts_start)
                if not audio_result:
                    return _respond_json(
                        {"ok": False, "error": "TTS 未返回音频文件路径"},
                        status_code=502,
                    )

                raw_audio_path = Path(str(audio_result))
                if not raw_audio_path.exists() or raw_audio_path.stat().st_size == 0:
                    return _respond_json(
                        {"ok": False, "error": "TTS 生成的音频文件不存在或为空"},
                        status_code=502,
                    )

                probe = detect_audio_format(raw_audio_path)
                if probe.size_bytes > MAX_PREVIEW_AUDIO_BYTES:
                    return _respond_json(
                        {"ok": False, "error": "试听音频体积超过 10MB 限制"},
                        status_code=413,
                    )

                audio_bytes = raw_audio_path.read_bytes()
                audio_b64 = base64.b64encode(audio_bytes).decode("ascii")
                return _respond_json(
                    {
                        "ok": True,
                        "audio_base64": audio_b64,
                        "mime_type": probe.mime_type,
                        "audio_format": probe.fmt,
                        "byte_size": len(audio_bytes),
                        "cleaned_text": cleaned.cleaned_text,
                        "provider_id": resolved_id,
                        "tts_ms": tts_ms,
                    }
                )
            except asyncio.TimeoutError:
                return _respond_json(
                    {
                        "ok": False,
                        "error": f"TTS 合成超过 {cfg['tts_timeout_sec']}s 超时",
                    },
                    status_code=504,
                )
            except Exception as exc:
                logger.warning(f"[{PLUGIN_NAME}] Preview synthesize failed: {exc}")
                return _respond_json({"ok": False, "error": str(exc)}, status_code=500)
            finally:
                self.audio_manager.safe_remove_file(raw_audio_path, allow_external_temp=True)
        except Exception as exc:
            logger.exception(f"[{PLUGIN_NAME}] api_test_synthesize failed: {exc}")
            return _respond_json(
                {"ok": False, "error": f"{type(exc).__name__}: {exc}"},
                status_code=500,
            )

    async def api_test_send(self):
        try:
            try:
                body = await self._read_json_body()
            except Exception:
                return _respond_json(
                    {"ok": False, "error": "Invalid JSON body"},
                    status_code=400,
                )

            text = str(body.get("text") or "")
            umo = str(body.get("umo") or "").strip()
            if not umo:
                return _respond_json(
                    {"ok": False, "error": "请先选择或输入目标会话 UMO"},
                    status_code=400,
                )

            result = await self._synthesize_and_send(
                text=text,
                source="panel_test_send",
                event=None,
                umo=umo,
                enforce_enabled=False,
            )
            return _respond_json(
                {
                    "ok": result.ok,
                    "message": result.message,
                    "error": "" if result.ok else result.message,
                    "degraded": result.degraded,
                    "degraded_reason": result.degraded_reason,
                    "record": result.record,
                }
            )
        except Exception as exc:
            logger.exception(f"[{PLUGIN_NAME}] api_test_send failed: {exc}")
            return _respond_json(
                {"ok": False, "error": f"{type(exc).__name__}: {exc}"},
                status_code=500,
            )

    async def api_history(self):
        try:
            query = getattr(request, "query", None)
            status_filter = "all"
            if query is not None:
                getter = getattr(query, "get", None)
                if callable(getter):
                    status_filter = str(getter("status", "all") or "all")
            records = self.history_store.list_records(status_filter=status_filter, limit=30)
            return _respond_json({"ok": True, "records": records})
        except Exception as exc:
            logger.exception(f"[{PLUGIN_NAME}] api_history failed: {exc}")
            return _respond_json(
                {"ok": False, "error": f"{type(exc).__name__}: {exc}"},
                status_code=500,
            )

    async def api_history_clear(self):
        try:
            cleared = self.history_store.clear()
            return _respond_json({"ok": True, "cleared": cleared})
        except Exception as exc:
            logger.exception(f"[{PLUGIN_NAME}] api_history_clear failed: {exc}")
            return _respond_json(
                {"ok": False, "error": f"{type(exc).__name__}: {exc}"},
                status_code=500,
            )

    async def terminate(self) -> None:
        _PLUGIN_REGISTRY.pop(PLUGIN_NAME, None)
        remove_fn = getattr(self.context, "remove_llm_tools", None)
        if callable(remove_fn):
            try:
                remove_fn(self._voice_tool.name)
            except Exception:
                pass
        self.audio_manager.cleanup_expired_files(max_age_sec=600)
