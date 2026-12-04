"""v0.1.4 回归测试：来自真实使用评审的修复项。"""

from __future__ import annotations

import json
import os
from pathlib import Path

import pytest

from lms2notes import layout  # noqa: F401  (保留以便后续断言使用)
from lms2notes.auth import headers as H
from lms2notes.config import Settings, home_candidates, resolve_home
from lms2notes.errors import ConfigError

# ---------------------------------------------------------------- P0-2 自定义请求头
BASH_CURL = """curl 'https://lms-new.xjtu.edu.cn/api/courses/33665/activities?sub_course_id=0' \\
  -H 'accept: application/json, text/plain, */*' \\
  -H 'accept-language: zh-CN,zh;q=0.9' \\
  -H 'x-session-id: V2-1-abcdef0123456789' \\
  -H 'user-agent: Mozilla/5.0' \\
  -b 'a=1; b=2'"""


def test_parse_bash_curl_headers() -> None:
    parsed = H.parse_curl(BASH_CURL)
    assert parsed["x-session-id"] == "V2-1-abcdef0123456789"
    assert parsed["accept"] == "application/json, text/plain, */*"
    assert "user-agent" not in parsed  # 交给 requests 自己算


def test_parse_cmd_curl_headers() -> None:
    text = 'curl "https://lms-new.xjtu.edu.cn/x" -H "x-session-id: V2-1-zzz" -H "accept: */*"'
    assert H.parse_curl(text) == {"x-session-id": "V2-1-zzz", "accept": "*/*"}


def test_parse_powershell_headers() -> None:
    text = 'Invoke-WebRequest -Uri "https://x/y" -Headers @{"x-session-id"="V2-1-ps"}'
    assert H.parse_curl(text) == {"x-session-id": "V2-1-ps"}


def test_parse_plain_header_lines() -> None:
    text = "x-session-id: V2-1-plain\naccept: application/json"
    assert H.parse_curl(text) == {"x-session-id": "V2-1-plain", "accept": "application/json"}


def test_parse_cookie_string_and_url() -> None:
    assert H.parse_cookie_string(BASH_CURL) == [
        {"name": "a", "value": "1"},
        {"name": "b", "value": "2"},
    ]
    assert H.find_url(BASH_CURL).startswith("https://lms-new.xjtu.edu.cn/api/courses/33665")


def test_cli_header_pairs_and_validation() -> None:
    assert H.from_cli_args(["x-session-id: abc", "Accept: */*"]) == {
        "x-session-id": "abc",
        "accept": "*/*",
    }
    with pytest.raises(ValueError):
        H.from_cli_args(["oops"])


def test_headers_saved_encrypted_and_reloaded(tmp_path) -> None:
    path = tmp_path / "headers.json"
    src = {"x-session-id": "V2-1-secret"}
    H.save(path, src)
    assert H.load(path) == src
    blob = path.read_bytes()
    from lms2notes.auth import secure

    if secure.dpapi_available():
        assert b"V2-1-secret" not in blob  # 不应明文落盘


# ---------------------------------------------------------------- P0-1 / P2-7 目录
def test_home_candidates_include_fallback() -> None:
    cands = home_candidates()
    assert cands[0].name == ".lms2notes"
    assert len(cands) >= 2  # 至少还有一个回退位置


def test_explicit_home_is_respected(tmp_path) -> None:
    resolved, skipped = resolve_home(tmp_path)
    assert resolved == tmp_path.resolve()
    assert skipped == []


def test_settings_load_uses_explicit_home(tmp_path) -> None:
    settings = Settings.load(home=tmp_path)
    assert settings.home == tmp_path.resolve()
    assert (tmp_path / "work").is_dir()


def test_unwritable_explicit_home_raises_config_error(tmp_path) -> None:
    # 用一个「文件」当目录：mkdir 必然失败，且 Windows/Linux 行为一致
    blocker = tmp_path / "not-a-dir"
    blocker.write_text("x", encoding="utf-8")
    with pytest.raises(ConfigError):
        Settings.load(home=blocker)


def test_inject_ffmpeg_path_adds_dir(tmp_path, monkeypatch) -> None:
    fake = tmp_path / "ffmpeg.exe"
    fake.write_bytes(b"stub")
    settings = Settings(ffmpeg=str(fake))
    monkeypatch.setenv("PATH", "C:/tmp")
    settings.inject_ffmpeg_path()
    assert str(tmp_path) in os.environ["PATH"].split(os.pathsep)


# ---------------------------------------------------------------- P2-5 日志/进度
def test_progress_printer_eta_and_json(capsys) -> None:
    from lms2notes.logging_utils import ProgressPrinter

    printer = ProgressPrinter(json_mode=True)
    printer("OCR", 0.5, "40/80 页")
    out = json.loads(capsys.readouterr().out.strip())
    assert out == {"stage": "OCR", "ratio": 0.5, "info": "40/80 页"}


def test_non_tty_progress_is_throttled(capsys) -> None:
    from lms2notes.logging_utils import ProgressPrinter

    printer = ProgressPrinter(step=0.5)
    printer._is_tty = False
    for pct in range(0, 100, 1):
        printer("抽帧", pct / 100, "")
    lines = [x for x in capsys.readouterr().out.splitlines() if x.strip()]
    assert len(lines) <= 4  # 只在 0/50/100 附近输出


# ---------------------------------------------------------------- P3-12 短页合并
def test_merge_short_slides() -> None:
    from lms2notes.models import Slide

    slides = [
        Slide(index=1, start=0.0, lines=["一"]),
        Slide(index=2, start=100.0, lines=["二"]),
        Slide(index=3, start=101.0, lines=["三"]),  # 只停 1 秒
    ]
    merged = list(slides)
    # 直接验证合并函数
    from lms2notes.align import merge_short_slides

    out = merge_short_slides(merged, min_duration=5.0, video_end=200.0)
    assert len(out) == 2
    assert out[0].start == 0.0


def test_merge_short_first_slide_keeps_one() -> None:
    from lms2notes.align import merge_short_slides
    from lms2notes.models import Slide

    slides = [Slide(index=1, start=0.0, lines=["a"]),
              Slide(index=2, start=2.0, lines=["b"])]
    out = merge_short_slides(slides, min_duration=10.0, video_end=200.0)
    assert len(out) == 1


# ---------------------------------------------------------------- P3-10 选讲
def test_select_lessons_by_date_and_match() -> None:
    from lms2notes.cli import _select_by_filters
    from lms2notes.models import Lesson

    lessons = [
        Lesson(lesson_id=1, title="人工智能 西二东-301 2026-11-13 10:10:00-11:00:00", index=1),
        Lesson(lesson_id=2, title="人工智能 西二东-301 2026-11-20 10:10:00-11:00:00", index=2),
        Lesson(lesson_id=3, title="人工智能 实验课 2026-11-20 14:00:00-15:00:00", index=3),
    ]
    assert [x.index for x in _select_by_filters(lessons, date="2026-11-20")] == [2, 3]
    assert [x.index for x in _select_by_filters(lessons, match="实验")] == [3]
    assert [x.index for x in _select_by_filters(lessons, date_from="2026-11-15")] == [2, 3]
    assert [x.index for x in _select_by_filters(lessons, date_to="2026-11-13")] == [1]
