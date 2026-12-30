"""DPDP Act: requests from patients, copies of their data, erasure and retention."""
import json
from datetime import timedelta
from .db import q, one, tx, now, stamp, settings

RESPOND_DAYS = 90  # Rule 14(3): grievances within 90 days
KEEP_DAYS = 365    # Rule 8(3): personal data and processing logs for at least one year


def open_request(phone, kind):
    due = (now().date() + timedelta(days=RESPOND_DAYS)).isoformat()
    row = one("SELECT id, due FROM cms.requests WHERE phone=%s AND kind=%s AND status='open'", phone, kind) or \
        one("INSERT INTO cms.requests(phone,kind,created,due) VALUES(%s,%s,%s,%s) RETURNING id, due", phone, kind, stamp(), due)
    return f"P{row['id']:04d}", row["due"]


def consented(phone, patient_id=None):
    """Whether the latest consent of this patient (or of anyone on this phone) is a grant."""
    rows = q("SELECT DISTINCT ON (c.patient_id) c.status FROM cms.consents c JOIN cms.patients p ON p.id=c.patient_id "
             "WHERE p.phone=%s AND (%s::bigint IS NULL OR p.id=%s) ORDER BY c.patient_id, c.id DESC", phone, patient_id, patient_id)
    return any(r["status"] == "granted" for r in rows)


def withdraw(phone):
    """Takes effect at once: as easy as giving consent."""
    q("UPDATE cms.contacts SET optout_reminders=true, optout_promo=true WHERE phone=%s", phone)
    q("DELETE FROM cms.waitlist WHERE status='waiting' AND patient_id IN (SELECT id FROM cms.patients WHERE phone=%s)", phone)
    for p in q("SELECT id FROM cms.patients WHERE phone=%s", phone):
        q("INSERT INTO cms.consents(patient_id,type,status,source,ts) VALUES(%s,'messaging','withdrawn','whatsapp',%s)", p["id"], stamp())


def export(patient_id):
    """Everything held about one patient."""
    p = one("SELECT * FROM cms.patients WHERE id=%s", patient_id)
    by_patient = lambda table: q(f"SELECT * FROM cms.{table} WHERE patient_id=%s ORDER BY 1", patient_id)
    return {
        "clinic": settings()["clinic_name"], "exported": stamp(), "patient": p,
        "consents": by_patient("consents"), "appointments": by_patient("appts"), "waitlist": by_patient("waitlist"),
        "invoices": by_patient("invoices"),
        "visits": q("SELECT v.* FROM cms.visits v JOIN cms.appts a ON a.id=v.appt_id WHERE a.patient_id=%s", patient_id),
        "messages": q("SELECT direction, body, status, ts FROM cms.messages WHERE phone=%s ORDER BY id", p["phone"]),
        "shared_with": ["Meta (WhatsApp delivery)", "Vercel (hosting)", "Supabase (database)"],
    }


def erase(patient_id, phone):
    """Removes identity and chats from the working records. A sealed copy is kept for the legal minimum."""
    with tx():
        last_on_phone = not one("SELECT 1 FROM cms.patients WHERE phone=%s AND id<>%s", phone, patient_id)
        kept = export(patient_id)
        if not last_on_phone:
            kept.pop("messages")
        q("INSERT INTO cms.retained(patient_id,data,created,purge_after) VALUES(%s,%s,%s,%s)",
          patient_id, json.dumps(kept, default=str), stamp(), stamp(now() + timedelta(days=KEEP_DAYS)))
        q("DELETE FROM cms.waitlist WHERE patient_id=%s AND status<>'filled'", patient_id)
        q("UPDATE cms.patients SET name='Erased patient', age=NULL, phone=%s WHERE id=%s", f"erased-{patient_id}", patient_id)
        if last_on_phone:
            q("DELETE FROM cms.messages WHERE phone=%s", phone)
            q("DELETE FROM cms.contacts WHERE phone=%s", phone)
            q("DELETE FROM cms.requests WHERE phone=%s AND status='done'", phone)
            q("UPDATE cms.requests SET phone=%s WHERE phone=%s", f"erased-{patient_id}", phone)


def purge():
    """Daily clean-up of data past its retention period."""
    q("DELETE FROM cms.retained WHERE purge_after<%s", stamp())
    months = max(12, int(settings()["message_months"]))
    q("DELETE FROM cms.messages WHERE ts<%s", stamp(now() - timedelta(days=months * 31)))
