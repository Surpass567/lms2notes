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

from . import __version__
from .auth import build_session, expired, import_cookies_file, load_cookies, login_via_browser, summarize
from .config import Settings
from .download import download as download_track
from .download import track_filename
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
    sub = p.add_subparsers(dest="command", required=True)

    # login
    sp = sub.add_parser("login", help="导出/导入登录态")
    sp.add_argument("--browser", default="edge", choices=["edge", "chrome"])
    sp.add_argument("--port", type=int, default=9222)
    sp.add_argument("--no-kill", action="store_true", help="不要结束已运行的浏览器（可能导致复制失败）")
    sp.add_argument("--cookie-file", help="导入已有 cookies（JSON 列表或 Netscape cookies.txt）")
    sp.add_argument("--domain", default="xjtu.edu.cn", help="只保留该域名后缀的 Cookie")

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
    }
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
    if args.cookie_file:
        cookies = import_cookies_file(Path(args.cookie_file).expanduser(), settings.cookies_file)
        log.info("已导入登录态：%s → %s", summarize(cookies), settings.cookies_file)
        return EXIT_OK
    cookies = login_via_browser(
        settings.cookies_file,
        domain_suffixes=(args.domain,),
        browser=args.browser,
        port=args.port,
        kill=not args.no_kill,
        log=lambda msg: log.info("%s", msg),
    )
    log.info("登录态已保存：%s", summarize(cookies))
    log.info("文件：%s", settings.cookies_file)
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
    manifest: List[Dict[str, object]] = []
    for lesson in lessons:
        print(f"\n=== [{lesson.index:02d}] {lesson.title}")
        video = pipeline.fetch_lesson(lesson, video_dir)
        arts = pipeline.process_video(video, lesson.title, out_dir=out, force=args.force)
        manifest.append({
            "index": lesson.index, "lesson_id": lesson.lesson_id, "title": lesson.title,
            "video": str(video), "aligned": str(arts.aligned_md), "transcript": str(arts.transcript_md),
            "slides": arts.slides, "sentences": arts.sentences,
        })
        print("   " + arts.summary())

    (out / "manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"\n输出目录：{out}")
    return EXIT_OK


def cmd_transcribe(args: argparse.Namespace) -> int:
    from .pipeline import Pipeline

    settings = make_settings(args)
    out = Path(args.out).expanduser().resolve()
    pipeline = Pipeline(settings, None, on_stage=ProgressPrinter())
    for raw in args.videos:
        video = Path(raw).expanduser().resolve()
        if not video.exists():
            log.error("找不到文件：%s", video)
            continue
        print(f"\n=== {video.name}")
        arts = pipeline.process_video(video, video.stem, out_dir=out, force=args.force)
        print("   " + arts.summary())
    print(f"\n输出目录：{out}")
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
    except Exception:  # noqa: BLE001
        pass
    return EXIT_OK


def cmd_gui(_args: argparse.Namespace) -> int:
    from .gui import main as gui_main

    return gui_main()


# ---------------------------------------------------------------- 入口
HANDLERS = {
    "login": cmd_login, "list": cmd_list, "download": cmd_download, "all": cmd_all,
    "transcribe": cmd_transcribe, "align": cmd_align, "doctor": cmd_doctor, "gui": cmd_gui,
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
