"""Recording → compressed media in cheap storage → transcript → Claude analysis. Runs in the background."""
import os
import shutil
import tempfile
from pathlib import Path

from . import ai, db, media, storage, transcribe
from .config import settings


def raw_dir() -> Path:
    p = Path(settings.media_dir) / "_incoming"
    p.mkdir(parents=True, exist_ok=True)
    return p


def raw_path(mid: str) -> Path:
    return raw_dir() / f"{mid.replace(':', '_')}.raw"


def process(mid: str, src: str, stereo_split: bool, analyze: bool = True) -> None:
    with db.session() as c:
        db.set_status(c, mid, "processing")
    try:
        info = media.probe(src)
        if not info["has_audio"]:
            raise media.MediaError("У записі немає звуку")
        stereo = stereo_split and info["channels"] >= 2
        key_base = mid.replace(":", "/")
        total = 0
        with tempfile.TemporaryDirectory() as tmp:
            audio = os.path.join(tmp, "audio.ogg")
            media.to_audio(src, audio, stereo)
            total += storage.put(audio, f"{key_base}/audio.ogg", "audio/ogg")
            video_key = None
            if info["has_video"] and settings.keep_video:
                video = os.path.join(tmp, "video.mp4")
                media.to_video(src, video, settings.video_height)
                video_key = f"{key_base}/video.mp4"
                total += storage.put(video, video_key, "video/mp4")
            with db.session() as c:
                c.execute("UPDATE meetings SET audio_key=?, video_key=?, media_bytes=?, duration_sec=? WHERE id=?",
                          (f"{key_base}/audio.ogg", video_key, total, int(info["duration"]), mid))
            segs = transcribe.transcribe(audio, stereo_split=stereo)
        text = transcribe.to_text(segs)
        if not text.strip():
            raise transcribe.TranscribeError("Мовлення не розпізнано (тиша або немає звуку вкладки)")
        with db.session() as c:
            c.execute("UPDATE meetings SET transcript=?, status='new', error=NULL WHERE id=?", (text, mid))
        if Path(src).resolve().parent == raw_dir().resolve():
            os.remove(src)  # raw upload no longer needed once compressed copies are stored
        if analyze and settings.anthropic_key:
            with db.session() as c:
                db.set_status(c, mid, "analyzing")
                m = db.get_meeting(c, mid)
                try:
                    db.save_analysis(c, mid, ai.analyze(m))
                except ai.AIError as e:
                    db.set_status(c, mid, "error", str(e))
    except (media.MediaError, storage.StorageError, transcribe.TranscribeError) as e:
        with db.session() as c:
            db.set_status(c, mid, "error", str(e))
    except Exception as e:
        with db.session() as c:
            db.set_status(c, mid, "error", f"Обробка запису: {e}")


def save_upload(fileobj, mid: str) -> str:
    dst = raw_path(mid)
    with open(dst, "wb") as f:
        shutil.copyfileobj(fileobj, f)
    return str(dst)
