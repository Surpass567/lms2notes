"""Provider 抽象：不同学校/平台只要实现这三个方法即可接入。"""

from __future__ import annotations

import abc
from typing import List

from ..models import Lesson, Track


class Provider(abc.ABC):
    """一门课的回放来源。"""

    name = "base"

    @abc.abstractmethod
    def list_lessons(self) -> List[Lesson]:
        """列出全部回放课（按时间升序，index 从 1 开始）。"""

    @abc.abstractmethod
    def resolve(self, lesson: Lesson) -> List[Track]:
        """把一节课解析成若干可下载的轨道（含预签名地址）。"""

    def describe_track(self, track: Track) -> str:
        kind = {"screen": "电脑画面(PPT)", "teacher": "教室画面"}.get(track.kind, track.kind)
        return f"{kind} · {track.filename} · {track.size_gb:.2f} GB"
