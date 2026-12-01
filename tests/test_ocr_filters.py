"""OCR 噪声过滤的单元测试（这些规则都是从真实课堂录像里提炼的）。"""

from __future__ import annotations

from lms2notes.ocr import clean_slide_lines, is_slide_text


def test_clean_removes_recording_timestamp() -> None:
    lines = ["2000-01-18 07:02:09", "07:02", "Single nucleotide polymorphism", "1234567890"]
    assert clean_slide_lines(lines) == ["Single nucleotide polymorphism"]


def test_clean_removes_room_watermark_variants() -> None:
    lines = ["楼C-406-V", "主楼C-406-V", "主楼-406-V", "主楼0-406-V", "主楼G-406-V"]
    assert clean_slide_lines(lines) == []


def test_clean_keeps_meaningful_numbers() -> None:
    lines = ["10%", "1.5%", "第 3 步：建库", "A(20)"]
    assert clean_slide_lines(lines) == lines


def test_clean_drops_digit_heavy_lines() -> None:
    assert clean_slide_lines(["12345678"]) == []
    assert clean_slide_lines(["30726174"]) == []


def test_is_slide_text_rejects_desktop() -> None:
    assert not is_slide_text(["此电脑", "回收站", "主文件夹"])
    assert is_slide_text(["中心法则：DNA → RNA → 蛋白质"])


def test_is_slide_text_empty() -> None:
    assert not is_slide_text([])
