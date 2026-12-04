"""日志与进度回调。"""

from __future__ import annotations

import json
import logging
import sys
import time
from pathlib import Path
from typing import Callable, Optional

LOGGER_NAME = "lms2notes"

#: 进度回调签名：(当前步骤描述, 已完成比例 0~1 或 None, 附加信息)
ProgressCb = Callable[[str, Optional[float], str], None]


def get_logger(name: str = "") -> logging.Logger:
    return logging.getLogger(f"{LOGGER_NAME}.{name}" if name else LOGGER_NAME)


def set_level(level: str | int) -> None:
    """运行期调日志级别（--quiet / --verbose）。"""
    logger = logging.getLogger(LOGGER_NAME)
    logger.setLevel(level)
    for handler in logger.handlers:
        handler.setLevel(level)


def setup_logging(verbose: bool = False, logfile: Optional[Path] = None,
                  quiet: bool = False) -> None:
    logger = logging.getLogger(LOGGER_NAME)
    level = logging.DEBUG if verbose else (logging.WARNING if quiet else logging.INFO)
    logger.setLevel(level)
    logger.handlers.clear()

    fmt = logging.Formatter("%(asctime)s %(levelname)-5s %(message)s", "%H:%M:%S")
    stream = logging.StreamHandler(sys.stdout)
    stream.setFormatter(fmt)
    stream.setLevel(level)
    logger.addHandler(stream)

    if logfile:
        logfile.parent.mkdir(parents=True, exist_ok=True)
        fh = logging.FileHandler(logfile, encoding="utf-8")
        fh.setFormatter(fmt)
        fh.setLevel(logging.DEBUG)
        logger.addHandler(fh)

    logger.propagate = False


def _fmt_eta(seconds: float) -> str:
    seconds = max(0, int(seconds))
    if seconds < 60:
        return f"{seconds}s"
    minutes, sec = divmod(seconds, 60)
    if minutes < 60:
        return f"{minutes}m{sec:02d}s"
    hours, minutes = divmod(minutes, 60)
    return f"{hours}h{minutes:02d}m"


class ProgressPrinter:
    """把进度回调打到控制台（CLI 用）。

    * 非 TTY（重定向到文件、CI、GUI 捕获）时按 5% 降频，
      否则每 0.1% 一行会把日志撑到几百 KB；
    * 按已用时间与完成比例估算 **ETA**，让长时间阶段（抽帧/OCR）不像卡死；
    * ``json_mode=True`` 时输出 ``{"stage":..,"ratio":..,"info":..}`` 单行 JSON。
    """

    def __init__(self, step: float = 0.05, json_mode: bool = False) -> None:
        self._last = ""
        self._last_pct = -1
        self._is_tty = bool(getattr(sys.stdout, "isatty", lambda: False)())
        self._step = step
        self._json = json_mode
        self._start: dict[str, float] = {}

    def _eta(self, stage: str, ratio: float) -> str:
        now = time.time()
        began = self._start.setdefault(stage, now)
        if ratio <= 0.02:
            return ""
        elapsed = now - began
        total = elapsed / ratio
        remain = total - elapsed
        if remain < 1:
            return ""
        return f"  ETA {_fmt_eta(remain)}"

    def __call__(self, stage: str, ratio: Optional[float], info: str = "") -> None:
        if self._json:
            payload = {"stage": stage, "ratio": None if ratio is None else round(ratio, 4),
                       "info": info}
            print(json.dumps(payload, ensure_ascii=False), flush=True)
            return

        if ratio is not None and not self._is_tty:
            pct = int(max(0.0, min(1.0, ratio)) * 100)
            bucket = int(pct // (self._step * 100))
            if bucket == self._last_pct and pct < 100:
                return
            self._last_pct = bucket

        bar = ""
        eta = ""
        if ratio is not None:
            filled = int(max(0.0, min(1.0, ratio)) * 20)
            bar = f" [{'#' * filled}{'.' * (20 - filled)}] {ratio * 100:5.1f}%"
            eta = self._eta(stage, max(0.0, min(1.0, ratio)))
        line = f"{stage}{bar}{eta} {info}".rstrip()
        if line != self._last:
            self._last = line
            print(line, flush=True)
