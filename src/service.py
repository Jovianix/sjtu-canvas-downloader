from __future__ import annotations

import re
from pathlib import Path

from . import adapter
from . import utils
from .models import (
    ARIA2_INPUT_NAME, VIDEOS_DIR,
    CANVAS_API_KEY, ENV_FILE,
    ChannelName, CourseCatalog, CourseInfo,
    CourseSession, Lecture,
    DownloadReport, Transcript, VodVideo, ChannelSelection
)


_INVALID_PATH_CHARS = re.compile(r'[\\/:\*\?"<>\|\x00-\x1f]+')
_WHITESPACE = re.compile(r"\s+")
_DATE_TIME = re.compile(
    r"(?P<year>\d{4})[-/](?P<month>\d{1,2})[-/](?P<day>\d{1,2})"
    r"(?:[ T](?P<hour>\d{1,2}):(?P<minute>\d{2}))?"
)
_UNKNOWN_TIME = "unknown-time"


# ===== Service Layer =====

def check_api_key() -> None:
    """Raise if the configured Canvas API key is missing."""
    if not CANVAS_API_KEY:
        raise RuntimeError(
            f'CANVAS_API_KEY is not set; put CANVAS_API_KEY="..." in {ENV_FILE}'
        )


def list_courses() -> list[CourseInfo]:
    """Return the courses visible to the downloader."""
    return adapter.list_courses()


def resolve_course(courses: list[CourseInfo], course_id: int) -> CourseInfo:
    """Return the course with the given Canvas course id."""
    for course in courses:
        if course.id == course_id:
            return course
    raise ValueError(f"Course not found: {course_id}")


def list_course_lectures(course: CourseInfo) -> CourseCatalog:
    """Return downloadable lecture records for one Canvas course."""
    # --- Video session ---
    session_url = adapter.get_session_url(course.id)
    canvas_session = adapter.CanvasSession(session_url)
    form = canvas_session.get_launch_form()
    token, cour_id = canvas_session.get_business_token(form)
    session = CourseSession(course=course, token=token, cour_id=cour_id)

    # --- Lecture catalog ---
    def _video_key(video: VodVideo) -> tuple[bool, str, str]:
        """Sort by start time; unknown times last; ties by title."""
        timestamp = _lecture_time(video.dt_start)
        return (
            timestamp == _UNKNOWN_TIME,
            timestamp,
            video.name,
        )

    videos = sorted(
        adapter.list_vod_videos(session.token, session.cour_id),
        key=_video_key,
    )
    lectures = [
        Lecture(
            id=video.id,
            ref=f"S{index:03d}",
            title=video.name or "untitled",
            dt_start=video.dt_start,
            dt_end=video.dt_end,
            video_id=video.video_id,
        )
        for index, video in enumerate(videos, start=1)
    ]
    return CourseCatalog(
        course=session.course,
        lectures=lectures,
        session=session,
    )


def parse_lecture_selection(
    catalog: CourseCatalog,
    text: str,
) -> list[Lecture]:
    """Parse a lecture selection string against a course catalog."""
    selection = text.strip()
    if not selection or selection.lower() == "all":
        return list(catalog.lectures)

    by_ref = {lecture.ref.upper(): lecture for lecture in catalog.lectures}
    selected: list[Lecture] = []
    seen: set[str] = set()

    def normalize_ref(value: str) -> str:
        value = value.strip().upper()
        if value.isdigit():
            return f"S{int(value):03d}"
        if re.fullmatch(r"S\d+", value):
            return f"S{int(value[1:]):03d}"
        raise ValueError(f"Invalid lecture selector: {value}")

    def add_ref(ref: str) -> None:
        lecture = by_ref.get(ref)
        if lecture is None:
            raise ValueError(f"Lecture not found: {ref}")
        if ref not in seen:
            selected.append(lecture)
            seen.add(ref)

    for chunk in selection.split(","):
        chunk = chunk.strip()
        if not chunk:
            continue
        if "-" in chunk:
            start_text, end_text = chunk.split("-", 1)
            start_ref = normalize_ref(start_text)
            end_ref = normalize_ref(end_text)
            start = int(start_ref[1:])
            end = int(end_ref[1:])
            if start > end:
                raise ValueError(f"Invalid lecture range: {chunk}")
            for index in range(start, end + 1):
                add_ref(f"S{index:03d}")
        else:
            add_ref(normalize_ref(chunk))

    if not selected:
        raise ValueError("No lectures selected")
    return selected


class LectureDownload:
    def __init__(
        self,
        catalog: CourseCatalog,
        lectures: list[Lecture] | None,
        channel: ChannelSelection = "both",
        subtitle_lang: str = "res",
        skip_existing: bool = True,
    ) -> None:
        self.catalog = catalog
        self.session = catalog.session
        self.lectures = catalog.lectures if lectures is None else lectures
        self.skip_existing = skip_existing
        self.subtitle_lang = subtitle_lang

        if channel == "both":
            self.channels: list[ChannelName] = ["classroom", "screen"]
        elif channel in ("classroom", "screen"):
            self.channels = [channel]
        else:
            raise ValueError(f"Unsupported channel: {channel}")

        self.course_dir = VIDEOS_DIR / _safe_part(catalog.course.name)
        self.aria2_input = VIDEOS_DIR / ARIA2_INPUT_NAME

        self.aria2_entries: list[tuple[str, Path]] = [] # (url, relative_path)
        self.subtitle_entries: list[tuple[list[Transcript], Path]] = [] # (transcripts, path)

        for lecture in self.lectures:
            self._parse_lecture(lecture)

    def _parse_lecture(self, lecture: Lecture) -> None:
        urls = adapter.get_vod_video_urls(self.session.token, lecture.video_id)
        transcript_cache: list[Transcript] | None = None
        base_name = _base_name(lecture)
        lecture_dir = self.course_dir / base_name

        for channel in self.channels:
            url = urls.get(channel)
            if not url:
                continue

            file_stem = f"{base_name}.{channel}"
            video_path = lecture_dir / f"{file_stem}.mp4"
            subtitle_path = lecture_dir / f"{file_stem}.srt"

            needs_subtitle = (
                self.subtitle_lang != "none"
                and (
                    not self.skip_existing
                    or not subtitle_path.exists()
                )
            )
            if needs_subtitle:
                if transcript_cache is None:
                    transcript_cache = adapter.get_transcripts(
                        self.session.token,
                        lecture.id,
                        lang=self.subtitle_lang,
                    )
                if transcript_cache:
                    self.subtitle_entries.append(
                        (transcript_cache, subtitle_path)
                    )

            if self.skip_existing and video_path.exists():
                continue

            self.aria2_entries.append(
                (url, video_path.relative_to(VIDEOS_DIR))
            )

    def download(self, run_aria2: bool = True) -> DownloadReport:
        VIDEOS_DIR.mkdir(parents=True, exist_ok=True)

        for _, relative_path in self.aria2_entries:
            (VIDEOS_DIR / relative_path).parent.mkdir(
                parents=True,
                exist_ok=True,
            )
        for transcripts, path in self.subtitle_entries:
            utils.save_srt(transcripts, path)

        utils.write_aria2(self.aria2_input, self.aria2_entries)
        if run_aria2 and self.aria2_entries:
            utils.run_aria2(VIDEOS_DIR)

        return DownloadReport(
            course=self.catalog.course,
            lectures=len(self.lectures),
            video_items=len(self.aria2_entries),
            subtitle_files=len(self.subtitle_entries),
            aria2_input=self.aria2_input,
        )


def _base_name(lecture: Lecture) -> str:
    return "_".join([
        _lecture_time(lecture.dt_start),
        _safe_part(lecture.ref),
        _safe_part(lecture.title),
    ])


def _lecture_time(value: str) -> str:
    match = _DATE_TIME.search(value)
    if match is None:
        return _UNKNOWN_TIME

    hour = int(match.group("hour") or 0)
    minute = int(match.group("minute") or 0)
    return (
        f"{int(match.group('year')):04d}-"
        f"{int(match.group('month')):02d}-"
        f"{int(match.group('day')):02d}_"
        f"{hour:02d}{minute:02d}"
    )


def _safe_part(value: str) -> str:
    text = _INVALID_PATH_CHARS.sub("_", str(value))
    text = _WHITESPACE.sub("_", text)
    text = text.strip("._ ")
    if not text:
        return "untitled"
    return text[:120].rstrip("._ ") or "untitled"
