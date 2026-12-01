import os
import tempfile

import pytest

os.environ["MEETPOINT_DB"] = os.path.join(tempfile.mkdtemp(), "t.db")
os.environ["APP_PASSWORD"] = ""

from fastapi.testclient import TestClient  # noqa: E402

from app import db, odoo, seed  # noqa: E402

db.init()
from app.ai import Analysis  # noqa: E402
from app.classifier import classify  # noqa: E402
from app.main import app  # noqa: E402
from app.tldv import to_meeting  # noqa: E402

I = "gis-point.com"


@pytest.mark.parametrize("name,emails,expected", [
    ("GIS- Point/ Final Interv/ Oleg R./ Marketing Specialist", [f"hr@{I}", "x@gmail.com"], "interview"),
    ("dayli meet _ FlyBy", [f"a@{I}"], "huddle"),
    ("weekly 121 _ Sales", [f"a@{I}", f"b@{I}"], "one_on_one"),
    ("weekly _ 121 _ finance", [f"a@{I}"], "one_on_one"),
    ("Weekly sync Gis-point _", [f"a@{I}", f"b@{I}"], "weekly"),
    ("GIS-point lead generation", [f"a@{I}", "x@gmail.com"], "leadgen"),
    ("Фінанси", [f"a@{I}"], "finance"),
    ("GIS-Point - Dynatest", [f"a@{I}", "mik@dynatest.example"], "sales"),
    ("KOAC and GIS-Point", [f"a@{I}", "e@koac.example"], "sales"),
    ("Odoo - Sync call", [f"a@{I}", f"b@{I}"], "internal"),
    ("Ivanka/Ievgen connect", [f"a@{I}", "someone@gmail.com"], "internal"),
])
def test_classifier(name, emails, expected):
    assert classify(name, emails, I) == expected


def test_tldv_mapping():
    raw = {"id": "abc", "name": "GIS-Point - Acme", "happenedAt": "2026-11-25T11:00:00.000Z", "duration": 600,
           "url": "https://tldv.io/app/meetings/abc",
           "organizer": {"name": "Org", "email": f"org@{I}"},
           "invitees": [{"name": "", "email": "bob@acme.example"}, {"name": "Org", "email": f"org@{I}"}]}
    m = to_meeting(raw)
    assert m["id"] == "tldv:abc" and m["mtype"] == "sales"
    assert m["external_domains"] == ["acme.example"]
    assert len(m["participants"]) == 2 and m["participants"][1]["name"] == "bob"


def test_schema_builds():
    schema = Analysis.model_json_schema()
    assert "sales" in schema["properties"] and "interview" in schema["properties"]


def test_seed_and_pages():
    seed.load()
    c = TestClient(app)
    for path in ["/", "/meetings", "/actions", "/actions?status=all", "/sales", "/hiring", "/ask", "/new",
                 "/settings", "/meetings/demo:1", "/meetings/demo:3", "/meetings/demo:4", "/meetings/demo:5",
                 "/meetings/demo:9", "/meetings/demo:1/odoo", "/meetings?type=sales&q=Nord"]:
        r = c.get(path)
        assert r.status_code == 200, (path, r.text[:300])
    assert "NordRoad" in c.get("/sales").text


def test_toggle_action_and_upload():
    c = TestClient(app)
    with db.session() as s:
        aid = s.execute("SELECT id FROM actions WHERE status='open' LIMIT 1").fetchone()[0]
    c.post(f"/actions/{aid}/toggle", data={"next": "/actions"})
    with db.session() as s:
        assert s.execute("SELECT status FROM actions WHERE id=?", (aid,)).fetchone()[0] == "done"
    r = c.post("/new", data={"name": "GIS-Point x Acme", "participants": "bob@acme.example",
                              "transcript": "Bob: hi", "duration_min": "20", "mtype": "auto"},
               follow_redirects=False)
    assert r.status_code == 303
    with db.session() as s:
        row = s.execute("SELECT mtype FROM meetings WHERE name='GIS-Point x Acme'").fetchone()
    assert row[0] == "sales"


def test_odoo_payload():
    with db.session() as s:
        m = db.get_meeting(s, "demo:1")
    p = odoo.lead_payload(m)
    assert p["partner_name"] == "NordRoad Survey" and p["email_from"] == "jan@nordroad.example"


def test_analyze_without_key_sets_error():
    os.environ["ANTHROPIC_API_KEY"] = ""
    c = TestClient(app)
    c.post("/meetings/demo:9/analyze")
    with db.session() as s:
        m = db.get_meeting(s, "demo:9")
    assert m["status"] == "error" and "ANTHROPIC_API_KEY" in m["error"]


def test_basic_auth():
    os.environ["APP_PASSWORD"] = "s3cret"
    try:
        c = TestClient(app)
        assert c.get("/").status_code == 401
        assert c.get("/", auth=("admin", "s3cret")).status_code == 200
    finally:
        os.environ["APP_PASSWORD"] = ""
