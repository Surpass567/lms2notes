"""LMS/RMS 响应解析的单元测试（用真实结构的脱敏快照）。"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from lms2notes.errors import ProviderError
from lms2notes.providers.xjtu import (
    classify_track,
    parse_activities,
    parse_capture,
    parse_player_url,
    pick_screen_tracks,
)

FIXTURES = Path(__file__).parent / "fixtures"


def load(name: str) -> dict:
    return json.loads((FIXTURES / name).read_text(encoding="utf-8"))


def test_parse_activities_only_lessons_sorted_and_numbered() -> None:
    lessons = parse_activities(load("activities.json"))
    assert [l.lesson_id for l in lessons] == [2001, 2002]
    assert [l.index for l in lessons] == [1, 2]
    assert lessons[0].start_time == "2026-09-16T19:40:00"


def test_parse_activities_tolerates_bad_payload() -> None:
    with pytest.raises(ProviderError):
        parse_activities(["not", "a", "dict"])
    assert parse_activities({}) == []


def test_parse_player_url_extracts_capture_and_token() -> None:
    payload = {
        "url": "https://rms.example/embed/lms/lesson-activity/abc123/detail?token=jwt.token.sig&dep_id=1"
    }
    capture, jwt = parse_player_url(payload)
    assert capture == "abc123"
    assert jwt == "jwt.token.sig"


def test_parse_player_url_missing_url() -> None:
    with pytest.raises(ProviderError):
        parse_player_url({})


def test_parse_capture_two_tracks() -> None:
    tracks = parse_capture(load("capture.json"))
    assert len(tracks) == 2
    kinds = {t.kind for t in tracks}
    assert kinds == {"teacher", "screen"}
    screen = pick_screen_tracks(tracks)[0]
    assert screen.kind == "screen"
    assert screen.filename == "2-53406-202609301930-202609302030.mp4"
    assert screen.size_gb == pytest.approx(0.326, abs=0.01)


def test_parse_capture_empty_raises() -> None:
    with pytest.raises(ProviderError):
        parse_capture({"data": {"lesson_videos": []}})


@pytest.mark.parametrize("filename,label,best,expected", [
    ("0-x.mp4", "INSTRUCTOR", False, "teacher"),
    ("2-x.mp4", "ENCODER", False, "screen"),
    ("9-x.mp4", "OTHER", True, "screen"),
    ("9-x.mp4", "OTHER", False, "teacher"),
])
def test_classify_track(filename: str, label: str, best: bool, expected: str) -> None:
    assert classify_track(filename, label, best) == expected
