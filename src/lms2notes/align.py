"""PPT 对照：把「逐句讲稿」按时间落到「当时屏幕上是哪一页 PPT」上。

这是本项目区别于“普通转写工具”的核心：产出的不是一坨文本，而是
**每一页幻灯片 + 讲这一页时老师说的话**，复习时一眼能对上。

全部为纯函数，便于单元测试。
"""

from __future__ import annotations

import re
from typing import Dict, Iterable, List, Optional, Sequence, Tuple

from .models import Sentence, Slide, SlideSegment

#: 句子太长时按中文标点再切
_SPLIT_STRONG = re.compile(r"(?<=[。！？；!?;])")
_SPLIT_WEAK = re.compile(r"(?<=[，,、])")


def split_sentences(text: str, max_len: int = 60) -> List[str]:
    """按中文标点断句；过长再按逗号切，保证每句可读、可对齐。"""
    text = (text or "").strip()
    if not text:
        return []
    out: List[str] = []
    for part in _SPLIT_STRONG.split(text):
        part = part.strip()
        if not part:
            continue
        if len(part) <= max_len:
            out.append(part)
            continue
        buf = ""
        for seg in _SPLIT_WEAK.split(part):
            if len(buf) + len(seg) <= max_len:
                buf += seg
            else:
                if buf:
                    out.append(buf)
                buf = seg
        if buf:
            out.append(buf)
    return out


def sentences_from_chunks(
    chunks: Iterable[Dict[str, object]],
    *,
    chunk_seconds: int = 300,
    max_len: int = 60,
) -> List[Sentence]:
    """把分块转写结果摊平成带全局时间的句子列表。

    分块只给出“块起点”，块内没有逐句时间——因此按句数与块时长**均分**估计，
    这是刻意的取舍：PPT 通常停留数十秒到数分钟，均分误差远小于一页 PPT 的时长。
    """
    out: List[Sentence] = []
    for item in chunks:
        offset = float(item.get("offset_ms") or 0) / 1000.0
        pieces = split_sentences(str(item.get("text") or ""), max_len=max_len)
        if not pieces:
            continue
        span = float(chunk_seconds)
        step = span / max(1, len(pieces))
        for i, piece in enumerate(pieces):
            start = offset + i * step
            out.append(Sentence(start=round(start, 2), end=round(start + step, 2), text=piece))
    out.sort(key=lambda s: s.start)
    return out


def build_slides(
    ocr_results: Sequence[Dict[str, object]],
    keep_indices: Sequence[int],
    frame_interval: float,
    *,
    clean: Optional[callable] = None,
    is_slide: Optional[callable] = None,
) -> List[Slide]:
    """把“保留的帧 + OCR 结果”变成幻灯片列表（start 秒 = 帧序号 × 抽帧间隔）。"""
    by_idx = {int(r.get("idx", -1)): r for r in ocr_results}
    slides: List[Slide] = []
    for order, idx in enumerate(keep_indices, 1):
        item = by_idx.get(int(idx))
        if not item:
            continue
        raw_lines = [str(x) for x in (item.get("lines") or [])]
        if is_slide and not is_slide(raw_lines):
            continue
        lines = clean(raw_lines) if clean else raw_lines
        slides.append(
            Slide(index=order, start=round(float(idx) * frame_interval, 2), lines=lines)
        )
    for i, slide in enumerate(slides, 1):
        slide.index = i
    return slides


def slide_windows(slides: Sequence[Slide], total_end: float) -> List[Tuple[float, float]]:
    """每页幻灯片在屏幕上的时间区间 [start, next_start)；最后一页到 ``total_end``。"""
    windows: List[Tuple[float, float]] = []
    for i, slide in enumerate(slides):
        start = slide.start
        end = slides[i + 1].start if i + 1 < len(slides) else max(total_end, start)
        if end < start:  # 视频时长比最后一页出现时刻还短（截断录像）
            end = start
        windows.append((start, float(end)))
    return windows


def _overlap(a1: float, a2: float, b1: float, b2: float) -> float:
    return max(0.0, min(a2, b2) - max(a1, b1))


def assign_sentences(
    slides: Sequence[Slide],
    sentences: Sequence[Sentence],
    *,
    total_end: Optional[float] = None,
) -> List[SlideSegment]:
    """把句子分配到幻灯片：取时间重叠最大者；无重叠时贴到最近的一页。"""
    if not slides:
        return []
    end = float(total_end if total_end is not None else (sentences[-1].end if sentences else 0.0))
    windows = slide_windows(slides, end)
    segments = [
        SlideSegment(slide=slide, end=windows[i][1]) for i, slide in enumerate(slides)
    ]
    orphan = 0
    for sentence in sentences:
        best_i, best_ov = -1, 0.0
        for i, (w1, w2) in enumerate(windows):
            ov = _overlap(sentence.start, sentence.end, w1, w2)
            if ov > best_ov:
                best_i, best_ov = i, ov
        if best_i < 0:
            orphan += 1
            # 没有重叠：按起点就近归入
            centers = [abs((w1 + w2) / 2 - sentence.start) for w1, w2 in windows]
            best_i = centers.index(min(centers))
        segments[best_i].sentences.append(sentence)

    if orphan:
        segments[0].note = f"有 {orphan} 句落在幻灯片时间轴之外，已就近归档"
    return segments


def coverage(segments: Sequence[SlideSegment]) -> Dict[str, float]:
    """粗略统计：有讲稿的页数占比、平均每页停留时长。"""
    if not segments:
        return {"slides": 0.0, "with_speech": 0.0, "avg_duration": 0.0}
    with_speech = sum(1 for s in segments if s.sentences)
    avg = sum(s.duration for s in segments) / len(segments)
    return {
        "slides": float(len(segments)),
        "with_speech": with_speech / len(segments),
        "avg_duration": avg,
    }
