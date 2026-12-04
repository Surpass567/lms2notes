# lms2notes

**把课堂回放变成「逐句讲稿 + PPT 对照」的开源小工具。**
西安交通大学「思源学堂」录播课 → 自动下载 → 语音转写 → 幻灯片文字识别 → **按页对齐**，
输出 Markdown，复习时一眼对上「这页 PPT 当时老师讲了什么」。

<p align="left">
  <a href="https://github.com/Surpass567/lms2notes/actions/workflows/ci.yml"><img alt="ci" src="https://github.com/Surpass567/lms2notes/actions/workflows/ci.yml/badge.svg"></a>
  <img alt="python" src="https://img.shields.io/badge/python-3.9%2B-blue">
  <img alt="license" src="https://img.shields.io/badge/license-MIT-green">
  <img alt="platform" src="https://img.shields.io/badge/platform-Windows%20%7C%20macOS%20%7C%20Linux-lightgrey">
  <a href="https://github.com/Surpass567/lms2notes/releases"><img alt="release" src="https://img.shields.io/github/v/release/Surpass567/lms2notes"></a>
</p>

> 已实测：一门 24 学时的课（18 节回放）全自动处理，产出 18 份对照稿。每节课约 10–15 分钟机时。

---

## 它解决什么

课堂回放的痛点是**「有视频但没法检索」**：想复习某一页 PPT 讲了什么，只能拖进度条。
`lms2notes` 做三件事：

1. **自己下载**：登一次浏览器，脚本通过 LMS/RMS 官方接口拿到预签名地址，直接下载**电脑画面轨**（PPT 轨，不是老师摄像机）；
2. **自己转写**：ffmpeg 抽音频 → FunASR 分块转写（自动纠治静音块、断点续跑）；
3. **自己对齐**：每隔几秒抽一帧、感知哈希去重得到「每页 PPT」，OCR 出文字，再把**每句话按时间落到当时那一页上**。

## 效果预览

```markdown
## 幻灯片 7（00:24:30 – 00:31:05）

**PPT 文字**

- CUSUM 控制图
- 双侧递推：C+_t ＝ max{0, C+_(t-1) ＋ (x_t − μ₀) − k}
- 参考值 k ＝ δσ/2，判定界 h ＝ 4–5σ

**老师讲解**

- `00:24:41` 那我们看 CUSUM，它跟休哈特图不一样……
- `00:25:12` 这里 k 取 δ 的一半，为什么是一半？因为它本质上是一个序贯检验。
- `00:26:03` h 一般取四到五个西格玛，太小会频繁误报，太大就失去灵敏性。
```

完整示例见 [`docs/example.md`](docs/example.md)。

## 安装

需要 **Python 3.9+** 与 **ffmpeg**（加入 PATH，或 `--ffmpeg` 指定）。

### 零安装（Windows 同学首选，不用装 Python）

到 [Releases](https://github.com/Surpass567/lms2notes/releases) 下载、解压、双击启动：

| 包 | 大小 | 能做什么 |
|---|---|---|
| `...-win64-lite.zip` | 约 23 MB | 只下载回放（电脑画面/PPT 轨） |
| `...-win64-full-portable.zip` | 约 0.9–1.1 GB | 下载 + 语音转写 + PPT 识别 + 对照稿（**内置便携 Python 与 ffmpeg**） |

- lite 版：双击 `lms2notes-gui.exe`
- full 版：双击 `start-gui.bat`（依赖与 ffmpeg 都已打包，无需装 Python）
- 语音模型不含在包内：首次转写自动下载约 1–2 GB 到解压目录 `models\`，之后离线可用

详细步骤与排错见 [docs/windows.md](docs/windows.md)。

### pip 安装（有 Python 的话）

```bash
# 只想要「下载」功能（依赖最小）
pip install lms2notes

# 完整功能：下载 + 转写 + PPT 识别
pip install "lms2notes[all]"

# 从源码安装（开发者）
git clone https://github.com/Surpass567/lms2notes.git
cd lms2notes
pip install -e ".[all,dev]"
```

> 首次转写会自动下载 FunASR 模型（约 1–2 GB），之后离线可用。

## 三步开始（CLI）

```bash
# ① 导出登录态（默认用专用浏览器窗口，不会关你正在用的浏览器）
lms2notes login

# ② 看自己选了哪些课、课程 ID 是多少（不用去翻 URL）
lms2notes courses

# ③ 看这门课有哪些回放
lms2notes --course 33644 list

# ④ 一键处理：下载 → 转写 → OCR → 生成对照稿
lms2notes --course 33644 all --only 1,2,3 --out notes
```

产出（默认 `--layout flat`）：

```
notes/20261101_1910_PPT对照.md   ← 每页 PPT + 那段讲解（复习主力）
notes/20261101_1910_逐句讲稿.md  ← 纯逐句讲稿（带时间戳）
notes/manifest.json             ← 本批次元数据（按讲次合并，不覆盖）
```

推荐用 `--layout course`，自动按「课程 / 第 NN 讲」归档并生成索引：

```
notes/
└── 生物信息学/
    ├── INDEX.md                       ← 讲次 / 幻灯片数 / 句数 / 链接
    ├── 第01讲_20260916_1940/…
    └── 第02讲_20260916_2040/…
```

### 常用命令

| 命令 | 用途 |
|---|---|
| `lms2notes login [--mode profile\|copy\|file]` | 导出登录态（默认专用浏览器窗口，不关你的浏览器） |
| `lms2notes courses [--json]` | 列出「我选的课程」与课程 ID |
| `lms2notes --course ID list [--json]` | 列出回放课（序号/标题/时间） |
| `lms2notes --course ID download --only 1-3 --out downloads` | 只下载（`--both` 连教室画面一起下） |
| `lms2notes --course ID all --only 1,3-5` | 全自动：下载 + 转写 + 对照稿 |
| `lms2notes --course ID all --new-only` | 只处理还没有输出的讲次（增量更新） |
| `lms2notes transcribe 视频.mp4 …` | **自己手动下载的视频**也能处理，不需要登录 |
| `lms2notes align` | 只重建 Markdown（复用缓存，不重跑转写/OCR） |
| `lms2notes outline [目录]` | 从已有对照稿提炼**课程提纲**（`*_提纲.md`），不用重跑转写 |
| `lms2notes --course ID download --list-tracks` | 只列轨道（数量/大小/label），先确认再下载 |
| `lms2notes logout` | 清除登录态（cookies + 自定义请求头） |
| `lms2notes doctor` | 环境自检（ffmpeg / 依赖 / 登录态 / 设备 / 目录） |
| `lms2notes gui` | 打开图形界面（等价于 `lms2notes-gui`） |

**处理精度相关参数**（全局，放在子命令前）：

| 参数 | 默认 | 说明 |
|---|---|---|
| `--frame-interval` | `5.0` | 抽帧间隔秒；调小到 `1.5~2` 可提高翻页识别精度 |
| `--dup-threshold` | `6` | 帧去重灵敏度，越大越宽松（同一页不会被拆多页） |
| `--chunk-seconds` | `300` | 音频分块秒数；越短越稳但更慢 |
| `--device` | `auto` | 转写设备：`auto/cpu/cuda/mps`（有 GPU 可快数倍） |
| `--export-slides` | 关 | 额外把每页幻灯片导出成图片到 `<out>/slides/` |
| `--no-refine` | 关（即默认开） | 关闭翻页边界局部细扫，换取速度 |
| `--layout` | `flat` | 输出组织：`flat` 全平铺／`lesson` 每讲一目录／`course` 课程/讲次 两级 + 自动 `INDEX.md` |
| `--course-name` | 课程 ID | `course` 布局下的课程目录名 |
| `--min-stable-frames` | `2` | 去抖：新画面只闪 1 帧就回到原画面时丢弃（2 = 需停留 ≥2 帧） |
| `--crop-hash` | 关 | 去重前裁掉上下水印区域（更敏感；实测页数偏多，默认关闭） |
| `--no-verify-tracks` | 关（即默认校验） | 跳过“抽帧确认这条轨真是 PPT 画面” |
| `--lms-base` / `--rms-base` | 见配置 | 换部署；新版思源学堂用 `--lms-base https://lms-new.xjtu.edu.cn` |
| `--header "Name: Value"` | 无 | 自定义请求头（可重复）；新版学堂用 `x-session-id` |
| `--title` | 视频文件名 | 输出文件名用的标题 |
| `--date` / `--from` / `--to` / `--match` | 无 | 按日期或关键词选讲次，不用自己数 `[35]` |
| `--min-duration` | `0` | 停留短于该秒数的碎片页合并到相邻页 |
| `--quiet` / `--progress-json` | 关 | 只留告警 / 结构化进度（脚本解析用） |
| `--fast-exit` | 关 | 硬退出，规避 Windows 上「成功却返回 1」 |

配置字段、数据结构与性能预期见 [`docs/configuration.md`](docs/configuration.md)。

## 图形界面

```bash
lms2notes gui
```

![GUI 截图](docs/screenshot.png)

三个页签：**① 在线课程**（登录 → 列出 → 勾选讲次 → 开始）、**② 本地视频**（拖入已下载的文件即可处理）、**③ 环境自检**。
处理在后台线程跑，有进度条和实时日志，随时可停。

## 工作原理

```
浏览器登录态 ──(CDP 导出)──┐
                          ▼
LMS  /api/courses/{cid}/activities ─→ 回放课清单
LMS  /api/lessons/{lid}/player-url ─→ RMS 播放器地址（JWT）
RMS  /api/v1/auth/embed-token      ─→ rmsToken
RMS  /api/embed/lesson-activities/captures/{cap} ─→ 两条轨的预签名 mp4
                               │
                    ┌──────────┴───────────┐
                    ▼                      ▼
           ffmpeg 抽音频 16k          ffmpeg 每 5s 抽帧
        speechnorm 归一化            感知哈希去重 → 每页一张
                 │                        │
           FunASR 分块转写             RapidOCR 识别
         （300s/块，VAD 容错）      （滤除时间戳/水印噪声）
                 └────────┬───────────────┘
                          ▼
             按时间重叠把句子分配到幻灯片
                          ▼
              Markdown（PPT 对照 + 逐句讲稿）
```

细节与踩坑见 [`docs/architecture.md`](docs/architecture.md) 与 [`docs/faq.md`](docs/faq.md)。

## 适用范围与扩展

平台相关代码集中在 `providers/xjtu.py`（三个纯解析函数 + 三个网络方法）。
其它学校/平台只要实现 `Provider` 的 `list_lessons()` 与 `resolve(lesson)` 即可接入：

```python
from lms2notes.providers.base import Provider

class MySchoolProvider(Provider):
    name = "myschool"
    def list_lessons(self): ...
    def resolve(self, lesson): ...
```

## 合规与免责

- 本工具**只读取你有权访问的课程回放**，请用于**个人复习**，不要二次传播课程音视频或转写文本；
- 登录态只保存在本机 `~/.lms2notes/`，Windows 上用 **DPAPI 加密**（绑定当前用户与机器），
  **不要提交到任何仓库、也不要发给别人**；
- 转写/OCR 结果由机器生成，**可能出错**，正式引用请以原课为准；
- MIT 许可证只覆盖代码，不覆盖课程内容版权；请自行确认使用范围；
- 与学校、学院、任课教师无关，非官方工具。

## 开发

```bash
pip install -e ".[dev]"
ruff check .          # 静态检查
pytest -q             # 单元测试（118 个，全部纯离线）
```

CI：GitHub Actions 跑 Python 3.9–3.13 × (ruff + pytest)；打 tag 时自动构建 sdist/wheel 并发 Release。

## 致谢

- 语音识别：[FunASR](https://github.com/modelscope/FunASR)（Paraformer-zh）
- 幻灯片 OCR：[RapidOCR](https://github.com/RapidAI/RapidOCR)
- 抽帧与音频：[FFmpeg](https://ffmpeg.org/)

## License

[MIT](LICENSE) © 2026 Surpass567
