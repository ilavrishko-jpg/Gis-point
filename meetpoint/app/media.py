"""ffmpeg helpers: shrink recordings so storage stays cheap.

Typical sizes per hour: raw browser webm 300–900 MB → audio (Opus 32 kbps) ≈ 15 MB, video 480p ≈ 120–180 MB.
"""
import json
import subprocess


class MediaError(RuntimeError):
    pass


def _run(args: list[str]) -> str:
    p = subprocess.run(args, capture_output=True, text=True)
    if p.returncode != 0:
        raise MediaError(f"ffmpeg: {p.stderr.strip().splitlines()[-1] if p.stderr.strip() else 'помилка'}")
    return p.stdout


def probe(path: str) -> dict:
    out = json.loads(_run(["ffprobe", "-v", "error", "-show_streams", "-show_format", "-of", "json", path]))
    streams = out.get("streams", [])
    audio = next((s for s in streams if s.get("codec_type") == "audio"), None)
    dur = float(out.get("format", {}).get("duration") or 0)
    if not dur:  # browser webm often lacks duration in the header — decode to measure
        p = subprocess.run(["ffmpeg", "-i", path, "-f", "null", "-"], capture_output=True, text=True)
        for line in p.stderr.splitlines()[::-1]:
            if "time=" in line:
                t = line.split("time=")[1].split()[0]
                h, m, s = t.split(":")
                dur = int(h) * 3600 + int(m) * 60 + float(s)
                break
    return {
        "has_video": any(s.get("codec_type") == "video" for s in streams),
        "has_audio": audio is not None,
        "channels": int(audio.get("channels", 0)) if audio else 0,
        "duration": dur,
    }


def to_audio(src: str, dst: str, stereo: bool) -> None:
    """Opus in Ogg. Stereo is kept when channels carry different speakers (left = me, right = others)."""
    _run(["ffmpeg", "-y", "-v", "error", "-i", src, "-vn", "-ac", "2" if stereo else "1",
          "-c:a", "libopus", "-b:a", "48k" if stereo else "32k", "-application", "voip", dst])


def to_video(src: str, dst: str, height: int) -> None:
    """Small H.264 MP4 that plays in every browser. Screen-share content compresses very well."""
    _run(["ffmpeg", "-y", "-v", "error", "-i", src, "-vf", f"scale=-2:'min({height},ih)'", "-r", "15",
          "-c:v", "libx264", "-preset", "veryfast", "-crf", "30", "-c:a", "aac", "-b:a", "64k", "-ac", "1",
          "-movflags", "+faststart", dst])


def extract_channel(src: str, dst: str, channel: int) -> None:
    """16 kHz mono WAV of one stereo channel (0 = left/mic, 1 = right/others) — Whisper's native input."""
    _run(["ffmpeg", "-y", "-v", "error", "-i", src, "-af", f"pan=mono|c0=c{channel}", "-ar", "16000",
          "-c:a", "pcm_s16le", dst])


def to_wav(src: str, dst: str) -> None:
    _run(["ffmpeg", "-y", "-v", "error", "-i", src, "-ac", "1", "-ar", "16000", "-c:a", "pcm_s16le", dst])


def split(src: str, pattern: str, seconds: int) -> None:
    """Cut into fixed-length chunks (for APIs with a 25 MB upload limit)."""
    _run(["ffmpeg", "-y", "-v", "error", "-i", src, "-f", "segment", "-segment_time", str(seconds),
          "-c:a", "libopus", "-b:a", "32k", "-ac", "1", pattern])


def is_silent(path: str, threshold_db: float = -50.0) -> bool:
    p = subprocess.run(["ffmpeg", "-i", path, "-af", "volumedetect", "-f", "null", "-"], capture_output=True, text=True)
    for line in p.stderr.splitlines():
        if "max_volume:" in line:
            try:
                return float(line.split("max_volume:")[1].split()[0]) < threshold_db
            except ValueError:
                return False
    return False
