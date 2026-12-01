"""Push a qualified sales call into Odoo CRM as a lead (XML-RPC, standard Odoo external API).

Two steps by design, like the team's existing Odoo flow: preview → explicit confirm.
"""
import xmlrpc.client

from .config import settings


class OdooError(RuntimeError):
    pass


def lead_payload(meeting: dict) -> dict:
    a = meeting.get("analysis") or {}
    s = a.get("sales") or {}
    ext = [p for p in meeting.get("participants", []) if p["email"].split("@")[-1] in meeting.get("external_domains", [])]
    contact = ext[0] if ext else {}
    desc = [s.get("crm_note") or a.get("summary", "")]
    if s.get("pains"):
        desc.append("Біль: " + "; ".join(s["pains"]))
    if s.get("next_step"):
        desc.append("Наступний крок: " + s["next_step"])
    if meeting.get("url"):
        desc.append("Запис: " + meeting["url"])
    return {
        "name": f"{s.get('company') or contact.get('email', '').split('@')[-1] or meeting['name']} — {s.get('use_case') or 'з дзвінка'}",
        "partner_name": s.get("company") or "",
        "contact_name": contact.get("name") or "",
        "email_from": contact.get("email") or "",
        "description": "\n".join(d for d in desc if d),
    }


def create_lead(payload: dict) -> int:
    if not settings.odoo_ready:
        raise OdooError("Odoo не налаштовано (ODOO_URL/ODOO_DB/ODOO_USER/ODOO_API_KEY)")
    o = settings.odoo
    try:
        common = xmlrpc.client.ServerProxy(f"{o['url']}/xmlrpc/2/common")
        uid = common.authenticate(o["db"], o["user"], o["key"], {})
        if not uid:
            raise OdooError("Odoo: невірний логін або API-ключ")
        models = xmlrpc.client.ServerProxy(f"{o['url']}/xmlrpc/2/object")
        return int(models.execute_kw(o["db"], uid, o["key"], "crm.lead", "create", [{**payload, "type": "lead"}]))
    except (xmlrpc.client.Fault, OSError) as e:
        raise OdooError(f"Odoo: {e}") from e
