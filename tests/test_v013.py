"""v0.1.3 新增能力的回归测试：分层输出、稳定帧去重、轨道校验、DPAPI 存储。"""

from __future__ import annotations

import json
import sys

import pytest

from lms2notes import layout
from lms2notes.cli import _already_done, build_parser, make_settings
from lms2notes.config import Settings
from lms2notes.models import Lesson


# ---------------------------------------------------------------- A. 分层输出
def test_lesson_dir_name() -> None:
    assert layout.lesson_dir_name(3, "20260923_1940") == "第03讲_20260923_1940"
    assert layout.lesson_dir_name(None, "20260923_1940", "某课") == "20260923_1940_某课"


def test_safe_name_strips_illegal_chars() -> None:
    assert layout.safe_name('a/b:c*?"<>|d') == "a_b_c_d"
    assert layout.safe_name("   ") == "untitled"


@pytest.mark.parametrize("mode,expected", [
    ("flat", ""),
    ("lesson", "第02讲_20261101_1910"),
    ("course", "课程A/第02讲_20261101_1910"),
])
def test_resolve_out_dir(tmp_path, mode, expected) -> None:
    got = layout.resolve_out_dir(tmp_path, mode, course="课程A", index=2,
                                 slug="20261101_1910", title="标题")
    assert got == (tmp_path / expected if expected else tmp_path)


def test_resolve_out_dir_rejects_unknown() -> None:
    with pytest.raises(ValueError):
        layout.resolve_out_dir(__import__("pathlib").Path("x"), "nope")


def test_course_root(tmp_path) -> None:
    assert layout.course_root(tmp_path, "course", "C1") == tmp_path / "C1"
    assert layout.course_root(tmp_path, "lesson", "C1") == tmp_path


def test_write_index_links_and_order(tmp_path) -> None:
    lesson_a = tmp_path / "C1" / "第01讲_x" / "a_PPT对照.md"
    lesson_b = tmp_path / "C1" / "第02讲_y" / "b_PPT对照.md"
    for p in (lesson_a, lesson_b):
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text("# x", encoding="utf-8")
    entries = [
        {"index": 2, "title": "第二讲", "aligned": str(lesson_b), "slides": 30, "sentences": 400},
        {"index": 1, "title": "第一讲", "aligned": str(lesson_a), "slides": 42, "sentences": 401},
    ]
    path = layout.write_index(tmp_path, entries, course="C1", layout="course")
    text = path.read_text(encoding="utf-8")
    assert path == tmp_path / "C1" / "INDEX.md"
    assert text.index("| 01 |") < text.index("| 02 |")          # 按讲次排序
    assert "第01讲_x/a_PPT对照.md" in text                      # 相对链接
    assert "| 42 | 401 |" in text


def test_already_done_respects_layout(tmp_path) -> None:
    lesson = Lesson(lesson_id=7, title="课 2026-11-01 19:10:00-20:00:00", index=2)
    settings = Settings(course_id=33644, layout="course", course_name="C1")
    assert not _already_done(tmp_path, lesson, settings)
    target = layout.resolve_out_dir(tmp_path, "course", course="C1", index=2,
                                    slug="20261101_1910", title=lesson.title)
    target.mkdir(parents=True, exist_ok=True)
    (target / "20261101_1910_PPT对照.md").write_text("x", encoding="utf-8")
    assert _already_done(tmp_path, lesson, settings)


def test_cli_layout_options(tmp_path) -> None:
    args = build_parser().parse_args([
        "--home", str(tmp_path), "--course", "1", "--layout", "course",
        "--course-name", "生物信息学", "--min-stable-frames", "3", "--no-verify-tracks", "list",
    ])
    settings = make_settings(args)
    assert settings.layout == "course"
    assert settings.course_name == "生物信息学"
    assert settings.min_stable_frames == 3
    assert settings.verify_tracks is False


# ---------------------------------------------------------------- B. 稳定帧去重
def _bits(*ones) -> list:
    base = [0] * 32
    for i in ones:
        base[i] = 1
    return base


def test_select_keyframes_drops_flicker() -> None:
    """A → B(1 帧) → A 是抖动（鼠标/动画），应丢弃。"""
    from lms2notes.media import select_keyframes

    page1 = _bits(1, 2, 3)
    flicker = _bits(20, 21, 22)
    hashes = [page1, page1, flicker, page1, page1]
    assert select_keyframes(hashes, threshold=6, min_stable=2) == [0]


def test_select_keyframes_keeps_brief_real_page() -> None:
    """A → B(1 帧) → C：B 是快速翻过的真实页，必须保留。"""
    from lms2notes.media import select_keyframes

    page1 = _bits(1, 2, 3)
    brief = _bits(20, 21, 22)
    page3 = _bits(30, 31, 5)
    hashes = [page1, page1, brief, page3, page3]
    assert select_keyframes(hashes, threshold=6, min_stable=2) == [0, 2, 3]


def test_select_keyframes_keeps_revisit() -> None:
    """老师翻回上一页：允许记为新页（新的一段讲解）。"""
    from lms2notes.media import select_keyframes

    page1 = _bits(1, 2, 3)
    page2 = _bits(20, 21, 22)
    hashes = [page1, page1, page2, page2, page1, page1]
    assert select_keyframes(hashes, threshold=6, min_stable=2) == [0, 2, 4]


def test_select_keyframes_first_frame_always_kept() -> None:
    from lms2notes.media import select_keyframes

    page = _bits(5, 6)
    assert select_keyframes([page, page, page], 6, 1) == [0]


# ---------------------------------------------------------------- C. 轨道校验
def test_is_slide_like_on_bright_and_dark_images() -> None:
    np = pytest.importorskip("numpy")
    from lms2notes.trackcheck import is_slide_like

    slides = np.full((200, 320), 235, dtype=np.uint8)   # 白底
    slides[80:120, 60:260] = 30                        # 深色文字块
    camera = np.full((200, 320), 70, dtype=np.uint8)    # 教室画面偏暗
    assert is_slide_like(slides) is True
    assert is_slide_like(camera) is False


def test_analyse_image_reports_white_ratio() -> None:
    np = pytest.importorskip("numpy")
    from lms2notes.trackcheck import analyse_image

    img = np.full((100, 100), 250, dtype=np.uint8)
    white, mean = analyse_image(img)
    assert white > 0.9 and mean > 200


# ---------------------------------------------------------------- D. 登录态加密
def test_seal_unseal_roundtrip(tmp_path) -> None:
    from lms2notes.auth import secure

    raw = json.dumps([{"name": "session", "value": "abc"}]).encode()
    sealed = secure.seal(raw)
    if secure.dpapi_available():
        assert secure.is_encrypted(sealed)
        assert secure.unseal(sealed) == raw
        assert b"session" not in sealed  # 明文不应泄漏
    else:
        assert sealed == raw


def test_write_private_and_read_back(tmp_path) -> None:
    from lms2notes.auth import secure

    path = tmp_path / "cookies.json"
    secure.write_private(path, b'[{"name":"x"}]')
    assert secure.read_private(path) == b'[{"name":"x"}]'


def test_save_load_cookies_through_secure_layer(tmp_path) -> None:
    from lms2notes.auth.cookies import load_cookies, save_cookies

    path = tmp_path / "cookies.json"
    save_cookies([{"name": "session", "value": "v", "domain": "lms.xjtu.edu.cn"}], path)
    back = load_cookies(path)
    assert back[0]["name"] == "session"


def test_plaintext_cookie_file_still_readable(tmp_path) -> None:
    from lms2notes.auth.cookies import load_cookies

    path = tmp_path / "old.json"
    path.write_text(json.dumps([{"name": "session", "value": "v"}]), encoding="utf-8")
    assert load_cookies(path)[0]["value"] == "v"


def test_describe_marks_plaintext(tmp_path) -> None:
    from lms2notes.auth.secure import describe

    path = tmp_path / "c.json"
    path.write_bytes(b"[]")
    assert "明文" in describe(path)


@pytest.mark.skipif(sys.platform != "win32", reason="DPAPI 仅 Windows")
def test_dpapi_ciphertext_differs_from_plaintext(tmp_path) -> None:
    from lms2notes.auth import secure

    data = b"secret-payload"
    assert secure.protect(data) != data
