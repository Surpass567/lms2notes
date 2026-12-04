# 配置项、数据结构与性能预期

## 1. 配置项（`<home>/config.json`）

所有字段都可以写在 `~/.lms2notes/config.json`（或在便携版里 `<解压目录>\…`），
命令行参数优先级更高。`<home>` 默认 `~/.lms2notes`，可用 `--home` 或 `LMS2NOTES_HOME` 覆盖。

### 接口 / 认证

| 字段 | 默认 | 说明 |
|---|---|---|
| `lms_base` | `https://lms.xjtu.edu.cn` | LMS 基地址；新版思源学堂是 `https://lms-new.xjtu.edu.cn` |
| `rms_base` | `https://rms-v5.xjtu.edu.cn` | RMS 直录播基地址 |
| `user_agent` | 桌面 Edge UA | 个别接口按 UA 限流 |
| `timeout` | `30` | 单请求超时（秒） |
| `probe_lms` | `true` | 多个 LMS 域名间自动探测（第一次请求失败就换下一个并告警） |
| `headers` | `{}` | 自定义请求头；新版学堂用 `x-session-id`，用 `login --mode curl` 自动生成 |
| `header_mode` | `replace` | 预留：`merge` 表示同时带 Cookie |

### 下载与处理

| 字段 | 默认 | 说明 |
|---|---|---|
| `course_id` | `0` | 课程 ID（课程页 URL 里的数字） |
| `chunk_seconds` | `300` | 音频分块秒数；整段过长会让 ASR 退化 |
| `frame_interval` | `5.0` | 抽帧间隔；调小到 `1.5~2` 提高翻页识别精度 |
| `dup_threshold` | `6` | 帧去重灵敏度（越大越宽松） |
| `min_stable_frames` | `2` | 去抖：新画面只闪 1 帧就回原画面时丢弃 |
| `crop_hash` | `false` | 去重前裁掉上下水印（实测会让页数偏多） |
| `min_duration` | `0` | 停留短于该秒数的页合并到相邻页（0=不合并） |
| `refine_boundaries` | `true` | 翻页边界局部细扫（±5s → ±0.13s） |
| `frame_scale` | `1600` | 抽帧宽度 |
| `ocr_min_confidence` | `0.5` | OCR 置信度阈值 |
| `watermark_patterns` | 内置 6 条 | 水印/时间戳正则；命中即从 PPT 文字里剔除 |
| `verify_tracks` | `true` | 下载前抽帧确认「电脑轨」是 PPT 画面 |
| `asr_model` / `asr_vad` / `asr_punc` | `paraformer-zh` / `fsmn-vad` / `ct-punc` | FunASR 模型 |
| `device` | `auto` | `auto/cpu/cuda/mps` |
| `models_dir` | 空 | 空则用 `MODELSCOPE_CACHE` 或便携目录 `models\` |

### 输出

| 字段 | 默认 | 说明 |
|---|---|---|
| `layout` | `flat` | `flat` / `lesson` / `course`（后者生成 `INDEX.md`） |
| `course_name` | 空 | `course` 布局的课程目录名 |
| `export_slides` | `false` | 导出每页幻灯片到 `<out>/slides/` |
| `keep_frames` | `false` | 保留抽帧原图（调试用） |
| `fixes_file` | `<home>/fixes.json` | 术语纠错表 |
| `quiet` | `false` | 等价 `--quiet` |

## 2. 数据结构（中间产物）

处理一讲会在 `<home>/work/<slug>/` 下留这些缓存，重跑时自动复用：

| 文件 | 内容 |
|---|---|
| `audio.wav` | 16 kHz 单声道、`speechnorm` 归一化后的整段音频 |
| `chunks/c_000N.wav` | 按 `chunk_seconds` 切开的音频块 |
| `asr.json` | 每块 `{chunk, offset_ms, text, sentences:[{text,start,end}]}`（毫秒，块内相对） |
| `ocr.json` | 每页 `{idx, lines:[...]}`；`idx` 是**原始帧序号**（= 时间 / `frame_interval`） |
| `keep_frames.json` | 去重后保留的帧序号列表 |
| `frames/f_*.jpg` | 抽出来的帧（默认处理完删除） |

输出目录里：

| 文件 | 内容 |
|---|---|
| `*_PPT对照.md` | 每页 PPT 文字 + 该页停留期间老师说的话（带时间戳） |
| `*_逐句讲稿.md` | 纯逐句讲稿，可全文搜索 |
| `*_提纲.md` | 由 `lms2notes outline` 从对照稿提炼的章节目录 |
| `manifest.json` | 按 `lesson_id` 合并的元数据（讲次/标题/页数/句数/路径） |
| `INDEX.md` | `--layout course` 时的总索引 |

## 3. 性能预期（CPU，参考值）

一次完整处理 = 抽音频 + 切块 + ASR + 抽帧 + 去重 + OCR + 对齐。
以下是一台普通笔记本（无 GPU）的实测数量级，**用来判断"要不要去睡觉"**：

| 阶段 | 50 分钟课程 | 备注 |
|---|---|---|
| 抽音频 + 切块 | 约 10–15 秒 | 与视频大小无关 |
| 语音转写（ASR） | 约 10–14 分钟 | 约 3–5 倍实时；`--device cuda` 可快数倍 |
| 抽帧 | 约 3–5 分钟 | `frame_interval=5` 时约 600 帧 |
| 去重 | 10–30 秒 | 纯 CPU 哈希 |
| OCR | 约 5–25 分钟 | 页数越多越久；一节课 60–160 页属正常 |
| 翻页细扫 | 每页约 0.3 秒 | 可用 `--no-refine` 关闭 |
| **合计** | **约 20–45 分钟** | 第二节同长度课通常更慢（页数更多） |

> 加了 `--min-duration` 合并碎片页后，OCR 页数会明显下降（也就更快）。

## 4. 退出码

脚本里可以据此判断成败：

| 码 | 含义 |
|---|---|
| `0` | 成功 |
| `1` | 一般错误（接口结构变化、参数冲突等） |
| `2` | 命令行用法错误 |
| `3` | 缺依赖（ffmpeg / funasr / rapidocr） |
| `4` | 登录态无效（401） |

> 若遇到「明明成功却返回 1」，那是 torch/funasr 在 Windows 上退出清理时偶发崩溃；
> 加 `--fast-exit` 可强制以正确退出码结束（已在文档与 FAQ 里说明）。
