# Changelog

All notable changes to `astrbot_plugin_active_voice` will be documented in this file.

## [1.0.3] - 2026-12-04

### Fixed
- **修复点击「测发到 TG」报 `Internal server error`**：`astrbot.api.web.json_response` 不支持 `status=` 关键字参数，导致接口返回时触发 `TypeError`。现已改为标准 `json_response(payload)` 与兼容 `status_code=` / `error_response` 的 `_respond_json` 辅助封装，并为所有 Web API 增加异常日志兜底。
- **提升 Telegram `send_voice` 参数兼容性**：不再向 `send_voice` 额外传递顶层 `filename=` 参数（临时 OGG 文件本身已以 `.ogg` 结尾），兼容不同版本的 `python-telegram-bot`。

## [1.0.2] - 2026-12-04

### Fixed
- **修复控制面板 `Plugin bridge endpoint is invalid.` 报错**：将 `bridge.apiGet` 的查询参数从路径拼接（`history?status=...`）改为规范的第二个参数对象传入，并在 `bridge.ts` 层增加防御性查询拆分。
- **修复配置保存后返回仍显示「有未保存修改」**：后端兼容 `MutableMapping` 与多方式 `request.json` 解析并返回持久化的最新配置；前端改用 `draftConfig` 与 `savedConfig` 深比较计算变更状态，并在卡片右上角新增快捷「保存 / 还原」按钮及页签切回自动同步。
- **修复测试发到 Telegram 显示为普通音频文件而非语音气泡**：
  - 增强 `ffmpeg` 路径探测（支持常见系统路径与 `imageio_ffmpeg`），并新增 **PyAV (`av`) 进程内 OGG/Opus 转码兜底**；
  - 新增纯 Python OGG/Opus 时长解析（`probe_ogg_opus_duration_sec`），当生成合法 OGG/Opus 音频时直接通过 Telegram 客户端 `send_voice(..., filename="voice.ogg", duration=...)` 发送原生带波形语音气泡；
  - 当因缺少 `ffmpeg`/PyAV 而被迫降级发送原始 WAV/MP3 时，在面板及账本中显式标出降级提示。

### Changed
- 在 `metadata.yaml` 中添加 `support_platforms: [telegram]`（显示「仅支持 Telegram」平台标识），并将仓库地址更新为 `https://github.com/731342224/astrbot_plugin_active_voice`。

## [1.0.1] - 2026-12-04

### Changed
- 统一插件元数据、后端常量与前端控制面板版本号至 `1.0.1`，并确立后续每次迭代同步递增版本号规范。
- 整理仓库结构为可直接上传 GitHub 的标准插件目录：内置 `.gitignore`、`LICENSE`、`CHANGELOG.md`，并将单元测试 `tests/test_active_voice.py` 纳入插件仓库内维护。
- 保留 `views/console/` 静态产物于版本控制中，确保无需服务端 Node.js 即可直接部署，同时移除冗余构建缓存。

## [1.0.0] - 2026-12-04

### Added
- 初始发布 `send_voice_message` 原子工具，支持 `ai_autonomous` / `explicit_only` 两种触发策略与 AstrBot v4.30.2+ 异步 TTS 提供商双级查找。
- 内置 `audio_utils.py`（口语文本清洗、魔数探测、异步 `ffmpeg` OGG/Opus 转码、并发信号量及过期临时文件清理）与 `history_store.py`（最近 30 条发送账本及活跃会话记录）。
- 内置适配手机端与电脑端的响应式侧边栏控制面板（`views/console/`）。
