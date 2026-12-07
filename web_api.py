from __future__ import annotations

import asyncio
import base64
import json
from pathlib import Path
import time
from typing import Any

from astrbot.api import logger
from astrbot.api.web import json_response, request

try:
    from astrbot.api.web import error_response
except ImportError:
    error_response = None

try:
    from .audio_utils import (
        FfmpegMissingError,
        TranscodeError,
        TranscodeTimeoutError,
        clean_voice_text,
        detect_audio_format,
    )
except ImportError:
    from audio_utils import (
        FfmpegMissingError,
        TranscodeError,
        TranscodeTimeoutError,
        clean_voice_text,
        detect_audio_format,
    )


def respond_json(payload: dict[str, Any], status_code: int = 200):
    """Return an AstrBot Web API JSON response safely across API signatures."""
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


async def read_json_body() -> dict[str, Any]:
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


async def _run_blocking(fn: Any, *args: Any, **kwargs: Any) -> Any:
    try:
        asyncio.get_running_loop()
    except RuntimeError:
        return fn(*args, **kwargs)
    return await asyncio.to_thread(fn, *args, **kwargs)


def _read_and_b64_encode(path: Path) -> tuple[str, int]:
    data = path.read_bytes()
    return base64.b64encode(data).decode("ascii"), len(data)


class ActiveVoiceWebAPI:
    """Encapsulates all WebUI control panel HTTP endpoints for ActiveVoicePlugin."""

    def __init__(self, plugin: Any, plugin_name: str, plugin_version: str, max_preview_bytes: int) -> None:
        self.plugin = plugin
        self.plugin_name = plugin_name
        self.plugin_version = plugin_version
        self.max_preview_bytes = max_preview_bytes

    def register_routes(self, context: Any) -> None:
        routes = [
            (f"/{self.plugin_name}/status", self.plugin.api_status, ["GET"], "Active voice status"),
            (f"/{self.plugin_name}/config", self.plugin.api_config, ["POST"], "Update active voice config"),
            (f"/{self.plugin_name}/preview-clean", self.plugin.api_preview_clean, ["POST"], "Preview cleaned spoken text"),
            (f"/{self.plugin_name}/test-synthesize", self.plugin.api_test_synthesize, ["POST"], "Synthesize preview audio"),
            (f"/{self.plugin_name}/test-send", self.plugin.api_test_send, ["POST"], "Test send voice bubble to session"),
            (f"/{self.plugin_name}/history", self.plugin.api_history, ["GET"], "List voice history ledger"),
            (f"/{self.plugin_name}/history/audio", self.plugin.api_history_audio, ["GET"], "Get archived voice audio"),
            (f"/{self.plugin_name}/history/star", self.plugin.api_history_star, ["POST"], "Toggle starred flag on record"),
            (f"/{self.plugin_name}/history/delete", self.plugin.api_history_delete, ["POST"], "Delete single history record"),
            (f"/{self.plugin_name}/history/clear", self.plugin.api_history_clear, ["POST"], "Clear voice history ledger"),
            (f"/{self.plugin_name}/history/resend", self.plugin.api_history_resend, ["POST"], "Resend archived history audio"),
        ]
        for route, handler, methods, desc in routes:
            context.register_web_api(route, handler, methods, desc)

    async def api_status(self):
        try:
            cfg = self.plugin.get_effective_config()
            providers = self.plugin._list_tts_providers()
            query = getattr(request, "query", None)
            force = False
            if query is not None:
                getter = getattr(query, "get", None)
                if callable(getter):
                    force = _coerce_bool(getter("force", False), False)
            ffmpeg_info = await self.plugin.audio_manager.check_ffmpeg(
                cfg["ffmpeg_path"], force_refresh=force
            )
            temp_info = self.plugin.audio_manager.check_temp_dir()

            bound_id = cfg["tts_provider_id"]
            bound_provider = next((p for p in providers if p["id"] == bound_id), None)
            if bound_id:
                provider_state = "ready" if bound_provider is not None else "missing"
            else:
                provider_state = "auto_fallback" if providers else "missing"

            return respond_json(
                {
                    "ok": True,
                    "plugin_name": self.plugin_name,
                    "plugin_version": self.plugin_version,
                    "config": cfg,
                    "providers": providers,
                    "provider_status": {
                        "state": provider_state,
                        "bound_id": bound_id,
                        "bound_provider": bound_provider,
                    },
                    "ffmpeg": ffmpeg_info,
                    "temp_dir": temp_info,
                    "today_usage": self.plugin.history_store.get_today_usage(),
                    "recent_sessions": self.plugin.history_store.list_sessions(),
                }
            )
        except Exception as exc:
            logger.exception(f"[{self.plugin_name}] api_status failed: {exc}")
            return respond_json(
                {"ok": False, "error": f"{type(exc).__name__}: {exc}"},
                status_code=500,
            )

    async def api_config(self):
        try:
            try:
                body = await read_json_body()
            except Exception:
                return respond_json(
                    {"ok": False, "error": "Invalid JSON body"},
                    status_code=400,
                )
            updated = self.plugin.update_config(body)
            return respond_json({"ok": True, "config": updated})
        except ValueError as exc:
            return respond_json({"ok": False, "error": str(exc)}, status_code=400)
        except Exception as exc:
            logger.exception(f"[{self.plugin_name}] Failed to save config: {exc}")
            return respond_json(
                {"ok": False, "error": f"{type(exc).__name__}: {exc}"},
                status_code=500,
            )

    async def api_preview_clean(self):
        try:
            try:
                body = await read_json_body()
            except Exception:
                body = {}
            cfg = self.plugin.get_effective_config()
            text = str(body.get("text") or "")
            clean_md = _coerce_bool(body.get("clean_markdown"), cfg["clean_markdown"])
            strip_stage = _coerce_bool(
                body.get("strip_stage_directions"), cfg["strip_stage_directions"]
            )
            max_len = _coerce_int(body.get("max_text_length"), cfg["max_text_length"], 10, 1000)
            allow_emo = _coerce_bool(body.get("allow_emotion_tags"), cfg["allow_emotion_tags"])
            fish_only = _coerce_bool(
                body.get("emotion_tags_fish_only"), cfg["emotion_tags_fish_only"]
            )
            override_pid = body.get("tts_provider_id")
            target_pid = (
                str(override_pid).strip()
                if override_pid is not None
                else cfg["tts_provider_id"]
            )

            matched_provider = None
            if target_pid:
                for p in self.plugin._list_tts_providers():
                    if p.get("id") == target_pid:
                        matched_provider = p
                        break

            keep_tags, blocked_reason = self.plugin._should_keep_emotion_tags(
                cfg,
                provider=matched_provider,
                provider_id=target_pid,
                allow_override=allow_emo,
                fish_only_override=fish_only,
            )

            raw_result = clean_voice_text(
                text,
                clean_markdown=clean_md,
                strip_stage_directions=strip_stage,
                max_text_length=max_len,
                allow_emotion_tags=allow_emo,
            )
            effective_text = (
                raw_result.cleaned_text
                if keep_tags
                else (raw_result.spoken_text or raw_result.cleaned_text)
            )
            effective_tags = list(raw_result.preserved_emotion_tags) if keep_tags else []
            shown_reason = (
                blocked_reason
                if (not keep_tags and blocked_reason and raw_result.preserved_emotion_tags)
                else ""
            )

            payload = raw_result.to_dict()
            payload["cleaned_text"] = effective_text
            payload["preserved_emotion_tags"] = effective_tags
            payload["emotion_tags_active"] = bool(keep_tags)
            payload["emotion_tags_blocked_reason"] = shown_reason
            return respond_json({"ok": True, **payload})
        except Exception as exc:
            logger.exception(f"[{self.plugin_name}] api_preview_clean failed: {exc}")
            return respond_json(
                {"ok": False, "error": f"{type(exc).__name__}: {exc}"},
                status_code=500,
            )

    async def api_test_synthesize(self):
        try:
            try:
                body = await read_json_body()
            except Exception:
                return respond_json(
                    {"ok": False, "error": "Invalid JSON body"},
                    status_code=400,
                )

            cfg = self.plugin.get_effective_config()
            raw_text = str(body.get("text") or "")
            clean_md = _coerce_bool(body.get("clean_markdown"), cfg["clean_markdown"])
            strip_stage = _coerce_bool(
                body.get("strip_stage_directions"), cfg["strip_stage_directions"]
            )
            max_len = _coerce_int(body.get("max_text_length"), cfg["max_text_length"], 10, 1000)
            allow_emo = _coerce_bool(body.get("allow_emotion_tags"), cfg["allow_emotion_tags"])
            fish_only = _coerce_bool(
                body.get("emotion_tags_fish_only"), cfg["emotion_tags_fish_only"]
            )
            override_pid = body.get("tts_provider_id")
            if override_pid is not None:
                override_pid = str(override_pid).strip()
            leading_silence_ms = _coerce_int(
                body.get("leading_silence_ms"), cfg["leading_silence_ms"], 0, 1000
            )
            enable_transcode_ogg = _coerce_bool(
                body.get("enable_transcode_ogg"), cfg["enable_transcode_ogg"]
            )

            cleaned = clean_voice_text(
                raw_text,
                clean_markdown=clean_md,
                strip_stage_directions=strip_stage,
                max_text_length=max_len,
                allow_emotion_tags=allow_emo,
            )
            if cleaned.is_empty:
                return respond_json(
                    {"ok": False, "error": "清洗后没有可朗读的口语文本"},
                    status_code=400,
                )
            if cleaned.exceeds_limit:
                return respond_json(
                    {
                        "ok": False,
                        "error": f"台词长度为 {cleaned.cleaned_length} 字，超过上限 {cleaned.max_length} 字",
                    },
                    status_code=400,
                )

            try:
                provider, resolved_id = await self.plugin._resolve_tts_provider(
                    override_provider_id=override_pid
                )
            except LookupError as exc:
                return respond_json({"ok": False, "error": str(exc)}, status_code=400)

            keep_tags, _ = self.plugin._should_keep_emotion_tags(
                cfg,
                provider=provider,
                provider_id=resolved_id,
                allow_override=allow_emo,
                fish_only_override=fish_only,
            )
            tts_text = (
                cleaned.cleaned_text
                if keep_tags
                else (cleaned.spoken_text or cleaned.cleaned_text)
            )

            raw_audio_path: Path | None = None
            transcoded_path: Path | None = None
            tts_start = time.perf_counter_ns()
            try:
                audio_result = await asyncio.wait_for(
                    provider.get_audio(tts_text),
                    timeout=cfg["tts_timeout_sec"],
                )
                tts_ms = _elapsed_ms(tts_start)
                if not audio_result:
                    return respond_json(
                        {"ok": False, "error": "TTS 未返回音频文件路径"},
                        status_code=502,
                    )

                raw_audio_path = Path(str(audio_result))
                if not raw_audio_path.exists() or raw_audio_path.stat().st_size == 0:
                    return respond_json(
                        {"ok": False, "error": "TTS 生成的音频文件不存在或为空"},
                        status_code=502,
                    )

                probe = detect_audio_format(raw_audio_path)
                final_path = raw_audio_path
                final_probe = probe
                transcoded = False
                transcode_ms = 0
                fallback_reason = ""

                need_transcode = enable_transcode_ogg and (
                    not probe.is_ogg_opus or leading_silence_ms > 0
                )
                if need_transcode:
                    tc_start = time.perf_counter_ns()
                    try:
                        transcoded_path = await self.plugin.audio_manager.transcode_to_ogg_opus(
                            raw_audio_path,
                            ffmpeg_path=cfg["ffmpeg_path"],
                            timeout_sec=cfg["ffmpeg_timeout_sec"],
                            leading_silence_ms=leading_silence_ms,
                        )
                        transcode_ms = _elapsed_ms(tc_start)
                        final_path = transcoded_path
                        final_probe = detect_audio_format(transcoded_path)
                        transcoded = True
                    except (FfmpegMissingError, TranscodeTimeoutError, TranscodeError) as exc:
                        transcode_ms = _elapsed_ms(tc_start)
                        if not probe.is_ogg_opus:
                            fallback_reason = (
                                f"未能转码为 OGG/Opus，已回退试听原始 {probe.fmt.upper()} 音频：{exc}"
                            )
                        else:
                            fallback_reason = (
                                "未能完成片头留白处理，已回退试听原始 OGG 音频"
                            )
                        logger.debug(
                            f"[{self.plugin_name}] Preview transcode skipped, using raw audio: {exc}"
                        )

                if final_probe.size_bytes > self.max_preview_bytes:
                    return respond_json(
                        {"ok": False, "error": "试听音频体积超过 10MB 限制"},
                        status_code=413,
                    )

                audio_b64, byte_size = await _run_blocking(_read_and_b64_encode, final_path)
                return respond_json(
                    {
                        "ok": True,
                        "audio_base64": audio_b64,
                        "mime_type": final_probe.mime_type,
                        "audio_format": final_probe.fmt,
                        "byte_size": byte_size,
                        "cleaned_text": tts_text,
                        "provider_id": resolved_id,
                        "tts_ms": tts_ms,
                        "transcoded": transcoded,
                        "transcode_ms": transcode_ms,
                        "fallback_reason": fallback_reason,
                    }
                )
            except asyncio.TimeoutError:
                return respond_json(
                    {
                        "ok": False,
                        "error": f"TTS 合成超过 {cfg['tts_timeout_sec']}s 超时",
                    },
                    status_code=504,
                )
            except Exception as exc:
                logger.warning(f"[{self.plugin_name}] Preview synthesize failed: {exc}")
                return respond_json({"ok": False, "error": str(exc)}, status_code=500)
            finally:
                self.plugin.audio_manager.safe_remove_file(
                    transcoded_path, allow_external_temp=True
                )
                self.plugin.audio_manager.safe_remove_file(
                    raw_audio_path, allow_external_temp=True
                )
        except Exception as exc:
            logger.exception(f"[{self.plugin_name}] api_test_synthesize failed: {exc}")
            return respond_json(
                {"ok": False, "error": f"{type(exc).__name__}: {exc}"},
                status_code=500,
            )

    async def api_test_send(self):
        try:
            try:
                body = await read_json_body()
            except Exception:
                return respond_json(
                    {"ok": False, "error": "Invalid JSON body"},
                    status_code=400,
                )

            text = str(body.get("text") or "")
            umo = str(body.get("umo") or "").strip()
            if not umo:
                return respond_json(
                    {"ok": False, "error": "请先选择或输入目标会话 UMO"},
                    status_code=400,
                )

            result = await self.plugin._synthesize_and_send(
                text=text,
                source="panel_test_send",
                event=None,
                umo=umo,
                enforce_enabled=False,
                enforce_guards=False,
            )
            return respond_json(
                {
                    "ok": result.ok,
                    "message": result.message,
                    "error": "" if result.ok else result.message,
                    "degraded": result.degraded,
                    "degraded_reason": result.degraded_reason,
                    "record": result.record,
                    "today_usage": self.plugin.history_store.get_today_usage(),
                }
            )
        except Exception as exc:
            logger.exception(f"[{self.plugin_name}] api_test_send failed: {exc}")
            return respond_json(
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
            records = self.plugin.history_store.list_records(status_filter=status_filter)
            return respond_json(
                {
                    "ok": True,
                    "records": records,
                    "archive_stats": self.plugin.history_store.get_archive_stats(),
                    "today_usage": self.plugin.history_store.get_today_usage(),
                }
            )
        except Exception as exc:
            logger.exception(f"[{self.plugin_name}] api_history failed: {exc}")
            return respond_json(
                {"ok": False, "error": f"{type(exc).__name__}: {exc}"},
                status_code=500,
            )

    async def api_history_audio(self):
        try:
            query = getattr(request, "query", None)
            record_id = ""
            if query is not None:
                getter = getattr(query, "get", None)
                if callable(getter):
                    record_id = str(getter("id", "") or "").strip()

            found = self.plugin.history_store.get_audio_file(record_id)
            if found is None:
                return respond_json(
                    {"ok": False, "error": "该记录未保存语音文件或已被清理"},
                    status_code=404,
                )

            audio_path, mime_type, filename = found
            try:
                size = audio_path.stat().st_size
                if size <= 0 or size > self.max_preview_bytes:
                    return respond_json(
                        {"ok": False, "error": "存档语音文件体积超出限制"},
                        status_code=413,
                    )
                audio_b64, byte_size = await _run_blocking(_read_and_b64_encode, audio_path)
            except FileNotFoundError:
                return respond_json(
                    {"ok": False, "error": "该记录未保存语音文件或已被清理"},
                    status_code=404,
                )

            return respond_json(
                {
                    "ok": True,
                    "id": record_id,
                    "audio_base64": audio_b64,
                    "mime_type": mime_type,
                    "filename": filename,
                    "byte_size": byte_size,
                }
            )
        except Exception as exc:
            logger.exception(f"[{self.plugin_name}] api_history_audio failed: {exc}")
            return respond_json(
                {"ok": False, "error": f"{type(exc).__name__}: {exc}"},
                status_code=500,
            )

    async def api_history_star(self):
        try:
            try:
                body = await read_json_body()
            except Exception:
                return respond_json(
                    {"ok": False, "error": "Invalid JSON body"},
                    status_code=400,
                )
            record_id = str(body.get("id") or "").strip()
            res = self.plugin.history_store.toggle_star_detailed(record_id)
            status = res.get("status")
            if status == "not_found":
                return respond_json(
                    {"ok": False, "error": "未找到目标记录"},
                    status_code=404,
                )
            if status == "limit_reached":
                limit = res.get("limit", 50)
                return respond_json(
                    {
                        "ok": False,
                        "error": f"星标收藏已达上限（{limit} 条），请先取消部分旧收藏",
                    },
                    status_code=400,
                )
            return respond_json(
                {
                    "ok": True,
                    "record": res.get("record"),
                    "evicted": bool(res.get("evicted")),
                    "archive_stats": self.plugin.history_store.get_archive_stats(),
                }
            )
        except Exception as exc:
            logger.exception(f"[{self.plugin_name}] api_history_star failed: {exc}")
            return respond_json(
                {"ok": False, "error": f"{type(exc).__name__}: {exc}"},
                status_code=500,
            )

    async def api_history_delete(self):
        try:
            try:
                body = await read_json_body()
            except Exception:
                return respond_json(
                    {"ok": False, "error": "Invalid JSON body"},
                    status_code=400,
                )
            record_id = str(body.get("id") or "").strip()
            deleted = self.plugin.history_store.delete_record(record_id)
            if not deleted:
                return respond_json(
                    {"ok": False, "error": "未找到目标记录"},
                    status_code=404,
                )
            return respond_json(
                {
                    "ok": True,
                    "deleted": True,
                    "archive_stats": self.plugin.history_store.get_archive_stats(),
                }
            )
        except Exception as exc:
            logger.exception(f"[{self.plugin_name}] api_history_delete failed: {exc}")
            return respond_json(
                {"ok": False, "error": f"{type(exc).__name__}: {exc}"},
                status_code=500,
            )

    async def api_history_clear(self):
        try:
            try:
                body = await read_json_body()
            except Exception:
                body = {}
            keep_starred = _coerce_bool(body.get("keep_starred"), True)
            summary = self.plugin.history_store.clear(keep_starred=keep_starred)
            return respond_json(
                {
                    "ok": True,
                    "cleared": summary["cleared"],
                    "kept_starred": summary["kept_starred"],
                    "archive_stats": self.plugin.history_store.get_archive_stats(),
                }
            )
        except Exception as exc:
            logger.exception(f"[{self.plugin_name}] api_history_clear failed: {exc}")
            return respond_json(
                {"ok": False, "error": f"{type(exc).__name__}: {exc}"},
                status_code=500,
            )

    async def api_history_resend(self):
        try:
            try:
                body = await read_json_body()
            except Exception:
                return respond_json(
                    {"ok": False, "error": "Invalid JSON body"},
                    status_code=400,
                )
            record_id = str(body.get("id") or "").strip()
            target_umo = str(body.get("umo") or "").strip()
            if not record_id:
                return respond_json(
                    {"ok": False, "error": "缺少记录 ID"},
                    status_code=400,
                )
            result = await self.plugin.resend_history_audio(
                record_id=record_id, target_umo=target_umo
            )
            if not result.ok and not result.record:
                status_code = 404 if "未保存" in result.message else 400
                return respond_json(
                    {"ok": False, "error": result.message},
                    status_code=status_code,
                )
            return respond_json(
                {
                    "ok": result.ok,
                    "message": result.message,
                    "error": "" if result.ok else result.message,
                    "record": result.record,
                }
            )
        except Exception as exc:
            logger.exception(f"[{self.plugin_name}] api_history_resend failed: {exc}")
            return respond_json(
                {"ok": False, "error": f"{type(exc).__name__}: {exc}"},
                status_code=500,
            )
