"""从本机浏览器导出登录态（Windows：Edge / Chrome）。

思路：浏览器的 Cookie 库在运行时被独占锁定，且用 ABE/DPAPI 加密，脚本无法直接解密。
因此这里**借用浏览器自身**：复制一份最小配置目录 → 用它启动带 CDP 端口的浏览器实例
→ 通过 ``Network.getAllCookies`` 拿到明文 Cookie → 关掉实例、删掉副本。

⚠️ 副作用：为了让源配置文件可复制，会先结束同款浏览器进程（可关，见 ``kill`` 参数）。
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
import urllib.request
from contextlib import suppress
from pathlib import Path
from typing import Callable, List, Optional, Sequence

from ..errors import AuthError, DependencyError
from .cookies import Cookie, load_cookies, save_cookies

Log = Callable[[str], None]

BROWSERS = {
    "edge": {
        "exe": [
            r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
            r"C:\Program Files\Microsoft\Edge\Application\msedge.exe",
        ],
        "profile": ("LOCALAPPDATA", r"Microsoft\Edge\User Data"),
        "process": "msedge.exe",
    },
    "chrome": {
        "exe": [
            r"C:\Program Files\Google\Chrome\Application\chrome.exe",
            r"C:\Program Files (x86)\Google\Chrome\Application\chrome.exe",
        ],
        "profile": ("LOCALAPPDATA", r"Google\Chrome\User Data"),
        "process": "chrome.exe",
    },
}


def _find_exe(browser: str) -> str:
    for cand in BROWSERS[browser]["exe"]:
        if Path(cand).exists():
            return cand
    raise DependencyError(f"未找到 {browser} 可执行文件，请确认已安装。")


def _profile_dir(browser: str) -> Path:
    env, rel = BROWSERS[browser]["profile"]
    return Path(os.environ.get(env, str(Path.home()))) / rel


def _kill(browser: str, log: Log) -> None:
    proc = BROWSERS[browser]["process"]
    log(f"结束 {proc} 进程（脚本退出后可重新打开浏览器）…")
    subprocess.run(["taskkill", "/F", "/IM", proc], capture_output=True)
    time.sleep(1.5)


def _copy_minimal_profile(browser: str, dest: Path, log: Log) -> None:
    src = _profile_dir(browser)
    if not src.exists():
        raise AuthError(f"未找到 {browser} 配置目录：{src}")
    (dest / "Default" / "Network").mkdir(parents=True, exist_ok=True)
    pairs = [
        (src / "Local State", dest / "Local State"),
        (src / "Default" / "Preferences", dest / "Default" / "Preferences"),
    ]
    for name in ("Cookies", "Cookies-wal", "Cookies-journal"):
        pairs.append((src / "Default" / "Network" / name, dest / "Default" / "Network" / name))
    for s, d in pairs:
        if not s.exists():
            continue
        for _ in range(10):
            try:
                shutil.copyfile(s, d)
                break
            except OSError:
                _kill(browser, log)
                time.sleep(1)
    log("已复制最小登录态副本（含 Cookies-wal，避免登录态丢失）")


def _launch(browser: str, profile: Path, port: int, log: Log) -> subprocess.Popen:
    exe = _find_exe(browser)
    args = [
        exe,
        f"--remote-debugging-port={port}",
        "--remote-allow-origins=*",
        f"--user-data-dir={profile}",
        "--no-first-run",
        "--no-default-browser-check",
        "--disable-extensions",
        "about:blank",
    ]
    proc = subprocess.Popen(args, creationflags=0x00000008 if sys.platform == "win32" else 0)
    for _ in range(30):
        time.sleep(1)
        try:
            urllib.request.urlopen(f"http://127.0.0.1:{port}/json/version", timeout=3).read()
            log("调试端口就绪")
            return proc
        except Exception:  # noqa: BLE001
            continue
    proc.kill()
    raise AuthError("浏览器调试端口未就绪（可能被安全软件拦截）")


def _get_all_cookies(port: int) -> List[Cookie]:
    try:
        import websocket  # type: ignore
    except ImportError as exc:  # pragma: no cover
        raise DependencyError("需要 websocket-client：pip install 'lms2notes[browser]'") from exc

    with urllib.request.urlopen(f"http://127.0.0.1:{port}/json/list", timeout=10) as resp:
        targets = json.loads(resp.read().decode("utf-8"))
    pages = [t for t in targets if t.get("type") == "page"]
    if not pages:
        raise AuthError("没有可用的页面目标")
    ws = websocket.create_connection(pages[0]["webSocketDebuggerUrl"], timeout=30)
    try:
        ws.send(json.dumps({"id": 1, "method": "Network.getAllCookies"}))
        while True:
            msg = json.loads(ws.recv())
            if msg.get("id") == 1:
                if "error" in msg:
                    raise AuthError(f"读取 Cookie 失败：{msg['error']}")
                return list(msg.get("result", {}).get("cookies", []))
    finally:
        with suppress(Exception):
            ws.close()


def capture_cookies(
    domain_suffixes: Sequence[str] = ("xjtu.edu.cn",),
    *,
    browser: str = "edge",
    port: int = 9222,
    kill: bool = True,
    log: Optional[Log] = None,
) -> List[Cookie]:
    """借浏览器导出指定域名的明文 Cookie。"""
    if sys.platform != "win32":
        raise AuthError("自动导出登录态目前仅支持 Windows；其它平台请用 --cookie-file 导入。")
    if browser not in BROWSERS:
        raise AuthError(f"不支持的浏览器：{browser}（可选 {', '.join(BROWSERS)}）")
    say: Log = log or (lambda m: None)

    with tempfile.TemporaryDirectory(prefix="lms2notes-") as td:
        profile = Path(td) / "profile"
        if kill:
            _kill(browser, say)
        _copy_minimal_profile(browser, profile, say)
        proc = _launch(browser, profile, port, say)
        try:
            raw = _get_all_cookies(port)
        finally:
            subprocess.run(["taskkill", "/F", "/IM", BROWSERS[browser]["process"]], capture_output=True)
            with suppress(Exception):
                proc.kill()

    picked = [
        c for c in raw
        if any(str(c.get("domain", "")).endswith(sfx) for sfx in domain_suffixes)
    ]
    if not picked:
        raise AuthError(
            "没有抓到目标站点的 Cookie：请先在浏览器里正常登录一次，再运行本命令。"
        )
    say(f"已抓到 {len(picked)} 条 Cookie")
    return picked


def login_via_browser(
    cookies_file: Path,
    domain_suffixes: Sequence[str] = ("xjtu.edu.cn",),
    *,
    browser: str = "edge",
    port: int = 9222,
    kill: bool = True,
    log: Optional[Log] = None,
) -> List[Cookie]:
    cookies = capture_cookies(
        domain_suffixes, browser=browser, port=port, kill=kill, log=log
    )
    save_cookies(cookies, cookies_file)
    return cookies


def resave(src: Path, dest: Path) -> List[Cookie]:
    """把已有登录态另存一份（沿用相同格式）。"""
    cookies = load_cookies(src)
    save_cookies(cookies, dest)
    return cookies
