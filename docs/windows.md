# Windows 免安装版（不用装 Python）

给同学最省事的方式：**下载 → 解压 → 双击**。不需要 Python、不需要 pip、不需要配 PATH、不需要 ffmpeg。

## 下载

到 [Releases](https://github.com/Surpass567/lms2notes/releases) 选一个：

| 文件 | 大小 | 能做什么 | 适合谁 |
|---|---|---|---|
| `...-win64-lite.zip` | **约 23 MB** | **只下载**课程回放（电脑画面 / PPT 轨） | 只想把视频拿下来；或给别人转写 |
| `...-win64-full-portable.zip.part01`–`part06` + `join-and-extract.bat` | **合计约 500 MB**（解压 ~1.3 GB） | 下载 **+** 语音转写 **+** PPT 文字识别 **+** PPT 对照稿；**内置 ffmpeg 与便携 Python** | 想要完整效果（推荐） |

**full 版是分片发布的**（GitHub 上行带宽有限，497 MB 单文件容易断流重传）：

1. 把 `part01`–`part06` 与 `join-and-extract.bat` 下到**同一个文件夹**；
2. 双击 `join-and-extract.bat` —— 自动按顺序合并成 zip 并解压；
3. 进解压出的目录，双击 `start-gui.bat`。

> 不用脚本也可手动合并（cmd）：`copy /b part01+part02+part03+part04+part05+part06 out.zip`

> 两个包都**不含语音模型**。full 版首次转写会自动下载约 **1–2 GB** 模型到解压目录下的
> `models\`，之后完全离线可用。所以第一次转写请留出时间与磁盘。

## 使用（full 版）

1. 解压到**英文路径**（例如 `D:\tools\lms2notes`，避免中文/空格带来的小概率问题）；
2. 双击 **`start-gui.bat`** → 打开图形界面；
3. 「课程 ID」填课程页 URL 里的数字（`https://lms.xjtu.edu.cn/course/33644/index#/` → `33644`）；
4. 点 **登录（导出登录态）**：脚本会临时关闭一次 Edge 把登录态导出，之后把浏览器重新打开即可（登录状态不受影响）；
5. 点 **列出回放** → 勾选讲次 → **开始：下载 + 转写 + 生成对照稿**；
6. 点 **打开输出目录**，得到：
   - `*_PPT对照.md`：每页 PPT + 当时老师讲的话（复习主力）
   - `*_逐句讲稿.md`：纯逐句讲稿，可全文搜索

### 解压后的结构

```
lms2notes-...-win64-full-portable/
├── start-gui.bat            图形界面（推荐）
├── lms2notes.bat            命令行入口
├── runtime\python\          便携 Python 3.12（已装好全部依赖，含 tkinter）
├── ffmpeg\                  ffmpeg / ffprobe（抽音频、抽帧）
├── models\                  首次转写后生成的模型缓存
└── README.txt
```

启动脚本会设置两个环境变量（所以不会往系统里乱写东西）：

| 变量 | 值 |
|---|---|
| `LMS2NOTES_APP_DIR` | 解压目录（用于找 `ffmpeg\` 与 `models\`） |
| `MODELSCOPE_CACHE` | `<解压目录>\models` |

### 命令行（可选）

```powershell
cd D:\tools\lms2notes
.\lms2notes.bat --version
.\lms2notes.bat doctor
.\lms2notes.bat --course 33644 list
.\lms2notes.bat --course 33644 all --only 1,2 --out notes
```

## 使用（lite 版）

lite 是 PyInstaller 打包的单目录程序，只有下载功能（刻意做到 23 MB）：

```
lms2notes-...-win64-lite/
├── lms2notes-gui.exe        图形界面
├── lms2notes.exe            命令行
└── _internal\               运行时
```

同样双击 `lms2notes-gui.exe` 即可；`doctor` 里 funasr / rapidocr / cv2 显示 `[MISS]` 是正常的。
想把视频转成讲稿，用 full 版（或让有 Python 的同学帮你跑 `lms2notes transcribe 视频.mp4`）。

## 常见问题

**杀软报警 /「未知发布者」**
打包产物没有代码签名，SmartScreen 可能拦一下：点「更多信息」→「仍要运行」。
介意的话用 `pip install "lms2notes[all]"` 的源码版。

**双击没反应**
`start-gui.bat` 会开独立进程，出错时不弹窗。改用命令行看报错：

```powershell
.\lms2notes.bat doctor
```

**「登录」提示抓不到 Cookie**
先确认 Edge 已登录过思源学堂（随便打开一次课程页）。有的安全软件会拦调试端口，
可改用扩展导出 `cookies.txt`：

```powershell
.\lms2notes.bat login --cookie-file cookies.txt
```

**首次转写卡在下载模型**
模型约 1–2 GB，取决于网速。可以先手动下一次：随便跑一节，让它下完；之后离线可用。
也可把 `models\` 目录拷贝给同学（同机器架构可直接复用）。

**想清干净**
删掉解压目录 + `%USERPROFILE%\.lms2notes`（登录态与缓存）即可，不留系统痕迹。

**为什么 full 版这么大**
体积主要来自 PyTorch（约 500 MB）与 OpenCV、onnxruntime、SciPy、transformers 等 CPU 依赖；
语音/OCR 模型另外还有 1–2 GB，放在 `models\` 里（首次运行时自动下载）。

构建时会用 `packaging/slim_portable.py` 删掉头文件、静态库、测试目录与 `.pyc`（约省 460 MB），
并移除推理用不到的 `numba` / `llvmlite` / `sklearn` / `sympy`（再省 249 MB），最终 zip 约 **500 MB**。

> ⚠️ 注意：`torch/testing` 看着像测试目录，其实是 `torch.autograd` 的运行时依赖，**不能删**
> （删了会 `ModuleNotFoundError: torch.testing`）。

## 自己构建

```powershell
# lite（PyInstaller，约 1 分钟）
pip install -e ".[browser]" pyinstaller
python packaging/build.py --mode lite

# full（便携 Python + pip，约 10 分钟；需要联网下载运行时与依赖）
pip install build
python packaging/build_portable.py            # 生成目录 + zip
```

CI：`.github/workflows/windows-build.yml` 在打 tag 时用 `windows-latest` 自动构建两档并附到 Release。
