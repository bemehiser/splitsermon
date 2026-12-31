"""Run Auto-edit over a folder of full service recordings and write a report to check by ear.

Run it from the repository root:

    python tools/review_autoedit.py messages/ review/

For every mp3 in the first folder it prints what was found (the segments, the template chosen, the cost
of every template and the track boundaries) and writes review/<name>/report.txt. With --clips it also
writes a short audio clip around every track start and end, so the cuts can be listened to without
opening the whole recording. It is a tool for tuning, not part of the test suite.
"""

import argparse
import subprocess
import sys
from pathlib import Path

from splitservice import autoedit
from splitservice.segments import MUSIC

CLIP_SECONDS = 10


def clock(seconds: float) -> str:
    seconds = int(round(seconds))
    return f"{seconds // 3600}:{seconds // 60 % 60:02d}:{seconds % 60:02d}"


def describe(result: autoedit.AutoEditResult) -> list[str]:
    lines = ["Segments:"]
    for segment in result.segments:
        who = "music" if segment.kind == MUSIC else f"speaker {segment.speaker}"
        lines.append(f"  {clock(segment.start)} - {clock(segment.end)}  {who}")
    lines.append("Templates (cost, lower is better):")
    for fit in result.match.fits if result.match else []:
        lines.append(f"  pattern {fit.pattern}: {fit.cost:.2f}")
    lines.append(f"Chosen: pattern {result.pattern}, confidence {result.confidence:.2f}")
    lines += [f"Note: {note}" for note in result.notes]
    for index, (track, label) in enumerate(zip(result.tracks, result.labels)):
        flag = "  <- please check" if index in result.doubtful else ""
        length = (track.end - track.start) / 60
        lines.append(f"Track {index + 1} {label}: {clock(track.start)} - {clock(track.end)} ({length:.1f} min){flag}")
    return lines


def write_clip(source: Path, centre: float, target: Path) -> None:
    import imageio_ffmpeg

    start = max(0.0, centre - CLIP_SECONDS)
    command = [
        imageio_ffmpeg.get_ffmpeg_exe(), "-loglevel", "error", "-y", "-ss", f"{start:.2f}",
        "-t", str(2 * CLIP_SECONDS), "-i", str(source), "-vn", "-ac", "1", str(target),
    ]
    subprocess.run(command, check=True)


def review(source: Path, folder: Path, clips: bool) -> None:
    result = autoedit.analyse(source)
    lines = describe(result)
    print(source.name)
    print("\n".join(line for line in lines if not line.startswith("  ")))
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "report.txt").write_text("\n".join(lines) + "\n")
    if clips:
        for index, (track, label) in enumerate(zip(result.tracks, result.labels), start=1):
            write_clip(source, track.start, folder / f"{index}-{label}-start.mp3")
            write_clip(source, track.end, folder / f"{index}-{label}-end.mp3")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("recordings", type=Path, help="folder with the full service mp3 files")
    parser.add_argument("output", type=Path, help="folder for the reports and clips")
    parser.add_argument("--clips", action="store_true", help="also write clips around every cut")
    arguments = parser.parse_args()
    files = sorted(arguments.recordings.glob("*.mp3"))
    if not files:
        print(f"No mp3 files in {arguments.recordings}", file=sys.stderr)
        return 1
    for source in files:
        review(source, arguments.output / source.stem, arguments.clips)
    return 0


if __name__ == "__main__":
    sys.exit(main())
