"""Provider 端到端流程测试：用假 session 走完 list → resolve，全程不联网。"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from lms2notes.config import Settings
from lms2notes.errors import AuthError
from lms2notes.models import Lesson
from lms2notes.providers.xjtu import XjtuProvider, pick_screen_tracks

FIXTURES = Path(__file__).parent / "fixtures"


class FakeResponse:
    def __init__(self, payload: dict, status: int = 200, url: str = "https://lms.example/api"):
        self._payload = payload
        self.status_code = status
        self.url = url
        self.text = json.dumps(payload, ensure_ascii=False)

    def json(self) -> dict:
        return self._payload


class FakeSession:
    """按 URL 关键字返回预置响应，并记录调用顺序。"""

    def __init__(self, routes):
        self.routes = routes
        self.calls = []

    def get(self, url, params=None, headers=None):
        self.calls.append((url, dict(params or {}), dict(headers or {})))
        for key, resp in self.routes.items():
            if key in url:
                return resp
        raise AssertionError(f"未预置的 URL：{url}")


def load(name: str) -> dict:
    return json.loads((FIXTURES / name).read_text(encoding="utf-8"))


def make_provider(routes) -> tuple[XjtuProvider, FakeSession]:
    session = FakeSession(routes)
    settings = Settings(course_id=33644)
    return XjtuProvider(session, settings), session


def test_list_lessons_uses_activities_endpoint() -> None:
    provider, session = make_provider({"activities": FakeResponse(load("activities.json"))})
    lessons = provider.list_lessons()
    assert [lesson.index for lesson in lessons] == [1, 2]
    url, params, _headers = session.calls[0]
    assert url.endswith("/api/courses/33644/activities")
    assert params["sub_course_id"] == 0


def test_list_lessons_without_course_id_is_an_error() -> None:
    from lms2notes.errors import ProviderError

    provider = XjtuProvider(FakeSession({}), Settings(course_id=0))
    with pytest.raises(ProviderError, match="课程 ID"):
        provider.list_lessons()


def test_resolve_full_chain() -> None:
    routes = {
        "player-url": FakeResponse(
            {"url": "https://rms.example/embed/lms/lesson-activity/cap-1/detail?token=aaa.bbb.ccc"}
        ),
        "embed-token": FakeResponse({"data": "rms-token"}),
        "captures/cap-1": FakeResponse(load("capture.json")),
    }
    provider, session = make_provider(routes)
    lesson = Lesson(lesson_id=2001, title="t", index=1)
    tracks = provider.resolve(lesson)

    assert lesson.capture_id == "cap-1"
    assert {t.kind for t in tracks} == {"teacher", "screen"}
    assert pick_screen_tracks(tracks)[0].filename.startswith("2-")

    # 关键点：captures 请求必须带 Bearer token
    bearer = [h.get("Authorization") for _u, _p, h in session.calls]
    assert "Bearer rms-token" in bearer


def test_http_401_raises_auth_error() -> None:
    provider, _ = make_provider({"activities": FakeResponse({}, status=401)})
    with pytest.raises(AuthError):
        provider.list_lessons()


def test_http_500_raises_provider_error() -> None:
    from lms2notes.errors import ProviderError

    provider, _ = make_provider({"activities": FakeResponse({}, status=500)})
    with pytest.raises(ProviderError):
        provider.list_lessons()
