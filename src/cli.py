from __future__ import annotations

import argparse
import json
import sys
from typing import Any

from . import service
from .models import CourseCatalog, CourseInfo, DownloadReport, Lecture


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="sjtu-canvas-downloader",
        description="List and download SJTU Canvas classroom videos.",
    )
    subparsers = parser.add_subparsers(dest="command", required=True)

    courses = subparsers.add_parser(
        "list-courses",
        help="List available Canvas courses.",
    )
    courses.add_argument("--json", action="store_true", help="Print JSON.")
    courses.set_defaults(handler=_handle_list_courses)

    lectures = subparsers.add_parser(
        "list-lectures",
        help="List downloadable lectures in one course.",
    )
    lectures.add_argument("--course-id", required=True, type=int)
    lectures.add_argument("--json", action="store_true", help="Print JSON.")
    lectures.set_defaults(handler=_handle_list_lectures)

    download = subparsers.add_parser(
        "download",
        help="Download selected lectures from one course.",
    )
    download.add_argument("--course-id", required=True, type=int)
    download.add_argument(
        "--lectures",
        required=True,
        help='Lecture selection, such as "all", "S001,S003-S005", or "1,3-5".',
    )
    download.add_argument(
        "--channel",
        choices=("both", "classroom", "screen"),
        default="both",
    )
    download.add_argument("--subtitle-lang", default="res")
    download.add_argument(
        "--no-aria2",
        dest="run_aria2",
        action="store_false",
        help="Only write subtitles and videos/download.txt.",
    )
    download.add_argument(
        "--overwrite",
        dest="skip_existing",
        action="store_false",
        help="Include files even if matching output paths already exist.",
    )
    download.add_argument("--json", action="store_true", help="Print JSON.")
    download.set_defaults(
        handler=_handle_download,
        run_aria2=True,
        skip_existing=True,
    )

    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)

    try:
        service.check_api_key()
        args.handler(args)
    except Exception as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1
    return 0


def _handle_list_courses(args: argparse.Namespace) -> None:
    courses = service.list_courses()
    if args.json:
        print_json([_course_dict(course) for course in courses])
        return

    for index, course in enumerate(courses, start=1):
        print(f"{index:>3}. {course.name}  id={course.id}")


def _handle_list_lectures(args: argparse.Namespace) -> None:
    course = _load_course(args.course_id)
    catalog = service.list_course_lectures(course)
    if args.json:
        print_json(_catalog_dict(catalog))
        return

    print(f"{catalog.course.name}  id={catalog.course.id}")
    for lecture in catalog.lectures:
        print(
            f"{lecture.ref}  {lecture.dt_start}  "
            f"{lecture.dt_end}  {lecture.title}"
        )


def _handle_download(args: argparse.Namespace) -> None:
    course = _load_course(args.course_id)
    catalog = service.list_course_lectures(course)
    lectures = service.parse_lecture_selection(catalog, args.lectures)
    report = service.LectureDownload(
        catalog=catalog,
        lectures=lectures,
        channel=args.channel,
        subtitle_lang=args.subtitle_lang,
        skip_existing=args.skip_existing,
    ).download(run_aria2=args.run_aria2)

    if args.json:
        print_json(_report_dict(report))
        return

    print(f"course: {report.course.name} ({report.course.id})")
    print(f"lectures: {report.lectures}")
    print(f"video items: {report.video_items}")
    print(f"subtitle files: {report.subtitle_files}")
    print(f"aria2 input: {report.aria2_input}")


def _load_course(course_id: int) -> CourseInfo:
    courses = service.list_courses()
    return service.resolve_course(courses, course_id)


def print_json(value: Any) -> None:
    print(json.dumps(value, ensure_ascii=False, indent=2))


def _course_dict(course: CourseInfo) -> dict[str, Any]:
    return {
        "id": course.id,
        "name": course.name,
        "account": course.account,
    }


def _lecture_dict(lecture: Lecture) -> dict[str, Any]:
    return {
        "id": lecture.id,
        "ref": lecture.ref,
        "title": lecture.title,
        "dt_start": lecture.dt_start,
        "dt_end": lecture.dt_end,
        "video_id": lecture.video_id,
    }


def _catalog_dict(catalog: CourseCatalog) -> dict[str, Any]:
    return {
        "course": _course_dict(catalog.course),
        "lectures": [
            _lecture_dict(lecture)
            for lecture in catalog.lectures
        ],
    }


def _report_dict(report: DownloadReport) -> dict[str, Any]:
    return {
        "course": _course_dict(report.course),
        "lectures": report.lectures,
        "video_items": report.video_items,
        "subtitle_files": report.subtitle_files,
        "aria2_input": str(report.aria2_input),
    }


if __name__ == "__main__":
    raise SystemExit(main())
