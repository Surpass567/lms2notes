"""ffmpeg 封装：抽音频、分块、抽帧、去重。

设计要点（都是真实踩过的坑）：
* 课堂录音常常非常小（中位数 -40 dB），不做 ``speechnorm`` 归一化，ASR 必崩；
* 抽帧间隔固定 + 感知哈希去重，才能得到“每页幻灯片一张图”；
* 中文/空格路径一律走 ``Path`` 对象，不经 shell。
"""

from __future__ import annotations

import subprocess
from pathlib import Path
from typing import Callable, List, Optional, Sequence

from .config import Settings
from .errors import MediaError
from .logging_utils import get_logger

log = get_logger("media")


def _run(cmd: Sequence[str]) -> subprocess.CompletedProcess:
    return subprocess.run(
        list(map(str, cmd)),
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
    )


def probe_duration(video: Path, settings: Settings) -> float:
    r = _run([
        settings.ffprobe_path(), "-v", "error", "-show_entries", "format=duration",
        "-of", "default=nw=1:nk=1", video,
    ])
    try:
        return float((r.stdout or "").strip())
    except ValueError:
        return 0.0


def extract_audio(
    video: Path,
    wav: Path,
    settings: Settings,
    *,
    normalize: bool = True,
    sample_rate: int = 16000,
) -> Path:
    """抽 16k 单声道 wav；默认带 speechnorm 归一化。"""
    wav.parent.mkdir(parents=True, exist_ok=True)
    cmd = [settings.ffmpeg_path(), "-y", "-i", video, "-vn", "-ac", "1",
           "-ar", str(sample_rate)]
    if normalize:
        cmd += ["-af", "speechnorm=e=12.5:r=0.0001:l=1"]
    cmd += ["-c:a", "pcm_s16le", wav]
    r = _run(cmd)
    if not wav.exists() or wav.stat().st_size == 0:
        raise MediaError(f"抽音频失败：{(r.stderr or '')[-400:]}")
    log.info("音频：%s（%.0f KB）", wav.name, wav.stat().st_size / 1024)
    return wav


def split_audio(wav: Path, outdir: Path, settings: Settings,
                chunk_seconds: Optional[int] = None) -> List[Path]:
    """按固定时长切块（FunASR 对超长音频会显著掉质量）。"""
    chunk = int(chunk_seconds or settings.chunk_seconds)
    outdir.mkdir(parents=True, exist_ok=True)
    for old in outdir.glob("c_*.wav"):
        old.unlink(missing_ok=True)
    pattern = outdir / "c_%04d.wav"
    r = _run([
        settings.ffmpeg_path(), "-y", "-i", wav, "-f", "segment",
        "-segment_time", str(chunk), "-c", "copy", pattern,
    ])
    chunks = sorted(outdir.glob("c_*.wav"))
    if not chunks:
        raise MediaError(f"音频切块失败：{(r.stderr or '')[-400:]}")
    log.info("音频切块：%d 段（每段 %d 秒）", len(chunks), chunk)
    return chunks


def extract_frames(
    video: Path,
    outdir: Path,
    settings: Settings,
    *,
    interval: Optional[float] = None,
    scale: Optional[int] = None,
) -> List[Path]:
    """固定间隔抽帧，返回按时间排序的图片路径。"""
    step = float(interval or settings.frame_interval)
    width = int(scale or settings.frame_scale)
    outdir.mkdir(parents=True, exist_ok=True)
    for old in outdir.glob("f_*.jpg"):
        old.unlink(missing_ok=True)
    r = _run([
        settings.ffmpeg_path(), "-y", "-i", video,
        "-vf", f"fps=1/{step},scale={width}:-2",
        outdir / "f_%06d.jpg",
    ])
    frames = sorted(outdir.glob("f_*.jpg"))
    if not frames:
        raise MediaError(f"抽帧失败：{(r.stderr or '')[-400:]}")
    log.info("抽帧：%d 张（每 %.1f 秒一张）", len(frames), step)
    return frames


def dedupe_frames(
    frames: Sequence[Path],
    threshold: int = 6,
    *,
    progress: Optional[Callable[[int, int], None]] = None,
) -> List[int]:
    """用 32×32 缩略图的二值哈希去重，返回保留下来的帧下标（0 基）。

    返回下标而不是路径，便于与抽帧间隔一起还原每页幻灯片的出现时刻。
    """
    try:
        import cv2  # type: ignore
        import numpy as np  # type: ignore
    except ImportError as exc:  # pragma: no cover
        raise MediaError("去重需要 opencv-python-headless 与 numpy：pip install 'lms2notes[ocr]'") from exc

    keep: List[int] = []
    prev = None
    for i, path in enumerate(frames):
        img = _imread_gray(path, cv2, np)
        if img is None:
            continue
        small = cv2.resize(img, (32, 32))
        _, th = cv2.threshold(small, 0, 255, cv2.THRESH_BINARY + cv2.THRESH_OTSU)
        bits = (th > 127).flatten()
        if prev is None or int(np.count_nonzero(bits != prev)) >= threshold:
            keep.append(i)
            prev = bits
        if progress:
            progress(i + 1, len(frames))
    log.info("去重后保留 %d/%d 帧（约等于幻灯片页数）", len(keep), len(frames))
    return keep


def _imread_gray(path: Path, cv2, np):
    """OpenCV 读中文路径会失败，改用 fromfile + imdecode。"""
    try:
        buf = np.fromfile(str(path), dtype=np.uint8)
        return cv2.imdecode(buf, cv2.IMREAD_GRAYSCALE)
    except Exception:  # noqa: BLE001
        return None


def read_image_color(path: Path):
    """给 OCR 用：返回 BGR ndarray（中文路径安全）。"""
    try:
        import cv2  # type: ignore
        import numpy as np  # type: ignore
    except ImportError as exc:  # pragma: no cover
        raise MediaError("OCR 需要 opencv-python-headless 与 numpy") from exc
    buf = np.fromfile(str(path), dtype=np.uint8)
    return cv2.imdecode(buf, cv2.IMREAD_COLOR)
