from __future__ import annotations

import sys

from src import service
from src.models import CourseCatalog, CourseInfo, DownloadReport


def main() -> int:
    try:
        service.check_api_key()

        print("Loading courses...")
        courses = service.list_courses()
        if not courses:
            print("No courses found.")
            return 0

        _print_courses(courses)
        course = _prompt_course(courses)

        print(f"\nLoading lectures for {course.name}...")
        catalog = service.list_course_lectures(course)
        if not catalog.lectures:
            print("No downloadable lectures found.")
            return 0

        _print_lectures(catalog)
        lecture_text = _prompt(
            "\nSelect lectures [all, S001,S003-S005, or 1,3-5]",
            default="all",
        )
        lectures = service.parse_lecture_selection(catalog, lecture_text)

        channel = _prompt_choice(
            "Video channel",
            choices=("both", "classroom", "screen"),
            default="both",
        )
        subtitle_lang = _prompt(
            "Subtitle language [res, none, or platform field]",
            default="res",
        )
        run_aria2 = _prompt_yes_no("Run aria2 after preparing files?", True)

        print("\nDownload plan")
        print(f"course: {course.name}")
        print(f"lectures: {len(lectures)}")
        print(f"channel: {channel}")
        print(f"subtitle: {subtitle_lang}")
        print(f"run aria2: {'yes' if run_aria2 else 'no'}")
        if not _prompt_yes_no("Continue?", True):
            print("Cancelled.")
            return 0

        report = service.LectureDownload(
            catalog=catalog,
            lectures=lectures,
            channel=channel,
            subtitle_lang=subtitle_lang,
        ).download(run_aria2=run_aria2)
        _print_report(report)
        return 0
    except (KeyboardInterrupt, EOFError):
        print("\nCancelled.", file=sys.stderr)
        return 130
    except Exception as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1


def _print_courses(courses: list[CourseInfo]) -> None:
    print("\nCourses")
    for index, course in enumerate(courses, start=1):
        print(f"{index:>3}. {course.name}")


def _prompt_course(courses: list[CourseInfo]) -> CourseInfo:
    while True:
        text = input("\nSelect course number: ").strip()
        if text.isdigit():
            index = int(text)
            if 1 <= index <= len(courses):
                return courses[index - 1]
        print(f"Enter a number from 1 to {len(courses)}.")


def _print_lectures(catalog: CourseCatalog) -> None:
    print(f"\nLectures: {catalog.course.name}")
    for lecture in catalog.lectures:
        print(f"{lecture.ref}  {lecture.dt_start}  {lecture.title}")


def _prompt(message: str, default: str) -> str:
    text = input(f"{message} [{default}]: ").strip()
    return text or default


def _prompt_choice(
    message: str,
    choices: tuple[str, ...],
    default: str,
) -> str:
    choice_text = "/".join(choices)
    while True:
        value = _prompt(f"{message} ({choice_text})", default)
        if value in choices:
            return value
        print(f"Choose one of: {choice_text}")


def _prompt_yes_no(message: str, default: bool) -> bool:
    suffix = "Y/n" if default else "y/N"
    while True:
        text = input(f"{message} [{suffix}]: ").strip().lower()
        if not text:
            return default
        if text in ("y", "yes"):
            return True
        if text in ("n", "no"):
            return False
        print("Enter y or n.")


def _print_report(report: DownloadReport) -> None:
    print("\nDone")
    print(f"course: {report.course.name} ({report.course.id})")
    print(f"lectures: {report.lectures}")
    print(f"video items: {report.video_items}")
    print(f"subtitle files: {report.subtitle_files}")
    print(f"aria2 input: {report.aria2_input}")


if __name__ == "__main__":
    raise SystemExit(main())
