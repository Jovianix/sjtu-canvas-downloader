from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path
from typing import Literal, TypeAlias, TypedDict

from dotenv import load_dotenv


# ===== Project Settings =====

PROJECT_ROOT = Path(__file__).parent.parent
ENV_FILE = PROJECT_ROOT / ".env"

load_dotenv(ENV_FILE)

CANVAS_API_KEY = os.getenv("CANVAS_API_KEY", "")

CANVAS_BASE = "https://oc.sjtu.edu.cn"
VIDEO_BASE = "https://v.sjtu.edu.cn/jy-application-resourcemanage/"
TOOL_ID = 8329
REQUEST_TIMEOUT = 30

VIDEOS_DIR = PROJECT_ROOT / "videos"
ARIA2_INPUT_NAME = "download.txt"


# ===== Domain Types =====

ChannelName: TypeAlias = Literal["classroom", "screen"]
ChannelSelection: TypeAlias = Literal["classroom", "screen", "both"]


# ===== Adapter Schemas =====


class Transcript(TypedDict):
    dt_start: int
    dt_end: int
    content: str | None


# ===== Service Schemas =====


@dataclass(slots=True)
class CourseInfo:
    id: int
    name: str
    account: int


@dataclass(slots=True)
class VodVideo:
    id: int
    name: str
    dt_start: str
    dt_end: str
    video_id: str


@dataclass(slots=True)
class Lecture:
    id: int
    ref: str
    title: str
    dt_start: str
    dt_end: str
    video_id: str


@dataclass(slots=True)
class CourseSession:
    course: CourseInfo
    token: str
    cour_id: str


@dataclass(slots=True)
class CourseCatalog:
    course: CourseInfo
    lectures: list[Lecture]
    session: CourseSession = field(repr=False)


@dataclass(slots=True)
class DownloadOptions:
    channel: ChannelSelection = "both"
    subtitle_lang: str = "res"
    run_aria2: bool = True
    skip_existing: bool = True


@dataclass(slots=True)
class DownloadReport:
    course: CourseInfo
    lectures: int
    video_items: int
    subtitle_files: int
    aria2_input: Path
