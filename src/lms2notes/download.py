"""下载：断点续传、轨道命名、进度回调。"""

from __future__ import annotations

import re
import time
from pathlib import Path
from typing import Callable, Optional

import requests

from .errors import ProviderError
from .logging_utils import get_logger
from .models import Lesson, Track

log = get_logger("download")

#: 进度回调：(已下载字节, 总字节) → None
ByteCb = Callable[[int, int], None]

CHUNK = 1 << 20


def lesson_slug(lesson: Lesson) -> str:
    """从标题里抠出 ``YYYYMMDD_HHMM``；失败则退回 lesson id。"""
    text = lesson.title or ""
    m = re.search(r"(\d{4})-(\d{2})-(\d{2})\s+(\d{2}):(\d{2})", text)
    if m:
        y, mo, d, hh, mm = m.groups()
        return f"{y}{mo}{d}_{hh}{mm}"
    return f"lesson{lesson.lesson_id}"


def track_filename(lesson: Lesson, track: Track) -> str:
    suffix = Path(track.filename).suffix or ".mp4"
    return f"{lesson_slug(lesson)}_{track.kind}{suffix}"


def download(
    track: Track,
    dest: Path,
    *,
    progress: Optional[ByteCb] = None,
    timeout: float = 120.0,
    retries: int = 3,
) -> Path:
    """下载一条轨道到 ``dest``，已存在则断点续传。"""
    dest.parent.mkdir(parents=True, exist_ok=True)
    done = dest.stat().st_size if dest.exists() else 0
    headers = {"Range": f"bytes={done}-"} if done else {}

    last_error: Optional[Exception] = None
    for attempt in range(1, retries + 1):
        try:
            with requests.get(track.url, headers=headers, stream=True, timeout=timeout) as resp:
                if resp.status_code in (401, 403):
                    raise ProviderError(
                        "预签名地址已过期（约 6 天有效）：请重新执行 list/resolve 以刷新地址。"
                    )
                if resp.status_code == 416:  # 已经是完整文件
                    log.info("文件已完整，跳过下载：%s", dest.name)
                    return dest
                total = done + int(resp.headers.get("content-length") or 0)
                mode = "ab" if done and resp.status_code == 206 else "wb"
                if mode == "wb":
                    done = 0
                start = time.time()
                with dest.open(mode) as fh:
                    for chunk in resp.iter_content(CHUNK):
                        if not chunk:
                            continue
                        fh.write(chunk)
                        done += len(chunk)
                        if progress:
                            progress(done, total)
                        if done % (200 << 20) < CHUNK:
                            speed = done / max(0.1, time.time() - start) / 1048576
                            log.info("%.2f/%.2f GB (%.1f MB/s)", done / 1024 ** 3,
                                     (total or done) / 1024 ** 3, speed)
                size = dest.stat().st_size
                if total and size < total * 0.98:
                    raise ProviderError(f"下载不完整：{size}/{total} 字节")
                log.info("下载完成：%s（%.2f GB）", dest.name, size / 1024 ** 3)
                return dest
        except ProviderError:
            raise
        except (requests.RequestException, OSError) as exc:
            last_error = exc
            log.warning("第 %d/%d 次下载失败：%s", attempt, retries, exc)
            time.sleep(min(2 ** attempt, 10))
            done = dest.stat().st_size if dest.exists() else 0
            headers = {"Range": f"bytes={done}-"} if done else {}
    raise ProviderError(f"下载失败：{last_error}")
