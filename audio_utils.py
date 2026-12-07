from __future__ import annotations

from array import array
import asyncio
from dataclasses import asdict, dataclass, field
import importlib.util
import os
from pathlib import Path
import re
import shutil
import struct
import tempfile
import time
import uuid


_FENCED_CODE_RE = re.compile(r"```[\s\S]*?```")
_MD_IMAGE_RE = re.compile(r"!\[[^\]]*\]\([^)]*\)")
_MD_LINK_URL_RE = re.compile(
    r"\[([^\[\]\n]+)\]\(\s*(?:https?://|www\.|mailto:|tg://|/|\.\.?/|#|[A-Za-z0-9_./-]+\.[A-Za-z]{2,6}(?:[?#][^\s)]*)?)[^)\s]*\s*\)",
    re.IGNORECASE,
)
_MD_LINK_RE = re.compile(r"\[([^\]]+)\]\([^)]*\)")
_URL_RE = re.compile(r"(?:https?://|www\.)\S+", re.IGNORECASE)

_STAGE_ASTERISK_RE = re.compile(r"(?<!\*)\*(?!\*)([^*\n]{1,40})(?<!\*)\*(?!\*)")
_STAGE_PAREN_CN_RE = re.compile(r"（[^（）\n]{1,40}）")
_STAGE_PAREN_EN_RE = re.compile(r"\([^()\n]{1,40}\)")
_STAGE_BRACKET_CN_RE = re.compile(r"【[^【】\n]{1,40}】")
_STAGE_BRACKET_EN_RE = re.compile(r"\[[^\[\]\n]{1,60}\]")

_HTML_TAG_RE = re.compile(r"<[^>]+>")
_HR_RE = re.compile(r"^\s*(?:[-*_]\s*){3,}$", re.MULTILINE)
_HEADING_RE = re.compile(r"^\s{0,3}#{1,6}\s+", re.MULTILINE)
_BLOCKQUOTE_RE = re.compile(r"^\s{0,3}>\s?", re.MULTILINE)
_UNORDERED_LIST_RE = re.compile(r"^\s*[-*+]\s+", re.MULTILINE)
_ORDERED_LIST_RE = re.compile(r"^\s*\d+[.)]\s+", re.MULTILINE)
_BOLD_ASTERISK_RE = re.compile(r"\*\*([^\n*]+?)\*\*")
_BOLD_UNDERSCORE_RE = re.compile(r"__([^\n_]+?)__")
_STRIKE_RE = re.compile(r"~~([^\n~]+?)~~")
_INLINE_CODE_RE = re.compile(r"`([^`\n]+)`")
_STRAY_MD_CHARS_RE = re.compile(r"[*_`~]")

_MULTI_NEWLINE_RE = re.compile(r"\s*\n+\s*")
_MULTI_SPACE_RE = re.compile(r"[ \t\u00a0\u3000]+")

_EMOTION_TAG_CANDIDATE_RE = re.compile(r"\[([^\[\]\n]{1,60})\]")
_EMOTION_PLACEHOLDER_RE = re.compile(r"\x00EMOTAG(\d+)\x00")
_ANY_EMOTION_PLACEHOLDER_RE = re.compile(r"\x00EMOTAG\d+\x00")
_PAIRED_PROSODY_RE = re.compile(
    r"<\s*(whisper|soft|emphasis|stress|forceful|slow|fast)\s*>([^<>]+?)</\s*\1\s*>",
    re.IGNORECASE | re.DOTALL,
)
_PAIRED_OPEN_PLACEHOLDER_RE = re.compile(r"\x00PAIRO(\d+)\x00")
_PAIRED_CLOSE_PLACEHOLDER_RE = re.compile(r"\x00PAIRC(\d+)\x00")
_PAIRED_BLOCK_PLACEHOLDER_RE = re.compile(
    r"\x00PAIRO(\d+)\x00(.*?)\x00PAIRC\1\x00",
    re.DOTALL,
)
_KEPT_EMO_RE = re.compile(r"\x00KEPTEMO(\d+)\x00")
_FINAL_TOKEN_RE = re.compile(r"\x00(?:KEPTEMO(\d+)|KEPTPAIRO(\d+)|KEPTPAIRC(\d+))\x00")
_ANY_INTERNAL_PLACEHOLDER_RE = re.compile(r"\x00(?:EMOTAG|PAIR[OC]|KEPTEMO|KEPTPAIR[OC])\d+\x00")

_PURE_NUMERIC_TAG_RE = re.compile(r"^\d+(?:[\s,.-]+\d+)*$")
_TAG_HAS_WORD_RE = re.compile(r"[\w\u4e00-\u9fff\u3040-\u30ff\uac00-\ud7af]")

DEFAULT_MAX_EMOTION_TAGS: int | None = None
DEFAULT_MAX_CONSECUTIVE_EMOTION_TAGS = 3
DEFAULT_MAX_TOTAL_TAG_CHARS = 600
MAX_RAW_INPUT_CHARS = 50000
MAX_EMOTION_TAG_CONTENT_LEN = 60

PAIRED_PROSODY_TAGS: frozenset[str] = frozenset(
    {"whisper", "soft", "emphasis", "stress", "forceful", "slow", "fast"}
)


class AudioError(Exception):
    """Base exception for audio probing and transcoding errors."""


class FfmpegMissingError(AudioError):
    """Raised when ffmpeg executable cannot be found."""


class TranscodeTimeoutError(AudioError):
    """Raised when ffmpeg transcoding exceeds the configured timeout."""


class TranscodeError(AudioError):
    """Raised when ffmpeg fails to transcode the audio file."""


@dataclass
class CleanTextResult:
    original_text: str
    cleaned_text: str
    original_length: int
    cleaned_length: int
    max_length: int
    exceeds_limit: bool
    is_empty: bool
    spoken_text: str = ""
    preserved_emotion_tags: list[str] = field(default_factory=list)
    stripped_stage_directions: bool = False

    def to_dict(self) -> dict:
        return asdict(self)


def _normalize_open_emotion_tag(raw: str) -> str:
    """Normalize Fish Audio S3-Pro open-domain ``[...]`` emotion/acting cue."""
    cleaned = " ".join(str(raw or "").strip().split())
    if not cleaned or len(cleaned) > MAX_EMOTION_TAG_CONTENT_LEN:
        return ""
    lowered = cleaned.lower()
    if "http://" in lowered or "https://" in lowered or "www." in lowered:
        return ""
    if _PURE_NUMERIC_TAG_RE.match(cleaned):
        return ""
    if not _TAG_HAS_WORD_RE.search(cleaned):
        return ""
    return lowered if cleaned.isascii() else cleaned


@dataclass
class AudioProbeResult:
    fmt: str
    mime_type: str
    is_ogg_opus: bool
    size_bytes: int

    def to_dict(self) -> dict:
        return asdict(self)


def clean_voice_text(
    text: str,
    clean_markdown: bool = True,
    strip_stage_directions: bool = True,
    max_text_length: int = 180,
    allow_emotion_tags: bool = False,
    max_emotion_tags: int | None = DEFAULT_MAX_EMOTION_TAGS,
    max_consecutive_emotion_tags: int = DEFAULT_MAX_CONSECUTIVE_EMOTION_TAGS,
    max_total_tag_chars: int | None = DEFAULT_MAX_TOTAL_TAG_CHARS,
) -> CleanTextResult:
    """Clean spoken text before TTS synthesis without altering semantics.

    Order matters:
    1. Strip code blocks, images, and real URL Markdown links first so they are
       never mistaken for emotion tags, while keeping ``[happy](轻笑)`` intact.
    2. Protect Fish Audio S3-Pro paired scoped tags (``<whisper>...</whisper>``)
       and open-domain ``[...]`` natural-language cues with placeholders.
    3. Run remaining Markdown/URL removal and stage-direction stripping so
       parenthesis/asterisk/unclosed-HTML cues are cleanly removed.
    4. Compute character limit against ``spoken_text`` (excluding tags) and
       restore kept tags enforcing per-spot consecutive caps and total tag
       character budget.
    """
    original = text if isinstance(text, str) else str(text or "")
    limit = max(1, int(max_text_length or 180))
    tag_cap: int | None = (
        None if max_emotion_tags is None else max(0, int(max_emotion_tags))
    )
    total_tag_chars_cap: int | None = (
        None if max_total_tag_chars is None else max(0, int(max_total_tag_chars))
    )
    consecutive_cap = max(
        0,
        int(
            max_consecutive_emotion_tags
            if max_consecutive_emotion_tags is not None
            else DEFAULT_MAX_CONSECUTIVE_EMOTION_TAGS
        ),
    )

    working = original.replace("\x00", "")
    if len(working) > MAX_RAW_INPUT_CHARS:
        working = working[:MAX_RAW_INPUT_CHARS]
    working = working.replace("\r\n", "\n").replace("\r", "\n")

    if clean_markdown:
        working = _FENCED_CODE_RE.sub(" ", working)
        working = _MD_IMAGE_RE.sub(" ", working)
        working = _MD_LINK_URL_RE.sub(r"\1", working)

    paired_tags: list[str] = []
    tags_enabled = allow_emotion_tags and (tag_cap is None or tag_cap > 0)
    if tags_enabled:
        def _protect_paired_tag(match: re.Match[str]) -> str:
            tag_name = match.group(1).strip().lower()
            inner = match.group(2)
            idx = len(paired_tags)
            paired_tags.append(tag_name)
            return f"\x00PAIRO{idx}\x00{inner}\x00PAIRC{idx}\x00"

        working = _PAIRED_PROSODY_RE.sub(_protect_paired_tag, working)
    else:
        working = _PAIRED_PROSODY_RE.sub(r"\2", working)

    bracket_tags: list[str] = []
    if tags_enabled and consecutive_cap > 0:
        def _protect_emotion_tag(match: re.Match[str]) -> str:
            normalized = _normalize_open_emotion_tag(match.group(1))
            if normalized:
                idx = len(bracket_tags)
                bracket_tags.append(normalized)
                return f" \x00EMOTAG{idx}\x00 "
            return match.group(0)

        working = _EMOTION_TAG_CANDIDATE_RE.sub(_protect_emotion_tag, working)

    if clean_markdown:
        working = _MD_LINK_RE.sub(r"\1", working)
        working = _URL_RE.sub(" ", working)

    if not tags_enabled:
        def _strip_disabled_emotion_tag(match: re.Match[str]) -> str:
            if _normalize_open_emotion_tag(match.group(1)):
                return " "
            return match.group(0)

        working = _EMOTION_TAG_CANDIDATE_RE.sub(_strip_disabled_emotion_tag, working)

    stripped_stage = False
    if strip_stage_directions:
        if (
            _STAGE_ASTERISK_RE.search(working)
            or _STAGE_PAREN_CN_RE.search(working)
            or _STAGE_PAREN_EN_RE.search(working)
            or _STAGE_BRACKET_CN_RE.search(working)
        ):
            stripped_stage = True
        working = _STAGE_ASTERISK_RE.sub(" ", working)
        working = _STAGE_PAREN_CN_RE.sub(" ", working)
        working = _STAGE_PAREN_EN_RE.sub(" ", working)
        working = _STAGE_BRACKET_CN_RE.sub(" ", working)
        working = _STAGE_BRACKET_EN_RE.sub(" ", working)

    if clean_markdown:
        working = _HTML_TAG_RE.sub(" ", working)
        working = _HR_RE.sub(" ", working)
        working = _HEADING_RE.sub("", working)
        working = _BLOCKQUOTE_RE.sub("", working)
        working = _UNORDERED_LIST_RE.sub("", working)
        working = _ORDERED_LIST_RE.sub("", working)
        working = _BOLD_ASTERISK_RE.sub(r"\1", working)
        working = _BOLD_UNDERSCORE_RE.sub(r"\1", working)
        working = _STRIKE_RE.sub(r"\1", working)
        working = _INLINE_CODE_RE.sub(r"\1", working)
        working = _STRAY_MD_CHARS_RE.sub("", working)

    working = _MULTI_NEWLINE_RE.sub(" ", working)
    working = _MULTI_SPACE_RE.sub(" ", working).strip()

    spoken_text = _PAIRED_OPEN_PLACEHOLDER_RE.sub("", working)
    spoken_text = _PAIRED_CLOSE_PLACEHOLDER_RE.sub("", spoken_text)
    spoken_text = _ANY_EMOTION_PLACEHOLDER_RE.sub(" ", spoken_text)
    spoken_text = _MULTI_SPACE_RE.sub(" ", spoken_text).strip()
    cleaned_length = len(spoken_text)
    is_empty = cleaned_length == 0

    kept_tags: list[str] = []
    if is_empty:
        restored = ""
    elif bracket_tags or paired_tags:
        kept_total = 0
        kept_tag_chars = 0

        if bracket_tags:
            last_placeholder_end = -1
            consecutive_count = 0

            def _filter_bracket_tag(match: re.Match[str]) -> str:
                nonlocal last_placeholder_end, consecutive_count, kept_total, kept_tag_chars
                idx = int(match.group(1))
                gap = working[last_placeholder_end:match.start()] if last_placeholder_end >= 0 else ""
                gap = _PAIRED_OPEN_PLACEHOLDER_RE.sub("", gap)
                gap = _PAIRED_CLOSE_PLACEHOLDER_RE.sub("", gap)
                if last_placeholder_end >= 0 and not gap.strip():
                    consecutive_count += 1
                else:
                    consecutive_count = 1
                last_placeholder_end = match.end()

                if 0 <= idx < len(bracket_tags):
                    tag_cost = len(bracket_tags[idx]) + 2
                    within_total_cap = tag_cap is None or kept_total < tag_cap
                    within_char_cap = (
                        total_tag_chars_cap is None
                        or (kept_tag_chars + tag_cost) <= total_tag_chars_cap
                    )
                    if (
                        consecutive_count <= consecutive_cap
                        and within_total_cap
                        and within_char_cap
                    ):
                        kept_total += 1
                        kept_tag_chars += tag_cost
                        return f" \x00KEPTEMO{idx}\x00 "
                return " "

            step_a = _EMOTION_PLACEHOLDER_RE.sub(_filter_bracket_tag, working)
        else:
            step_a = working

        if paired_tags:
            def _filter_paired_block(match: re.Match[str]) -> str:
                nonlocal kept_total, kept_tag_chars
                idx = int(match.group(1))
                inner = _MULTI_SPACE_RE.sub(" ", match.group(2)).strip()
                inner_spoken = _KEPT_EMO_RE.sub(" ", inner)
                inner_spoken = _MULTI_SPACE_RE.sub(" ", inner_spoken).strip()
                if not inner_spoken:
                    return inner if inner else " "
                if 0 <= idx < len(paired_tags):
                    tag_cost = len(paired_tags[idx]) * 2 + 5
                    within_total_cap = tag_cap is None or kept_total < tag_cap
                    within_char_cap = (
                        total_tag_chars_cap is None
                        or (kept_tag_chars + tag_cost) <= total_tag_chars_cap
                    )
                    if within_total_cap and within_char_cap:
                        kept_total += 1
                        kept_tag_chars += tag_cost
                        return f"\x00KEPTPAIRO{idx}\x00{inner}\x00KEPTPAIRC{idx}\x00"
                return inner

            step_b = _PAIRED_BLOCK_PLACEHOLDER_RE.sub(_filter_paired_block, step_a)
            step_b = _PAIRED_OPEN_PLACEHOLDER_RE.sub("", step_b)
            step_b = _PAIRED_CLOSE_PLACEHOLDER_RE.sub("", step_b)
        else:
            step_b = step_a

        def _render_final_token(match: re.Match[str]) -> str:
            emo_idx, pair_o_idx, pair_c_idx = match.groups()
            if emo_idx is not None:
                idx = int(emo_idx)
                if 0 <= idx < len(bracket_tags):
                    tag = bracket_tags[idx]
                    kept_tags.append(tag)
                    return f" [{tag}] "
                return ""
            if pair_o_idx is not None:
                idx = int(pair_o_idx)
                if 0 <= idx < len(paired_tags):
                    tag = paired_tags[idx]
                    kept_tags.append(f"<{tag}>")
                    return f"<{tag}>"
                return ""
            idx = int(pair_c_idx)
            if 0 <= idx < len(paired_tags):
                tag = paired_tags[idx]
                return f"</{tag}>"
            return ""

        restored = _FINAL_TOKEN_RE.sub(_render_final_token, step_b)
        restored = _ANY_INTERNAL_PLACEHOLDER_RE.sub("", restored)
        restored = _MULTI_SPACE_RE.sub(" ", restored).strip()
    else:
        restored = spoken_text

    return CleanTextResult(
        original_text=original,
        cleaned_text=restored,
        original_length=len(original),
        cleaned_length=cleaned_length,
        max_length=limit,
        exceeds_limit=cleaned_length > limit,
        is_empty=is_empty,
        spoken_text=spoken_text,
        preserved_emotion_tags=kept_tags,
        stripped_stage_directions=stripped_stage,
    )


_SPLIT_TOKEN_RE = re.compile(
    r"<\s*(whisper|soft|emphasis|stress|forceful|slow|fast)\s*>([^<>]+?)</\s*\1\s*>|\[[^\[\]\n]{1,60}\]",
    re.IGNORECASE | re.DOTALL,
)
_SENTENCE_END_CHARS = frozenset("。！？!?…")
_CLAUSE_END_CHARS = frozenset("，,；;、：:")


def _tokenize_for_split(cleaned_text: str) -> list[tuple[str, int, bool]]:
    """Split cleaned text into atomic tokens without breaking emotion or paired tags."""
    tokens: list[tuple[str, int, bool]] = []
    pos = 0
    for match in _SPLIT_TOKEN_RE.finditer(cleaned_text):
        if match.start() > pos:
            for ch in cleaned_text[pos : match.start()]:
                tokens.append((ch, 1, False))
        full = match.group(0)
        if full.startswith("<"):
            inner = _EMOTION_TAG_CANDIDATE_RE.sub(" ", match.group(2))
            inner = _MULTI_SPACE_RE.sub(" ", inner).strip()
            tokens.append((full, len(inner), False))
        else:
            tokens.append((full, 0, True))
        pos = match.end()
    if pos < len(cleaned_text):
        for ch in cleaned_text[pos:]:
            tokens.append((ch, 1, False))
    return tokens


def split_voice_text(
    text: str,
    *,
    max_text_length: int = 180,
    max_chunks: int = 2,
    clean_markdown: bool = True,
    strip_stage_directions: bool = True,
    allow_emotion_tags: bool = False,
    max_emotion_tags: int | None = DEFAULT_MAX_EMOTION_TAGS,
    max_consecutive_emotion_tags: int = DEFAULT_MAX_CONSECUTIVE_EMOTION_TAGS,
) -> list[CleanTextResult]:
    """Split overlong cleaned voice text along sentence boundaries into <= max_chunks parts."""
    limit = max(1, int(max_text_length or 180))
    chunk_cap = max(2, int(max_chunks or 2))

    full_res = clean_voice_text(
        text,
        clean_markdown=clean_markdown,
        strip_stage_directions=strip_stage_directions,
        max_text_length=limit,
        allow_emotion_tags=allow_emotion_tags,
        max_emotion_tags=max_emotion_tags,
        max_consecutive_emotion_tags=max_consecutive_emotion_tags,
    )
    if full_res.is_empty:
        return []
    if not full_res.exceeds_limit:
        return [full_res]

    tokens = _tokenize_for_split(full_res.cleaned_text)
    if not tokens:
        return []

    prefix_spoken = [0]
    for _tok_text, tok_spoken, _is_tag in tokens:
        prefix_spoken.append(prefix_spoken[-1] + tok_spoken)

    total_spoken = prefix_spoken[-1]
    if total_spoken <= limit:
        return [full_res]

    raw_chunks: list[str] = []
    start_idx = 0
    n_tokens = len(tokens)
    for remaining_slots in range(chunk_cap, 0, -1):
        rem_spoken = total_spoken - prefix_spoken[start_idx]
        if rem_spoken <= limit:
            raw_chunks.append("".join(tok[0] for tok in tokens[start_idx:]))
            start_idx = n_tokens
            break
        if remaining_slots == 1:
            return []

        ideal = rem_spoken / remaining_slots
        best_idx = -1
        best_key: tuple[int, float] = (-1, float("inf"))

        for i in range(start_idx + 1, n_tokens):
            left_spoken = prefix_spoken[i] - prefix_spoken[start_idx]
            right_spoken = total_spoken - prefix_spoken[i]
            if left_spoken <= 0 or right_spoken <= 0:
                continue
            if left_spoken > limit:
                break
            if remaining_slots == 2 and right_spoken > limit:
                continue
            if tokens[i - 1][2]:
                continue

            prev_text = tokens[i - 1][0]
            next_text = tokens[i][0]
            last_ch = prev_text[-1] if prev_text else ""
            if last_ch in _SENTENCE_END_CHARS:
                tier = 3
            elif last_ch in _CLAUSE_END_CHARS:
                tier = 2
            elif prev_text.isspace() or next_text.isspace():
                tier = 1
            else:
                tier = 0

            key = (tier, -abs(left_spoken - ideal))
            if best_idx < 0 or key > best_key:
                best_idx = i
                best_key = key

        if best_idx < 0:
            return []

        raw_chunks.append("".join(tok[0] for tok in tokens[start_idx:best_idx]))
        start_idx = best_idx

    if start_idx < n_tokens or not (1 < len(raw_chunks) <= chunk_cap):
        return []

    results: list[CleanTextResult] = []
    for piece in raw_chunks:
        cleaned_chunk = clean_voice_text(
            piece,
            clean_markdown=clean_markdown,
            strip_stage_directions=strip_stage_directions,
            max_text_length=limit,
            allow_emotion_tags=allow_emotion_tags,
            max_emotion_tags=max_emotion_tags,
            max_consecutive_emotion_tags=max_consecutive_emotion_tags,
        )
        if cleaned_chunk.is_empty or cleaned_chunk.exceeds_limit:
            return []
        results.append(cleaned_chunk)
    return results


def detect_audio_format(file_path: str | Path) -> AudioProbeResult:
    """Detect audio container/codec from magic bytes with suffix fallback."""
    path = Path(file_path)
    size_bytes = path.stat().st_size if path.exists() and path.is_file() else 0

    header = b""
    if path.exists() and path.is_file():
        with path.open("rb") as fh:
            header = fh.read(64)

    if header.startswith(b"OggS"):
        is_opus = b"OpusHead" in header
        return AudioProbeResult(
            fmt="ogg",
            mime_type="audio/ogg",
            is_ogg_opus=is_opus,
            size_bytes=size_bytes,
        )

    if len(header) >= 12 and header[:4] == b"RIFF" and header[8:12] == b"WAVE":
        return AudioProbeResult(
            fmt="wav",
            mime_type="audio/wav",
            is_ogg_opus=False,
            size_bytes=size_bytes,
        )

    if header.startswith(b"ID3") or (
        len(header) >= 2 and header[0] == 0xFF and (header[1] & 0xE0) == 0xE0
    ):
        return AudioProbeResult(
            fmt="mp3",
            mime_type="audio/mpeg",
            is_ogg_opus=False,
            size_bytes=size_bytes,
        )

    if header.startswith(b"fLaC"):
        return AudioProbeResult(
            fmt="flac",
            mime_type="audio/flac",
            is_ogg_opus=False,
            size_bytes=size_bytes,
        )

    if len(header) >= 8 and header[4:8] == b"ftyp":
        return AudioProbeResult(
            fmt="m4a",
            mime_type="audio/mp4",
            is_ogg_opus=False,
            size_bytes=size_bytes,
        )

    suffix_map = {
        ".ogg": ("ogg", "audio/ogg", False),
        ".opus": ("opus", "audio/opus", False),
        ".wav": ("wav", "audio/wav", False),
        ".mp3": ("mp3", "audio/mpeg", False),
        ".m4a": ("m4a", "audio/mp4", False),
        ".mp4": ("m4a", "audio/mp4", False),
        ".flac": ("flac", "audio/flac", False),
        ".aac": ("aac", "audio/aac", False),
    }
    ext = path.suffix.lower()
    if ext in suffix_map:
        fmt, mime_type, is_opus = suffix_map[ext]
        return AudioProbeResult(
            fmt=fmt,
            mime_type=mime_type,
            is_ogg_opus=is_opus,
            size_bytes=size_bytes,
        )

    return AudioProbeResult(
        fmt="unknown",
        mime_type="application/octet-stream",
        is_ogg_opus=False,
        size_bytes=size_bytes,
    )


def probe_ogg_opus_duration_sec(file_path: str | Path) -> int | None:
    """Estimate OGG/Opus duration in seconds from the final OggS granule position."""
    path = Path(file_path)
    if not path.exists() or not path.is_file():
        return None
    try:
        size = path.stat().st_size
        if size < 28:
            return None
        read_size = min(size, 65536)
        with path.open("rb") as fh:
            fh.seek(size - read_size)
            tail = fh.read(read_size)
    except OSError:
        return None

    pos = tail.rfind(b"OggS")
    max_granule = 48000 * 3600 * 12
    while pos >= 0:
        if pos + 14 <= len(tail) and tail[pos + 4] == 0 and (tail[pos + 5] & 0xF8) == 0:
            granule = struct.unpack_from("<q", tail, pos + 6)[0]
            if 0 < granule <= max_granule:
                return max(1, int(round(granule / 48000.0)))
        if pos == 0:
            break
        pos = tail.rfind(b"OggS", 0, pos)
    return None


def _has_pyav() -> bool:
    return importlib.util.find_spec("av") is not None


def _build_leading_silence_filter(leading_silence_ms: int) -> str:
    """Build ffmpeg audio filter for anti-pop fade-in and leading/trailing silence."""
    pad_ms = max(0, min(2000, int(leading_silence_ms or 0)))
    if pad_ms <= 0:
        return ""
    return (
        "aformat=sample_rates=48000:channel_layouts=mono,"
        f"afade=t=in:st=0:d=0.015,adelay={pad_ms},apad=pad_len=5760"
    )


def _transcode_with_pyav_sync(src: Path, dst: Path, leading_silence_ms: int = 0) -> None:
    """In-process OGG/Opus fallback transcoding using PyAV (av)."""
    import av  # type: ignore[import-not-found]

    pad_ms = max(0, min(2000, int(leading_silence_ms or 0)))
    fade_samples = 720  # 15 ms at 48 kHz
    tail_samples = 5760  # 120 ms tail guard at 48 kHz
    fade_idx = 0

    with av.open(str(src), mode="r") as in_container:
        audio_stream = next(
            (s for s in in_container.streams if s.type == "audio"), None
        )
        if audio_stream is None:
            raise TranscodeError("No audio stream found in source file")

        with av.open(str(dst), mode="w", format="ogg") as out_container:
            out_stream = out_container.add_stream("libopus", rate=48000)
            out_stream.layout = "mono"
            out_stream.bit_rate = 64000
            try:
                out_stream.options = {"application": "audio"}
            except Exception:
                pass
            resampler = av.AudioResampler(
                format="s16",
                layout="mono",
                rate=48000,
            )

            def _emit_silence(total_samples: int) -> None:
                rem = max(0, int(total_samples))
                while rem > 0:
                    chunk = min(960, rem)
                    silent = av.AudioFrame(format="s16", layout="mono", samples=chunk)
                    silent.sample_rate = 48000
                    silent.planes[0].update(bytes(chunk * 2))
                    for out_pkt in out_stream.encode(silent):
                        out_container.mux(out_pkt)
                    rem -= chunk

            def _apply_fade_in(frame: Any) -> Any:
                nonlocal fade_idx
                if pad_ms <= 0 or fade_idx >= fade_samples:
                    return frame
                samples = frame.samples
                if samples <= 0:
                    return frame
                buf = array("h")
                buf.frombytes(bytes(frame.planes[0])[: samples * 2])
                limit = min(len(buf), fade_samples - fade_idx)
                for idx in range(limit):
                    gain = (fade_idx + idx) / fade_samples
                    buf[idx] = int(buf[idx] * gain)
                fade_idx += limit
                frame.planes[0].update(buf.tobytes())
                return frame

            if pad_ms > 0:
                _emit_silence(int(48000 * pad_ms / 1000))

            for packet in in_container.demux(audio_stream):
                for frame in packet.decode():
                    frame.pts = None
                    for resampled in resampler.resample(frame):
                        resampled = _apply_fade_in(resampled)
                        for out_pkt in out_stream.encode(resampled):
                            out_container.mux(out_pkt)

            for resampled in resampler.resample(None):
                resampled = _apply_fade_in(resampled)
                for out_pkt in out_stream.encode(resampled):
                    out_container.mux(out_pkt)

            if pad_ms > 0:
                _emit_silence(tail_samples)

            for out_pkt in out_stream.encode(None):
                out_container.mux(out_pkt)


def _is_temp_path(path: Path) -> bool:
    """Return True if path resides inside system temp or a temp/tmp segment."""
    try:
        resolved = path.resolve()
        sys_tmp = Path(tempfile.gettempdir()).resolve()
        if resolved == sys_tmp or sys_tmp in resolved.parents:
            return True
    except OSError:
        pass

    lowered_parts = {part.lower() for part in path.parts}
    return any(token in lowered_parts for token in ("tmp", "temp", "tmp_audio"))


def _is_valid_ffmpeg_name(path_str: str) -> bool:
    name = Path(path_str).name.lower()
    return name.startswith("ffmpeg")


class AudioManager:
    """Manages async ffmpeg transcoding, concurrency limits, and temp storage."""

    def __init__(
        self,
        temp_dir: str | Path | None = None,
        fallback_dir: str | Path | None = None,
        max_concurrent_transcodes: int = 2,
    ) -> None:
        self.fallback_dir = Path(fallback_dir) if fallback_dir else None
        self.temp_dir = self._init_temp_dir(temp_dir, self.fallback_dir)
        self._max_concurrent = max(1, int(max_concurrent_transcodes or 2))
        self._semaphore: asyncio.Semaphore | None = None
        self._ffmpeg_cache: dict[str, tuple[float, dict]] = {}
        self._ffmpeg_cache_ttl = 60.0

    @staticmethod
    def _init_temp_dir(
        preferred: str | Path | None,
        fallback_dir: Path | None,
    ) -> Path:
        candidates: list[Path] = []
        if preferred is not None:
            candidates.append(Path(preferred))
        candidates.append(Path(tempfile.gettempdir()) / "astrbot_plugin_active_voice")
        if fallback_dir is not None:
            candidates.append(fallback_dir / "tmp_audio")

        for candidate in candidates:
            try:
                candidate.mkdir(parents=True, exist_ok=True)
                probe = candidate / f".init_{uuid.uuid4().hex}"
                probe.write_bytes(b"ok")
                probe.unlink(missing_ok=True)
                return candidate
            except OSError:
                continue

        # Return the primary candidate even if currently unwritable so health checks report it.
        return candidates[0]

    def _get_semaphore(self) -> asyncio.Semaphore:
        if self._semaphore is None:
            self._semaphore = asyncio.Semaphore(self._max_concurrent)
        return self._semaphore

    def update_concurrency(self, limit: int) -> None:
        normalized = max(1, int(limit or 2))
        if normalized != self._max_concurrent:
            self._max_concurrent = normalized
            # Drop cached semaphore so the next async turn acquires one with the new bound.
            self._semaphore = None

    def check_temp_dir(self) -> dict:
        """Verify temp directory writability and count leftover files."""
        probe = self.temp_dir / f".probe_{uuid.uuid4().hex}"
        writable = False
        error = ""
        try:
            self.temp_dir.mkdir(parents=True, exist_ok=True)
            probe.write_bytes(b"probe")
            probe.unlink(missing_ok=True)
            writable = True
        except OSError as exc:
            error = str(exc)

        leftover_files = 0
        try:
            if self.temp_dir.exists():
                leftover_files = sum(
                    1
                    for entry in self.temp_dir.iterdir()
                    if entry.is_file() and not entry.name.startswith(".probe_")
                )
        except OSError as exc:
            if not error:
                error = str(exc)

        return {
            "path": str(self.temp_dir),
            "writable": writable,
            "leftover_files": leftover_files,
            "error": error,
        }

    def cleanup_expired_files(self, max_age_sec: int = 600) -> int:
        """Delete regular files in temp_dir older than max_age_sec."""
        if not self.temp_dir.exists():
            return 0
        now = time.time()
        threshold = max(0, int(max_age_sec))
        removed = 0
        try:
            for entry in self.temp_dir.iterdir():
                if not entry.is_file():
                    continue
                try:
                    age = now - entry.stat().st_mtime
                    if age >= threshold:
                        entry.unlink(missing_ok=True)
                        removed += 1
                except OSError:
                    continue
        except OSError:
            return removed
        return removed

    def safe_remove_file(
        self,
        path: str | Path | None,
        allow_external_temp: bool = False,
    ) -> bool:
        """Safely delete a temp file inside managed temp_dir or an approved temp path."""
        if not path:
            return False
        target = Path(path)
        if not target.exists() or not target.is_file():
            return False

        try:
            resolved_target = target.resolve()
            resolved_temp = self.temp_dir.resolve()
            in_managed = resolved_temp in resolved_target.parents
        except OSError:
            in_managed = False

        if not in_managed:
            if not (allow_external_temp and _is_temp_path(target)):
                return False

        try:
            target.unlink(missing_ok=True)
            return True
        except OSError:
            return False

    @staticmethod
    def resolve_ffmpeg(ffmpeg_path: str = "ffmpeg") -> str | None:
        configured = (ffmpeg_path or "ffmpeg").strip() or "ffmpeg"
        if not _is_valid_ffmpeg_name(configured):
            return None
        candidate = Path(configured)
        if candidate.is_file() and _is_valid_ffmpeg_name(str(candidate)):
            return str(candidate)
        located = shutil.which(configured)
        if located and _is_valid_ffmpeg_name(located):
            return located
        if configured == "ffmpeg":
            for common in (
                "/usr/bin/ffmpeg",
                "/usr/local/bin/ffmpeg",
                "/usr/local/sbin/ffmpeg",
                "/opt/homebrew/bin/ffmpeg",
            ):
                if Path(common).is_file():
                    return common
            if importlib.util.find_spec("imageio_ffmpeg") is not None:
                try:
                    import imageio_ffmpeg  # type: ignore[import-not-found]

                    bundled = imageio_ffmpeg.get_ffmpeg_exe()
                    if bundled and Path(bundled).is_file() and _is_valid_ffmpeg_name(bundled):
                        return bundled
                except Exception:
                    pass
        return None

    async def check_ffmpeg(
        self, ffmpeg_path: str = "ffmpeg", *, force_refresh: bool = False
    ) -> dict:
        """Check whether ffmpeg CLI or PyAV fallback is available."""
        configured = (ffmpeg_path or "ffmpeg").strip() or "ffmpeg"
        now = time.monotonic()
        if not force_refresh:
            cached = self._ffmpeg_cache.get(configured)
            if cached is not None and (now - cached[0]) < self._ffmpeg_cache_ttl:
                return dict(cached[1])

        resolved = self.resolve_ffmpeg(configured)
        if not resolved:
            if _has_pyav():
                result = {
                    "available": True,
                    "engine": "pyav",
                    "configured_path": configured,
                    "resolved_path": "python:av",
                    "version": "PyAV (libopus) 内置转码",
                    "error": "",
                }
            else:
                result = {
                    "available": False,
                    "engine": "none",
                    "configured_path": configured,
                    "resolved_path": "",
                    "version": "",
                    "error": (
                        f"未检测到 {configured} 或 PyAV；缺少 OGG/Opus 转码时，"
                        "Telegram 会将原始 WAV/MP3 显示为普通文件而非语音气泡。"
                    ),
                }
            self._ffmpeg_cache[configured] = (now, dict(result))
            return result

        proc = None
        try:
            proc = await asyncio.create_subprocess_exec(
                resolved,
                "-version",
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.PIPE,
            )
            stdout, stderr = await asyncio.wait_for(proc.communicate(), timeout=5.0)
            if proc.returncode != 0:
                err_text = (stderr or stdout or b"").decode("utf-8", errors="replace").strip()
                if _has_pyav():
                    result = {
                        "available": True,
                        "engine": "pyav",
                        "configured_path": configured,
                        "resolved_path": "python:av",
                        "version": "PyAV (libopus) 内置转码",
                        "error": "",
                    }
                else:
                    result = {
                        "available": False,
                        "engine": "none",
                        "configured_path": configured,
                        "resolved_path": resolved,
                        "version": "",
                        "error": err_text or f"ffmpeg exited with code {proc.returncode}",
                    }
                self._ffmpeg_cache[configured] = (now, dict(result))
                return result
            first_line = (
                (stdout or b"")
                .decode("utf-8", errors="replace")
                .splitlines()[0:1]
            )
            version_line = first_line[0].strip() if first_line else "ffmpeg ready"
            result = {
                "available": True,
                "engine": "ffmpeg",
                "configured_path": configured,
                "resolved_path": resolved,
                "version": version_line,
                "error": "",
            }
            self._ffmpeg_cache[configured] = (now, dict(result))
            return result
        except asyncio.TimeoutError:
            if proc is not None:
                try:
                    proc.kill()
                except ProcessLookupError:
                    pass
                await proc.wait()
            result = {
                "available": False,
                "engine": "none",
                "configured_path": configured,
                "resolved_path": resolved,
                "version": "",
                "error": "Timed out while checking ffmpeg -version",
            }
            self._ffmpeg_cache[configured] = (now, dict(result))
            return result
        except asyncio.CancelledError:
            if proc is not None:
                try:
                    proc.kill()
                except ProcessLookupError:
                    pass
                try:
                    await proc.wait()
                except Exception:
                    pass
            raise
        except OSError as exc:
            if _has_pyav():
                result = {
                    "available": True,
                    "engine": "pyav",
                    "configured_path": configured,
                    "resolved_path": "python:av",
                    "version": "PyAV (libopus) 内置转码",
                    "error": "",
                }
            else:
                result = {
                    "available": False,
                    "engine": "none",
                    "configured_path": configured,
                    "resolved_path": resolved,
                    "version": "",
                    "error": str(exc),
                }
            self._ffmpeg_cache[configured] = (now, dict(result))
            return result

    async def transcode_to_ogg_opus(
        self,
        input_path: str | Path,
        ffmpeg_path: str = "ffmpeg",
        timeout_sec: int = 20,
        leading_silence_ms: int = 0,
    ) -> Path:
        """Transcode input audio into Telegram-compatible mono OGG/Opus."""
        src = Path(input_path)
        if not src.exists() or not src.is_file() or src.stat().st_size == 0:
            raise TranscodeError(f"Source audio file is missing or empty: {src}")

        resolved = self.resolve_ffmpeg(ffmpeg_path)
        use_pyav = resolved is None and _has_pyav()
        if not resolved and not use_pyav:
            raise FfmpegMissingError(f"ffmpeg not found: {ffmpeg_path or 'ffmpeg'}")

        self.temp_dir.mkdir(parents=True, exist_ok=True)
        output_path = self.temp_dir / f"voice_{uuid.uuid4().hex}.ogg"
        timeout = max(1, float(timeout_sec or 20))
        pad_ms = max(0, min(2000, int(leading_silence_ms or 0)))

        async def _run_pyav() -> None:
            try:
                try:
                    asyncio.get_running_loop()
                    await asyncio.wait_for(
                        asyncio.to_thread(_transcode_with_pyav_sync, src, output_path, pad_ms),
                        timeout=timeout,
                    )
                except RuntimeError:
                    _transcode_with_pyav_sync(src, output_path, pad_ms)
            except asyncio.TimeoutError as exc:
                output_path.unlink(missing_ok=True)
                raise TranscodeTimeoutError(
                    f"PyAV transcode timed out after {timeout}s"
                ) from exc
            except TranscodeError:
                output_path.unlink(missing_ok=True)
                raise
            except Exception as exc:
                output_path.unlink(missing_ok=True)
                raise TranscodeError(f"PyAV transcode failed: {exc}") from exc

        semaphore = self._get_semaphore()
        async with semaphore:
            if use_pyav:
                await _run_pyav()
            else:
                proc = None
                cmd = [
                    resolved,
                    "-y",
                    "-hide_banner",
                    "-loglevel",
                    "error",
                    "-i",
                    str(src),
                    "-vn",
                    "-map_metadata",
                    "-1",
                ]
                af_filter = _build_leading_silence_filter(pad_ms)
                if af_filter:
                    cmd.extend(["-af", af_filter])
                cmd.extend(
                    [
                        "-ac",
                        "1",
                        "-ar",
                        "48000",
                        "-c:a",
                        "libopus",
                        "-b:a",
                        "64k",
                        "-vbr",
                        "on",
                        "-application",
                        "audio",
                        "-f",
                        "ogg",
                        str(output_path),
                    ]
                )
                try:
                    proc = await asyncio.create_subprocess_exec(
                        *cmd,
                        stdout=asyncio.subprocess.PIPE,
                        stderr=asyncio.subprocess.PIPE,
                    )
                    stdout, stderr = await asyncio.wait_for(
                        proc.communicate(),
                        timeout=timeout,
                    )
                except asyncio.TimeoutError as exc:
                    if proc is not None:
                        try:
                            proc.kill()
                        except ProcessLookupError:
                            pass
                        await proc.wait()
                    output_path.unlink(missing_ok=True)
                    raise TranscodeTimeoutError(
                        f"ffmpeg transcode timed out after {timeout}s"
                    ) from exc
                except asyncio.CancelledError:
                    if proc is not None:
                        try:
                            proc.kill()
                        except ProcessLookupError:
                            pass
                        try:
                            await proc.wait()
                        except Exception:
                            pass
                    output_path.unlink(missing_ok=True)
                    raise
                except OSError as exc:
                    if _has_pyav():
                        output_path.unlink(missing_ok=True)
                        await _run_pyav()
                    else:
                        output_path.unlink(missing_ok=True)
                        raise TranscodeError(f"Failed to start ffmpeg: {exc}") from exc
                except RuntimeError as exc:
                    output_path.unlink(missing_ok=True)
                    raise TranscodeError(f"Failed to start ffmpeg: {exc}") from exc
                else:
                    if proc.returncode != 0:
                        err_msg = (
                            (stderr or stdout or b"")
                            .decode("utf-8", errors="replace")
                            .strip()
                        )
                        output_path.unlink(missing_ok=True)
                        raise TranscodeError(
                            err_msg or f"ffmpeg exited with status {proc.returncode}"
                        )

            if not output_path.exists() or output_path.stat().st_size == 0:
                output_path.unlink(missing_ok=True)
                raise TranscodeError("Transcoder completed without producing an OGG file")

            probe = detect_audio_format(output_path)
            if not probe.is_ogg_opus:
                output_path.unlink(missing_ok=True)
                raise TranscodeError(
                    f"Output audio is not OGG/Opus (detected {probe.fmt})"
                )

            return output_path
