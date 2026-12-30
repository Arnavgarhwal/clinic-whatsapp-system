import os
from contextlib import contextmanager
from contextvars import ContextVar
from datetime import datetime
from zoneinfo import ZoneInfo
import psycopg
from psycopg.rows import dict_row

_conn = ContextVar("conn", default=None)


def now():
    """Clinic time (IST), naive."""
    return datetime.now(ZoneInfo("Asia/Kolkata")).replace(tzinfo=None, microsecond=0)


def stamp(t=None):
    return (t or now()).isoformat(timespec="seconds")


@contextmanager
def session():
    """Reuse one connection for everything done inside the block."""
    if _conn.get() is not None:
        yield _conn.get()
        return
    # prepare_threshold=None: Supabase's transaction pooler has no prepared statements.
    with psycopg.connect(os.environ["DATABASE_URL"], row_factory=dict_row, autocommit=True,
                         prepare_threshold=None, connect_timeout=10) as c:
        token = _conn.set(c)
        try:
            yield c
        finally:
            _conn.reset(token)


def q(sql, *args):
    with session() as c:
        cur = c.execute(sql, args or None)
        return cur.fetchall() if cur.description else []


def one(sql, *args):
    rows = q(sql, *args)
    return rows[0] if rows else None


@contextmanager
def tx():
    with session() as c, c.transaction():
        yield


DEFAULTS = {
    "clinic_name": "My Clinic",
    "address": "Address not set",
    "timings": "Mon-Sat, 10am-1pm and 5pm-8pm",
    "services": "General consultation",
    "booking_days": "30",
    "cutoff_hours": "2",
    "privacy_contact": "Ask at the clinic front desk",
    "message_months": "36",
}


def settings():
    return {**DEFAULTS, **{r["key"]: r["value"] for r in q("SELECT key,value FROM cms.settings")}}


def audit(user, action, record=""):
    q("INSERT INTO cms.audit(username,action,record,ts) VALUES(%s,%s,%s,%s)", user, action, str(record), stamp())
