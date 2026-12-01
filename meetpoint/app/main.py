"""MeetPoint — GIS-Point meeting intelligence. Run: uvicorn app.main:app --reload"""
import base64
import re
import secrets
import uuid
from contextlib import asynccontextmanager
from datetime import datetime, timedelta, timezone
from pathlib import Path

from fastapi import BackgroundTasks, FastAPI, Form, Request, UploadFile
from fastapi.responses import HTMLResponse, RedirectResponse, Response
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates

from . import ai, db, metrics, odoo, seed, tldv
from .classifier import TYPES, classify, external_domains
from .config import settings

ROOT = Path(__file__).parent


@asynccontextmanager
async def lifespan(_app: FastAPI):
    db.init()
    yield


app = FastAPI(title="MeetPoint", lifespan=lifespan)
app.mount("/static", StaticFiles(directory=ROOT / "static"), name="static")
templates = Jinja2Templates(directory=ROOT / "templates")

STAGES = ["New", "Qualified", "Booked Meeting", "Proposal", "Negotiation", "Won", "Lost", "Partner/Other"]
REC = {"strong_hire": "Наймати однозначно", "hire": "Наймати", "maybe": "Під питанням", "no_hire": "Не наймати"}


def _fmt_dt(s: str | None) -> str:
    if not s:
        return ""
    d = datetime.fromisoformat(s.replace("Z", "+00:00")).astimezone()
    return d.strftime("%d.%m.%Y %H:%M")


def _fmt_dur(sec: int | None) -> str:
    m = round((sec or 0) / 60)
    return f"{m // 60} год {m % 60} хв" if m >= 60 else f"{m} хв"


templates.env.globals.update(TYPES=TYPES, STAGES=STAGES, REC=REC, settings=settings)
templates.env.filters.update(dt=_fmt_dt, dur=_fmt_dur)


# ---------- optional basic auth ----------
@app.middleware("http")
async def basic_auth(request: Request, call_next):
    if settings.app_password and not request.url.path.startswith("/static"):
        ok = False
        h = request.headers.get("authorization", "")
        if h.startswith("Basic "):
            try:
                user, _, pwd = base64.b64decode(h[6:]).decode().partition(":")
                ok = secrets.compare_digest(user, settings.app_user) and secrets.compare_digest(pwd, settings.app_password)
            except Exception:
                ok = False
        if not ok:
            return Response("Потрібна авторизація", 401, {"WWW-Authenticate": 'Basic realm="MeetPoint"'})
    return await call_next(request)


def render(request: Request, name: str, **ctx) -> HTMLResponse:
    ctx.setdefault("flash", request.query_params.get("msg"))
    ctx.setdefault("flash_err", request.query_params.get("err"))
    return templates.TemplateResponse(request, name, ctx)


def back(url: str, msg: str | None = None, err: str | None = None) -> RedirectResponse:
    from urllib.parse import urlencode
    qs = urlencode({k: v for k, v in {"msg": msg, "err": err}.items() if v})
    return RedirectResponse(f"{url}{'?' + qs if qs else ''}", status_code=303)


# ---------- background job ----------
def run_analysis(mid: str) -> None:
    with db.session() as c:
        m = db.get_meeting(c, mid)
        if not m:
            return
        try:
            if m["source"] == "tldv" and not (m.get("transcript") or "").strip():
                m["transcript"] = tldv.fetch_transcript(mid)
                c.execute("UPDATE meetings SET transcript=? WHERE id=?", (m["transcript"], mid))
                c.commit()
            analysis = ai.analyze(m)
            db.save_analysis(c, mid, analysis)
        except (ai.AIError, tldv.TldvError) as e:
            db.set_status(c, mid, "error", str(e))
        except Exception as e:  # keep the UI informative on unexpected failures
            db.set_status(c, mid, "error", f"Неочікувана помилка: {e}")


# ---------- pages ----------
@app.get("/", response_class=HTMLResponse)
def dashboard(request: Request, days: int = 30):
    with db.session() as c:
        ms = db.list_meetings(c, limit=2000)
        acts = db.list_actions(c, "open")
    return render(request, "dashboard.html", o=metrics.overview(ms, acts, days), empty=not ms, nav="home")


@app.get("/meetings", response_class=HTMLResponse)
def meetings(request: Request, type: str | None = None, q: str | None = None):
    with db.session() as c:
        ms = db.list_meetings(c, mtype=type or None, q=q or None)
    return render(request, "meetings.html", meetings=ms, ftype=type or "", q=q or "", nav="meetings")


@app.get("/meetings/{mid}", response_class=HTMLResponse)
def meeting(request: Request, mid: str):
    with db.session() as c:
        m = db.get_meeting(c, mid)
        if not m:
            return back("/meetings", err="Зустріч не знайдено")
        acts = [dict(r) for r in c.execute("SELECT * FROM actions WHERE meeting_id=? ORDER BY id", (mid,))]
    return render(request, "meeting.html", m=m, a=m["analysis"], actions=acts, nav="meetings")


@app.post("/meetings/{mid}/analyze")
def analyze(mid: str, bg: BackgroundTasks):
    with db.session() as c:
        if not db.get_meeting(c, mid):
            return back("/meetings", err="Зустріч не знайдено")
        db.set_status(c, mid, "analyzing")
    bg.add_task(run_analysis, mid)
    return back(f"/meetings/{mid}", msg="Аналіз запущено — сторінка оновиться автоматично")


@app.post("/meetings/{mid}/type")
def set_type(mid: str, mtype: str = Form(...)):
    if mtype not in TYPES:
        return back(f"/meetings/{mid}", err="Невідомий тип")
    with db.session() as c:
        c.execute("UPDATE meetings SET mtype=? WHERE id=?", (mtype, mid))
    return back(f"/meetings/{mid}", msg="Тип змінено. Перезапустіть аналіз, щоб отримати відповідний блок.")


@app.post("/meetings/{mid}/transcript")
def set_transcript(mid: str, transcript: str = Form(...)):
    with db.session() as c:
        c.execute("UPDATE meetings SET transcript=? WHERE id=?", (transcript.strip(), mid))
    return back(f"/meetings/{mid}", msg="Транскрипт збережено")


@app.post("/meetings/{mid}/delete")
def delete_meeting(mid: str):
    with db.session() as c:
        c.execute("DELETE FROM meetings WHERE id=?", (mid,))
    return back("/meetings", msg="Зустріч видалено з MeetPoint (у tldv вона лишилась)")


@app.get("/meetings/{mid}/odoo", response_class=HTMLResponse)
def odoo_preview(request: Request, mid: str):
    with db.session() as c:
        m = db.get_meeting(c, mid)
    if not m or not (m.get("analysis") or {}).get("sales"):
        return back(f"/meetings/{mid}", err="Спершу проаналізуйте зустріч як «Продажі»")
    return render(request, "odoo_preview.html", m=m, p=odoo.lead_payload(m), nav="sales")


@app.post("/meetings/{mid}/odoo")
def odoo_confirm(mid: str, name: str = Form(...), partner_name: str = Form(""), contact_name: str = Form(""),
                 email_from: str = Form(""), description: str = Form("")):
    payload = dict(name=name, partner_name=partner_name, contact_name=contact_name, email_from=email_from,
                   description=description)
    try:
        lead_id = odoo.create_lead(payload)
    except odoo.OdooError as e:
        return back(f"/meetings/{mid}/odoo", err=str(e))
    with db.session() as c:
        c.execute("UPDATE meetings SET odoo_lead_id=? WHERE id=?", (lead_id, mid))
    return back(f"/meetings/{mid}", msg=f"Лід створено в Odoo (#{lead_id})")


@app.get("/new", response_class=HTMLResponse)
def new_form(request: Request):
    return render(request, "new.html", nav="new")


@app.post("/new")
async def new_meeting(name: str = Form(...), happened_at: str = Form(""), duration_min: int = Form(30),
                      participants: str = Form(""), transcript: str = Form(""), file: UploadFile | None = None,
                      mtype: str = Form("auto")):
    text = transcript
    if file and file.filename:
        raw = (await file.read()).decode("utf-8", errors="replace")
        # strip WebVTT/SRT timing lines
        text = "\n".join(l for l in raw.splitlines()
                         if l.strip() and l.strip() != "WEBVTT" and "-->" not in l and not l.strip().isdigit())
    emails = re.findall(r"[\w.+-]+@[\w-]+\.[\w.-]+", participants)
    people = [{"name": e.split("@")[0], "email": e} for e in emails]
    when = happened_at or datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M")
    when_iso = datetime.fromisoformat(when).astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    m = {"id": f"upload:{uuid.uuid4().hex[:12]}", "source": "upload", "name": name, "happened_at": when_iso,
         "duration_sec": duration_min * 60, "organizer": None, "participants": people,
         "external_domains": external_domains(emails, settings.internal_domain),
         "mtype": mtype if mtype in TYPES else classify(name, emails, settings.internal_domain),
         "transcript": text.strip()}
    with db.session() as c:
        db.upsert_meeting(c, m)
    return back(f"/meetings/{m['id']}", msg="Зустріч додано. Натисніть «Аналізувати».")


@app.post("/sync")
def sync(bg: BackgroundTasks, days: int = Form(14), auto_analyze: str = Form("")):
    try:
        items = tldv.fetch_meetings(days=days)
    except tldv.TldvError as e:
        return back("/settings", err=str(e))
    new_ids = []
    with db.session() as c:
        for m in items:
            if db.upsert_meeting(c, m):
                new_ids.append(m["id"])
        if auto_analyze:
            for mid in new_ids:
                db.set_status(c, mid, "analyzing")
    if auto_analyze:
        for mid in new_ids:
            bg.add_task(run_analysis, mid)
    return back("/meetings", msg=f"Синхронізовано {len(items)} зустрічей з tldv, нових: {len(new_ids)}")


@app.get("/actions", response_class=HTMLResponse)
def actions(request: Request, status: str = "open", owner: str = ""):
    with db.session() as c:
        acts = db.list_actions(c, None if status == "all" else status, owner or None)
    today = datetime.now(timezone.utc).strftime("%Y-%m-%d")
    owners = sorted({a["owner"] for a in acts if a.get("owner")})
    return render(request, "actions.html", actions=acts, status=status, owner=owner, owners=owners, today=today,
                  nav="actions")


@app.post("/actions/{aid}/toggle")
def toggle_action(aid: int, next: str = Form("/actions")):
    with db.session() as c:
        c.execute("UPDATE actions SET status=CASE status WHEN 'open' THEN 'done' ELSE 'open' END WHERE id=?", (aid,))
    return RedirectResponse(next if next.startswith("/") else "/actions", status_code=303)


@app.get("/sales", response_class=HTMLResponse)
def sales(request: Request):
    with db.session() as c:
        ms = db.list_meetings(c, mtype="sales")
    board = {s: [] for s in STAGES}
    pending = []
    for m in ms:
        s = (m.get("analysis") or {}).get("sales")
        if s:
            board.setdefault(s["suggested_stage"], []).append(m)
        else:
            pending.append(m)
    return render(request, "sales.html", board=board, pending=pending, nav="sales")


@app.get("/hiring", response_class=HTMLResponse)
def hiring(request: Request):
    with db.session() as c:
        ms = db.list_meetings(c, mtype="interview")
    return render(request, "hiring.html", meetings=ms, nav="hiring")


@app.get("/ask", response_class=HTMLResponse)
def ask_form(request: Request):
    return render(request, "ask.html", answer=None, question="", days=30, ftype="", nav="ask")


@app.post("/ask", response_class=HTMLResponse)
def ask(request: Request, question: str = Form(...), days: int = Form(30), ftype: str = Form("")):
    since = (datetime.now(timezone.utc) - timedelta(days=days)).strftime("%Y-%m-%dT%H:%M:%SZ")
    with db.session() as c:
        ms = [m for m in db.list_meetings(c, mtype=ftype or None, since=since, limit=150) if m.get("analysis")]
    answer, err = None, None
    if not ms:
        err = "Немає проаналізованих зустрічей за цей період"
    else:
        try:
            answer = ai.ask(question, ms)
        except ai.AIError as e:
            err = str(e)
    return render(request, "ask.html", answer=answer, question=question, days=days, ftype=ftype, used=len(ms),
                  flash_err=err, nav="ask")


@app.get("/settings", response_class=HTMLResponse)
def settings_page(request: Request):
    return render(request, "settings.html", nav="settings")


@app.post("/demo")
def load_demo():
    n = seed.load()
    return back("/", msg=f"Завантажено демо-зустрічей: {n}")


@app.get("/healthz")
def healthz():
    return {"ok": True}
