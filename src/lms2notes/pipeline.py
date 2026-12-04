"""端到端流水线：下载 → 音频 → 转写 → 抽帧 → OCR → 对齐 → 输出。

每一步都会缓存中间产物到 ``<home>/work/<slug>/``，中断后重跑可续。
"""

from __future__ import annotations

import json
import shutil
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable, Dict, List, Optional

from . import media
from . import ocr as ocr_mod
from .align import (
    assign_sentences,
    build_slides,
    coverage,
    merge_short_slides,
    sentences_from_chunks,
)
from .config import Settings
from .download import download, track_filename
from .errors import Cancelled
from .logging_utils import get_logger
from .models import Lesson, Slide, Track
from .providers import Provider
from .providers.xjtu import pick_screen_tracks
from .render import render_aligned, render_transcript, write_outputs

log = get_logger("pipeline")

StageCb = Callable[[str, Optional[float], str], None]


@dataclass
class Artifacts:
    """一次处理的产物与统计。"""

    slug: str
    video: Optional[Path] = None
    wav: Optional[Path] = None
    chunks: List[Path] = field(default_factory=list)
    asr_json: Optional[Path] = None
    ocr_json: Optional[Path] = None
    aligned_md: Optional[Path] = None
    transcript_md: Optional[Path] = None
    slides: int = 0
    sentences: int = 0
    coverage: Dict[str, float] = field(default_factory=dict)

    def summary(self) -> str:
        return (
            f"{self.slug}: 幻灯片 {self.slides} 页 / 讲稿 {self.sentences} 句"
            f"（{self.aligned_md.name if self.aligned_md else '-'}）"
        )


class Pipeline:
    def __init__(
        self,
        settings: Settings,
        provider: Optional[Provider] = None,
        *,
        on_stage: Optional[StageCb] = None,
        cancel: Optional[Callable[[], bool]] = None,
    ) -> None:
        self.settings = settings
        self.provider = provider
        self.on_stage = on_stage
        self.cancel = cancel

    # ---------------- 辅助 ----------------
    def _emit(self, stage: str, ratio: Optional[float] = None, info: str = "") -> None:
        if self.cancel and self.cancel():
            raise Cancelled("用户已取消")
        if self.on_stage:
            self.on_stage(stage, ratio, info)

    def _workdir(self, slug: str) -> Path:
        path = self.settings.work_dir / slug
        path.mkdir(parents=True, exist_ok=True)
        return path

    # ---------------- 课程 ----------------
    def lessons(self) -> List[Lesson]:
        if not self.provider:
            raise RuntimeError("未配置 provider，无法列出课程")
        return self.provider.list_lessons()

    def fetch_lesson(self, lesson: Lesson, video_dir: Path) -> Path:
        """解析并下载电脑（PPT）轨；下载前抽一帧确认它真的是 PPT 画面。"""
        if not self.provider:
            raise RuntimeError("未配置 provider，无法下载")
        self._emit(f"[{lesson.index:02d}] 解析视频地址", None, lesson.title[:40])
        tracks = self.provider.resolve(lesson)
        target = self._choose_screen_track(tracks)
        dest = video_dir / track_filename(lesson, target)
        if dest.exists() and dest.stat().st_size > 0:
            self._emit("视频已存在，跳过下载", 1.0, dest.name)
            return dest
        self._emit(f"[{lesson.index:02d}] 下载 {target.kind}", 0.0, f"{target.size_gb:.2f} GB")

        def progress(done: int, total: int) -> None:
            ratio = (done / total) if total else None
            self._emit(f"[{lesson.index:02d}] 下载", ratio, f"{done / 1024 ** 3:.2f} GB")

        return download(target, dest, progress=progress)

    def _choose_screen_track(self, tracks: List[Track]) -> Track:
        """优先选「电脑画面」轨；开启校验时抽帧确认真的是演示文稿画面。"""
        preferred = pick_screen_tracks(tracks)[0]
        if not self.settings.verify_tracks or len(tracks) < 2:
            return preferred
        from .trackcheck import check_url

        order = [preferred] + [t for t in tracks if t is not preferred]
        self._emit("校验轨道画面", None, "抽帧判断是否 PPT")
        for track in order:
            verdict = check_url(track.url, self.settings, at=8.0)
            if verdict is None:  # 无法判断（没装 cv2 / 抽帧失败）→ 信任默认
                return preferred
            if verdict:
                if track is not preferred:
                    log.warning("默认「电脑画面」轨不像 PPT，改用 %s 轨（%s）",
                                track.kind, track.filename[:40])
                return track
        log.warning("两条轨都不太像 PPT 画面，仍使用默认轨；如结果异常请改用 --both 后手动确认")
        return preferred

    # ---------------- 视频处理 ----------------
    def process_video(
        self,
        video: Path,
        title: str,
        *,
        out_dir: Path,
        slug: Optional[str] = None,
        force: bool = False,
    ) -> Artifacts:
        """对一段本地视频跑完整处理链。"""
        slug = slug or video.stem
        work = self._workdir(slug)
        arts = Artifacts(slug=slug, video=video)

        # 1) 音频
        wav = work / "audio.wav"
        if force or not wav.exists():
            self._emit("抽取音频", None, "16k 单声道 + 归一化")
            media.extract_audio(video, wav, self.settings)
        arts.wav = wav

        # 2) 切块
        chunk_dir = work / "chunks"
        chunks = sorted(chunk_dir.glob("c_*.wav"))
        if force or not chunks:
            self._emit("音频切块", None, f"{self.settings.chunk_seconds} 秒/块")
            chunks = media.split_audio(wav, chunk_dir, self.settings)
        arts.chunks = chunks

        # 3) 转写
        from .asr import transcribe_chunks

        asr_json = work / "asr.json"
        raw_chunks = _read_json_list(asr_json) if asr_json.exists() and not force else []
        if not raw_chunks:
            self._emit("语音转写", 0.0, f"{len(chunks)} 块")

            def asr_progress(done: int, total: int, info: str) -> None:
                self._emit("语音转写", done / max(1, total), info)

            raw_chunks = transcribe_chunks(
                chunks, self.settings, asr_json, progress=asr_progress, force=force
            )
        else:
            self._emit("语音转写（缓存）", 1.0, f"{len(raw_chunks)} 块")
        arts.asr_json = asr_json
        chunks_text = self._apply_fixes(raw_chunks)
        sentences = sentences_from_chunks(chunks_text, chunk_seconds=self.settings.chunk_seconds)
        arts.sentences = len(sentences)

        # 4) 抽帧 + 去重 + OCR
        slides = self._slides(video, work, force=force)
        # 4b) 翻页边界局部细扫（把 ±interval 的精度提到亚秒级）
        if self.settings.refine_boundaries and len(slides) > 1:
            self._emit("细化翻页边界", 0.0, f"{len(slides)} 页")
            for i, slide in enumerate(slides):
                if i == 0 or slide.start <= 0:
                    continue
                refined = media.refine_boundary(
                    video, slide.start, self.settings.frame_interval, self.settings,
                    threshold=self.settings.dup_threshold,
                )
                if refined < slide.start:
                    slide.start = round(refined, 2)
                self._emit("细化翻页边界", (i + 1) / len(slides), f"{i + 1}/{len(slides)}")
            slides.sort(key=lambda s: s.start)
            for i, slide in enumerate(slides, 1):
                slide.index = i
        # 4c) 导出每页幻灯片图片
        if self.settings.export_slides:
            count = self._export_slides(work, out_dir)
            self._emit("导出幻灯片图片", 1.0, f"{count} 张")
        # 4d) 合并停留过短的碎片页（老师切浏览器又切回来产生的那种）
        if self.settings.min_duration > 0 and slides:
            end = media.probe_duration(video, self.settings) or (
                slides[-1].start + self.settings.min_duration)
            before = len(slides)
            slides = merge_short_slides(
                slides, min_duration=self.settings.min_duration, video_end=float(end), log=log,
            )
            if len(slides) != before:
                self._emit("合并碎片页", 1.0, f"{before} → {len(slides)} 页")
        arts.slides = len(slides)

        # 5) 对齐 + 渲染
        segments = assign_sentences(
            slides, sentences,
            total_end=sentences[-1].end if sentences else media.probe_duration(video, self.settings),
        )
        arts.coverage = coverage(segments)
        meta = {
            "讲次": title,
            "视频": video.name,
            "幻灯片": f"{len(slides)} 页",
            "讲稿": f"{len(sentences)} 句",
            "有讲解的页占比": f"{arts.coverage['with_speech'] * 100:.0f}%",
            "平均每页停留": f"{arts.coverage['avg_duration'] / 60:.1f} 分钟",
        }
        self._emit("生成 Markdown", 1.0, "PPT 对照稿 + 逐句讲稿")
        paths = write_outputs(
            out_dir, slug,
            render_aligned(title, segments, meta=meta),
            render_transcript(title, sentences, meta=meta),
        )
        arts.aligned_md, arts.transcript_md = paths["aligned"], paths["transcript"]
        return arts

    def _apply_fixes(self, chunks: List[Dict[str, object]]) -> List[Dict[str, object]]:
        """应用用户维护的术语纠错表（<home>/fixes.json 或 --fixes 指定）。"""
        from .fixes import apply_fixes, compile_rules, load_rules

        raw = load_rules(Path(self.settings.resolved_fixes_file()))
        if not raw:
            return chunks
        rules = compile_rules(raw)
        self._emit("术语纠错", None, f"{len(rules)} 条规则")
        return [
            {**item, "text": apply_fixes(str(item.get("text") or ""), rules)}
            for item in chunks
        ]

    def _export_slides(self, work: Path, out_dir: Path) -> int:
        """把保留下来的幻灯片帧复制到输出目录 ``slides/``。"""
        src_dir = work / "slides_export"
        if not src_dir.exists():
            return 0
        dst = out_dir / "slides"
        dst.mkdir(parents=True, exist_ok=True)
        count = 0
        for f in sorted(src_dir.glob("slide_*.jpg")):
            shutil.copyfile(f, dst / f.name)
            count += 1
        return count

    def _slides(self, video: Path, work: Path, *, force: bool) -> List[Slide]:
        """抽帧 → 去重 → OCR → 幻灯片列表（带缓存）。"""
        ocr_json = work / "ocr.json"
        keep_json = work / "keep_frames.json"
        frames_dir = work / "frames"

        if not force and ocr_json.exists() and keep_json.exists():
            ocr_results = _read_json_list(ocr_json)
            keep = [int(x) for x in (_read_json(keep_json) or [])]
            self._emit("幻灯片识别（缓存）", 1.0, f"{len(keep)} 页")
            if self.settings.export_slides:
                frames = []
        else:
            frames = media.extract_frames(
                video, frames_dir, self.settings,
                progress=lambda d, t: self._emit("抽帧", (d / t) if t else None, f"{d}/{t} 帧"),
            )
            self._emit("帧去重", 0.0, f"{len(frames)} 帧")
            keep = media.dedupe_frames(
                frames, self.settings.dup_threshold,
                crop_borders=self.settings.crop_hash,
                min_stable=self.settings.min_stable_frames,
                progress=lambda d, t: self._emit("帧去重", d / max(1, t), f"{d}/{t}"),
            )
            if self.settings.export_slides:
                export_dir = work / "slides_export"
                for old in export_dir.glob("slide_*.jpg"):
                    old.unlink(missing_ok=True)
                export_dir.mkdir(parents=True, exist_ok=True)
                for n, idx in enumerate(keep, 1):
                    shutil.copyfile(frames[idx], export_dir / f"slide_{n:03d}.jpg")
            kept_paths = [frames[i] for i in keep]
            ocr_results = ocr_mod.recognize_frames(
                kept_paths, self.settings,
                progress=lambda d, t: self._emit("PPT 文字识别", d / max(1, t), f"{d}/{t} 页"),
            )
            # 归一化 idx：recognize_frames 的下标是“保留帧”的下标，换回原始帧序号
            for item, orig in zip(ocr_results, keep):
                item["idx"] = int(orig)
            _write_json(ocr_json, ocr_results)
            _write_json(keep_json, keep)
            if not self.settings.keep_frames:
                shutil.rmtree(frames_dir, ignore_errors=True)

        slides = build_slides(
            ocr_results, keep, self.settings.frame_interval,
            clean=lambda lines: ocr_mod.clean_slide_lines(
                lines, extra_patterns=self.settings.watermark_patterns),
            is_slide=ocr_mod.is_slide_text,
        )
        return slides


# ---------------------------------------------------------------- 小工具
def _read_json(path: Path):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, OSError):
        return None


def _read_json_list(path: Path) -> List[Dict[str, object]]:
    data = _read_json(path)
    return [x for x in data if isinstance(x, dict)] if isinstance(data, list) else []


def _write_json(path: Path, data) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
