"""Contact sheets, the taste profile and the staged auto edit."""

import json
import time

from app.brain.director import ClaudeDirector
from app.media.contact import contact_sheet, frame_times
from app.media.reference import Reference, ReferenceStyle, SuggestedSettings
from app.media.taste import Taste, build_profile
from tests.conftest import make_talk_video, make_video, needs_ffmpeg
from tests.test_director import FakeClient, make


def _wait(client, job_id):
    for _ in range(600):
        job = client.get(f"/api/jobs/{job_id}").json()
        if job["status"] in ("done", "failed"):
            return job
        time.sleep(0.1)
    raise AssertionError("job did not finish")


def _ref(media_id, shot, pause, aspect="9:16", punch=True):
    pace = "fast" if shot < 2.5 else "medium" if shot < 6 else "slow"
    style = ReferenceStyle(duration_s=60, shot_count=int(60 / shot), cuts_per_minute=round(60 / shot - 1, 1),
                           avg_shot_s=shot, median_shot_s=shot, speech_ratio=0.8, median_pause_s=pause,
                           orientation="vertical", pace=pace,
                           suggested=SuggestedSettings(aspect=aspect, punch_ins=punch, keep_pauses_under_s=0.2,
                                                       padding_s=0.1), summary="x")
    return Reference(media_id=media_id, url="https://youtu.be/x", site="YouTube", title=media_id, style=style)


# ----------------------------------------------------------------------------- contact sheet

def test_frame_times_avoid_the_very_start_and_end():
    times = frame_times(12.0)
    assert len(times) == 12 and times[0] == 0.5 and times[-1] == 11.5


@needs_ffmpeg
def test_contact_sheet_is_a_4x3_grid(tmp_path):
    src = make_video(tmp_path / "v.mp4", width=640, height=360, seconds=4, audio=False)
    sheet = contact_sheet(src, tmp_path, 4.0)
    assert sheet.name == "contact.jpg" and sheet.stat().st_size > 1000
    from app.media.probe import probe
    info = probe(sheet)
    assert (info.display_width, info.display_height) == (4 * 320, 3 * 180)
    mtime = sheet.stat().st_mtime
    assert contact_sheet(src, tmp_path, 4.0).stat().st_mtime == mtime  # cached


@needs_ffmpeg
def test_contact_sheet_endpoint(client, tmp_path):
    video = make_video(tmp_path / "v.mp4", width=1280, height=720, seconds=3)
    with video.open("rb") as f:
        media_id = client.post("/api/media", files={"file": ("v.mp4", f, "video/mp4")}).json()["media_id"]
    r = client.get(f"/api/media/{media_id}/contact.jpg")
    assert r.status_code == 200 and r.headers["content-type"] == "image/jpeg"
    assert r.content[:2] == b"\xff\xd8"


# ----------------------------------------------------------------------------- taste

def test_profile_combines_references():
    profile = build_profile([_ref("a", 1.5, 0.2), _ref("b", 2.0, 0.3), _ref("c", 3.0, 0.2, aspect="16:9", punch=False)])
    assert profile.references == 3
    assert profile.median_shot_s == 2.0 and profile.pace == "fast"
    assert profile.median_pause_s == 0.2
    assert profile.suggested.aspect == "9:16"  # most common
    assert profile.suggested.punch_ins is True  # 2 of 3
    assert profile.suggested.keep_pauses_under_s == 0.16
    assert "Learned from 3 videos" in profile.summary
    assert any("tight delivery" in n for n in profile.notes)


def test_no_references_means_no_profile():
    assert build_profile([]) is None
    assert Taste().director_notes() is None and Taste().fingerprint() == "none"


def test_disabled_taste_is_not_sent_to_the_director():
    taste = Taste(enabled=False, reference_ids=["a"], profile=build_profile([_ref("a", 1.5, 0.2)]))
    assert taste.director_notes() is None and taste.fingerprint() == "none"
    taste.enabled = True
    assert taste.director_notes().startswith("- The creator likes fast-paced")


def test_claude_director_gets_taste_and_pictures():
    client = FakeClient({"message": "m", "cuts": []})
    ClaudeDirector(client=client).direct(make("Um hello there. Bye."), taste="- Likes tight edits", sheet=b"\xff\xd8jpeg")
    content = client.calls[0]["messages"][0]["content"]
    assert content[0]["type"] == "image" and content[0]["source"]["media_type"] == "image/jpeg"
    assert "Likes tight edits" in content[1]["text"] and "0:Um" in content[1]["text"]


def _store_reference(client, settings_dir, ref):
    folder = settings_dir / ref.media_id
    folder.mkdir(parents=True)
    (folder / "reference.json").write_text(ref.model_dump_json())


def test_taste_api(client, tmp_path):
    storage = tmp_path / "storage"
    for ref in (_ref("a" * 32, 1.5, 0.2), _ref("b" * 32, 8.0, 0.9, aspect="16:9", punch=False)):
        _store_reference(client, storage, ref)
    assert client.get("/api/taste").json() == {"enabled": True, "reference_ids": [], "profile": None}

    r = client.put("/api/taste", json={"reference_ids": ["a" * 32]})
    assert r.status_code == 200 and r.json()["profile"]["pace"] == "fast"
    r = client.put("/api/taste", json={"reference_ids": ["b" * 32], "enabled": False})
    assert r.json()["profile"]["pace"] == "slow" and r.json()["enabled"] is False
    assert client.put("/api/taste", json={"reference_ids": ["c" * 32]}).status_code == 422

    # A deleted reference drops out of the taste.
    import shutil
    shutil.rmtree(storage / ("b" * 32))
    assert client.get("/api/taste").json()["reference_ids"] == []


# ----------------------------------------------------------------------------- staged auto edit

@needs_ffmpeg
def test_autoedit_job_reports_stages_and_returns_the_plan(client, tmp_path):
    video = make_talk_video(tmp_path / "talk.mp4", seconds=6, width=640, height=360)
    with video.open("rb") as f:
        media_id = client.post("/api/media", files={"file": ("talk.mp4", f, "video/mp4")}).json()["media_id"]
    r = client.post(f"/api/media/{media_id}/autoedit", json={"aspect": "16:9"})
    assert r.status_code == 202, r.text
    job = _wait(client, r.json()["job_id"])
    assert job["status"] == "done", job
    assert job["kind"] == "autoedit"
    assert job["stages"][0] == "Listening for silences" and job["stage"] == len(job["stages"])

    res = client.get(f"/api/media/{media_id}/autoedit/{job['job_id']}").json()
    assert res["plan"]["output"]["aspect"] == "16:9"
    assert res["validation"]["ok"] and len(res["plan"]["segments"]) >= 2
    assert client.get(f"/api/media/{media_id}/autoedit/{'0' * 32}").status_code == 404

    # Every run is written down in the media folder.
    lines = [json.loads(x) for x in (tmp_path / "storage" / media_id / "progress.jsonl").read_text().splitlines()]
    assert lines[0]["stage"] == "listen" and lines[-1]["stage"] == "done"
