"""PPT 对照核心逻辑的单元测试。"""

from __future__ import annotations

from lms2notes.align import (
    assign_sentences,
    build_slides,
    coverage,
    sentences_from_chunks,
    slide_windows,
    split_sentences,
)
from lms2notes.models import Sentence, Slide


def test_split_sentences_by_strong_punctuation() -> None:
    text = "第一句。第二句！第三句？"
    assert split_sentences(text) == ["第一句。", "第二句！", "第三句？"]


def test_split_sentences_breaks_long_sentence() -> None:
    text = "这是一个很长的句子，" * 8
    pieces = split_sentences(text, max_len=20)
    assert len(pieces) > 1
    assert all(len(p) <= 24 for p in pieces)


def test_split_sentences_empty() -> None:
    assert split_sentences("   ") == []


def test_sentences_from_chunks_offsets_and_order() -> None:
    chunks = [
        {"chunk": "c_0000.wav", "offset_ms": 0, "text": "甲。乙。"},
        {"chunk": "c_0001.wav", "offset_ms": 300_000, "text": "丙。"},
    ]
    sents = sentences_from_chunks(chunks, chunk_seconds=300)
    assert [s.text for s in sents] == ["甲。", "乙。", "丙。"]
    assert sents[0].start == 0.0
    assert sents[1].start > 0.0
    assert sents[-1].start >= 300.0
    assert sents == sorted(sents, key=lambda s: s.start)


def test_sentences_from_chunks_skips_empty() -> None:
    assert sentences_from_chunks([{"chunk": "c", "offset_ms": 0, "text": "  "}]) == []


def test_slide_windows() -> None:
    slides = [Slide(index=1, start=0.0), Slide(index=2, start=30.0), Slide(index=3, start=90.0)]
    windows = slide_windows(slides, total_end=120.0)
    assert windows[0] == (0.0, 30.0)
    assert windows[1] == (30.0, 90.0)
    assert windows[2] == (90.0, 120.0)


def test_slide_windows_last_page_falls_back_to_start() -> None:
    slides = [Slide(index=1, start=100.0)]
    assert slide_windows(slides, total_end=50.0) == [(100.0, 100.0)]


def test_assign_sentences_by_overlap() -> None:
    slides = [Slide(index=1, start=0.0), Slide(index=2, start=60.0)]
    sents = [
        Sentence(0.0, 10.0, "第一页的话。"),
        Sentence(58.0, 70.0, "跨页但主要落在第二页。"),  # 重叠 2s vs 10s → 第二页
        Sentence(70.0, 80.0, "第二页的话。"),
    ]
    segs = assign_sentences(slides, sents, total_end=100.0)
    assert [s.text for s in segs[0].sentences] == ["第一页的话。"]
    assert [s.text for s in segs[1].sentences] == ["跨页但主要落在第二页。", "第二页的话。"]
    assert segs[1].end == 100.0


def test_assign_sentences_tie_goes_to_earlier_slide() -> None:
    """正好骑在翻页点上：归前一页，行为可预测。"""
    slides = [Slide(index=1, start=0.0), Slide(index=2, start=60.0)]
    segs = assign_sentences(slides, [Sentence(55.0, 65.0, "正好跨页。")], total_end=100.0)
    assert [s.text for s in segs[0].sentences] == ["正好跨页。"]
    assert segs[1].sentences == []


def test_assign_sentences_orphan_attaches_nearest() -> None:
    slides = [Slide(index=1, start=100.0), Slide(index=2, start=200.0)]
    sents = [Sentence(0.0, 5.0, "幻灯片出现前说的话。")]
    segs = assign_sentences(slides, sents)
    assert len(segs) == 2
    assert segs[0].sentences and segs[0].note


def test_assign_sentences_no_slides() -> None:
    assert assign_sentences([], [Sentence(0, 1, "x")]) == []


def test_coverage_ratio() -> None:
    slides = [Slide(index=1, start=0.0), Slide(index=2, start=60.0)]
    segs = assign_sentences(slides, [Sentence(0, 5, "只有第一页有话说。")], total_end=120.0)
    stats = coverage(segs)
    assert stats["slides"] == 2.0
    assert 0.4 < stats["with_speech"] < 0.6
    assert 50 < stats["avg_duration"] < 70


def test_build_slides_filters_and_cleans() -> None:
    ocr_results = [
        {"idx": 0, "lines": ["此电脑", "回收站"]},                     # 桌面画面 → 丢弃
        {"idx": 2, "lines": ["2000-01-18 07:02:09", "DNA 复制", "楼C-406-V"]},
    ]
    slides = build_slides(
        ocr_results, [0, 2], frame_interval=5.0,
        clean=lambda ls: [x for x in ls if "楼C" not in x and not x.startswith("2000")],
        is_slide=lambda ls: not ({"此电脑", "回收站"} <= set(ls)),
    )
    assert len(slides) == 1
    assert slides[0].index == 1
    assert slides[0].start == 10.0
    assert slides[0].lines == ["DNA 复制"]
