"""Exports audio files to mp3 with the bundled ffmpeg."""

import os
import subprocess
from pathlib import Path


def export_mp3(
    source: Path,
    destination: Path,
    bitrate_kbps: int,
    *,
    segments: list[tuple[float, float]] | None = None,
    tags: dict[str, str] | None = None,
) -> None:
    """Encode a mono mp3 averaging bitrate_kbps (ABR).

    segments are (start, end) seconds of the source to keep and join in order; the default is all of it.
    tags are ID3 tags such as title and artist; empty values are left out.
    """
    import imageio_ffmpeg
    from mutagen.id3 import COMM, ID3

    comment = (tags or {}).get("comment")
    tags = {name: value for name, value in (tags or {}).items() if name != "comment"}  # ffmpeg would write a TXXX frame
    command = [imageio_ffmpeg.get_ffmpeg_exe(), "-y", "-loglevel", "error", "-i", str(source)]
    if segments:
        cuts = "".join(
            f"[0:a]atrim=start={start:.6f}:end={end:.6f},asetpts=PTS-STARTPTS[s{i}];"
            for i, (start, end) in enumerate(segments)
        )
        joined = "".join(f"[s{i}]" for i in range(len(segments)))
        command += ["-filter_complex", f"{cuts}{joined}concat=n={len(segments)}:v=0:a=1[out]", "-map", "[out]"]
    command += ["-ac", "1", "-c:a", "libmp3lame", "-abr", "1", "-b:a", f"{bitrate_kbps}k"]
    if tags:
        for name, value in tags.items():
            if value:
                command += ["-metadata", f"{name}={value}"]
        command += ["-id3v2_version", "3", "-write_id3v1", "1"]
    destination = Path(destination)
    partial = destination.with_name(destination.name + ".part")  # a failed export never replaces a good file
    command += ["-f", "mp3", str(partial)]
    flags = subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0
    result = subprocess.run(command, capture_output=True, text=True, creationflags=flags)
    if result.returncode != 0:
        partial.unlink(missing_ok=True)
        raise RuntimeError(f"mp3 export failed: {result.stderr.strip()}")
    if comment:  # a real comment frame, which players show
        id3 = ID3(partial)
        id3.add(COMM(encoding=3, lang="eng", desc="", text=comment))
        id3.update_to_v23()  # mutagen reads the year as TDRC, which ID3v2.3 players do not know
        id3.save(partial, v2_version=3)
    os.replace(partial, destination)
