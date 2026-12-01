"""Speech → text without a meeting-recorder licence.

Backends:
- local : faster-whisper on your own server (free; CPU works, GPU is ~10× faster)
- groq  : Groq Whisper large-v3-turbo API (≈ $0.04 per audio hour)
- openai: OpenAI Whisper API (≈ $0.36 per audio hour)

Speakers: the in-app recorder stores your mic on the left channel and the meeting tab on the right,
so each side is transcribed separately and labelled "Я" / "Співрозмовники" — diarization for free.
"""
import difflib
import glob
import os
import tempfile

import httpx

from . import media
from .config import settings

ME, OTHERS, SPEAKER = "Я", "Співрозмовники", "Спікер"


class TranscribeError(RuntimeError):
    pass


_model = None


def _local_model():
    global _model
    if _model is None:
        try:
            from faster_whisper import WhisperModel
        except ImportError as e:
            raise TranscribeError("faster-whisper не встановлено: pip install faster-whisper") from e
        _model = WhisperModel(settings.whisper_model, device="auto", compute_type="int8")
    return _model


def _read_wav(path: str):
    """16 kHz mono PCM WAV → float32 samples. Bypasses PyAV, whose API breaks across versions."""
    import wave

    import numpy as np

    with wave.open(path, "rb") as w:
        pcm = np.frombuffer(w.readframes(w.getnframes()), dtype=np.int16)
    return pcm.astype(np.float32) / 32768.0


PAUSE = 1.2  # seconds of silence that starts a new line — keeps the two channels correctly interleaved


def _local(wav: str) -> list[dict]:
    segs, _info = _local_model().transcribe(_read_wav(wav), language=settings.transcribe_language, vad_filter=True,
                                            beam_size=5, condition_on_previous_text=False, word_timestamps=True)
    out: list[dict] = []
    for seg in segs:
        words = seg.words or []
        if not words:
            if seg.text.strip():
                out.append({"start": seg.start, "end": seg.end, "text": seg.text.strip()})
            continue
        cur = {"start": words[0].start, "end": words[0].end, "text": words[0].word}
        for w in words[1:]:
            if w.start - cur["end"] > PAUSE:
                out.append(cur)
                cur = {"start": w.start, "end": w.end, "text": w.word}
            else:
                cur["end"], cur["text"] = w.end, cur["text"] + w.word
        out.append(cur)
    return [{**s, "text": s["text"].strip()} for s in out if s["text"].strip()]


def _api(audio: str) -> list[dict]:
    if settings.transcriber == "groq":
        base, key, model = "https://api.groq.com/openai/v1", settings.groq_key, "whisper-large-v3-turbo"
    else:
        base, key, model = "https://api.openai.com/v1", settings.openai_key, "whisper-1"
    if not key:
        raise TranscribeError(f"Немає ключа для {settings.transcriber} (GROQ_API_KEY / OPENAI_API_KEY)")
    out: list[dict] = []
    with tempfile.TemporaryDirectory() as tmp:
        media.split(audio, os.path.join(tmp, "part%03d.ogg"), 20 * 60)  # 20 min ≈ 5 MB, well under 25 MB
        for i, part in enumerate(sorted(glob.glob(os.path.join(tmp, "part*.ogg")))):
            offset = i * 20 * 60
            data = {"model": model, "response_format": "verbose_json"}
            if settings.transcribe_language:
                data["language"] = settings.transcribe_language
            with open(part, "rb") as f:
                r = httpx.post(f"{base}/audio/transcriptions", headers={"Authorization": f"Bearer {key}"},
                               data=data, files={"file": (os.path.basename(part), f, "audio/ogg")}, timeout=600)
            if r.status_code >= 400:
                raise TranscribeError(f"{settings.transcriber} HTTP {r.status_code}: {r.text[:200]}")
            for s in r.json().get("segments", []):
                if s.get("text", "").strip():
                    out.append({"start": s["start"] + offset, "end": s["end"] + offset, "text": s["text"].strip()})
    return out


def _engine(path: str) -> list[dict]:
    if settings.transcriber == "local":
        return _local(path)
    if settings.transcriber in ("groq", "openai"):
        return _api(path)
    raise TranscribeError(f"Невідомий TRANSCRIBER={settings.transcriber}")


def transcribe(src: str, stereo_split: bool) -> list[dict]:
    """Returns [{start, end, speaker, text}] sorted by time."""
    with tempfile.TemporaryDirectory() as tmp:
        if stereo_split:
            segs = []
            for ch, who in ((0, ME), (1, OTHERS)):
                wav = os.path.join(tmp, f"ch{ch}.wav")
                media.extract_channel(src, wav, ch)
                if media.is_silent(wav):
                    continue
                segs += [{**s, "speaker": who} for s in _engine(wav)]
        else:
            wav = os.path.join(tmp, "a.wav")
            media.to_wav(src, wav)
            segs = [{**s, "speaker": SPEAKER} for s in _engine(wav)]
    return _drop_echo(sorted(segs, key=lambda s: s["start"]))


def _drop_echo(segs: list[dict]) -> list[dict]:
    """Without headphones the mic also hears the meeting. Drop 'Я' segments that repeat what the
    meeting channel said at the same moment."""
    others = [s for s in segs if s["speaker"] == OTHERS]
    if not others:
        return segs
    out = []
    for s in segs:
        if s["speaker"] == ME:
            dup = any(o["start"] < s["end"] + 1 and s["start"] < o["end"] + 1 and
                      difflib.SequenceMatcher(None, s["text"].lower(), o["text"].lower()).ratio() > 0.6
                      for o in others)
            if dup:
                continue
        out.append(s)
    return out


def _ts(sec: float) -> str:
    sec = int(sec)
    return f"{sec // 3600:02d}:{sec % 3600 // 60:02d}:{sec % 60:02d}"


def to_text(segs: list[dict]) -> str:
    """'[00:01:23] Я: …' lines; consecutive lines of one speaker are merged."""
    lines: list[str] = []
    last = None
    for s in segs:
        if s["speaker"] == last and lines and len(lines[-1]) < 600:
            lines[-1] += " " + s["text"]
        else:
            lines.append(f"[{_ts(s['start'])}] {s['speaker']}: {s['text']}")
            last = s["speaker"]
    return "\n".join(lines)
