# Windows 免安装版（不用装 Python）

给同学最省事的方式：**下载 → 解压 → 双击**。不需要 Python、不需要 pip、不需要配环境变量。

## 下载

到 [Releases](https://github.com/Surpass567/lms2notes/releases) 页面，按需要选一个：

| 文件 | 大小（约） | 能做什么 | 适合谁 |
|---|---|---|---|
| `lms2notes-*-win64-lite.zip` | 23 MB | **只下载**课程回放（电脑画面/PPT 轨） | 只想把视频拿下来，转写另找机器 |
| `lms2notes-*-win64-full.zip` | 600–900 MB | 下载 + **语音转写** + **PPT 文字识别** + **PPT 对照稿** | 想要完整效果（推荐） |

> 两个包都**不含**语音模型：首次转写会自动下载约 1–2 GB 模型到程序目录下的 `models\`，
> 之后离线可用。所以第一次转写请留出时间和磁盘。

## 使用

1. 解压到**英文路径**（例如 `D:\tools\lms2notes`，避免中文/空格带来的奇怪问题）；
2. 双击 **`lms2notes-gui.exe`** → 打开图形界面；
3. 「课程 ID」填课程页 URL 里的数字（`https://lms.xjtu.edu.cn/course/33644/index#/` → `33644`）；
4. 点 **登录（导出登录态）**：脚本会临时关闭一次 Edge、把登录态导出后自动退出，
   之后你把浏览器重新打开即可（登录状态不受影响）；
5. 点 **列出回放** → 勾选讲次 → 点 **开始：下载 + 转写 + 生成对照稿**；
6. 处理完点 **打开输出目录**，里面有两个 Markdown：
   - `*_PPT对照.md`：每页 PPT + 当时老师讲的话（复习主力）
   - `*_逐句讲稿.md`：纯逐句讲稿，方便全文搜索

## 用命令行（可选）

解压目录里还有一个 `lms2notes.exe`，等价于 pip 安装后的 `lms2notes`：

```powershell
cd D:\tools\lms2notes
.\lms2notes.exe --version
.\lms2notes.exe doctor                     # 自检
.\lms2notes.exe --course 33644 list
.\lms2notes.exe --course 33644 all --only 1,2 --out notes
```

## 常见问题

**杀软报警 / 提示未知发布者**
PyInstaller 打包的 exe 没有代码签名，Windows SmartScreen 可能拦一下：
点「更多信息」→「仍要运行」。介意的话用 pip 安装源码版。

**双击没反应**
`lms2notes-gui.exe` 是窗口程序，出错时不会弹控制台。用同目录的 `lms2notes.exe doctor`
看依赖状态，或把报错贴到 Issues。

**「登录」提示浏览器没起来 / 抓不到 Cookie**
先确认 Edge 已登录过思源学堂（随便打开一次课程页）。有些安全软件会拦调试端口，
可改用扩展导出 `cookies.txt` 后走命令行：

```powershell
.\lms2notes.exe login --cookie-file cookies.txt
```

**想清干净**
删掉解压目录 + `%USERPROFILE%\.lms2notes`（登录态、缓存与中间产物）即可，不留系统痕迹。

**lite 版能不能转写**
不能——lite 只装了下载所需的最小依赖（刻意做到 23 MB）。要转写请用 full 版，
或在有 Python 的机器上 `pip install "lms2notes[all]"`。

## 自己构建

```powershell
pip install -e ".[all,browser]" pyinstaller
python packaging/build.py --mode lite     # 或 --mode full
```

产物在 `dist/lms2notes-<版本>-win64-<mode>/` 与同名 zip。
CI 里也一样：`.github/workflows/windows-build.yml` 在打 tag 时自动构建两档并附到 Release。
