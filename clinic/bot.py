"""The WhatsApp conversation."""
import json
import re
from datetime import date, datetime, timedelta
from .db import q, one, now, stamp, settings
from . import booking as bk
from .wa import say, choose

EMERGENCY = re.compile(r"chest pain|can.?t breathe|cannot breathe|not breathing|unconscious|heavy bleeding|"
                       r"severe bleeding|heart attack|stroke|seizure|poison|emergency", re.I)
GREETING = re.compile(r"^(hi+|hello|hey|namaste|namaskar|menu|start)\b", re.I)


def menu(phone, text=None):
    text = text or f"Welcome to {settings()['clinic_name']}. How can we help?"
    choose(phone, text, [("book", "Book appointment"), ("mine", "My appointments"),
                         ("info", "Clinic information"), ("staff", "Talk to staff")])


def handover(phone, note):
    q("UPDATE cms.contacts SET paused=true, state='{}', failures=0 WHERE phone=%s", phone)
    say(phone, note)


def patients(phone):
    return q("SELECT * FROM cms.patients WHERE phone=%s ORDER BY id", phone)


def info(phone):
    s = settings()
    fees = "\n".join(f"{d['name']} ({d['speciality']}): Rs {d['fee']:g}" if d["speciality"] else f"{d['name']}: Rs {d['fee']:g}"
                     for d in q("SELECT * FROM cms.doctors WHERE active ORDER BY id"))
    menu(phone, f"{s['clinic_name']}\nTimings: {s['timings']}\nAddress: {s['address']}\nServices: {s['services']}\nFees:\n{fees}"[:1000])


def doctors(phone):
    rows = q("SELECT * FROM cms.doctors WHERE active ORDER BY id LIMIT 10")
    if not rows:
        return menu(phone, "Online booking is not set up yet. Please choose Talk to staff.")
    choose(phone, "Choose a doctor", [(f"doc:{d['id']}", d["name"]) for d in rows])


def dates(phone, st, page=0):
    first, last = bk.window()
    days = sorted({s[:10] for s in bk.availability(st["doctor"], first, last)})
    opts = [(f"day:{d}", date.fromisoformat(d).strftime("%a %d %b")) for d in days[page:page + 8]]
    if len(days) > page + 8:
        opts.append((f"dates:{page + 8}", "Later dates"))
    if not st.get("replacing"):
        opts.append(("waitlist", "Join waitlist"))
    if not opts:
        return menu(phone, "No free times right now.")
    choose(phone, "Choose a date" if days else "No free times. Join the waitlist?", opts)


def times(phone, st, day, page=0):
    d = date.fromisoformat(day)
    slots = list(bk.availability(st["doctor"], d, d))
    opts = [(f"slot:{s}", datetime.fromisoformat(s).strftime("%I:%M %p")) for s in slots[page:page + 9]]
    if len(slots) > page + 9:
        opts.append((f"times:{day}|{page + 9}", "Later times"))
    if not opts:
        return dates(phone, st)
    choose(phone, "Choose a time", opts)


def booked_message(phone, a, lead="Booked"):
    s = settings()
    d = one("SELECT name FROM cms.doctors WHERE id=%s", a["doctor_id"])["name"]
    choose(phone, f"{lead}: {d}, {bk.nice(a['start'])}.\nRef {bk.ref(a['id'])}\n{s['clinic_name']}, {s['address']}",
           [(f"resch:{a['id']}", "Reschedule"), (f"cancel:{a['id']}", "Cancel")])


def own_appt(phone, val):
    if not val.isdigit():
        return None
    return one("SELECT a.*, d.name AS doctor FROM cms.appts a JOIN cms.patients p ON p.id=a.patient_id "
               "JOIN cms.doctors d ON d.id=a.doctor_id WHERE a.id=%s AND p.phone=%s AND a.status = ANY(%s)",
               int(val), phone, list(bk.ACTIVE))


def step(phone, st, text, pick):
    """One turn. Returns the new state, or None if the input was not understood."""
    kind, _, val = pick.partition(":")
    mine = patients(phone)

    # registration: name, age, consent
    if st.get("ask") == "name" and text and not pick:
        name = " ".join(text.split())[:60]
        if len(name) < 2 or not any(c.isalpha() for c in name):
            return None
        say(phone, f"Thanks. How old is {name}? Reply with a number.")
        return {**st, "ask": "age", "name": name}
    if st.get("ask") == "age" and text and not pick:
        if not text.strip().isdigit() or not 0 <= int(text) <= 120:
            return None
        choose(phone, "We will store these details and send appointment messages to this number. Do you agree? "
                      "You can send STOP at any time.", [("agree", "I agree"), ("menu", "No")])
        return {**st, "ask": "consent", "age": int(text)}
    if kind == "agree" and st.get("ask") == "consent":
        p = one("INSERT INTO cms.patients(phone,name,age,created) VALUES(%s,%s,%s,%s) RETURNING id", phone, st["name"], st["age"], stamp())
        q("INSERT INTO cms.consents(patient_id,type,status,source,ts) VALUES(%s,'messaging','granted','whatsapp',%s)", p["id"], stamp())
        doctors(phone)
        return {"patient": p["id"]}

    if kind == "menu":
        menu(phone)
        return {}
    if kind == "book":
        if not mine:
            say(phone, "Please type the patient's full name.")
            return {"ask": "name"}
        if len(mine) == 1:
            choose(phone, "Who is this appointment for?", [(f"pat:{mine[0]['id']}", mine[0]["name"][:20]), ("newpat", "Someone else")])
        else:
            choose(phone, "Who is this appointment for?", [(f"pat:{p['id']}", p["name"]) for p in mine[:9]] + [("newpat", "Someone else")])
        return {}
    if kind == "newpat":
        say(phone, "Please type the patient's full name.")
        return {"ask": "name"}
    if kind == "pat" and val.isdigit() and int(val) in [p["id"] for p in mine]:
        doctors(phone)
        return {"patient": int(val)}
    if kind == "doc" and val.isdigit() and st.get("patient"):
        if not one("SELECT 1 FROM cms.doctors WHERE id=%s AND active", int(val)):
            return None
        st = {"patient": st["patient"], "doctor": int(val)}
        dates(phone, st)
        return st

    if st.get("doctor"):
        if kind == "dates" and val.isdigit():
            dates(phone, st, int(val))
            return st
        if kind == "day":
            times(phone, st, val)
            return st
        if kind == "times":
            day, _, page = val.partition("|")
            times(phone, st, day, int(page or 0))
            return st
        if kind == "slot":
            try:
                a = bk.hold(st["patient"], st["doctor"], val, st.get("replacing"))
            except bk.BookingError as ex:
                say(phone, str(ex))
                dates(phone, st)
                return st
            choose(phone, f"Held for 5 minutes: {bk.nice(val)}. Confirm?", [(f"ok:{a['id']}", "Confirm"), ("menu", "Cancel")])
            return {**st, "held": a["id"]}
        if kind == "ok" and val == str(st.get("held")):
            try:
                a = bk.confirm_hold(st["held"], st.get("replacing"))
            except bk.BookingError as ex:
                say(phone, str(ex))
                dates(phone, st)
                return st
            booked_message(phone, a, "Rescheduled" if st.get("replacing") else "Booked")
            return {}
        if kind == "waitlist":
            choose(phone, "Which days work for you?", [("wld:3", "Next 3 days"), ("wld:7", "Next 7 days"), ("wld:14", "Next 14 days")])
            return st
        if kind == "wld" and val in ("3", "7", "14"):
            choose(phone, "What time of day?", [("wlt:morning", "Morning"), ("wlt:afternoon", "Afternoon"),
                                                ("wlt:evening", "Evening"), ("wlt:any", "Any time")])
            return {**st, "days": int(val)}
        if kind == "wlt" and val in ("morning", "afternoon", "evening", "any") and st.get("days"):
            today = now().date()
            bk.join_waitlist(st["patient"], st["doctor"], today.isoformat(), (today + timedelta(days=st["days"])).isoformat(), val)
            menu(phone, "You are on the waitlist. We will message you when a slot opens.")
            return {}

    # actions that work from any point, including reminder buttons
    if kind == "mine":
        rows = q("SELECT a.*, p.name AS patient FROM cms.appts a JOIN cms.patients p ON p.id=a.patient_id "
                 "WHERE p.phone=%s AND a.status = ANY(%s) AND a.start>%s ORDER BY a.start LIMIT 10", phone, list(bk.ACTIVE), stamp()[:16])
        if not rows:
            menu(phone, "You have no upcoming appointments.")
        else:
            choose(phone, "Choose an appointment", [(f"view:{r['id']}", bk.nice(r["start"])[:24]) for r in rows])
        return {}
    if kind in ("view", "resch", "cancel", "confirm"):
        a = own_appt(phone, val)
        if not a:
            menu(phone, "That appointment was not found.")
        elif kind == "view":
            choose(phone, f"{a['doctor']}, {bk.nice(a['start'])}. Ref {bk.ref(a['id'])}",
                   [(f"confirm:{a['id']}", "Confirm"), (f"resch:{a['id']}", "Reschedule"), (f"cancel:{a['id']}", "Cancel")])
        elif kind == "confirm":
            q("UPDATE cms.appts SET status='confirmed' WHERE id=%s AND status='booked'", a["id"])
            say(phone, "Thank you, your appointment is confirmed.")
        elif bk.too_late(a):
            handover(phone, "It is too close to the appointment to change it here. Our staff will help you.")
        elif kind == "cancel":
            bk.cancel(a["id"])
            menu(phone, "Your appointment is cancelled.")
        else:
            st = {"patient": a["patient_id"], "doctor": a["doctor_id"], "replacing": a["id"]}
            dates(phone, st)
            return st
        return {}
    if kind == "again" and val.isdigit():
        a = one("SELECT a.* FROM cms.appts a JOIN cms.patients p ON p.id=a.patient_id WHERE a.id=%s AND p.phone=%s", int(val), phone)
        if not a:
            return None
        st = {"patient": a["patient_id"], "doctor": a["doctor_id"]}
        dates(phone, st)
        return st
    if kind in ("wlyes", "wlno") and val.isdigit():
        if kind == "wlyes":
            try:
                booked_message(phone, bk.accept_offer(int(val), phone))
            except bk.BookingError as ex:
                menu(phone, str(ex))
        else:
            a = one("SELECT a.* FROM cms.appts a JOIN cms.patients p ON p.id=a.patient_id WHERE a.id=%s AND p.phone=%s AND a.status='held'", int(val), phone)
            if a:
                q("UPDATE cms.waitlist SET status='waiting', appt_id=NULL WHERE appt_id=%s", a["id"])
                bk.cancel(a["id"])
            say(phone, "No problem. You stay on the waitlist.")
        return {}
    if kind == "info":
        info(phone)
        return {}
    if kind == "staff":
        handover(phone, "Our staff will reply or call you soon.")
        return {}
    if not pick and GREETING.match(text.strip()):
        menu(phone)
        return {}
    return None


def handle(phone, text, pick):
    q("INSERT INTO cms.contacts(phone) VALUES(%s) ON CONFLICT DO NOTHING", phone)
    c = one("SELECT * FROM cms.contacts WHERE phone=%s", phone)
    q("UPDATE cms.contacts SET last_inbound=%s WHERE phone=%s", stamp(), phone)
    low = text.lower().strip()
    if EMERGENCY.search(low):
        q("UPDATE cms.contacts SET paused=true, urgent=true, state='{}' WHERE phone=%s", phone)
        return say(phone, "If this is an emergency, call 112 or go to the nearest hospital now. Our staff have been alerted.")
    if low in ("stop", "stop reminders", "start reminders"):
        if low == "stop":
            q("UPDATE cms.contacts SET optout_promo=true WHERE phone=%s", phone)
            reply = "You will not receive promotional messages. Send STOP REMINDERS to also end appointment reminders."
        else:
            off = low == "stop reminders"
            q("UPDATE cms.contacts SET optout_reminders=%s WHERE phone=%s", off, phone)
            reply = "Reminders are off. Send START REMINDERS to turn them on." if off else "Reminders are on."
        return None if c["paused"] else say(phone, reply)
    if c["paused"]:
        return None
    fresh = c["updated"] and datetime.fromisoformat(c["updated"]) > now() - timedelta(minutes=30)
    st = json.loads(c["state"]) if fresh else {}
    new = step(phone, st, text, pick)
    failures = 0
    if new is None:
        new, failures = st, (c["failures"] if fresh else 0) + 1
        if failures >= 2:
            return handover(phone, "I could not understand that. Our staff will help you shortly.")
        if st.get("ask") == "name":
            say(phone, "Please type the patient's full name.")
        elif st.get("ask") == "age":
            say(phone, "Please reply with the age as a number.")
        else:
            menu(phone, "Sorry, I can only help with clinic tasks. Please choose an option.")
    q("UPDATE cms.contacts SET state=%s, failures=%s, updated=%s WHERE phone=%s AND NOT paused", json.dumps(new), failures, stamp(), phone)
