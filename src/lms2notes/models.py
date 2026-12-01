"""共享数据模型（全部为纯数据，便于单元测试）。"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import List, Optional


@dataclass
class Lesson:
    """一条回放课（LMS 上 type=lesson 的活动）。"""

    lesson_id: int
    title: str
    start_time: Optional[str] = None  # ISO 字符串，仅用于排序与展示
    index: int = 0  # 1 起的序号（按时间排序后重新编号）
    capture_id: Optional[str] = None  # RMS 侧的 capture id

    @property
    def display(self) -> str:
        return f"[{self.index:02d}] {self.title}"


@dataclass
class Track:
    """一节课里的一条音视频轨。"""

    label: str  # INSTRUCTOR（教室画面）/ ENCODER（电脑画面，即 PPT 轨）
    filename: str
    size: int
    url: str  # S3 预签名地址
    kind: str  # teacher | screen

    @property
    def size_gb(self) -> float:
        return self.size / 1024 ** 3


@dataclass
class Slide:
    """一页幻灯片（由抽帧 + 去重得到）。"""

    index: int  # 1 起
    start: float  # 出现时刻（秒）
    lines: List[str] = field(default_factory=list)


@dataclass
class Sentence:
    """一句讲稿。"""

    start: float  # 起（秒）
    end: float  # 止（秒）
    text: str

    def __post_init__(self) -> None:
        if self.end < self.start:
            self.end = self.start


@dataclass
class SlideSegment:
    """PPT 对照的产物：一页幻灯片 + 它停留期间说的话。"""

    slide: Slide
    end: float
    sentences: List[Sentence] = field(default_factory=list)
    note: str = ""

    @property
    def duration(self) -> float:
        return max(0.0, self.end - self.slide.start)
