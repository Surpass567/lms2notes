"""FunASR 转写（分块 + 容错 + 断点续跑）。"""

from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Callable, Dict, List, Optional

from ..config import Settings
from ..errors import DependencyError
from ..logging_utils import get_logger

log = get_logger("asr")

ChunkResult = Dict[str, object]  # {chunk, offset_ms, text}

ProgressCb = Callable[[int, int, str], None]


def transcribe_chunks(
    chunks: List[Path],
    settings: Settings,
    cache_path: Path,
    *,
    chunk_seconds: Optional[int] = None,
    progress: Optional[ProgressCb] = None,
    force: bool = False,
) -> List[ChunkResult]:
    """逐块转写；每块完成即落盘，中断后可续跑。"""
    # 模型缓存目录必须在 import funasr 之前定好（免安装版放在 exe 旁边）
    os.environ.setdefault("MODELSCOPE_CACHE", settings.resolved_models_dir())
    try:
        from funasr import AutoModel  # type: ignore
    except ImportError as exc:  # pragma: no cover
        raise DependencyError(
            "缺少 FunASR：pip install 'lms2notes[asr]'（首次运行会自动下载约 1–2 GB 模型）"
        ) from exc

    chunk_sec = int(chunk_seconds or settings.chunk_seconds)
    cached = _load_cache(cache_path) if not force else {}
    results: List[ChunkResult] = []

    model = None
    model_no_vad = None

    def ensure_models():
        nonlocal model, model_no_vad
        if model is None:
            log.info("加载 FunASR 模型（%s），首次会下载模型…", settings.asr_model)
            common = {
                "model": settings.asr_model,
                "punc_model": settings.asr_punc,
                "disable_update": True,
                "device": "cpu",
            }
            model = AutoModel(vad_model=settings.asr_vad, **common)
            model_no_vad = AutoModel(**common)
        return model, model_no_vad

    for i, chunk in enumerate(chunks):
        offset_ms = i * chunk_sec * 1000
        key = chunk.name
        if key in cached and str(cached[key].get("text") or "").strip():
            results.append(cached[key])
            if progress:
                progress(i + 1, len(chunks), f"{key}（缓存）")
            continue

        main_model, fallback_model = ensure_models()
        text = ""
        for attempt in (0, 1):
            try:
                engine = main_model if attempt == 0 else fallback_model
                res = engine.generate(input=str(chunk), batch_size_s=300)
                text = (res[0].get("text") if res else "") or ""
                break
            except Exception as exc:  # noqa: BLE001 - FunASR 内部异常类型不稳定
                if attempt == 0:
                    # 静音块会让 VAD 除零，退回无 VAD 解码
                    log.warning("[%s] VAD 解码失败（%s），退回无 VAD…", key, type(exc).__name__)
                else:
                    log.warning("[%s] 解码失败，跳过：%s", key, str(exc)[:120])
                    text = ""

        item: ChunkResult = {"chunk": key, "offset_ms": offset_ms, "text": text}
        results.append(item)
        cached[key] = item
        _dump_cache(cache_path, cached)
        if progress:
            progress(i + 1, len(chunks), f"{key} → {len(text)} 字")

    log.info("转写完成：%d 段", len(results))
    return results


def _load_cache(path: Path) -> Dict[str, ChunkResult]:
    if not path.exists():
        return {}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, OSError):
        return {}
    out: Dict[str, ChunkResult] = {}
    for item in data if isinstance(data, list) else []:
        if isinstance(item, dict) and item.get("chunk"):
            out[str(item["chunk"])] = item
    return out


def _dump_cache(path: Path, cache: Dict[str, ChunkResult]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    ordered = sorted(cache.values(), key=lambda x: int(x.get("offset_ms") or 0))
    path.write_text(json.dumps(ordered, ensure_ascii=False, indent=1), encoding="utf-8")
