import os, re, json, hmac, hashlib, secrets, smtplib, html, logging
from datetime import datetime, timedelta
from email.message import EmailMessage
from zoneinfo import ZoneInfo
import httpx
import psycopg
from psycopg.rows import dict_row
from dotenv import load_dotenv
from fastapi import FastAPI, Request, Response, Depends, HTTPException
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import HTMLResponse, RedirectResponse
from fastapi.security import HTTPBasic, HTTPBasicCredentials

load_dotenv()
E = os.environ.get
CLINIC = E("CLINIC_NAME", "My Clinic")
INFO = E("CLINIC_INFO", "Mon-Sat, 10am-1pm and 5pm-8pm.")
DOCTORS = [d.strip()[:24] for d in E("DOCTORS", "Dr. Sharma").split(",")][:10]
TIMES = [f"{h:02}:{m:02}" for h in (10, 11, 12, 17, 18, 19) for m in (0, 30)]
log = logging.getLogger("clinic")

def now():
    return datetime.now(ZoneInfo("Asia/Kolkata")).replace(tzinfo=None, microsecond=0)

def q(sql, *args):
    # prepare_threshold=None: Supabase's transaction pooler does not support prepared statements.
    with psycopg.connect(E("DATABASE_URL"), row_factory=dict_row, prepare_threshold=None, connect_timeout=10) as c:
        cur = c.execute(sql.replace("?", "%s"), args)
        return cur.fetchall() if cur.description else []

# ---------- WhatsApp ----------
def send(to, payload):
    url = f"https://graph.facebook.com/{E('GRAPH_VERSION')}/{E('PHONE_NUMBER_ID')}/messages"
    try:
        r = httpx.post(url, headers={"Authorization": f"Bearer {E('WA_TOKEN')}"},
                       json={"messaging_product": "whatsapp", "to": to, **payload}, timeout=15)
        r.raise_for_status()
        return True
    except httpx.HTTPError as ex:
        log.error("send failed: %s %s", ex, getattr(getattr(ex, "response", None), "text", ""))
        return False

def say(to, text):
    return send(to, {"type": "text", "text": {"body": text}})

def choose(to, text, options):
    rows = [{"id": i, "title": t[:24]} for i, t in options[:10]]
    send(to, {"type": "interactive", "interactive": {"type": "list", "body": {"text": text},
         "action": {"button": "Choose", "sections": [{"rows": rows}]}}})

def menu(to, text=f"Welcome to {CLINIC}. How can we help?"):
    choose(to, text, [("book", "Book appointment"), ("mine", "My appointments"),
                      ("info", "Clinic information"), ("staff", "Talk to staff")])

# ---------- booking ----------
def free(doctor, day):
    taken = {r["start"] for r in q("SELECT start FROM clinic.appts WHERE doctor=? AND status!='cancelled'", doctor)}
    out = []
    for t in TIMES:
        s = f"{day}T{t}"
        if datetime.fromisoformat(s) > now() + timedelta(minutes=30) and s not in taken:
            out.append(s)
    return out

def open_days(doctor):
    days = (now().date() + timedelta(days=i) for i in range(14))
    return [d for d in days if d.weekday() != 6 and free(doctor, d.isoformat())][:7]

def nice(s):
    return datetime.fromisoformat(s).strftime("%a %d %b, %I:%M %p")

def book(phone, doctor, start):
    if start not in free(doctor, start[:10]):
        return "That time is no longer available. Please choose again."
    if q("SELECT 1 FROM clinic.appts WHERE phone=? AND doctor=? AND status='booked' AND left(start,10)=?", phone, doctor, start[:10]):
        return "You already have an appointment with this doctor that day."
    left = datetime.fromisoformat(start) - now()
    try:
        q("INSERT INTO clinic.appts(phone,doctor,start,r24,r2,created) VALUES(?,?,?,?,?,?)", phone, doctor, start,
          int(left <= timedelta(hours=24)), int(left <= timedelta(hours=2)), now().isoformat())
    except psycopg.errors.UniqueViolation:
        return "That time was just taken, or you already have a booking that day. Please choose again."
    return f"Booked: {doctor}, {nice(start)}. See you at {CLINIC}."

def handle(phone, text, pick):
    chat = q("SELECT * FROM clinic.chats WHERE phone=?", phone)
    low = text.lower().strip()
    if re.search(r"chest pain|can.?t breathe|not breathing|unconscious|heavy bleeding|emergency", low):
        q("INSERT INTO clinic.chats VALUES(?,'{}',1,?) ON CONFLICT(phone) DO UPDATE SET paused=1", phone, now().isoformat())
        return say(phone, "If this is an emergency, call 112 or go to the nearest hospital now. Our staff have been flagged.")
    if low == "stop":
        q("UPDATE clinic.patients SET optout=1 WHERE phone=?", phone)
        return say(phone, "You will not receive further reminders. Send START to turn them on.")
    if low == "start":
        q("UPDATE clinic.patients SET optout=0 WHERE phone=?", phone)
        return say(phone, "Reminders are on.")
    if chat and chat[0]["paused"]:
        return
    data = {}
    if chat and datetime.fromisoformat(chat[0]["updated"]) > now() - timedelta(minutes=30):
        data = json.loads(chat[0]["data"])
    def save(d):
        q("INSERT INTO clinic.chats VALUES(?,?,0,?) ON CONFLICT(phone) DO UPDATE SET data=excluded.data, updated=excluded.updated",
          phone, json.dumps(d), now().isoformat())
    known = q("SELECT name FROM clinic.patients WHERE phone=?", phone)
    kind, _, val = pick.partition(":")

    if data.get("step") == "name" and text and not pick:
        q("INSERT INTO clinic.patients(phone,name,created) VALUES(?,?,?) ON CONFLICT(phone) DO UPDATE SET name=excluded.name", phone, text.strip()[:60], now().isoformat())
        kind, known = "book", True
    if kind == "book":
        if not known:
            save({"step": "name"})
            return say(phone, "Please type the patient's full name. By sending it you agree to get appointment messages here. Send STOP to end reminders.")
        save({})
        return choose(phone, "Choose a doctor", [(f"doc:{i}", d) for i, d in enumerate(DOCTORS)])
    if kind == "doc" and val.isdigit() and int(val) < len(DOCTORS):
        doc = DOCTORS[int(val)]
        save({"doctor": doc})
        days = open_days(doc)
        if not days:
            return menu(phone, "No free times right now.")
        return choose(phone, "Choose a date", [(f"day:{d}", d.strftime("%a %d %b")) for d in days])
    if kind in ("day", "more") and data.get("doctor"):
        day, _, page = val.partition("|")
        slots, p = free(data["doctor"], day), int(page or 0)
        opts = [(f"slot:{s}", s[11:]) for s in slots[p:p + 9]]
        if len(slots) > p + 9:
            opts.append((f"more:{day}|{p + 9}", "Later times"))
        return choose(phone, "Choose a time", opts) if opts else menu(phone, "That day is full.")
    if kind == "slot" and data.get("doctor"):
        save({})
        return menu(phone, book(phone, data["doctor"], val))
    if kind == "mine":
        rows = q("SELECT * FROM clinic.appts WHERE phone=? AND status='booked' AND start>? ORDER BY start", phone, now().isoformat()[:16])
        if not rows:
            return menu(phone, "You have no upcoming appointments.")
        return choose(phone, "Tap an appointment to cancel it. To reschedule, cancel and book again.",
                      [(f"cancel:{r['id']}", nice(r["start"])) for r in rows])
    if kind == "cancel" and val.isdigit():
        row = q("SELECT * FROM clinic.appts WHERE id=? AND phone=? AND status='booked'", val, phone)
        if not row:
            return menu(phone, "That appointment was not found.")
        if datetime.fromisoformat(row[0]["start"]) - now() < timedelta(hours=2):
            return menu(phone, "It is too close to the appointment to cancel here. Please choose Talk to staff.")
        q("UPDATE clinic.appts SET status='cancelled' WHERE id=?", val)
        return menu(phone, "Your appointment is cancelled.")
    if kind == "info":
        return menu(phone, INFO)
    if kind == "staff":
        save({})
        q("UPDATE clinic.chats SET paused=1 WHERE phone=?", phone)
        return say(phone, "Our staff will reply or call you soon.")
    menu(phone)

# ---------- jobs ----------
def reminders():
    for flag, hours in (("r24", 24), ("r2", 2)):
        # Claim first, so two overlapping runs cannot both send the same reminder.
        rows = q(f"UPDATE clinic.appts a SET {flag}=1 FROM clinic.patients p WHERE p.phone=a.phone AND a.status='booked' AND a.{flag}=0 AND p.optout=0 AND a.start>? AND a.start<=? RETURNING a.id, a.phone, a.start, a.doctor, p.name",
                 now().isoformat()[:16], (now() + timedelta(hours=hours)).isoformat()[:16])
        for r in rows:
            params = [{"type": "text", "text": v} for v in (r["name"], nice(r["start"]), r["doctor"])]
            if not send(r["phone"], {"type": "template", "template": {"name": "appointment_reminder",
                    "language": {"code": "en"}, "components": [{"type": "body", "parameters": params}]}}):
                q(f"UPDATE clinic.appts SET {flag}=0 WHERE id=?", r["id"])

def report():
    day = now().date()
    counts = {r["status"]: r["n"] for r in q("SELECT status,count(*) AS n FROM clinic.appts WHERE left(start,10)=? GROUP BY status", day.isoformat())}
    tomorrow = q("SELECT count(*) AS n FROM clinic.appts WHERE status='booked' AND left(start,10)=?", (day + timedelta(days=1)).isoformat())[0]["n"]
    if not E("SMTP_USER"):
        return
    m = EmailMessage()
    m["Subject"], m["From"], m["To"] = f"{CLINIC}: report for {day}", E("SMTP_USER"), E("REPORT_TO")
    m.set_content("\n".join(f"{k}: {v}" for k, v in counts.items()) + f"\nBooked for tomorrow: {tomorrow}")
    with smtplib.SMTP_SSL(E("SMTP_HOST", "smtp.gmail.com"), 465) as s:
        s.login(E("SMTP_USER"), E("SMTP_PASS"))
        s.send_message(m)

app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)

def job_auth(request: Request):
    secret = E("CRON_SECRET", "")
    if not secret or not hmac.compare_digest(request.headers.get("authorization", "").encode(), f"Bearer {secret}".encode()):
        raise HTTPException(401)

@app.post("/jobs/reminders", dependencies=[Depends(job_auth)])
def run_reminders():
    reminders()
    return {"ok": True}

@app.post("/jobs/report", dependencies=[Depends(job_auth)])
def run_report():
    report()
    return {"ok": True}

@app.get("/")
def health():
    return {"ok": True}

# ---------- webhook ----------
@app.get("/webhook")
def verify(request: Request):
    p = request.query_params
    if E("VERIFY_TOKEN") and p.get("hub.verify_token") == E("VERIFY_TOKEN"):
        return Response(p.get("hub.challenge", ""))
    raise HTTPException(403)

@app.post("/webhook")
async def webhook(request: Request):
    raw = await request.body()
    sig = "sha256=" + hmac.new(E("APP_SECRET", "").encode(), raw, hashlib.sha256).hexdigest()
    if not E("APP_SECRET") or not hmac.compare_digest(sig.encode(), request.headers.get("x-hub-signature-256", "").encode()):
        raise HTTPException(403)
    for entry in json.loads(raw).get("entry", []):
        for ch in entry.get("changes", []):
            for m in ch.get("value", {}).get("messages", []):
                if not q("INSERT INTO clinic.seen VALUES(?) ON CONFLICT DO NOTHING RETURNING id", m["id"]):
                    continue
                i = m.get("interactive", {})
                reply = i.get("list_reply") or i.get("button_reply") or {}
                # Processed before replying: a serverless function may be frozen after the response.
                try:
                    await run_in_threadpool(handle, m["from"], m.get("text", {}).get("body", ""), reply.get("id", ""))
                except Exception:
                    q("DELETE FROM clinic.seen WHERE id=?", m["id"])  # let Meta retry
                    raise
    return {"ok": True}

# ---------- staff page ----------
def staff(c: HTTPBasicCredentials = Depends(HTTPBasic())):
    pw = E("STAFF_PASSWORD", "")
    if not pw or not secrets.compare_digest(c.password.encode(), pw.encode()):
        raise HTTPException(401, headers={"WWW-Authenticate": "Basic"})

def button(path, label):
    return f'<form method="post" action="{path}"><button>{label}</button></form>'

@app.get("/staff", response_class=HTMLResponse, dependencies=[Depends(staff)])
def page():
    esc = html.escape
    rows = "".join(
        f"<tr><td>{nice(r['start'])}</td><td>{esc(r['name'] or '')}<br><small>+{esc(r['phone'])}</small></td><td>{esc(r['doctor'])}</td><td>"
        + "".join(button(f"/staff/appt/{r['id']}/{s}", l) for s, l in (("completed", "Done"), ("noshow", "No-show"), ("cancelled", "Cancel")))
        + "</td></tr>"
        for r in q("SELECT a.*, p.name FROM clinic.appts a LEFT JOIN clinic.patients p USING(phone) WHERE a.status='booked' ORDER BY start"))
    waiting = "".join(f"<li>+{esc(r['phone'])} {button('/staff/resume/' + esc(r['phone']), 'Resume bot')}</li>"
                      for r in q("SELECT phone FROM clinic.chats WHERE paused=1"))
    return f"""<!doctype html><meta charset="utf-8"><meta name="viewport" content="width=device-width"><title>{esc(CLINIC)}</title>
<style>:root{{color-scheme:light dark}}body{{font:16px/1.5 system-ui;max-width:52rem;margin:auto;padding:1rem}}
h1{{border-bottom:4px solid #12806a}}table{{width:100%;border-collapse:collapse}}td{{padding:.5rem;border-bottom:1px solid #8884}}
form{{display:inline}}button{{margin:2px;padding:.3rem .7rem}}div{{overflow-x:auto}}</style>
<h1>{esc(CLINIC)}</h1><h2>Waiting for staff</h2><ul>{waiting or '<li>No one is waiting.</li>'}</ul>
<h2>Booked appointments</h2><div><table>{rows or '<tr><td>No bookings yet.</td></tr>'}</table></div>"""

def same_site(request: Request):
    origin = request.headers.get("origin")
    if origin and origin.split("//")[-1] != request.headers.get("host"):
        raise HTTPException(403)

@app.post("/staff/appt/{aid}/{status}", dependencies=[Depends(staff), Depends(same_site)])
def set_status(aid: int, status: str):
    if status not in ("completed", "noshow", "cancelled"):
        raise HTTPException(400)
    row = q("SELECT * FROM clinic.appts WHERE id=?", aid)
    q("UPDATE clinic.appts SET status=? WHERE id=?", status, aid)
    if status == "cancelled" and row:
        # Delivered only if the patient messaged in the last 24h; otherwise call them.
        say(row[0]["phone"], f"Your appointment on {nice(row[0]['start'])} was cancelled by the clinic.")
    return RedirectResponse("/staff", 303)

@app.post("/staff/resume/{phone}", dependencies=[Depends(staff), Depends(same_site)])
def resume(phone: str):
    q("UPDATE clinic.chats SET paused=0, data='{}' WHERE phone=?", phone)
    return RedirectResponse("/staff", 303)
