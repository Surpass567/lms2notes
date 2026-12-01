# 架构说明

## 模块划分

```
src/lms2notes/
├── config.py        运行参数与路径（~/.lms2notes），ffmpeg 自动发现
├── models.py        纯数据：Lesson / Track / Slide / Sentence / SlideSegment
├── errors.py        错误层级：Auth / Provider / Media / Dependency
├── logging_utils.py 日志 + 进度回调协议
├── auth/
│   ├── cookies.py   Cookie 存取、Netscape 解析、注入 requests.Session
│   └── edge.py      复制浏览器最小配置 → CDP 导出明文 Cookie
├── providers/
│   ├── base.py      Provider 抽象（list_lessons / resolve）
│   └── xjtu.py      LMS + RMS 接口链；解析函数与网络分离，便于测试
├── download.py      断点续传（Range / 416）、进度、重试
├── media.py         ffmpeg：抽音频、切块、抽帧、帧去重
├── asr/             转写引擎（FunASR），分块 + 缓存 + 容错
├── ocr.py           RapidOCR + 噪声过滤（时间戳/水印/桌面画面）
├── align.py         ★ 核心：句子按时间重叠落到幻灯片
├── layout.py        输出组织（flat/lesson/course）+ INDEX.md 生成
├── trackcheck.py    轨道画面校验（抽帧判断是否演示文稿）
├── render.py        Markdown 渲染（对照稿 / 逐句讲稿）
├── pipeline.py      编排：下载 → 音频 → 转写 → 抽帧 → OCR → 对齐 → 输出
├── cli.py           子命令：login/courses/list/download/all/transcribe/align/doctor/gui
└── gui.py           Tkinter 三页签界面（后台线程 + 队列）
```

`auth/secure.py` 负责登录态落盘：Windows 上过 DPAPI 加密并收紧 ACL，其它平台回退明文。

## 关键设计决策

### 1. 解析与网络分离

`parse_activities` / `parse_player_url` / `parse_capture` 都是**纯函数**，输入是 JSON dict，
输出是 dataclass。这样接口一改，只需补一个新解析函数 + 一份新 fixture，测试仍然可写、可跑。

### 2. 为什么需要“借浏览器”

浏览器的 Cookie 库（Edge/Chrome）在运行时被独占锁定，且用 ABE/DPAPI 加密，脚本无法解密。
直接读文件在真实环境里几乎必然失败（权限、加密、锁三重障碍）。

于是换思路：**复制一份最小配置目录**（`Local State` + `Cookies` + `Cookies-wal` + `Preferences`），
用它启动一个带 `--remote-debugging-port` 的浏览器实例，通过 CDP 的 `Network.getAllCookies`
让**浏览器自己**把明文 Cookie 交出来，随后立刻退出并删除副本。

> 踩过的坑：Edge 被强杀后登录态可能还留在 `Cookies-wal` 里。只复制 `Cookies` 会出现
> “第一次能用、第二次掉登录页”的诡异现象。现在三个文件一起复制。

### 3. 对齐算法（align.py）

输入：幻灯片列表（每页有出现时刻 `start`）、句子列表（每句有 `start/end`）。

1. 幻灯片按「出现时刻 → 下一页出现时刻」构成时间窗，最后一页到视频结束；
2. 每句话与所有窗口求**时间重叠**，归入重叠最大的那一页；
3. 完全没有重叠（比如幻灯片出现前说的话）**就近归档**，并在该页标注提示；
4. 正好骑在翻页点上（重叠相等）→ 归**前一页**，保证行为确定、可测。

**句子的时间从哪来**：转写时请求 `sentence_timestamp=True`，FunASR 会给出句级
`start/end`（块内相对毫秒），本工具加上块偏移即得全局时间，误差亚秒级。
只有在该块没有时间戳、覆盖率 < 75% 或时间非单调时，才退回「块内按句数均分」的估算
（这样旧缓存或某些静音块也不会崩）。

**页边界怎么定**：粗扫（默认每 5 秒一帧）得到候选翻页点后，会在每个候选点附近
±`frame_interval` 内按 8 fps 局部重扫，取第一帧与上一页哈希明显不同的时刻，
把边界精度从 ±5 秒提到约 ±0.13 秒（`--no-refine` 可关闭）。

**帧去重前的裁边**：录播画面顶部有录制时间戳、底部常有教室编号水印，鼠标一动也会改哈希。
所以算哈希前先裁掉上下 8% / 左右 3%，否则同一页会被判成多页。

### 4. 缓存与续跑

中间产物统一放在 `~/.lms2notes/work/<slug>/`：

| 文件 | 作用 |
|---|---|
| `audio.wav` | 归一化后的 16k 单声道 |
| `chunks/c_*.wav` | 300 秒分块 |
| `asr.json` | 每块文本（逐块落盘，中断可续） |
| `frames/` | 抽出的帧（默认处理完即删） |
| `keep_frames.json` | 去重后保留的帧下标 |
| `ocr.json` | 每帧的识别文字 |

任何一步失败，重跑会跳过已完成的部分。

### 5. 为什么分块转写

FunASR 一次性吃 60 分钟音频时，内部 VAD 会把长音频切成很多碎片，输出质量显著下降；
实测 300 秒一块、逐块解码，结果连贯得多。另外末段静音块会让 VAD 除零 ——
代码里对每块做了「有 VAD 失败 → 退回无 VAD 解码」的两级兜底。

### 6. GUI 与 CLI 共用一套流水线

`Pipeline` 通过 `on_stage(stage, ratio, info)` 回调汇报进度，CLI 用 `ProgressPrinter`，
GUI 用 `queue.Queue` 投递到主线程。取消靠 `cancel` 回调（GUI 的“停止”按钮置位 Event）。

## 数据流（一次 all 的调用栈）

```
cli.cmd_all
 └─ Pipeline.fetch_lesson      → provider.resolve → download.download
 └─ Pipeline.process_video
     ├─ media.extract_audio
     ├─ media.split_audio
     ├─ asr.transcribe_chunks        (asr.json)
     ├─ media.extract_frames
     ├─ media.dedupe_frames          (keep_frames.json)
     ├─ ocr.recognize_frames         (ocr.json)
     ├─ align.assign_sentences
     └─ render.write_outputs         (*.md)
```

## 测试策略

| 层次 | 覆盖 |
|---|---|
| 纯函数单测 | 断句、时间窗、对齐（含跨页/孤立/空输入）、噪声过滤、命名、渲染、Cookie 解析 |
| Provider 流程测试 | 假 `FakeSession` 走完 list → resolve，校验请求参数与 `Authorization: Bearer` |
| 手测 | `lms2notes doctor` + 真实课程 `list`/`all`（需要登录态） |

CI 只跑前两层（完全离线，无需 ffmpeg / 模型），保证开源协作者能一键验证。
