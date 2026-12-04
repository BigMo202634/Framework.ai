import shutil
import subprocess
import time

import pytest

from app.engine.audio import AudioAnalysis, Interval
from app.media import reference
from app.media.reference import ReferenceError, check_url, measure, scene_cuts
from tests.conftest import needs_ffmpeg


@pytest.mark.parametrize("url,site", [
    ("https://www.youtube.com/watch?v=dQw4w9WgXcQ", "YouTube"),
    ("https://youtu.be/dQw4w9WgXcQ", "YouTube"),
    ("https://youtube.com/shorts/abc123", "YouTube"),
    ("https://www.instagram.com/reel/C1abcDEF/", "Instagram"),
])
def test_accepts_youtube_and_instagram(url, site):
    assert check_url(url) == (url, site)


@pytest.mark.parametrize("url", [
    "", "youtube.com/watch?v=x", "file:///C:/secret.mp4", "https://evil.com/youtube.com",
    "https://youtube.com.evil.com/watch", "http://127.0.0.1:8000/api/health",
])
def test_rejects_other_links(url):
    with pytest.raises(ReferenceError):
        check_url(url)


def test_measure_fast_vertical_video():
    # 30 s, a cut every 1.5 s, speech with 0.3 s gaps.
    cuts = [i * 1.5 for i in range(1, 20)]
    speech = [Interval(start=i * 2.0, end=i * 2.0 + 1.7) for i in range(15)]
    audio = AudioAnalysis(duration_s=30, mean_volume_db=-20, max_volume_db=-3, silence_threshold_db=-45,
                          min_silence_s=0.2, silences=[], speech=speech)
    style = measure(30.0, cuts, "vertical", audio)
    assert style.shot_count == 20
    assert style.cuts_per_minute == 38.0
    assert style.median_shot_s == 1.5
    assert style.pace == "fast"
    assert style.median_pause_s == 0.3
    assert style.suggested.aspect == "9:16"
    assert style.suggested.punch_ins is True
    assert style.suggested.keep_pauses_under_s == 0.24
    assert "fast-paced vertical" in style.summary


def test_measure_slow_video_without_audio():
    style = measure(60.0, [20.0, 40.0], "horizontal", None)
    assert style.shot_count == 3 and style.pace == "slow"
    assert style.median_pause_s is None and style.speech_ratio is None
    assert style.suggested.aspect == "16:9" and style.suggested.punch_ins is False


def _video_with_cuts(path):
    """6 s: three 2 s shots of very different pictures, plus a tone."""
    parts = []
    for i, colour in enumerate(["red", "blue", "white"]):
        part = path.parent / f"part{i}.mp4"
        subprocess.run(["ffmpeg", "-y", "-v", "error", "-f", "lavfi", "-i", f"color=c={colour}:s=640x360:r=30:d=2",
                        "-f", "lavfi", "-i", "sine=frequency=440:duration=2",
                        "-c:v", "libx264", "-preset", "ultrafast", "-pix_fmt", "yuv420p", "-c:a", "aac",
                        "-shortest", str(part)], check=True)
        parts.append(part)
    listing = path.parent / "list.txt"
    listing.write_text("".join(f"file '{p.as_posix()}'\n" for p in parts))
    subprocess.run(["ffmpeg", "-y", "-v", "error", "-f", "concat", "-safe", "0", "-i", str(listing),
                    "-c", "copy", str(path)], check=True)
    return path


@needs_ffmpeg
def test_scene_cuts_finds_hard_cuts(tmp_path):
    cuts = scene_cuts(_video_with_cuts(tmp_path / "ref.mp4"))
    assert len(cuts) == 2
    assert abs(cuts[0] - 2.0) < 0.1 and abs(cuts[1] - 4.0) < 0.1


def test_api_rejects_unsupported_link(client):
    r = client.post("/api/references", json={"url": "https://vimeo.com/123"})
    assert r.status_code == 422
    assert "YouTube and Instagram" in r.json()["detail"]


def _wait(client, job_id):
    for _ in range(300):
        job = client.get(f"/api/jobs/{job_id}").json()
        if job["status"] in ("done", "failed"):
            return job
        time.sleep(0.1)
    raise AssertionError("job did not finish")


@needs_ffmpeg
def test_api_imports_and_measures_reference(client, tmp_path, monkeypatch):
    sample = _video_with_cuts(tmp_path / "sample.mp4")

    def fake_download(url, folder, ffmpeg, max_seconds, max_height, on_progress=None):
        assert max_seconds == 15 * 60 and max_height == 720
        shutil.copy(sample, folder / "source.mp4")
        on_progress(1.0)
        return {"title": "My favourite edit", "uploader": "Someone", "url": url}

    monkeypatch.setattr("app.main.download", fake_download)
    r = client.post("/api/references", json={"url": "https://youtu.be/abc"})
    assert r.status_code == 202, r.text
    job = _wait(client, r.json()["job_id"])
    assert job["status"] == "done", job

    ref = client.get(f"/api/references/{job['media_id']}").json()
    assert ref["title"] == "My favourite edit" and ref["site"] == "YouTube"
    assert ref["style"]["shot_count"] == 3
    assert ref["style"]["suggested"]["aspect"] == "16:9"
    listed = client.get("/api/references").json()
    assert [x["media_id"] for x in listed] == [job["media_id"]]
    # A new reference joins the taste profile straight away.
    taste = client.get("/api/taste").json()
    assert taste["reference_ids"] == [job["media_id"]] and taste["profile"]["references"] == 1
    # The reference is also normal media, so the editor can preview it.
    assert client.get(f"/api/media/{job['media_id']}").json()["original_name"] == "My favourite edit"


def test_api_failed_download_reports_reason_and_cleans_up(client, monkeypatch):
    def fake_download(*args, **kwargs):
        raise ReferenceError("This video is private or needs a login. Use a public link.")

    monkeypatch.setattr("app.main.download", fake_download)
    r = client.post("/api/references", json={"url": "https://www.instagram.com/reel/x/"})
    job = _wait(client, r.json()["job_id"])
    assert job["status"] == "failed" and "private" in job["error"]
    assert client.get(f"/api/references/{job['media_id']}").status_code == 404
    assert client.get("/api/references").json() == []


def test_download_reports_private_video(tmp_path, monkeypatch):
    yt_dlp = pytest.importorskip("yt_dlp")

    class Boom:
        def __init__(self, opts):
            pass

        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

        def extract_info(self, url, download):
            raise yt_dlp.utils.DownloadError("ERROR: [Instagram] x: Requested content is not available, login required")

    monkeypatch.setattr(yt_dlp, "YoutubeDL", Boom)
    with pytest.raises(ReferenceError, match="private or needs a login"):
        reference.download("https://instagram.com/reel/x", tmp_path, "ffmpeg", 900, 720)
