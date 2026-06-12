from typing import Any
from urllib.parse import parse_qs, quote, urljoin, urlsplit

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

_CDVI_CHANNELS: dict[int, ChannelName] = {
    0: "classroom",
    1: "screen",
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
    if str(data.get("code")) != "0":
        message = data.get("message") or "Unknown error"
        raise RuntimeError(
            f"{endpoint} failed: code={data.get('code')}, message={message}"
        )
    return data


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

        # tokenId lives in the fragment query, not the standard URL query.
        parts = urlsplit(location)
        fragment = parts.fragment.lstrip("#")
        query = fragment.split("?", 1)[1] if "?" in fragment else parts.query
        token_id = parse_qs(query).get("tokenId", [None])[0]
        if not token_id:
            raise RuntimeError("tokenId not found in Location")

        res = self.web.get(
            urljoin(VIDEO_BASE, "lti3/getAccessTokenByTokenId"),
            params={"tokenId": token_id},
            timeout=REQUEST_TIMEOUT,
        )
        res.raise_for_status()
        data = _ensure_video_api_success(
            res.json(),
            "lti3/getAccessTokenByTokenId",
        )
        return data["data"]["token"], data["data"]["params"]["courId"]


def list_vod_videos(token: str, cour_id: str) -> list[VodVideo]:
    """Return the video sessions attached to a v.sjtu course."""
    endpoint = "directOnDemandPlay/findVodVideoList"
    res = requests.post(
        urljoin(VIDEO_BASE, endpoint),
        json={"canvasCourseId": quote(cour_id, safe="")},
        headers={"token": token},
        timeout=REQUEST_TIMEOUT,
    )
    res.raise_for_status()
    data = _ensure_video_api_success(res.json(), endpoint)
    if not data.get("data"):
        return []
    return [
        VodVideo(
            id=int(r.get("courId")),
            name=str(r.get("videoName") or ""),
            dt_start=str(r.get("courseBeginTime") or ""),
            dt_end=str(r.get("courseEndTime") or ""),
            video_id=str(r.get("videoId")),
        )
        for r in data["data"].get("records", [])
    ]


def get_vod_video_urls(token: str, video_id: str) -> dict[ChannelName, str]:
    """Return downloadable URLs keyed by channel name."""
    res = requests.post(
        urljoin(VIDEO_BASE, "directOnDemandPlay/getVodVideoInfos"),
        files={
            "playTypeHls": (None, "true"),
            "isAudit": (None, "true"),
            "id": (None, video_id),
        },
        headers={"token": token},
        timeout=REQUEST_TIMEOUT,
    )
    res.raise_for_status()
    data = _ensure_video_api_success(
        res.json(),
        "directOnDemandPlay/getVodVideoInfos",
    ).get("data", {})
    urls = {}
    for item in data.get("videoPlayResponseVoList", []):
        channel = _CDVI_CHANNELS.get(int(item.get("cdviChannelNum", -1)))
        if channel is not None:
            urls[channel] = item.get("rtmpUrlHdv", "")
    return urls


def get_transcripts(
    token: str,
    course_id: int,
    lang: str = "res",
) -> list[Transcript]:
    """Return transcript segments for one video session."""
    res = requests.post(
        urljoin(VIDEO_BASE, "transfer/translate/detail"),
        json={"courseId": course_id, "platform": 1},
        headers={"token": token},
        timeout=REQUEST_TIMEOUT,
    )
    res.raise_for_status()
    data = _ensure_video_api_success(
        res.json(),
        "transfer/translate/detail",
    ).get("data", {})
    if not data:
        return []
    return [
        {
            "dt_start": item.get("bg"),
            "dt_end": item.get("ed"),
            "content": item.get(lang),
        }
        for item in data.get("originalList", [])
    ]
