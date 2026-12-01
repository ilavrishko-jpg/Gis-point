# MeetPoint: GIS-Point's own meeting OS

tldv records the meetings. MeetPoint turns them into management decisions, built around how GIS-Point actually runs: sales calls, hiring, 1:1s, daily huddles, weekly syncs, lead-gen and finance meetings, plus the Scaling Up (Harnish) rhythm.

## What it adds on top of tldv

| | tldv | MeetPoint |
|---|---|---|
| Recording and transcript | ✅ | uses tldv (plus manual upload of .txt/.vtt/.srt) |
| Generic AI notes | ✅ | **Analysis tailored to the meeting type** (detected automatically from GIS-Point naming conventions) |
| Sales | — | Deal qualification (pain, budget, timeline, decision-makers, objections, competitors, next step), **pipeline board of calls**, **create the lead in Odoo** (preview → confirm) |
| Hiring | — | **Candidate scorecard**: competencies scored 1–5 with evidence from the conversation; recommendation; what to check next |
| 1:1 | — | Commitments from both sides, blockers, KPIs, morale, coaching tip for the next 1:1 |
| Daily huddle | — | Done / today / stuck + metric of the day; flags when the huddle "turned into problem-solving" |
| Discipline (Scaling Up) | — | Meeting effectiveness score 1–10, a **"could this have been a chat update"** test, decision zone (people / strategy / execution / cash) |
| Actions | partially | **One action list across all meetings**, with owners, deadlines and overdue items |
| Questions | — | "Ask AI" across every meeting: *what did we promise client X?* |
| Dashboard | — | Meeting hours by type and by week, hours that could be won back, overdue actions, top accounts |

The interface is in Ukrainian; the AI writes in Ukrainian.

## Quick start (local)

```bash
cd meetpoint
pip install -r requirements.txt
cp .env.example .env          # fill in the keys (at least ANTHROPIC_API_KEY and TLDV_API_KEY)
uvicorn app.main:app --reload # http://localhost:8000
```

Without keys: open the app and click **"Load demo"** to explore it on made-up data.

Tests: `python -m pytest -q`

## Keys

| Variable | Where to get it | Required |
|---|---|---|
| `ANTHROPIC_API_KEY` | console.anthropic.com → API Keys | for analysis |
| `TLDV_API_KEY` | tldv → Settings → Integrations / API (Business plan) | for sync |
| `ODOO_URL`, `ODOO_DB`, `ODOO_USER`, `ODOO_API_KEY` | Odoo → My Profile → Account Security → API Keys | for pushing leads |
| `APP_PASSWORD` | your own | **required on a server** (Basic Auth) |

## Deployment

```bash
docker build -t meetpoint .
docker run -d -p 8000:8000 --env-file .env -v meetpoint-data:/data meetpoint
```

All data lives in a single SQLite file (`/data/meetpoint.db`); back it up as a file. Behind HTTPS (Caddy/nginx), always set `APP_PASSWORD`.

## How it works

```
tldv API ──sync──▶ SQLite ──▶ classifier (rules by name/domain) ──▶ Claude (structured output, schema per type)
                                                                       │
                     Odoo (crm.lead, preview → confirm) ◀── sales ─────┤
                     Actions / Dashboard / Pipeline / Hiring ◀──────────┘
```

- `app/classifier.py`: meeting types from GIS-Point naming conventions ("121", "dayli meet", "Final Interv", external domains → sales). You can change the type by hand on the meeting page.
- `app/ai.py`: a single Claude call per meeting with a strict output schema; the model is set by `MEETPOINT_MODEL`.
- `app/tldv.py`: sync of metadata; the transcript is fetched lazily, only at analysis time.
- `app/odoo.py`: XML-RPC `crm.lead.create`, only after explicit confirmation on the preview screen.

## Roadmap (next steps)
1. Auto-sync on a schedule (cron/worker) + Slack/Telegram digest "what was agreed today".
2. Account card: every call with one company in a single timeline, synced with the Odoo opportunity.
3. A tldv webhook "meeting ready" → instant analysis.
4. Multiple users / roles (Sales sees sales, HR sees hiring), Google SSO.
5. Own recorder (meeting bot) if you want to drop tldv entirely.
