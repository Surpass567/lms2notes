"""Provider 注册表。"""

from __future__ import annotations

from typing import Dict, Type

from .base import Provider
from .xjtu import XjtuProvider

PROVIDERS: Dict[str, Type[Provider]] = {"xjtu": XjtuProvider}


def get_provider_class(name: str) -> Type[Provider]:
    key = (name or "xjtu").lower()
    if key not in PROVIDERS:
        raise KeyError(f"未知 provider：{name}（可选：{', '.join(PROVIDERS)}）")
    return PROVIDERS[key]


__all__ = ["PROVIDERS", "Provider", "XjtuProvider", "get_provider_class"]
