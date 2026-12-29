"""Slots, holds, bookings and the waitlist."""
from datetime import date, datetime, timedelta
import psycopg
from .db import q, one, tx, now, stamp, settings
from . import wa

ACTIVE = ("booked", "confirmed", "checked_in")


class BookingError(Exception):
    pass


def nice(s):
    return datetime.fromisoformat(s).strftime("%a %d %b, %I:%M %p")


def ref(appt_id):
    return f"A{appt_id:05d}"


def expire_holds():
    """Releases lapsed holds. Waitlist offers that lapsed go back to waiting."""
    gone = q("UPDATE cms.appts SET status='expired' WHERE status='held' AND hold_until<%s RETURNING id,doctor_id,start", stamp())
    for a in gone:
        q("UPDATE cms.waitlist SET status='waiting', appt_id=NULL WHERE appt_id=%s AND status='offered'", a["id"])
    return gone


def _minutes(t):
    return int(t[:2]) * 60 + int(t[3:5])


def availability(doctor_id, first, last, lead_minutes=30):
    """{start: capacity left} for first..last (dates), honouring schedules, holidays, blocks and bookings."""
    sched = q("SELECT * FROM cms.schedules WHERE doctor_id=%s", doctor_id)
    blocks = q("SELECT * FROM cms.blocks WHERE (doctor_id=%s OR doctor_id IS NULL) AND day BETWEEN %s AND %s",
               doctor_id, first.isoformat(), last.isoformat())
    taken = {r["start"]: r["n"] for r in q(
        "SELECT start, count(*) AS n FROM cms.appts WHERE doctor_id=%s AND left(start,10) BETWEEN %s AND %s "
        "AND status NOT IN ('cancelled','expired') AND NOT (status='held' AND hold_until<%s) GROUP BY start",
        doctor_id, first.isoformat(), last.isoformat(), stamp())}
    earliest = now() + timedelta(minutes=lead_minutes)
    out, day = {}, first
    while day <= last:
        for s in sched:
            if s["weekday"] != day.weekday():
                continue
            for m in range(_minutes(s["start_time"]), _minutes(s["end_time"]) - s["slot_minutes"] + 1, s["slot_minutes"]):
                hhmm = f"{m // 60:02}:{m % 60:02}"
                start = f"{day.isoformat()}T{hhmm}"
                blocked = any(b["day"] == day.isoformat() and
                              (not b["start_time"] or b["start_time"] <= hhmm < (b["end_time"] or "24:00")) for b in blocks)
                left = s["capacity"] - taken.get(start, 0)
                if not blocked and left > 0 and datetime.fromisoformat(start) > earliest:
                    out[start] = left
        day += timedelta(days=1)
    return dict(sorted(out.items()))


def window():
    today = now().date()
    return today, today + timedelta(days=int(settings()["booking_days"]))


def capacity(doctor_id, start):
    d = date.fromisoformat(start[:10])
    for s in q("SELECT * FROM cms.schedules WHERE doctor_id=%s AND weekday=%s", doctor_id, d.weekday()):
        if s["start_time"] <= start[11:] < s["end_time"]:
            return s["capacity"]
    return 1


def _insert(patient_id, doctor_id, start, status, source, seats, hold_until=None, override=False):
    """Takes the first free seat; the unique index decides races."""
    left = datetime.fromisoformat(start) - now()
    for seat in seats:
        try:
            with tx():
                return one("INSERT INTO cms.appts(patient_id,doctor_id,start,status,source,seat,override,hold_until,r24,r2,created) "
                       "VALUES(%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s) RETURNING *",
                           patient_id, doctor_id, start, status, source, seat, override, hold_until,
                           int(left <= timedelta(hours=24)), int(left <= timedelta(hours=2)), stamp())
        except psycopg.errors.UniqueViolation as ex:
            if ex.diag.constraint_name == "appts_patient_day":
                raise BookingError("There is already an appointment with this doctor that day.")
    raise BookingError("That time was just taken. Please choose another.")


def _has_day(patient_id, doctor_id, day, ignore=None):
    return one("SELECT 1 FROM cms.appts WHERE patient_id=%s AND doctor_id=%s AND left(start,10)=%s "
               "AND status = ANY(%s) AND id <> %s", patient_id, doctor_id, day, list(ACTIVE), ignore or 0)


def hold(patient_id, doctor_id, start, replacing=None, minutes=5, source="whatsapp"):
    expire_holds()
    day = date.fromisoformat(start[:10])
    first, last = window()
    if not first <= day <= last or start not in availability(doctor_id, day, day):
        raise BookingError("That time is no longer available. Please choose another.")
    if _has_day(patient_id, doctor_id, start[:10], replacing):
        raise BookingError("There is already an appointment with this doctor that day.")
    return _insert(patient_id, doctor_id, start, "held", source, range(1, capacity(doctor_id, start) + 1),
                   stamp(now() + timedelta(minutes=minutes)))


def confirm_hold(appt_id, replacing=None):
    """Turns a hold into a booking; when rescheduling, the old one is cancelled in the same transaction."""
    old = None
    try:
        with tx():
            a = one("SELECT * FROM cms.appts WHERE id=%s AND status='held' AND hold_until>=%s FOR UPDATE", appt_id, stamp())
            if not a:
                raise BookingError("That hold has expired. Please choose the time again.")
            if replacing:
                old = one("UPDATE cms.appts SET status='cancelled' WHERE id=%s AND patient_id=%s AND status = ANY(%s) RETURNING *",
                          replacing, a["patient_id"], list(ACTIVE))
            a = one("UPDATE cms.appts SET status='booked', hold_until=NULL WHERE id=%s RETURNING *", appt_id)
    except psycopg.errors.UniqueViolation:
        raise BookingError("There is already an appointment with this doctor that day.")
    if old:
        offer_slot(old["doctor_id"], old["start"])
    return a


def staff_book(patient_id, doctor_id, start, source="staff", override=False):
    """Walk-ins and front-desk bookings. Override ignores schedule, capacity and the one-a-day rule."""
    expire_holds()
    cap = capacity(doctor_id, start)
    if override:
        return _insert(patient_id, doctor_id, start, "booked", source, range(1, cap + 100), override=True)
    day = date.fromisoformat(start[:10])
    if start not in availability(doctor_id, day, day, lead_minutes=-15):
        raise BookingError("Not a free slot. Use override to book anyway.")
    if _has_day(patient_id, doctor_id, start[:10]):
        raise BookingError("This patient already has an appointment with this doctor that day.")
    return _insert(patient_id, doctor_id, start, "booked", source, range(1, cap + 1))


def too_late(a):
    return datetime.fromisoformat(a["start"]) - now() < timedelta(hours=float(settings()["cutoff_hours"]))


def cancel(appt_id):
    a = one("UPDATE cms.appts SET status='cancelled' WHERE id=%s AND status = ANY(%s) RETURNING *", appt_id, list(ACTIVE) + ["held"])
    if a:
        offer_slot(a["doctor_id"], a["start"])
    return a


# ---------- waitlist ----------
def quiet(t=None):
    h = (t or now()).hour
    return h >= 21 or h < 8


def join_waitlist(patient_id, doctor_id, date_from, date_to, time_pref):
    q("DELETE FROM cms.waitlist WHERE patient_id=%s AND doctor_id=%s AND status='waiting'", patient_id, doctor_id)
    q("INSERT INTO cms.waitlist(patient_id,doctor_id,date_from,date_to,time_pref,created) VALUES(%s,%s,%s,%s,%s,%s)",
      patient_id, doctor_id, date_from, date_to, time_pref, stamp())


def _fits(pref, start):
    hour = int(start[11:13])
    return pref == "any" or (pref == "morning" and hour < 12) or (pref == "afternoon" and 12 <= hour < 17) \
        or (pref == "evening" and hour >= 17)


def offer_slot(doctor_id, start):
    """Offers a freed slot to the earliest matching patient and holds it for 15 minutes."""
    if quiet() or datetime.fromisoformat(start) - now() < timedelta(hours=1):
        return None
    day = date.fromisoformat(start[:10])
    if start not in availability(doctor_id, day, day, lead_minutes=60):
        return None
    for w in q("SELECT w.*, p.phone, d.name AS doctor FROM cms.waitlist w JOIN cms.patients p ON p.id=w.patient_id "
               "JOIN cms.doctors d ON d.id=w.doctor_id WHERE w.doctor_id=%s AND w.status='waiting' "
               "AND %s BETWEEN w.date_from AND w.date_to AND NOT EXISTS "
               "(SELECT 1 FROM cms.offers o WHERE o.waitlist_id=w.id AND o.start=%s) ORDER BY w.created, w.id",
               doctor_id, start[:10], start):
        if not _fits(w["time_pref"], start) or _has_day(w["patient_id"], doctor_id, start[:10]):
            continue
        try:
            a = _insert(w["patient_id"], doctor_id, start, "held", "waitlist", range(1, capacity(doctor_id, start) + 1),
                        stamp(now() + timedelta(minutes=15)))
        except BookingError:
            return None
        claimed = one("UPDATE cms.waitlist SET status='offered', appt_id=%s WHERE id=%s AND status='waiting' RETURNING id", a["id"], w["id"])
        if not claimed:
            q("UPDATE cms.appts SET status='expired' WHERE id=%s", a["id"])
            continue
        q("INSERT INTO cms.offers VALUES(%s,%s)", w["id"], start)
        wa.notify(w["phone"], f"A slot is free: {w['doctor']}, {nice(start)}. It is yours for 15 minutes.",
                  "waitlist_offer", [w["doctor"], nice(start)],
                  [(f"wlyes:{a['id']}", "Book it"), (f"wlno:{a['id']}", "No thanks")])
        return a
    return None


def fill_waitlist():
    """Offers any free slot that a waiting patient could take (covers expiries and quiet hours)."""
    if quiet():
        return
    first, last = window()
    for w in q("SELECT DISTINCT doctor_id, date_from, date_to FROM cms.waitlist WHERE status='waiting' AND date_to>=%s", first.isoformat()):
        lo, hi = max(first, date.fromisoformat(w["date_from"])), min(last, date.fromisoformat(w["date_to"]))
        for start in list(availability(w["doctor_id"], lo, hi, lead_minutes=60))[:50]:
            offer_slot(w["doctor_id"], start)


def accept_offer(appt_id, phone):
    a = one("SELECT a.* FROM cms.appts a JOIN cms.patients p ON p.id=a.patient_id WHERE a.id=%s AND p.phone=%s AND a.source='waitlist'", appt_id, phone)
    if not a:
        raise BookingError("That offer was not found.")
    a = confirm_hold(a["id"])
    q("UPDATE cms.waitlist SET status='filled' WHERE appt_id=%s", a["id"])
    return a


def move(appt_id, start, override=False):
    """Front-desk move: the old slot is only given up if the new one is secured."""
    with tx():
        old = one("UPDATE cms.appts SET status='cancelled' WHERE id=%s AND status = ANY(%s) RETURNING *", appt_id, list(ACTIVE))
        if not old:
            raise BookingError("Only an upcoming appointment can be moved.")
        new = staff_book(old["patient_id"], old["doctor_id"], start, old["source"], override)
        if old["status"] == "checked_in":
            new = one("UPDATE cms.appts SET status='checked_in' WHERE id=%s RETURNING *", new["id"])
    offer_slot(old["doctor_id"], old["start"])
    return new


def tell(appt_id, what):
    """Messages the patient about a change made by the clinic."""
    a = one("SELECT a.id, a.start, p.phone, p.name, d.name AS doctor, c.optout_promo FROM cms.appts a "
            "JOIN cms.patients p ON p.id=a.patient_id JOIN cms.doctors d ON d.id=a.doctor_id "
            "LEFT JOIN cms.contacts c ON c.phone=p.phone WHERE a.id=%s", appt_id)
    if not a or not a["phone"].isdigit():
        return
    when = nice(a["start"])
    params = [a["name"], when, a["doctor"]]
    if what == "booked":
        wa.notify(a["phone"], f"Booked: {a['name']}, {when} with {a['doctor']}. Ref {ref(a['id'])}.", "appointment_confirmed", params,
                  [(f"resch:{a['id']}", "Reschedule"), (f"cancel:{a['id']}", "Cancel")])
    elif what == "cancelled":
        wa.notify(a["phone"], f"Sorry {a['name']}, your appointment on {when} with {a['doctor']} was cancelled by the clinic.",
                  "appointment_cancelled", params, [(f"again:{a['id']}", "Pick a new slot")])
    elif what == "missed" and not a["optout_promo"]:
        wa.notify(a["phone"], f"{a['name']}, you missed your appointment on {when} with {a['doctor']}.",
                  "missed_appointment", params, [(f"again:{a['id']}", "Book again")])
