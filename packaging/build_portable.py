"""构建「完整版免安装包」：便携 Python 运行时 + pip 安装的依赖。

为什么不用 PyInstaller：torch / funasr / modelscope 大量动态导入，
静态分析会漏模块，还会把 tensorflow、pandas 等无关大包一起卷进来（体积失控）。
换成「自带一个便携 CPython + 正常 pip 安装」后，依赖解析交给 pip，最可靠。

用法：
    python packaging/build_portable.py            # 生成目录 + zip
    python packaging/build_portable.py --no-zip

产物：
    dist/lms2notes-<ver>-win64-full-portable/      ← 解压即用
    dist/lms2notes-<ver>-win64-full-portable.zip
"""

from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import subprocess
import sys
import tarfile
import urllib.request
import zipfile
from pathlib import Path

sys.stdout.reconfigure(encoding="utf-8")

ROOT = Path(__file__).resolve().parent.parent
DIST = ROOT / "dist"
BUILD = ROOT / "build" / "portable"
RUNTIME = BUILD / "python"
PBS_API = "https://api.github.com/repos/astral-sh/python-build-standalone/releases/latest"
PY_SERIES = "3.12"

START_BAT = """@echo off
setlocal
cd /d "%~dp0"
set "LMS2NOTES_APP_DIR=%~dp0"
set "MODELSCOPE_CACHE=%~dp0models"
"%~dp0runtime\\python\\python.exe" -m lms2notes %*
"""

GUI_BAT = """@echo off
setlocal
cd /d "%~dp0"
set "LMS2NOTES_APP_DIR=%~dp0"
set "MODELSCOPE_CACHE=%~dp0models"
start "" "%~dp0runtime\\python\\pythonw.exe" -m lms2notes gui
"""

README = """lms2notes 完整版（免安装）
============================

双击 start-gui.bat        → 图形界面（推荐）
或用命令行： lms2notes.bat --help

第一次使用：
  1) 图形界面里填课程 ID（课程页 URL 里的数字，例如 .../course/33644/ → 33644）
  2) 点「登录（导出登录态）」：会打开一个**专用浏览器窗口**让你登录
     （不会关掉你正在用的浏览器；登录完回到程序窗口即可）
  3) 点「列出回放」→ 勾选讲次 → 「开始：下载 + 转写 + 生成对照稿」

数据目录：%USERPROFILE%\\.lms2notes   （登录态、缓存）
语音模型：首次转写自动下载约 1-2 GB 到本目录下 models\\ ，之后完全离线可用。

本目录结构：
  runtime\\python\\  便携 Python（内含全部依赖，无需另装 Python）
  ffmpeg\\          ffmpeg / ffprobe（抽音频、抽帧用）
  models\\          首次转写后生成的模型缓存
  start-gui.bat / lms2notes.bat

要求：Windows 10/11 64 位；首次转写需联网下载模型。
卸载：直接删除本目录 + %USERPROFILE%\\.lms2notes 即可。
"""


def version() -> str:
    text = (ROOT / "src" / "lms2notes" / "__init__.py").read_text(encoding="utf-8")
    m = re.search(r'__version__\s*=\s*"([^"]+)"', text)
    return m.group(1) if m else "0.0.0"


def run(cmd: list[str], **kw) -> None:
    print("+", " ".join(map(str, cmd)), flush=True)
    subprocess.run(cmd, check=True, **kw)


def fetch_runtime() -> Path:
    """下载并解压便携 CPython（含 tkinter）。"""
    marker = RUNTIME / "python.exe"
    if marker.exists():
        print(f"复用已有运行时：{RUNTIME}")
        return RUNTIME
    BUILD.mkdir(parents=True, exist_ok=True)
    with urllib.request.urlopen(PBS_API, timeout=60) as resp:
        release = json.loads(resp.read().decode("utf-8"))
    asset = next(
        a for a in release["assets"]
        if a["name"].endswith("-x86_64-pc-windows-msvc-install_only.tar.gz")
        and a["name"].startswith(f"cpython-{PY_SERIES}.")
    )
    print(f"下载便携 Python：{asset['name']}（{asset['size'] / 1024 ** 2:.0f} MB）", flush=True)
    archive = BUILD / "python.tar.gz"
    urllib.request.urlretrieve(asset["browser_download_url"], archive)
    with tarfile.open(archive) as tf:
        tf.extractall(BUILD)
    # 解压后目录名一般是 python/，兜底处理
    extracted = BUILD / "python"
    if not (extracted / "python.exe").exists():
        candidates = [p for p in BUILD.iterdir() if (p / "python.exe").exists()]
        if not candidates:
            raise SystemExit("便携 Python 解压后找不到 python.exe")
        if candidates[0] != extracted:
            candidates[0].rename(extracted)
    archive.unlink(missing_ok=True)
    return extracted


def ensure_ffmpeg(target: Path) -> None:
    """静态 ffmpeg（ffmpeg.exe / ffprobe.exe）复制到包内。"""
    target.mkdir(parents=True, exist_ok=True)
    sys.path.insert(0, str(ROOT / "packaging"))
    from build import ensure_ffmpeg as fetch  # 复用 pyinstaller 版的下载逻辑

    src = fetch()
    if not src:
        print("[WARN] 未取到 ffmpeg，包里将不含 ffmpeg（用户需自行安装）")
        return
    for name in ("ffmpeg.exe", "ffprobe.exe"):
        shutil.copyfile(src / name, target / name)
    print(f"ffmpeg 已内置：{target}")


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--no-zip", action="store_true")
    ap.add_argument("--no-slim", action="store_true", help="跳过瘦身（默认会删头文件/测试/缓存）")
    args = ap.parse_args()

    ver = version()
    python_dir = fetch_runtime()
    py = python_dir / "python.exe"
    run([str(py), "--version"])

    # 1) 构建本项目 wheel
    DIST.mkdir(parents=True, exist_ok=True)
    subprocess.run([sys.executable, "-m", "pip", "install", "-q", "build"], check=False)
    run([sys.executable, "-m", "build", "--wheel", "--no-isolation", "--outdir", str(DIST)])

    # 2) 在便携运行时里安装本项目（含全部 extras）
    wheel = sorted(DIST.glob(f"lms2notes-{ver}-*.whl"))[-1]
    run([str(py), "-m", "pip", "install", "--upgrade", "pip", "--quiet"])
    # 同版本重装时 pip 会跳过，这里强制覆盖本包本体
    run([str(py), "-m", "pip", "install", "--no-warn-script-location",
         "--force-reinstall", "--no-deps", str(wheel)])
    run([str(py), "-m", "pip", "install", "--no-warn-script-location",
         f"lms2notes[all,browser] @ {wheel.as_uri()}"])

    # 3) 组装发布目录
    out = DIST / f"lms2notes-{ver}-win64-full-portable"
    if out.exists():
        shutil.rmtree(out)
    out.mkdir(parents=True)
    shutil.copytree(python_dir, out / "runtime" / "python")
    ensure_ffmpeg(out / "ffmpeg")
    (out / "models").mkdir(exist_ok=True)
    (out / "start-gui.bat").write_text(GUI_BAT, encoding="gbk", errors="replace")
    (out / "lms2notes.bat").write_text(START_BAT, encoding="gbk", errors="replace")
    (out / "README.txt").write_text(README, encoding="utf-8")

    # 3.5) 瘦身：删头文件/静态库/测试/缓存，并移除推理用不到的四个大包
    slim = ROOT / "packaging" / "slim_portable.py"
    if slim.exists() and not args.no_slim:
        print("[..] 瘦身中（删头文件/测试/缓存）")
        subprocess.run([sys.executable, str(slim), str(out)], check=False)
        sp_dir = out / "runtime" / "python" / "Lib" / "site-packages"
        for name in ("numba", "llvmlite", "sklearn", "sympy"):
            target = sp_dir / name
            if target.is_dir():
                shutil.rmtree(target, ignore_errors=True)
                print(f"[del] {name}（推理不需要）")

    # 4) 冒烟：版本 + doctor（模拟启动脚本的环境）
    exe = out / "runtime" / "python" / "python.exe"
    env = dict(os.environ)
    env["LMS2NOTES_APP_DIR"] = str(out) + os.sep
    env["MODELSCOPE_CACHE"] = str(out / "models")
    run([str(exe), "-m", "lms2notes", "--version"])
    subprocess.run([str(exe), "-m", "lms2notes", "doctor"], check=False, env=env, cwd=str(out))

    total = sum(f.stat().st_size for f in out.rglob("*") if f.is_file())
    print(f"\n[OK] 目录：{out}  ({total / 1024 ** 2:.0f} MB)")

    if not args.no_zip:
        archive = DIST / f"lms2notes-{ver}-win64-full-portable.zip"
        print(f"打包 {archive.name} …（较慢，请耐心）", flush=True)
        with zipfile.ZipFile(archive, "w", zipfile.ZIP_DEFLATED, compresslevel=6) as zf:
            for f in out.rglob("*"):
                if f.is_file():
                    zf.write(f, f.relative_to(out.parent))
        print(f"[OK] 压缩包：{archive}  ({archive.stat().st_size / 1024 ** 2:.0f} MB)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
