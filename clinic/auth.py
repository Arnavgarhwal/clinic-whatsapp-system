"""Staff logins: hashed passwords, signed cookie, roles."""
import base64
import hashlib
import hmac
import os
import secrets
import time
from datetime import timedelta
from fastapi import Request, HTTPException
from .db import q, one, now, stamp

COOKIE = "clinic_session"
HOURS = 12


def hash_password(pw, salt=None):
    salt = salt or secrets.token_hex(16)
    return salt + "$" + hashlib.pbkdf2_hmac("sha256", pw.encode(), bytes.fromhex(salt), 600_000).hex()


def check_password(pw, stored):
    return hmac.compare_digest(hash_password(pw, stored.split("$")[0]), stored)


def _key():
    secret = os.environ.get("SESSION_SECRET") or os.environ.get("CRON_SECRET")
    if not secret:
        raise HTTPException(503, "SESSION_SECRET is not set")
    return secret.encode()


def token(user):
    # The password hash is part of the signature, so changing a password ends old sessions.
    body = f"{user['id']}.{int(time.time()) + HOURS * 3600}"
    sig = hmac.new(_key(), (body + user["pw_hash"]).encode(), hashlib.sha256).digest()
    return body + "." + base64.urlsafe_b64encode(sig).decode()


def login(username, password):
    if not one("SELECT 1 FROM cms.users LIMIT 1"):
        first = os.environ.get("STAFF_PASSWORD")
        if first:
            q("INSERT INTO cms.users(username,pw_hash,role) VALUES('admin',%s,'admin') ON CONFLICT DO NOTHING", hash_password(first))
    since = stamp(now() - timedelta(minutes=15))
    if one("SELECT count(*) AS n FROM cms.audit WHERE action='login failed' AND record=%s AND ts>%s", username, since)["n"] >= 5:
        raise HTTPException(429, "Too many attempts. Try again in 15 minutes.")
    u = one("SELECT * FROM cms.users WHERE username=%s AND active", username)
    if not u or not check_password(password, u["pw_hash"]):
        q("INSERT INTO cms.audit(username,action,record,ts) VALUES('-','login failed',%s,%s)", username, stamp())
        raise HTTPException(401, "Wrong username or password")
    return u


def current(request: Request):
    try:
        uid, expires, _ = request.cookies.get(COOKIE, "").split(".")
        u = one("SELECT * FROM cms.users WHERE id=%s AND active", int(uid))
        body = f"{int(uid)}.{int(expires)}"
        sig = hmac.new(_key(), (body + u["pw_hash"]).encode(), hashlib.sha256).digest()
        good = body + "." + base64.urlsafe_b64encode(sig).decode()
        if not hmac.compare_digest(good.encode(), request.cookies[COOKIE].encode()) or int(expires) < time.time():
            raise ValueError
    except (ValueError, TypeError, KeyError):
        raise HTTPException(401, "Please sign in")
    return u


def roles(*allowed):
    def check(request: Request):
        u = current(request)
        if u["role"] != "admin" and u["role"] not in allowed:
            raise HTTPException(403, "Your role cannot do this")
        return u
    return check
