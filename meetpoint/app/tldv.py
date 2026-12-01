"""Minimal tldv public API client (https://doc.tldv.io). tldv stays the recorder; MeetPoint is the brain."""
from datetime import datetime, timedelta, timezone

import httpx

from .classifier import classify, external_domains
from .config import settings

BASE = "https://pasta.tldv.io/v1alpha1"


class TldvError(RuntimeError):
    pass


def _client() -> httpx.Client:
    if not settings.tldv_key:
        raise TldvError("TLDV_API_KEY не задано (див. .env)")
    return httpx.Client(base_url=BASE, headers={"x-api-key": settings.tldv_key}, timeout=60)


def _iso(dt: datetime) -> str:
    return dt.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.000Z")


def to_meeting(raw: dict) -> dict:
    people = [raw.get("organizer") or {}] + (raw.get("invitees") or [])
    participants, emails = [], []
    for p in people:
        email = (p or {}).get("email")
        if email and email not in emails:
            emails.append(email)
            participants.append({"name": p.get("name") or email.split("@")[0], "email": email})
    return {
        "id": f"tldv:{raw['id']}",
        "source": "tldv",
        "name": raw.get("name") or "Без назви",
        "happened_at": raw.get("happenedAt"),
        "duration_sec": int(raw.get("duration") or 0),
        "organizer": (raw.get("organizer") or {}).get("name"),
        "participants": participants,
        "external_domains": external_domains(emails, settings.internal_domain),
        "url": raw.get("url"),
        "mtype": classify(raw.get("name", ""), emails, settings.internal_domain),
    }


def fetch_meetings(days: int = 30, max_pages: int = 20) -> list[dict]:
    since = datetime.now(timezone.utc) - timedelta(days=days)
    out: list[dict] = []
    with _client() as c:
        page = 1
        while page <= max_pages:
            r = c.get("/meetings", params={"page": page, "limit": 100, "from": _iso(since)})
            if r.status_code >= 400:
                raise TldvError(f"tldv /meetings → HTTP {r.status_code}: {r.text[:200]}")
            data = r.json()
            out += [to_meeting(m) for m in data.get("results", []) if m.get("status", "successful") == "successful"]
            if page >= int(data.get("pages") or 1):
                break
            page += 1
    return out


def fetch_transcript(tldv_id: str) -> str:
    """Returns the transcript as 'Speaker: text' lines."""
    raw_id = tldv_id.split(":", 1)[-1]
    with _client() as c:
        r = c.get(f"/meetings/{raw_id}/transcript")
        if r.status_code >= 400:
            raise TldvError(f"tldv transcript → HTTP {r.status_code}: {r.text[:200]}")
        segments = r.json().get("data") or []
    lines, last = [], None
    for s in segments:
        spk, txt = s.get("speaker") or "?", (s.get("text") or "").strip()
        if not txt:
            continue
        if spk == last and lines:
            lines[-1] += " " + txt
        else:
            lines.append(f"{spk}: {txt}")
            last = spk
    return "\n".join(lines)
