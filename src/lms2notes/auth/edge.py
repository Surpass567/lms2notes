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


def login_with_dedicated_profile(
    cookies_file: Path,
    domain_suffixes: Sequence[str] = ("xjtu.edu.cn",),
    *,
    browser: str = "edge",
    port: int = 9222,
    url: str = "https://lms.xjtu.edu.cn",
    timeout: float = 300.0,
    keep_open: bool = True,
    log: Optional[Log] = None,
) -> List[Cookie]:
    """推荐方式：用**专用配置目录**正常启动浏览器，让用户在里面登录，再从 CDP 读 Cookie。

    相比「杀掉浏览器 → 复制配置 → 用副本启动」：
    * 不会关掉用户正在用的浏览器和标签页；
    * Cookie 由**同一个浏览器实例**自行解密（Edge 136+ 的 app-bound 加密 v20 下，
      复制出来的配置目录可能直接失效甚至被清空）；
    * 只需要普通启动，不依赖 DETACHED_PROCESS（容易被安全软件拦）。

    浏览器会留在前台让你手动登录（比如扫码 / 密码 + 二次验证），
    本函数轮询直到检测到登录态，或超时。
    """
    if sys.platform != "win32":
        raise AuthError("自动导出登录态仅支持 Windows；其它平台请用 --cookie-file 导入。")
    if browser not in BROWSERS:
        raise AuthError(f"不支持的浏览器：{browser}（可选 {', '.join(BROWSERS)}）")
    say: Log = log or (lambda m: None)

    profile = cookies_file.parent / f"{browser}-profile"
    profile.mkdir(parents=True, exist_ok=True)
    exe = _find_exe(browser)
    args = [
        exe,
        f"--remote-debugging-port={port}",
        "--remote-allow-origins=*",
        f"--user-data-dir={profile}",
        "--no-first-run",
        "--no-default-browser-check",
        url,
    ]
    say(f"启动专用浏览器配置：{profile}")
    say("请在打开的窗口里完成登录（扫码/密码），脚本会自检测到登录态…")
    proc = subprocess.Popen(args)

    deadline = time.time() + timeout
    last_hint = 0.0
    cookies: List[Cookie] = []
    try:
        _wait_cdp(port, timeout=60)
        while time.time() < deadline:
            time.sleep(3)
            try:
                raw = _get_all_cookies(port)
            except Exception as exc:  # noqa: BLE001 - 窗口可能还在加载
                if time.time() - last_hint > 20:
                    say(f"（等待中：{type(exc).__name__}）")
                    last_hint = time.time()
                continue
            picked = [c for c in raw if any(str(c.get("domain", "")).endswith(s) for s in domain_suffixes)]
            if _looks_logged_in(picked):
                verdict = _verify_cookies(picked, url.rsplit("/course/", 1)[0] or url)
                if verdict is False:
                    if time.time() - last_hint > 20:
                        say("还没登录成功（接口返回 401），请在窗口里完成登录…")
                        last_hint = time.time()
                    continue
                cookies = picked
                say(f"检测到登录态：{len(picked)} 条 Cookie"
                    + ("（已通过接口验证）" if verdict else "（接口不支持验证，按 Cookie 判断）"))
                break
        else:
            raise AuthError(
                f"等待登录超时（{int(timeout)} 秒）。可在窗口里登录后重试，"
                "或先用浏览器扩展导出 cookies.txt 再 --cookie-file 导入。"
            )
    finally:
        if keep_open:
            say("浏览器保持打开；确认无误后可自行关闭。")
        else:
            with suppress(Exception):
                proc.terminate()

    save_cookies(cookies, cookies_file)
    return cookies


def _looks_logged_in(cookies: Sequence[Cookie]) -> bool:
    """出现任一「会话类」Cookie 就认为可能已登录（还要再做服务端验证）。"""
    names = {str(c.get("name", "")) for c in cookies}
    return any(n in names for n in ("session", "SESSION", "JSESSIONID", "role_token", "TGC"))


def _verify_cookies(cookies: Sequence[Cookie], lms_base: str, timeout: float = 15.0) -> Optional[bool]:
    """用登录态真打一个需要鉴权的接口。

    返回 True=已验证可用；False=明确无效（401）；None=无法判断（接口不存在/网络问题）。
    仅凭 Cookie 名字判断容易把「登录页的 SESSION」当成成功，所以加这一步。
    """
    if not cookies:
        return False
    try:
        import requests

        session = requests.Session()
        for c in cookies:
            try:
                session.cookies.set(str(c["name"]), str(c.get("value", "")),
                                    domain=str(c.get("domain", "")) or None,
                                    path=str(c.get("path", "/")) or "/")
            except Exception:  # noqa: BLE001
                continue
        resp = session.get(f"{lms_base}/api/my-courses", timeout=timeout,
                           headers={"Accept": "application/json, text/plain, */*"})
        if resp.status_code == 200:
            return True
        if resp.status_code == 401:
            return False
        return None
    except Exception:  # noqa: BLE001
        return None


def _wait_cdp(port: int, timeout: float = 60.0) -> None:
    deadline = time.time() + timeout
    while time.time() < deadline:
        try:
            urllib.request.urlopen(f"http://127.0.0.1:{port}/json/version", timeout=3).read()
            return
        except Exception:  # noqa: BLE001
            time.sleep(1)
    raise AuthError(
        "浏览器调试端口未就绪：可能被安全软件/策略拦截。"
        "可换 --port 9333，或用 --mode copy / --cookie-file 兜底。"
    )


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
