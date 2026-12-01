# 更新日志

本项目遵循 [语义化版本](https://semver.org/lang/zh-CN/) 与
[Keep a Changelog](https://keepachangelog.com/zh-CN/1.1.0/) 格式。

## [Unreleased]

### 计划中
- 逐句时间戳（用带时间戳的解码替换“块内均分”）
- 输出 Word/PDF（复用 Markdown → docx）
- 多学校 provider 适配

## [0.1.1] - 2026-12-01

**同学不用装 Python 了。**

### 新增
- **Windows 免安装包**（解压即用、含 GUI，**无需安装 Python**）：
  - `lms2notes-<ver>-win64-lite.zip`：PyInstaller 打包，仅下载功能（约 23 MB）
  - `lms2notes-<ver>-win64-full-portable.zip`：**便携 CPython 3.12 + pip 安装的依赖 + 内置 ffmpeg**（约 1 GB），含语音转写与 PPT 识别
  - 为什么 full 不用 PyInstaller：torch / funasr / modelscope 大量动态导入，静态分析会漏模块，还会把 tensorflow、pandas 等无关大包一起卷进来
- `packaging/build.py`：一条命令产出 lite 免安装目录与 zip
- `packaging/build_portable.py`：便携 Python 版（full）构建；`packaging/zip_dist.py`：单独压包
- `.github/workflows/windows-build.yml`：打 tag 时自动在 Windows runner 上构建两档并附到 Release
- 免安装版把 FunASR 模型放**解压目录 `models\`**（便携，不污染系统；不可写时回退 `%LOCALAPPDATA%`）
- 免安装版自动发现**解压目录的 `ffmpeg\`**，用户无需配 PATH

### 修复
- Windows 控制台中文乱码（打包版启动时切到 UTF-8 代码页）
- `doctor` 现在会显示运行模式（免安装/源码）、数据目录与模型目录

## [0.1.0] - 2026-12-01

首个可用版本：把一学期的课堂回放流水线整理成可安装、可测试、可扩展的工程。

### 新增
- **下载**：LMS/RMS 官方接口链（activities → player-url → embed-token → captures），
  自动挑选电脑画面（PPT）轨，断点续传、失败重试、预签名过期可重解析。
- **登录态**：从 Edge/Chrome 借浏览器导出明文 Cookie（含 `Cookies-wal` 处理），
  也支持 `--cookie-file` 导入 JSON / Netscape cookies.txt。
- **转写**：FunASR（Paraformer-zh + VAD + 标点），300 秒分块、逐块落盘、VAD 除零兜底。
- **幻灯片**：ffmpeg 定间隔抽帧 + 感知哈希去重 + RapidOCR；
  内置噪声过滤（录播时间戳、教室水印、课前桌面画面）。
- **PPT 对照**（核心）：按时间重叠把句子分配到当时在屏的那一页，输出双栏可读的 Markdown。
- **术语纠错**：`fixes.json` 支持字符串/正则替换，长键优先。
- **CLI**：`login / list / download / all / transcribe / align / doctor / gui`，
  8 个子命令，`--only 1,3-5` 选择讲次。
- **GUI**：Tkinter 三页签（在线课程 / 本地视频 / 环境自检），后台线程 + 队列，可停止。
- **工程**：`src/` 布局、类型注解、`ruff` 静态检查、54 个离线单测、
  GitHub Actions（3.9–3.12）、打 tag 自动构建 sdist/wheel 并发 Release。

### 已知限制
- 自动导出登录态仅 Windows；
- 句子时间戳为“块内均分”估计，精度到十秒级；
- 纯图片页 OCR 无文字。

[Unreleased]: https://github.com/Surpass567/lms2notes/compare/v0.1.1...HEAD
[0.1.1]: https://github.com/Surpass567/lms2notes/releases/tag/v0.1.1
[0.1.0]: https://github.com/Surpass567/lms2notes/releases/tag/v0.1.0
