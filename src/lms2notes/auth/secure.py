"""登录态的安全存储：Windows 用 DPAPI 加密，并尽量收紧文件权限。

`cookies.json` 里等价于你的登录凭证。明文落在磁盘上虽在本机私有目录，但一旦被同步到
网盘 / 被其他账户读到就等于泄露。这里做两件事：

1. **DPAPI 加密**（``CryptProtectData``，绑定当前 Windows 用户）：加密后只有同一个
   用户在**同一台机器**上才能解开；换机/换用户都解不开（此时重新 login 即可）。
2. **权限收紧**：尽力把文件 ACL 限制为当前用户（``icacls``），失败不影响功能。

非 Windows 平台回退为明文 JSON（并保持向后兼容读取旧文件）。
"""

from __future__ import annotations

import ctypes
import json
import subprocess
import sys
from contextlib import suppress
from pathlib import Path
from typing import Any, Optional, Sequence

from ..logging_utils import get_logger

log = get_logger("secure")

MAGIC = b"LMS2NOTES-DPAPI1\n"


def dpapi_available() -> bool:
    return sys.platform == "win32"


# ---------------------------------------------------------------- DPAPI
class _DATA_BLOB(ctypes.Structure):
    _fields_ = [("cbData", ctypes.c_ulong), ("pbData", ctypes.POINTER(ctypes.c_char))]


def _to_blob(data: bytes):
    buf = ctypes.create_string_buffer(data, len(data))
    return _DATA_BLOB(len(data), ctypes.cast(buf, ctypes.POINTER(ctypes.c_char))), buf


def _from_blob(blob: _DATA_BLOB) -> bytes:
    return ctypes.string_at(blob.pbData, blob.cbData)


def _free(blob: _DATA_BLOB) -> None:
    with suppress(Exception):
        ctypes.windll.kernel32.LocalFree(blob.pbData)


def protect(data: bytes) -> bytes:
    """用当前 Windows 用户身份加密；失败则抛 OSError。"""
    if not dpapi_available():
        raise OSError("DPAPI 仅在 Windows 可用")
    blob_in, _keep = _to_blob(data)
    blob_out = _DATA_BLOB()
    ok = ctypes.windll.crypt32.CryptProtectData(
        ctypes.byref(blob_in), "lms2notes cookies", None, None, None, 0,
        ctypes.byref(blob_out),
    )
    if not ok:
        raise OSError("CryptProtectData 失败")
    try:
        return _from_blob(blob_out)
    finally:
        _free(blob_out)


def unprotect(data: bytes) -> bytes:
    if not dpapi_available():
        raise OSError("DPAPI 仅在 Windows 可用")
    blob_in, _keep = _to_blob(data)
    blob_out = _DATA_BLOB()
    ok = ctypes.windll.crypt32.CryptUnprotectData(
        ctypes.byref(blob_in), None, None, None, None, 0, ctypes.byref(blob_out)
    )
    if not ok:
        raise OSError("CryptUnprotectData 失败（换机器/换用户后需要重新 login）")
    try:
        return _from_blob(blob_out)
    finally:
        _free(blob_out)


# ---------------------------------------------------------------- 读写
def is_encrypted(payload: bytes) -> bool:
    return payload.startswith(MAGIC)


def seal(raw: bytes) -> bytes:
    """加密（若可用），返回可落盘的字节串。"""
    if dpapi_available():
        try:
            return MAGIC + protect(raw)
        except OSError as exc:
            log.warning("DPAPI 加密失败，回退明文：%s", exc)
    return raw


def unseal(payload: bytes) -> bytes:
    if is_encrypted(payload):
        return unprotect(payload[len(MAGIC):])
    return payload


def write_private(path: Path, raw: bytes) -> Path:
    """落盘：加密 + 收紧权限（尽力而为）。"""
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(seal(raw))
    _tighten_acl(path)
    return path


def read_private(path: Path) -> Optional[bytes]:
    if not path.exists():
        return None
    return unseal(path.read_bytes())


def _tighten_acl(path: Path) -> None:
    """把文件 ACL 收成「只有当前用户」，失败静默。"""
    if sys.platform != "win32":
        with suppress(OSError):
            path.chmod(0o600)
        return
    user = subprocess.run(["whoami"], capture_output=True, text=True,
                          encoding="utf-8", errors="replace").stdout.strip()
    if not user:
        return
    subprocess.run(["icacls", str(path), "/inheritance:r", "/grant:r", f"{user}:F"],
                   capture_output=True)


def dump_json(payload: Any) -> bytes:
    return json.dumps(payload, ensure_ascii=False, indent=2).encode("utf-8")


def load_json(payload: Optional[bytes]) -> Any:
    if payload is None:
        return None
    return json.loads(payload.decode("utf-8"))


def describe(path: Path) -> str:
    """给 doctor 用的一句描述。"""
    if not path.exists():
        return "不存在"
    head = path.read_bytes()[: len(MAGIC)]
    if is_encrypted(head):
        return f"DPAPI 加密（{path.stat().st_size} 字节）"
    return f"明文（{path.stat().st_size} 字节，建议重新 login 以加密）"


def redact(cookies: Sequence[dict]) -> str:
    """日志里只显示 Cookie 名字，不显示值。"""
    names = sorted({str(c.get("name", "")) for c in cookies if c.get("name")})
    return ", ".join(names[:8]) + ("…" if len(names) > 8 else "")
