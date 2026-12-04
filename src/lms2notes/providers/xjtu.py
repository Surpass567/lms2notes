"""西交思源学堂（LMS）+ RMS 直录播平台的接口实现。

调用链（全部需要登录态）：

    LMS  GET /api/courses/{cid}/activities?sub_course_id=0     → 活动清单（找 type=lesson）
    LMS  GET /api/lessons/{lid}/player-url?from_page=course    → RMS 播放器地址（带 JWT）
    RMS  GET /api/v1/auth/embed-token?token={JWT}              → rmsToken
    RMS  GET /api/embed/lesson-activities/captures/{capture}   → lesson_videos[].download_url
             （请求头 Authorization: Bearer {rmsToken}）

``download_url`` 是 ``review-class.xjtu.edu.cn`` 的 S3 预签名地址，有效期约 6 天，
拿到后即可脱离登录态直接下载。
"""

from __future__ import annotations

import urllib.parse
from typing import Any, Dict, List, Optional, Tuple

import requests

from ..config import LMS_BASE_CANDIDATES, Settings
from ..errors import AuthError, ProviderError
from ..logging_utils import get_logger
from ..models import Lesson, Track
from .base import Provider

log = get_logger("xjtu")


# ---------------------------------------------------------------- 纯解析函数
def parse_activities(payload: Any) -> List[Lesson]:
    """从 activities 响应里挑出回放课，按时间升序编号。"""
    if not isinstance(payload, dict):
        raise ProviderError("activities 响应不是 JSON 对象")
    raw = payload.get("activities") or payload.get("data") or []
    if not isinstance(raw, list):
        raw = list(raw) if raw else []
    lessons: List[Lesson] = []
    for item in raw:
        if not isinstance(item, dict):
            continue
        kind = str(item.get("type") or item.get("activity_type") or "")
        if kind != "lesson" and not item.get("lesson_id"):
            continue
        title = str(item.get("title") or item.get("name") or "").strip()
        start = str(item.get("start_time") or item.get("visible_start_at") or "")
        try:
            lesson_id = int(item.get("id"))
        except (TypeError, ValueError):
            continue
        lessons.append(Lesson(lesson_id=lesson_id, title=title, start_time=start or None))
    lessons.sort(key=lambda x: (x.start_time or "", x.title))
    for i, lesson in enumerate(lessons, 1):
        lesson.index = i
    return lessons


def parse_player_url(payload: Any) -> Tuple[str, str]:
    """从 player-url 响应里取出 (capture_id, JWT)。"""
    if not isinstance(payload, dict):
        raise ProviderError("player-url 响应不是 JSON 对象")
    url = payload.get("url") or (payload.get("data") or {}).get("url")
    if not url:
        raise ProviderError("player-url 里没有 url 字段（登录态可能已失效）")
    parts = urllib.parse.urlparse(str(url))
    query = urllib.parse.parse_qs(parts.query)
    token = (query.get("token") or [""])[0]
    seg = [s for s in parts.path.split("/") if s]
    if not token or len(seg) < 2:
        raise ProviderError(f"播放器地址结构异常：{str(url)[:120]}")
    return seg[-2], token


def parse_capture(payload: Any) -> List[Track]:
    """从 captures 详情里取出全部轨道。"""
    data = (payload or {}).get("data") or {}
    videos = data.get("lesson_videos") or []
    if not isinstance(videos, list):
        raise ProviderError("captures 响应缺少 lesson_videos")
    tracks: List[Track] = []
    for v in videos:
        if not isinstance(v, dict):
            continue
        url = str(v.get("download_url") or "")
        fname = str(v.get("file_key") or "").split("/")[-1] or f"video-{v.get('id')}.mp4"
        label = str(v.get("label") or "")
        kind = classify_track(fname, label, bool(v.get("is_best_audio")))
        tracks.append(
            Track(
                label=label or kind,
                filename=fname,
                size=int(v.get("size") or 0),
                url=url,
                kind=kind,
            )
        )
    if not tracks:
        raise ProviderError("这节课没有可用视频轨道")
    return tracks


def classify_track(filename: str, label: str, best_audio: bool = False) -> str:
    """轨道分类：``0-`` 教室画面，``2-`` 电脑画面（PPT）。"""
    prefix = filename.split("-")[0] if "-" in filename else ""
    if prefix == "0" or label.upper() == "INSTRUCTOR":
        return "teacher"
    if prefix == "2" or label.upper() == "ENCODER":
        return "screen"
    return "screen" if best_audio else "teacher"


def pick_screen_tracks(tracks: List[Track]) -> List[Track]:
    """优先取电脑（PPT）轨；没有则回退到第一条。"""
    screens = [t for t in tracks if t.kind == "screen"]
    return screens or tracks[:1]


# ---------------------------------------------------------------- 网络实现
class XjtuProvider(Provider):
    name = "xjtu"

    def __init__(self, session: requests.Session, settings: Settings) -> None:
        self.session = session
        self.settings = settings

    # -- 内部 --
    def _get(self, url: str, *, params: Optional[Dict[str, Any]] = None,
             headers: Optional[Dict[str, str]] = None) -> Dict[str, Any]:
        try:
            resp = self.session.get(url, params=params, headers=headers)
        except requests.RequestException as exc:
            raise ProviderError(f"请求失败：{url} → {exc}") from exc
        if resp.status_code == 401:
            raise AuthError("登录态无效（HTTP 401），请重新 login。")
        if resp.status_code == 403:
            # 403 通常不是「登录过期」，而是「这个账号没权限访问这门课」
            raise ProviderError(
                "无权限访问（HTTP 403）：请确认 --course 填的是你自己选的课（课程页 URL 里的数字）；"
                "若是刚登录过，也可能是该课程未对你开放。"
            )
        if resp.status_code != 200:
            raise ProviderError(f"接口返回 HTTP {resp.status_code}：{url}")
        try:
            return resp.json()
        except ValueError as exc:
            if "login" in resp.url or "cas" in resp.text[:400].lower():
                raise AuthError("被重定向到登录页，登录态已失效。") from exc
            raise ProviderError(f"响应不是 JSON：{url}") from exc

    # -- Provider 接口 --
    def _base_candidates(self) -> List[str]:
        """当前 LMS 基地址 + 其它已知部署（去重、保持顺序）。"""
        bases = [self.settings.lms_base.rstrip("/")]
        if getattr(self.settings, "probe_lms", True):
            for extra in LMS_BASE_CANDIDATES:
                if extra.rstrip("/") not in bases:
                    bases.append(extra.rstrip("/"))
        return bases

    def list_lessons(self) -> List[Lesson]:
        if not self.settings.course_id:
            raise ProviderError("缺少课程 ID：请用 --course <id> 指定（课程页 URL 里的数字）。")
        path = f"/api/courses/{self.settings.course_id}/activities"
        payload: Optional[Dict[str, Any]] = None
        last_error: Optional[Exception] = None
        for base in self._base_candidates():
            try:
                payload = self._get(base + path, params={"sub_course_id": 0},
                                    headers={"Accept": "application/json, text/plain, */*"})
            except AuthError:
                raise  # 域名对、认证错：换域名没用
            except ProviderError as exc:
                last_error = exc
                log.info("接口在 %s 不可用（%s），尝试下一个域名…", base, str(exc)[:60])
                continue
            if base != self.settings.lms_base.rstrip("/"):
                log.warning("已自动切换到 %s（原配置为 %s）。建议写入 config.json 或 --lms-base 固定。",
                            base, self.settings.lms_base)
                self.settings.lms_base = base
            break
        if payload is None:
            hint = ""
            if last_error is not None:
                hint = f"\n最后一次错误：{last_error}"
            raise ProviderError(
                "所有已知 LMS 域名都不可用。请确认校园网/VPN，或用 --lms-base 指定你学校实际的地址。" + hint
            )
        if "activities" not in payload and "data" not in payload:
            raise AuthError("接口没有返回活动清单（登录态可能失效）。")
        lessons = parse_activities(payload)
        log.info("课程 %s 共 %d 节回放", self.settings.course_id, len(lessons))
        return lessons

    def resolve(self, lesson: Lesson) -> List[Track]:
        player = self._get(
            f"{self.settings.lms_base}/api/lessons/{lesson.lesson_id}/player-url",
            params={"from_page": "course"},
        )
        capture_id, jwt = parse_player_url(player)
        lesson.capture_id = capture_id

        token_payload = self._get(f"{self.settings.rms_base}/api/v1/auth/embed-token",
                                  params={"token": jwt})
        rms_token = token_payload.get("data") if isinstance(token_payload, dict) else None
        if not rms_token:
            raise ProviderError("换取 RMS token 失败（embed-token 未返回 data）")

        captures = self._get(
            f"{self.settings.rms_base}/api/embed/lesson-activities/captures/{capture_id}",
            params={"lesson_activity_id": lesson.lesson_id},
            headers={"Authorization": f"Bearer {rms_token}"},
        )
        tracks = parse_capture(captures)
        log.info("%s → %d 条轨道（%s）", lesson.display, len(tracks),
                 ", ".join(sorted({t.kind for t in tracks})))
        return tracks
