# astrbot_plugin_active_voice

AstrBot `v4.30.2+` **仅支持 Telegram** 的主动语音气泡插件，内置手机竖屏 / 电脑宽屏双端响应式侧边栏控制面板（`views/console/`）。

- GitHub 仓库：https://github.com/731342224/astrbot_plugin_active_voice
- 适用框架：AstrBot `>= 4.30.0, < 5`
- 支持平台：`telegram`

## 核心特性

- **单一原子 LLM 工具 `send_voice_message`**：默认采用 `ai_autonomous` 策略，允许大模型在晚安、安抚、撒娇、开心分享或用户要求听声音时自然调用；也可在侧边栏面板一键切换为 `explicit_only`。
- **原生 Telegram 带波形语音气泡**：自动将 Fish Audio 输出的 WAV/MP3 转码为单声道 OGG/Opus（优先使用 `ffmpeg`，无 CLI 时自动回退内置 `PyAV` 或 `imageio_ffmpeg`），解析时长并通过 Telegram `send_voice` 直接推送原生语音气泡，避免显示为普通音频文件。
- **复用 AstrBot TTS 提供商**：无需重复填写 Fish Audio API Key 或 `reference_id`。支持在控制台下拉选定目标提供商 ID，**即使关闭全局 `provider_tts_settings.enable` 也能独立运行**。
- **双端响应式控制面板**：在 AstrBot 侧边栏「扩展功能 → 主动语音控制台」打开，自动同步深浅色主题，支持台词清洗实时预览、网页试听、测发到 Telegram 与最近 30 条发送账本查看。

## 安装与部署（AstrBot v4.30.2+）

### 方式一：上传 ZIP 压缩包安装（推荐）
1. 在 AstrBot WebUI「插件管理 → 安装插件 → 上传插件压缩包」中直接上传 `astrbot_plugin_active_voice-v1.0.11.zip`。
2. 压缩包已内置预构建好的 `views/console/` 静态产物，Linux 服务器无需安装 Node.js。

### 方式二：通过 Git 仓库安装
1. 在 AstrBot WebUI「插件管理 → 从 Git 安装」填入仓库地址：`https://github.com/731342224/astrbot_plugin_active_voice`
2. 本仓库已将 `views/console/` 纳入版本跟踪，同时在 `.gitignore` 中忽略了 `frontend/node_modules/` 与 `__pycache__/`。

## Linux 云服务器运维说明

1. **为什么 Telegram 会把语音发成普通音频文件？**
   - Telegram 仅对 **OGG 容器 + Opus 编码**（`.ogg`）且通过 `send_voice` 发送的音频显示为带波形图的语音气泡；若发送原始 `.wav`/`.mp3`，Telegram 客户端会将其渲染为普通音频文件。
   - **宿主机直跑（Debian / Ubuntu）**：安装 `ffmpeg` 即可彻底解决：
     ```bash
     sudo apt-get update && sudo apt-get install -y ffmpeg
     ```
   - **Docker 部署**：确认容器镜像已内置 `ffmpeg`（或安装 `av` / `imageio-ffmpeg` Python 包）；若面板体检中「转码引擎」为红色警告且勾选了降级直发，测发时会提示原因。
2. **检查人格（Persona）工具白名单**：
   - 在 AstrBot 后台启用本插件后，请进入目标人格（Persona）的工具权限设置，确认未屏蔽 `send_voice_message`。
3. **建议配合关闭全局自动 TTS**：
   - 在 AstrBot 全局设置中保持 `provider_tts_settings.enable = false`，然后在侧边栏「主动语音控制台」的「绑定 TTS 提供商」下拉框中选定你的 Fish Audio 提供商并保存，即可实现平时文字回复不被全局 TTS 劫持、需要时由 AI 主动发语音气泡。

## 本地重新构建面板（仅开发需要）

```bash
cd frontend
npm install --no-audit --no-fund --loglevel=info
npm run build
```

构建输出会自动更新到 `views/console/`（相对路径 `base: './'`，无外部 CDN 依赖）。
