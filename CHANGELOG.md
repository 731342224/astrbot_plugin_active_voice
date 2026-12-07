# Changelog

All notable changes to `astrbot_plugin_active_voice` will be documented in this file.

## [1.1.0] - 2026-12-07

### Fixed
- **修复「网页试听」误销毁账本音频缓存**：`handleSynthesize` 不再错误 revoke 账本 `historyAudioUrlsRef` 的 Blob URL，避免试听后账本「播放/下载」静默失效。
- **消除活跃会话落盘阻塞事件循环**：`_observe_active_session` 仅记录 Telegram 会话并通过后台线程 + 60 秒去重节流写入 `recent_sessions.json`。
- **修复 Telegram 自定义平台 ID、多 Bot 串号与论坛 Topic 丢失**：新增 `is_telegram_session` 识别自定义适配器 ID，双轮精确匹配避免多 Bot 串发，补全论坛群 `message_thread_id`，并在引用消息已被撤回时自动去掉 `reply_to_message_id` 重试一次。
- **修复并发工具调用绕过冷却与每日配额**：新增按会话 `asyncio.Lock` 串行锁与在途配额原子占位（`self._guard_lock`）；同时修正面板测发不再误触发 AI 对话冷却。
- **修复账本并发归档竞态与星标边界缺陷**：音频存档与孤儿清理统一纳入 `_lock`（跳过 `.tmp_`）；`voice_history.json` 损坏时自动备份并跳过孤儿清理保护音频；50 条星标上限改为返回明确提示（HTTP 400）而非静默删旧收藏；取消超出 30 条窗口的旧星标改为返回 `evicted: true`（HTTP 200）而非 404。
- **修复文本清洗与音频转码边界漏洞**：清洗 `\x00` 与超长输入并加下标越界保护；修复相对路径 Markdown 链接（如 `[点击](/docs)`）被误识别为情绪标签；关闭 `allow_emotion_tags` 时无论旁白开关是否开启均剥离 `[...]` 情绪标签；增加总标签字符预算保护（600 字符）；校验 `OggS` 页头防止时长误解析；校验 `ffmpeg_path` 可执行文件名；`ffmpeg` 启动报 `OSError` 时同步回退 `PyAV`，`CancelledError` 时强杀并回收子进程。
- **修复控制面板交互与稳定性细节**：修复数字输入框输入中途被强制夹紧导致难以手敲数字的问题；`api_test_synthesize` 与前端同步 `leading_silence_ms` / `enable_transcode_ogg`；对 `preview-clean`、`history` 和页签切回增加防乱序与节流；`terminate()` 仅清理当前插件实例注册，避免热重载误删新实例。

### Added
- **动态隐藏工具与注入字数上限（`@filter.on_llm_request`）**：当开关关闭、非 Telegram 平台、群聊受限、不在白名单、处于冷却期或当日配额耗尽时自动从当次请求工具集移除 `send_voice_message`，并实时在工具描述中声明 `max_text_length`。
- **超长台词自动按句拆分发送（`auto_split_long_text`）**：可选开启，超过单次最大字符数时沿句末标点拆分为最多 2 条语音连续发送（不切断 `[...]` 与 `<tag>...</tag>`）。
- **Telegram 发送超时护栏（`advanced.send_timeout_sec`）**：默认 30 秒，防止上传网络挂起。
- **账本「一键重发」与「填入工作台」**：新增 `POST /<plugin>/history/resend` 直接重发已存档音频（零 TTS 消耗），并支持一键回填台词到工作台。
- **iOS/Safari 音频播放兼容提示与双播放器互斥**：捕获浏览器不支持 OGG/Opus 解码异常并给出明确引导提示，防止点播放毫无反应。

### Improved
- **`check_ffmpeg` 60 秒结果缓存**：常规刷新与状态检查复用缓存，仅点「重新体检」时强刷检测子进程；历史音频与试听 Base64 读取下沉至工作线程。

## [1.0.11] - 2026-12-04

### Improved
- **升级 OGG/Opus 转码音质为 `64k` + `audio` 模式**：在 `ffmpeg` 与 `PyAV` 双转码路径中将目标码率由 `32k` 提升至 `64k`，并将编码应用模式由 `voip` 切换为 `audio`，完整保留 Fish Audio S3-Pro 的气声、耳语、轻叹等高频空气感细节（每 10 秒仅约 80 KB，几乎不增加服务器 CPU 与带宽开销）。
- **网页「仅合成试听」同步生效防爆音留白**：控制面板 `api_test_synthesize` 在开启转码与 `leading_silence_ms > 0` 时同样会走片头留白 + `64k` `audio` OGG 处理（缺少转码器时无缝回退原始音频），实现「试听即所得」。

## [1.0.10] - 2026-12-04

### Added
- **片头防爆音静音留白与微淡入**（`advanced.leading_silence_ms`，默认 `300` ms，可在控制台 `0~1000` ms 自由调节）：
  - `ffmpeg` 与 `PyAV` 双转码路径均自动在语音开头前置等长纯静音留白，并对人声起音前 `15ms` 做线性微淡入及 `120ms` 尾音保护，彻底消除 Fish Audio 零延迟起音配合移动端/蓝牙耳机播放时的首字爆音与吞字现象。
  - 若 Fish Audio 原生直出 OGG/Opus 且已开启留白，将自动经过轻量重编码补齐片头留白；当环境中缺少转码器或重编码异常时自动无缝回退直发原始 OGG，不影响送达。

## [1.0.9] - 2026-12-04

### Fixed
- **修复 `_conf_schema.json` 中 `ffmpeg_timeout_sec` 缺失 `"type": "int"` 导致的加载崩溃（`KeyError: 'type'`）**：补全 `advanced.items.ffmpeg_timeout_sec` 的 `"type": "int"` 及 `allowed_umos.items` 类型声明，防止 AstrBot v4.30.2 安装或重载插件时抛出异常。
- **加固 Web API 路由绑定**：`ActiveVoiceWebAPI.register_routes` 统一绑定 `ActiveVoicePlugin` 实例方法（`self.plugin.api_*`），确保重载/卸载周期内处理器所属模块路径一致。
- **新增 `_conf_schema.json` 完整性单元测试**：递归校验全部顶层及嵌套配置字段必须包含合法 `"type"`、非空 `"description"` 及默认值约束，防止同类配置遗漏回归。

## [1.0.8] - 2026-12-04

### Added
- **完整适配 Fish Audio S3-Pro 开放域语法与 7 个局部成对标签**：
  - 句级/转折 `[...]` 标签取消固定 74 词白名单限制，开放支持任意中英文自然语言描述（如 `[轻柔安抚]`、`[voice breaking]`），同时过滤 `[1]` 纯数字脚注与 `[文本](https://...)` 链接，并保留 `(轻笑)`、`*叹气*`、`【害羞】` 舞台旁白剥离兜底。
  - 完整支持 S3-Pro 官方 7 个局部成对标签（`<whisper>`、`<soft>`、`<emphasis>`、`<stress>`、`<forceful>`、`<slow>`、`<fast>`）；在清理 Markdown/HTML 时优先保护已闭合标签，未闭合标签及杂散 HTML 自动剥离，非 Fish 提供商或关闭开关时自动脱壳并保留内部正文。
  - **整条不设总量上限**，仅限制同一位置连续堆砌最多 3 个 `[...]` 标签（`DEFAULT_MAX_CONSECUTIVE_EMOTION_TAGS = 3`）。
- **控制面板工作台成对标签支持与双色高亮**：新增一行 7 个局部成对标签快捷按钮（支持选中文字一键包裹或光标落入标签内部），预览区与账本同步高亮 `[...]` 与 `<tag>...</tag>`。
- **强化 AI 工具提示词与零成本纠偏**：`TOOL_EMOTION_GUIDANCE` 明确分工 `[自然语言描述]` 与 `<tag>...</tag>` 的用法与双语言示范；当大模型仅输出括号/星号旁白而未用合法标签时，工具返回值附带一句零成本即时提醒。

## [1.0.7] - 2026-12-04

### Improved
- **情绪标签限流策略升级为「单处连续上限 + 整条放宽」**：在 `audio_utils.py` 中将原有的整条最多 5 个情绪标签改写为单处连续最多保留 3 个标签（`DEFAULT_MAX_CONSECUTIVE_EMOTION_TAGS = 3`，即使中间曾夹杂被过滤的中文括号动作描写也会合并判定连续），同时将整条长语音的总标签安全上限放宽至 12 个（`DEFAULT_MAX_EMOTION_TAGS = 12`），长语音跨句切换多种语气时不再被误裁。
- **强化 AI 工具情绪提示词规范**：更新 `TOOL_EMOTION_GUIDANCE`，明确禁止大模型在调用语音工具时继续输出 `（轻声）`、`（叹气）`、`*轻笑*` 等中文括号/星号动作旁白，并直接给出对应的英文标签对照（`[soft tone]`、`[sighing]`、`[chuckling]`）与单处最多 1~3 个的摆放约束。

## [1.0.6] - 2026-12-04

### Added
- **Telegram「正在录制语音...」实时状态心跳**（`send_recording_action`，默认开启）：在 TTS 合成、转码与发送期间自动向目标会话推送 `record_voice` 状态，提升长语音等待沉浸感。
- **群聊自动引用触发消息**（`reply_to_in_group`，默认开启）：在群聊发送语音气泡时自动附带 `reply_to_message_id`。
- **防刷冷却与每日配额护栏**：新增单会话冷却时间（`session_cooldown_sec`）、每日最大次数（`daily_max_count`）与每日最大字数（`daily_max_chars`），并在控制台实时展示今日用量。
- **生效范围控制**：支持在「全部会话 / 仅私聊 / 白名单会话」间切换，白名单支持在控制面板一键勾选最近活跃会话。
- **账本星标收藏与单条删除**：新增星标收藏按钮与「已收藏」筛选页签，星标语音不受 30 条队列淘汰影响且在清空普通记录时自动保留；支持单条删除记录及对应语音文件。
- **插件封面**：添加 256x256 标准 `logo.png` 插件图标。

### Refactored
- 将 Telegram 投递/心跳逻辑拆分为 `tg_delivery.py`，将控制面板 10 个 Web API 路由拆分为 `web_api.py`，大幅精简 `main.py`。

## [1.0.5] - 2026-12-04

### Added
- **完整适配 Fish Audio S3-Pro 官方情绪与副语言标签**：
  - 在 `audio_utils.py` 内置全量 74 个官方情绪、语调与副语言白名单（不区分大小写，自动转小写），采用占位符保护防止 `[happy](轻笑)` 被误判为 Markdown 链接，同时仍过滤中文/未知动作旁白。
  - 新增 `allow_emotion_tags`（允许使用情绪提示词，默认开启）与 `emotion_tags_fish_only`（仅 Fish Audio 生效防误读保护，默认开启），切换非 Fish Audio 提供商时自动剥离英文标签。
  - 纯口语字数上限统计自动忽略情绪标签字符，并限制单次最多保留 5 个标签以防连续堆砌杂音；开启时工具描述动态引导大模型自然使用情绪标签。
  - 控制面板「试听与测发工作台」新增一排快捷插入情绪标签芯片与预览标签高亮显示，最近发送账本同步展示当次生效标签。

## [1.0.4] - 2026-12-04

### Added
- **最近发送账本支持保存语音音频、在线回放与下载**：
  - `history_store.py` 自动将最近 30 条合成出的语音文件存档至插件数据目录 `history_audio/`，并在记录滚动淘汰或手动清空账本时同步清理磁盘文件。
  - 新增后端接口 `GET /<plugin>/history/audio` 按记录 ID 安全读取并下发存档音频，同时在高级设置新增 `save_history_audio` 开关（默认开启）。
  - 控制面板账本每条记录新增「播放语音」（内联播放器，带进度条与时长）与「下载」按钮，并支持长台词「展开全文 / 收起全文」及总存档体积统计。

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
