"""图形界面（Tkinter，Python 自带，无需额外安装）。

三步走：① 登录 ② 选课/选讲次 ③ 开始处理。
重活全部丢到后台线程，UI 只通过队列收消息，避免“窗口假死”。
"""

from __future__ import annotations

import os
import queue
import sys
import threading
import traceback
from contextlib import suppress
from pathlib import Path
from typing import List, Optional

from . import __version__
from .config import Settings
from .errors import Lms2NotesError
from .logging_utils import get_logger
from .models import Lesson

log = get_logger("gui")

APP_TITLE = f"lms2notes {__version__} · 课堂回放 → 讲稿 + PPT 对照"
BG = "#111827"
FG = "#e5e7eb"
ACCENT = "#2563eb"
CARD = "#1f2937"
FONT = ("Microsoft YaHei UI", 10)
FONT_TITLE = ("Microsoft YaHei UI", 13, "bold")


def _fmt_eta(ratio: Optional[float], info: str) -> str:
    if ratio is None:
        return info
    return f"{ratio * 100:5.1f}%  {info}"


def _enable_dpi_awareness() -> None:
    """Windows 高 DPI 适配：不做这一步，150% 缩放下窗口只会画在左上角一小块。"""
    if sys.platform != "win32":
        return
    try:
        import ctypes

        try:
            ctypes.windll.shcore.SetProcessDpiAwareness(2)  # per-monitor v2
        except Exception:  # noqa: BLE001 - 老系统退回旧接口
            ctypes.windll.user32.SetProcessDPIAware()
    except Exception:  # noqa: BLE001
        pass


class App:
    def __init__(self) -> None:
        import tkinter as tk
        from tkinter import ttk

        self.tk = tk
        self.ttk = ttk
        self.queue: queue.Queue[tuple] = queue.Queue()
        self.worker: Optional[threading.Thread] = None
        self.cancel_event = threading.Event()
        self.lessons: List[Lesson] = []

        self.settings = Settings.load()
        self.root = tk.Tk()
        self.root.title(APP_TITLE)
        try:  # 按实际像素密度缩放（96 DPI = 1.0）
            scale = max(1.0, self.root.winfo_fpixels("1i") / 96.0)
            self.root.tk.call("tk", "scaling", self.root.winfo_fpixels("1i") / 72.0)
        except Exception:  # noqa: BLE001
            scale = 1.0
        self.root.geometry(f"{int(1020 * scale)}x{int(720 * scale)}")
        self.root.minsize(int(880 * scale), int(600 * scale))
        self.root.configure(bg=BG)

        self._init_style()
        self._build()
        self.root.after(120, self._drain_queue)

    # ------------------------------------------------------------ 样式
    def _init_style(self) -> None:
        style = self.ttk.Style()
        with suppress(Exception):
            style.theme_use("clam")
        style.configure(".", background=BG, foreground=FG, font=FONT)
        style.configure("TFrame", background=BG)
        style.configure("Card.TFrame", background=CARD)
        style.configure("TLabel", background=BG, foreground=FG)
        style.configure("Muted.TLabel", background=BG, foreground="#9ca3af")
        style.configure("Title.TLabel", background=BG, foreground=FG, font=FONT_TITLE)
        style.configure("TButton", padding=(12, 6))
        style.configure("Accent.TButton", background=ACCENT, foreground="white")
        style.map("Accent.TButton", background=[("active", "#1d4ed8")])
        style.configure("Treeview", background=CARD, fieldbackground=CARD, foreground=FG,
                        rowheight=26, borderwidth=0)
        style.configure("Treeview.Heading", background="#374151", foreground=FG)
        style.map("Treeview", background=[("selected", ACCENT)])
        style.configure("TNotebook", background=BG, borderwidth=0)
        style.configure("TNotebook.Tab", background="#374151", foreground="#e5e7eb",
                        padding=(18, 9), borderwidth=0)
        style.map(
            "TNotebook.Tab",
            background=[("selected", ACCENT), ("active", "#4b5563")],
            foreground=[("selected", "white")],
            lightcolor=[("selected", ACCENT)],
            bordercolor=[("selected", ACCENT)],
        )
        style.configure("Horizontal.TProgressbar", background=ACCENT)

    # ------------------------------------------------------------ 布局
    def _build(self) -> None:
        ttk = self.ttk
        head = ttk.Frame(self.root, padding=(16, 12, 16, 4))
        head.pack(fill="x")
        ttk.Label(head, text="课堂回放 → 逐句讲稿 + PPT 对照", style="Title.TLabel").pack(side="left")
        ttk.Label(head, text=f"v{__version__}", style="Muted.TLabel").pack(side="left", padx=10)

        self.nb = ttk.Notebook(self.root)
        self.nb.pack(fill="both", expand=True, padx=16, pady=8)
        self._tab_online()
        self._tab_local()
        self._tab_env()

        bar = ttk.Frame(self.root, padding=(16, 6, 16, 14))
        bar.pack(fill="x")
        self.progress = ttk.Progressbar(bar, mode="determinate", maximum=100)
        self.progress.pack(side="left", fill="x", expand=True, padx=(0, 12))
        self.status = ttk.Label(bar, text="就绪", style="Muted.TLabel", width=42, anchor="w")
        self.status.pack(side="left")
        self.btn_open = ttk.Button(bar, text="打开输出目录", command=self._open_out)
        self.btn_open.pack(side="right", padx=(8, 0))
        self.btn_stop = ttk.Button(bar, text="停止", command=self._stop, state="disabled")
        self.btn_stop.pack(side="right", padx=(8, 0))

    def _tab_online(self) -> None:
        tk, ttk = self.tk, self.ttk
        page = ttk.Frame(self.nb, padding=12)
        self.nb.add(page, text="① 在线课程")

        row1 = ttk.Frame(page)
        row1.pack(fill="x", pady=(0, 8))
        ttk.Label(row1, text="课程 ID").pack(side="left")
        self.var_course = tk.StringVar(value=str(self.settings.course_id or ""))
        ttk.Entry(row1, textvariable=self.var_course, width=12).pack(side="left", padx=6)
        ttk.Label(row1, text="（课程页 URL 里的数字）", style="Muted.TLabel").pack(side="left")
        self.btn_login = ttk.Button(row1, text="登录（导出登录态）", command=self._login)
        self.btn_login.pack(side="left", padx=(16, 6))
        self.btn_list = ttk.Button(row1, text="列出回放", command=self._list)
        self.btn_list.pack(side="left")

        cols = ("idx", "title", "state")
        self.tree = ttk.Treeview(page, columns=cols, show="headings", selectmode="extended", height=10)
        self.tree.heading("idx", text="序号")
        self.tree.heading("title", text="标题")
        self.tree.heading("state", text="状态")
        self.tree.column("idx", width=60, anchor="center")
        self.tree.column("title", width=620)
        self.tree.column("state", width=140, anchor="center")
        self.tree.pack(fill="both", expand=True)

        row2 = ttk.Frame(page)
        row2.pack(fill="x", pady=8)
        ttk.Label(row2, text="输出目录").pack(side="left")
        self.var_out = tk.StringVar(value=str(Path.cwd() / "notes"))
        ttk.Entry(row2, textvariable=self.var_out, width=52).pack(side="left", padx=6)
        ttk.Button(row2, text="选择…", command=self._choose_out).pack(side="left")
        self.var_force = tk.BooleanVar(value=False)
        ttk.Checkbutton(row2, text="忽略缓存重算", variable=self.var_force).pack(side="left", padx=12)

        row3 = ttk.Frame(page)
        row3.pack(fill="x", pady=(0, 4))
        self.btn_start = ttk.Button(row3, text="开始：下载 + 转写 + 生成对照稿",
                                    style="Accent.TButton", command=self._start_online)
        self.btn_start.pack(side="left")
        self.btn_dl = ttk.Button(row3, text="仅下载", command=lambda: self._start_online(download_only=True))
        self.btn_dl.pack(side="left", padx=8)
        ttk.Label(row3, text="提示：全选=处理整门课；按住 Ctrl 可多选",
                  style="Muted.TLabel").pack(side="left", padx=12)

        self.log_online = self._make_log(page)

    def _tab_local(self) -> None:
        tk, ttk = self.tk, self.ttk
        page = ttk.Frame(self.nb, padding=12)
        self.nb.add(page, text="② 本地视频")

        row = ttk.Frame(page)
        row.pack(fill="x", pady=(0, 8))
        ttk.Button(row, text="添加视频文件…", command=self._add_videos).pack(side="left")
        ttk.Button(row, text="清空列表", command=lambda: (self.listbox.delete(0, "end"))).pack(side="left", padx=8)
        ttk.Label(row, text="已经手动下载好的回放，也可以直接处理（不需要登录）",
                  style="Muted.TLabel").pack(side="left", padx=12)

        self.listbox = tk.Listbox(page, bg=CARD, fg=FG, selectmode="extended", height=9,
                                  highlightthickness=0, borderwidth=0, font=FONT)
        self.listbox.pack(fill="both", expand=True, pady=(0, 8))

        row2 = ttk.Frame(page)
        row2.pack(fill="x", pady=6)
        ttk.Label(row2, text="输出目录").pack(side="left")
        self.var_out2 = tk.StringVar(value=str(Path.cwd() / "notes"))
        ttk.Entry(row2, textvariable=self.var_out2, width=52).pack(side="left", padx=6)
        ttk.Button(row2, text="选择…", command=lambda: self._choose_dir(self.var_out2)).pack(side="left")
        self.var_force2 = tk.BooleanVar(value=False)
        ttk.Checkbutton(row2, text="忽略缓存重算", variable=self.var_force2).pack(side="left", padx=12)
        ttk.Button(page, text="开始处理", style="Accent.TButton",
                   command=self._start_local).pack(anchor="w", pady=(4, 0))

        self.log_local = self._make_log(page)

    def _tab_env(self) -> None:
        ttk = self.ttk
        page = ttk.Frame(self.nb, padding=12)
        self.nb.add(page, text="③ 环境自检")
        ttk.Label(page, text="首次使用建议先点一次自检，确认 ffmpeg 与各依赖就绪。").pack(anchor="w", pady=(0, 8))
        ttk.Button(page, text="运行自检", command=self._doctor).pack(anchor="w")
        self.env_log = self._make_log(page, height=14)

    def _make_log(self, parent, height: int = 12):
        tk, ttk = self.tk, self.ttk
        frame = ttk.Frame(parent)
        frame.pack(fill="both", expand=True, pady=(10, 0))
        text = tk.Text(frame, height=height, bg="#0b1220", fg="#d1d5db", insertbackground=FG,
                       relief="flat", wrap="word", font=("Consolas", 9))
        scroll = ttk.Scrollbar(frame, command=text.yview)
        text.configure(yscrollcommand=scroll.set, state="disabled")
        scroll.pack(side="right", fill="y")
        text.pack(side="left", fill="both", expand=True)
        return text

    # ------------------------------------------------------------ 日志/队列
    def _log(self, message: str, *, widget=None) -> None:
        target = widget or self.log_online
        target.configure(state="normal")
        target.insert("end", message + "\n")
        target.see("end")
        target.configure(state="disabled")

    def _drain_queue(self) -> None:
        try:
            while True:
                kind, payload = self.queue.get_nowait()
                if kind == "log":
                    self._log(str(payload))
                elif kind == "stage":
                    ratio, info = payload
                    self.progress["value"] = (ratio or 0) * 100
                    self.status.configure(text=_fmt_eta(ratio, info))
                elif kind == "env":
                    for line in str(payload).splitlines():
                        self._log(line, widget=self.env_log)
                elif kind == "lessons":
                    self._fill_lessons(payload)
                elif kind == "state":
                    self._set_running(bool(payload))
                elif kind == "done":
                    self.status.configure(text=str(payload))
                    self.progress["value"] = 100
        except queue.Empty:
            pass
        self.root.after(120, self._drain_queue)

    def _set_running(self, running: bool) -> None:
        state = "disabled" if running else "normal"
        for btn in (self.btn_start, self.btn_dl, self.btn_login, self.btn_list):
            btn.configure(state=state)
        self.btn_stop.configure(state="normal" if running else "disabled")
        if not running:
            self.cancel_event.clear()

    # ------------------------------------------------------------ 动作
    def _choose_out(self) -> None:
        self._choose_dir(self.var_out)

    def _choose_dir(self, var) -> None:
        from tkinter import filedialog

        path = filedialog.askdirectory(initialdir=str(Path(var.get()).parent))
        if path:
            var.set(path)

    def _open_out(self) -> None:
        target = Path(self.var_out.get() if self.nb.index("current") == 0 else self.var_out2.get())
        target.mkdir(parents=True, exist_ok=True)
        try:
            if sys.platform == "win32":
                os.startfile(str(target))  # type: ignore[attr-defined]
            else:
                self._log(f"输出目录：{target}")
        except Exception as exc:  # noqa: BLE001
            self._log(f"打不开目录：{exc}")

    def _login(self) -> None:
        self._log("正在打开专用浏览器窗口……请在弹出的窗口里完成登录（不影响你正在用的浏览器）")
        self._set_running(True)
        threading.Thread(target=self._worker_login, daemon=True).start()

    def _worker_login(self) -> None:
        try:
            from .auth import login_with_dedicated_profile

            cookies = login_with_dedicated_profile(
                self.settings.cookies_file,
                browser="edge",
                keep_open=True,
                log=lambda m: self.queue.put(("log", m)),
            )
            self.queue.put(("log", f"登录态已保存：{len(cookies)} 条 Cookie"))
        except Lms2NotesError as exc:
            self.queue.put(("log", f"登录失败：{exc}"))
        except Exception:  # noqa: BLE001
            self.queue.put(("log", traceback.format_exc(limit=3)))
        finally:
            self.queue.put(("state", False))

    def _list(self) -> None:
        course = self._course_id()
        if course is None:
            return
        self._set_running(True)
        threading.Thread(target=self._worker_list, args=(course,), daemon=True).start()

    def _worker_list(self, course: int) -> None:
        try:
            from .cli import make_provider

            settings = Settings.load(home=self.settings.home, overrides={"course_id": course})
            provider = make_provider(settings, "xjtu")
            lessons = provider.list_lessons()
            self.queue.put(("log", f"课程 {course}：{len(lessons)} 节回放"))
            self.queue.put(("lessons", lessons))
        except Lms2NotesError as exc:
            self.queue.put(("log", f"列出失败：{exc}"))
        except Exception:  # noqa: BLE001
            self.queue.put(("log", traceback.format_exc(limit=3)))
        finally:
            self.queue.put(("state", False))

    def _fill_lessons(self, lessons: List[Lesson]) -> None:
        self.lessons = lessons
        for item in self.tree.get_children():
            self.tree.delete(item)
        for lesson in lessons:
            self.tree.insert("", "end", iid=str(lesson.index),
                             values=(lesson.index, lesson.title, "待处理"))
        if lessons:
            self.tree.selection_set([str(l.index) for l in lessons])

    def _selected(self) -> List[Lesson]:
        chosen = {int(iid) for iid in self.tree.selection()}
        return [l for l in self.lessons if l.index in chosen] or list(self.lessons)

    def _course_id(self) -> Optional[int]:
        raw = (self.var_course.get() or "").strip()
        if not raw.isdigit():
            self._log("请先填入课程 ID（课程页 URL 里的数字）")
            return None
        return int(raw)

    def _start_online(self, download_only: bool = False) -> None:
        course = self._course_id()
        if course is None:
            return
        lessons = self._selected()
        if not lessons:
            self._log("没有可处理的讲次：先“列出回放”")
            return
        out = Path(self.var_out.get()).expanduser()
        self._set_running(True)
        args = (course, lessons, out, download_only, bool(self.var_force.get()))
        threading.Thread(target=self._worker_online, args=args, daemon=True).start()

    def _worker_online(self, course: int, lessons: List[Lesson], out: Path,
                       download_only: bool, force: bool) -> None:
        try:
            from .cli import make_provider
            from .pipeline import Pipeline

            settings = Settings.load(home=self.settings.home, overrides={"course_id": course})
            provider = make_provider(settings, "xjtu")
            pipeline = Pipeline(settings, provider,
                                on_stage=lambda s, r, i: self.queue.put(("stage", (r, f"{s} {i}"))),
                                cancel=self.cancel_event.is_set)
            out.mkdir(parents=True, exist_ok=True)
            video_dir = settings.home / "videos"
            video_dir.mkdir(parents=True, exist_ok=True)
            for lesson in lessons:
                self.queue.put(("log", f"=== [{lesson.index:02d}] {lesson.title}"))
                self.tree.set(str(lesson.index), "state", "下载中…")
                video = pipeline.fetch_lesson(lesson, video_dir)
                if download_only:
                    self.tree.set(str(lesson.index), "state", "已下载")
                    self.queue.put(("log", f"   {video.name}"))
                    continue
                self.tree.set(str(lesson.index), "state", "处理中…")
                arts = pipeline.process_video(video, lesson.title, out_dir=out, force=force)
                self.tree.set(str(lesson.index), "state", "完成")
                self.queue.put(("log", "   " + arts.summary()))
            self.queue.put(("done", "全部完成"))
        except Lms2NotesError as exc:
            self.queue.put(("log", f"出错：{exc}"))
        except Exception:  # noqa: BLE001
            self.queue.put(("log", traceback.format_exc(limit=4)))
        finally:
            self.queue.put(("state", False))

    def _add_videos(self) -> None:
        from tkinter import filedialog

        files = filedialog.askopenfilenames(
            title="选择回放视频",
            filetypes=[("视频", "*.mp4 *.mkv *.flv *.mov *.ts *.m4a *.wav"), ("全部", "*.*")],
        )
        for f in files:
            self.listbox.insert("end", f)
            self._log(f"已添加：{f}", widget=self.log_local)

    def _start_local(self) -> None:
        videos = [Path(self.listbox.get(i)) for i in range(self.listbox.size())]
        if not videos:
            self._log("先把视频加进列表", widget=self.log_local)
            return
        out = Path(self.var_out2.get()).expanduser()
        self._set_running(True)
        threading.Thread(target=self._worker_local,
                         args=(videos, out, bool(self.var_force2.get())), daemon=True).start()

    def _worker_local(self, videos: List[Path], out: Path, force: bool) -> None:
        try:
            from .pipeline import Pipeline

            settings = Settings.load(home=self.settings.home)
            pipeline = Pipeline(settings, None,
                                on_stage=lambda s, r, i: self.queue.put(("stage", (r, f"{s} {i}"))),
                                cancel=self.cancel_event.is_set)
            out.mkdir(parents=True, exist_ok=True)
            for video in videos:
                self.queue.put(("log", f"=== {video.name}", ))
                arts = pipeline.process_video(video, video.stem, out_dir=out, force=force)
                self.queue.put(("log", "   " + arts.summary()))
            self.queue.put(("done", "全部完成"))
        except Lms2NotesError as exc:
            self.queue.put(("log", f"出错：{exc}"))
        except Exception:  # noqa: BLE001
            self.queue.put(("log", traceback.format_exc(limit=4)))
        finally:
            self.queue.put(("state", False))

    def _stop(self) -> None:
        self.cancel_event.set()
        self.queue.put(("log", "已请求停止：当前文件处理完后退出。"))
        self.status.configure(text="停止中…")

    def _doctor(self) -> None:
        import io
        from contextlib import redirect_stdout

        from .cli import cmd_doctor

        buf = io.StringIO()
        with redirect_stdout(buf):
            cmd_doctor(None)  # type: ignore[arg-type]
        self.queue.put(("log", ""))
        self.queue.put(("env", buf.getvalue()))

    # ------------------------------------------------------------ 运行
    def run(self) -> int:
        self.root.mainloop()
        return 0


def main() -> int:
    _enable_dpi_awareness()
    try:
        app = App()
    except ImportError as exc:  # pragma: no cover
        print(f"图形界面不可用：{exc}\n（Linux 请安装 python3-tk）", file=sys.stderr)
        return 1
    return app.run()


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
