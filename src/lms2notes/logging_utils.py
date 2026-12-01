"""日志与进度回调。"""

from __future__ import annotations

import logging
import sys
from pathlib import Path
from typing import Callable, Optional

LOGGER_NAME = "lms2notes"

#: 进度回调签名：(当前步骤描述, 已完成比例 0~1 或 None, 附加信息)
ProgressCb = Callable[[str, Optional[float], str], None]


def get_logger(name: str = "") -> logging.Logger:
    return logging.getLogger(f"{LOGGER_NAME}.{name}" if name else LOGGER_NAME)


def setup_logging(verbose: bool = False, logfile: Optional[Path] = None) -> None:
    logger = logging.getLogger(LOGGER_NAME)
    logger.setLevel(logging.DEBUG if verbose else logging.INFO)
    logger.handlers.clear()

    fmt = logging.Formatter("%(asctime)s %(levelname)-5s %(message)s", "%H:%M:%S")
    stream = logging.StreamHandler(sys.stdout)
    stream.setFormatter(fmt)
    stream.setLevel(logging.DEBUG if verbose else logging.INFO)
    logger.addHandler(stream)

    if logfile:
        logfile.parent.mkdir(parents=True, exist_ok=True)
        fh = logging.FileHandler(logfile, encoding="utf-8")
        fh.setFormatter(fmt)
        fh.setLevel(logging.DEBUG)
        logger.addHandler(fh)

    logger.propagate = False


class ProgressPrinter:
    """把进度回调打到控制台（CLI 用）。"""

    def __init__(self) -> None:
        self._last = ""

    def __call__(self, stage: str, ratio: Optional[float], info: str = "") -> None:
        bar = ""
        if ratio is not None:
            filled = int(max(0.0, min(1.0, ratio)) * 20)
            bar = f" [{'#' * filled}{'.' * (20 - filled)}] {ratio * 100:5.1f}%"
        line = f"{stage}{bar} {info}".rstrip()
        if line != self._last:
            self._last = line
            print(line, flush=True)
