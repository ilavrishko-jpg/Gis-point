# MeetPoint: GIS-Point's own meeting OS

Records, transcribes and stores meetings **without a tldv licence**, and turns them into management decisions built around how GIS-Point actually runs: sales calls, hiring, 1:1s, daily huddles, weekly syncs, lead-gen and finance meetings, plus the Scaling Up (Harnish) rhythm.

## Without tldv: recording → transcript → cheap storage

| Step | How | Cost |
|---|---|---|
| **Recording** | "Record meeting" page: the browser (Chrome/Edge) records the Meet/Zoom/Teams tab plus your mic. No bot, no extension. Uploads in 10-second chunks, so a dropped connection does not lose the recording. | 0 |
| **Other sources** | Upload a file: Google Meet recording from Drive, Zoom, a voice recorder, a phone (mp4/webm/m4a/mp3/wav…) | 0 |
| **Compression** | ffmpeg: audio Opus ≈ 15–20 MB/hour, video 480p H.264 ≈ 100–200 MB/hour (raw browser recording is 300–900 MB/hour). The raw file is deleted after processing. | 0 |
| **Storage** | A folder on the server, or any S3-compatible storage: **Cloudflare R2** (~$0.015/GB-month, first 10 GB free, no download fees), **Backblaze B2** (~$0.006/GB-month), Hetzner, MinIO | ≈ $0–3/month |
| **Transcript** | `TRANSCRIBER=local`: Whisper (faster-whisper) on your own server, free. Or `groq` (~$0.04/audio hour) if the server is weak | 0 – ≈ $5/month |
| **Who is speaking** | The recorder writes your mic to the left channel and the meeting to the right, so the transcript shows "Я" (me) / "Співрозмовники" (others). Your mic's echo of the other party is filtered out automatically. | 0 |
| **Analysis** | Claude, as before | tokens only |

Clicking a timestamp `[00:12:03]` in the transcript jumps the player to that moment.

**Whisper model choice** (`WHISPER_MODEL`): `small` is the minimum for Ukrainian on a 4-core CPU; `large-v3-turbo` gives noticeably better Ukrainian and runs comfortably on a GPU or 8+ cores. If the server is weak, use `TRANSCRIBER=groq`.

**Consent to record:** warn participants at the start; for EU clients this is a GDPR requirement.

### Moving off tldv
1. Settings → "Moving off tldv" → period "1095 days" + "Copy transcripts" → all old transcripts are kept in MeetPoint.
2. Download the videos you need from tldv manually (if you want them) and upload them through "Upload file".
3. Cancel the licence. `TLDV_API_KEY` is no longer needed.

## Compared with tldv

| | tldv | MeetPoint |
|---|---|---|
| Recording and transcript | ✅ (paid) | **its own**: browser recorder + Whisper, stored in your own storage |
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
cp .env.example .env          # minimum: ANTHROPIC_API_KEY; you also need ffmpeg on the system
uvicorn app.main:app --reload # http://localhost:8000
```

Without keys: open the app and click **"Load demo"** to explore it on made-up data.

Tests: `python -m pytest -q`

## Keys

| Variable | Where to get it | Required |
|---|---|---|
| `ANTHROPIC_API_KEY` | console.anthropic.com → API Keys | for analysis |
| `STORAGE_BACKEND`, `S3_*` | R2: Cloudflare → R2 → Manage API tokens; B2: App Keys | for cloud storage (otherwise a local folder) |
| `TRANSCRIBER`, `WHISPER_MODEL` | — (local) or console.groq.com | transcription |
| `TLDV_API_KEY` | tldv → Settings → Integrations / API | only for importing old meetings |
| `ODOO_URL`, `ODOO_DB`, `ODOO_USER`, `ODOO_API_KEY` | Odoo → My Profile → Account Security → API Keys | for pushing leads |
| `APP_PASSWORD` | your own | **required on a server** (Basic Auth) |

## Deployment

```bash
docker compose up -d --build
```

The cheapest option is a VPS with 4 vCPU / 8 GB (e.g. Hetzner CPX31, ~€15/month): app + Whisper `small` + DB. Recordings go to R2/B2. The database is one SQLite file in `/data`. **HTTPS is required**: browsers only allow screen and mic capture on https (or localhost); Caddy in front of the app does this in one line. Always set `APP_PASSWORD`.

## How it works

```
Browser recorder / file ──▶ ffmpeg (compress) ──▶ R2/B2/disk ──▶ Whisper (transcript, me/others)
tldv API (import) ─────────────────────────────────────┐            │
                                                       ▼            ▼
                                     SQLite ──▶ classifier ──▶ Claude (structured output, schema per type)
                                                                       │
                     Odoo (crm.lead, preview → confirm) ◀── sales ─────┤
                     Actions / Dashboard / Pipeline / Hiring ◀──────────┘
```

- `app/classifier.py`: meeting types from GIS-Point naming conventions ("121", "dayli meet", "Final Interv", external domains → sales). You can change the type by hand on the meeting page.
- `app/ai.py`: a single Claude call per meeting with a strict output schema; the model is set by `MEETPOINT_MODEL`.
- `app/tldv.py`: sync of metadata; the transcript is fetched lazily, only at analysis time.
- `app/odoo.py`: XML-RPC `crm.lead.create`, only after explicit confirmation on the preview screen.
- `app/templates/record.html`: browser recorder (getDisplayMedia + mic → stereo, MediaRecorder, chunked upload).
- `app/pipeline.py`, `app/media.py`, `app/storage.py`, `app/transcribe.py`: compression, storage, transcription.

## Roadmap (next steps)
1. Auto-sync on a schedule (cron/worker) + Slack/Telegram digest "what was agreed today".
2. Account card: every call with one company in a single timeline, synced with the Odoo opportunity.
3. Chrome extension: a "Record" button right inside Google Meet + auto-fill of participants from Google Calendar.
4. Multiple users / roles (Sales sees sales, HR sees hiring), Google SSO.
5. An automatic meeting bot that joins from the calendar on its own (self-hosted open source, e.g. Vexa/Attendee) for meetings nobody remembered to record.
6. Per-person speaker separation inside the "others" channel (pyannote).
