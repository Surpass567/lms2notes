"""运行配置与路径约定。

所有可写状态都放在 ``home`` 目录（默认 ``~/.lms2notes``），可用 ``LMS2NOTES_HOME``
或 ``--home`` 覆盖；配置项也可写在 ``<home>/config.json`` 里。
"""

from __future__ import annotations

import json
import os
import shutil
import sys
from dataclasses import asdict, dataclass, field, fields
from pathlib import Path
from typing import Any, Dict, List, Optional

from .errors import DependencyError

DEFAULT_LMS_BASE = "https://lms.xjtu.edu.cn"
DEFAULT_RMS_BASE = "https://rms-v5.xjtu.edu.cn"
DEFAULT_USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/140.0 Safari/537.36 Edg/140.0"
)

_COMMON_FFMPEG = [
    r"D:\soft\packages\ffmpeg-master-latest-win64-gpl-shared\ffmpeg-master-latest-win64-gpl-shared\bin\ffmpeg.exe",
    r"C:\ffmpeg\bin\ffmpeg.exe",
    "/usr/bin/ffmpeg",
    "/opt/homebrew/bin/ffmpeg",
]


def default_home() -> Path:
    env = os.environ.get("LMS2NOTES_HOME")
    if env:
        return Path(env).expanduser().resolve()
    return (Path.home() / ".lms2notes").resolve()


def app_dir() -> Path:
    """程序所在目录。

    * 免安装版（便携运行时）：启动脚本会设 ``LMS2NOTES_APP_DIR``，指向解压目录；
    * PyInstaller 打包：exe 所在目录；
    * 源码 / pip 安装：仓库根目录。
    """
    env = os.environ.get("LMS2NOTES_APP_DIR")
    if env:
        return Path(env).expanduser().resolve()
    if getattr(sys, "frozen", False):  # PyInstaller
        return Path(sys.executable).resolve().parent
    return Path(__file__).resolve().parent.parent.parent


def _bundled_candidates(name: str) -> List[Path]:
    """免安装版把 ffmpeg/ffprobe 放在程序目录或 ffmpeg/ 子目录里。"""
    suffix = ".exe" if sys.platform == "win32" else ""
    fname = f"{name}{suffix}"
    bases = [app_dir(), app_dir() / "ffmpeg", Path.cwd(), Path.cwd() / "ffmpeg"]
    # 便携版里包可能装进 site-packages，向上两层也能碰到解压目录
    for parent in list(app_dir().parents)[:3]:
        bases.extend([parent, parent / "ffmpeg"])
    meipass = getattr(sys, "_MEIPASS", None)
    if meipass:
        bases.extend([Path(meipass), Path(meipass) / "ffmpeg"])
    seen, out = set(), []
    for base in bases:
        cand = base / fname
        key = str(cand).lower()
        if key not in seen:
            seen.add(key)
            out.append(cand)
    return out


@dataclass
class Settings:
    """一次运行的全部可调参数。"""

    home: Path = field(default_factory=default_home)
    # 接口
    lms_base: str = DEFAULT_LMS_BASE
    rms_base: str = DEFAULT_RMS_BASE
    user_agent: str = DEFAULT_USER_AGENT
    timeout: float = 30.0
    # 下载
    course_id: int = 0  # 0 表示“用最近一次登录时选定的课程”
    # 处理
    chunk_seconds: int = 300
    frame_interval: float = 5.0
    dup_threshold: int = 6
    frame_scale: int = 1600
    ocr_min_confidence: float = 0.5
    asr_model: str = "paraformer-zh"
    asr_vad: str = "fsmn-vad"
    asr_punc: str = "ct-punc"
    models_dir: str = ""  # 空则用 MODELSCOPE_CACHE / ~/.cache/modelscope
    ffmpeg: str = ""
    # 其它
    keep_frames: bool = False
    jobs: int = 1
    fixes_file: str = ""  # 术语纠错表（默认 <home>/fixes.json）
    device: str = "auto"  # auto | cpu | cuda | mps
    refine_boundaries: bool = True  # 翻页边界做局部细扫
    export_slides: bool = False  # 把每页幻灯片导出为图片
    crop_hash: bool = False  # 感知哈希前裁掉固定水印区域（实测会让页数偏多，默认关）
    layout: str = "flat"  # flat | lesson | course
    course_name: str = ""  # 分层布局时用作课程目录名（默认用课程 ID）
    min_stable_frames: int = 2  # 去重要求画面连续稳定 N 帧才算「新一页」
    verify_tracks: bool = True  # 抽帧校验「电脑轨」是不是真的 PPT 画面

    def resolved_fixes_file(self) -> str:
        return self.fixes_file or str(self.home / "fixes.json")

    def resolved_device(self) -> str:
        """``auto`` 时探测可用的加速设备。"""
        if self.device and self.device != "auto":
            return self.device
        try:
            import torch  # type: ignore

            if torch.cuda.is_available():
                return "cuda"
            if getattr(torch.backends, "mps", None) and torch.backends.mps.is_available():
                return "mps"
        except Exception:  # noqa: BLE001 - 没装 torch 就是 CPU
            pass
        return "cpu"

    # ---- 派生路径 ----
    @property
    def cookies_file(self) -> Path:
        return self.home / "cookies.json"

    @property
    def lessons_file(self) -> Path:
        return self.home / "lessons.json"

    @property
    def media_file(self) -> Path:
        return self.home / "media.json"

    @property
    def work_dir(self) -> Path:
        return self.home / "work"

    @property
    def config_file(self) -> Path:
        return self.home / "config.json"

    def ensure_dirs(self) -> None:
        for p in (self.home, self.work_dir):
            p.mkdir(parents=True, exist_ok=True)

    # ---- 外部程序 ----
    def ffmpeg_path(self) -> str:
        if self.ffmpeg:
            if Path(self.ffmpeg).exists():
                return self.ffmpeg
            raise DependencyError(f"--ffmpeg 指向的文件不存在：{self.ffmpeg}")
        for cand in _bundled_candidates("ffmpeg"):
            if cand.exists():
                return str(cand)
        found = shutil.which("ffmpeg")
        if found:
            return found
        for cand in _COMMON_FFMPEG:
            if Path(cand).exists():
                return cand
        raise DependencyError(
            "未找到 ffmpeg。请安装后加入 PATH，或用 --ffmpeg 指定路径。"
        )

    def ffprobe_path(self) -> str:
        for cand in _bundled_candidates("ffprobe"):
            if cand.exists():
                return str(cand)
        ff = self.ffmpeg_path()
        cand = Path(ff).with_name("ffprobe" + (".exe" if sys.platform == "win32" else ""))
        return str(cand) if cand.exists() else "ffprobe"

    def resolved_models_dir(self) -> str:
        if self.models_dir:
            return str(Path(self.models_dir).expanduser())
        env = os.environ.get("MODELSCOPE_CACHE")
        if env:
            return env
        portable_models = app_dir() / "models"
        if os.environ.get("LMS2NOTES_APP_DIR") or getattr(sys, "frozen", False):
            # 免安装版：模型放程序目录（便携）或 %LOCALAPPDATA%
            try:
                portable_models.mkdir(parents=True, exist_ok=True)
                probe = portable_models / ".writable"
                probe.write_text("1", encoding="utf-8")
                probe.unlink()
                return str(portable_models)
            except OSError:
                local = Path(os.environ.get("LOCALAPPDATA", str(Path.home()))) / "lms2notes" / "models"
                local.mkdir(parents=True, exist_ok=True)
                return str(local)
        return str(Path.home() / ".cache" / "modelscope")

    # ---- 读写 ----
    def to_dict(self) -> Dict[str, Any]:
        data = asdict(self)
        data["home"] = str(self.home)
        return data

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> Settings:
        known = {f.name for f in fields(cls)}
        kwargs = {k: v for k, v in data.items() if k in known and v is not None}
        if "home" in kwargs:
            kwargs["home"] = Path(str(kwargs["home"])).expanduser().resolve()
        return cls(**kwargs)

    @classmethod
    def load(cls, home: Optional[Path] = None, overrides: Optional[Dict[str, Any]] = None) -> Settings:
        base = Settings(home=home) if home else cls()
        if base.config_file.exists():
            try:
                merged = base.to_dict()
                merged.update(json.loads(base.config_file.read_text(encoding="utf-8")))
                base = cls.from_dict(merged)
            except (json.JSONDecodeError, OSError):
                pass
        if overrides:
            base = cls.from_dict({**base.to_dict(), **overrides})
        base.ensure_dirs()
        return base

    def save(self) -> None:
        self.ensure_dirs()
        self.config_file.write_text(
            json.dumps(self.to_dict(), ensure_ascii=False, indent=2), encoding="utf-8"
        )
