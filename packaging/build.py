"""构建 Windows 免安装版（PyInstaller）。

用法：
    python packaging/build.py --mode lite     # 仅下载功能（小）
    python packaging/build.py --mode full     # 含语音转写 + PPT 识别（大）
    python packaging/build.py --mode lite --no-zip

产物：
    dist/lms2notes-<version>-win64-<mode>/      ← 免安装目录，双击 lms2notes-gui.exe
    dist/lms2notes-<version>-win64-<mode>.zip
"""

from __future__ import annotations

import argparse
import re
import shutil
import subprocess
import sys
import urllib.request
import zipfile
from pathlib import Path

sys.stdout.reconfigure(encoding='utf-8')

ROOT = Path(__file__).resolve().parent.parent
DIST = ROOT / "dist"
BUILD = ROOT / "build"
TOOLS = BUILD / "tools"
FFMPEG_ZIP_URL = (
    "https://github.com/BtbN/FFmpeg-Builds/releases/download/latest/"
    "ffmpeg-master-latest-win64-gpl.zip"
)

LAUNCHER_CLI = """\
from lms2notes.cli import main

if __name__ == '__main__':
    raise SystemExit(main())
"""

LAUNCHER_GUI = """\
from lms2notes.gui import main

if __name__ == '__main__':
    raise SystemExit(main())
"""


def version() -> str:
    text = (ROOT / "src" / "lms2notes" / "__init__.py").read_text(encoding="utf-8")
    m = re.search(r'__version__\s*=\s*"([^"]+)"', text)
    return m.group(1) if m else "0.0.0"


def run(cmd: list[str]) -> None:
    print("+", " ".join(cmd), flush=True)
    subprocess.run(cmd, cwd=ROOT, check=True)


def ensure_ffmpeg() -> Path | None:
    """下载静态 ffmpeg（无 DLL 依赖）到 build/tools/ffmpeg。"""
    target = TOOLS / "ffmpeg"
    exe = target / "ffmpeg.exe"
    if exe.exists():
        return target
    target.mkdir(parents=True, exist_ok=True)
    archive = TOOLS / "ffmpeg.zip"
    if not archive.exists():
        print("下载 ffmpeg 静态版…", flush=True)
        try:
            urllib.request.urlretrieve(FFMPEG_ZIP_URL, archive)
        except Exception as exc:  # noqa: BLE001
            print(f"[WARN] ffmpeg 下载失败（{exc}）；将不内置 ffmpeg，需用户自行安装")
            return None
    with zipfile.ZipFile(archive) as zf:
        for name in zf.namelist():
            base = Path(name).name
            if base in {"ffmpeg.exe", "ffprobe.exe"}:
                with zf.open(name) as src, (target / base).open("wb") as dst:
                    shutil.copyfileobj(src, dst)
    return target if exe.exists() else None


def write_spec(mode: str, ffmpeg_dir: Path | None) -> Path:
    full = mode == "full"
    collect = ""
    if full:
        collect = """
for pkg in ("funasr", "modelscope", "torch", "torchaudio", "rapidocr_onnxruntime",
            "onnxruntime", "cv2", "soundfile", "librosa", "kaldiio", "jieba",
            "scipy", "sklearn", "jaconv", "YAML", "regex", "h5py"):
    try:
        d, b, h = collect_all(pkg)
        datas += d; binaries += b; hidden += h
    except Exception:
        pass
hidden += collect_submodules("funasr")
hidden += collect_submodules("modelscope")
"""
    datas_ffmpeg = ""
    if ffmpeg_dir:
        datas_ffmpeg = f"""
datas += [({str(ffmpeg_dir / 'ffmpeg.exe')!r}, 'ffmpeg'),
          ({str(ffmpeg_dir / 'ffprobe.exe')!r}, 'ffmpeg')]
"""
    # lite 版把这些重依赖全部排除，否则会把本机装着的 torch 一并打包
    lite_excludes = [
        "torch", "torchaudio", "funasr", "modelscope", "cv2", "numpy",
        "rapidocr_onnxruntime", "onnxruntime", "scipy", "sklearn", "librosa",
        "soundfile", "jieba", "pandas", "matplotlib", "IPython", "pytest",
    ]
    excludes = lite_excludes if not full else ["pytest", "matplotlib", "IPython"]
    spec = f"""# -*- mode: python ; coding: utf-8 -*-
# 由 packaging/build.py 生成，勿手改
import sys
from PyInstaller.utils.hooks import collect_all, collect_submodules

hidden = ['lms2notes']
datas = []
binaries = []
{collect}{datas_ffmpeg}
block_cipher = None

a_cli = Analysis([{str(ROOT / 'build' / 'launcher_cli.py')!r}], pathex=[{str(ROOT / 'src')!r}], datas=datas, binaries=binaries,
                 hiddenimports=hidden, hookspath=[], runtime_hooks=[],
                 excludes={excludes!r}, cipher=block_cipher, noarchive=False)
a_gui = Analysis([{str(ROOT / 'build' / 'launcher_gui.py')!r}], pathex=[{str(ROOT / 'src')!r}], datas=datas, binaries=binaries,
                 hiddenimports=hidden, hookspath=[], runtime_hooks=[],
                 excludes={excludes!r}, cipher=block_cipher, noarchive=False)

pyz_cli = PYZ(a_cli.pure, a_cli.zipped_data, cipher=block_cipher)
pyz_gui = PYZ(a_gui.pure, a_gui.zipped_data, cipher=block_cipher)

exe_cli = EXE(pyz_cli, a_cli.scripts, [], exclude_binaries=True, name='lms2notes',
              debug=False, strip=False, upx=False, console=True)
exe_gui = EXE(pyz_gui, a_gui.scripts, [], exclude_binaries=True, name='lms2notes-gui',
              debug=False, strip=False, upx=False, console=False)

coll = COLLECT(exe_cli, a_cli.binaries, a_cli.zipfiles, a_cli.datas,
               exe_gui, a_gui.binaries, a_gui.zipfiles, a_gui.datas,
               strip=False, upx=False, name='_app')
"""
    path = BUILD / f"lms2notes-{mode}.spec"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(spec, encoding="utf-8")
    return path


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--mode", choices=["lite", "full"], default="lite")
    ap.add_argument("--no-zip", action="store_true")
    args = ap.parse_args()

    if sys.platform != "win32":
        print("[WARN] 该脚本用于构建 Windows 版；其它平台请在 Windows 上运行或用 CI。")
        return 1

    ver = version()
    BUILD.mkdir(parents=True, exist_ok=True)
    (BUILD / "launcher_cli.py").write_text(LAUNCHER_CLI, encoding="utf-8")
    (BUILD / "launcher_gui.py").write_text(LAUNCHER_GUI, encoding="utf-8")

    ffmpeg_dir = ensure_ffmpeg() if args.mode == "full" else None
    spec = write_spec(args.mode, ffmpeg_dir)

    run([sys.executable, "-m", "PyInstaller", "--noconfirm", "--clean",
         "--distpath", str(DIST / "_pyi"), "--workpath", str(BUILD / "pyi"), str(spec)])

    out_dir = DIST / f"lms2notes-{ver}-win64-{args.mode}"
    if out_dir.exists():
        shutil.rmtree(out_dir)
    shutil.move(str(DIST / "_pyi" / "_app"), str(out_dir))
    (out_dir / "README.txt").write_text(
        "lms2notes 免安装版\n"
        "=================\n\n"
        "lms2notes-gui.exe : 图形界面（推荐，双击即可）\n"
        "lms2notes.exe     : 命令行（等价于 pip 安装后的 lms2notes）\n\n"
        "第一次使用：\n"
        "  1) 图形界面：双击 lms2notes-gui.exe → 填写课程 ID → 点「登录」\n"
        "  2) 命令行：在本目录打开 PowerShell，执行 .\\lms2notes.exe --help\n\n"
        "数据目录：%USERPROFILE%\\.lms2notes\n"
        "模型（首次转写自动下载，约 1-2 GB）：本目录下 models\\\n",
        encoding="utf-8",
    )

    total = sum(f.stat().st_size for f in out_dir.rglob("*") if f.is_file())
    print(f"\n[OK] 目录：{out_dir}  ({total / 1024 ** 2:.1f} MB)")

    if not args.no_zip:
        archive = DIST / f"lms2notes-{ver}-win64-{args.mode}.zip"
        print(f"打包 {archive.name} …", flush=True)
        with zipfile.ZipFile(archive, "w", zipfile.ZIP_DEFLATED, compresslevel=6) as zf:
            for f in out_dir.rglob("*"):
                if f.is_file():
                    zf.write(f, f.relative_to(out_dir.parent))
        print(f"[OK] 压缩包：{archive}  ({archive.stat().st_size / 1024 ** 2:.1f} MB)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
