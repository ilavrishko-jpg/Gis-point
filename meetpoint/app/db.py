"""SQLite storage. Plain sqlite3 keeps the app dependency-light and easy to back up (one file)."""
import json
import sqlite3
from contextlib import contextmanager
from datetime import datetime, timezone

from .config import settings

SCHEMA = """
CREATE TABLE IF NOT EXISTS meetings (
    id TEXT PRIMARY KEY,
    source TEXT NOT NULL,              -- tldv | upload | demo
    name TEXT NOT NULL,
    happened_at TEXT NOT NULL,         -- ISO 8601 UTC
    duration_sec INTEGER DEFAULT 0,
    organizer TEXT,
    participants TEXT DEFAULT '[]',    -- JSON [{name,email}]
    external_domains TEXT DEFAULT '[]',
    url TEXT,
    mtype TEXT NOT NULL,
    transcript TEXT,
    analysis TEXT,                     -- JSON (Analysis model)
    status TEXT DEFAULT 'new',         -- recording | processing | new | analyzing | analyzed | error
    error TEXT,
    odoo_lead_id INTEGER,
    created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS actions (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    meeting_id TEXT NOT NULL REFERENCES meetings(id) ON DELETE CASCADE,
    text TEXT NOT NULL,
    owner TEXT,
    due TEXT,
    status TEXT DEFAULT 'open',        -- open | done
    created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_meetings_happened ON meetings(happened_at);
CREATE INDEX IF NOT EXISTS idx_actions_status ON actions(status);
"""


def now_iso() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def connect(path: str | None = None) -> sqlite3.Connection:
    conn = sqlite3.connect(path or settings.db_path, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    return conn


@contextmanager
def session(path: str | None = None):
    conn = connect(path)
    try:
        yield conn
        conn.commit()
    finally:
        conn.close()


MIGRATIONS = {  # columns added after the first release; applied idempotently
    "audio_key": "TEXT", "video_key": "TEXT", "media_bytes": "INTEGER DEFAULT 0",
}


def init(path: str | None = None) -> None:
    with session(path) as c:
        c.executescript(SCHEMA)
        have = {r["name"] for r in c.execute("PRAGMA table_info(meetings)")}
        for col, typ in MIGRATIONS.items():
            if col not in have:
                c.execute(f"ALTER TABLE meetings ADD COLUMN {col} {typ}")


def row_to_meeting(r: sqlite3.Row) -> dict:
    m = dict(r)
    m["participants"] = json.loads(m.get("participants") or "[]")
    m["external_domains"] = json.loads(m.get("external_domains") or "[]")
    m["analysis"] = json.loads(m["analysis"]) if m.get("analysis") else None
    return m


def upsert_meeting(c: sqlite3.Connection, m: dict) -> bool:
    """Insert a meeting if new; refresh metadata if it exists. Returns True when inserted."""
    exists = c.execute("SELECT 1 FROM meetings WHERE id=?", (m["id"],)).fetchone()
    if exists:
        c.execute(
            "UPDATE meetings SET name=?, happened_at=?, duration_sec=?, organizer=?, participants=?, "
            "external_domains=?, url=? WHERE id=?",
            (m["name"], m["happened_at"], m.get("duration_sec", 0), m.get("organizer"),
             json.dumps(m.get("participants", []), ensure_ascii=False),
             json.dumps(m.get("external_domains", [])), m.get("url"), m["id"]),
        )
        return False
    c.execute(
        "INSERT INTO meetings (id, source, name, happened_at, duration_sec, organizer, participants, "
        "external_domains, url, mtype, transcript, status, created_at) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)",
        (m["id"], m["source"], m["name"], m["happened_at"], m.get("duration_sec", 0), m.get("organizer"),
         json.dumps(m.get("participants", []), ensure_ascii=False), json.dumps(m.get("external_domains", [])),
         m.get("url"), m["mtype"], m.get("transcript"), "new", now_iso()),
    )
    return True


def get_meeting(c: sqlite3.Connection, mid: str) -> dict | None:
    r = c.execute("SELECT * FROM meetings WHERE id=?", (mid,)).fetchone()
    return row_to_meeting(r) if r else None


def list_meetings(c: sqlite3.Connection, mtype: str | None = None, q: str | None = None,
                  since: str | None = None, limit: int = 500) -> list[dict]:
    sql, args = "SELECT * FROM meetings WHERE 1=1", []
    if mtype:
        sql += " AND mtype=?"; args.append(mtype)
    if q:
        sql += " AND (name LIKE ? OR participants LIKE ? OR analysis LIKE ?)"
        args += [f"%{q}%"] * 3
    if since:
        sql += " AND happened_at>=?"; args.append(since)
    sql += " ORDER BY happened_at DESC LIMIT ?"; args.append(limit)
    return [row_to_meeting(r) for r in c.execute(sql, args).fetchall()]


def save_analysis(c: sqlite3.Connection, mid: str, analysis: dict) -> None:
    c.execute("UPDATE meetings SET analysis=?, status='analyzed', error=NULL WHERE id=?",
              (json.dumps(analysis, ensure_ascii=False), mid))
    # Replace AI-generated open actions for this meeting; keep ones already marked done.
    c.execute("DELETE FROM actions WHERE meeting_id=? AND status='open'", (mid,))
    for a in analysis.get("action_items", []):
        c.execute("INSERT INTO actions (meeting_id, text, owner, due, status, created_at) VALUES (?,?,?,?,?,?)",
                  (mid, a["text"], a.get("owner"), a.get("due"), "open", now_iso()))


def set_status(c: sqlite3.Connection, mid: str, status: str, error: str | None = None) -> None:
    c.execute("UPDATE meetings SET status=?, error=? WHERE id=?", (status, error, mid))


def list_actions(c: sqlite3.Connection, status: str | None = "open", owner: str | None = None) -> list[dict]:
    sql = ("SELECT a.*, m.name AS meeting_name, m.happened_at, m.mtype FROM actions a "
           "JOIN meetings m ON m.id=a.meeting_id WHERE 1=1")
    args: list = []
    if status:
        sql += " AND a.status=?"; args.append(status)
    if owner:
        sql += " AND a.owner LIKE ?"; args.append(f"%{owner}%")
    sql += " ORDER BY (a.due IS NULL), a.due, m.happened_at DESC"
    return [dict(r) for r in c.execute(sql, args).fetchall()]
