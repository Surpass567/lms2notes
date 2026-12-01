# 快速上手（5 分钟）

## 0. 先决条件

| 需要 | 检查方法 | 说明 |
|---|---|---|
| Python ≥ 3.9 | `python --version` | Windows 建议用 python.org 安装包，别用应用商店版 |
| ffmpeg | `ffmpeg -version` | 加到 PATH；或用 `--ffmpeg D:\path\ffmpeg.exe` |
| 浏览器已登录思源学堂 | 打开 lms.xjtu.edu.cn 能直接进课程页 | 导出登录态要用 |
| 磁盘空间 | ≥ 1 GB / 节课 | 一节课视频 0.3–1 GB，中间产物另计 |

## 1. 安装

```bash
pip install "lms2notes[all]"
lms2notes doctor      # 自检：ffmpeg / 依赖 / 登录态
```

## 2. 导出登录态（只需一次，最多一天后再来一次）

```bash
lms2notes login
```

> ⚠️ 这一步会**临时关闭 Edge**（脚本要复制它的 Cookie 库），结束后重新打开浏览器即可，登录状态不受影响。
> 不想关浏览器？用浏览器插件导出 `cookies.txt`，然后：
> `lms2notes login --cookie-file cookies.txt`

## 3. 找到课程 ID

在浏览器打开课程页，地址形如：

```
https://lms.xjtu.edu.cn/course/33644/index#/
                               ^^^^^ 这个数字就是课程 ID
```

## 4. 列出回放并处理

```bash
lms2notes --course 33644 list
#   [01] 某某课程 主楼C-406 2026-09-16 19:40:00-20:30:00
#   [02] 某某课程 主楼C-406 2026-09-16 20:40:00-21:30:00

lms2notes --course 33644 all --only 1,2 --out notes
```

处理过程中会看到：

```
[01] 解析视频地址
[01] 下载 [####................]  42.1%  0.14 GB
抽取音频
音频切块
语音转写 [####................]  25.0%  c_0003.wav → 1180 字
帧去重
PPT 文字识别
生成 Markdown  PPT 对照稿 + 逐句讲稿
   20260916_1940: 幻灯片 42 页 / 讲稿 401 句（20260916_1940_PPT对照.md）
```

## 5. 看结果

打开 `notes/20260916_1940_PPT对照.md`：

- 每一页 PPT 一个小节，含 **PPT 文字** 与 **老师讲解**；
- 讲解每句前面带 `HH:MM:SS`，可直接回到视频对应位置；
- 另有一份 `_逐句讲稿.md`，适合全文搜索。

## 6. 图形界面（可选）

```bash
lms2notes gui
```

顺序：**登录 → 填课程 ID → 列出回放 → 勾选 → 开始**。

## 常见下一步

| 我遇到的情况 | 怎么做 |
|---|---|
| 视频已手动下载好了 | `lms2notes transcribe 我的课.mp4 --out notes`（不用登录） |
| 想同时保留教室画面轨 | `download --both` |
| 想重跑但复用转写缓存 | 直接再跑一次 `all`（默认复用缓存）；要全重算加 `--force` |
| 想看中间产物 | `~/.lms2notes/work/<slug>/`（音频、分块、asr.json、ocr.json） |
| 转写结果有错字 | 见 [faq.md](faq.md)「术语纠错」一节 |
