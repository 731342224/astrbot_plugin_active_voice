from __future__ import annotations

import asyncio
from pathlib import Path
from typing import Any

try:
    from .audio_utils import probe_ogg_opus_duration_sec
except ImportError:
    from audio_utils import probe_ogg_opus_duration_sec


def parse_tg_chat_and_thread(raw_id: str) -> tuple[str | int | None, int | None]:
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


def is_group_session(event: Any = None, target_umo: str = "") -> bool:
    """Return True when the target session is a group/channel rather than a DM."""
    if event is not None:
        get_group = getattr(event, "get_group_id", None)
        if callable(get_group):
            try:
                if str(get_group() or "").strip():
                    return True
            except Exception:
                pass

    umo = str(target_umo or "").strip()
    if ":GroupMessage:" in umo:
        return True
    if ":FriendMessage:" in umo:
        return False

    parts = umo.split(":", 2)
    if len(parts) == 3:
        chat_id, _ = parse_tg_chat_and_thread(parts[2])
        if isinstance(chat_id, int) and chat_id < 0:
            return True
    return False


def _extract_reply_message_id(event: Any) -> int | None:
    if event is None:
        return None
    msg_obj = getattr(event, "message_obj", None)
    raw_id = getattr(msg_obj, "message_id", None) if msg_obj is not None else None
    if raw_id is None:
        get_msg_id = getattr(event, "get_message_id", None)
        if callable(get_msg_id):
            try:
                raw_id = get_msg_id()
            except Exception:
                raw_id = None
    if raw_id is None:
        return None
    try:
        return int(str(raw_id).strip())
    except (TypeError, ValueError):
        return None


def resolve_telegram_target(
    context: Any,
    event: Any,
    target_umo: str,
) -> tuple[Any | None, str | int | None, int | None, int | None]:
    """Resolve (tg_client, chat_id, message_thread_id, reply_to_message_id)."""
    umo_str = str(target_umo or "").strip()
    is_tg = umo_str.lower().startswith("telegram")
    if not is_tg and event is not None:
        get_plat = getattr(event, "get_platform_name", None)
        if callable(get_plat) and str(get_plat() or "").lower() == "telegram":
            is_tg = True
    if not is_tg:
        return None, None, None, None

    chat_id: str | int | None = None
    thread_id: int | None = None
    reply_msg_id = _extract_reply_message_id(event)

    if event is not None:
        for attr in ("get_group_id", "get_sender_id"):
            getter = getattr(event, attr, None)
            if callable(getter):
                raw = str(getter() or "").strip()
                if raw:
                    chat_id, thread_id = parse_tg_chat_and_thread(raw)
                    if chat_id is not None:
                        break
        client = getattr(event, "client", None)
        if client is not None and callable(getattr(client, "send_voice", None)) and chat_id is not None:
            return client, chat_id, thread_id, reply_msg_id

    parts = umo_str.split(":", 2)
    platform_id = parts[0] if len(parts) >= 1 else ""
    if chat_id is None and len(parts) == 3:
        chat_id, thread_id = parse_tg_chat_and_thread(parts[2])

    if chat_id is None:
        return None, None, None, reply_msg_id

    candidates: list[Any] = []
    get_plat_fn = getattr(context, "get_platform", None)
    if callable(get_plat_fn) and platform_id:
        try:
            inst = get_plat_fn(platform_id)
            if inst is not None:
                candidates.append(inst)
        except Exception:
            pass

    pm = getattr(context, "platform_manager", None)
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
            return client, chat_id, thread_id, reply_msg_id

    return None, None, None, reply_msg_id


class RecordingActionHeartbeat:
    """Best-effort Telegram 'record_voice' chat action heartbeat during synthesis."""

    def __init__(
        self,
        tg_client: Any | None,
        chat_id: str | int | None,
        thread_id: int | None = None,
        *,
        enabled: bool = True,
        interval_sec: float = 4.0,
    ) -> None:
        self.tg_client = tg_client
        self.chat_id = chat_id
        self.thread_id = thread_id
        self.enabled = bool(enabled)
        self.interval_sec = max(1.0, float(interval_sec or 4.0))
        self._task: asyncio.Task[None] | None = None

    async def _send_once(self) -> None:
        if (
            not self.enabled
            or self.tg_client is None
            or self.chat_id is None
            or not callable(getattr(self.tg_client, "send_chat_action", None))
        ):
            return
        kwargs: dict[str, Any] = {
            "chat_id": self.chat_id,
            "action": "record_voice",
        }
        if self.thread_id is not None:
            kwargs["message_thread_id"] = self.thread_id
        try:
            await self.tg_client.send_chat_action(**kwargs)
        except Exception:
            pass

    async def _loop(self) -> None:
        while True:
            await asyncio.sleep(self.interval_sec)
            await self._send_once()

    async def __aenter__(self) -> "RecordingActionHeartbeat":
        if (
            not self.enabled
            or self.tg_client is None
            or self.chat_id is None
            or not callable(getattr(self.tg_client, "send_chat_action", None))
        ):
            return self

        await self._send_once()
        try:
            loop = asyncio.get_running_loop()
            self._task = loop.create_task(self._loop())
        except RuntimeError:
            # No running event loop (e.g., pure coroutine unit test driver).
            self._task = None
        return self

    async def __aexit__(self, exc_type: Any, exc: Any, tb: Any) -> bool:
        if self._task is not None:
            self._task.cancel()
            try:
                await self._task
            except asyncio.CancelledError:
                pass
            except Exception:
                pass
            self._task = None
        return False


def build_record_component(record_cls: Any, file_path: Path) -> Any:
    from_fs = getattr(record_cls, "fromFileSystem", None)
    if callable(from_fs):
        return from_fs(str(file_path))
    return record_cls(file=str(file_path))


async def deliver_voice_bubble(
    *,
    context: Any,
    message_chain_cls: Any,
    record_cls: Any,
    final_path: Path,
    is_ogg_opus: bool,
    event: Any,
    target_umo: str,
    reply_to_in_group: bool = True,
    resolved_target: tuple[Any | None, str | int | None, int | None, int | None] | None = None,
) -> None:
    if resolved_target is None:
        tg_client, chat_id, thread_id, reply_msg_id = resolve_telegram_target(
            context, event, target_umo
        )
    else:
        tg_client, chat_id, thread_id, reply_msg_id = resolved_target

    if tg_client is not None and chat_id is not None and is_ogg_opus:
        duration_sec = probe_ogg_opus_duration_sec(final_path)
        send_kwargs: dict[str, Any] = {}
        if duration_sec is not None:
            send_kwargs["duration"] = duration_sec
        if thread_id is not None:
            send_kwargs["message_thread_id"] = thread_id
        if (
            reply_to_in_group
            and reply_msg_id is not None
            and is_group_session(event, target_umo)
        ):
            send_kwargs["reply_to_message_id"] = reply_msg_id
        with final_path.open("rb") as fh:
            await tg_client.send_voice(chat_id=chat_id, voice=fh, **send_kwargs)
        return

    chain = message_chain_cls([build_record_component(record_cls, final_path)])
    if event is not None:
        await event.send(chain)
    elif target_umo:
        await context.send_message(target_umo, chain)
    else:
        raise ValueError("缺少目标会话 event 或 umo")
