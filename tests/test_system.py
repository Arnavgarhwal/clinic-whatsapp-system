"""Acceptance tests (spec section 12). Needs an empty Postgres: TEST_DATABASE_URL=... python tests/test_system.py"""
import hashlib, hmac, json, os, sys, threading
from datetime import timedelta
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from cryptography.fernet import Fernet
os.environ.update(DATABASE_URL=os.environ["TEST_DATABASE_URL"], APP_SECRET="s", VERIFY_TOKEN="v", BACKUP_KEY=Fernet.generate_key().decode(),
                  APP_URL="https://clinic.example",
                  STAFF_PASSWORD="first-admin-pass", CRON_SECRET="c" * 32)
from fastapi.testclient import TestClient
import app as application
from clinic import booking as bk, wa, jobs
from clinic.db import q, one, now, stamp

sent, counter, fail_next = [], [0], []
def fake_post(to, payload):
    if fail_next:
        return None, fail_next.pop()
    counter[0] += 1
    sent.append((to, payload))
    return f"out{counter[0]}", None
wa._post = fake_post
bk.quiet = lambda t=None: False

c = TestClient(application.app)
def check(name, cond):
    print("PASS" if cond else "FAIL", name)
    if not cond:
        sys.exit(1)

def hook(phone, text="", pick="", mid=None):
    counter[0] += 1
    m = {"id": mid or f"in{counter[0]}", "from": phone}
    if pick:
        m["interactive"] = {"list_reply": {"id": pick, "title": pick}}
    else:
        m["text"] = {"body": text}
    raw = json.dumps({"entry": [{"changes": [{"value": {"messages": [m]}}]}]}).encode()
    sig = "sha256=" + hmac.new(b"s", raw, hashlib.sha256).hexdigest()
    return c.post("/webhook", content=raw, headers={"x-hub-signature-256": sig})

def to(phone):
    return [json.dumps(p) for t, p in sent if t == phone]

def options(phone):
    i = [p for t, p in sent if t == phone and p.get("type") == "interactive"][-1]["interactive"]
    a = i["action"]
    return [b["reply"]["id"] for b in a["buttons"]] if "buttons" in a else [r["id"] for r in a["sections"][0]["rows"]]

# ----- setup through the admin API -----
r = c.post("/api/login", json={"username": "admin", "password": "first-admin-pass"})
check("admin signs in", r.status_code == 200)
doc = c.post("/api/doctors", json={"name": "Dr. Sharma", "speciality": "General", "fee": 500}).json()["id"]
doc2 = c.post("/api/doctors", json={"name": "Dr. Patil", "fee": 700}).json()["id"]
for d in (doc, doc2):
    r = c.post("/api/schedules", json={"doctor_id": d, "weekdays": [0, 1, 2, 3, 4, 5, 6], "start_time": "00:00", "end_time": "23:30", "slot_minutes": 30})
    check("schedule added", r.status_code == 200)
tomorrow = now().date() + timedelta(days=1)

def book_on_whatsapp(phone, name, doctor, nth=20):
    hook(phone, pick="book")
    if "newpat" not in "".join(to(phone)[-1:]):
        hook(phone, name); hook(phone, "30"); hook(phone, pick="agree")
    hook(phone, pick=f"doc:{doctor}"); hook(phone, pick=f"day:{tomorrow}")
    slot = list(bk.availability(doctor, tomorrow, tomorrow))[nth]
    hook(phone, pick=f"slot:{slot}")
    hook(phone, pick=[o for o in options(phone) if o.startswith("ok:")][0])
    return slot

slot = book_on_whatsapp("911111111111", "Asha Rao", doc)
a = one("SELECT a.* FROM cms.appts a JOIN cms.patients p ON p.id=a.patient_id WHERE p.phone='911111111111'")
check("new patient books entirely on WhatsApp", a["status"] == "booked" and a["start"] == slot)
check("consent recorded", one("SELECT status FROM cms.consents WHERE patient_id=%s", a["patient_id"])["status"] == "granted")
check("confirmation has reference", bk.ref(a["id"]) in to("911111111111")[-1])

n_appts = one("SELECT count(*) AS n FROM cms.appts")["n"]
hook("911111111111", pick="book", mid="dup1"); k = len(sent)
hook("911111111111", pick="book", mid="dup1")
check("repeated webhook makes no second reply", len(sent) == k and one("SELECT count(*) AS n FROM cms.appts")["n"] == n_appts)

# ----- last slot race -----
last_slot = list(bk.availability(doc2, tomorrow, tomorrow))[5]
ids = [one("INSERT INTO cms.patients(phone,name,created) VALUES(%s,'R',%s) RETURNING id", f"9200000000{i:02}", stamp())["id"] for i in range(5)]
for i in ids:
    q("INSERT INTO cms.consents(patient_id,type,status,source,ts) VALUES(%s,'messaging','granted','test',%s)", i, stamp())
results = []
def race(p):
    try:
        bk.confirm_hold(bk.hold(p, doc2, last_slot)["id"]); results.append("ok")
    except bk.BookingError:
        results.append("no")
ts = [threading.Thread(target=race, args=(p,)) for p in ids]
[t.start() for t in ts]; [t.join() for t in ts]
check("race for the last slot gives exactly one booking", results.count("ok") == 1 and len(results) == 5)

# ----- waitlist -----
hook("933333333333", pick="book"); hook("933333333333", "Wait Kumar"); hook("933333333333", "41"); hook("933333333333", pick="agree")
hook("933333333333", pick=f"doc:{doc}"); hook("933333333333", pick="waitlist"); hook("933333333333", pick="wld:7"); hook("933333333333", pick="wlt:any")
check("joined waitlist", one("SELECT count(*) AS n FROM cms.waitlist WHERE status='waiting'")["n"] == 1)
q("UPDATE cms.appts SET r24=0 WHERE id=%s", a["id"])
hook("911111111111", pick=f"cancel:{a['id']}")
w = one("SELECT * FROM cms.waitlist")
offered = one("SELECT * FROM cms.appts WHERE id=%s", w["appt_id"])
check("cancelling triggers a waitlist offer", w["status"] == "offered" and offered["start"] == slot and offered["status"] == "held")
k = len(to("911111111111")); jobs.tick()
check("cancelled appointment gets no reminder", not any("reminder" in m for m in to("911111111111")[k:]))
q("UPDATE cms.appts SET hold_until=%s WHERE id=%s", stamp(now() - timedelta(minutes=1)), offered["id"])
bk.expire_holds()
check("offer expires and patient returns to the queue", one("SELECT status FROM cms.waitlist")["status"] == "waiting")
jobs.tick()
w = one("SELECT * FROM cms.waitlist")
check("a different slot is offered next", w["status"] == "offered" and one("SELECT start FROM cms.appts WHERE id=%s", w["appt_id"])["start"] != slot)
hook("933333333333", pick=f"wlyes:{w['appt_id']}")
check("accepting books the slot", one("SELECT status FROM cms.waitlist")["status"] == "filled"
      and one("SELECT status FROM cms.appts WHERE id=%s", w["appt_id"])["status"] == "booked")

# ----- reschedule -----
old = w["appt_id"]
# the offered slot can be inside the 2-hour cutoff, so place it safely tomorrow
q("UPDATE cms.appts SET start=%s WHERE id=%s", list(bk.availability(doc, tomorrow, tomorrow))[10], old)
hook("933333333333", pick=f"resch:{old}"); hook("933333333333", pick=f"day:{tomorrow}")
new_slot = list(bk.availability(doc, tomorrow, tomorrow))[-1]
hook("933333333333", pick=f"slot:{new_slot}")
check("old booking kept while new one is only held", one("SELECT status FROM cms.appts WHERE id=%s", old)["status"] == "booked")
hook("933333333333", pick=[o for o in options("933333333333") if o.startswith("ok:")][0])
check("reschedule swaps them", one("SELECT status FROM cms.appts WHERE id=%s", old)["status"] == "cancelled"
      and one("SELECT count(*) AS n FROM cms.appts WHERE start=%s AND status='booked'", new_slot)["n"] == 1)

# ----- bot rules -----
hook("944444444444", "what medicine should I take"); hook("944444444444", "tell me")
check("two failed inputs hand over to staff", one("SELECT paused FROM cms.contacts WHERE phone='944444444444'")["paused"])
k = len(sent); hook("944444444444", "hi"); hook("944444444444", pick="book")
check("takeover stops all bot replies", len(sent) == k)
hook("955555555555", "I have severe chest pain")
check("emergency: 112 and staff alerted", "112" in to("955555555555")[-1] and one("SELECT urgent FROM cms.contacts WHERE phone='955555555555'")["urgent"])

# ----- delivery status and retries -----
mid = one("SELECT wa_message_id FROM cms.messages WHERE direction='out' ORDER BY id DESC LIMIT 1")["wa_message_id"]
raw = json.dumps({"entry": [{"changes": [{"value": {"statuses": [{"id": mid, "status": "read"}]}}]}]}).encode()
c.post("/webhook", content=raw, headers={"x-hub-signature-256": "sha256=" + hmac.new(b"s", raw, hashlib.sha256).hexdigest()})
check("read status tracked", one("SELECT status FROM cms.messages WHERE wa_message_id=%s", mid)["status"] == "read")
fail_next.append("retry"); wa.say("966666666666", "x")
fail_next.append("retry"); wa.retry_failed(); fail_next.append("retry"); wa.retry_failed()
m = one("SELECT * FROM cms.messages WHERE phone='966666666666'")
check("temporary failure tried 3 times then listed", m["status"] == "failed" and m["attempts"] == 3)

# ----- staff actions, billing, report -----
walk = c.post("/api/appts", json={"doctor_id": doc, "start": f"{now().date()}T23:59", "walk_in": True, "override": True,
                                   "patient": {"name": "Walk In", "phone": "977777777777", "age": 50}})
check("walk-in with override", walk.status_code == 200)
check("override is logged", one("SELECT count(*) AS n FROM cms.audit WHERE action='override booking'")["n"] == 1)
wid = walk.json()["id"]
pid = one("SELECT patient_id FROM cms.appts WHERE id=%s", wid)["patient_id"]
check("complete visit", c.post(f"/api/appts/{wid}/status", json={"status": "completed"}).status_code == 200)
inv = c.post("/api/invoices", json={"patient_id": pid, "appt_id": wid, "amount": 500}).json()["id"]
check("record UPI payment", c.post(f"/api/invoices/{inv}/pay", json={"mode": "upi"}).status_code == 200)
check("cannot pay twice", c.post(f"/api/invoices/{inv}/pay", json={"mode": "cash"}).status_code == 409)
check("receipt", "500.00" in c.get(f"/api/invoices/{inv}/receipt").text)
today = now().date().isoformat()
rep = c.get(f"/api/reports?first={today}&last={today}").json()
shown = [x for x in c.get(f"/api/appts?day={today}").json()]
check("report matches dashboard", rep["total_appointments"] == len(shown) and rep["completed"] == 1 and rep["collections_rs"] == 500)
check("csv export", c.get(f"/api/reports.csv?first={today}&last={today}").text.startswith("date,total_appointments"))
check("daily report job", c.post("/jobs/report", headers={"Authorization": "Bearer " + "c" * 32}).status_code == 200)
check("tick job needs secret", c.post("/jobs/tick").status_code == 401)
check("tick job", c.post("/jobs/tick", headers={"Authorization": "Bearer " + "c" * 32}).status_code == 200)
check("note saved", c.put(f"/api/visits/{wid}", json={"notes": "private note", "follow_up_date": today}).status_code == 200)
jobs.follow_ups()
check("no follow-up without opt-in", not any("follow" in m for m in to("977777777777")))
q("UPDATE cms.contacts SET optout_promo=false WHERE phone='977777777777'")
q("INSERT INTO cms.consents(patient_id,type,status,source,ts) VALUES(%s,'messaging','granted','test',%s)", pid, stamp())
jobs.follow_ups()
check("follow-up reminder", any("follow-up" in m or "follow_up" in m for m in to("977777777777")))

# ----- roles -----
for name, role, d in (("desk", "receptionist", None), ("drpatil", "doctor", doc2)):
    check("add " + role, c.post("/api/users", json={"username": name, "password": "long-password-1", "role": role, "doctor_id": d}).status_code == 200)
def client(name):
    x = TestClient(application.app)
    assert x.post("/api/login", json={"username": name, "password": "long-password-1"}).status_code == 200
    return x
desk, dr = client("desk"), client("drpatil")
check("receptionist cannot open admin settings", desk.put("/api/settings", json={}).status_code == 403 and desk.get("/api/users").status_code == 403
      and desk.get(f"/api/reports?first={today}&last={today}").status_code == 403)
check("receptionist does not see visit notes", "private note" not in desk.get(f"/api/patients/{pid}").text)
check("doctor cannot see another doctor's patient", dr.get(f"/api/patients/{pid}").status_code == 403)
check("doctor sees only own schedule", all(x["doctor_id"] == doc2 for x in dr.get(f"/api/appts?day={tomorrow}").json()))
check("doctor cannot use inbox or billing", dr.get("/api/inbox").status_code == 403 and dr.get("/api/invoices").status_code == 403)
check("signed out is refused", TestClient(application.app).get("/api/config").status_code == 401)
check("cross-site post refused", c.post("/api/logout", headers={"origin": "https://evil.example"}).status_code == 403)

# ----- doctor blocks time; move; erase -----
n = c.post("/api/blocks/check", json={"doctor_id": doc2, "day": str(tomorrow)}).json()["affected"]
k = len(sent)
check("blocking cancels and apologises", dr.post("/api/blocks", json={"day": str(tomorrow)}).json()["cancelled"] == n >= 1
      and any("cancelled by the clinic" in json.dumps(p) or "appointment_cancelled" in json.dumps(p) for _, p in sent[k:]))
check("no slots on a blocked day", c.get(f"/api/slots?doctor_id={doc2}&day={tomorrow}").json() == [])
m1 = one("SELECT id, start FROM cms.appts WHERE start=%s AND status='booked'", new_slot)
check("move to a taken or blocked slot keeps the old one", c.post(f"/api/appts/{m1['id']}/move", json={"start": f"{tomorrow}T00:07"}).status_code == 409
      and one("SELECT status FROM cms.appts WHERE id=%s", m1["id"])["status"] == "booked")
later = c.get(f"/api/slots?doctor_id={doc}&day={tomorrow + timedelta(days=1)}").json()[0]
check("move appointment", c.post(f"/api/appts/{m1['id']}/move", json={"start": later}).status_code == 200)
check("chat view and takeover", c.get("/api/chat/911111111111").json()["open"] and c.post("/api/chat/911111111111/bot", json={"paused": True}).status_code == 200)
check("erase patient", c.delete(f"/api/patients/{pid}").status_code == 200 and not q("SELECT 1 FROM cms.messages WHERE phone='977777777777'"))
check("dashboard page served", "Clinic desk" in c.get("/staff").text)
for _ in range(5):
    c.post("/api/login", json={"username": "admin", "password": "nope"})
check("login is rate limited", c.post("/api/login", json={"username": "admin", "password": "nope"}).status_code == 429)

# ----- languages -----
from clinic import texts, backup, privacy, meta
bad = [(k, l, texts.problem(k, v[l])) for k, v in texts.T.items() for l in texts.LANGS if texts.problem(k, v[l])]
check(f"every built-in message is valid in three languages {bad}", not bad)
longest = max(len(texts.t(l, "consent", clinic="C" * 60, contact="x" * 100, url="https://clinic-whatsapp-system.vercel.app/privacy")
                  + "\n\n" + texts.t(l, "consent.child")) for l in texts.LANGS)
check(f"consent notice fits a WhatsApp message ({longest})", longest <= 1024)

def last(phone):
    return [p for t, p in sent if t == phone][-1]

def body(phone):
    p = last(phone)
    return p["interactive"]["body"]["text"] if p["type"] == "interactive" else p["text"]["body"]

h = "912000000001"
hook(h, "नमस्ते")
check("first greeting asks for a language", options(h) == ["lang:en", "lang:hi", "lang:mr"])
hook(h, pick="lang:hi")
check("menu in Hindi", "स्वागत" in body(h))
hook(h, pick="book"); hook(h, "सीता देवी"); hook(h, "१२")
check("Devanagari age; a child needs a guardian", "अभिभावक" in body(h) and "/privacy" in body(h))
hook(h, pick="agree")
check("guardian consent recorded", one("SELECT source FROM cms.consents ORDER BY id DESC LIMIT 1")["source"] == "whatsapp:hi:guardian")
hook(h, pick=f"doc:{doc}")
day = now().date() + timedelta(days=2)
hook(h, pick=f"day:{day}")
slot = list(bk.availability(doc, day, day))[20]
hook(h, pick=f"slot:{slot}"); hook(h, pick=[o for o in options(h) if o.startswith("ok:")][0])
check("booking confirmation in Hindi", "बुक हो गई" in body(h))
hid = one("SELECT a.id FROM cms.appts a JOIN cms.patients p ON p.id=a.patient_id WHERE p.phone=%s", h)["id"]
m = "913000000001"
hook(m, "नमस्कार"); hook(m, pick="lang:mr")
check("menu in Marathi", "स्वागत आहे" in body(m))
hook("914000000001", "छातीत खूप दुखत आहे")
check("emergency understood in Marathi, answered in all three", all(x in body("914000000001") for x in ("call 112", "तुरंत 112", "लगेच 112")))

# outside the 24-hour window: templates in the patient's language, English if not yet approved
q("UPDATE cms.contacts SET last_inbound=NULL WHERE phone=%s", h)
bk.tell(hid, "booked")
tp = last(h)["template"]
check("Hindi template used", tp["language"]["code"] == "hi" and "बुक" in one("SELECT body FROM cms.messages WHERE phone=%s ORDER BY id DESC", h)["body"])
fail_next.append("failed"); bk.tell(hid, "booked")
check("falls back to the English template", last(h)["template"]["language"]["code"] == "en")

# ----- editing wording -----
save = lambda key, text, lang="hi": c.put("/api/texts", json={"key": key, "lang": lang, "text": text}).status_code
check("placeholders are protected", save("ask.age", "no placeholder") == 422 and save("m.book", "x" * 21) == 422)
check("template cannot end with a placeholder", save("tpl.follow_up", "नमस्ते {{1}} {{2}}") == 422)
check("admin edits wording", save("welcome", "{clinic} - नया संदेश") == 200)
q("UPDATE cms.contacts SET last_inbound=%s WHERE phone=%s", stamp(), h)
hook(h, pick="menu")
check("new wording is used", "नया संदेश" in body(h))
check("original can be restored", save("welcome", None) == 200 and not q("SELECT 1 FROM cms.texts"))
check("only admin edits messages", desk.get("/api/texts").status_code in (401, 403))
calls = []
def fake_meta(method, path, **kw):
    calls.append((method, path, kw))
    return {"data": [{"name": "follow_up", "language": "hi", "status": "APPROVED", "id": "555"}]}
meta._call = fake_meta
c.post("/api/templates/submit", json={"name": "follow_up", "lang": "hi"})
check("existing template is edited", calls[-1][:2] == ("POST", "555") and calls[-1][2]["json"]["components"][0]["example"])
r = c.post("/api/templates/submit", json={"name": "waitlist_offer", "lang": "mr"})
check("new template is created", r.json()["result"] == "created" and calls[-1][2]["json"]["language"] == "mr")

# ----- privacy -----
page = c.get("/privacy").text
check("public notice in three languages", all(x in page for x in ("Privacy notice", "निजता सूचना", "गोपनीयता सूचना")))
hook(h, pick="privacy")
check("privacy menu offers five requests", len(options(h)) == 5)
hook(h, pick="privacy:access"); hook(h, pick="privacy:access")
check("request logged once with a due date", one("SELECT count(*) AS n FROM cms.requests WHERE phone=%s", h)["n"] == 1 and "P000" in body(h))
hook(h, pick="privacy:withdraw")
k = len(sent); bk.tell(hid, "booked"); jobs.tick()
check("after withdrawal the clinic sends nothing", not any(t == h for t, p in sent[k:]))
pat = one("SELECT id FROM cms.patients WHERE phone=%s", h)["id"]
hook(h, pick="book"); hook(h, pick=f"pat:{pat}")
check("booking again asks for consent again", "अभिभावक" in body(h))
hook(h, pick="agree")
check("consent restored", privacy.consented(h))
rid = c.get("/api/requests").json()[0]["id"]
check("admin closes a request", c.post(f"/api/requests/{rid}/close", json={"note": "sent copy"}).status_code == 200)
copy = c.get(f"/api/patients/{pat}/export").json()
check("data copy is complete", copy["patient"]["name"] == "सीता देवी" and copy["messages"] and copy["appointments"])
check("erase", c.delete(f"/api/patients/{pat}").status_code == 200)
check("gone from working records", not q("SELECT 1 FROM cms.messages WHERE phone=%s", h) and not q("SELECT 1 FROM cms.patients WHERE name=%s", "सीता देवी"))
check("sealed copy kept for a year", "सीता" in json.dumps(json.loads(one("SELECT data FROM cms.retained WHERE patient_id=%s", pat)["data"]), ensure_ascii=False))
q("UPDATE cms.retained SET purge_after=%s", stamp(now() - timedelta(days=1)))
privacy.purge()
check("sealed copy destroyed after its period", not q("SELECT 1 FROM cms.retained"))

# ----- backups -----
check("backup job needs secret", c.post("/jobs/backup").status_code == 401)
check("backup job", c.post("/jobs/backup", headers={"Authorization": "Bearer " + "c" * 32}).status_code == 200)
made = c.post("/api/backups").json()
blob = c.get(f"/api/backups/{made['id']}").content
check("download is encrypted", b"Asha" not in blob and any(r["name"] == "Asha Rao" for r in backup.read(blob)["tables"]["patients"]))
check("only admin can download", desk.get(f"/api/backups/{made['id']}").status_code in (401, 403))
for _ in range(15):
    backup.make()
check("keeps the last 14", one("SELECT count(*) AS n FROM cms.backups")["n"] == 14)
Path(os.environ.get("BACKUP_OUT", "/dev/null")).write_bytes(blob)

# restore into a second, empty database
if os.environ.get("RESTORE_DATABASE_URL"):
    sys.path.insert(0, str(ROOT / "tools"))
    import restore
    main = os.environ["DATABASE_URL"]
    want = {n: len(v) for n, v in backup.read(blob)["tables"].items()}
    os.environ["DATABASE_URL"] = os.environ["RESTORE_DATABASE_URL"]
    got = restore.restore(blob)
    new = one("INSERT INTO cms.patients(phone,name,created) VALUES('1','after restore',%s) RETURNING id", stamp())["id"]
    check("restore brings back every row and ids continue", got == want and new > max(r["id"] for r in backup.read(blob)["tables"]["patients"]))
    os.environ["DATABASE_URL"] = main
