"""Markdown 渲染的单元测试。"""

from __future__ import annotations

from lms2notes.models import Sentence, Slide, SlideSegment
from lms2notes.render import fmt_ts, render_aligned, render_transcript, write_outputs


def make_segments():
    s1 = SlideSegment(slide=Slide(index=1, start=0.0, lines=["中心法则"]), end=60.0)
    s1.sentences.append(Sentence(5.0, 9.0, "先讲中心法则。"))
    s2 = SlideSegment(slide=Slide(index=2, start=60.0, lines=[]), end=120.0)
    return [s1, s2]


def test_fmt_ts() -> None:
    assert fmt_ts(0) == "00:00:00"
    assert fmt_ts(61.6) == "00:01:02"
    assert fmt_ts(3661) == "01:01:01"


def test_render_aligned_structure() -> None:
    md = render_aligned("第01讲", make_segments(), meta={"讲次": "第01讲"})
    assert md.startswith("# 第01讲 · PPT 对照")
    assert "## 幻灯片 1（00:00:00 – 00:01:00）" in md
    assert "**PPT 文字**" in md
    assert "- 中心法则" in md
    assert "**老师讲解**" in md
    assert "`00:00:05` 先讲中心法则。" in md
    # 没有文字的页面给提示
    assert "没有识别到文字" in md
    assert "这段没有语音" in md


def test_render_transcript() -> None:
    md = render_transcript("第01讲", [Sentence(5.0, 9.0, "第一句。")])
    assert "# 第01讲 · 逐句讲稿" in md
    assert "`00:00:05` 第一句。" in md


def test_write_outputs(tmp_path) -> None:
    paths = write_outputs(tmp_path, "20261101_1910", "# a", "# b")
    assert paths["aligned"].exists()
    assert paths["transcript"].exists()
    assert paths["aligned"].name == "20261101_1910_PPT对照.md"
    assert paths["transcript"].read_text(encoding="utf-8") == "# b"
