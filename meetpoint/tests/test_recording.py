import os
import shutil
import subprocess
import tempfile

import pytest

os.environ.setdefault("MEETPOINT_DB", os.path.join(tempfile.mkdtemp(), "t.db"))
os.environ["MEDIA_DIR"] = tempfile.mkdtemp()
os.environ["APP_PASSWORD"] = ""
os.environ["ANTHROPIC_API_KEY"] = ""

from fastapi.testclient import TestClient  # noqa: E402

from app import db, pipeline, storage, transcribe  # noqa: E402
from app.main import app  # noqa: E402

db.init()
HAVE_FFMPEG = shutil.which("ffmpeg") is not None


def _tone_video(path: str) -> None:
    # 3 s test video with a stereo tone (left 440 Hz, right 880 Hz)
    subprocess.run(["ffmpeg", "-y", "-v", "error", "-f", "lavfi", "-i", "testsrc=size=640x360:rate=15",
                    "-f", "lavfi", "-i", "sine=f=440", "-f", "lavfi", "-i", "sine=f=880",
                    "-filter_complex", "[1][2]join=inputs=2:channel_layout=stereo[a]", "-map", "0:v", "-map", "[a]",
                    "-t", "3", "-c:v", "libvpx", "-c:a", "libopus", path], check=True)


def test_chunk_protocol():
    c = TestClient(app)
    mid = c.post("/api/recordings", data={"name": "GIS-Point x Acme", "participants": "a@acme.example"}).json()["id"]
    with db.session() as s:
        m = db.get_meeting(s, mid)
    assert m["status"] == "recording" and m["mtype"] == "sales"
    assert c.post(f"/api/recordings/{mid}/chunk?seq=0", content=b"aaa").json()["next"] == 1
    assert c.post(f"/api/recordings/{mid}/chunk?seq=0", content=b"aaa").json()["next"] == 1  # retry ignored
    assert c.post(f"/api/recordings/{mid}/chunk?seq=5", content=b"x").status_code == 409     # gap rejected
    assert c.post(f"/api/recordings/{mid}/chunk?seq=1", content=b"bb").json()["next"] == 2
    assert pipeline.raw_path(mid).read_bytes() == b"aaabb"
    assert c.post("/api/recordings/rec:nope/chunk?seq=0", content=b"x").status_code == 404


def test_media_route_guards():
    c = TestClient(app)
    p = storage.local_path("x/audio.ogg")
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_bytes(b"OggS")
    assert c.get("/media/x/audio.ogg").status_code == 200
    pipeline.raw_path("rec:secret").write_bytes(b"raw")
    assert c.get("/media/_incoming/rec_secret.raw").status_code == 404
    with pytest.raises(storage.StorageError):
        storage.local_path("../../etc/passwd")


def test_echo_filter():
    segs = [{"start": 0, "end": 3, "speaker": transcribe.ME, "text": "Hello there"},
            {"start": 4, "end": 8, "speaker": transcribe.OTHERS, "text": "Our budget is approved"},
            {"start": 4.2, "end": 8.1, "speaker": transcribe.ME, "text": "our budget is approved."},
            {"start": 9, "end": 10, "speaker": transcribe.ME, "text": "Great"}]
    out = transcribe._drop_echo(segs)
    assert [s["text"] for s in out] == ["Hello there", "Our budget is approved", "Great"]
    assert transcribe.to_text(out).splitlines()[1] == "[00:00:04] Співрозмовники: Our budget is approved"


@pytest.mark.skipif(not HAVE_FFMPEG, reason="ffmpeg not installed")
def test_pipeline_compresses_stores_and_transcribes(monkeypatch):
    calls = {}

    def fake(path, stereo_split):
        calls["stereo"] = stereo_split
        return [{"start": 0.0, "end": 1.0, "speaker": transcribe.ME, "text": "Привіт"},
                {"start": 1.5, "end": 2.5, "speaker": transcribe.OTHERS, "text": "Добрий день"}]

    monkeypatch.setattr(transcribe, "transcribe", fake)
    c = TestClient(app)
    mid = c.post("/api/recordings", data={"name": "Тест"}).json()["id"]
    src = tempfile.mktemp(suffix=".webm")
    _tone_video(src)
    with open(src, "rb") as f:
        c.post(f"/api/recordings/{mid}/chunk?seq=0", content=f.read())
    assert c.post(f"/api/recordings/{mid}/finish", data={"stereo": "1"}).status_code == 200  # runs bg task
    with db.session() as s:
        m = db.get_meeting(s, mid)
    assert m["status"] == "new", m["error"]
    assert calls["stereo"] is True
    assert m["transcript"].startswith("[00:00:00] Я: Привіт")
    assert storage.local_path(m["audio_key"]).exists() and storage.local_path(m["video_key"]).exists()
    assert m["media_bytes"] > 0 and 2 <= m["duration_sec"] <= 4
    assert not pipeline.raw_path(mid).exists()  # raw upload cleaned up
    page = c.get(f"/meetings/{mid}").text
    assert 'id="player"' in page and "/media/" in page
    c.post(f"/meetings/{mid}/delete")
    assert not storage.local_path(m["audio_key"]).exists()  # deleting a meeting deletes its media


def test_record_page():
    assert "getDisplayMedia" in TestClient(app).get("/record").text
