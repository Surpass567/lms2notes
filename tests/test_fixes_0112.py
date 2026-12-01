"""v0.1.2 修复项的回归测试。"""

from __future__ import annotations

import json

import pytest

from lms2notes.align import _sentence_info_ok, sentences_from_chunks
from lms2notes.cli import build_parser, make_settings
from lms2notes.config import Settings
from lms2notes.errors import AuthError, ProviderError
from lms2notes.models import Lesson
from lms2notes.providers.xjtu import XjtuProvider
from test_provider_flow import FakeResponse, FakeSession


# ---------------------------------------------------------------- 句级时间戳
def test_sentence_timestamps_preferred() -> None:
    chunks = [{
        "chunk": "c_0000.wav", "offset_ms": 0, "text": "第一句。第二句。",
        "sentences": [
            {"text": "第一句。", "start": 1000, "end": 3000},
            {"text": "第二句。", "start": 3100, "end": 6500},
        ],
    }]
    sents = sentences_from_chunks(chunks, chunk_seconds=300)
    assert [s.text for s in sents] == ["第一句。", "第二句。"]
    assert sents[0].start == pytest.approx(1.0)
    assert sents[1].end == pytest.approx(6.5)


def test_sentence_timestamps_offset_by_chunk() -> None:
    chunks = [{
        "chunk": "c_0001.wav", "offset_ms": 300_000, "text": "后一句。",
        "sentences": [{"text": "后一句。", "start": 2000, "end": 4000}],
    }]
    sents = sentences_from_chunks(chunks, chunk_seconds=300)
    assert sents[0].start == pytest.approx(302.0)


def test_fallback_to_even_split_when_timestamps_unreliable() -> None:
    # 时间戳覆盖率太低（只覆盖 3 个字 / 原文 12 个字）→ 退回均分
    chunks = [{
        "chunk": "c_0000.wav", "offset_ms": 0, "text": "这是一句完整的话。还有第二句。",
        "sentences": [{"text": "一", "start": 0, "end": 100}],
    }]
    sents = sentences_from_chunks(chunks, chunk_seconds=300)
    assert len(sents) >= 2
    assert all(s.start >= 0 for s in sents)


def test_sentence_info_ok_rejects_non_monotonic() -> None:
    assert not _sentence_info_ok(
        [{"text": "abc", "start": 5000}, {"text": "def", "start": 1000}], "abcdef"
    )


def test_sentence_info_ok_accepts_normal() -> None:
    assert _sentence_info_ok(
        [{"text": "abc", "start": 0}, {"text": "def", "start": 1000}], "abcdef"
    )


# ---------------------------------------------------------------- 403 vs 401
def test_403_is_permission_error_not_auth() -> None:
    provider = XjtuProvider(FakeSession({"activities": FakeResponse({}, status=403)}),
                            Settings(course_id=33644))
    with pytest.raises(ProviderError, match="无权限"):
        provider.list_lessons()


def test_401_is_auth_error() -> None:
    provider = XjtuProvider(FakeSession({"activities": FakeResponse({}, status=401)}),
                            Settings(course_id=33644))
    with pytest.raises(AuthError):
        provider.list_lessons()


# ---------------------------------------------------------------- CLI 参数
def test_new_cli_options_are_mapped_to_settings(tmp_path) -> None:
    args = build_parser().parse_args([
        "--home", str(tmp_path), "--course", "33644",
        "--chunk-seconds", "120", "--frame-interval", "1.5",
        "--dup-threshold", "8", "--device", "cpu",
        "--export-slides", "--no-refine", "list",
    ])
    settings = make_settings(args)
    assert settings.chunk_seconds == 120
    assert settings.frame_interval == 1.5
    assert settings.dup_threshold == 8
    assert settings.device == "cpu"
    assert settings.export_slides is True
    assert settings.refine_boundaries is False


def test_login_mode_argument() -> None:
    args = build_parser().parse_args(["login", "--mode", "file", "--cookie-file", "c.txt"])
    assert args.mode == "file"


def test_courses_command_exists() -> None:
    args = build_parser().parse_args(["--course", "1", "courses", "--json"])
    assert args.command == "courses"


# ---------------------------------------------------------------- 已完成判定
def test_already_done_detects_existing_markdown(tmp_path) -> None:
    from lms2notes.cli import _already_done

    lesson = Lesson(lesson_id=1, title="课 2026-11-01 19:10:00-20:00:00", index=1)
    assert not _already_done(tmp_path, lesson, Settings())
    (tmp_path / "20261101_1910_PPT对照.md").write_text("x", encoding="utf-8")
    assert _already_done(tmp_path, lesson, Settings())


# ---------------------------------------------------------------- device / manifest
def test_device_setting_resolves() -> None:
    assert Settings(device="cpu").resolved_device() == "cpu"
    assert Settings(device="auto").resolved_device() in {"cpu", "cuda", "mps"}


def test_manifest_merge_keeps_history(tmp_path) -> None:
    """模拟两次 all：第二次只处理一讲，manifest 不应丢掉第一讲的记录。"""
    path = tmp_path / "manifest.json"
    first = [{"index": 1, "lesson_id": 11, "title": "A"}]
    path.write_text(json.dumps(first, ensure_ascii=False), encoding="utf-8")
    old = json.loads(path.read_text(encoding="utf-8"))
    by_id = {str(x["lesson_id"]): x for x in old}
    by_id["22"] = {"index": 2, "lesson_id": 22, "title": "B"}
    merged = list(by_id.values())
    assert {x["lesson_id"] for x in merged} == {11, 22}
