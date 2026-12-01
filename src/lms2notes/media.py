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
    crop_borders: bool = True,
    progress: Optional[Callable[[int, int], None]] = None,
) -> List[int]:
    """用 32×32 缩略图的二值哈希去重，返回保留下来的帧下标（0 基）。

    ``crop_borders`` 会先裁掉上下边缘：录播画面顶部是录制时间戳、
    底部常有教室编号水印，鼠标一动也会改哈希——不裁的话同一页会被判成多页。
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
        if crop_borders:
            h, w = img.shape[:2]
            img = img[int(h * 0.08): int(h * 0.92), int(w * 0.03): int(w * 0.97)]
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


def refine_boundary(
    video: Path,
    coarse_time: float,
    window: float,
    settings: Settings,
    *,
    fps: float = 8.0,
    threshold: int = 6,
) -> float:
    """在粗扫得到的翻页时刻附近**局部细扫**，把边界精度从 ±interval 提到 ±0.15s。

    做法：以 ``coarse_time`` 为中心截一小段视频，按较高帧率抽帧，
    与“上一页”的哈希比较，取第一帧明显不同的时刻。
    """
    try:
        import cv2  # type: ignore
        import numpy as np  # type: ignore
    except ImportError:  # pragma: no cover
        return coarse_time

    start = max(0.0, coarse_time - window)
    tmp = settings.work_dir / "_refine"
    tmp.mkdir(parents=True, exist_ok=True)
    for old in tmp.glob("r_*.jpg"):
        old.unlink(missing_ok=True)
    pattern = tmp / "r_%04d.jpg"
    _run([
        settings.ffmpeg_path(), "-y", "-ss", f"{start:.2f}", "-t", f"{window * 2:.2f}",
        "-i", video, "-vf", f"fps={fps},scale=640:-2", pattern,
    ])
    frames = sorted(tmp.glob("r_*.jpg"))
    if not frames:
        return coarse_time

    def bits_of(p: Path):
        img = _imread_gray(p, cv2, np)
        if img is None:
            return None
        small = cv2.resize(img, (32, 32))
        _, th = cv2.threshold(small, 0, 255, cv2.THRESH_BINARY + cv2.THRESH_OTSU)
        return (th > 127).flatten()

    base = bits_of(frames[0])
    if base is None:
        return coarse_time
    for i, frame in enumerate(frames[1:], 1):
        cur = bits_of(frame)
        if cur is None:
            continue
        if int(np.count_nonzero(cur != base)) >= threshold:
            return min(start + i / fps, coarse_time + window)
    return coarse_time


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
