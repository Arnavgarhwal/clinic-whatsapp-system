"""The WhatsApp conversation."""
import json
import os
import re
from datetime import date, datetime, timedelta
from .db import q, one, now, stamp, settings
from . import booking as bk, privacy
from .texts import LANGS, t, lang_of, nice, day_name
from .wa import say, choose

EMERGENCY = re.compile(
    r"chest pain|can.?t breathe|cannot breathe|not breathing|unconscious|heavy bleeding|severe bleeding|heart attack|"
    r"stroke|seizure|poison|emergency|seene? (mein|me) dard|chh?ati (mein|me) dard|saans? nahi|behosh|"
    r"(सीने|छाती) में (तेज़ |तेज )?दर्द|छातीत (खूप )?(दुख|वेदना)|सांस (नहीं|लेने में)|साँस (नहीं|लेने में)|श्वास (घेता|घेण्यास|लागत)|"
    r"बेहोश|बेशुद्ध|(बहुत|ज़्यादा|ज्यादा) (खून|रक्त)|खूप रक्त|रक्तस्त्राव|रक्तस्राव|दिल का दौरा|हृदयविकार|हार्ट अटैक|हार्ट अटॅक|"
    r"ज़हर|जहर|विषबाधा|इमरजेंसी|इमर्जन्सी|आपातकाल", re.I)
GREETING = re.compile(r"^(hi+\b|hello\b|hey\b|namaste\b|namaskar\b|menu\b|start\b|नमस्ते|नमस्कार|हाय|हेलो|हॅलो|मेनू)", re.I)
LANGUAGE_WORDS = ("language", "भाषा")
PRIVACY = ("access", "correction", "erasure", "withdraw", "grievance")


def menu(phone, text=None):
    lang = lang_of(phone)
    text = text or t(lang, "welcome", clinic=settings()["clinic_name"])
    choose(phone, text, [(i, t(lang, "m." + k)) for i, k in
                         (("book", "book"), ("mine", "mine"), ("info", "info"), ("staff", "staff"), ("language", "lang"), ("privacy", "privacy"))])


def ask_language(phone):
    choose(phone, t("en", "lang.ask"), [(f"lang:{k}", v) for k, v in LANGS.items()])


def handover(phone, key):
    q("UPDATE cms.contacts SET paused=true, state='{}', failures=0 WHERE phone=%s", phone)
    say(phone, t(lang_of(phone), key))


def patients(phone):
    return q("SELECT * FROM cms.patients WHERE phone=%s ORDER BY id", phone)


def info(phone):
    s, lang = settings(), lang_of(phone)
    fees = "\n".join(f"{d['name']} ({d['speciality']}): Rs {d['fee']:g}" if d["speciality"] else f"{d['name']}: Rs {d['fee']:g}"
                     for d in q("SELECT * FROM cms.doctors WHERE active ORDER BY id"))
    menu(phone, t(lang, "info", clinic=s["clinic_name"], timings=s["timings"], address=s["address"],
                  services=s["services"], fees=fees)[:1000])


def doctors(phone):
    rows = q("SELECT * FROM cms.doctors WHERE active ORDER BY id LIMIT 10")
    if not rows:
        return menu(phone, t(lang_of(phone), "not_set_up"))
    choose(phone, t(lang_of(phone), "pick.doctor"), [(f"doc:{d['id']}", d["name"]) for d in rows])


def dates(phone, st, page=0):
    lang = lang_of(phone)
    first, last = bk.window()
    days = sorted({s[:10] for s in bk.availability(st["doctor"], first, last)})
    opts = [(f"day:{d}", day_name(date.fromisoformat(d), lang)) for d in days[page:page + 8]]
    if len(days) > page + 8:
        opts.append((f"dates:{page + 8}", t(lang, "later.dates")))
    if not st.get("replacing"):
        opts.append(("waitlist", t(lang, "join.waitlist")))
    if not opts:
        return menu(phone, t(lang, "no_times"))
    choose(phone, t(lang, "pick.date" if days else "pick.date_none"), opts)


def times(phone, st, day, page=0):
    lang = lang_of(phone)
    d = date.fromisoformat(day)
    slots = list(bk.availability(st["doctor"], d, d))
    opts = [(f"slot:{s}", datetime.fromisoformat(s).strftime("%I:%M %p")) for s in slots[page:page + 9]]
    if len(slots) > page + 9:
        opts.append((f"times:{day}|{page + 9}", t(lang, "later.times")))
    if not opts:
        return dates(phone, st)
    choose(phone, t(lang, "pick.time"), opts)


def booked_message(phone, a, key="booked"):
    s, lang = settings(), lang_of(phone)
    d = one("SELECT name FROM cms.doctors WHERE id=%s", a["doctor_id"])["name"]
    choose(phone, t(lang, key, doctor=d, when=nice(a["start"], lang), ref=bk.ref(a["id"]), clinic=s["clinic_name"], address=s["address"]),
           [(f"resch:{a['id']}", t(lang, "resch")), (f"cancel:{a['id']}", t(lang, "cancel"))])


def own_appt(phone, val):
    if not val.isdigit():
        return None
    return one("SELECT a.*, d.name AS doctor FROM cms.appts a JOIN cms.patients p ON p.id=a.patient_id "
               "JOIN cms.doctors d ON d.id=a.doctor_id WHERE a.id=%s AND p.phone=%s AND a.status = ANY(%s)",
               int(val), phone, list(bk.ACTIVE))


def privacy_url():
    host = os.environ.get("APP_URL") or "https://" + os.environ.get("VERCEL_PROJECT_PRODUCTION_URL", "")
    return host.rstrip("/") + "/privacy"


def privacy_step(phone, lang, val):
    if val not in PRIVACY:
        choose(phone, t(lang, "p.ask", url=privacy_url()), [(f"privacy:{k}", t(lang, "p." + k)) for k in PRIVACY])
        return
    contact = settings()["privacy_contact"]
    ref, due = privacy.open_request(phone, val)
    if val == "withdraw":
        privacy.withdraw(phone)
        say(phone, t(lang, "p.withdrawn", ref=ref))
    else:
        say(phone, t(lang, "p.logged", ref=ref, due=day_name(date.fromisoformat(due), lang), contact=contact))


def ask_consent(phone, age):
    lang, s = lang_of(phone), settings()
    notice = t(lang, "consent", clinic=s["clinic_name"], contact=s["privacy_contact"], url=privacy_url())
    if age is not None and age < 18:
        notice += "\n\n" + t(lang, "consent.child")
    choose(phone, notice[:1024], [("agree", t(lang, "agree")), ("menu", t(lang, "no"))])


def grant(phone, patient_id, age):
    source = f"whatsapp:{lang_of(phone)}" + (":guardian" if age is not None and age < 18 else "")
    q("INSERT INTO cms.consents(patient_id,type,status,source,ts) VALUES(%s,'messaging','granted',%s,%s)", patient_id, source, stamp())
    q("UPDATE cms.contacts SET optout_reminders=false, optout_promo=false WHERE phone=%s", phone)


def step(phone, st, text, pick):
    """One turn. Returns the new state, or None if the input was not understood."""
    kind, _, val = pick.partition(":")
    mine = patients(phone)
    lang = lang_of(phone)

    # registration: name, age, consent
    if st.get("ask") == "name" and text and not pick:
        name = " ".join(text.split())[:60]
        if len(name) < 2 or not any(c.isalpha() for c in name):
            return None
        say(phone, t(lang, "ask.age", name=name))
        return {**st, "ask": "age", "name": name}
    if st.get("ask") == "age" and text and not pick:
        if not text.strip().isdecimal() or not 0 <= int(text) <= 120:
            return None
        ask_consent(phone, int(text))
        return {**st, "ask": "consent", "age": int(text)}
    if kind == "agree" and st.get("ask") == "consent":
        p = one("INSERT INTO cms.patients(phone,name,age,created) VALUES(%s,%s,%s,%s) RETURNING id", phone, st["name"], st["age"], stamp())
        grant(phone, p["id"], st["age"])
        doctors(phone)
        return {"patient": p["id"]}
    if kind == "agree" and st.get("ask") == "reconsent":
        p = next((p for p in mine if p["id"] == st["patient"]), None)
        if not p:
            return None
        grant(phone, p["id"], p["age"])
        doctors(phone)
        return {"patient": p["id"]}

    if kind == "menu":
        menu(phone)
        return {}
    if kind == "language":
        ask_language(phone)
        return {}
    if kind == "privacy":
        privacy_step(phone, lang, val)
        return {}
    if kind == "book":
        if not mine:
            say(phone, t(lang, "ask.name"))
            return {"ask": "name"}
        choose(phone, t(lang, "who"), [(f"pat:{p['id']}", p["name"][:24]) for p in mine[:9]] + [("newpat", t(lang, "someone"))])
        return {}
    if kind == "newpat":
        say(phone, t(lang, "ask.name"))
        return {"ask": "name"}
    if kind == "pat" and val.isdigit() and int(val) in [p["id"] for p in mine]:
        if not privacy.consented(phone, int(val)):
            ask_consent(phone, next(p["age"] for p in mine if p["id"] == int(val)))
            return {"ask": "reconsent", "patient": int(val)}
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
                say(phone, t(lang, ex.key))
                dates(phone, st)
                return st
            choose(phone, t(lang, "held", when=nice(val, lang)), [(f"ok:{a['id']}", t(lang, "confirm")), ("menu", t(lang, "cancel"))])
            return {**st, "held": a["id"]}
        if kind == "ok" and val == str(st.get("held")):
            try:
                a = bk.confirm_hold(st["held"], st.get("replacing"))
            except bk.BookingError as ex:
                say(phone, t(lang, ex.key))
                dates(phone, st)
                return st
            booked_message(phone, a, "rescheduled" if st.get("replacing") else "booked")
            return {}
        if kind == "waitlist":
            choose(phone, t(lang, "wl.days"), [(f"wld:{n}", t(lang, f"wl.{n}")) for n in (3, 7, 14)])
            return st
        if kind == "wld" and val in ("3", "7", "14"):
            choose(phone, t(lang, "wl.time"), [(f"wlt:{k}", t(lang, k)) for k in ("morning", "afternoon", "evening", "any")])
            return {**st, "days": int(val)}
        if kind == "wlt" and val in ("morning", "afternoon", "evening", "any") and st.get("days"):
            today = now().date()
            bk.join_waitlist(st["patient"], st["doctor"], today.isoformat(), (today + timedelta(days=st["days"])).isoformat(), val)
            menu(phone, t(lang, "wl.joined"))
            return {}

    # actions that work from any point, including reminder buttons
    if kind == "mine":
        rows = q("SELECT a.*, p.name AS patient FROM cms.appts a JOIN cms.patients p ON p.id=a.patient_id "
                 "WHERE p.phone=%s AND a.status = ANY(%s) AND a.start>%s ORDER BY a.start LIMIT 10", phone, list(bk.ACTIVE), stamp()[:16])
        if not rows:
            menu(phone, t(lang, "none_upcoming"))
        else:
            choose(phone, t(lang, "pick.appt"), [(f"view:{r['id']}", nice(r["start"], lang)[:24]) for r in rows])
        return {}
    if kind in ("view", "resch", "cancel", "confirm"):
        a = own_appt(phone, val)
        if not a:
            menu(phone, t(lang, "not_found"))
        elif kind == "view":
            choose(phone, t(lang, "view", doctor=a["doctor"], when=nice(a["start"], lang), ref=bk.ref(a["id"])),
                   [(f"confirm:{a['id']}", t(lang, "confirm")), (f"resch:{a['id']}", t(lang, "resch")), (f"cancel:{a['id']}", t(lang, "cancel"))])
        elif kind == "confirm":
            q("UPDATE cms.appts SET status='confirmed' WHERE id=%s AND status='booked'", a["id"])
            say(phone, t(lang, "confirmed"))
        elif bk.too_late(a):
            handover(phone, "too_late")
        elif kind == "cancel":
            bk.cancel(a["id"])
            menu(phone, t(lang, "cancelled"))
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
                menu(phone, t(lang, ex.key))
        else:
            a = one("SELECT a.* FROM cms.appts a JOIN cms.patients p ON p.id=a.patient_id WHERE a.id=%s AND p.phone=%s AND a.status='held'", int(val), phone)
            if a:
                q("UPDATE cms.waitlist SET status='waiting', appt_id=NULL WHERE appt_id=%s", a["id"])
                bk.cancel(a["id"])
            say(phone, t(lang, "wl.stay"))
        return {}
    if kind == "info":
        info(phone)
        return {}
    if kind == "staff":
        handover(phone, "handover")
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
    if pick.startswith("lang:") and pick[5:] in LANGS:
        q("UPDATE cms.contacts SET language=%s WHERE phone=%s", pick[5:], phone)
        return None if c["paused"] else menu(phone)
    if EMERGENCY.search(low):
        q("UPDATE cms.contacts SET paused=true, urgent=true, state='{}' WHERE phone=%s", phone)
        # Never guess the language in an emergency: an unknown one gets all three.
        return say(phone, "\n\n".join(t(k, "emergency") for k in ([c["language"]] if c["language"] else LANGS)))
    lang = c["language"] or "en"
    if low in ("stop", "stop reminders", "start reminders"):
        if low == "stop":
            q("UPDATE cms.contacts SET optout_promo=true WHERE phone=%s", phone)
            key = "stop"
        else:
            off = low == "stop reminders"
            q("UPDATE cms.contacts SET optout_reminders=%s WHERE phone=%s", off, phone)
            key = "rem.off" if off else "rem.on"
        return None if c["paused"] else say(phone, t(lang, key))
    if c["paused"]:
        return None
    fresh = c["updated"] and datetime.fromisoformat(c["updated"]) > now() - timedelta(minutes=30)
    st = json.loads(c["state"]) if fresh else {}
    if not pick and not st.get("ask") and (low in LANGUAGE_WORDS or (not c["language"] and GREETING.match(low))):
        ask_language(phone)
        new = {}
    else:
        new = step(phone, st, text, pick)
    failures = 0
    if new is None:
        new, failures = st, (c["failures"] if fresh else 0) + 1
        if failures >= 2:
            return handover(phone, "not_understood")
        if st.get("ask") == "name":
            say(phone, t(lang, "ask.name"))
        elif st.get("ask") == "age":
            say(phone, t(lang, "ask.age_again"))
        else:
            menu(phone, t(lang, "fallback"))
    q("UPDATE cms.contacts SET state=%s, failures=%s, updated=%s WHERE phone=%s AND NOT paused", json.dumps(new), failures, stamp(), phone)
