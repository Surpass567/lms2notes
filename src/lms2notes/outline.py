"""从「PPT 对照稿」提炼课程提纲。

对照稿是逐页流水（一页一段），复习时更需要「按标题去重的章节目录」：
老师常常一页讲很久、连续几页同一个标题，或者一页只是过渡。

做法很轻：读对照稿 Markdown → 每页取**第一行有意义的 PPT 文字**当标题 →
连续同标题的页合并成一个条目 → 输出带页码与起始时间的提纲。
没有标题的页退化为「第 N 页起」条目，仍按时间顺序。
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import List, Optional, Sequence

SLIDE_HEAD = re.compile(r"^##\s*幻灯片\s*(\d+)[（(]([^）)]*)[）)]")
BULLET = re.compile(r"^[-*]\s+(.*)$")
TS_HEAD = re.compile(r"^##\s*第\s*(\d+)\s*页")

#: 不像标题的行：太长、以标点结尾、纯符号
_BAD_TAIL = "。，、；：,.;:!?？！"


@dataclass
class SlideBlock:
    """对照稿里的一页。"""

    index: int
    span: str
    lines: List[str] = field(default_factory=list)

    @property
    def start_text(self) -> str:
        return self.span.split("–")[0].strip() if "–" in self.span else self.span.strip()


@dataclass
class OutlineEntry:
    heading: str
    slides: List[int]
    start_text: str
    points: List[str] = field(default_factory=list)

    @property
    def page_text(self) -> str:
        if not self.slides:
            return ""
        if len(self.slides) == 1:
            return f"第 {self.slides[0]} 页"
        return f"第 {self.slides[0]}–{self.slides[-1]} 页"


def parse_aligned(text: str) -> tuple[str, List[SlideBlock]]:
    """解析对照稿：返回 (标题, 页块列表)。"""
    title = ""
    blocks: List[SlideBlock] = []
    current: Optional[SlideBlock] = None
    in_ppt = False
    in_talk = False
    for raw in text.splitlines():
        line = raw.rstrip()
        if line.startswith("# ") and not title:
            title = line[2:].replace("· PPT 对照", "").strip()
            continue
        match = SLIDE_HEAD.match(line) or TS_HEAD.match(line)
        if match:
            current = SlideBlock(index=int(match.group(1)), span=match.group(2) if match.groups()[1:] else "")
            blocks.append(current)
            in_ppt = in_talk = False
            continue
        if current is None:
            continue
        if line.startswith("**PPT 文字**"):
            in_ppt, in_talk = True, False
            continue
        if line.startswith("**老师讲解**"):
            in_ppt, in_talk = False, True
            continue
        if in_ppt:
            bullet = BULLET.match(line)
            if bullet:
                text_line = bullet.group(1).strip()
                if text_line and not text_line.startswith("_（"):
                    current.lines.append(text_line)
        elif in_talk:
            continue
    return title, blocks


def looks_like_heading(line: str) -> bool:
    text = (line or "").strip()
    if not (2 <= len(text) <= 40):
        return False
    if text[-1] in _BAD_TAIL:
        return False
    return not re.fullmatch(r"[\W\d_]+", text)


def build_outline(blocks: Sequence[SlideBlock]) -> List[OutlineEntry]:
    """把页块聚合成提纲条目（连续同标题合并）。"""
    entries: List[OutlineEntry] = []
    for block in blocks:
        heading = next((line for line in block.lines if looks_like_heading(line)), "")
        if not heading:
            heading = f"第 {block.index} 页"
        points = [line for line in block.lines if line != heading][:4]
        if entries and entries[-1].heading == heading:
            last = entries[-1]
            last.slides.append(block.index)
            for point in points:
                if point not in last.points and len(last.points) < 8:
                    last.points.append(point)
            continue
        entries.append(OutlineEntry(heading=heading, slides=[block.index],
                                    start_text=block.start_text, points=points))
    return entries


def render_outline(title: str, entries: Sequence[OutlineEntry], *, source: str = "") -> str:
    out: List[str] = [f"# {title} · 课程提纲", ""]
    if source:
        out += [f"> 来源：`{source}`（由 lms2notes 从 PPT 对照稿自动提炼，请对照原稿核对）", ""]
    out += ["| # | 章节 | 页码 | 起始时间 |", "|---|---|---|---|"]
    for i, entry in enumerate(entries, 1):
        out.append(f"| {i} | {entry.heading} | {entry.page_text} | {entry.start_text} |")
    out.append("")
    out.append("## 详细要点")
    out.append("")
    for i, entry in enumerate(entries, 1):
        out.append(f"### {i}. {entry.heading}")
        out.append("")
        out.append(f"- 位置：{entry.page_text}，起点 {entry.start_text}")
        for point in entry.points:
            out.append(f"- {point}")
        out.append("")
    return "\n".join(out)


def outline_from_file(md_path: Path) -> str:
    text = md_path.read_text(encoding="utf-8")
    title, blocks = parse_aligned(text)
    entries = build_outline(blocks)
    return render_outline(title or md_path.stem, entries, source=md_path.name)


def outline_for(path: Path, out_dir: Optional[Path] = None) -> Path:
    """给一份对照稿生成 `<stem>_提纲.md`。"""
    target = (out_dir or path.parent) / f"{path.stem.replace('_PPT对照', '')}_提纲.md"
    target.write_text(outline_from_file(path), encoding="utf-8")
    return target
