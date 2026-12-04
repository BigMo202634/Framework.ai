"""Reference videos: import a YouTube or Instagram link the user likes and measure its style.

The user pastes a link to a video whose editing they want to copy. We download a small copy
with yt-dlp, then measure what makes it feel the way it does:
- how often it cuts (scene changes found by FFmpeg),
- how long the pauses between spoken parts are (the same silence analysis we run on uploads),
- its shape (vertical, horizontal, square).

That becomes a ReferenceStyle with suggested auto-edit settings, so "make it like this one"
is one click. Only public links from the hosts below are accepted, and downloads are capped
in length and resolution because we only need enough to measure the pacing.
"""

from __future__ import annotations

import re
import statistics
import subprocess
from collections.abc import Callable
from pathlib import Path
from urllib.parse import urlparse

from pydantic import BaseModel

from app.engine.audio import AudioAnalysis

ALLOWED_HOSTS = {
    "youtube.com": "YouTube",
    "m.youtube.com": "YouTube",
    "music.youtube.com": "YouTube",
    "youtu.be": "YouTube",
    "instagram.com": "Instagram",
}

# A scene change score above this counts as a cut. 0.3 catches hard cuts without
# firing on fast camera moves; most editors' "scene detect" defaults sit around here.
SCENE_THRESHOLD = 0.3


class ReferenceError(ValueError):
    pass


class SuggestedSettings(BaseModel):
    """Auto-edit settings that bring an upload closer to the reference."""
    aspect: str
    punch_ins: bool
    keep_pauses_under_s: float
    padding_s: float


class ReferenceStyle(BaseModel):
    duration_s: float
    shot_count: int
    cuts_per_minute: float
    avg_shot_s: float
    median_shot_s: float
    speech_ratio: float | None  # share of the video with someone talking; None without audio
    median_pause_s: float | None  # typical silence between spoken parts
    orientation: str
    pace: str  # "fast", "medium" or "slow", in plain words for the UI
    suggested: SuggestedSettings
    summary: str


class Reference(BaseModel):
    media_id: str
    url: str
    site: str
    title: str
    uploader: str | None = None
    style: ReferenceStyle | None = None


def check_url(url: str) -> tuple[str, str]:
    """Return (clean url, site name) or raise ReferenceError for anything we don't accept."""
    url = (url or "").strip()
    parsed = urlparse(url)
    if parsed.scheme not in ("http", "https") or not parsed.hostname:
        raise ReferenceError("Paste a full link that starts with https://")
    host = parsed.hostname.lower().removeprefix("www.")
    site = ALLOWED_HOSTS.get(host)
    if site is None:
        raise ReferenceError("Only YouTube and Instagram links are supported for now")
    return url, site


def download(url: str, folder: Path, ffmpeg: str, max_seconds: int, max_height: int,
             on_progress: Callable[[float], None] | None = None) -> dict:
    """Download one video into folder/source.mp4 and return its title, uploader and page URL."""
    try:
        import yt_dlp
    except ImportError as exc:  # pragma: no cover - only when requirements weren't installed
        raise ReferenceError("yt-dlp is not installed. Run: pip install -r requirements.txt") from exc

    def hook(d: dict) -> None:
        if on_progress and d.get("status") == "downloading":
            total = d.get("total_bytes") or d.get("total_bytes_estimate")
            if total:
                on_progress(min(1.0, d.get("downloaded_bytes", 0) / total))

    def too_long(info: dict, *, incomplete: bool = False) -> str | None:
        duration = info.get("duration")
        if duration and duration > max_seconds:
            return f"That video is {int(duration // 60)} min long; references can be up to {max_seconds // 60} min"
        return None

    opts = {
        # Small MP4 is plenty for measuring cuts and pauses, and quick to download.
        "format": (f"bv*[height<={max_height}][ext=mp4]+ba[ext=m4a]/"
                   f"b[height<={max_height}][ext=mp4]/bv*[height<={max_height}]+ba/b[height<={max_height}]/b"),
        "merge_output_format": "mp4",
        "outtmpl": str(folder / "source.%(ext)s"),
        "noplaylist": True,
        "match_filter": too_long,
        "quiet": True,
        "no_warnings": True,
        "noprogress": True,
        "progress_hooks": [hook],
        "restrictfilenames": True,
    }
    if ffmpeg and ffmpeg != "ffmpeg":
        opts["ffmpeg_location"] = ffmpeg
    try:
        with yt_dlp.YoutubeDL(opts) as ydl:
            info = ydl.extract_info(url, download=True)
    except yt_dlp.utils.DownloadError as exc:
        message = re.sub(r"^ERROR:\s*(\[[^\]]+\]\s*)?", "", str(exc)).strip()
        if "login" in message.lower() or "private" in message.lower():
            message = "This video is private or needs a login. Use a public link."
        raise ReferenceError(f"Couldn't download that link: {message}") from exc
    if info is None:
        raise ReferenceError("Couldn't download that link")
    if info.get("_type") == "playlist" or not list(folder.glob("source.*")):
        reason = too_long(info) if isinstance(info, dict) else None
        raise ReferenceError(reason or "That link didn't give us a single video")
    return {
        "title": info.get("title") or "Reference video",
        "uploader": info.get("uploader") or info.get("channel"),
        "url": info.get("webpage_url") or url,
    }


def scene_cuts(src: Path, ffmpeg: str = "ffmpeg", threshold: float = SCENE_THRESHOLD) -> list[float]:
    """Times (seconds) where the picture changes enough to count as a cut."""
    cmd = [ffmpeg, "-hide_banner", "-nostats", "-i", str(src), "-an",
           "-vf", f"scale=320:-2,select='gt(scene,{threshold})',showinfo", "-f", "null", "-"]
    try:
        result = subprocess.run(cmd, capture_output=True, text=True, timeout=900, check=False)
    except FileNotFoundError as exc:
        raise ReferenceError(f"'{ffmpeg}' not found. Install FFmpeg and add it to PATH.") from exc
    except subprocess.TimeoutExpired as exc:
        raise ReferenceError("Measuring the cuts took too long") from exc
    if result.returncode != 0:
        tail = (result.stderr or "").strip().splitlines()[-1:] or ["unknown error"]
        raise ReferenceError(f"FFmpeg couldn't read the reference video: {tail[0]}")
    return [float(t) for t in re.findall(r"pts_time:([0-9.]+)", result.stderr)]


def measure(duration: float, cuts: list[float], orientation: str,
            audio: AudioAnalysis | None) -> ReferenceStyle:
    """Turn cut times and silence analysis into a style the editor can copy."""
    duration = max(duration, 0.001)
    points = [0.0] + sorted(t for t in cuts if 0.2 < t < duration - 0.2) + [duration]
    shots = [b - a for a, b in zip(points, points[1:]) if b - a > 0.05]
    shot_count = max(1, len(shots))
    cuts_per_minute = round((shot_count - 1) / (duration / 60), 1)
    avg_shot = round(duration / shot_count, 2)
    median_shot = round(statistics.median(shots), 2) if shots else round(duration, 2)

    speech_ratio = median_pause = None
    if audio is not None and audio.speech:
        spoken = sum(s.duration for s in audio.speech)
        speech_ratio = round(min(1.0, spoken / duration), 2)
        # Pauses between spoken parts only, not silence before the first or after the last word.
        gaps = [b.start - a.end for a, b in zip(audio.speech, audio.speech[1:]) if b.start > a.end]
        median_pause = round(statistics.median(gaps), 2) if gaps else None

    if median_shot < 2.5:
        pace = "fast"
    elif median_shot < 6:
        pace = "medium"
    else:
        pace = "slow"

    aspect = {"vertical": "9:16", "horizontal": "16:9", "square": "1:1"}.get(orientation, "source")
    # Keep pauses about as long as the reference does, within limits that still sound natural.
    keep = 0.25 if median_pause is None else round(min(0.8, max(0.1, median_pause * 0.8)), 2)
    padding = {"fast": 0.08, "medium": 0.12, "slow": 0.18}[pace]
    suggested = SuggestedSettings(aspect=aspect, punch_ins=pace != "slow",
                                  keep_pauses_under_s=keep, padding_s=padding)

    shape = {"9:16": "vertical", "16:9": "horizontal", "1:1": "square"}.get(aspect, "original-size")
    if shot_count == 1:
        parts = [f"A {shape} video filmed as one continuous shot"]
    else:
        parts = [f"A {pace}-paced {shape} video: a new shot about every {median_shot:g}s "
                 f"({cuts_per_minute:g} cuts a minute)"]
    if median_pause is not None:
        parts.append(f"pauses between lines are about {median_pause:g}s")
    summary = ", ".join(parts) + "."

    return ReferenceStyle(duration_s=round(duration, 2), shot_count=shot_count, cuts_per_minute=cuts_per_minute,
                          avg_shot_s=avg_shot, median_shot_s=median_shot, speech_ratio=speech_ratio,
                          median_pause_s=median_pause, orientation=orientation, pace=pace,
                          suggested=suggested, summary=summary)
