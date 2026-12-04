"""v0.1.4 补充测试：提纲提炼（用真实对照稿片段）。"""

from __future__ import annotations

from lms2notes.outline import build_outline, looks_like_heading, parse_aligned, render_outline

SAMPLE = """# 第10讲 · PPT 对照

> 说明行

## 幻灯片 1（00:00:00 – 00:00:40）

**PPT 文字**

- 第一章 绪论
- 1.1 什么是人工智能
- 定义：让机器表现出智能行为

**老师讲解**

- `00:00:01` 这一页讲绪论。

## 幻灯片 2（00:00:40 – 00:01:20）

**PPT 文字**

- 第二章 搜索算法
- 2.1 状态空间表示

**老师讲解**

- `00:00:41` 搜索是核心。

## 幻灯片 3（00:01:20 – 00:02:00）

**PPT 文字**

- 第二章 搜索算法
- 2.2 宽度优先搜索

**老师讲解**

- `00:01:21` BFS 用队列。
"""


def test_parse_aligned_extracts_title_and_blocks() -> None:
    title, blocks = parse_aligned(SAMPLE)
    assert title == "第10讲"
    assert [b.index for b in blocks] == [1, 2, 3]
    assert blocks[0].lines[0] == "第一章 绪论"
    assert blocks[0].start_text == "00:00:00"


def test_build_outline_merges_same_heading() -> None:
    _, blocks = parse_aligned(SAMPLE)
    entries = build_outline(blocks)
    assert [e.heading for e in entries] == ["第一章 绪论", "第二章 搜索算法"]
    # 第 2、3 页标题相同 → 合并成一条，页码范围 2–3
    assert entries[1].slides == [2, 3]
    assert entries[1].page_text == "第 2–3 页"
    assert entries[1].start_text == "00:00:40"


def test_looks_like_heading_rules() -> None:
    assert looks_like_heading("第二章 搜索算法")
    assert not looks_like_heading("定义：让机器表现出智能行为。")   # 句号结尾
    assert not looks_like_heading("1.1")                          # 太短/纯编号
    assert not looks_like_heading("这一行其实非常非常长" * 5)          # 太长


def test_render_outline_has_table_and_sections() -> None:
    _, blocks = parse_aligned(SAMPLE)
    text = render_outline("第10讲", build_outline(blocks), source="x.md")
    assert "| # | 章节 | 页码 | 起始时间 |" in text
    assert "| 1 | 第一章 绪论 | 第 1 页 | 00:00:00 |" in text
    assert "### 2. 第二章 搜索算法" in text


def test_outline_from_file_roundtrip(tmp_path) -> None:
    from lms2notes.outline import outline_for

    md = tmp_path / "20261120_1010_PPT对照.md"
    md.write_text(SAMPLE, encoding="utf-8")
    target = outline_for(md)
    assert target.name == "20261120_1010_提纲.md"
    assert "第一章 绪论" in target.read_text(encoding="utf-8")
