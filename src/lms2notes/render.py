"""Markdown 渲染：PPT 对照稿 + 纯讲稿。"""

from __future__ import annotations

from datetime import datetime
from pathlib import Path
from typing import Dict, List, Optional, Sequence

from .models import Sentence, SlideSegment

HEADER_NOTE = (
    "> 本文件由 **lms2notes** 自动生成：课堂回放 → 语音转写（FunASR）＋ 幻灯片 OCR（RapidOCR）。\n"
    "> 文字为机器识别结果，可能存在错字/漏字，请以原课为准。"
)


def fmt_ts(seconds: float) -> str:
    total = max(0, round(float(seconds)))
    return f"{total // 3600:02d}:{total % 3600 // 60:02d}:{total % 60:02d}"


def _bullets(lines: Sequence[str], prefix: str = "- ") -> List[str]:
    return [f"{prefix}{line}" for line in lines if line.strip()]


def render_aligned(
    title: str,
    segments: Sequence[SlideSegment],
    *,
    meta: Optional[Dict[str, str]] = None,
    show_empty_slides: bool = True,
) -> str:
    """生成「PPT 对照稿」。"""
    meta = meta or {}
    out: List[str] = [f"# {title} · PPT 对照", "", HEADER_NOTE, ""]
    if meta:
        out.append("| 项目 | 值 |")
        out.append("|---|---|")
        for key, value in meta.items():
            out.append(f"| {key} | {value} |")
        out.append("")

    for seg in segments:
        if not seg.sentences and not show_empty_slides:
            continue
        span = f"{fmt_ts(seg.slide.start)} – {fmt_ts(seg.end)}" if seg.end > seg.slide.start else fmt_ts(seg.slide.start)
        out.append(f"## 幻灯片 {seg.slide.index}（{span}）")
        out.append("")
        if seg.slide.lines:
            out.append("**PPT 文字**")
            out.append("")
            out.extend(_bullets(seg.slide.lines))
        else:
            out.append("**PPT 文字**：_（这一页没有识别到文字，可能是图片/示意图）_")
        out.append("")
        if seg.sentences:
            out.append("**老师讲解**")
            out.append("")
            for sentence in seg.sentences:
                out.append(f"- `{fmt_ts(sentence.start)}` {sentence.text}")
        else:
            out.append("**老师讲解**：_（这段没有语音，可能是翻页或板书）_")
        if seg.note:
            out.append("")
            out.append(f"> {seg.note}")
        out.append("")

    out.append("---")
    out.append(f"*生成时间：{datetime.now().strftime('%Y-%m-%d %H:%M')}*")
    out.append("")
    return "\n".join(out)


def render_transcript(title: str, sentences: Sequence[Sentence], *, meta: Optional[Dict[str, str]] = None) -> str:
    """生成纯讲稿（逐句 + 时间戳）。"""
    meta = meta or {}
    out: List[str] = [f"# {title} · 逐句讲稿", "", HEADER_NOTE, ""]
    if meta:
        for key, value in meta.items():
            out.append(f"- **{key}**：{value}")
        out.append("")
    for sentence in sentences:
        out.append(f"- `{fmt_ts(sentence.start)}` {sentence.text}")
    out.append("")
    out.append("---")
    out.append(f"*生成时间：{datetime.now().strftime('%Y-%m-%d %H:%M')}*")
    out.append("")
    return "\n".join(out)


def write_outputs(outdir: Path, slug: str, aligned_md: str, transcript_md: str) -> Dict[str, Path]:
    """落盘两份 Markdown，返回路径字典。"""
    outdir.mkdir(parents=True, exist_ok=True)
    aligned = outdir / f"{slug}_PPT对照.md"
    transcript = outdir / f"{slug}_逐句讲稿.md"
    aligned.write_text(aligned_md, encoding="utf-8")
    transcript.write_text(transcript_md, encoding="utf-8")
    return {"aligned": aligned, "transcript": transcript}
