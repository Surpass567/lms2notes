"""轨道画面校验：抽一帧判断这条轨到底是不是「PPT 画面」。

平台上的轨道命名 / label 不可靠（改个前缀、换个 ENCODER 定义就会取错），
而取错轨的后果是**整节课的 PPT 全错**。所以下载前先花几秒抽一帧看看：
演示文稿画面通常是大面积浅色底 + 深色文字，教室摄像机画面则是中间调、低亮度。
"""

from __future__ import annotations

import subprocess
from pathlib import Path
from typing import Optional, Tuple

from .config import Settings
from .logging_utils import get_logger

log = get_logger("trackcheck")

#: 近白像素占比超过这个值，认为「像 PPT」
WHITE_RATIO_THRESHOLD = 0.30
#: 平均亮度低于这个值，基本可以排除 PPT
MEAN_BRIGHTNESS_MIN = 90.0


def _run(cmd) -> subprocess.CompletedProcess:
    return subprocess.run(list(map(str, cmd)), capture_output=True, text=True,
                          encoding="utf-8", errors="replace")


def probe_frame(url: str, dest: Path, settings: Settings, *, at: float = 8.0) -> Optional[Path]:
    """从网络地址截取一帧（ffmpeg 直接读 https，S3 预签名地址无需 Cookie）。"""
    dest.parent.mkdir(parents=True, exist_ok=True)
    if dest.exists():
        dest.unlink()
    _run([settings.ffmpeg_path(), "-y", "-ss", f"{at:.1f}", "-i", url,
          "-frames:v", "1", "-vf", "scale=640:-2", dest])
    return dest if dest.exists() and dest.stat().st_size > 0 else None


def analyse_image(image) -> Tuple[float, float]:
    """返回 (近白像素占比, 平均亮度)。"""
    try:
        import cv2  # type: ignore
        import numpy as np  # type: ignore
    except ImportError:  # pragma: no cover
        return 0.0, 0.0
    gray = cv2.cvtColor(image, cv2.COLOR_BGR2GRAY) if image.ndim == 3 else image
    # 去掉边框（录制时间戳/水印），只看中间区域
    h, w = gray.shape[:2]
    core = gray[int(h * 0.10): int(h * 0.90), int(w * 0.05): int(w * 0.95)]
    if core.size == 0:
        core = gray
    white = float(np.count_nonzero(core > 200)) / float(core.size)
    mean = float(np.mean(core))
    return white, mean


def is_slide_like(image, *, white_threshold: float = WHITE_RATIO_THRESHOLD) -> bool:
    """判断一张图是否更像演示文稿画面。"""
    white, mean = analyse_image(image)
    return white >= white_threshold and mean >= MEAN_BRIGHTNESS_MIN


def check_url(url: str, settings: Settings, *, at: float = 8.0) -> Optional[bool]:
    """抽帧判断该地址是否为 PPT 画面；无法判断时返回 None。"""
    try:
        import cv2  # type: ignore
        import numpy as np  # type: ignore
    except ImportError:  # pragma: no cover
        return None
    dest = settings.work_dir / "_probe" / "frame.jpg"
    frame = probe_frame(url, dest, settings, at=at)
    if not frame:
        return None
    try:
        buf = np.fromfile(str(frame), dtype=np.uint8)
        img = cv2.imdecode(buf, cv2.IMREAD_COLOR)
        if img is None:
            return None
        white, mean = analyse_image(img)
        result = is_slide_like(img)
        log.info("轨道画面校验：近白 %.1f%% / 平均亮度 %.0f → %s",
                 white * 100, mean, "像 PPT" if result else "不像 PPT")
        return result
    finally:
        frame.unlink(missing_ok=True)
