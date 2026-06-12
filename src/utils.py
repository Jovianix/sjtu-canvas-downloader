from __future__ import annotations

import subprocess
from pathlib import Path

from .models import Transcript


def _format_ts(ms: int) -> str:
    """Format a millisecond timestamp for SRT output."""
    hours = ms // 3600000
    ms %= 3600000
    minutes = ms // 60000
    ms %= 60000
    seconds = ms // 1000
    milliseconds = ms % 1000
    return f"{hours:02}:{minutes:02}:{seconds:02},{milliseconds:03}"


def render_srt(transcripts: list[Transcript]) -> str:
    """Render transcript segments as SRT text."""
    chunks = []
    for idx, item in enumerate(transcripts, start=1):
        start = _format_ts(item["dt_start"])
        end = _format_ts(item["dt_end"])
        text = (item["content"] or "").replace("\n", " ").strip()
        chunks.append(f"{idx}\n{start} --> {end}\n{text}")
    return "\n\n".join(chunks)


def save_srt(transcripts: list[Transcript], path: str | Path) -> None:
    """Write transcript segments to an SRT file."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(render_srt(transcripts), encoding="utf-8")


def write_aria2(path: str | Path, entries: list[tuple[str, Path]]) -> None:
    """Write an aria2 input file."""
    lines: list[str] = []
    for url, relative_path in entries:
        lines.append(url)
        lines.append(f"  out={relative_path.as_posix()}")
        lines.append("")
    content = "\n".join(lines).rstrip()
    Path(path).write_text(f"{content}\n" if content else "", encoding="utf-8")


def run_aria2(path: str | Path) -> None:
    """Run aria2c with the download list in a directory."""
    path = Path(path)
    command = [
        "aria2c",
        "-x",
        "16",
        "-s",
        "16",
        "-k",
        "1M",
        "--auto-file-renaming=false",
        "--allow-overwrite=true",
        "-d",
        str(path),
        "-i",
        str(path / "download.txt"),
    ]
    subprocess.run(command)
