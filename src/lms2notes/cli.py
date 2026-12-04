"""命令行入口。

设计原则：
* 不 import 任何重型依赖（torch / funasr / cv2），只有真正跑到那一步才加载 —— 这样
  ``lms2notes --help`` 永远秒开，同学装不装 ASR 依赖都能先用下载功能；
* 每类可预期错误都给一句人话提示与退出码。
"""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
from datetime import date as date_cls
from pathlib import Path
from typing import Dict, List, Optional, Sequence

import requests

from . import __version__, layout
from .auth import (
    build_session,
    expired,
    import_cookies_file,
    load_cookies,
    login_via_browser,
    login_with_dedicated_profile,
    save_cookies,
    summarize,
)
from .auth import headers as headers_mod
from .config import Settings
from .download import download as download_track
from .download import lesson_slug, track_filename
from .errors import AuthError, DependencyError, Lms2NotesError, ProviderError
from .logging_utils import ProgressPrinter, get_logger, setup_logging
from .models import Lesson
from .providers import get_provider_class
from .providers.xjtu import pick_screen_tracks

EXIT_OK, EXIT_ERR, EXIT_USAGE, EXIT_AUTH, EXIT_DEP = 0, 1, 2, 3, 4

log = get_logger("cli")


# ---------------------------------------------------------------- 参数
def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        prog="lms2notes",
        description="思源学堂课堂回放 → 逐句讲稿 + PPT 对照（CLI）",
        epilog="示例：lms2notes login && lms2notes all --course 33644 --only 1,2",
    )
    p.add_argument("-V", "--version", action="version", version=f"lms2notes {__version__}")
    p.add_argument("--home", help="状态目录（默认 ~/.lms2notes）")
    p.add_argument("-v", "--verbose", action="store_true", help="输出调试日志")
    p.add_argument("--course", type=int, default=0, help="课程 ID（课程页 URL 里的数字）")
    p.add_argument("--provider", default="xjtu", help="平台实现（默认 xjtu）")
    p.add_argument("--fixes", help="术语纠错表 JSON（默认 <home>/fixes.json）")
    # 处理参数（映射到 Settings，文档里提到的都在这里）
    p.add_argument("--chunk-seconds", type=int, help="音频分块时长（默认 300 秒）")
    p.add_argument("--frame-interval", type=float, help="抽帧间隔秒（默认 5.0，可设 1~2 提高翻页精度）")
    p.add_argument("--dup-threshold", type=int, help="帧去重灵敏度（默认 6，越大越宽松）")
    p.add_argument("--device", choices=["auto", "cpu", "cuda", "mps"], help="转写设备（默认 auto）")
    p.add_argument("--export-slides", action="store_true", help="额外导出每页幻灯片图片到 <out>/slides/")
    p.add_argument("--no-refine", action="store_true", help="关闭翻页边界局部细扫（更快）")
    p.add_argument("--new-only", action="store_true", help="只处理还没有输出 Markdown 的讲次")
    p.add_argument("--layout", choices=["flat", "lesson", "course"], default="flat",
                   help="输出组织方式：flat=全平铺；lesson=每讲一目录；course=课程/讲次 两级并生成 INDEX.md")
    p.add_argument("--course-name", help="course 布局下用作课程目录名（默认用课程 ID）")
    p.add_argument("--min-stable-frames", type=int, help="去重要求画面稳定 N 帧才算新页（默认 2）")
    p.add_argument("--no-verify-tracks", action="store_true", help="跳过「抽帧校验是否 PPT 画面」")
    p.add_argument("--crop-hash", action="store_true", help="去重前裁掉上下水印区域（更敏感，实测页数会偏多）")
    # 接口 / 认证
    p.add_argument("--lms-base", help="LMS 基地址（新版思源学堂：https://lms-new.xjtu.edu.cn）")
    p.add_argument("--rms-base", help="RMS 基地址（默认 https://rms-v5.xjtu.edu.cn）")
    p.add_argument("--header", action="append", default=[], metavar="'Name: Value'",
                   help="自定义请求头（可重复）。新版学堂用 x-session-id 之类，不走 Cookie")
    p.add_argument("--headers-file", help="从 JSON 文件加载自定义请求头")
    p.add_argument("--no-probe-lms", action="store_true", help="不在多个 LMS 域名间自动探测")
    # 其它
    p.add_argument("--title", help="输出文件名用的标题（默认用视频文件名）")
    p.add_argument("--min-duration", type=float, help="停留短于该秒数的幻灯片合并到相邻页（默认 0=不合并）")
    p.add_argument("--quiet", action="store_true", help="只输出 WARNING 及以上")
    p.add_argument("--fast-exit", action="store_true",
                   help="完成即硬退出（绕过第三方库清理，规避 Windows 上『成功却返回 1』）")
    p.add_argument("--progress-json", action="store_true",
                   help="进度以 JSON 行输出（便于脚本解析）")
    sub = p.add_subparsers(dest="command", required=True)

    # login
    sp = sub.add_parser("login", help="导出/导入登录态")
    sp.add_argument("--mode", choices=["profile", "copy", "file", "curl"], default="profile",
                    help="profile=专用浏览器配置（推荐）；copy=旧方案；file=导入 cookies；"
                         "curl=解析「Copy as cURL」文本（新版学堂用这个）")
    sp.add_argument("--browser", default="edge", choices=["edge", "chrome"])
    sp.add_argument("--port", type=int, default=9222)
    sp.add_argument("--url", default="https://lms.xjtu.edu.cn", help="登录窗口打开的地址")
    sp.add_argument("--timeout", type=float, default=300.0, help="等待登录的秒数")
    sp.add_argument("--keep-open", action="store_true", help="导出后不关闭专用浏览器窗口")
    sp.add_argument("--no-kill", action="store_true", help="copy 模式下不要结束已运行的浏览器")
    sp.add_argument("--cookie-file", help="导入已有 cookies（JSON 列表或 Netscape cookies.txt）")
    sp.add_argument("--curl-file", help="--mode curl：浏览器「Copy as cURL」保存的文本")
    sp.add_argument("--domain", default="xjtu.edu.cn", help="只保留该域名后缀的 Cookie")

    # logout
    sub.add_parser("logout", help="清除登录态（cookies + 自定义请求头）")

    # courses
    sp = sub.add_parser("courses", help="列出「我选的课程」及其课程 ID（不用自己找 URL）")
    sp.add_argument("--json", action="store_true")

    # list
    sp = sub.add_parser("list", help="列出课程里的回放课")
    sp.add_argument("--json", action="store_true", help="以 JSON 输出")

    # download
    sp = sub.add_parser("download", help="下载回放（默认只取电脑/PPT 轨）")
    _add_selection(sp)
    sp.add_argument("--out", default="downloads", help="输出目录（默认 ./downloads）")
    sp.add_argument("--both", action="store_true", help="两条轨都下（教室画面 + 电脑画面）")
    sp.add_argument("--list-tracks", action="store_true",
                    help="只列轨道（数量/大小/label），不下载——避免误下 1GB 才发现选错轨")

    # all
    sp = sub.add_parser("all", help="一键：列出 → 下载 → 转写 → 生成对照稿")
    _add_selection(sp)
    sp.add_argument("--out", default="notes", help="输出目录（默认 ./notes）")
    sp.add_argument("--video-dir", help="视频缓存目录（默认 <home>/videos）")
    sp.add_argument("--force", action="store_true", help="忽略中间缓存，全部重算")
    sp.add_argument("--keep-frames", action="store_true", help="保留抽出来的帧图")

    # transcribe（本地视频）
    sp = sub.add_parser("transcribe", help="处理本地视频（手动下载的同学用这个）")
    sp.add_argument("videos", nargs="+", help="一个或多个视频文件")
    sp.add_argument("--out", default="notes", help="输出目录（默认 ./notes）")
    sp.add_argument("--force", action="store_true")
    sp.add_argument("--keep-frames", action="store_true")

    # align
    sp = sub.add_parser("align", help="从缓存重建 Markdown（不重跑转写/OCR）")
    sp.add_argument("slug", nargs="*", help="要重建的 slug（省略=全部）")
    sp.add_argument("--out", default="notes")

    # outline
    sp = sub.add_parser("outline", help="从已有的 PPT 对照稿提炼课程提纲（*_提纲.md）")
    sp.add_argument("paths", nargs="*", help="对照稿文件或目录（省略=当前目录）")
    sp.add_argument("--out", help="提纲输出目录（默认与原稿同目录）")

    # doctor
    sub.add_parser("doctor", help="环境自检")

    # gui
    sub.add_parser("gui", help="启动图形界面")
    return p


def _add_selection(sp: argparse.ArgumentParser) -> None:
    sp.add_argument("--only", help="只处理这些序号，如 1,3-5（对应 list 的输出）")
    sp.add_argument("--all", action="store_true", help="处理全部（默认行为）")
    sp.add_argument("--date", help="只处理该日期的课，如 2026-11-20")
    sp.add_argument("--from", dest="date_from", help="起始日期（含），如 2026-11-01")
    sp.add_argument("--to", dest="date_to", help="结束日期（含），如 2026-11-30")
    sp.add_argument("--match", help="标题包含该关键词的讲次（如「实验」「复习」）")


def parse_indices(spec: Optional[str]) -> Optional[List[int]]:
    """解析 ``1,3-5`` → [1,3,4,5]；空表示全部。"""
    if not spec:
        return None
    out: List[int] = []
    for part in spec.replace("，", ",").split(","):
        part = part.strip()
        if not part:
            continue
        if "-" in part:
            lo, _, hi = part.partition("-")
            if lo.strip().isdigit() and hi.strip().isdigit():
                out.extend(range(int(lo), int(hi) + 1))
        elif part.isdigit():
            out.append(int(part))
    return sorted(set(out)) or None


# ---------------------------------------------------------------- 上下文
def make_settings(args: argparse.Namespace) -> Settings:
    overrides: Dict[str, object] = {
        "course_id": int(getattr(args, "course", 0) or 0),
        "keep_frames": bool(getattr(args, "keep_frames", False)),
        "fixes_file": str(getattr(args, "fixes", "") or ""),
        "export_slides": bool(getattr(args, "export_slides", False)),
        "refine_boundaries": not bool(getattr(args, "no_refine", False)),
        "layout": str(getattr(args, "layout", "flat") or "flat"),
        "course_name": str(getattr(args, "course_name", "") or ""),
        "verify_tracks": not bool(getattr(args, "no_verify_tracks", False)),
        "crop_hash": bool(getattr(args, "crop_hash", False)),
        "quiet": bool(getattr(args, "quiet", False)),
    }
    for key, attr in (("chunk_seconds", "chunk_seconds"), ("frame_interval", "frame_interval"),
                      ("dup_threshold", "dup_threshold"), ("device", "device"),
                      ("min_stable_frames", "min_stable_frames"),
                      ("min_duration", "min_duration")):
        value = getattr(args, attr, None)
        if value is not None:
            overrides[key] = value
    for key, attr in (("lms_base", "lms_base"), ("rms_base", "rms_base")):
        value = getattr(args, attr, None)
        if value:
            overrides[key] = str(value)
    home = Path(args.home).expanduser().resolve() if args.home else None
    settings = Settings.load(home=home, overrides=overrides)

    # 自定义请求头：命令行 > 文件 > config.json
    cli_headers = headers_mod.from_cli_args(getattr(args, "header", []) or [])
    file_headers: Dict[str, str] = {}
    explicit_file = getattr(args, "headers_file", None)
    if explicit_file:
        file_headers = headers_mod.parse_curl(Path(explicit_file).read_text(encoding="utf-8"))
        if not file_headers:
            file_headers = headers_mod.load(Path(explicit_file))
    stored = headers_mod.load(settings.headers_file)
    merged = headers_mod.merge(stored, file_headers, cli_headers)
    if merged:
        settings.headers = merged
    settings.probe_lms = not bool(getattr(args, "no_probe_lms", False))
    _configure_logging(settings, verbose=bool(getattr(args, "verbose", False)))
    settings.inject_ffmpeg_path()
    return settings


def _configure_logging(settings: Settings, verbose: bool = False) -> None:
    """按 --quiet / --verbose 调日志级别，并压掉第三方进度条噪声。"""
    level = "DEBUG" if verbose else ("WARNING" if settings.quiet else "INFO")
    from .logging_utils import set_level

    set_level(level)
    # tqdm / huggingface / modelscope 的进度条会把 stdout 刷成上万行
    os.environ.setdefault("TQDM_DISABLE", "1")
    os.environ.setdefault("HF_HUB_DISABLE_PROGRESS_BARS", "1")
    os.environ.setdefault("TRANSFORMERS_VERBOSITY", "error")
    os.environ.setdefault("MODELSCOPE_LOG_LEVEL", "40")


def make_provider(settings: Settings, provider_name: str):
    cookies = load_cookies(settings.cookies_file) if settings.cookies_file.exists() else []
    if not cookies and not settings.headers:
        raise AuthError(
            "没有可用的登录态：既没有 cookies.json，也没有自定义请求头。\n"
            "老版学堂用 `lms2notes login`；新版学堂（lms-new）请用 "
            "`lms2notes login --mode curl --curl-file req.txt`。"
        )
    if cookies and expired(cookies):
        log.warning("检测到会话 Cookie 可能已过期，若接口报 401 请重新 login")
    session = build_session(cookies, settings.user_agent, settings.timeout, settings.headers)
    cls = get_provider_class(provider_name)
    return cls(session, settings)


# ---------------------------------------------------------------- 命令
def cmd_login(args: argparse.Namespace) -> int:
    settings = make_settings(args)

    # --mode curl：解析浏览器「Copy as cURL」文本（新版学堂用 x-session-id 头）
    if args.mode == "curl" or args.curl_file:
        if not args.curl_file:
            log.error("--mode curl 需要同时给 --curl-file（浏览器 Copy as cURL 保存的文本）")
            return EXIT_USAGE
        text = Path(args.curl_file).expanduser().read_text(encoding="utf-8", errors="replace")
        parsed = headers_mod.parse_curl(text)
        if not parsed:
            log.error("没从文件里解析到任何请求头。请确认复制的是 cURL 命令（bash 或 cmd 格式）。")
            return EXIT_USAGE
        headers_mod.save(settings.headers_file, parsed)
        url = headers_mod.find_url(text)
        log.info("已保存 %d 个请求头：%s", len(parsed), headers_mod.important(parsed))
        log.info("文件：%s", settings.headers_file)
        if url:
            base = "/".join(url.split("/")[:3])
            log.info("请求地址来自：%s", base)
            if base != settings.lms_base.rstrip("/"):
                log.warning(
                    "该 cURL 的域名是 %s，与当前 LMS 基地址 %s 不同；"
                    "请加 --lms-base %s（或写入 config.json）", base, settings.lms_base, base,
                )
        cookies = headers_mod.parse_cookie_string(text)
        if cookies:
            save_cookies(cookies, settings.cookies_file)
            log.info("同时从 cURL 里提取到 %d 条 Cookie 并保存", len(cookies))
        log.info("验证：lms2notes %s list", f"--lms-base {base}" if url else "")
        return EXIT_OK

    if args.mode == "file" or args.cookie_file:
        if not args.cookie_file:
            log.error("--mode file 需要同时给 --cookie-file cookies.txt")
            return EXIT_USAGE
        cookies = import_cookies_file(Path(args.cookie_file).expanduser(), settings.cookies_file)
        log.info("已导入登录态：%s → %s", summarize(cookies), settings.cookies_file)
        return EXIT_OK

    if args.mode == "copy":
        cookies = login_via_browser(
            settings.cookies_file,
            domain_suffixes=(args.domain,),
            browser=args.browser,
            port=args.port,
            kill=not args.no_kill,
            log=lambda msg: log.info("%s", msg),
        )
    else:
        cookies = login_with_dedicated_profile(
            settings.cookies_file,
            domain_suffixes=(args.domain,),
            browser=args.browser,
            port=args.port,
            url=args.url,
            timeout=args.timeout,
            keep_open=args.keep_open,
            log=lambda msg: log.info("%s", msg),
        )
    log.info("登录态已保存：%s", summarize(cookies))
    log.info("文件：%s", settings.cookies_file)
    return EXIT_OK


def cmd_logout(args: argparse.Namespace) -> int:
    settings = make_settings(args)
    removed = []
    for path in (settings.cookies_file, settings.headers_file):
        if path.exists():
            path.unlink()
            removed.append(path.name)
    if removed:
        log.info("已清除：%s", ", ".join(removed))
    else:
        log.info("没有需要清除的登录态")
    return EXIT_OK


def _parse_course_list(payload: object) -> List[Dict[str, object]]:
    """兼容几种常见返回结构，抽出 [{id, name, ...}]。"""
    raw = payload
    if isinstance(raw, dict):
        for key in ("courses", "data", "items", "list"):
            if isinstance(raw.get(key), (list, dict)):
                raw = raw[key]
                break
    if isinstance(raw, dict):
        raw = [{"id": k, "name": v} for k, v in raw.items() if str(k).isdigit()]
    out: List[Dict[str, object]] = []
    for item in raw if isinstance(raw, list) else []:
        if not isinstance(item, dict):
            continue
        cid = item.get("id") or item.get("course_id") or item.get("courseId")
        name = item.get("name") or item.get("title") or item.get("course_name") or ""
        try:
            out.append({"id": int(cid), "name": str(name)})
        except (TypeError, ValueError):
            continue
    return out


def cmd_courses(args: argparse.Namespace) -> int:
    settings = make_settings(args)
    cookies = load_cookies(settings.cookies_file)
    session = build_session(cookies, settings.user_agent, settings.timeout)
    candidates = ["/api/my-courses", "/api/courses/mine", "/api/courses?role=student"]
    payload = None
    for path in candidates:
        try:
            resp = session.get(settings.lms_base + path,
                               headers={"Accept": "application/json, text/plain, */*"})
        except requests.RequestException as exc:
            log.warning("请求 %s 失败：%s", path, exc)
            continue
        if resp.status_code == 401:
            raise AuthError("登录态无效（HTTP 401），请重新 login。")
        if resp.status_code == 200:
            try:
                payload = resp.json()
                break
            except ValueError:
                continue
    if payload is None:
        raise ProviderError(
            "没有找到可用的「我的课程」接口。请直接用课程页 URL 里的数字：" 
            "lms.xjtu.edu.cn/course/<课程ID>/index → --course <课程ID>"
        )
    courses = _parse_course_list(payload)
    if not courses:
        raise ProviderError("接口返回里没有解析到课程，请用 --course <课程ID> 手动指定。")
    if args.json:
        print(json.dumps(courses, ensure_ascii=False, indent=2))
        return EXIT_OK
    print(f"共 {len(courses)} 门课：\n")
    for c in courses:
        print(f"  {c['id']:<8} {c['name']}")
    print("\n下一步：lms2notes --course <上面的 ID> list")
    return EXIT_OK


def cmd_list(args: argparse.Namespace) -> int:
    settings = make_settings(args)
    provider = make_provider(settings, args.provider)
    lessons = provider.list_lessons()
    if args.json:
        print(json.dumps(
            [{"index": l.index, "lesson_id": l.lesson_id, "title": l.title,
              "start_time": l.start_time} for l in lessons],
            ensure_ascii=False, indent=2))
        return EXIT_OK
    if not lessons:
        print("这门课下没有找到回放（需要老师已上传/生成回放）。")
        return EXIT_OK
    print(f"课程 {settings.course_id}：{len(lessons)} 节回放\n")
    for lesson in lessons:
        print(f"  [{lesson.index:02d}] {lesson.title}")
    print("\n下一步：lms2notes all --only 1,2   或   lms2notes download --only 1,2")
    return EXIT_OK


def _select(lessons: Sequence[Lesson], only: Optional[str]) -> List[Lesson]:
    wanted = parse_indices(only)
    if not wanted:
        return list(lessons)
    chosen = [l for l in lessons if l.index in wanted]
    missing = set(wanted) - {l.index for l in chosen}
    if missing:
        log.warning("这些序号不存在：%s", sorted(missing))
    return chosen


_DATE_RE = re.compile(r"(\d{4})-(\d{2})-(\d{2})")


def _lesson_date(lesson: Lesson) -> Optional[date_cls]:
    """从 start_time 或标题里抠出日期（标题形如 ``… 2026-11-20 10:10:00-11:00:00``）。"""
    for text in (lesson.start_time or "", lesson.title or ""):
        match = _DATE_RE.search(text)
        if match:
            try:
                return date_cls(int(match.group(1)), int(match.group(2)), int(match.group(3)))
            except ValueError:
                continue
    return None


def _parse_day(value: Optional[str]) -> Optional[date_cls]:
    if not value:
        return None
    match = _DATE_RE.search(value)
    if not match:
        raise ValueError(f"日期格式应为 YYYY-MM-DD：{value}")
    return date_cls(int(match.group(1)), int(match.group(2)), int(match.group(3)))


def _select_by_filters(
    lessons: Sequence[Lesson],
    *,
    date: Optional[date_cls] = None,
    date_from: Optional[date_cls] = None,
    date_to: Optional[date_cls] = None,
    match: Optional[str] = None,
) -> List[Lesson]:
    """按日期/关键词筛选讲次，避免用户数 ``[35]``、``[36]``。

    日期既接受 ``datetime.date``，也接受 ``2026-11-20`` 字符串（内部解析）。
    """
    date = _parse_day(date) if isinstance(date, str) else date
    date_from = _parse_day(date_from) if isinstance(date_from, str) else date_from
    date_to = _parse_day(date_to) if isinstance(date_to, str) else date_to
    out = list(lessons)
    if date is not None:
        out = [x for x in out if _lesson_date(x) == date]
    if date_from is not None:
        out = [x for x in out if (_lesson_date(x) or date_cls.min) >= date_from]
    if date_to is not None:
        out = [x for x in out if (_lesson_date(x) or date_cls.max) <= date_to]
    if match:
        needle = match.lower()
        out = [x for x in out if needle in (x.title or "").lower()]
    return out


def _apply_filters(
    lessons: Sequence[Lesson],
    args: argparse.Namespace,
    *,
    date_alias: str = "date",
) -> List[Lesson]:
    """把 --date/--from/--to/--match 应用到讲次列表，并打日志说明筛掉了多少。"""
    try:
        filtered = _select_by_filters(
            lessons,
            date=_parse_day(getattr(args, date_alias, None)),
            date_from=_parse_day(getattr(args, "date_from", None)),
            date_to=_parse_day(getattr(args, "date_to", None)),
            match=getattr(args, "match", None),
        )
    except ValueError as exc:
        log.error("%s", exc)
        return []
    if len(filtered) != len(lessons):
        log.info("按日期/关键词筛选：%d → %d 讲", len(lessons), len(filtered))
    if not filtered:
        log.warning("没有符合条件的讲次（用 list 看看标题里的日期？）")
    return filtered


def _pick_lessons(
    lessons: Sequence[Lesson], args: argparse.Namespace, *, date_alias: str = "date"
) -> List[Lesson]:
    """先按 --only，再按日期/关键词过滤。"""
    return _apply_filters(_select(lessons, getattr(args, "only", None)), args,
                          date_alias=date_alias)


def cmd_download(args: argparse.Namespace) -> int:
    settings = make_settings(args)
    provider = make_provider(settings, args.provider)
    lessons = _pick_lessons(provider.list_lessons(), args)

    # 预检：只列轨道，不下载（避免下了 1GB 才发现选错轨）
    if getattr(args, "list_tracks", False):
        for lesson in lessons:
            tracks = provider.resolve(lesson)
            print(f"[{lesson.index:02d}] {lesson.title}")
            for track in tracks:
                screen = pick_screen_tracks([track])[0] is track
                role = "电脑画面(PPT)" if screen else "教室画面"
                print(f"     - {role:<12} {track.size_gb:5.2f} GB  label={track.label:<10} {track.filename[:50]}")
        return EXIT_OK

    out = Path(args.out).expanduser()
    out.mkdir(parents=True, exist_ok=True)
    printer = ProgressPrinter()
    for lesson in lessons:
        tracks = provider.resolve(lesson)
        chosen = tracks if args.both else pick_screen_tracks(tracks)
        for track in chosen:
            dest = out / track_filename(lesson, track)
            printer(f"[{lesson.index:02d}] {track.kind} ", None, track.filename)
            download_track(track, dest, progress=lambda d, t, _l=lesson: printer(
                f"[{_l.index:02d}] 下载", (d / t) if t else None, f"{d / 1024 ** 3:.2f} GB"))
            print(f"  → {dest}")
    print("\n全部完成。")
    return EXIT_OK


def cmd_outline(args: argparse.Namespace) -> int:
    """从已有的 PPT 对照稿提炼提纲（不需要重新转写/OCR）。"""
    from .outline import outline_for

    out_dir = Path(args.out).expanduser().resolve() if args.out else None
    targets: List[Path] = []
    for raw in (args.paths or ["."]):
        path = Path(raw).expanduser().resolve()
        if path.is_dir():
            targets.extend(sorted(path.rglob("*_PPT对照.md")))
        elif path.is_file():
            targets.append(path)
        else:
            log.warning("找不到：%s", path)
    if not targets:
        log.error("没有找到 *_PPT对照.md；先用 transcribe/all 生成对照稿，或用 outline <文件> 指定。")
        return EXIT_ERR
    for md in targets:
        try:
            target = outline_for(md, out_dir)
        except Exception as exc:  # noqa: BLE001
            log.warning("解析失败 %s（%s），跳过", md.name, type(exc).__name__)
            continue
        print(f"  {md.name} → {target.name}")
    print(f"\n共生成 {len(targets)} 份提纲")
    return EXIT_OK


def cmd_all(args: argparse.Namespace) -> int:
    from .pipeline import Pipeline  # 延迟导入：避免无 ASR 依赖时也被拖累

    settings = make_settings(args)
    provider = make_provider(settings, args.provider)
    lessons = _pick_lessons(provider.list_lessons(), args)
    out = Path(args.out).expanduser().resolve()
    video_dir = Path(args.video_dir).expanduser().resolve() if args.video_dir else settings.home / "videos"
    video_dir.mkdir(parents=True, exist_ok=True)
    out.mkdir(parents=True, exist_ok=True)

    printer = ProgressPrinter()
    pipeline = Pipeline(settings, provider, on_stage=printer)
    manifest_path = out / "manifest.json"
    manifest: List[Dict[str, object]] = []
    if manifest_path.exists():  # 合并历史，不覆盖
        try:
            old = json.loads(manifest_path.read_text(encoding="utf-8"))
            if isinstance(old, list):
                manifest = [x for x in old if isinstance(x, dict)]
        except (json.JSONDecodeError, OSError):
            manifest = []
    by_id = {str(x.get("lesson_id")): x for x in manifest if x.get("lesson_id")}

    skipped = 0
    course_label = settings.course_name or str(settings.course_id or "course")
    for lesson in lessons:
        if args.new_only and _already_done(out, lesson, settings):
            print(f"[{lesson.index:02d}] 已有输出，跳过（--new-only）")
            skipped += 1
            continue
        print(f"\n=== [{lesson.index:02d}] {lesson.title}")
        video = pipeline.fetch_lesson(lesson, video_dir)
        lesson_out = layout.resolve_out_dir(
            out, settings.layout, course=course_label, index=lesson.index,
            slug=lesson_slug(lesson), title=lesson.title,
        )
        arts = pipeline.process_video(video, lesson.title, out_dir=lesson_out, force=args.force)
        by_id[str(lesson.lesson_id)] = {
            "index": lesson.index, "lesson_id": lesson.lesson_id, "title": lesson.title,
            "video": str(video), "aligned": str(arts.aligned_md), "transcript": str(arts.transcript_md),
            "slides": arts.slides, "sentences": arts.sentences,
        }
        print("   " + arts.summary())

    merged = list(by_id.values())
    manifest_path.write_text(json.dumps(merged, ensure_ascii=False, indent=2), encoding="utf-8")
    index_path = layout.write_index(out, merged, course=course_label, layout=settings.layout)
    print(f"\n输出目录：{out}（共 {len(merged)} 讲有记录，本次跳过 {skipped} 讲）")
    print(f"索引：{index_path}")
    return EXIT_OK


def _already_done(out: Path, lesson: Lesson, settings: Settings) -> bool:
    """该讲次是否已经生成过对照稿（按布局 + slug 匹配）。"""
    course_label = settings.course_name or str(settings.course_id or "course")
    target = layout.resolve_out_dir(
        out, settings.layout, course=course_label, index=lesson.index,
        slug=lesson_slug(lesson), title=lesson.title,
    )
    slug = lesson_slug(lesson)
    return any(
        any(root.glob(f"{slug}*_PPT对照.md"))
        for root in (target, out, out / course_label)
    )


def cmd_transcribe(args: argparse.Namespace) -> int:
    from .pipeline import Pipeline

    settings = make_settings(args)
    out = Path(args.out).expanduser().resolve()
    pipeline = Pipeline(settings, None, on_stage=ProgressPrinter())
    done: List[Dict[str, object]] = []
    course_label = settings.course_name or "本地视频"
    for i, raw in enumerate(args.videos, 1):
        video = Path(raw).expanduser().resolve()
        if not video.exists():
            log.error("找不到文件：%s", video)
            continue
        title = getattr(args, "title", None) or video.stem
        print(f"\n=== {title}")
        lesson_out = layout.resolve_out_dir(
            out, settings.layout, course=course_label, index=i,
            slug=title, title=title,
        )
        arts = pipeline.process_video(video, title, out_dir=lesson_out, force=args.force)
        done.append({"index": i, "title": title, "aligned": str(arts.aligned_md),
                     "transcript": str(arts.transcript_md), "slides": arts.slides,
                     "sentences": arts.sentences})
        print("   " + arts.summary())
    if done:
        index_path = layout.write_index(out, done, course=course_label, layout=settings.layout)
        print(f"\n索引：{index_path}")
    print(f"输出目录：{out}")
    return EXIT_OK


def cmd_align(args: argparse.Namespace) -> int:
    from .pipeline import Pipeline

    settings = make_settings(args)
    out = Path(args.out).expanduser().resolve()
    pipeline = Pipeline(settings, None, on_stage=ProgressPrinter())
    slugs = args.slug or [p.name for p in settings.work_dir.iterdir() if p.is_dir()] if settings.work_dir.exists() else []
    if not slugs:
        log.error("没有可重建的缓存，请先跑 all / transcribe")
        return EXIT_ERR
    for slug in slugs:
        video = _find_video(settings, slug)
        if not video:
            log.warning("[%s] 找不到对应视频，跳过", slug)
            continue
        arts = pipeline.process_video(video, slug, out_dir=out, slug=slug)
        print("   " + arts.summary())
    return EXIT_OK


def _find_video(settings: Settings, slug: str) -> Optional[Path]:
    for base in (settings.home / "videos", Path.cwd() / "downloads"):
        if base.exists():
            for cand in base.glob(f"{slug}*"):
                if cand.suffix.lower() in {".mp4", ".mkv", ".flv", ".mov", ".ts"}:
                    return cand
    return None


def _init_console() -> None:
    """Windows 控制台默认 GBK，中文会变乱码；这里切到 UTF-8。"""
    if sys.platform == "win32":
        try:
            import ctypes

            ctypes.windll.kernel32.SetConsoleOutputCP(65001)
            ctypes.windll.kernel32.SetConsoleCP(65001)
        except Exception:  # noqa: BLE001
            pass
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")  # type: ignore[union-attr]
        sys.stderr.reconfigure(encoding="utf-8", errors="replace")  # type: ignore[union-attr]
    except Exception:  # noqa: BLE001
        pass


def cmd_doctor(args: argparse.Namespace) -> int:
    settings = make_settings(args)
    print(f"lms2notes {__version__}")
    frozen = getattr(sys, "frozen", False)
    print(f"Python {sys.version.split()[0]}  ({sys.platform})  运行模式："
          f"{'免安装(打包)' if frozen else '源码/pip'}")

    def check(label: str, fn) -> None:
        try:
            info = fn()
            print(f"  [OK]   {label}: {info}")
        except Exception as exc:  # noqa: BLE001
            print(f"  [MISS] {label}: {exc}")

    def mod_version(name: str, attr: str = "__version__") -> str:
        mod = __import__(name)
        return str(getattr(mod, attr, "已安装"))

    check("ffmpeg", lambda: settings.ffmpeg_path())
    check("requests", lambda: __import__("requests").__version__)
    check("websocket-client（浏览器登录）", lambda: mod_version("websocket"))
    check("funasr（语音转写）", lambda: mod_version("funasr"))
    check("rapidocr（PPT 识别）", lambda: mod_version("rapidocr_onnxruntime"))
    check("opencv（帧去重）", lambda: __import__("cv2").__version__)
    try:
        cookies = load_cookies(settings.cookies_file)
        print(f"  [OK]   登录态: {summarize(cookies)}")
    except Lms2NotesError as exc:
        print(f"  [MISS] 登录态: {exc}")
    try:
        print(f"  [INFO] 数据目录: {settings.home}")
        print(f"  [INFO] 模型目录: {settings.resolved_models_dir()}")
        print(f"  [INFO] 转写设备: {settings.resolved_device()}")
        print(f"  [INFO] 输出布局: {settings.layout}")
        from .auth.secure import describe as describe_cookies

        print(f"  [INFO] 登录态存储: {describe_cookies(settings.cookies_file)}")
    except Exception:  # noqa: BLE001
        pass
    return EXIT_OK


def cmd_gui(_args: argparse.Namespace) -> int:
    from .gui import main as gui_main

    return gui_main()


# ---------------------------------------------------------------- 入口
HANDLERS = {
    "login": cmd_login, "logout": cmd_logout, "list": cmd_list, "courses": cmd_courses, "download": cmd_download,
    "all": cmd_all, "transcribe": cmd_transcribe, "align": cmd_align, "outline": cmd_outline, "doctor": cmd_doctor,
    "gui": cmd_gui,
}


def main(argv: Optional[Sequence[str]] = None) -> int:
    _init_console()
    args = build_parser().parse_args(argv)
    if args.command != "gui":
        setup_logging(verbose=args.verbose)
    try:
        code = int(HANDLERS[args.command](args) or EXIT_OK)
        sys.stdout.flush()
        sys.stderr.flush()
        if getattr(args, "fast_exit", False):
            # torch/funasr 在 Windows 上退出时偶发崩溃会把退出码变成 1；
            # 明确要求时跳过清理阶段，保证「成功就是 0」。
            os._exit(code)
        return code
    except AuthError as exc:
        log.error("%s", exc)
        return EXIT_AUTH
    except DependencyError as exc:
        log.error("%s", exc)
        return EXIT_DEP
    except ProviderError as exc:
        log.error("%s", exc)
        return EXIT_ERR
    except Lms2NotesError as exc:
        log.error("%s", exc)
        return EXIT_ERR
    except KeyboardInterrupt:
        print("\n已中断。")
        return 130


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
