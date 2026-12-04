# 常见问题与踩坑记录

> 这一页记录的坑，绝大多数都是“真实跑过一学期”才发现的。遇到问题先搜这里。

## 登录 / 认证

### 报 401、提示“登录态无效”

Cookie 会过期（本工具导出的会话 Cookie 通常只有一天左右有效期）。重新导出：

```bash
lms2notes login
```

### `login` 会关掉我的浏览器吗？

**默认不会。** 默认模式 `--mode profile` 用**独立配置目录**另开一个浏览器窗口
（`~/.lms2notes/edge-profile`），你在这个窗口里登录，脚本从调试端口读 Cookie，
**完全不碰你正在用的浏览器**。

只有显式 `--mode copy`（旧方案）才会 `taskkill` 结束浏览器。历史原因：早期做法是复制你的
配置目录再启动副本，但 Edge 136+ 的 app-bound 加密（v20）下复制出来的 Cookie 会失效甚至被清空，
所以改成了专用配置方案。

### `login` 之后还是掉到登录页

1. 确认专用窗口里真的登录成功（能看到课程页）；
2. 有些安全软件会拦调试端口 → 换端口 `--port 9333`；
3. 兜底：用浏览器扩展（如 “Get cookies.txt LOCALLY”）导出 `cookies.txt`，然后
   `lms2notes login --mode file --cookie-file cookies.txt`。

### 报“无权限访问（HTTP 403）”

**这不是登录过期。** 403 表示当前账号没有这门课的权限，通常是课程 ID 填错了
（填了别人的课、或不是自己选的课）。用 `lms2notes courses` 看自己有哪些课及其 ID。

> 0.1.2 起 401 与 403 已分开提示：401 才让你重新登录。

### macOS / Linux 能用吗

下载与处理都能用；**只有“从浏览器自动导出登录态”这一步限 Windows**（依赖 Windows 的进程与
调试端口行为）。其它平台请用 `--mode file --cookie-file cookies.txt`。

## 下载

### 403 / “预签名地址已过期”

平台给的预签名 mp4 地址有效期约 **6 天**。缓存里的地址过期后，重新跑 `list` 或 `all`
会自动重新解析。别把 `~/.lms2notes/media.json` 当长期有效。

### 能不能只要 PPT 画面

默认就是。轨道命名里 `0-xxx.mp4` 是教室摄像机（老师画面），`2-xxx.mp4` 是电脑画面（PPT）。
工具按 `file_key` 前缀与 `label`（`INSTRUCTOR` / `ENCODER`）识别，**优先取电脑画面**。
要两条都下：`download --both`。

## 转写

### 音频“几乎没声音”，转写全是乱的

课堂录播的麦克风增益常常很低（实测中位数 **−40 dB**），不做归一化，ASR 会输出大量碎词。
工具默认加了 ffmpeg `speechnorm` 归一化；如果你自己抽音频，记得也加。

### 一次性转写整节课效果很差

FunASR 对超长音频（>10 分钟）内部 VAD 分段会让结果明显变碎。
工具固定按 **300 秒**分块，再按块偏移拼回。想改：`--chunk-seconds`（配置项 `chunk_seconds`）。

### 报 `ZeroDivisionError` / VAD 相关错误

末段静音块会让 VAD 除零。工具对每块做两级兜底：先带 VAD 解码，失败则**无 VAD 重解码**，
再失败则跳过该块并继续。你看到 `VAD 解码失败…退回无 VAD` 的日志是**正常现象**。

### 专有名词总被识别错（人名、算法名、缩写）

维护一张纠错表 `<home>/fixes.json`：

```json
{
  "尼德曼文奇": "Needleman-Wunsch",
  "布洛森姆六二": "BLOSUM62",
  "re:bl\\s*ast\\s*n": "blastn"
}
```

键是“错误写法”，值是“正确写法”；`re:` 开头表示正则。工具会在渲染前统一替换，
长键优先匹配（避免短词先吃掉长词）。

## PPT / OCR

### 识别出来的“课件文字”里混着 `2000-01-18 07:02:09`、`楼C-406-V`

这些是录播机叠加的时间戳和教室屏显水印，不是课件内容。工具内置过滤规则
（`ocr.SLIDE_JUNK_PATTERNS`），也过滤“此电脑/回收站”等课前桌面画面。

### 幻灯片页数不对（太多或太少）

抽帧去重靠**感知哈希**。0.1.3 起只剔除**只闪一帧的抖动**：`A→B→A` 判为鼠标/动画，
`A→B→B`、`A→B→C` 视为真实翻页（快速翻过的页不会被误删）。

> 注意：**默认不裁边**。实测（两节 60 分钟课）裁边会让哈希更敏感、页数反而变多
> （20→27、67→74），所以 `--crop-hash` 改为可选、默认关闭。

| 现象 | 调整 |
|---|---|
| 同一页被拆成好几页（动画/水印/鼠标） | 调大 `--dup-threshold`（如 10）；确认没开 `--crop-hash` |
| 翻页太快，漏掉某些页 | 调小 `--frame-interval`（如 `1.5`） |
| 想更快的批处理 | `--no-refine`（关闭翻页边界细扫） |

### 下载到的视频是老师摄像机画面，不是 PPT

0.1.3 起下载前会**抽一帧校验**：近白像素占比 ≥30% 且平均亮度 ≥90 才认为是演示文稿画面，
否则自动换另一条轨并打 `WARNING`。如果两条轨都不像 PPT（比如老师用了深色主题），
用 `--both` 把两条都下下来人工确认，或用 `--no-verify-tracks` 关闭校验。

### cookies.json 是明文吗？

0.1.3 起在 Windows 上用 **DPAPI 加密**（`CryptProtectData`），密文绑定当前用户 + 当前机器；
并尽力用 `icacls` 把 ACL 收成仅当前用户。`lms2notes doctor` 会显示「DPAPI 加密 / 明文」。

- 换机器或换 Windows 用户后解不开 → 重新 `lms2notes login` 即可；
- 旧版本留下的明文文件仍可读，重新 login 一次就会变成密文。

### 翻页时刻不准，话被归到上一页

0.1.2 起默认做**边界细扫**：先按粗间隔抽帧找到大致翻页点，再在该点附近按 8 fps 局部细扫，
把边界精度从 ±`frame_interval` 提到约 **±0.13 秒**。仍不准时把 `--frame-interval` 调到 `1.5~2`。

### 句子时间戳准不准

0.1.2 起优先使用 FunASR 的**句级时间戳**（`sentence_timestamp=True`），误差亚秒级；
只有在某块没有时间戳或覆盖率明显不足（<75%）时，才退回“块内按句数均分”的估算。
旧缓存（`asr.json` 里没有 `sentences` 字段）会走均分，`--force` 重跑即可获得精确时间。

### 某一页 PPT 没有文字

纯图片/示意图页 OCR 本来就识别不出字，输出会写“这一页没有识别到文字”，属正常。

## 对齐结果

### 有些话被归到了别的页

对齐是**按时间重叠最大者**判定的。翻页瞬间说的话（正好骑在边界上）会归前一页。
如果某节课老师长时间停在动画页，或翻页极快，可调小抽帧间隔获得更准的翻页时刻。

### 句子时间戳只能精确到“大致位置”

分块转写只给块起点，块内按句数均分估计时间。对“回到视频某处”够用，
但不要拿它当逐字级的字幕时间轴。

## 其它

### `doctor` 显示 rapidocr 版本为 `已安装`

RapidOCR 没有暴露 `__version__`，只是显示方式，不影响使用。

### 中间产物占空间

`~/.lms2notes/work/<slug>/` 里有音频与分块（每节课约 150–300 MB）。
处理完可以删；下次重跑会重新生成。帧图默认处理完即删（除非 `--keep-frames`）。

### 能处理多门课吗

可以，`--course` 换个 ID 即可；缓存按 `<slug>` 分目录，互不干扰。

## 新版思源学堂（lms-new）/ 自定义认证

新版学堂（`lms-new.xjtu.edu.cn`）**不再用 Cookie**，而是把登录态放在请求头
`x-session-id: V2-1-…` 里。用「Copy as cURL」一次拿全：

1. 浏览器打开课程页 → F12 → Network → 随便点一个 `api/...` 请求 → 右键
   **Copy → Copy as cURL (bash)**；
2. 粘贴到 `req.txt`；
3. 执行：

```powershell
lms2notes login --mode curl --curl-file req.txt
lms2notes --lms-base https://lms-new.xjtu.edu.cn --course 33665 list
```

也可以把 `lms_base` 写进 `<home>/config.json` 固定下来：

```json
{ "lms_base": "https://lms-new.xjtu.edu.cn" }
```

工具默认会在 `lms.xjtu.edu.cn` 与 `lms-new.xjtu.edu.cn` 之间**自动探测**
（`--no-probe-lms` 可关闭），成功切换会打 `WARNING` 提醒固定配置。

## 明明成功却返回 exit code 1

这是 torch/funasr 在 Windows 上退出清理阶段的偶发崩溃，产物其实完整。
加 `--fast-exit` 可强制以正确退出码结束：

```powershell
lms2notes --fast-exit --course 33665 all --only 1
```

退出码含义见 [configuration.md](configuration.md#4-退出码)。

## 日志刷屏 / 进度像卡死

- 0.1.4 起默认关闭第三方 tqdm 进度条；只要告警用 `--quiet`；
- 给脚本解析进度用 `--progress-json`（每行一个 JSON：`stage/ratio/info`）；
- 抽帧与 OCR 会报「已处理/总数 + ETA」，不再长时间无反馈。

## 幻灯片里混进时间戳 / 教室编号 / 校名

内置水印正则已覆盖常见屏显（日期时间、`西二东-301-V`、`JIAOTONG UNIVERSITY`、开机项等）。
还有别的固定屏显时，在 `config.json` 里追加：

```json
{ "watermark_patterns": ["^老师姓名", "^课程代码\\d+"] }
```

## 页数还是偏多（大量只停 1–2 秒的页）

用 `--min-duration` 合并：

```powershell
lms2notes transcribe 第02讲.mp4 --min-duration 5 --force
```
