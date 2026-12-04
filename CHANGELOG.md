# 更新日志

本项目遵循 [语义化版本](https://semver.org/lang/zh-CN/) 与
[Keep a Changelog](https://keepachangelog.com/zh-CN/1.1.0/) 格式。

## [Unreleased]

### 计划中
- OCR 版面分析（标题/正文/页脚分离，公式页保留原图）
- 多讲并发处理（`--jobs`）
- 输出 Word/PDF

## [0.1.4] - 2026-12-04

**按真实使用评审逐条修复**（一位同学用「人工智能」两节 50 分钟回放完整跑通后写下的 12 条问题 +
7 条增强建议）。核心结论：不是设计错，而是「假设了唯一的环境」——唯一域名、唯一认证方式、唯一可写目录。
这一版把这三种假设全部放松。

### 修复（P0，会让人直接卡住）

- **`doctor` 忽略 `--home`**：`cmd_doctor` 之前写死 `Settings.load()`，现在走统一的
  `make_settings(args)`，`--home` 对所有子命令都生效。
- **数据目录不可写时不再裸崩**：`ensure_dirs()` 失败改为
  `~/.lms2notes` → `%LOCALAPPDATA%\lms2notes` → `./.lms2notes` **自动回退**；
  显式 `--home`/`LMS2NOTES_HOME` 不可写时抛 `ConfigError`，并给出可复制的修复命令；
  `doctor` 会打印实际使用的目录与被跳过的目录。
- **支持自定义请求头认证**（新版思源学堂 `lms-new` 用 `x-session-id`，不再用 Cookie）：
  - `lms2notes login --mode curl --curl-file req.txt`：直接解析浏览器「Copy as cURL」文本
    （bash / cmd / PowerShell 三种格式，也接受纯 `Header: value` 列表），
    保存到 `headers.json`（DPAPI 加密），顺带提取 `-b` 里的 Cookie；
  - 全局 `--header "Name: Value"`（可重复）与 `--headers-file`；
  - `make_provider()` 现在允许「只有请求头、没有 Cookie」，并给出该用哪种 login 的提示。

### 修复（P1）

- **LMS 基地址可配置 + 自动探测**：新增 `--lms-base` / `--rms-base`；
  `probe_lms=true` 时若首选域名拿不到 activities（连接失败/404/非 JSON），
  自动尝试 `lms-new.xjtu.edu.cn` 并 `WARNING` 提示"建议固定配置"；401 不会乱换域名。
- **退出码**：`main()` 结束后 flush 并返回明确退出码；新增 `--fast-exit`
  绕过 torch/funasr 在 Windows 上的退出清理（偶发把 0 变成 1）。
  退出码表已写进 `docs/configuration.md`（0/1/2/3/4）。

### 修复（P2）

- **第三方进度条噪声**：启动时设置 `TQDM_DISABLE` / `HF_HUB_DISABLE_PROGRESS_BARS` /
  `MODELSCOPE_LOG_LEVEL`，单次日志从 150 KB 级别降回可读；新增 `--quiet`。
- **进度粒度 + ETA**：抽帧改为轮询已写帧数并按「已写/预期」报告；所有阶段按已用时间估算
  `ETA`；`--progress-json` 输出 `{"stage","ratio","info"}` 供脚本解析。
- **ffmpeg 目录注入 PATH**：便携版自带 ffmpeg 却仍被 funasr 提示
  「ffmpeg is not installed（sudo apt install）」的问题一并消掉（`IMAGEIO_FFMPEG_EXE` 也设了）。

### 修复（P3）

- **输出文件名语义化**：新增 `--title`；`transcribe` 用它命名产物并参与布局路径。
- **按日期/关键词选讲**：`--date 2026-11-20`、`--from/--to`、`--match 关键词`，
  不必再数 `[35][36]`。
- **水印过滤可配置**：`watermark_patterns`（内置日期时间、教室编号、校名、开机项等 6 条正则），
  `clean_slide_lines` 支持追加；无效正则自动跳过不至于整节课失败。
- **碎片页合并**：`--min-duration 5` 把停留不足 5 秒的页并进相邻页（第一页则并入下一页）。

### 新增

- **`lms2notes outline`**（高价值）：从已有 `*_PPT对照.md` 提炼
  `*_提纲.md`——按标题去重、连续同标题合并、输出「章节 / 页码 / 起始时间」表格 + 详细要点。
  不需要重跑转写与 OCR。
- **`lms2notes download --list-tracks`**：下载前先列轨道数量/大小/label，避免误下 1 GB。
- **`lms2notes logout`**：清除 cookies 与自定义请求头。
- `docs/configuration.md`：配置字段全表、中间产物数据结构、**性能预期**（50 分钟课各阶段耗时）、退出码表。
- README 增加合规声明（只下载本人有权访问的回放、MIT 不覆盖内容版权）。

### 测试

- 新增 25 个用例（cURL/请求头解析三种格式、DPAPI 保存、目录回退与不可写报错、
  PATH 注入、去抖/合并短页、日期与关键词选讲、提纲解析与渲染、JSON 进度），共 **118** 个离线单测。
- 端到端实测：合成「3 页幻灯片 + 真实讲解音频」视频 → 产出 3 页对照稿；
  **屏显水印（时间戳 + 教室编号）确认被过滤**；`outline` 生成 3 章提纲；
  退出码 0。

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
