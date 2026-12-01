"""语音转写引擎（当前：FunASR Paraformer）。"""

from __future__ import annotations

from .funasr_engine import transcribe_chunks

__all__ = ["transcribe_chunks"]
