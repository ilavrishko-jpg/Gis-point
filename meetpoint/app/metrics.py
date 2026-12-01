"""Dashboard numbers: where leadership time goes, and whether meetings pay for themselves."""
from collections import Counter, defaultdict
from datetime import datetime, timedelta, timezone

from .classifier import TYPES


def _dt(s: str) -> datetime:
    return datetime.fromisoformat(s.replace("Z", "+00:00"))


def overview(meetings: list[dict], actions_open: list[dict], days: int = 30) -> dict:
    now = datetime.now(timezone.utc)
    since = now - timedelta(days=days)
    recent = [m for m in meetings if _dt(m["happened_at"]) >= since]
    hours_by_type: dict[str, float] = defaultdict(float)
    for m in recent:
        hours_by_type[m["mtype"]] += (m.get("duration_sec") or 0) / 3600

    weeks: dict[str, float] = defaultdict(float)
    for m in meetings:
        d = _dt(m["happened_at"])
        if d >= now - timedelta(weeks=8):
            wk = (d - timedelta(days=d.weekday())).date()
            weeks[wk] += (m.get("duration_sec") or 0) / 3600

    analyzed = [m for m in recent if m.get("analysis")]
    async_ = [m for m in analyzed if m["analysis"].get("could_be_async")]
    eff = [m["analysis"].get("effectiveness_score", 0) for m in analyzed]
    today = now.strftime("%Y-%m-%d")
    overdue = [a for a in actions_open if a.get("due") and a["due"] < today]

    sales = [m for m in recent if m["mtype"] == "sales"]
    accounts = Counter()
    for m in sales:
        s = (m.get("analysis") or {}).get("sales") or {}
        accounts[s.get("company") or (m["external_domains"][0] if m["external_domains"] else m["name"])] += 1

    return {
        "days": days,
        "meetings": len(recent),
        "hours": round(sum(hours_by_type.values()), 1),
        "hours_by_type": sorted(((TYPES.get(k, k), k, round(v, 1)) for k, v in hours_by_type.items()),
                                key=lambda x: -x[2]),
        "weeks": [(k.strftime("%d.%m"), v) for k, v in sorted(weeks.items())],
        "analyzed": len(analyzed),
        "async_count": len(async_),
        "async_hours": round(sum((m.get("duration_sec") or 0) for m in async_) / 3600, 1),
        "async_meetings": async_[:5],
        "avg_effectiveness": round(sum(eff) / len(eff), 1) if eff else None,
        "open_actions": len(actions_open),
        "overdue": overdue[:8],
        "overdue_count": len(overdue),
        "sales_calls": len(sales),
        "top_accounts": accounts.most_common(8),
        "unanalyzed": [m for m in recent if not m.get("analysis")][:6],
    }
