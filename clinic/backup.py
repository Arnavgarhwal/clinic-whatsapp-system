"""Encrypted copies of the whole database, taken daily."""
import gzip
import json
import os
import smtplib
from email.message import EmailMessage
from cryptography.fernet import Fernet
from .db import q, one, tx, now, stamp, settings

# Parents before children, so a restore can insert in this order.
TABLES = ["settings", "texts", "doctors", "schedules", "blocks", "users", "patients", "contacts", "consents", "appts",
          "waitlist", "offers", "visits", "invoices", "messages", "requests", "retained", "audit"]
KEEP = 14


class NoKey(Exception):
    pass


def cipher():
    key = os.environ.get("BACKUP_KEY")
    if not key:
        raise NoKey("BACKUP_KEY is not set")
    return Fernet(key.encode())


def make():
    """Stores a new backup, keeps the last 14, and emails a copy when email is configured."""
    box = cipher()
    with tx():
        q("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ")  # one consistent moment
        data = {name: q(f"SELECT * FROM cms.{name}") for name in TABLES}
    blob = box.encrypt(gzip.compress(json.dumps({"made": stamp(), "tables": data}, default=str).encode()))
    row = one("INSERT INTO cms.backups(ts,data) VALUES(%s,%s) RETURNING id, ts", stamp(), blob)
    q("DELETE FROM cms.backups WHERE id NOT IN (SELECT id FROM cms.backups ORDER BY id DESC LIMIT %s)", KEEP)
    return {**row, "bytes": len(blob), "emailed": email(blob)}


def read(blob):
    return json.loads(gzip.decompress(cipher().decrypt(bytes(blob))))


def filename(ts):
    return f"clinic-backup-{ts[:10]}-{ts[11:13]}{ts[14:16]}.bin"


def email(blob):
    """The off-site copy: without it, backups live only in the same database."""
    if not os.environ.get("SMTP_USER") or len(blob) > 20_000_000:
        return False
    m = EmailMessage()
    m["Subject"] = f"{settings()['clinic_name']}: backup {now().date()}"
    m["From"], m["To"] = os.environ["SMTP_USER"], os.environ.get("BACKUP_TO") or os.environ.get("REPORT_TO")
    m.set_content("Encrypted backup attached. It can only be opened with BACKUP_KEY.")
    m.add_attachment(blob, maintype="application", subtype="octet-stream", filename=filename(stamp()))
    with smtplib.SMTP_SSL(os.environ.get("SMTP_HOST", "smtp.gmail.com"), 465, timeout=30) as s:
        s.login(os.environ["SMTP_USER"], os.environ["SMTP_PASS"])
        s.send_message(m)
    return True
