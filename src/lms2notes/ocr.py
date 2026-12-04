"""幻灯片文字识别（RapidOCR）+ 画面噪声过滤。

噪声过滤是刚需：课堂录播的电脑画面里混着录播机叠加的时间戳（``2000-01-18 07:02:09``）、
教室屏显水印（``楼C-406-V``）、课前桌面/浏览器窗口等，它们会污染“课件文字”。
"""

from __future__ import annotations

import re
from pathlib import Path
from typing import Callable, Dict, List, Optional, Sequence

from .config import Settings
from .errors import DependencyError
from .logging_utils import get_logger
from .media import read_image_color

log = get_logger("ocr")

#: 明显不属于课件的画面特征词（课前桌面、浏览器、录播界面…）
NON_SLIDE_HINTS = [
    "此电脑", "回收站", "主文件夹", "输入通道", "输出通道", "信号源", "节点未采集",
    "请确认", "正版软件", "思源学堂", "Administrator", "MathType", "iDste", "dste",
    "设为首页", "站内搜索", "无法更新", "重新安装", "XIAN JIAOTONG", "交大概况",
    "院系设置", "组织机构", "成绩录入", "学年学期", "课程名", "课程号", "高级搜索",
    "开始菜单", "任务栏", "快捷方式", "个性化", "显示设置", "页码",
]

#: 画面叠加层噪声行（时间戳、屏显水印、设备编号）
SLIDE_JUNK_PATTERNS = [
    r"^\d{4}-\d{2}-\d{2}.*",                      # 2000-01-18 07:02:09
    r"^\d{1,2}[:：]\d{2}[:：]?\d{0,2}$",           # 07:02 / 07:02:09
    r"^\d{6,}$",                                   # 纯编号
    r"^(主楼|楼|主)?\s*[CG0O]?\s*-?\s*4\s*0\s*6\s*-?\s*V?$",  # 楼C-406-V 等屏显
    r"^[A-Za-z]{0,2}\d{7,}.*$",                    # 设备编号串
]


def is_slide_text(lines: Sequence[str], min_hits: int = 2) -> bool:
    """判断一段 OCR 文字更像课件而不是桌面/系统画面。"""
    if not lines:
        return False
    joined = " ".join(lines).lower()
    hits = sum(1 for hint in NON_SLIDE_HINTS if hint.lower() in joined)
    return hits < min_hits


def clean_slide_lines(lines: Sequence[str], extra_patterns: Optional[Sequence[str]] = None) -> List[str]:
    """剔除叠加时间戳/水印等噪声行。

    ``extra_patterns`` 来自配置（``Settings.watermark_patterns``），
    用户可以按自己学校的屏显特征追加正则，不必改代码。
    """
    compiled = list(SLIDE_JUNK_PATTERNS)
    for pattern in extra_patterns or ():
        try:
            re.compile(pattern)
        except re.error:  # 配置里写错的正则直接跳过，不要让整节课失败
            continue
        compiled.append(pattern)

    out: List[str] = []
    for raw in lines or []:
        text = (raw or "").strip()
        if not text:
            continue
        if any(re.match(p, text) for p in compiled):
            continue
        digits = sum(1 for ch in text if ch.isdigit())
        if len(text) >= 4 and digits / len(text) > 0.8:
            continue
        out.append(text)
    return out


def _engine():
    try:
        from rapidocr_onnxruntime import RapidOCR  # type: ignore
    except ImportError as exc:  # pragma: no cover
        raise DependencyError(
            "缺少 RapidOCR：pip install 'lms2notes[ocr]'"
        ) from exc
    return RapidOCR()


def recognize_frames(
    frames: Sequence[Path],
    settings: Settings,
    *,
    progress: Optional[Callable[[int, int], None]] = None,
) -> List[Dict[str, object]]:
    """对每张帧做 OCR，返回 [{idx, file, lines}, ...]。"""
    engine = _engine()
    results: List[Dict[str, object]] = []
    for i, frame in enumerate(frames):
        lines: List[str] = []
        try:
            image = read_image_color(frame)
            if image is not None:
                raw, _ = engine(image)
                for item in raw or []:
                    text = str(item[1] or "").strip()
                    try:
                        score = float(item[2])
                    except (TypeError, ValueError, IndexError):
                        score = 1.0
                    if text and score >= settings.ocr_min_confidence:
                        lines.append(text)
        except Exception as exc:  # noqa: BLE001
            log.warning("OCR 失败（%s）：%s", frame.name, exc)
        results.append({"idx": i, "file": frame.name, "lines": lines})
        if progress:
            progress(i + 1, len(frames))
    return results
