from __future__ import annotations

import asyncio
import base64
from dataclasses import dataclass
import json
import os
from pathlib import Path
import re
import shutil
import sys
import tempfile
import types
import unittest
import uuid


PLUGIN_DIR = Path(__file__).resolve().parent.parent
if str(PLUGIN_DIR) not in sys.path:
    sys.path.insert(0, str(PLUGIN_DIR))


def drive_coro(coro):
    """Drive an async coroutine to completion without creating an event loop.

    Strictly avoids asyncio.run() / ProactorEventLoop socketpair deadlocks in
    restricted Windows environments.
    """
    value = None
    exc = None
    while True:
        try:
            if exc is not None:
                step = coro.throw(exc)
                exc = None
            else:
                step = coro.send(value)
        except StopIteration as done:
            return done.value

        if hasattr(step, "__await__"):
            value = drive_coro(step.__await__())
        elif step is None:
            value = None
        else:
            value = step


def install_astrbot_stubs():
    """Install minimal in-memory AstrBot v4.30+ stubs for unit testing."""
    try:
        import pydantic  # noqa: F401
    except ImportError:
        pydantic_mod = types.ModuleType("pydantic")
        pydantic_dc_mod = types.ModuleType("pydantic.dataclasses")

        def Field(*, default=None, default_factory=None, **_kwargs):
            from dataclasses import field

            if default_factory is not None:
                return field(default_factory=default_factory)
            return field(default=default)

        pydantic_mod.Field = Field
        pydantic_dc_mod.dataclass = dataclass
        sys.modules["pydantic"] = pydantic_mod
        sys.modules["pydantic.dataclasses"] = pydantic_dc_mod

    astrbot_mod = types.ModuleType("astrbot")
    api_mod = types.ModuleType("astrbot.api")
    agents_mod = types.ModuleType("astrbot.api.agents")
    event_mod = types.ModuleType("astrbot.api.event")
    comp_mod = types.ModuleType("astrbot.api.message_components")
    star_mod = types.ModuleType("astrbot.api.star")
    web_mod = types.ModuleType("astrbot.api.web")

    class AstrBotConfig(dict):
        def __init__(self, initial=None):
            super().__init__(initial or {})
            self.save_calls = 0

        def save_config(self):
            self.save_calls += 1

    from typing import Generic, TypeVar

    _T = TypeVar("_T")

    class FunctionTool(Generic[_T]):
        pass

    ToolExecResult = str

    class _Logger:
        def debug(self, *args, **kwargs):
            pass

        def info(self, *args, **kwargs):
            pass

        def warning(self, *args, **kwargs):
            pass

        def exception(self, *args, **kwargs):
            pass

    class AstrAgentContext:
        def __init__(self, event=None):
            self.event = event

    class ContextWrapper(Generic[_T]):
        def __init__(self, context=None):
            self.context = context

    class Plain:
        def __init__(self, text=""):
            self.text = text

    class Record:
        def __init__(self, file=""):
            self.file = file

        @classmethod
        def fromFileSystem(cls, path=""):
            return cls(file=path)

    class MessageChain:
        def __init__(self, chain=None):
            self.chain = list(chain or [])

    class AstrMessageEvent:
        def __init__(
            self,
            umo="telegram:FriendMessage:10001",
            platform="telegram",
            sender_name="Alice",
            sender_id="10001",
            group_id="",
            send_error: Exception | None = None,
        ):
            self.unified_msg_origin = umo
            self._platform = platform
            self._sender_name = sender_name
            self._sender_id = sender_id
            self._group_id = group_id
            self._send_error = send_error
            self.sent_chains = []

        def get_platform_name(self):
            return self._platform

        def get_sender_name(self):
            return self._sender_name

        def get_sender_id(self):
            return self._sender_id

        def get_group_id(self):
            return self._group_id

        async def send(self, chain):
            if self._send_error is not None:
                raise self._send_error
            self.sent_chains.append(chain)

    class _EventMessageType:
        ALL = "ALL"

    class _Filter:
        EventMessageType = _EventMessageType

        @staticmethod
        def event_message_type(_kind):
            def deco(fn):
                return fn

            return deco

    class Star:
        def __init__(self, context):
            self.context = context

    class Context:
        def __init__(self, providers=None, default_provider=None):
            self.providers = list(providers or [])
            self.default_provider = default_provider
            self.llm_tools = []
            self.removed_tools = []
            self.web_apis = {}
            self.sent_messages = []
            self.sync_tts_called = False
            self.async_tts_umos = []
            self.send_message_error: Exception | None = None

        def add_llm_tools(self, *tools):
            self.llm_tools.extend(tools)

        def remove_llm_tools(self, name):
            self.removed_tools.append(name)

        def register_llm_tool(self, *args, **kwargs):
            raise AssertionError("Deprecated register_llm_tool must never be called")

        def register_web_api(self, route, handler, methods, desc):
            self.web_apis[route] = {
                "handler": handler,
                "methods": methods,
                "desc": desc,
            }

        def get_all_tts_providers(self):
            return list(self.providers)

        def get_using_tts_provider(self, *args, **kwargs):
            self.sync_tts_called = True
            raise AssertionError("Deprecated sync get_using_tts_provider must never be called")

        async def get_using_tts_provider_async(self, umo=None):
            self.async_tts_umos.append(umo)
            return self.default_provider

        async def send_message(self, umo, chain):
            if self.send_message_error is not None:
                raise self.send_message_error
            self.sent_messages.append((umo, chain))

    class StarTools:
        data_dir_override: Path | None = None

        @classmethod
        def get_data_dir(cls, _plugin_name=""):
            assert cls.data_dir_override is not None
            return cls.data_dir_override

    def register(*args, **kwargs):
        def deco(cls):
            return cls

        return deco

    class _Query(dict):
        pass

    class _RequestProxy:
        def __init__(self):
            self._json_body = {}
            self.query = _Query()

        def set_json(self, body):
            self._json_body = body

        def set_query(self, params):
            self.query = _Query(params)

        async def json(self):
            return self._json_body

    def json_response(payload):
        return {"status": 200, "body": payload}

    def error_response(message, status_code=400):
        return {"status": status_code, "body": {"ok": False, "error": message}}

    req_proxy = _RequestProxy()

    api_mod.AstrBotConfig = AstrBotConfig
    api_mod.FunctionTool = FunctionTool
    api_mod.ToolExecResult = ToolExecResult
    api_mod.logger = _Logger()

    agents_mod.AstrAgentContext = AstrAgentContext
    agents_mod.ContextWrapper = ContextWrapper

    event_mod.AstrMessageEvent = AstrMessageEvent
    event_mod.MessageChain = MessageChain
    event_mod.filter = _Filter

    comp_mod.Plain = Plain
    comp_mod.Record = Record

    star_mod.Context = Context
    star_mod.Star = Star
    star_mod.StarTools = StarTools
    star_mod.register = register

    web_mod.json_response = json_response
    web_mod.error_response = error_response
    web_mod.request = req_proxy

    sys.modules["astrbot"] = astrbot_mod
    sys.modules["astrbot.api"] = api_mod
    sys.modules["astrbot.api.agents"] = agents_mod
    sys.modules["astrbot.api.event"] = event_mod
    sys.modules["astrbot.api.message_components"] = comp_mod
    sys.modules["astrbot.api.star"] = star_mod
    sys.modules["astrbot.api.web"] = web_mod

    return {
        "AstrBotConfig": AstrBotConfig,
        "AstrAgentContext": AstrAgentContext,
        "ContextWrapper": ContextWrapper,
        "AstrMessageEvent": AstrMessageEvent,
        "Context": Context,
        "Record": Record,
        "StarTools": StarTools,
        "request": req_proxy,
    }


STUBS = install_astrbot_stubs()

import audio_utils  # noqa: E402
from history_store import HistoryStore  # noqa: E402
import main as plugin_main  # noqa: E402


class FakeTTSProvider:
    def __init__(
        self,
        pid: str,
        *,
        model: str = "s1",
        ptype: str = "fish_audio",
        reference_id: str = "ref_123",
        audio_bytes: bytes = b"RIFF\x00\x00\x00\x00WAVEfmt ",
        suffix: str = ".wav",
        error: Exception | None = None,
        temp_dir: Path | None = None,
    ):
        self._id = pid
        self._model = model
        self._type = ptype
        self.provider_config = {
            "id": pid,
            "model": model,
            "type": ptype,
            "reference_id": reference_id,
        }
        self._audio_bytes = audio_bytes
        self._suffix = suffix
        self._error = error
        self._temp_dir = temp_dir or Path(tempfile.gettempdir())
        self.calls = []

    def meta(self):
        return types.SimpleNamespace(id=self._id, model=self._model, type=self._type)

    async def get_audio(self, text: str) -> str:
        self.calls.append(text)
        if self._error is not None:
            raise self._error
        out = self._temp_dir / f"fake_tts_{uuid.uuid4().hex}{self._suffix}"
        out.write_bytes(self._audio_bytes)
        return str(out)


class _DummySemaphore:
    async def __aenter__(self):
        return self

    async def __aexit__(self, exc_type, exc, tb):
        return False


class ActiveVoiceTests(unittest.TestCase):
    def setUp(self):
        self.tmp_root = Path(tempfile.mkdtemp(prefix="av_test_"))
        self.data_dir = self.tmp_root / "data"
        self.temp_dir = self.tmp_root / "tmp_audio"
        self.data_dir.mkdir(parents=True, exist_ok=True)
        self.temp_dir.mkdir(parents=True, exist_ok=True)
        STUBS["StarTools"].data_dir_override = self.data_dir

    def tearDown(self):
        shutil.rmtree(self.tmp_root, ignore_errors=True)

    def test_version_consistency_across_repo(self):
        metadata_text = (PLUGIN_DIR / "metadata.yaml").read_text(encoding="utf-8")
        match = re.search(r"^version:\s*(\S+)", metadata_text, re.MULTILINE)
        self.assertIsNotNone(match)
        self.assertEqual(match.group(1), plugin_main.PLUGIN_VERSION)
        self.assertEqual(plugin_main.PLUGIN_VERSION, "1.0.11")
        self.assertIn("https://github.com/731342224/astrbot_plugin_active_voice", metadata_text)
        self.assertIn("support_platforms:\n  - telegram", metadata_text)

        pkg = (PLUGIN_DIR / "frontend" / "package.json").read_text(encoding="utf-8")
        self.assertIn('"version": "1.0.11"', pkg)

        logo_path = PLUGIN_DIR / "logo.png"
        self.assertTrue(logo_path.exists())
        self.assertTrue(logo_path.read_bytes().startswith(b"\x89PNG"))

        app_tsx = (PLUGIN_DIR / "frontend" / "src" / "App.tsx").read_text(encoding="utf-8")
        self.assertNotIn("history?status=", app_tsx)
        self.assertNotIn("history/audio?id=", app_tsx)

    def test_conf_schema_integrity(self):
        schema_path = PLUGIN_DIR / "_conf_schema.json"
        schema = json.loads(schema_path.read_text(encoding="utf-8"))
        self.assertIsInstance(schema, dict)
        valid_types = {"bool", "int", "float", "string", "text", "list", "object"}

        def _validate_node(node: dict, path: str) -> None:
            self.assertIsInstance(node, dict, f"{path} must be object")
            self.assertIn("type", node, f"{path} missing 'type'")
            ftype = node["type"]
            self.assertIn(ftype, valid_types, f"{path} invalid type {ftype}")
            self.assertTrue(
                isinstance(node.get("description"), str) and node["description"].strip(),
                f"{path} missing non-empty description",
            )
            if ftype == "object":
                items = node.get("items")
                self.assertIsInstance(items, dict, f"{path}.items must be dict")
                self.assertGreater(len(items), 0, f"{path}.items must be non-empty")
                for child_key, child_val in items.items():
                    _validate_node(child_val, f"{path}.{child_key}")
            else:
                self.assertIn("default", node, f"{path} missing default")
                if ftype == "list":
                    self.assertIsInstance(node["default"], list, f"{path} list default must be list")
                    if "items" in node:
                        self.assertIsInstance(node["items"], dict, f"{path}.items must be dict")
                        self.assertIn("type", node["items"], f"{path}.items missing type")

        for key, val in schema.items():
            _validate_node(val, key)

    def test_probe_ogg_opus_duration_sec(self):
        import struct

        ogg_file = self.temp_dir / "dur.ogg"
        # OggS header (27 bytes): magic(4), ver(1), type(1), granule(8), serial(4), seq(4), crc(4), segs(1)
        granule = 48000 * 3
        page = bytearray(b"OggS\x00\x02" + struct.pack("<q", granule) + b"\x00" * 13)
        ogg_file.write_bytes(bytes(page) + b"OpusHead")
        self.assertEqual(audio_utils.probe_ogg_opus_duration_sec(ogg_file), 3)

    def test_clean_voice_text(self):
        raw = (
            "（轻笑）*叹气* **晚安**呀！[小声] "
            "看看这个 [链接](https://example.com) https://foo.bar\n"
            "```python\nprint(1)\n```\n早点睡。"
        )
        res = audio_utils.clean_voice_text(
            raw,
            clean_markdown=True,
            strip_stage_directions=True,
            max_text_length=180,
        )
        self.assertEqual(res.cleaned_text, "晚安呀！ 看看这个 链接 早点睡。")
        self.assertFalse(res.is_empty)
        self.assertFalse(res.exceeds_limit)

        empty_res = audio_utils.clean_voice_text("（轻笑） *叹气*")
        self.assertTrue(empty_res.is_empty)

        long_res = audio_utils.clean_voice_text("哈" * 25, max_text_length=20)
        self.assertTrue(long_res.exceeds_limit)
        self.assertEqual(long_res.cleaned_length, 25)

    def test_detect_audio_format_magic_bytes(self):
        ogg_opus = self.temp_dir / "a.bin"
        ogg_opus.write_bytes(b"OggS\x00\x02" + b"\x00" * 22 + b"OpusHead\x01")
        p1 = audio_utils.detect_audio_format(ogg_opus)
        self.assertEqual(p1.fmt, "ogg")
        self.assertTrue(p1.is_ogg_opus)

        ogg_vorbis = self.temp_dir / "b.ogg"
        ogg_vorbis.write_bytes(b"OggS\x00\x02\x01vorbis")
        p2 = audio_utils.detect_audio_format(ogg_vorbis)
        self.assertEqual(p2.fmt, "ogg")
        self.assertFalse(p2.is_ogg_opus)

        wav = self.temp_dir / "c.wav"
        wav.write_bytes(b"RIFF\x24\x00\x00\x00WAVEfmt ")
        self.assertEqual(audio_utils.detect_audio_format(wav).fmt, "wav")

        mp3 = self.temp_dir / "d.mp3"
        mp3.write_bytes(b"ID3\x03\x00")
        self.assertEqual(audio_utils.detect_audio_format(mp3).fmt, "mp3")

        flac = self.temp_dir / "e.flac"
        flac.write_bytes(b"fLaC\x00\x00")
        self.assertEqual(audio_utils.detect_audio_format(flac).fmt, "flac")

        m4a = self.temp_dir / "f.m4a"
        m4a.write_bytes(b"\x00\x00\x00\x18ftypM4A ")
        self.assertEqual(audio_utils.detect_audio_format(m4a).fmt, "m4a")

    def test_audio_manager_temp_cleanup_and_transcode_mocks(self):
        mgr = audio_utils.AudioManager(temp_dir=self.temp_dir, max_concurrent_transcodes=2)
        health = mgr.check_temp_dir()
        self.assertTrue(health["writable"])

        old_file = self.temp_dir / "old.ogg"
        fresh_file = self.temp_dir / "fresh.ogg"
        old_file.write_bytes(b"old")
        fresh_file.write_bytes(b"fresh")
        old_ts = os.path.getmtime(old_file) - 700
        os.utime(old_file, (old_ts, old_ts))

        removed = mgr.cleanup_expired_files(max_age_sec=600)
        self.assertEqual(removed, 1)
        self.assertFalse(old_file.exists())
        self.assertTrue(fresh_file.exists())

        non_temp = Path(__file__).resolve().parent / f"_keep_probe_{uuid.uuid4().hex}.txt"
        non_temp.write_text("keep", encoding="utf-8")
        try:
            self.assertFalse(mgr.safe_remove_file(non_temp, allow_external_temp=True))
            self.assertTrue(non_temp.exists())
        finally:
            non_temp.unlink(missing_ok=True)

        src_wav = self.temp_dir / "src.wav"
        src_wav.write_bytes(b"RIFF\x24\x00\x00\x00WAVEfmt ")

        mgr._get_semaphore = lambda: _DummySemaphore()
        orig_resolve = audio_utils.AudioManager.resolve_ffmpeg
        orig_create_sub = asyncio.create_subprocess_exec
        orig_wait_for = asyncio.wait_for

        class FakeProc:
            def __init__(self, rc=0):
                self.returncode = rc
                self.killed = False
                self.waited = False

            async def communicate(self):
                return (b"ffmpeg version 6.1", b"")

            def kill(self):
                self.killed = True

            async def wait(self):
                self.waited = True

        fake_proc_timeout = FakeProc()

        async def fake_sub(*args, **kwargs):
            return fake_proc_timeout

        async def fake_wait_for_timeout(awaitable, timeout=None):
            if hasattr(awaitable, "close"):
                awaitable.close()
            raise asyncio.TimeoutError()

        try:
            audio_utils.AudioManager.resolve_ffmpeg = staticmethod(lambda _p="ffmpeg": "/usr/bin/ffmpeg")
            asyncio.create_subprocess_exec = fake_sub
            asyncio.wait_for = fake_wait_for_timeout

            with self.assertRaises(audio_utils.TranscodeTimeoutError):
                drive_coro(mgr.transcode_to_ogg_opus(src_wav, timeout_sec=5))
            self.assertTrue(fake_proc_timeout.killed)
            self.assertTrue(fake_proc_timeout.waited)

            fake_proc_ok = FakeProc(rc=0)
            captured_cmds = []

            async def fake_sub_ok(*args, **kwargs):
                captured_cmds.append(list(args))
                out_arg = Path(args[-1])
                out_arg.write_bytes(b"OggS\x00\x02" + b"\x00" * 22 + b"OpusHead")
                return fake_proc_ok

            async def fake_wait_for_ok(awaitable, timeout=None):
                return await awaitable

            asyncio.create_subprocess_exec = fake_sub_ok
            asyncio.wait_for = fake_wait_for_ok
            out_path = drive_coro(mgr.transcode_to_ogg_opus(src_wav, timeout_sec=5))
            self.assertTrue(out_path.exists())
            self.assertTrue(audio_utils.detect_audio_format(out_path).is_ogg_opus)
            self.assertNotIn("-af", captured_cmds[-1])

            out_padded = drive_coro(
                mgr.transcode_to_ogg_opus(src_wav, timeout_sec=5, leading_silence_ms=300)
            )
            self.assertTrue(out_padded.exists())
            self.assertIn("-af", captured_cmds[-1])
            af_idx = captured_cmds[-1].index("-af")
            self.assertEqual(
                captured_cmds[-1][af_idx + 1],
                "aformat=sample_rates=48000:channel_layouts=mono,"
                "afade=t=in:st=0:d=0.015,adelay=300,apad=pad_len=5760",
            )
            ba_idx = captured_cmds[-1].index("-b:a")
            self.assertEqual(captured_cmds[-1][ba_idx + 1], "64k")
            app_idx = captured_cmds[-1].index("-application")
            self.assertEqual(captured_cmds[-1][app_idx + 1], "audio")
        finally:
            audio_utils.AudioManager.resolve_ffmpeg = staticmethod(orig_resolve)
            asyncio.create_subprocess_exec = orig_create_sub
            asyncio.wait_for = orig_wait_for

    def test_history_store_ring_buffer_and_sessions(self):
        store = HistoryStore(self.data_dir, max_records=30, max_sessions=20)
        for idx in range(35):
            store.add_record(
                source="llm_tool",
                umo=f"telegram:FriendMessage:{idx}",
                text=f"台词 {idx}",
                provider_id="fish_s1",
                status="failed" if idx % 2 == 0 else "success",
                error_code="err" if idx % 2 == 0 else "",
            )

        reloaded = HistoryStore(self.data_dir, max_records=30, max_sessions=20)
        all_recs = reloaded.list_records("all")
        self.assertEqual(len(all_recs), 30)
        self.assertEqual(all_recs[0]["text_preview"], "台词 34")
        failed_recs = reloaded.list_records("failed")
        self.assertEqual(len(failed_recs), 15)

        reloaded.record_session("telegram:FriendMessage:1", "telegram", "Alice")
        reloaded.record_session("telegram:FriendMessage:2", "telegram", "Bob")
        reloaded.record_session("telegram:FriendMessage:1", "telegram", "Alice Updated")
        sessions = reloaded.list_sessions()
        self.assertEqual(len(sessions), 2)
        self.assertEqual(sessions[0]["label"], "Alice Updated")

        self.assertEqual(reloaded.clear()["cleared"], 30)
        self.assertEqual(reloaded.list_records("all"), [])

    def test_plugin_lifecycle_tts_lookup_pipeline_and_web_apis(self):
        fish = FakeTTSProvider(
            "fish_s1",
            audio_bytes=b"OggS\x00\x02" + b"\x00" * 22 + b"OpusHead",
            suffix=".ogg",
            temp_dir=self.temp_dir,
        )
        default_tts = FakeTTSProvider(
            "default_tts",
            audio_bytes=b"OggS\x00\x02" + b"\x00" * 22 + b"OpusHead",
            suffix=".ogg",
            temp_dir=self.temp_dir,
        )
        ctx = STUBS["Context"](providers=[fish], default_provider=default_tts)
        cfg = STUBS["AstrBotConfig"](
            {
                "enabled": True,
                "tts_provider_id": "fish_s1",
                "trigger_mode": "ai_autonomous",
                "max_text_length": 180,
                "clean_markdown": True,
                "strip_stage_directions": True,
                "leading_silence_ms": 0,
            }
        )

        plugin = plugin_main.ActiveVoicePlugin(ctx, cfg)
        plugin.audio_manager = audio_utils.AudioManager(
            temp_dir=self.temp_dir, max_concurrent_transcodes=2
        )

        self.assertEqual(len(ctx.llm_tools), 1)
        self.assertEqual(ctx.llm_tools[0].name, "send_voice_message")
        expected_routes = {
            f"/{plugin_main.PLUGIN_NAME}/status",
            f"/{plugin_main.PLUGIN_NAME}/config",
            f"/{plugin_main.PLUGIN_NAME}/preview-clean",
            f"/{plugin_main.PLUGIN_NAME}/test-synthesize",
            f"/{plugin_main.PLUGIN_NAME}/test-send",
            f"/{plugin_main.PLUGIN_NAME}/history",
            f"/{plugin_main.PLUGIN_NAME}/history/audio",
            f"/{plugin_main.PLUGIN_NAME}/history/star",
            f"/{plugin_main.PLUGIN_NAME}/history/delete",
            f"/{plugin_main.PLUGIN_NAME}/history/clear",
        }
        self.assertEqual(set(ctx.web_apis.keys()), expected_routes)

        event = STUBS["AstrMessageEvent"](umo="telegram:FriendMessage:888", sender_name="Bob")
        drive_coro(plugin._observe_active_session(event))
        self.assertEqual(plugin.history_store.list_sessions()[0]["umo"], "telegram:FriendMessage:888")

        orig_wait_for = asyncio.wait_for

        async def sync_wait_for(awaitable, timeout=None):
            return await awaitable

        asyncio.wait_for = sync_wait_for
        try:
            wrapper = STUBS["ContextWrapper"](STUBS["AstrAgentContext"](event=event))
            receipt = drive_coro(
                ctx.llm_tools[0].call(wrapper, text="（轻笑）晚安啦，早点休息。")
            )
            self.assertIn("语音气泡已发送成功", receipt)
            self.assertEqual(fish.calls, ["晚安啦，早点休息。"])
            self.assertEqual(len(event.sent_chains), 1)
            self.assertIsInstance(event.sent_chains[0].chain[0], STUBS["Record"])
            self.assertFalse(ctx.sync_tts_called)
            leftovers = [f for f in self.temp_dir.iterdir() if f.is_file()]
            self.assertEqual(leftovers, [])

            plugin.update_config({"tts_provider_id": "", "trigger_mode": "explicit_only"})
            self.assertIn("explicit_only", plugin._voice_tool.description)
            self.assertEqual(cfg["advanced"]["enable_transcode_ogg"], True)
            self.assertGreaterEqual(cfg.save_calls, 1)

            receipt2 = drive_coro(ctx.llm_tools[0].call(wrapper, text="测试回退"))
            self.assertIn("语音气泡已发送成功", receipt2)
            self.assertEqual(default_tts.calls, ["测试回退"])
            self.assertEqual(ctx.async_tts_umos[-1], "telegram:FriendMessage:888")

            plugin.update_config({"enabled": False})
            receipt_disabled = drive_coro(ctx.llm_tools[0].call(wrapper, text="你好"))
            self.assertIn("暂停", receipt_disabled)
            self.assertEqual(plugin.history_store.list_records()[0]["status"], "blocked")

            plugin.update_config({"enabled": True})
            forbidden_event = STUBS["AstrMessageEvent"](
                umo="telegram:FriendMessage:999",
                send_error=RuntimeError("telegram.error.BadRequest: Voice_messages_forbidden"),
            )
            forbidden_wrapper = STUBS["ContextWrapper"](
                STUBS["AstrAgentContext"](event=forbidden_event)
            )
            receipt_forbidden = drive_coro(
                ctx.llm_tools[0].call(forbidden_wrapper, text="试试语音")
            )
            self.assertIn("Voice_messages_forbidden", receipt_forbidden)
            self.assertEqual(
                plugin.history_store.list_records()[0]["error_code"],
                "Voice_messages_forbidden",
            )

            req = STUBS["request"]
            plugin.audio_manager.check_ffmpeg = lambda *_args, **_kwargs: _async_val(
                {
                    "available": False,
                    "configured_path": "ffmpeg",
                    "resolved_path": "",
                    "version": "",
                    "error": "not installed",
                }
            )
            status_resp = drive_coro(plugin.api_status())
            self.assertEqual(status_resp["status"], 200)
            self.assertTrue(status_resp["body"]["ok"])
            self.assertEqual(len(status_resp["body"]["providers"]), 1)

            req.set_json({"text": "*叹气* 你好 https://example.com"})
            preview_resp = drive_coro(plugin.api_preview_clean())
            self.assertEqual(preview_resp["body"]["cleaned_text"], "你好")

            self.assertEqual(plugin_main.DEFAULT_CONFIG["leading_silence_ms"], 300)
            self.assertEqual(plugin.get_effective_config()["leading_silence_ms"], 0)
            req.set_json(
                {
                    "tts_provider_id": "fish_s1",
                    "trigger_mode": "ai_autonomous",
                    "leading_silence_ms": 450,
                }
            )
            cfg_resp = drive_coro(plugin.api_config())
            self.assertTrue(cfg_resp["body"]["ok"])
            self.assertEqual(cfg_resp["body"]["config"]["tts_provider_id"], "fish_s1")
            self.assertEqual(cfg_resp["body"]["config"]["leading_silence_ms"], 450)
            plugin.update_config({"leading_silence_ms": 0})

            req.set_json({"text": "试听一下"})
            synth_resp = drive_coro(plugin.api_test_synthesize())
            self.assertEqual(synth_resp["status"], 200)
            decoded = base64.b64decode(synth_resp["body"]["audio_base64"])
            self.assertTrue(decoded.startswith(b"OggS"))

            req.set_json({"text": "面板测发", "umo": "telegram:FriendMessage:888"})
            send_resp = drive_coro(plugin.api_test_send())
            self.assertEqual(send_resp["status"], 200)
            self.assertTrue(send_resp["body"]["ok"])
            self.assertEqual(ctx.sent_messages[-1][0], "telegram:FriendMessage:888")

            req.set_query({"status": "failed"})
            hist_failed = drive_coro(plugin.api_history())
            self.assertTrue(
                all(r["status"] in ("failed", "blocked") for r in hist_failed["body"]["records"])
            )

            clear_resp = drive_coro(plugin.api_history_clear())
            self.assertTrue(clear_resp["body"]["ok"])
            self.assertEqual(plugin.history_store.list_records("all"), [])

            drive_coro(plugin.terminate())
            self.assertNotIn(plugin_main.PLUGIN_NAME, plugin_main._PLUGIN_REGISTRY)
            self.assertIn("send_voice_message", ctx.removed_tools)
        finally:
            asyncio.wait_for = orig_wait_for

    def test_direct_telegram_send_voice_and_degraded_flag(self):
        import struct

        granule = 48000 * 2
        ogg_bytes = (
            b"OggS\x00\x02"
            + struct.pack("<q", granule)
            + b"\x00" * 14
            + b"OpusHead\x01"
        )
        fish = FakeTTSProvider(
            "fish_s1",
            audio_bytes=ogg_bytes,
            suffix=".ogg",
            temp_dir=self.temp_dir,
        )

        class FakeTGClient:
            def __init__(self):
                self.voice_calls = []

            async def send_voice(self, **kwargs):
                voice_fh = kwargs["voice"]
                voice_data = voice_fh.read()
                self.voice_calls.append(
                    {
                        "chat_id": kwargs.get("chat_id"),
                        "voice_name": getattr(voice_fh, "name", ""),
                        "duration": kwargs.get("duration"),
                        "message_thread_id": kwargs.get("message_thread_id"),
                        "size": len(voice_data),
                    }
                )

        tg_client = FakeTGClient()

        class FakeTGPlatform:
            def __init__(self):
                self.client = tg_client

            def meta(self):
                return types.SimpleNamespace(id="telegram", name="telegram")

        ctx = STUBS["Context"](providers=[fish], default_provider=fish)
        ctx.platform_manager = types.SimpleNamespace(get_insts=lambda: [FakeTGPlatform()])
        cfg = STUBS["AstrBotConfig"](
            {"enabled": True, "tts_provider_id": "fish_s1", "leading_silence_ms": 0}
        )
        plugin = plugin_main.ActiveVoicePlugin(ctx, cfg)
        plugin.audio_manager = audio_utils.AudioManager(temp_dir=self.temp_dir)

        orig_wait_for = asyncio.wait_for

        async def sync_wait_for(awaitable, timeout=None):
            return await awaitable

        asyncio.wait_for = sync_wait_for
        try:
            req = STUBS["request"]
            req.set_json({"text": "直接走 send_voice", "umo": "telegram:GroupMessage:-100123#42"})
            resp = drive_coro(plugin.api_test_send())
            self.assertEqual(resp["status"], 200)
            self.assertTrue(resp["body"]["ok"])
            self.assertFalse(resp["body"]["degraded"])
            self.assertEqual(len(tg_client.voice_calls), 1)
            self.assertEqual(tg_client.voice_calls[0]["chat_id"], -100123)
            self.assertEqual(tg_client.voice_calls[0]["message_thread_id"], 42)
            self.assertTrue(tg_client.voice_calls[0]["voice_name"].endswith(".ogg"))
            self.assertEqual(tg_client.voice_calls[0]["duration"], 2)
            self.assertEqual(ctx.sent_messages, [])

            # Leading silence re-encoding triggers on OGG input when leading_silence_ms > 0
            # and falls back seamlessly to raw OGG (degraded=False) if ffmpeg/PyAV is unavailable.
            recorded_silence_ms = []
            orig_tc = plugin.audio_manager.transcode_to_ogg_opus

            async def fake_tc_pad(input_path, ffmpeg_path="ffmpeg", timeout_sec=20, leading_silence_ms=0):
                recorded_silence_ms.append(leading_silence_ms)
                out_ogg = self.temp_dir / f"padded_{uuid.uuid4().hex}.ogg"
                out_ogg.write_bytes(ogg_bytes)
                return out_ogg

            plugin.update_config({"leading_silence_ms": 300})
            plugin.audio_manager.transcode_to_ogg_opus = fake_tc_pad
            try:
                req.set_json({"text": "片头留白重编码", "umo": "telegram:FriendMessage:888"})
                resp_pad = drive_coro(plugin.api_test_send())
                self.assertEqual(resp_pad["status"], 200)
                self.assertFalse(resp_pad["body"]["degraded"])
                self.assertEqual(recorded_silence_ms, [300])

                req.set_json({"text": "试听防爆音留白"})
                synth_pad = drive_coro(plugin.api_test_synthesize())
                self.assertEqual(synth_pad["status"], 200)
                self.assertEqual(synth_pad["body"]["audio_format"], "ogg")
                self.assertEqual(recorded_silence_ms, [300, 300])

                async def fake_tc_missing(*_args, **_kwargs):
                    raise audio_utils.FfmpegMissingError("ffmpeg missing")

                plugin.audio_manager.transcode_to_ogg_opus = fake_tc_missing
                req.set_json({"text": "试听无转码器回退原音频"})
                synth_fallback = drive_coro(plugin.api_test_synthesize())
                self.assertEqual(synth_fallback["status"], 200)
                self.assertTrue(synth_fallback["body"]["ok"])

                req.set_json({"text": "缺少转码器回退原OGG", "umo": "telegram:FriendMessage:888"})
                resp_raw_ogg = drive_coro(plugin.api_test_send())
                self.assertEqual(resp_raw_ogg["status"], 200)
                self.assertFalse(resp_raw_ogg["body"]["degraded"])
                self.assertEqual(len(tg_client.voice_calls), 3)
            finally:
                plugin.audio_manager.transcode_to_ogg_opus = orig_tc
                plugin.update_config({"leading_silence_ms": 0})

            # Now simulate raw WAV fallback without ffmpeg/PyAV -> degraded=True
            wav_provider = FakeTTSProvider(
                "fish_wav",
                audio_bytes=b"RIFF\x24\x00\x00\x00WAVEfmt ",
                suffix=".wav",
                temp_dir=self.temp_dir,
            )
            ctx.providers = [wav_provider]
            plugin.update_config({"tts_provider_id": "fish_wav", "fallback_send_raw_on_no_ffmpeg": True})

            orig_resolve = audio_utils.AudioManager.resolve_ffmpeg
            orig_pyav = audio_utils._has_pyav
            try:
                audio_utils.AudioManager.resolve_ffmpeg = staticmethod(lambda _p="ffmpeg": None)
                audio_utils._has_pyav = lambda: False

                req.set_json({"text": "降级测试", "umo": "telegram:FriendMessage:777"})
                resp_deg = drive_coro(plugin.api_test_send())
                self.assertEqual(resp_deg["status"], 200)
                self.assertTrue(resp_deg["body"]["ok"])
                self.assertTrue(resp_deg["body"]["degraded"])
                self.assertIn("WAV", resp_deg["body"]["degraded_reason"])
                self.assertEqual(len(ctx.sent_messages), 1)
            finally:
                audio_utils.AudioManager.resolve_ffmpeg = staticmethod(orig_resolve)
                audio_utils._has_pyav = orig_pyav
                drive_coro(plugin.terminate())
        finally:
            asyncio.wait_for = orig_wait_for

    def test_history_audio_archive_eviction_and_api(self):
        import struct

        granule = 48000 * 2
        ogg_bytes = (
            b"OggS\x00\x02"
            + struct.pack("<q", granule)
            + b"\x00" * 14
            + b"OpusHead\x01"
        )
        fish = FakeTTSProvider(
            "fish_s1",
            audio_bytes=ogg_bytes,
            suffix=".ogg",
            temp_dir=self.temp_dir,
        )
        ctx = STUBS["Context"](providers=[fish], default_provider=fish)
        cfg = STUBS["AstrBotConfig"](
            {"enabled": True, "tts_provider_id": "fish_s1", "leading_silence_ms": 0}
        )
        plugin = plugin_main.ActiveVoicePlugin(ctx, cfg)
        plugin.audio_manager = audio_utils.AudioManager(temp_dir=self.temp_dir)

        orig_wait_for = asyncio.wait_for

        async def sync_wait_for(awaitable, timeout=None):
            return await awaitable

        asyncio.wait_for = sync_wait_for
        try:
            req = STUBS["request"]
            event = STUBS["AstrMessageEvent"](umo="telegram:FriendMessage:555", sender_name="Alice")
            wrapper = STUBS["ContextWrapper"](STUBS["AstrAgentContext"](event=event))
            long_text = "这是一段用于测试账本存档和展开全文的长台词内容，" * 4
            receipt = drive_coro(ctx.llm_tools[0].call(wrapper, text=long_text))
            self.assertIn("语音气泡已发送成功", receipt)

            # Temp dir cleaned, while archived audio persists in data_dir/history_audio
            self.assertEqual([f for f in self.temp_dir.iterdir() if f.is_file()], [])
            records = plugin.history_store.list_records("all")
            self.assertEqual(len(records), 1)
            rec = records[0]
            self.assertTrue(rec["has_audio"])
            self.assertEqual(rec["audio_duration_sec"], 2)
            self.assertEqual(rec["full_text"], long_text)
            self.assertNotIn("audio_filename", rec)

            # api_history includes archive_stats
            req.set_query({"status": "all"})
            hist_resp = drive_coro(plugin.api_history())
            self.assertEqual(hist_resp["body"]["archive_stats"]["file_count"], 1)

            # api_history_audio returns base64 audio for valid id
            req.set_query({"id": rec["id"]})
            audio_resp = drive_coro(plugin.api_history_audio())
            self.assertEqual(audio_resp["status"], 200)
            self.assertTrue(audio_resp["body"]["ok"])
            self.assertEqual(base64.b64decode(audio_resp["body"]["audio_base64"]), ogg_bytes)

            # Path traversal / invalid id is rejected with 404
            req.set_query({"id": "../voice_history.json"})
            bad_resp = drive_coro(plugin.api_history_audio())
            self.assertEqual(bad_resp["status"], 404)

            # Saving 35 more records evicts oldest audio files so <= 30 remain on disk
            sample_src = self.temp_dir / "sample.ogg"
            sample_src.write_bytes(ogg_bytes)
            for idx in range(35):
                plugin.history_store.add_record(
                    source="llm_tool",
                    umo="telegram:FriendMessage:555",
                    text=f"滚动淘汰 {idx}",
                    provider_id="fish_s1",
                    status="success",
                    audio_format="ogg",
                    audio_source_path=sample_src,
                    audio_mime_type="audio/ogg",
                    audio_duration_sec=2,
                )
            archived_files = list((self.data_dir / "history_audio").iterdir())
            self.assertEqual(len(archived_files), 30)

            # Turning off save_history_audio skips saving audio files
            plugin.update_config({"save_history_audio": False})
            drive_coro(ctx.llm_tools[0].call(wrapper, text="不存音频"))
            latest = plugin.history_store.list_records("all")[0]
            self.assertFalse(latest["has_audio"])

            # Clear removes all archived audio files
            drive_coro(plugin.api_history_clear())
            self.assertEqual(list((self.data_dir / "history_audio").iterdir()), [])
        finally:
            asyncio.wait_for = orig_wait_for
            drive_coro(plugin.terminate())

    def test_emotion_tags_whitelist_protection_and_fish_only(self):
        # 1. Open-domain Chinese & English [...] protection, URL links & numeric footnotes exclusion,
        #    and paired <tag>...</tag> protection without inflating spoken_text character count
        raw = (
            "[Happy](轻笑) [轻柔安抚] [Soft  Tone] [voice breaking] 今天辛苦了，"
            "<whisper>早点休息</whisper> <slow>慢慢睡</slow>，[1] 看看 [文档](https://example.com) *叹气* 【害羞】。"
        )
        res = audio_utils.clean_voice_text(
            raw,
            clean_markdown=True,
            strip_stage_directions=True,
            max_text_length=30,
            allow_emotion_tags=True,
        )
        self.assertEqual(
            res.cleaned_text,
            "[happy] [轻柔安抚] [soft tone] 今天辛苦了，<whisper>早点休息</whisper> <slow>慢慢睡</slow>， 看看 文档 。",
        )
        # Note: verify voice breaking dropped as 4th consecutive bracket tag at same spot
        self.assertNotIn("[voice breaking]", res.cleaned_text)
        self.assertEqual(
            res.spoken_text,
            "今天辛苦了，早点休息 慢慢睡， 看看 文档 。",
        )
        self.assertEqual(
            res.preserved_emotion_tags,
            ["happy", "轻柔安抚", "soft tone", "<whisper>", "<slow>"],
        )
        self.assertTrue(res.stripped_stage_directions)
        self.assertFalse(res.exceeds_limit)
        self.assertFalse(res.is_empty)

        # All 7 paired tags preserved, while unclosed <whisper>, stray HTML, and empty paired tags are stripped
        paired_raw = (
            "<whisper>耳</whisper> <soft>柔</soft> <emphasis>重</emphasis> "
            "<stress>强</stress> <forceful>力</forceful> <slow>慢</slow> <fast>快</fast> "
            "<b>HTML</b> <whisper>未闭合 <whisper>(轻笑)</whisper>"
        )
        paired_res = audio_utils.clean_voice_text(paired_raw, allow_emotion_tags=True)
        for tag in ("whisper", "soft", "emphasis", "stress", "forceful", "slow", "fast"):
            self.assertIn(f"<{tag}>", paired_res.cleaned_text)
            self.assertIn(f"</{tag}>", paired_res.cleaned_text)
        self.assertNotIn("<b>", paired_res.cleaned_text)
        self.assertNotIn("<whisper>未闭合", paired_res.cleaned_text)
        self.assertEqual(paired_res.cleaned_text.count("<whisper>"), 1)
        self.assertEqual(paired_res.spoken_text, "耳 柔 重 强 力 慢 快 HTML 未闭合")

        # allow_emotion_tags=False strips [...] and unwraps paired <tag>...</tag> keeping inner spoken words
        disabled_res = audio_utils.clean_voice_text(
            "[轻柔安抚] <whisper>乖，早点睡</whisper>（轻笑）",
            allow_emotion_tags=False,
        )
        self.assertEqual(disabled_res.cleaned_text, "乖，早点睡")

        # Tag-only input is treated as empty
        tag_only = audio_utils.clean_voice_text(
            "[whispering] [sighing]",
            allow_emotion_tags=True,
        )
        self.assertTrue(tag_only.is_empty)
        self.assertEqual(tag_only.cleaned_text, "")

        # Per-position consecutive cap of 3 (even across stripped stage directions)
        many_tags = "[happy] [sad] [shy] [pause] [breath] [calm] 说话内容"
        capped = audio_utils.clean_voice_text(many_tags, allow_emotion_tags=True)
        self.assertEqual(capped.preserved_emotion_tags, ["happy", "sad", "shy"])
        self.assertEqual(capped.cleaned_text, "[happy] [sad] [shy] 说话内容")

        with_stage_gap = "[happy] [sad] [shy] (轻笑) [pause] 说话"
        capped_gap = audio_utils.clean_voice_text(with_stage_gap, allow_emotion_tags=True)
        self.assertEqual(capped_gap.preserved_emotion_tags, ["happy", "sad", "shy"])
        self.assertEqual(capped_gap.cleaned_text, "[happy] [sad] [shy] 说话")

        # Whole-message count is UNLIMITED by default (15 distributed tags all kept)
        distributed_15 = " ".join(f"[happy] 句{idx}。" for idx in range(1, 16))
        dist_15_res = audio_utils.clean_voice_text(distributed_15, allow_emotion_tags=True)
        self.assertEqual(len(dist_15_res.preserved_emotion_tags), 15)
        self.assertIn("[happy] 句15。", dist_15_res.cleaned_text)

        # Explicit max_emotion_tags=5 override still limits total count
        dist_explicit_cap = audio_utils.clean_voice_text(
            distributed_15, allow_emotion_tags=True, max_emotion_tags=5
        )
        self.assertEqual(len(dist_explicit_cap.preserved_emotion_tags), 5)
        self.assertNotIn("[happy] 句6。", dist_explicit_cap.cleaned_text)
        self.assertIn("句6。", dist_explicit_cap.cleaned_text)

        # 2. Fish-only protection in plugin pipeline, preview, & zero-cost LLM guidance
        fish = FakeTTSProvider(
            "my_fish_tts",
            model="s3-pro",
            ptype="fishaudio_tts_api",
            audio_bytes=b"OggS\x00\x02" + b"\x00" * 22 + b"OpusHead",
            suffix=".ogg",
            temp_dir=self.temp_dir,
        )
        edge = FakeTTSProvider(
            "edge_tts_1",
            model="zh-CN-XiaoxiaoNeural",
            ptype="edge_tts",
            audio_bytes=b"OggS\x00\x02" + b"\x00" * 22 + b"OpusHead",
            suffix=".ogg",
            temp_dir=self.temp_dir,
        )
        ctx = STUBS["Context"](providers=[fish, edge], default_provider=fish)
        cfg = STUBS["AstrBotConfig"](
            {
                "enabled": True,
                "tts_provider_id": "my_fish_tts",
                "allow_emotion_tags": True,
                "emotion_tags_fish_only": True,
                "leading_silence_ms": 0,
            }
        )
        plugin = plugin_main.ActiveVoicePlugin(ctx, cfg)
        plugin.audio_manager = audio_utils.AudioManager(temp_dir=self.temp_dir)
        self.assertIn("<whisper>", plugin._voice_tool.description)
        self.assertIn("[轻柔安抚]", plugin._voice_tool.description)

        orig_wait_for = asyncio.wait_for

        async def sync_wait_for(awaitable, timeout=None):
            return await awaitable

        asyncio.wait_for = sync_wait_for
        try:
            event = STUBS["AstrMessageEvent"](umo="telegram:FriendMessage:321")
            wrapper = STUBS["ContextWrapper"](STUBS["AstrAgentContext"](event=event))
            req = STUBS["request"]

            # Fish provider keeps open-domain + paired tags, while ledger stores spoken text + tag list
            res_ok = drive_coro(
                ctx.llm_tools[0].call(wrapper, text="[轻柔安抚] <whisper>晚安</whisper>（轻笑）")
            )
            self.assertEqual(fish.calls[-1], "[轻柔安抚] <whisper>晚安</whisper>")
            self.assertNotIn("动作旁白已被自动过滤", res_ok)
            rec_fish = plugin.history_store.list_records("all")[0]
            self.assertEqual(rec_fish["text_preview"], "晚安")
            self.assertEqual(rec_fish["emotion_tags"], ["轻柔安抚", "<whisper>"])

            # LLM sends stripped Chinese stage direction without any valid tag -> receipt appends reminder
            res_remind = drive_coro(ctx.llm_tools[0].call(wrapper, text="（轻声）早点睡"))
            self.assertEqual(fish.calls[-1], "早点睡")
            self.assertIn("动作旁白已被自动过滤", res_remind)

            # Switch to non-Fish provider with Fish-only guard ON -> strips [...] and unwraps <tag>...</tag>
            plugin.update_config({"tts_provider_id": "edge_tts_1"})
            self.assertNotIn("<whisper>", plugin._voice_tool.description)
            req.set_json(
                {
                    "text": "[whispering] <slow>测试其他音色</slow>",
                    "tts_provider_id": "edge_tts_1",
                }
            )
            prev_resp = drive_coro(plugin.api_preview_clean())
            self.assertEqual(prev_resp["body"]["cleaned_text"], "测试其他音色")
            self.assertTrue(prev_resp["body"]["emotion_tags_blocked_reason"])

            drive_coro(
                ctx.llm_tools[0].call(wrapper, text="[whispering] <slow>测试其他音色</slow>")
            )
            self.assertEqual(edge.calls[-1], "测试其他音色")

            # Disable Fish-only guard -> keeps tags for any provider
            plugin.update_config({"emotion_tags_fish_only": False})
            self.assertIn("<whisper>", plugin._voice_tool.description)
            self.assertIn("[轻柔安抚]", plugin._voice_tool.description)
            drive_coro(ctx.llm_tools[0].call(wrapper, text="[whispering] <whisper>放行标签</whisper>"))
            self.assertEqual(edge.calls[-1], "[whispering] <whisper>放行标签</whisper>")
        finally:
            asyncio.wait_for = orig_wait_for
            drive_coro(plugin.terminate())

    def test_v106_heartbeat_scope_cooldown_quota_and_starred(self):
        import struct

        granule = 48000 * 2
        ogg_bytes = (
            b"OggS\x00\x02"
            + struct.pack("<q", granule)
            + b"\x00" * 14
            + b"OpusHead\x01"
        )
        fish = FakeTTSProvider(
            "fish_s1",
            model="s3-pro",
            ptype="fishaudio_tts_api",
            audio_bytes=ogg_bytes,
            suffix=".ogg",
            temp_dir=self.temp_dir,
        )

        class FakeTGClient:
            def __init__(self):
                self.actions = []
                self.voice_calls = []

            async def send_chat_action(self, **kwargs):
                self.actions.append(kwargs)

            async def send_voice(self, **kwargs):
                kwargs["voice"].read()
                self.voice_calls.append(kwargs)

        tg_client = FakeTGClient()

        class FakeTGPlatform:
            def __init__(self):
                self.client = tg_client

            def meta(self):
                return types.SimpleNamespace(id="telegram", name="telegram")

        ctx = STUBS["Context"](providers=[fish], default_provider=fish)
        ctx.platform_manager = types.SimpleNamespace(get_insts=lambda: [FakeTGPlatform()])
        cfg = STUBS["AstrBotConfig"](
            {
                "enabled": True,
                "tts_provider_id": "fish_s1",
                "scope_mode": "all",
                "session_cooldown_sec": 0,
                "daily_max_count": 0,
                "daily_max_chars": 0,
                "leading_silence_ms": 0,
            }
        )
        plugin = plugin_main.ActiveVoicePlugin(ctx, cfg)
        plugin.audio_manager = audio_utils.AudioManager(temp_dir=self.temp_dir)

        orig_wait_for = asyncio.wait_for

        async def sync_wait_for(awaitable, timeout=None):
            return await awaitable

        asyncio.wait_for = sync_wait_for
        try:
            dm_event = STUBS["AstrMessageEvent"](
                umo="telegram:FriendMessage:101", sender_id="101", group_id=""
            )
            group_event = STUBS["AstrMessageEvent"](
                umo="telegram:GroupMessage:-100202", sender_id="101", group_id="-100202"
            )
            group_event.message_obj = types.SimpleNamespace(message_id=9876)

            dm_wrapper = STUBS["ContextWrapper"](STUBS["AstrAgentContext"](event=dm_event))
            group_wrapper = STUBS["ContextWrapper"](STUBS["AstrAgentContext"](event=group_event))
            req = STUBS["request"]

            # 1. Recording heartbeat + group reply_to_message_id
            receipt_grp = drive_coro(ctx.llm_tools[0].call(group_wrapper, text="群里打招呼"))
            self.assertIn("语音气泡已发送成功", receipt_grp)
            self.assertEqual(tg_client.actions[-1]["action"], "record_voice")
            self.assertEqual(tg_client.actions[-1]["chat_id"], -100202)
            self.assertEqual(tg_client.voice_calls[-1].get("reply_to_message_id"), 9876)

            # 2. Scope control: private_only blocks group, allows DM
            plugin.update_config({"scope_mode": "private_only"})
            blocked_grp = drive_coro(ctx.llm_tools[0].call(group_wrapper, text="群里再试"))
            self.assertIn("仅私聊", blocked_grp)
            self.assertEqual(plugin.history_store.list_records("all")[0]["error_code"], "scope_private_only")

            ok_dm = drive_coro(ctx.llm_tools[0].call(dm_wrapper, text="私聊可发"))
            self.assertIn("语音气泡已发送成功", ok_dm)

            # 3. Whitelist control
            plugin.update_config({"scope_mode": "whitelist", "allowed_umos": ["telegram:GroupMessage:-100202"]})
            blocked_dm = drive_coro(ctx.llm_tools[0].call(dm_wrapper, text="不在白名单"))
            self.assertIn("白名单", blocked_dm)
            self.assertEqual(plugin.history_store.list_records("all")[0]["error_code"], "scope_not_whitelisted")

            # 4. Cooldown guard (blocks immediate 2nd LLM call, does not block panel_test_send)
            plugin.update_config({"scope_mode": "all", "session_cooldown_sec": 60})
            plugin._last_voice_ts.clear()
            ok_cool = drive_coro(ctx.llm_tools[0].call(dm_wrapper, text="冷却前第一条"))
            self.assertIn("语音气泡已发送成功", ok_cool)
            blocked_cool = drive_coro(ctx.llm_tools[0].call(dm_wrapper, text="冷却中第二条"))
            self.assertIn("冷却中", blocked_cool)
            self.assertEqual(plugin.history_store.list_records("all")[0]["error_code"], "cooldown_active")

            req.set_json({"text": "面板测发无视冷却", "umo": "telegram:FriendMessage:101"})
            panel_resp = drive_coro(plugin.api_test_send())
            self.assertTrue(panel_resp["body"]["ok"])

            # 5. Daily quota guards
            usage_now = plugin.history_store.get_today_usage()
            self.assertGreaterEqual(usage_now["count"], 4)
            plugin.update_config({"session_cooldown_sec": 0, "daily_max_count": usage_now["count"]})
            blocked_cnt = drive_coro(ctx.llm_tools[0].call(dm_wrapper, text="超次数"))
            self.assertIn("次数已达上限", blocked_cnt)
            self.assertEqual(plugin.history_store.list_records("all")[0]["error_code"], "daily_count_limit")

            plugin.update_config({"daily_max_count": 0, "daily_max_chars": usage_now["chars"] + 2})
            blocked_chr = drive_coro(ctx.llm_tools[0].call(dm_wrapper, text="超过两字就拦截"))
            self.assertIn("字符额度不足", blocked_chr)
            self.assertEqual(plugin.history_store.list_records("all")[0]["error_code"], "daily_chars_limit")

            # 6. Starred preservation across eviction & clear + single delete
            plugin.update_config({"daily_max_chars": 0})
            first_success = next(
                r for r in plugin.history_store.list_records("all") if r["status"] == "success" and r["has_audio"]
            )
            req.set_json({"id": first_success["id"]})
            star_resp = drive_coro(plugin.api_history_star())
            self.assertTrue(star_resp["body"]["record"]["starred"])

            # Push 35 unstarred records -> starred record still survives
            sample_src = self.temp_dir / "keep.ogg"
            sample_src.write_bytes(ogg_bytes)
            for idx in range(35):
                plugin.history_store.add_record(
                    source="llm_tool",
                    umo="telegram:FriendMessage:101",
                    text=f"普通记录 {idx}",
                    provider_id="fish_s1",
                    status="success",
                    audio_format="ogg",
                    audio_source_path=sample_src,
                )

            starred_list = plugin.history_store.list_records("starred")
            self.assertEqual(len(starred_list), 1)
            self.assertEqual(starred_list[0]["id"], first_success["id"])
            self.assertTrue(starred_list[0]["has_audio"])

            # Clear keeping starred -> 30 unstarred removed, 1 starred kept with its audio file
            req.set_json({"keep_starred": True})
            clr_resp = drive_coro(plugin.api_history_clear())
            self.assertEqual(clr_resp["body"]["kept_starred"], 1)
            self.assertEqual(len(list((self.data_dir / "history_audio").iterdir())), 1)

            # Single delete removes starred record & its audio file
            req.set_json({"id": first_success["id"]})
            del_resp = drive_coro(plugin.api_history_delete())
            self.assertTrue(del_resp["body"]["deleted"])
            self.assertEqual(plugin.history_store.list_records("all"), [])
            self.assertEqual(list((self.data_dir / "history_audio").iterdir()), [])
        finally:
            asyncio.wait_for = orig_wait_for
            drive_coro(plugin.terminate())


async def _async_val(val):
    return val


if __name__ == "__main__":
    suite = unittest.defaultTestLoader.loadTestsFromTestCase(ActiveVoiceTests)
    result = unittest.TextTestRunner(verbosity=2).run(suite)
    sys.exit(0 if result.wasSuccessful() else 1)
