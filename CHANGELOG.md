# 更新日志

本项目遵循 [语义化版本](https://semver.org/lang/zh-CN/) 与
[Keep a Changelog](https://keepachangelog.com/zh-CN/1.1.0/) 格式。

## [Unreleased]

### 计划中
- OCR 版面分析（标题/正文/页脚分离，公式页保留原图）
- 多讲并发处理（`jobs` 仍是保留配置项）
- 输出 Word/PDF

## [0.1.3] - 2026-12-01

第二轮用户评审落地：把「输出散落」「同一页被拆多页」「取错轨道」和「Cookie 明文」四件事补上。

### 新增

- **`--layout {flat,lesson,course}`**：`course` 会按「课程 / 第 NN 讲」归档，并自动生成
  **`INDEX.md`**（讲次 / 标题 / 幻灯片数 / 句数 / 相对链接）；`lesson` 每讲一个目录。
  配套 `--course-name` 自定义课程目录名。
- **帧去重「稳定 N 帧」判定**（`--min-stable-frames`，默认 2）：新画面必须连续稳定 N 帧才
  算翻页，鼠标移动、动画、水印闪烁不再被当成新页（老师翻回上一页仍会正常记为新页）。
- **轨道画面校验**：下载前抽一帧判断「电脑轨」是不是真的演示文稿画面（近白像素占比 + 平均亮度），
  不像就自动换另一条轨并告警——不再盲信 `0-`/`2-` 文件名前缀。可用 `--no-verify-tracks` 关闭。
- **登录态加密存储**：`cookies.json` 在 Windows 上用 **DPAPI**（`CryptProtectData`）加密，
  只有同一用户同一机器能解开；并尽力用 `icacls` 把 ACL 收成仅当前用户。
  旧明文文件仍可读取；`doctor` 会显示「DPAPI 加密 / 明文」。

### 改进

- `doctor` 增加：转写设备、输出布局、登录态存储方式。
- `--new-only` 与 `--layout` 联动：按布局定位历史产物，避免重复处理。
- `manifest.json` 与 `INDEX.md` 一起刷新，输出目录一眼可导航。

### 测试

- 新增 21 个用例（分层路径/索引渲染、稳定帧去重、画面判别、DPAPI 往返与明文兼容、
  `--new-only` 与布局联动），共 **95** 个离线单测。

## [0.1.2] - 2026-12-01

**来自真实用户代码评审的一轮修复**（感谢 [@Surpass567 的使用反馈](https://github.com/Surpass567/lms2notes/issues)）：
上一版有三处会让新用户直接卡住，本版全部修掉。

### 修复（阻断级）
- **登录不再结束用户浏览器**：默认改为 `--mode profile`——用独立配置目录
  （`~/.lms2notes/edge-profile`）另开一个窗口，你登录、脚本从 CDP 读 Cookie。
  旧行为（`taskkill` + 复制配置 + DETACHED 启动）在 Edge 136+ 的 app-bound 加密（v20）下
  会导致 Cookie 失效甚至被清空，且会关掉用户所有标签页。旧方案保留为 `--mode copy`。
  GUI 的「登录」按钮同步切到新模式。
- **403 不再被当成登录过期**：`401 → 重新登录`；`403 → “无权限访问该课程，检查课程 ID”`。
  之前填错课程 ID 时会让人反复重登却永远失败。
- **补齐文档里写过但没实现的参数**：`--chunk-seconds`、`--frame-interval`、
  `--dup-threshold`、`--device`（文档曾让你们照着敲会报错，抱歉）。

### 提升还原准确度
- **句级时间戳**：转写改为请求 `sentence_timestamp=True`，句子时间来自 FunASR 真实时间戳
  （亚秒级）；仅当覆盖率 <75% 或时间非单调时退回“块内均分”。旧缓存需 `--force` 重跑。
- **翻页边界细扫**：粗扫后在每个翻页点附近按 8 fps 局部重扫，把页边界精度从
  ±`frame_interval`（默认 5s）提到约 **±0.13s**；可用 `--no-refine` 关闭。
- **去重先裁边**：算感知哈希前裁掉上下边缘（录播时间戳 / 教室水印 / 鼠标位置），
  同一页不再被拆成多页（可用配置 `crop_hash=false` 关闭）。

### 工程与体验
- 新增 `lms2notes courses`：列出「我选的课程」与课程 ID，不用再手抠 URL。
- 新增 `--new-only`：只处理还没有输出 Markdown 的讲次（增量更新）。
- `manifest.json` 改为**按 lesson_id 合并**，不再每次覆盖、丢历史。
- 进度日志在非 TTY 环境按 5% 降频（之前重定向到文件会写出几百 KB 的进度行）。
- `--device` 支持 CUDA / MPS；`doctor` 显示实际解析到的设备与模型目录。
- 新增 `--export-slides`：把每页幻灯片导出成 `<out>/slides/slide_NNN.jpg`。

### 测试
- 新增 15 个回归测试（句级时间戳优先/回退、403 vs 401、CLI 参数映射、
  `--new-only` 判定、manifest 合并、device 解析），共 **74** 个离线单测。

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

[Unreleased]: https://github.com/Surpass567/lms2notes/compare/v0.1.3...HEAD
[0.1.3]: https://github.com/Surpass567/lms2notes/releases/tag/v0.1.3
[0.1.1]: https://github.com/Surpass567/lms2notes/releases/tag/v0.1.1
[0.1.0]: https://github.com/Surpass567/lms2notes/releases/tag/v0.1.0
