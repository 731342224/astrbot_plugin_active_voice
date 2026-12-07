from __future__ import annotations

from datetime import datetime
import json
import os
from pathlib import Path
import re
import shutil
import threading
import time
import uuid


MAX_ARCHIVE_AUDIO_BYTES = 10 * 1024 * 1024  # 10 MB
MAX_STARRED_RECORDS = 50
_ALLOWED_AUDIO_EXTS = {"ogg", "wav", "mp3", "m4a", "flac", "aac", "opus"}
_RECORD_ID_RE = re.compile(r"^[0-9a-f]{6,32}$")


def _now_iso() -> str:
    return datetime.now().astimezone().isoformat(timespec="seconds")


def _today_str() -> str:
    return datetime.now().astimezone().strftime("%Y-%m-%d")


def _truncate_preview(text: str, limit: int = 80) -> str:
    cleaned = " ".join((text or "").split())
    if len(cleaned) <= limit:
        return cleaned
    return cleaned[: max(1, limit - 1)].rstrip() + "…"


def _normalize_full_text(text: str, limit: int = 1200) -> str:
    cleaned = " ".join((text or "").split())
    if len(cleaned) <= limit:
        return cleaned
    return cleaned[: max(1, limit - 1)].rstrip() + "…"


def _guess_mime_from_ext(ext: str) -> str:
    mapping = {
        "ogg": "audio/ogg",
        "opus": "audio/opus",
        "wav": "audio/wav",
        "mp3": "audio/mpeg",
        "m4a": "audio/mp4",
        "flac": "audio/flac",
        "aac": "audio/aac",
    }
    return mapping.get(ext.lower(), "application/octet-stream")


class HistoryStore:
    """Thread-safe ring-buffer JSON persistence for voice history, audio, usage & sessions."""

    def __init__(
        self,
        data_dir: str | Path,
        max_records: int = 30,
        max_sessions: int = 20,
    ) -> None:
        self.data_dir = Path(data_dir)
        self.data_dir.mkdir(parents=True, exist_ok=True)
        self.audio_dir = self.data_dir / "history_audio"
        self.audio_dir.mkdir(parents=True, exist_ok=True)
        self.history_file = self.data_dir / "voice_history.json"
        self.sessions_file = self.data_dir / "recent_sessions.json"
        self.usage_file = self.data_dir / "usage_stats.json"
        self.max_records = max(1, int(max_records or 30))
        self.max_sessions = max(1, int(max_sessions or 20))
        self._lock = threading.Lock()
        self._session_last_written: dict[str, tuple[str, str, float]] = {}

    @staticmethod
    def _read_json_list_checked(path: Path) -> tuple[list[dict], bool]:
        if not path.exists() or not path.is_file():
            return [], False
        try:
            raw = path.read_text(encoding="utf-8")
            data = json.loads(raw)
            if isinstance(data, list):
                return [item for item in data if isinstance(item, dict)], False
        except (OSError, ValueError, TypeError):
            pass
        try:
            backup_path = path.with_name(f"{path.name}.corrupt.{int(time.time())}")
            shutil.copyfile(path, backup_path)
        except OSError:
            pass
        return [], True

    @classmethod
    def _read_json_list(cls, path: Path) -> list[dict]:
        records, _ = cls._read_json_list_checked(path)
        return records

    @staticmethod
    def _read_json_dict(path: Path) -> dict:
        if not path.exists() or not path.is_file():
            return {}
        try:
            raw = path.read_text(encoding="utf-8")
            data = json.loads(raw)
            if isinstance(data, dict):
                return data
        except (OSError, ValueError, TypeError):
            return {}
        return {}

    @staticmethod
    def _atomic_write_json(path: Path, payload: list[dict] | dict) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp_path = path.with_name(f"{path.name}.tmp.{uuid.uuid4().hex}")
        encoded = json.dumps(payload, ensure_ascii=False, indent=2)
        try:
            with tmp_path.open("w", encoding="utf-8") as fh:
                fh.write(encoded)
                fh.flush()
                try:
                    os.fsync(fh.fileno())
                except OSError:
                    pass
            os.replace(tmp_path, path)
        except Exception:
            tmp_path.unlink(missing_ok=True)
            raise

    def _safe_audio_path(self, filename: str) -> Path | None:
        clean_name = (filename or "").strip()
        if not clean_name or "/" in clean_name or "\\" in clean_name or ".." in clean_name:
            return None
        candidate = self.audio_dir / clean_name
        try:
            resolved_dir = self.audio_dir.resolve()
            resolved_file = candidate.resolve()
            if resolved_dir not in resolved_file.parents:
                return None
            return candidate
        except OSError:
            return None

    def _archive_audio_file(
        self,
        record_id: str,
        source_path: str | Path | None,
        audio_format: str,
        audio_mime_type: str,
    ) -> tuple[bool, str, str, int]:
        if not source_path:
            return False, "", "", 0
        src = Path(source_path)
        try:
            if not src.exists() or not src.is_file():
                return False, "", "", 0
            size = src.stat().st_size
            if size <= 0 or size > MAX_ARCHIVE_AUDIO_BYTES:
                return False, "", "", 0
        except OSError:
            return False, "", "", 0

        ext = (audio_format or src.suffix.lstrip(".") or "ogg").strip().lower()
        if ext not in _ALLOWED_AUDIO_EXTS:
            ext = "ogg"

        filename = f"{record_id}.{ext}"
        dest = self._safe_audio_path(filename)
        if dest is None:
            return False, "", "", 0

        tmp_dest = self.audio_dir / f".tmp_{uuid.uuid4().hex}_{filename}"
        try:
            self.audio_dir.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(src, tmp_dest)
            os.replace(tmp_dest, dest)
            mime = (audio_mime_type or "").strip() or _guess_mime_from_ext(ext)
            return True, filename, mime, size
        except OSError:
            tmp_dest.unlink(missing_ok=True)
            return False, "", "", 0

    def _prune_orphan_audio_locked(self, kept_records: list[dict]) -> None:
        keep_names = {
            str(item.get("audio_filename") or "").strip()
            for item in kept_records
            if item.get("audio_filename")
        }
        if not self.audio_dir.exists():
            return
        try:
            for entry in self.audio_dir.iterdir():
                if not entry.is_file() or entry.name.startswith(".tmp_"):
                    continue
                if entry.name not in keep_names:
                    entry.unlink(missing_ok=True)
        except OSError:
            pass

    def _apply_retention_locked(self, records: list[dict]) -> tuple[list[dict], list[dict]]:
        starred_kept: list[dict] = []
        unstarred_kept: list[dict] = []
        evicted: list[dict] = []

        for item in records:
            if item.get("starred"):
                if len(starred_kept) < MAX_STARRED_RECORDS:
                    starred_kept.append(item)
                else:
                    evicted.append(item)
            else:
                if len(unstarred_kept) < self.max_records:
                    unstarred_kept.append(item)
                else:
                    evicted.append(item)

        kept_ids = {id(item) for item in (*starred_kept, *unstarred_kept)}
        kept_ordered = [item for item in records if id(item) in kept_ids]
        return kept_ordered, evicted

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
        audio_source_path: str | Path | None = None,
        audio_mime_type: str = "",
        audio_duration_sec: int | None = None,
        emotion_tags: list[str] | None = None,
    ) -> dict:
        record_id = uuid.uuid4().hex[:12]
        with self._lock:
            has_audio, audio_filename, resolved_mime, audio_size = self._archive_audio_file(
                record_id=record_id,
                source_path=audio_source_path,
                audio_format=audio_format,
                audio_mime_type=audio_mime_type,
            )

            record = {
                "id": record_id,
                "timestamp": _now_iso(),
                "source": source or "llm_tool",
                "umo": umo or "",
                "text_preview": _truncate_preview(text, limit=80),
                "full_text": _normalize_full_text(text, limit=1200),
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
                "has_audio": has_audio,
                "audio_filename": audio_filename,
                "audio_mime_type": resolved_mime,
                "audio_size_bytes": audio_size,
                "audio_duration_sec": audio_duration_sec if has_audio else None,
                "emotion_tags": list(emotion_tags or []),
                "starred": False,
            }
            records, corrupted = self._read_json_list_checked(self.history_file)
            records.insert(0, record)
            kept, evicted = self._apply_retention_locked(records)
            self._atomic_write_json(self.history_file, kept)

            for old in evicted:
                old_name = str(old.get("audio_filename") or "").strip()
                if old_name:
                    old_path = self._safe_audio_path(old_name)
                    if old_path is not None:
                        old_path.unlink(missing_ok=True)
            if not corrupted:
                self._prune_orphan_audio_locked(kept)

            return self._sanitize_public_record(record)

    def _sanitize_public_record(self, item: dict) -> dict:
        out = dict(item)
        filename = str(out.pop("audio_filename", "") or "").strip()
        audio_path = self._safe_audio_path(filename) if filename else None
        exists = bool(audio_path is not None and audio_path.exists() and audio_path.is_file())
        out["has_audio"] = bool(out.get("has_audio") and exists)
        out["starred"] = bool(out.get("starred", False))
        if not out["has_audio"]:
            out["audio_size_bytes"] = 0
            out["audio_mime_type"] = ""
            out["audio_duration_sec"] = None
        return out

    def list_records(self, status_filter: str = "all", limit: int = 80) -> list[dict]:
        normalized_filter = (status_filter or "all").strip().lower()
        cap = self.max_records + MAX_STARRED_RECORDS
        max_items = max(1, min(cap, int(limit or cap)))
        with self._lock:
            records = self._read_json_list(self.history_file)

        if normalized_filter == "starred":
            records = [item for item in records if bool(item.get("starred", False))]
        elif normalized_filter == "failed":
            records = [
                item
                for item in records
                if item.get("status") in ("failed", "blocked")
            ]
        elif normalized_filter == "success":
            records = [item for item in records if item.get("status") == "success"]

        return [self._sanitize_public_record(item) for item in records[:max_items]]

    def get_record(self, record_id: str) -> dict | None:
        clean_id = (record_id or "").strip().lower()
        if not _RECORD_ID_RE.fullmatch(clean_id):
            return None
        with self._lock:
            records = self._read_json_list(self.history_file)
            target = next(
                (item for item in records if str(item.get("id") or "").lower() == clean_id),
                None,
            )
            return self._sanitize_public_record(target) if target is not None else None

    def toggle_star_detailed(self, record_id: str) -> dict:
        clean_id = (record_id or "").strip().lower()
        if not _RECORD_ID_RE.fullmatch(clean_id):
            return {"status": "not_found", "record": None, "evicted": False}
        with self._lock:
            records, corrupted = self._read_json_list_checked(self.history_file)
            target_idx = next(
                (i for i, item in enumerate(records) if str(item.get("id") or "").lower() == clean_id),
                None,
            )
            if target_idx is None:
                return {"status": "not_found", "record": None, "evicted": False}

            currently_starred = bool(records[target_idx].get("starred", False))
            if not currently_starred:
                starred_count = sum(1 for item in records if bool(item.get("starred", False)))
                if starred_count >= MAX_STARRED_RECORDS:
                    return {
                        "status": "limit_reached",
                        "limit": MAX_STARRED_RECORDS,
                        "record": None,
                        "evicted": False,
                    }

            records[target_idx]["starred"] = not currently_starred
            kept, evicted = self._apply_retention_locked(records)
            self._atomic_write_json(self.history_file, kept)
            for old in evicted:
                old_name = str(old.get("audio_filename") or "").strip()
                if old_name:
                    old_path = self._safe_audio_path(old_name)
                    if old_path is not None:
                        old_path.unlink(missing_ok=True)
            if not corrupted:
                self._prune_orphan_audio_locked(kept)
            updated = next(
                (item for item in kept if str(item.get("id") or "").lower() == clean_id),
                None,
            )
            if updated is None:
                return {"status": "ok", "record": None, "evicted": True}
            return {
                "status": "ok",
                "record": self._sanitize_public_record(updated),
                "evicted": False,
            }

    def toggle_star(self, record_id: str) -> dict | None:
        return self.toggle_star_detailed(record_id).get("record")

    def delete_record(self, record_id: str) -> bool:
        clean_id = (record_id or "").strip().lower()
        if not _RECORD_ID_RE.fullmatch(clean_id):
            return False
        with self._lock:
            records, corrupted = self._read_json_list_checked(self.history_file)
            kept: list[dict] = []
            removed: dict | None = None
            for item in records:
                if str(item.get("id") or "").lower() == clean_id and removed is None:
                    removed = item
                else:
                    kept.append(item)
            if removed is None:
                return False
            self._atomic_write_json(self.history_file, kept)
            old_name = str(removed.get("audio_filename") or "").strip()
            if old_name:
                old_path = self._safe_audio_path(old_name)
                if old_path is not None:
                    old_path.unlink(missing_ok=True)
            if not corrupted:
                self._prune_orphan_audio_locked(kept)
            return True

    def get_audio_file(self, record_id: str) -> tuple[Path, str, str] | None:
        clean_id = (record_id or "").strip().lower()
        if not _RECORD_ID_RE.fullmatch(clean_id):
            return None

        with self._lock:
            records = self._read_json_list(self.history_file)

        target = next((item for item in records if str(item.get("id") or "").lower() == clean_id), None)
        if target is None:
            return None

        filename = str(target.get("audio_filename") or "").strip()
        if not filename:
            return None
        path = self._safe_audio_path(filename)
        if path is None or not path.exists() or not path.is_file():
            return None

        ext = path.suffix.lstrip(".").lower() or "ogg"
        mime_type = str(target.get("audio_mime_type") or "").strip() or _guess_mime_from_ext(ext)
        download_name = f"voice_{clean_id}.{ext}"
        return path, mime_type, download_name

    def get_archive_stats(self) -> dict:
        if not self.audio_dir.exists():
            return {"file_count": 0, "total_bytes": 0}
        count = 0
        total = 0
        try:
            for entry in self.audio_dir.iterdir():
                if entry.is_file() and not entry.name.startswith(".tmp_"):
                    count += 1
                    try:
                        total += entry.stat().st_size
                    except OSError:
                        pass
        except OSError:
            pass
        return {"file_count": count, "total_bytes": total}

    def clear(self, keep_starred: bool = True) -> dict:
        with self._lock:
            records, corrupted = self._read_json_list_checked(self.history_file)
            if keep_starred:
                kept = [item for item in records if bool(item.get("starred", False))]
                removed_count = len(records) - len(kept)
            else:
                kept = []
                removed_count = len(records)

            self._atomic_write_json(self.history_file, kept)
            if not corrupted:
                self._prune_orphan_audio_locked(kept)
        return {"cleared": removed_count, "kept_starred": len(kept)}

    def get_today_usage(self) -> dict:
        today = _today_str()
        with self._lock:
            data = self._read_json_dict(self.usage_file)
        if data.get("date") != today:
            return {"date": today, "count": 0, "chars": 0}
        return {
            "date": today,
            "count": max(0, int(data.get("count") or 0)),
            "chars": max(0, int(data.get("chars") or 0)),
        }

    def record_usage(self, chars: int) -> dict:
        today = _today_str()
        delta = max(0, int(chars or 0))
        with self._lock:
            data = self._read_json_dict(self.usage_file)
            if data.get("date") != today:
                next_data = {"date": today, "count": 1, "chars": delta}
            else:
                next_data = {
                    "date": today,
                    "count": max(0, int(data.get("count") or 0)) + 1,
                    "chars": max(0, int(data.get("chars") or 0)) + delta,
                }
            self._atomic_write_json(self.usage_file, next_data)
        return next_data

    def record_session(
        self,
        umo: str,
        platform: str = "",
        label: str = "",
        *,
        min_interval_sec: float = 0.0,
    ) -> None:
        clean_umo = (umo or "").strip()
        if not clean_umo:
            return
        clean_platform = (platform or "").strip()
        clean_label = (label or "").strip() or clean_umo
        now = time.monotonic()

        with self._lock:
            if min_interval_sec > 0:
                cached = self._session_last_written.get(clean_umo)
                if (
                    cached is not None
                    and cached[0] == clean_platform
                    and cached[1] == clean_label
                    and (now - cached[2]) < min_interval_sec
                ):
                    return

            entry = {
                "umo": clean_umo,
                "platform": clean_platform,
                "label": clean_label,
                "last_seen": _now_iso(),
            }
            sessions = self._read_json_list(self.sessions_file)
            filtered = [item for item in sessions if item.get("umo") != clean_umo]
            filtered.insert(0, entry)
            filtered = filtered[: self.max_sessions]
            self._atomic_write_json(self.sessions_file, filtered)
            self._session_last_written[clean_umo] = (clean_platform, clean_label, now)
            if len(self._session_last_written) > self.max_sessions * 2:
                kept_umos = {str(s.get("umo") or "") for s in filtered}
                for key in list(self._session_last_written.keys()):
                    if key not in kept_umos:
                        self._session_last_written.pop(key, None)

    def list_sessions(self) -> list[dict]:
        with self._lock:
            return self._read_json_list(self.sessions_file)
