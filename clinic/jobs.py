"""Scheduled work, called by Supabase pg_cron."""
import os
import smtplib
from datetime import timedelta
from email.message import EmailMessage
from .db import q, one, now, stamp, settings
from . import booking as bk, wa

LIVE = "a.status IN ('booked','confirmed')"


def reminders():
    for flag, hours in (("r2", 2), ("r24", 24)):
        # Claim first, so overlapping runs cannot send twice.
        rows = q(f"UPDATE cms.appts a SET {flag}=1 FROM cms.patients p, cms.doctors d, cms.contacts c "
                 f"WHERE p.id=a.patient_id AND d.id=a.doctor_id AND c.phone=p.phone AND {LIVE} AND a.{flag}=0 "
                 "AND NOT c.optout_reminders AND a.start>%s AND a.start<=%s "
                 "RETURNING a.id, a.start, p.phone, p.name, d.name AS doctor",
                 stamp()[:16], stamp(now() + timedelta(hours=hours))[:16])
        for r in rows:
            when = bk.nice(r["start"])
            text = f"Reminder: {r['name']}, {when} with {r['doctor']}."
            if flag == "r24":
                wa.notify(r["phone"], text, "appointment_reminder", [r["name"], when, r["doctor"]],
                          [(f"confirm:{r['id']}", "Confirm"), (f"resch:{r['id']}", "Reschedule"), (f"cancel:{r['id']}", "Cancel")])
            else:
                wa.notify(r["phone"], text, "appointment_soon", [r["name"], when, r["doctor"]])
                q("UPDATE cms.appts SET r24=1 WHERE id=%s", r["id"])


def follow_ups():
    if bk.quiet():
        return
    rows = q("UPDATE cms.visits v SET reminded=true FROM cms.appts a, cms.patients p, cms.doctors d, cms.contacts c "
             "WHERE a.id=v.appt_id AND p.id=a.patient_id AND d.id=a.doctor_id AND c.phone=p.phone AND NOT v.reminded "
             "AND v.follow_up_date IS NOT NULL AND v.follow_up_date<=%s AND NOT c.optout_promo "
             "RETURNING p.phone, p.name, d.name AS doctor", (now().date() + timedelta(days=1)).isoformat())
    for r in rows:
        wa.notify(r["phone"], f"{r['name']}, your follow-up with {r['doctor']} is due.", "follow_up",
                  [r["name"], r["doctor"]], [("book", "Book")])


def tick():
    bk.expire_holds()
    wa.retry_failed()
    reminders()
    follow_ups()
    bk.fill_waitlist()


def summary(first, last):
    """Totals only; used by both the dashboard and the email so they always match."""
    span = (first, last)
    by = {r["status"]: r["n"] for r in q("SELECT status, count(*) AS n FROM cms.appts WHERE left(start,10) BETWEEN %s AND %s GROUP BY status", *span)}
    count = lambda sql: one(sql, *span)["n"]
    tomorrow = (now().date() + timedelta(days=1)).isoformat()
    return {
        "total_appointments": sum(n for s, n in by.items() if s not in ("held", "expired")),
        "completed": by.get("completed", 0),
        "cancelled": by.get("cancelled", 0),
        "no_shows": by.get("noshow", 0),
        "new_patients": count("SELECT count(*) AS n FROM cms.patients WHERE left(created,10) BETWEEN %s AND %s"),
        "filled_from_waitlist": count("SELECT count(*) AS n FROM cms.waitlist w JOIN cms.appts a ON a.id=w.appt_id "
                                      "WHERE w.status='filled' AND left(a.start,10) BETWEEN %s AND %s"),
        "collections_rs": float(count("SELECT coalesce(sum(amount),0) AS n FROM cms.invoices WHERE status='paid' AND left(paid_at,10) BETWEEN %s AND %s")),
        "failed_messages": count("SELECT count(*) AS n FROM cms.messages WHERE status='failed' AND left(ts,10) BETWEEN %s AND %s"),
        "booked_tomorrow": one("SELECT count(*) AS n FROM cms.appts WHERE status IN ('booked','confirmed') AND left(start,10)=%s", tomorrow)["n"],
    }


def daily_report():
    day = now().date().isoformat()
    data = summary(day, day)
    if not os.environ.get("SMTP_USER"):
        return
    m = EmailMessage()
    m["Subject"] = f"{settings()['clinic_name']}: report for {day}"
    m["From"], m["To"] = os.environ["SMTP_USER"], os.environ.get("REPORT_TO")
    m.set_content("\n".join(f"{k.replace('_', ' ').capitalize()}: {v:g}" for k, v in data.items()))
    with smtplib.SMTP_SSL(os.environ.get("SMTP_HOST", "smtp.gmail.com"), 465, timeout=20) as s:
        s.login(os.environ["SMTP_USER"], os.environ["SMTP_PASS"])
        s.send_message(m)
