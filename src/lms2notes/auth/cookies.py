"""登录态（Cookie）的存取与注入。"""

from __future__ import annotations

import json
import time
from contextlib import suppress
from pathlib import Path
from typing import Dict, Iterable, List, Optional, Sequence

import requests

from ..errors import AuthError

Cookie = Dict[str, object]  # {name, value, domain, path, expires?}

#: 判断登录态是否“基本可用”的关键 Cookie 名（不同学校可能不同，仅作提示用）
SESSION_COOKIE_HINTS = ("session", "SESSION", "JSESSIONID", "token", "role_token")


def save_cookies(cookies: Sequence[Cookie], path: Path) -> Path:
    """保存登录态：Windows 上默认用 DPAPI 加密（见 auth/secure.py）。"""
    from .secure import dump_json, write_private

    return write_private(path, dump_json(list(cookies)))


def load_cookies(path: Path) -> List[Cookie]:
    if not path.exists():
        raise AuthError(f"未找到登录态文件：{path}")
    from .secure import load_json, read_private

    try:
        data = load_json(read_private(path))
    except json.JSONDecodeError as exc:
        raise AuthError(f"登录态文件内容损坏：{path}") from exc
    except OSError as exc:
        raise AuthError(
            f"无法解密登录态（{exc}）——通常是换了机器/用户；请重新 login。"
        ) from exc
    if not isinstance(data, list):
        raise AuthError("登录态文件格式应为 Cookie 列表")
    return [c for c in data if isinstance(c, dict) and c.get("name")]


def parse_netscape_cookies(text: str) -> List[Cookie]:
    """解析浏览器扩展导出的 Netscape cookies.txt。"""
    out: List[Cookie] = []
    for raw in text.splitlines():
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        parts = line.split("\t")
        if len(parts) < 7:
            continue
        domain, _flag, path, secure, expires, name, value = parts[:7]
        item: Cookie = {
            "name": name,
            "value": value,
            "domain": domain,
            "path": path,
            "secure": secure.upper() == "TRUE",
        }
        with suppress(ValueError):
            item["expires"] = float(expires)
        out.append(item)
    if not out:
        raise AuthError("cookies.txt 里没有解析到任何 Cookie，请检查导出格式")
    return out


def import_cookies_file(src: Path, dest: Path) -> List[Cookie]:
    """支持 JSON 列表与 Netscape cookies.txt 两种格式。"""
    if not src.exists():
        raise AuthError(f"找不到文件：{src}")
    text = src.read_text(encoding="utf-8", errors="replace")
    cookies = parse_netscape_cookies(text) if "\t" in text else json.loads(text)
    save_cookies(cookies, dest)
    return list(cookies)


def build_session(
    cookies: Sequence[Cookie],
    user_agent: str,
    timeout: float = 30.0,
    extra_headers: Optional[Dict[str, str]] = None,
) -> requests.Session:
    session = requests.Session()
    session.headers["User-Agent"] = user_agent
    for name, value in (extra_headers or {}).items():
        session.headers[str(name)] = str(value)
    for c in cookies:
        with suppress(KeyError, TypeError, ValueError):
            session.cookies.set(
                str(c["name"]),
                str(c.get("value", "")),
                domain=str(c.get("domain", "")) or None,
                path=str(c.get("path", "/")) or "/",
            )
    session.request = _with_timeout(session, timeout)  # type: ignore[assignment]
    return session


def _with_timeout(session: requests.Session, timeout: float):
    original = session.request

    def wrapper(method, url, **kwargs):  # type: ignore[no-untyped-def]
        kwargs.setdefault("timeout", timeout)
        return original(method, url, **kwargs)

    return wrapper


def expired(cookies: Iterable[Cookie], now: Optional[float] = None) -> bool:
    """若存在已过期的会话类 Cookie，返回 True（仅作提前提示）。"""
    now = time.time() if now is None else now
    for c in cookies:
        name = str(c.get("name", ""))
        if any(h in name for h in SESSION_COOKIE_HINTS):
            exp = c.get("expires")
            try:
                if exp and float(exp) > 0 and float(exp) < now:
                    return True
            except (TypeError, ValueError):
                continue
    return False


def summarize(cookies: Sequence[Cookie]) -> str:
    names: Dict[str, int] = {}
    for c in cookies:
        names[str(c.get("name"))] = names.get(str(c.get("name")), 0) + 1
    shown = ", ".join(sorted(names)[:8])
    return f"{len(cookies)} 条 Cookie（{shown}{'…' if len(names) > 8 else ''}）"
