"""自定义请求头认证。

新版思源学堂（lms-new）不再用 Cookie 认证，而是请求头里的
``x-session-id: V2-1-xxxx``。浏览器「Copy as cURL」能一次拿到 URL + 全部请求头，
所以这里提供解析器：用户把 cURL 文本存成文件，``login --mode curl --curl-file req.txt``
即可，无需自己拼 header。
"""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Dict, List, Optional, Sequence

from ..logging_utils import get_logger

log = get_logger("headers")

#: 这些头交给 requests 自己算，用户别覆盖
_SKIP = {
    "host", "content-length", "connection", "accept-encoding", "user-agent",
    "sec-fetch-site", "sec-fetch-mode", "sec-fetch-dest", "sec-ch-ua",
    "sec-ch-ua-mobile", "sec-ch-ua-platform", "referer",
}

_HEADER_LINE = re.compile(r"(?:-H|--header)\s*(['\"])(.+?)\1", re.S)
_URL = re.compile(r"https?://[^\s'\"\\]+")


def normalize(headers: Dict[str, str]) -> Dict[str, str]:
    """去掉不该注入的头，保留业务头（如 x-session-id / authorization）。"""
    out: Dict[str, str] = {}
    for key, value in headers.items():
        name = key.strip()
        if not name or name.lower() in _SKIP:
            continue
        out[name.lower()] = str(value).strip()
    return out


def parse_curl(text: str) -> Dict[str, str]:
    """从「Copy as cURL」文本里提取请求头。

    兼容 bash / cmd / PowerShell 三种复制格式，也接受纯 ``Header: value`` 列表。
    """
    headers: Dict[str, str] = {}

    # 1) -H 'Name: Value'（bash / cmd / PowerShell 都是这个形态）
    for match in _HEADER_LINE.finditer(text):
        raw = match.group(2)
        if ":" not in raw:
            continue
        name, value = raw.split(":", 1)
        headers[name.strip()] = value.strip()

    # 2) PowerShell 的 -Headers @{"name"="value"}
    for match in re.finditer(r"['\"]([A-Za-z0-9_-]{2,40})['\"]\s*=\s*['\"]([^'\"]*)['\"]", text):
        headers.setdefault(match.group(1), match.group(2))

    # 3) 纯文本：每行 "Header: value"
    if not headers:
        for line in text.splitlines():
            line = line.strip().rstrip("^").rstrip("\\")
            if not line or line.lower().startswith(("curl", "invoke-", "http", "$")):
                continue
            if ":" not in line:
                continue
            name, value = line.split(":", 1)
            if re.fullmatch(r"[A-Za-z0-9_-]{2,40}", name.strip()):
                headers[name.strip()] = value.strip()

    return normalize(headers)


def parse_cookie_string(text: str) -> List[Dict[str, str]]:
    """从 cURL 的 ``-b 'a=b; c=d'`` 里提取 Cookie 列表（能顺带解决 Cookie 认证场景）。"""
    cookies: List[Dict[str, str]] = []
    for match in re.finditer(r"(?:-b|--cookie)\s+(['\"])(.+?)\1", text, re.S):
        for pair in match.group(2).split(";"):
            if "=" not in pair:
                continue
            name, value = pair.split("=", 1)
            cookies.append({"name": name.strip(), "value": value.strip()})
    return cookies


def find_url(text: str) -> Optional[str]:
    """cURL 里第一个 http(s) 地址。"""
    match = _URL.search(text)
    return match.group(0) if match else None


def important(headers: Dict[str, str]) -> str:
    """日志里只显示头名字（值可能是凭据）。"""
    names = sorted(headers)
    return ", ".join(names) if names else "（无）"


# ---------------------------------------------------------------- 持久化
def save(path: Path, headers: Dict[str, str]) -> Path:
    from .secure import dump_json, write_private

    return write_private(path, dump_json(headers))


def load(path: Path) -> Dict[str, str]:
    from .secure import load_json, read_private

    try:
        data = load_json(read_private(path))
    except (OSError, json.JSONDecodeError) as exc:
        log.warning("自定义请求头读取失败（%s），已忽略：%s", type(exc).__name__, path)
        return {}
    if not isinstance(data, dict):
        return {}
    return {str(k): str(v) for k, v in data.items()}


def merge(*groups: Optional[Dict[str, str]]) -> Dict[str, str]:
    out: Dict[str, str] = {}
    for group in groups:
        if group:
            out.update({str(k): str(v) for k, v in group.items()})
    return out


def from_cli_args(pairs: Sequence[str]) -> Dict[str, str]:
    """``--header "Name: Value"``（可重复）。"""
    headers: Dict[str, str] = {}
    for raw in pairs or ():
        if ":" not in raw:
            raise ValueError(f"--header 需要 'Name: Value' 形式：{raw}")
        name, value = raw.split(":", 1)
        headers[name.strip()] = value.strip()
    return normalize(headers)
