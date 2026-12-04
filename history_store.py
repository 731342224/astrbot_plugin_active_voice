from __future__ import annotations

from datetime import datetime
import json
import os
from pathlib import Path
import threading
import uuid


def _now_iso() -> str:
    return datetime.now().astimezone().isoformat(timespec="seconds")


def _truncate_preview(text: str, limit: int = 80) -> str:
    cleaned = " ".join((text or "").split())
    if len(cleaned) <= limit:
        return cleaned
    return cleaned[: max(1, limit - 1)].rstrip() + "…"


class HistoryStore:
    """Thread-safe ring-buffer JSON persistence for voice send history and sessions."""

    def __init__(
        self,
        data_dir: str | Path,
        max_records: int = 30,
        max_sessions: int = 20,
    ) -> None:
        self.data_dir = Path(data_dir)
        self.data_dir.mkdir(parents=True, exist_ok=True)
        self.history_file = self.data_dir / "voice_history.json"
        self.sessions_file = self.data_dir / "recent_sessions.json"
        self.max_records = max(1, int(max_records or 30))
        self.max_sessions = max(1, int(max_sessions or 20))
        self._lock = threading.Lock()

    @staticmethod
    def _read_json_list(path: Path) -> list[dict]:
        if not path.exists() or not path.is_file():
            return []
        try:
            raw = path.read_text(encoding="utf-8")
            data = json.loads(raw)
            if isinstance(data, list):
                return [item for item in data if isinstance(item, dict)]
        except (OSError, ValueError, TypeError):
            return []
        return []

    @staticmethod
    def _atomic_write_json(path: Path, payload: list[dict]) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp_path = path.with_name(f"{path.name}.tmp.{uuid.uuid4().hex}")
        encoded = json.dumps(payload, ensure_ascii=False, indent=2)
        with tmp_path.open("w", encoding="utf-8") as fh:
            fh.write(encoded)
            fh.flush()
            try:
                os.fsync(fh.fileno())
            except OSError:
                pass
        os.replace(tmp_path, path)

    def add_record(
        self,
        *,
        source: str,
        umo: str,
        text: str,
        provider_id: str,
        status: str,
        error_code: str = "",
        error_message: str = "",
        duration_ms: int = 0,
        tts_ms: int = 0,
        transcode_ms: int = 0,
        send_ms: int = 0,
        transcoded: bool = False,
        audio_format: str = "",
    ) -> dict:
        record = {
            "id": uuid.uuid4().hex[:12],
            "timestamp": _now_iso(),
            "source": source or "llm_tool",
            "umo": umo or "",
            "text_preview": _truncate_preview(text, limit=80),
            "text_length": len(text or ""),
            "provider_id": provider_id or "",
            "status": status or "failed",
            "error_code": error_code or "",
            "error_message": error_message or "",
            "duration_ms": max(0, int(duration_ms)),
            "tts_ms": max(0, int(tts_ms)),
            "transcode_ms": max(0, int(transcode_ms)),
            "send_ms": max(0, int(send_ms)),
            "transcoded": bool(transcoded),
            "audio_format": audio_format or "",
        }
        with self._lock:
            records = self._read_json_list(self.history_file)
            records.insert(0, record)
            records = records[: self.max_records]
            self._atomic_write_json(self.history_file, records)
        return record

    def list_records(self, status_filter: str = "all", limit: int = 30) -> list[dict]:
        normalized_filter = (status_filter or "all").strip().lower()
        max_items = max(1, min(self.max_records, int(limit or self.max_records)))
        with self._lock:
            records = self._read_json_list(self.history_file)

        if normalized_filter == "failed":
            records = [
                item
                for item in records
                if item.get("status") in ("failed", "blocked")
            ]
        elif normalized_filter == "success":
            records = [item for item in records if item.get("status") == "success"]

        return records[:max_items]

    def clear(self) -> int:
        with self._lock:
            records = self._read_json_list(self.history_file)
            count = len(records)
            self._atomic_write_json(self.history_file, [])
        return count

    def record_session(self, umo: str, platform: str = "", label: str = "") -> None:
        clean_umo = (umo or "").strip()
        if not clean_umo:
            return
        entry = {
            "umo": clean_umo,
            "platform": (platform or "").strip(),
            "label": (label or "").strip() or clean_umo,
            "last_seen": _now_iso(),
        }
        with self._lock:
            sessions = self._read_json_list(self.sessions_file)
            filtered = [item for item in sessions if item.get("umo") != clean_umo]
            filtered.insert(0, entry)
            filtered = filtered[: self.max_sessions]
            self._atomic_write_json(self.sessions_file, filtered)

    def list_sessions(self) -> list[dict]:
        with self._lock:
            return self._read_json_list(self.sessions_file)
