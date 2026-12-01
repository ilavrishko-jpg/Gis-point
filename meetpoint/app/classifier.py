"""Rule-based meeting type detection, tuned to how GIS-Point names its meetings.

Rules run first (free, instant, predictable). Users can override the type on the meeting page.
"""
import re

TYPES = {
    "sales": "Продажі / партнери",
    "interview": "Співбесіда",
    "one_on_one": "1:1",
    "weekly": "Тижнева нарада",
    "huddle": "Щоденний хадл",
    "leadgen": "Лідген / маркетинг",
    "finance": "Фінанси",
    "internal": "Внутрішня",
}

FREEMAIL = {"gmail.com", "yahoo.com", "outlook.com", "hotmail.com", "icloud.com", "ukr.net", "i.ua", "meta.ua",
            "proton.me", "protonmail.com"}

_RULES: list[tuple[str, re.Pattern]] = [
    ("interview", re.compile(r"interv|співбесід|собесед|final interv|candidate|кандидат", re.I)),
    ("huddle", re.compile(r"\bdaily\b|\bdayli\b|daily meet|хадл|стендап|stand-?up", re.I)),
    ("one_on_one", re.compile(r"\b121\b|\b1[:\-]1\b|one[- ]on[- ]one|catch-?up", re.I)),
    ("weekly", re.compile(r"weekly sync|тижнев|\bweekly\b(?!.*121)", re.I)),
    ("leadgen", re.compile(r"lead ?gen|лідген|портрет|outreach|marketing|маркетинг", re.I)),
    ("finance", re.compile(r"фінанс|finance|бухгалтер|valuation|cash|бюджет", re.I)),
]


def external_domains(emails: list[str], internal_domain: str) -> list[str]:
    out = []
    for e in emails:
        if "@" not in (e or ""):
            continue
        d = e.split("@", 1)[1].lower()
        if d != internal_domain and d not in out:
            out.append(d)
    return out


def classify(name: str, emails: list[str], internal_domain: str = "gis-point.com") -> str:
    name = name or ""
    for mtype, rx in _RULES:
        if rx.search(name):
            return mtype
    company_domains = [d for d in external_domains(emails, internal_domain) if d not in FREEMAIL]
    if company_domains:
        return "sales"
    if re.search(r"\sx\s|×|\bmeeting gis|gis-?point\s*[-|/]\s*\w", name, re.I) and external_domains(emails, internal_domain):
        return "sales"
    return "internal"
