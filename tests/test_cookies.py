"""Cookie 解析与过期判断的单元测试。"""

from __future__ import annotations

import json

import pytest

from lms2notes.auth.cookies import (
    expired,
    import_cookies_file,
    parse_netscape_cookies,
    summarize,
)
from lms2notes.errors import AuthError

NETSCAPE = """# Netscape HTTP Cookie File
.xjtu.edu.cn\tTRUE\t/\tFALSE\t0\t_ga\tGA1.1.123
lms.xjtu.edu.cn\tFALSE\t/\tTRUE\t1791614796\tsession\tabcdef
"""


def test_parse_netscape_cookies() -> None:
    cookies = parse_netscape_cookies(NETSCAPE)
    assert len(cookies) == 2
    session = next(c for c in cookies if c["name"] == "session")
    assert session["domain"] == "lms.xjtu.edu.cn"
    assert session["secure"] is True
    assert session["expires"] == 1791614796


def test_parse_netscape_cookies_rejects_empty() -> None:
    with pytest.raises(AuthError):
        parse_netscape_cookies("# only comments\n")


def test_expired_detects_past_session_cookie() -> None:
    cookies = [{"name": "session", "value": "x", "expires": 1000}]
    assert expired(cookies, now=2000) is True
    assert expired(cookies, now=500) is False


def test_expired_ignores_non_session_cookies() -> None:
    cookies = [{"name": "_ga", "value": "x", "expires": 1000}]
    assert expired(cookies, now=2000) is False


def test_summarize_counts() -> None:
    text = summarize([{"name": "a"}, {"name": "b"}, {"name": "a"}])
    assert text.startswith("3 条 Cookie")


def test_import_cookies_file_json(tmp_path) -> None:
    src = tmp_path / "c.json"
    src.write_text(json.dumps([{"name": "session", "value": "v", "domain": "lms.xjtu.edu.cn"}]),
                   encoding="utf-8")
    dest = tmp_path / "out" / "cookies.json"
    cookies = import_cookies_file(src, dest)
    assert len(cookies) == 1
    assert dest.exists()
