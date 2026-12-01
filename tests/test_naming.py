"""命名与参数解析的单元测试。"""

from __future__ import annotations

import pytest

from lms2notes.cli import parse_indices
from lms2notes.download import lesson_slug, track_filename
from lms2notes.models import Lesson, Track


def test_lesson_slug_from_title() -> None:
    lesson = Lesson(lesson_id=1, title="生物信息学与生物信息管理 主楼C-406 2026-11-01 19:10:00-20:00:00")
    assert lesson_slug(lesson) == "20261101_1910"


def test_lesson_slug_fallback() -> None:
    assert lesson_slug(Lesson(lesson_id=42, title="没有日期的标题")) == "lesson42"


def test_track_filename_uses_kind() -> None:
    lesson = Lesson(lesson_id=1, title="课 2026-11-01 19:10:00-20:00:00")
    track = Track(label="ENCODER", filename="2-53406-x.mp4", size=1, url="u", kind="screen")
    assert track_filename(lesson, track) == "20261101_1910_screen.mp4"


@pytest.mark.parametrize("spec,expected", [
    (None, None),
    ("", None),
    ("1", [1]),
    ("1,3-5", [1, 3, 4, 5]),
    ("5,5,2", [2, 5]),
    ("1，2", [1, 2]),
    ("abc", None),
])
def test_parse_indices(spec, expected) -> None:
    assert parse_indices(spec) == expected
