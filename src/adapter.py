from typing import Any
from urllib.parse import parse_qs, urljoin, urlsplit

import requests
from bs4 import BeautifulSoup

from .models import (
    CANVAS_API_KEY,
    CANVAS_BASE,
    ChannelName,
    CourseInfo,
    REQUEST_TIMEOUT,
    TOOL_ID,
    Transcript,
    VIDEO_BASE,
    VodVideo,
)

_VIEW_NUM_CHANNELS: dict[int, ChannelName] = {
    1: "classroom",
    5: "screen",
}
_FALLBACK_VIEW_CHANNELS: dict[int, ChannelName] = {
    7: "classroom",
    2: "classroom",
    6: "screen",
}


# ===== Canvas API Requests =====

_CANVAS_HEADERS = {
    "Authorization": f"Bearer {CANVAS_API_KEY}",
    "Accept": "application/json",
}


def list_courses() -> list[CourseInfo]:
    """Return the Canvas courses visible to the downloader."""
    url = urljoin(CANVAS_BASE, "/api/v1/users/self/favorites/courses")
    res = requests.get(
        url, params={"per_page": "100"},
        headers=_CANVAS_HEADERS,
        timeout=REQUEST_TIMEOUT,
    )
    res.raise_for_status()
    return [
        CourseInfo(
            id=int(c["id"]),
            name=str(c["name"]),
            account=int(c["account_id"]),
        )
        for c in res.json()
    ]


def get_session_url(course_id: int, tool_id: int = TOOL_ID) -> str:
    """Create a Canvas web-session URL for launching the video LTI tool."""
    # 8329 is the current SJTU classroom video LTI tool id.
    return_to = urljoin(
        CANVAS_BASE,
        f"/courses/{course_id}/external_tools/{tool_id}",
    )
    res = requests.get(
        urljoin(CANVAS_BASE, "/login/session_token"),
        params={"return_to": return_to},
        headers=_CANVAS_HEADERS,
        timeout=REQUEST_TIMEOUT,
    )
    res.raise_for_status()
    return res.json()["session_url"]


# ===== Video Platform Requests =====


def _ensure_video_api_success(
    data: dict[str, Any],
    endpoint: str,
) -> dict[str, Any]:
    status = data.get("status")
    if status == 200 or str(data.get("code")) == "0":
        return data
    message = data.get("message") or "Unknown error"
    raise RuntimeError(
        f"{endpoint} failed: status={status}, code={data.get('code')}, message={message}"
    )


class CanvasSession:
    """Hold the browser-like session needed by the LTI launch chain."""

    def __init__(self, session_url: str):
        self.web = requests.Session()
        self.web.headers.update({
            "Accept": (
                "text/html,application/xhtml+xml,"
                "application/xml;q=0.9,*/*;q=0.8"
            ),
            "Accept-Language": "zh-CN",
            "User-Agent": (
                "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
                "AppleWebKit/605.1.15 (KHTML, like Gecko) "
                "Version/18.3 Safari/605.1.15"
            ),
        })
        # Follow session_url to capture Canvas web cookies.
        res = self.web.get(session_url, timeout=REQUEST_TIMEOUT)
        res.raise_for_status()
        self._tool_html = res.text

    def get_launch_form(self) -> dict[str, str]:
        """Extract the Canvas-generated LTI launch payload."""
        soup = BeautifulSoup(self._tool_html, "html.parser")
        form = soup.find("form", id="tool_form")
        if form is None:
            raise RuntimeError(
                "LTI launch form not found in external tool page"
            )

        payload = {}
        for tag in form.find_all("input", type="hidden"):
            payload[tag["name"]] = tag.get("value", "")
        payload["action"] = form["action"]
        return payload

    def get_business_token(self, form: dict[str, str]) -> tuple[str, str]:
        """Exchange the launch payload for the v.sjtu business token."""
        action = form["action"]
        payload = {key: value for key, value in form.items() if key != "action"}
        res = self.web.post(
            action,
            data=payload,
            timeout=REQUEST_TIMEOUT,
        )
        res.raise_for_status()

        soup = BeautifulSoup(res.text, "html.parser")
        auth_form = soup.find("form")
        if auth_form is None:
            raise RuntimeError("LTI authorize form not found")

        auth_data = {
            tag["name"]: tag.get("value", "")
            for tag in auth_form.find_all("input")
        }
        res = self.web.post(
            auth_form["action"],
            data=auth_data,
            allow_redirects=False,
            timeout=REQUEST_TIMEOUT,
        )

        location = res.headers.get("Location", "")
        if not location:
            raise RuntimeError(
                "Missing Location header in LTI authorize response"
            )

        # jwt_token lives in the fragment query, not the standard URL query.
        parts = urlsplit(location)
        fragment = parts.fragment.lstrip("#")
        query = fragment.split("?", 1)[1] if "?" in fragment else parts.query
        jwt_token = parse_qs(query).get("jwt_token", [None])[0]
        if not jwt_token:
            raise RuntimeError("jwt_token not found in Location")

        res = self.web.get(
            urljoin(VIDEO_BASE, "lms/launch-context"),
            headers={"jwt-token": jwt_token},
            timeout=REQUEST_TIMEOUT,
        )
        res.raise_for_status()
        data = _ensure_video_api_success(
            res.json(),
            "lms/launch-context",
        )
        payload_data = data.get("data") or {}
        tecl_id = (
            (payload_data.get("canvasRecord") or {}).get("teachingClassId")
            or (payload_data.get("course") or {}).get("teachingClassId")
        )
        if tecl_id is None:
            raise RuntimeError(
                "teachingClassId not found in launch-context (course may have no classroom videos)"
            )
        return jwt_token, str(tecl_id)


def list_vod_videos(token: str, cour_id: str) -> list[VodVideo]:
    """Return the video sessions attached to a v.sjtu teaching class."""
    endpoint = "v1/subject_vod_list_new"
    videos: list[VodVideo] = []
    page_index = 1
    while True:
        res = requests.get(
            urljoin(VIDEO_BASE, endpoint),
            params={
                "page.pageIndex": page_index,
                "page.pageSize": 100,
                "teclIds": cour_id,
                "page.orders[0].asc": "true",
                "page.orders[0].field": "courBeginTime",
            },
            headers={"jwt-token": token},
            timeout=REQUEST_TIMEOUT,
        )
        res.raise_for_status()
        data = _ensure_video_api_success(res.json(), endpoint).get("data") or {}
        records = data.get("records") or []
        for r in records:
            vid = r.get("id")
            if vid is None:
                continue
            videos.append(
                VodVideo(
                    id=int(vid),
                    name=str(r.get("courName") or r.get("subjName") or ""),
                    dt_start=str(r.get("courBeginTime") or ""),
                    dt_end=str(r.get("courEndTime") or ""),
                    video_id=str(vid),
                )
            )
        page_count = int(data.get("pageCount") or 1)
        if page_index >= page_count or not records:
            break
        page_index += 1
    return videos


def get_vod_video_urls(token: str, video_id: str) -> dict[ChannelName, str]:
    """Return downloadable URLs keyed by channel name."""
    endpoint = "v1/course_vod_urls_new"
    res = requests.get(
        urljoin(VIDEO_BASE, endpoint),
        params={"courseId": video_id},
        headers={"jwt-token": token},
        timeout=REQUEST_TIMEOUT,
    )
    res.raise_for_status()
    data = _ensure_video_api_success(res.json(), endpoint).get("data") or {}
    urls: dict[ChannelName, str] = {}
    views = data.get("courseVodViewList") or []
    for item in views:
        view_num = int(item.get("viewNum") or -1)
        channel = _VIEW_NUM_CHANNELS.get(view_num)
        url = str(item.get("url") or "")
        if channel is not None and url:
            urls[channel] = url
    for item in views:
        view_num = int(item.get("viewNum") or -1)
        channel = _FALLBACK_VIEW_CHANNELS.get(view_num)
        url = str(item.get("url") or "")
        if channel is not None and channel not in urls and url:
            urls[channel] = url
    return urls


def get_transcripts(
    token: str,
    course_id: int,
    lang: str = "res",
) -> list[Transcript]:
    """Return transcript segments for one video session."""
    endpoint = "v1/course/ai/translate/detail"
    res = requests.post(
        urljoin(VIDEO_BASE, endpoint),
        json={"courseId": course_id, "useOriginal": True},
        headers={"jwt-token": token},
        timeout=REQUEST_TIMEOUT,
    )
    res.raise_for_status()
    data = _ensure_video_api_success(res.json(), endpoint).get("data") or {}
    if not data:
        return []
    return [
        {
            "dt_start": item.get("bg"),
            "dt_end": item.get("ed"),
            "content": item.get(lang),
        }
        for item in data.get("originalList") or []
    ]
