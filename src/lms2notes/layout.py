"""输出目录组织与索引生成。

三种布局：

* ``flat``   —— 全部文件直接放在 ``--out`` 下（0.1.2 及以前的行为）
* ``lesson`` —— 每讲一个子目录：``<out>/第03讲_20260923_1940/``
* ``course`` —— 课程 / 讲次 两级：``<out>/<课程名或ID>/第03讲_.../``，并在课程目录写 ``INDEX.md``
"""

from __future__ import annotations

import re
from datetime import datetime
from pathlib import Path
from typing import Iterable, List, Mapping, Optional, Sequence

LAYOUTS = ("flat", "lesson", "course")


def safe_name(text: str, fallback: str = "untitled") -> str:
    """去掉 Windows 不允许的字符，压缩空白。"""
    cleaned = re.sub(r'[\\/:*?"<>|\r\n\t]+', "_", (text or "").strip())
    cleaned = re.sub(r"\s+", " ", cleaned).strip(" .")
    return cleaned[:80] or fallback


def lesson_dir_name(index: Optional[int], slug: str, title: str = "") -> str:
    """``第03讲_20260923_1940`` / 无序号时 ``20260923_1940``。"""
    base = safe_name(slug, fallback="lesson")
    if index:
        return f"第{int(index):02d}讲_{base}"
    short = safe_name(title, fallback="")[:24]
    return f"{base}_{short}" if short else base


def resolve_out_dir(
    base: Path,
    layout: str,
    *,
    course: str = "",
    index: Optional[int] = None,
    slug: str = "lesson",
    title: str = "",
) -> Path:
    """按布局算出这一讲的输出目录。"""
    base = Path(base)
    layout = (layout or "flat").lower()
    if layout not in LAYOUTS:
        raise ValueError(f"未知布局：{layout}（可选 {', '.join(LAYOUTS)}）")
    if layout == "flat":
        return base
    name = lesson_dir_name(index, slug, title)
    if layout == "lesson":
        return base / name
    course_dir = safe_name(course or "course")
    return base / course_dir / name


def course_root(base: Path, layout: str, course: str = "") -> Path:
    """索引文件所在的目录（flat 就是 base 本身）。"""
    base = Path(base)
    if (layout or "flat").lower() == "course":
        return base / safe_name(course or "course")
    return base


def render_index(
    entries: Sequence[Mapping[str, object]],
    *,
    course: str = "",
    layout: str = "course",
    base: Path,
) -> str:
    """生成 INDEX.md：按讲次排序的表格，链接到每讲的对照稿。"""
    title = f"# {course or '课程'} · 课堂实录索引" if course else "# 课堂实录索引"
    lines: List[str] = [
        title,
        "",
        "> 由 **lms2notes** 自动生成；每次处理后会刷新。",
        "",
        "| 讲次 | 标题 | 幻灯片 | 讲稿句数 | 资料 |",
        "|---|---|---:|---:|---|",
    ]
    rows = sorted(entries, key=lambda e: int(e.get("index") or 0))
    for e in rows:
        idx = int(e.get("index") or 0)
        lesson_title = str(e.get("title") or "")
        slides = e.get("slides") or 0
        sentences = e.get("sentences") or 0
        links = []
        for key, label in (("aligned", "PPT 对照"), ("transcript", "逐句讲稿")):
            raw = str(e.get(key) or "")
            if not raw:
                continue
            path = Path(raw)
            try:
                rel = path.resolve().relative_to(base.resolve())
            except (ValueError, OSError):
                rel = Path(path.name)
            links.append(f"[{label}]({rel.as_posix()})")
        lines.append(
            "| {idx:02d} | {t} | {s} | {n} | {links} |".format(
                idx=idx, t=lesson_title.replace("|", "／"), s=slides, n=sentences,
                links=" · ".join(links) or "—",
            )
        )
    lines += ["", f"*更新于 {datetime.now().strftime('%Y-%m-%d %H:%M')}*", ""]
    return "\n".join(lines)


def write_index(
    base: Path,
    entries: Iterable[Mapping[str, object]],
    *,
    course: str = "",
    layout: str = "course",
) -> Path:
    root = course_root(base, layout, course)
    root.mkdir(parents=True, exist_ok=True)
    path = root / "INDEX.md"
    path.write_text(
        render_index(list(entries), course=course, layout=layout, base=root),
        encoding="utf-8",
    )
    return path
