"""Contact sheets: one small image grid of frames spread across a video.

Claude can't watch video, but it can look at a picture. A 4x3 grid of frames taken evenly
through the clip shows the setting, framing, people, on-screen text and how much the shot
changes, for about the cost of one image. The director gets it next to the transcript, and the
editor shows it too.
"""

from __future__ import annotations

import subprocess
from pathlib import Path

COLS, ROWS = 4, 3
TILE_WIDTH = 320  # pixels per frame in the grid; the whole sheet stays well under 1 MB
SHEET_NAME = "contact.jpg"


class ContactError(RuntimeError):
    pass


def frame_times(duration: float, count: int = COLS * ROWS) -> list[float]:
    """Evenly spaced times, each in the middle of its slice, so the first and last frames
    aren't black lead-in or fade-out."""
    if duration <= 0:
        return [0.0]
    step = duration / count
    return [round(step * (i + 0.5), 3) for i in range(count)]


def contact_sheet(src: Path, folder: Path, duration: float, ffmpeg: str = "ffmpeg") -> Path:
    """Make (or reuse) folder/contact.jpg for the video at src."""
    out = folder / SHEET_NAME
    if out.is_file() and out.stat().st_mtime >= src.stat().st_mtime:
        return out
    times = frame_times(duration)
    # One input per frame with a fast keyframe seek, then stack them. Much faster than decoding
    # the whole video with an fps filter on long clips.
    cmd = [ffmpeg, "-y", "-v", "error"]
    for t in times:
        cmd += ["-ss", f"{t:.3f}", "-i", str(src)]
    scaled = [f"[{i}:v:0]scale={TILE_WIDTH}:-2:flags=bicubic,setsar=1,trim=end_frame=1[f{i}]" for i in range(len(times))]
    rows = []
    for r in range(ROWS):
        labels = "".join(f"[f{r * COLS + c}]" for c in range(COLS) if r * COLS + c < len(times))
        n = labels.count("[")
        if n:
            rows.append(f"{labels}hstack=inputs={n}[r{r}]" if n > 1 else f"{labels}null[r{r}]")
    stack = "".join(f"[r{r}]" for r in range(len(rows)))
    graph = ";".join(scaled + rows + [f"{stack}vstack=inputs={len(rows)}[out]" if len(rows) > 1 else f"{stack}null[out]"])
    tmp = folder / "contact.tmp.jpg"
    cmd += ["-filter_complex", graph, "-map", "[out]", "-frames:v", "1", "-q:v", "4", str(tmp)]
    try:
        result = subprocess.run(cmd, capture_output=True, text=True, timeout=300, check=False)
    except FileNotFoundError as exc:
        raise ContactError(f"'{ffmpeg}' not found. Install FFmpeg and add it to PATH.") from exc
    except subprocess.TimeoutExpired as exc:
        raise ContactError("Making the contact sheet took too long") from exc
    if result.returncode != 0 or not tmp.is_file():
        tail = (result.stderr or "").strip().splitlines()[-1:] or ["unknown error"]
        raise ContactError(f"Couldn't make the contact sheet: {tail[0]}")
    tmp.replace(out)
    return out
