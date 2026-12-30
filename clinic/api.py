"""Staff dashboard API."""
import csv
import html
import io
import json
from datetime import date, timedelta
from typing import Literal
import psycopg
from fastapi import APIRouter, Depends, HTTPException, Request, Response
from fastapi.responses import HTMLResponse
from pydantic import BaseModel, Field
from .db import q, one, tx, now, stamp, settings, audit, DEFAULTS
from . import auth, backup, booking as bk, jobs, meta, privacy, texts, wa


def same_origin(request: Request):
    """CSRF guard on top of the SameSite cookie."""
    if request.method not in ("GET", "HEAD"):
        origin = request.headers.get("origin")
        if origin and origin.split("//")[-1] != request.headers.get("host"):
            raise HTTPException(403, "Cross-site request")


router = APIRouter(prefix="/api", dependencies=[Depends(same_origin)])
anyone = auth.roles("receptionist", "doctor")
desk = auth.roles("receptionist")
admin = auth.roles()
clinician = auth.roles("doctor")

Time = Field(pattern=r"^([01]\d|2[0-3]):[0-5]\d$")
Day = Field(pattern=r"^\d{4}-\d{2}-\d{2}$")
Start = Field(pattern=r"^\d{4}-\d{2}-\d{2}T([01]\d|2[0-3]):[0-5]\d$")


def valid_day(s):
    try:
        return date.fromisoformat(s)
    except ValueError:
        raise HTTPException(422, "Invalid date")


def scope(u, doctor_id=None):
    """A doctor only ever sees their own list."""
    if u["role"] == "doctor":
        if doctor_id and doctor_id != u["doctor_id"]:
            raise HTTPException(403, "Doctors can only see their own schedule")
        return u["doctor_id"] or -1
    return doctor_id


# ---------- session ----------
class Login(BaseModel):
    username: str = Field(max_length=60)
    password: str = Field(max_length=200)


def me_view(u):
    return {"username": u["username"], "role": u["role"], "doctor_id": u["doctor_id"]}


@router.post("/login")
def login(body: Login, response: Response, request: Request):
    u = auth.login(body.username.strip().lower(), body.password)
    response.set_cookie(auth.COOKIE, auth.token(u), max_age=auth.HOURS * 3600, httponly=True, samesite="strict",
                        secure=request.url.hostname not in ("localhost", "127.0.0.1", "testserver"))
    return me_view(u)


@router.post("/logout")
def logout(response: Response):
    response.delete_cookie(auth.COOKIE)
    return {"ok": True}


@router.get("/me")
def me(u=Depends(anyone)):
    return me_view(u)


@router.get("/config")
def config(u=Depends(anyone)):
    return {"settings": settings(), "today": now().date().isoformat(),
            "doctors": q("SELECT * FROM cms.doctors ORDER BY id"),
            "schedules": q("SELECT * FROM cms.schedules ORDER BY doctor_id, weekday, start_time"),
            "blocks": q("SELECT * FROM cms.blocks WHERE day>=%s ORDER BY day, start_time", now().date().isoformat())}


# ---------- appointments ----------
APPTS = ("SELECT a.id, a.start, a.status, a.source, a.doctor_id, a.patient_id, p.name AS patient, p.phone, p.age, d.name AS doctor "
         "FROM cms.appts a JOIN cms.patients p ON p.id=a.patient_id JOIN cms.doctors d ON d.id=a.doctor_id ")


@router.get("/appts")
def appts(day: str, days: int = 1, u=Depends(anyone)):
    first = valid_day(day)
    last = first + timedelta(days=max(1, min(days, 31)) - 1)
    doc = scope(u)
    return q(APPTS + "WHERE left(a.start,10) BETWEEN %s AND %s AND a.status NOT IN ('held','expired') "
             "AND (%s::bigint IS NULL OR a.doctor_id=%s) ORDER BY a.start, a.id", first.isoformat(), last.isoformat(), doc, doc)


@router.get("/slots")
def slots(doctor_id: int, day: str, u=Depends(anyone)):
    d = valid_day(day)
    bk.expire_holds()
    return list(bk.availability(scope(u, doctor_id), d, d, lead_minutes=-15))


class NewPatient(BaseModel):
    name: str = Field(min_length=2, max_length=60)
    phone: str = Field(pattern=r"^\d{10,15}$")
    age: int | None = Field(default=None, ge=0, le=120)
    consent: bool = False
    language: Literal["en", "hi", "mr"] | None = None


def create_patient(p, user):
    row = one("INSERT INTO cms.patients(phone,name,age,created) VALUES(%s,%s,%s,%s) RETURNING id", p.phone, p.name.strip(), p.age, stamp())
    q("INSERT INTO cms.contacts(phone) VALUES(%s) ON CONFLICT DO NOTHING", p.phone)
    if p.language:
        q("UPDATE cms.contacts SET language=%s WHERE phone=%s", p.language, p.phone)
    q("INSERT INTO cms.consents(patient_id,type,status,source,ts) VALUES(%s,'messaging',%s,%s,%s)",
      row["id"], "granted" if p.consent else "not given", "staff:" + user, stamp())
    if not p.consent:
        # No business-initiated messages without opt-in.
        q("UPDATE cms.contacts SET optout_reminders=true, optout_promo=true WHERE phone=%s "
          "AND NOT EXISTS (SELECT 1 FROM cms.consents x JOIN cms.patients y ON y.id=x.patient_id WHERE y.phone=%s AND x.status='granted')",
          p.phone, p.phone)
    else:
        q("UPDATE cms.contacts SET optout_reminders=false, optout_promo=false WHERE phone=%s AND last_inbound IS NULL", p.phone)
    return row["id"]


class Book(BaseModel):
    doctor_id: int
    start: str = Start
    patient_id: int | None = None
    patient: NewPatient | None = None
    walk_in: bool = False
    override: bool = False


@router.post("/appts")
def book(body: Book, u=Depends(desk)):
    if not one("SELECT 1 FROM cms.doctors WHERE id=%s", body.doctor_id):
        raise HTTPException(404, "No such doctor")
    with tx():
        if body.patient_id:
            if not one("SELECT 1 FROM cms.patients WHERE id=%s", body.patient_id):
                raise HTTPException(404, "No such patient")
            pid = body.patient_id
        elif body.patient:
            pid = create_patient(body.patient, u["username"])
        else:
            raise HTTPException(422, "Choose a patient")
        a = bk.staff_book(pid, body.doctor_id, body.start, "walkin" if body.walk_in else "staff", body.override)
        if body.walk_in:
            q("UPDATE cms.appts SET status='checked_in' WHERE id=%s", a["id"])
        if body.override:
            audit(u["username"], "override booking", a["id"])
        audit(u["username"], "walk-in" if body.walk_in else "book", a["id"])
    if not body.walk_in:
        bk.tell(a["id"], "booked")
    return {"id": a["id"]}


def own_appt(u, appt_id):
    a = one("SELECT * FROM cms.appts WHERE id=%s", appt_id)
    if not a:
        raise HTTPException(404, "No such appointment")
    scope(u, a["doctor_id"])
    return a


ALLOWED = {"checked_in": ("booked", "confirmed", "noshow"), "completed": ("checked_in",),
           "noshow": ("booked", "confirmed"), "cancelled": ("booked", "confirmed", "checked_in")}


class Status(BaseModel):
    status: Literal["checked_in", "completed", "noshow", "cancelled"]


@router.post("/appts/{appt_id}/status")
def set_status(appt_id: int, body: Status, u=Depends(anyone)):
    a = own_appt(u, appt_id)
    if u["role"] == "doctor" and body.status != "completed":
        raise HTTPException(403, "Doctors can only mark visits completed")
    if a["status"] not in ALLOWED[body.status]:
        raise HTTPException(409, f"Cannot change {a['status']} to {body.status}")
    if body.status == "cancelled":
        bk.cancel(appt_id)
        bk.tell(appt_id, "cancelled")
    else:
        try:
            q("UPDATE cms.appts SET status=%s WHERE id=%s", body.status, appt_id)
        except psycopg.errors.UniqueViolation:
            raise HTTPException(409, "The patient has another active appointment with this doctor that day")
        if body.status == "noshow":
            bk.tell(appt_id, "missed")
    audit(u["username"], body.status, appt_id)
    return {"ok": True}


class Move(BaseModel):
    start: str = Start
    override: bool = False


@router.post("/appts/{appt_id}/move")
def move(appt_id: int, body: Move, u=Depends(desk)):
    new = bk.move(appt_id, body.start, body.override)
    audit(u["username"], "move (override)" if body.override else "move", f"{appt_id}->{new['id']}")
    bk.tell(new["id"], "booked")
    return {"id": new["id"]}


class Block(BaseModel):
    doctor_id: int | None = None
    day: str = Day
    start_time: str | None = Field(default=None, pattern=r"^([01]\d|2[0-3]):[0-5]\d$")
    end_time: str | None = Field(default=None, pattern=r"^([01]\d|2[0-3]):[0-5]\d$")
    reason: str = Field(default="", max_length=200)


def affected(b):
    return q("SELECT id FROM cms.appts WHERE left(start,10)=%s AND status IN ('booked','confirmed') "
             "AND (%s::bigint IS NULL OR doctor_id=%s) AND substr(start,12,5)>=%s AND substr(start,12,5)<%s",
             b.day, b.doctor_id, b.doctor_id, b.start_time or "00:00", b.end_time or "24:00")


@router.post("/blocks/check")
def block_check(body: Block, u=Depends(anyone)):
    body.doctor_id = scope(u, body.doctor_id)
    return {"affected": len(affected(body))}


@router.post("/blocks")
def block(body: Block, u=Depends(anyone)):
    """Holiday or blocked time. Patients already booked in it get an apology and new slots."""
    valid_day(body.day)
    body.doctor_id = scope(u, body.doctor_id)
    q("INSERT INTO cms.blocks(doctor_id,day,start_time,end_time,reason) VALUES(%s,%s,%s,%s,%s)",
      body.doctor_id, body.day, body.start_time, body.end_time, body.reason)
    hit = affected(body)
    for a in hit:
        bk.cancel(a["id"])
        bk.tell(a["id"], "cancelled")
    audit(u["username"], "block time", f"{body.day} doctor={body.doctor_id} cancelled={len(hit)}")
    return {"cancelled": len(hit)}


@router.delete("/blocks/{block_id}")
def unblock(block_id: int, u=Depends(anyone)):
    b = one("SELECT * FROM cms.blocks WHERE id=%s", block_id)
    if not b:
        raise HTTPException(404)
    if u["role"] == "doctor" and b["doctor_id"] != u["doctor_id"]:
        raise HTTPException(403, "Not your blocked time")
    q("DELETE FROM cms.blocks WHERE id=%s", block_id)
    audit(u["username"], "unblock time", block_id)
    return {"ok": True}


@router.get("/waitlist")
def waitlist(u=Depends(desk)):
    return q("SELECT w.id, w.date_from, w.date_to, w.time_pref, w.status, p.name AS patient, p.phone, d.name AS doctor FROM cms.waitlist w "
             "JOIN cms.patients p ON p.id=w.patient_id JOIN cms.doctors d ON d.id=w.doctor_id "
             "WHERE w.status IN ('waiting','offered') AND w.date_to>=%s ORDER BY w.created", now().date().isoformat())


# ---------- patients and visits ----------
def can_see(u, patient_id):
    if u["role"] == "doctor" and not one("SELECT 1 FROM cms.appts WHERE patient_id=%s AND doctor_id=%s", patient_id, u["doctor_id"]):
        raise HTTPException(403, "Not your patient")


@router.get("/patients")
def patients(search: str = "", u=Depends(anyone)):
    like = f"%{search.strip()[:60]}%"
    doc = scope(u)
    return q("SELECT p.id, p.name, p.phone, p.age FROM cms.patients p WHERE (p.name ILIKE %s OR p.phone LIKE %s) AND "
             "(%s::bigint IS NULL OR EXISTS (SELECT 1 FROM cms.appts a WHERE a.patient_id=p.id AND a.doctor_id=%s)) "
             "ORDER BY p.name LIMIT 50", like, like, doc, doc)


@router.post("/patients")
def add_patient(body: NewPatient, u=Depends(desk)):
    pid = create_patient(body, u["username"])
    audit(u["username"], "add patient", pid)
    return {"id": pid}


@router.get("/patients/{patient_id}")
def patient(patient_id: int, u=Depends(anyone)):
    can_see(u, patient_id)
    p = one("SELECT * FROM cms.patients WHERE id=%s", patient_id)
    if not p:
        raise HTTPException(404)
    visits = q("SELECT a.id, a.start, a.status, a.doctor_id, d.name AS doctor, v.notes, v.follow_up_date FROM cms.appts a "
               "JOIN cms.doctors d ON d.id=a.doctor_id LEFT JOIN cms.visits v ON v.appt_id=a.id "
               "WHERE a.patient_id=%s AND a.status NOT IN ('held','expired') ORDER BY a.start DESC", patient_id)
    if u["role"] == "receptionist":
        for v in visits:
            v.pop("notes")
    audit(u["username"], "view patient", patient_id)
    return {**p, "visits": visits,
            "consents": q("SELECT type,status,source,ts FROM cms.consents WHERE patient_id=%s ORDER BY id DESC", patient_id),
            "contact": one("SELECT optout_reminders, optout_promo FROM cms.contacts WHERE phone=%s", p["phone"])}


class EditPatient(BaseModel):
    name: str = Field(min_length=2, max_length=60)
    age: int | None = Field(default=None, ge=0, le=120)


@router.put("/patients/{patient_id}")
def edit_patient(patient_id: int, body: EditPatient, u=Depends(desk)):
    q("UPDATE cms.patients SET name=%s, age=%s WHERE id=%s", body.name.strip(), body.age, patient_id)
    audit(u["username"], "correct patient", patient_id)
    return {"ok": True}


@router.delete("/patients/{patient_id}")
def erase_patient(patient_id: int, u=Depends(admin)):
    """Deletion request: identity and chats are removed; visit and billing records are kept without them."""
    p = one("SELECT * FROM cms.patients WHERE id=%s", patient_id)
    if not p:
        raise HTTPException(404)
    for a in q("SELECT id FROM cms.appts WHERE patient_id=%s AND status IN ('booked','confirmed','held') AND start>%s", patient_id, stamp()[:16]):
        bk.cancel(a["id"])
    if p["phone"].startswith("erased-"):
        raise HTTPException(409, "Already erased")
    with tx():
        privacy.erase(patient_id, p["phone"])
        audit(u["username"], "erase patient", patient_id)
    return {"ok": True}


@router.get("/patients/{patient_id}/export")
def export_patient(patient_id: int, u=Depends(admin)):
    """The copy a patient is entitled to ask for."""
    if not one("SELECT 1 FROM cms.patients WHERE id=%s", patient_id):
        raise HTTPException(404)
    audit(u["username"], "export patient", patient_id)
    return Response(json.dumps(privacy.export(patient_id), default=str, ensure_ascii=False, indent=2), media_type="application/json",
                    headers={"Content-Disposition": f'attachment; filename="patient-{patient_id}.json"'})


class Visit(BaseModel):
    notes: str = Field(default="", max_length=5000)
    follow_up_date: str | None = Field(default=None, pattern=r"^\d{4}-\d{2}-\d{2}$")


@router.put("/visits/{appt_id}")
def save_visit(appt_id: int, body: Visit, u=Depends(clinician)):
    own_appt(u, appt_id)
    q("INSERT INTO cms.visits(appt_id,notes,follow_up_date) VALUES(%s,%s,%s) ON CONFLICT(appt_id) DO UPDATE SET "
      "notes=excluded.notes, follow_up_date=excluded.follow_up_date, "
      "reminded = cms.visits.reminded AND cms.visits.follow_up_date IS NOT DISTINCT FROM excluded.follow_up_date",
      appt_id, body.notes, body.follow_up_date)
    audit(u["username"], "save visit note", appt_id)
    return {"ok": True}


# ---------- inbox ----------
@router.get("/inbox")
def inbox(u=Depends(desk)):
    return q("SELECT c.phone, c.paused, c.urgent, (SELECT string_agg(name, ', ') FROM cms.patients p WHERE p.phone=c.phone) AS names, "
             "m.body AS last, m.ts FROM cms.contacts c LEFT JOIN LATERAL (SELECT body, ts FROM cms.messages WHERE phone=c.phone "
             "ORDER BY id DESC LIMIT 1) m ON true ORDER BY c.urgent DESC, c.paused DESC, m.ts DESC NULLS LAST LIMIT 100")


@router.get("/chat/{phone}")
def chat(phone: str, u=Depends(desk)):
    rows = q("SELECT id, direction, body, status, ts FROM cms.messages WHERE phone=%s ORDER BY id DESC LIMIT 100", phone)
    c = one("SELECT paused, urgent FROM cms.contacts WHERE phone=%s", phone)
    return {"messages": rows[::-1], "paused": bool(c and c["paused"]), "open": wa.window_open(phone)}


class Reply(BaseModel):
    text: str = Field(min_length=1, max_length=1000)


@router.post("/chat/{phone}/send")
def reply(phone: str, body: Reply, u=Depends(desk)):
    if not wa.window_open(phone):
        raise HTTPException(409, "The patient has not written in the last 24 hours. Please call them.")
    q("UPDATE cms.contacts SET paused=true, state='{}' WHERE phone=%s", phone)
    if not wa.say(phone, body.text):
        raise HTTPException(502, "WhatsApp did not accept the message")
    audit(u["username"], "reply", phone)
    return {"ok": True}


class Takeover(BaseModel):
    paused: bool


@router.post("/chat/{phone}/bot")
def takeover(phone: str, body: Takeover, u=Depends(desk)):
    q("UPDATE cms.contacts SET paused=%s, urgent=false, state='{}', failures=0 WHERE phone=%s", body.paused, phone)
    audit(u["username"], "take over chat" if body.paused else "return to bot", phone)
    return {"ok": True}


@router.get("/failed")
def failed(u=Depends(desk)):
    return q("SELECT id, phone, body, ts FROM cms.messages WHERE status='failed' ORDER BY id DESC LIMIT 50")


# ---------- billing ----------
@router.get("/invoices")
def invoices(u=Depends(desk)):
    return q("SELECT i.id, i.amount::float AS amount, i.description, i.status, i.payment_mode, i.created, i.paid_at, p.name AS patient "
             "FROM cms.invoices i JOIN cms.patients p ON p.id=i.patient_id ORDER BY i.id DESC LIMIT 100")


class Invoice(BaseModel):
    patient_id: int
    appt_id: int | None = None
    description: str = Field(default="Consultation", max_length=200)
    amount: float = Field(gt=0, le=1_000_000)


@router.post("/invoices")
def add_invoice(body: Invoice, u=Depends(desk)):
    if not one("SELECT 1 FROM cms.patients WHERE id=%s", body.patient_id):
        raise HTTPException(404, "No such patient")
    if body.appt_id and not one("SELECT 1 FROM cms.appts WHERE id=%s AND patient_id=%s", body.appt_id, body.patient_id):
        raise HTTPException(422, "That appointment belongs to another patient")
    row = one("INSERT INTO cms.invoices(appt_id,patient_id,description,amount,created) VALUES(%s,%s,%s,%s,%s) RETURNING id",
              body.appt_id, body.patient_id, body.description, body.amount, stamp())
    audit(u["username"], "create invoice", row["id"])
    return row


class Pay(BaseModel):
    mode: Literal["cash", "upi", "card"]


@router.post("/invoices/{invoice_id}/pay")
def pay(invoice_id: int, body: Pay, u=Depends(desk)):
    if not one("UPDATE cms.invoices SET status='paid', payment_mode=%s, paid_at=%s WHERE id=%s AND status='unpaid' RETURNING id",
               body.mode, stamp(), invoice_id):
        raise HTTPException(409, "Already paid or not found")
    audit(u["username"], "record payment", invoice_id)
    return {"ok": True}


@router.get("/invoices/{invoice_id}/receipt", response_class=HTMLResponse)
def receipt(invoice_id: int, u=Depends(desk)):
    i = one("SELECT i.*, p.name FROM cms.invoices i JOIN cms.patients p ON p.id=i.patient_id WHERE i.id=%s AND i.status='paid'", invoice_id)
    if not i:
        raise HTTPException(404, "No paid invoice with that number")
    s, e = settings(), html.escape
    return HTMLResponse(f"""<!doctype html><meta charset="utf-8"><title>Receipt R{invoice_id:05d}</title>
<style>body{{font:15px system-ui;max-width:28rem;margin:2rem auto}}td{{padding:.3rem 1rem .3rem 0}}</style>
<h2>{e(s['clinic_name'])}</h2><p>{e(s['address'])}</p><h3>Receipt R{invoice_id:05d}</h3><table>
<tr><td>Patient</td><td>{e(i['name'])}</td></tr><tr><td>For</td><td>{e(i['description'])}</td></tr>
<tr><td>Amount</td><td>Rs {i['amount']:.2f}</td></tr><tr><td>Paid by</td><td>{e(i['payment_mode'].upper())}</td></tr>
<tr><td>Date</td><td>{e(i['paid_at'].replace('T', ' '))}</td></tr></table><p>Press Ctrl+P to print or save as PDF.</p>""",
                        headers={"Content-Disposition": f'inline; filename="receipt-R{invoice_id:05d}.html"'})


# ---------- admin ----------
class Settings(BaseModel):
    clinic_name: str = Field(min_length=1, max_length=60)
    address: str = Field(max_length=300)
    timings: str = Field(max_length=200)
    services: str = Field(max_length=300)
    booking_days: int = Field(ge=1, le=90)
    cutoff_hours: float = Field(ge=0, le=72)
    privacy_contact: str = Field(default=DEFAULTS["privacy_contact"], min_length=3, max_length=200)
    message_months: int = Field(default=36, ge=12, le=120)


@router.put("/settings")
def save_settings(body: Settings, u=Depends(admin)):
    for k, v in body.model_dump().items():
        if k in DEFAULTS:
            q("INSERT INTO cms.settings VALUES(%s,%s) ON CONFLICT(key) DO UPDATE SET value=excluded.value", k, f"{v:g}" if isinstance(v, float) else str(v))
    audit(u["username"], "change settings")
    return {"ok": True}


class Doctor(BaseModel):
    name: str = Field(min_length=2, max_length=24)
    speciality: str = Field(default="", max_length=60)
    fee: float = Field(default=0, ge=0, le=100_000)
    active: bool = True


@router.post("/doctors")
def add_doctor(body: Doctor, u=Depends(admin)):
    row = one("INSERT INTO cms.doctors(name,speciality,fee,active) VALUES(%s,%s,%s,%s) RETURNING id", body.name, body.speciality, body.fee, body.active)
    audit(u["username"], "add doctor", row["id"])
    return row


@router.put("/doctors/{doctor_id}")
def edit_doctor(doctor_id: int, body: Doctor, u=Depends(admin)):
    q("UPDATE cms.doctors SET name=%s, speciality=%s, fee=%s, active=%s WHERE id=%s", body.name, body.speciality, body.fee, body.active, doctor_id)
    audit(u["username"], "edit doctor", doctor_id)
    return {"ok": True}


class Schedule(BaseModel):
    doctor_id: int
    weekdays: list[int] = Field(min_length=1, max_length=7)
    start_time: str = Time
    end_time: str = Time
    slot_minutes: int = Field(ge=5, le=240)
    capacity: int = Field(default=1, ge=1, le=50)


@router.post("/schedules")
def add_schedule(body: Schedule, u=Depends(admin)):
    if body.end_time <= body.start_time or any(d < 0 or d > 6 for d in body.weekdays):
        raise HTTPException(422, "Check the days and times")
    if not one("SELECT 1 FROM cms.doctors WHERE id=%s", body.doctor_id):
        raise HTTPException(404, "No such doctor")
    with tx():
        for day in sorted(set(body.weekdays)):
            if one("SELECT 1 FROM cms.schedules WHERE doctor_id=%s AND weekday=%s AND start_time<%s AND end_time>%s",
                   body.doctor_id, day, body.end_time, body.start_time):
                raise HTTPException(409, "That overlaps an existing session")
            q("INSERT INTO cms.schedules(doctor_id,weekday,start_time,end_time,slot_minutes,capacity) VALUES(%s,%s,%s,%s,%s,%s)",
              body.doctor_id, day, body.start_time, body.end_time, body.slot_minutes, body.capacity)
    audit(u["username"], "add schedule", body.doctor_id)
    return {"ok": True}


@router.delete("/schedules/{schedule_id}")
def delete_schedule(schedule_id: int, u=Depends(admin)):
    q("DELETE FROM cms.schedules WHERE id=%s", schedule_id)
    audit(u["username"], "delete schedule", schedule_id)
    return {"ok": True}


@router.get("/users")
def users(u=Depends(admin)):
    return q("SELECT id, username, role, doctor_id, active FROM cms.users ORDER BY id")


class User(BaseModel):
    username: str = Field(pattern=r"^[a-z0-9._-]{3,30}$")
    password: str = Field(min_length=10, max_length=200)
    role: Literal["admin", "receptionist", "doctor"]
    doctor_id: int | None = None


@router.post("/users")
def add_user(body: User, u=Depends(admin)):
    if body.role == "doctor" and not body.doctor_id:
        raise HTTPException(422, "Choose which doctor this login is for")
    try:
        row = one("INSERT INTO cms.users(username,pw_hash,role,doctor_id) VALUES(%s,%s,%s,%s) RETURNING id",
                  body.username, auth.hash_password(body.password), body.role, body.doctor_id if body.role == "doctor" else None)
    except (psycopg.errors.UniqueViolation, psycopg.errors.ForeignKeyViolation):
        raise HTTPException(409, "That username is taken or the doctor does not exist")
    audit(u["username"], "add user", body.username)
    return row


class UserEdit(BaseModel):
    active: bool | None = None
    password: str | None = Field(default=None, min_length=10, max_length=200)


@router.put("/users/{user_id}")
def edit_user(user_id: int, body: UserEdit, response: Response, u=Depends(admin)):
    if body.active is False and user_id == u["id"]:
        raise HTTPException(409, "You cannot disable your own login")
    if body.active is not None:
        q("UPDATE cms.users SET active=%s WHERE id=%s", body.active, user_id)
    if body.password:
        q("UPDATE cms.users SET pw_hash=%s WHERE id=%s", auth.hash_password(body.password), user_id)
    audit(u["username"], "edit user", user_id)
    return {"ok": True}


class Password(BaseModel):
    old: str = Field(max_length=200)
    new: str = Field(min_length=10, max_length=200)


@router.post("/password")
def change_password(body: Password, u=Depends(anyone)):
    if not auth.check_password(body.old, u["pw_hash"]):
        raise HTTPException(403, "Current password is wrong")
    q("UPDATE cms.users SET pw_hash=%s WHERE id=%s", auth.hash_password(body.new), u["id"])
    audit(u["username"], "change password", u["id"])
    return {"ok": True}


# ---------- reports ----------
def period(first, last):
    a, b = valid_day(first), valid_day(last)
    if not 0 <= (b - a).days <= 366:
        raise HTTPException(422, "Choose up to one year")
    return a, b


@router.get("/reports")
def report(first: str, last: str, u=Depends(admin)):
    a, b = period(first, last)
    return jobs.summary(a.isoformat(), b.isoformat())


@router.get("/reports.csv")
def report_csv(first: str, last: str, u=Depends(admin)):
    a, b = period(first, last)
    out = io.StringIO()
    writer = None
    day = a
    while day <= b:
        row = jobs.summary(day.isoformat(), day.isoformat())
        row.pop("booked_tomorrow")
        if writer is None:
            writer = csv.DictWriter(out, ["date", *row])
            writer.writeheader()
        writer.writerow({"date": day.isoformat(), **row})
        day += timedelta(days=1)
    return Response(out.getvalue(), media_type="text/csv",
                    headers={"Content-Disposition": f'attachment; filename="report-{a}-{b}.csv"'})


# ---------- message wording and WhatsApp templates ----------
@router.get("/texts")
def list_texts(u=Depends(admin)):
    mine = texts.overrides()
    return [{"key": k, "lang": lang, "text": mine.get((k, lang), spec[lang]), "default": spec[lang], "edited": (k, lang) in mine,
             "max": spec["max"]} for k, spec in texts.T.items() for lang in texts.LANGS]


class Wording(BaseModel):
    key: str = Field(max_length=60)
    lang: Literal["en", "hi", "mr"]
    text: str | None = Field(default=None, max_length=1000)  # None restores the built-in text


@router.put("/texts")
def save_text(body: Wording, u=Depends(admin)):
    if body.key not in texts.T:
        raise HTTPException(404, "No such message")
    if body.text is None or body.text == texts.T[body.key][body.lang]:
        q("DELETE FROM cms.texts WHERE key=%s AND lang=%s", body.key, body.lang)
    else:
        why = texts.problem(body.key, body.text)
        if why:
            raise HTTPException(422, why)
        q("INSERT INTO cms.texts VALUES(%s,%s,%s) ON CONFLICT(key,lang) DO UPDATE SET body=excluded.body", body.key, body.lang, body.text)
    audit(u["username"], "edit message", f"{body.key}/{body.lang}")
    return {"ok": True}


@router.get("/templates")
def templates(u=Depends(admin)):
    try:
        have, note = meta.listing(), ""
    except meta.MetaError as ex:
        have, note = None, str(ex)
    return {"note": note, "rows": [{"name": n, "lang": lang,
                                    "status": "unknown" if have is None else have.get((n, lang), {}).get("status", "not created"),
                                    "body": texts.t(lang, "tpl." + n), "buttons": [texts.t(lang, k) for k in keys]}
                                   for n, keys in texts.TEMPLATES.items() for lang in texts.LANGS]}


class Submit(BaseModel):
    name: str = Field(max_length=60)
    lang: Literal["en", "hi", "mr"]


@router.post("/templates/submit")
def submit_template(body: Submit, u=Depends(admin)):
    if body.name not in texts.TEMPLATES:
        raise HTTPException(404, "No such template")
    try:
        result = meta.submit(body.name, body.lang)
    except meta.MetaError as ex:
        raise HTTPException(502, str(ex))
    audit(u["username"], f"template {result}", f"{body.name}/{body.lang}")
    return {"result": result}


# ---------- privacy requests and backups ----------
@router.get("/requests")
def requests(u=Depends(admin)):
    return q("SELECT r.*, (SELECT string_agg(name, ', ') FROM cms.patients p WHERE p.phone=r.phone) AS names "
             "FROM cms.requests r ORDER BY r.status DESC, r.due, r.id LIMIT 200")


class Close(BaseModel):
    note: str = Field(min_length=3, max_length=500)


@router.post("/requests/{request_id}/close")
def close_request(request_id: int, body: Close, u=Depends(admin)):
    if not one("UPDATE cms.requests SET status='done', closed=%s, note=%s WHERE id=%s AND status='open' RETURNING id",
               stamp(), body.note, request_id):
        raise HTTPException(409, "Already closed or not found")
    audit(u["username"], "close privacy request", request_id)
    return {"ok": True}


@router.get("/backups")
def backups(u=Depends(admin)):
    return q("SELECT id, ts, length(data) AS bytes FROM cms.backups ORDER BY id DESC")


@router.post("/backups")
def back_up_now(u=Depends(admin)):
    try:
        made = backup.make()
    except backup.NoKey as ex:
        raise HTTPException(503, str(ex))
    audit(u["username"], "backup", made["id"])
    return made


@router.get("/backups/{backup_id}")
def download_backup(backup_id: int, u=Depends(admin)):
    row = one("SELECT ts, data FROM cms.backups WHERE id=%s", backup_id)
    if not row:
        raise HTTPException(404)
    audit(u["username"], "download backup", backup_id)
    return Response(bytes(row["data"]), media_type="application/octet-stream",
                    headers={"Content-Disposition": f'attachment; filename="{backup.filename(row["ts"])}"'})
