"""命令行入口。

设计原则：
* 不 import 任何重型依赖（torch / funasr / cv2），只有真正跑到那一步才加载 —— 这样
  ``lms2notes --help`` 永远秒开，同学装不装 ASR 依赖都能先用下载功能；
* 每类可预期错误都给一句人话提示与退出码。
"""

from __future__ import annotations

import argparse
import json
import sys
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
    summarize,
)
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
    sub = p.add_subparsers(dest="command", required=True)

    # login
    sp = sub.add_parser("login", help="导出/导入登录态")
    sp.add_argument("--mode", choices=["profile", "copy", "file"], default="profile",
                    help="profile=专用浏览器配置（推荐，不关你的浏览器）；copy=旧方案（会关浏览器）；file=导入 cookies")
    sp.add_argument("--browser", default="edge", choices=["edge", "chrome"])
    sp.add_argument("--port", type=int, default=9222)
    sp.add_argument("--url", default="https://lms.xjtu.edu.cn", help="登录窗口打开的地址")
    sp.add_argument("--timeout", type=float, default=300.0, help="等待登录的秒数")
    sp.add_argument("--keep-open", action="store_true", help="导出后不关闭专用浏览器窗口")
    sp.add_argument("--no-kill", action="store_true", help="copy 模式下不要结束已运行的浏览器")
    sp.add_argument("--cookie-file", help="导入已有 cookies（JSON 列表或 Netscape cookies.txt）")
    sp.add_argument("--domain", default="xjtu.edu.cn", help="只保留该域名后缀的 Cookie")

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

    # doctor
    sub.add_parser("doctor", help="环境自检")

    # gui
    sub.add_parser("gui", help="启动图形界面")
    return p


def _add_selection(sp: argparse.ArgumentParser) -> None:
    sp.add_argument("--only", help="只处理这些序号，如 1,3-5（对应 list 的输出）")
    sp.add_argument("--all", action="store_true", help="处理全部（默认行为）")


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
    }
    for key, attr in (("chunk_seconds", "chunk_seconds"), ("frame_interval", "frame_interval"),
                      ("dup_threshold", "dup_threshold"), ("device", "device"),
                      ("min_stable_frames", "min_stable_frames")):
        value = getattr(args, attr, None)
        if value is not None:
            overrides[key] = value
    home = Path(args.home).expanduser().resolve() if args.home else None
    return Settings.load(home=home, overrides=overrides)


def make_provider(settings: Settings, provider_name: str):
    cookies = load_cookies(settings.cookies_file)
    if expired(cookies):
        log.warning("检测到会话 Cookie 可能已过期，若接口报 401 请重新 login")
    session = build_session(cookies, settings.user_agent, settings.timeout)
    cls = get_provider_class(provider_name)
    return cls(session, settings)


# ---------------------------------------------------------------- 命令
def cmd_login(args: argparse.Namespace) -> int:
    settings = make_settings(args)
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


def cmd_download(args: argparse.Namespace) -> int:
    settings = make_settings(args)
    provider = make_provider(settings, args.provider)
    lessons = _select(provider.list_lessons(), args.only)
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


def cmd_all(args: argparse.Namespace) -> int:
    from .pipeline import Pipeline  # 延迟导入：避免无 ASR 依赖时也被拖累

    settings = make_settings(args)
    provider = make_provider(settings, args.provider)
    lessons = _select(provider.list_lessons(), args.only)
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
        print(f"\n=== {video.name}")
        lesson_out = layout.resolve_out_dir(
            out, settings.layout, course=course_label, index=i, slug=video.stem, title=video.stem,
        )
        arts = pipeline.process_video(video, video.stem, out_dir=lesson_out, force=args.force)
        done.append({"index": i, "title": video.stem, "aligned": str(arts.aligned_md),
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


def cmd_doctor(_args: argparse.Namespace) -> int:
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

    check("ffmpeg", lambda: Settings.load().ffmpeg_path())
    check("requests", lambda: __import__("requests").__version__)
    check("websocket-client（浏览器登录）", lambda: mod_version("websocket"))
    check("funasr（语音转写）", lambda: mod_version("funasr"))
    check("rapidocr（PPT 识别）", lambda: mod_version("rapidocr_onnxruntime"))
    check("opencv（帧去重）", lambda: __import__("cv2").__version__)
    try:
        settings = Settings.load()
        cookies = load_cookies(settings.cookies_file)
        print(f"  [OK]   登录态: {summarize(cookies)}")
    except Lms2NotesError as exc:
        print(f"  [MISS] 登录态: {exc}")
    try:
        settings = Settings.load()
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
    "login": cmd_login, "list": cmd_list, "courses": cmd_courses, "download": cmd_download,
    "all": cmd_all, "transcribe": cmd_transcribe, "align": cmd_align, "doctor": cmd_doctor,
    "gui": cmd_gui,
}


def main(argv: Optional[Sequence[str]] = None) -> int:
    _init_console()
    args = build_parser().parse_args(argv)
    if args.command != "gui":
        setup_logging(verbose=args.verbose)
    try:
        return int(HANDLERS[args.command](args) or EXIT_OK)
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
