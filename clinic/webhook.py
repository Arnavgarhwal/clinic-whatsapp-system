import hashlib
import hmac
import json
import os
from fastapi import APIRouter, Request, Response, HTTPException
from fastapi.concurrency import run_in_threadpool
from .db import q, one, session, stamp
from . import bot

router = APIRouter()
ORDER = {"sent": 1, "delivered": 2, "read": 3, "failed": 4}


@router.get("/webhook")
def verify(request: Request):
    p = request.query_params
    token = os.environ.get("VERIFY_TOKEN")
    if token and p.get("hub.verify_token") == token:
        return Response(p.get("hub.challenge", ""), media_type="text/plain")
    raise HTTPException(403)


def process(data):
    with session():
        for entry in data.get("entry", []):
            for change in entry.get("changes", []):
                value = change.get("value", {})
                for s in value.get("statuses", []):
                    row = one("SELECT id,status FROM cms.messages WHERE wa_message_id=%s", s.get("id"))
                    if row and ORDER.get(s.get("status"), 0) > ORDER.get(row["status"], 0):
                        q("UPDATE cms.messages SET status=%s WHERE id=%s", s["status"], row["id"])
                for m in value.get("messages", []):
                    i = m.get("interactive", {})
                    reply = i.get("list_reply") or i.get("button_reply") or {}
                    button = m.get("button", {})
                    pick = reply.get("id") or button.get("payload", "")
                    text = m.get("text", {}).get("body", "")
                    shown = text or reply.get("title") or button.get("text") or f"[{m.get('type', 'message')}]"
                    if not q("INSERT INTO cms.messages(wa_message_id,phone,direction,body,status,ts) VALUES(%s,%s,'in',%s,'received',%s) "
                             "ON CONFLICT (wa_message_id) DO NOTHING RETURNING id", m["id"], m["from"], shown[:2000], stamp()):
                        continue
                    try:
                        bot.handle(m["from"], text, pick)
                    except Exception:
                        q("DELETE FROM cms.messages WHERE wa_message_id=%s", m["id"])  # let Meta retry
                        raise


@router.post("/webhook")
async def receive(request: Request):
    raw = await request.body()
    secret = os.environ.get("APP_SECRET", "")
    sig = "sha256=" + hmac.new(secret.encode(), raw, hashlib.sha256).hexdigest()
    if not secret or not hmac.compare_digest(sig.encode(), request.headers.get("x-hub-signature-256", "").encode()):
        raise HTTPException(403)
    # Handled before replying: a serverless function may be frozen after the response.
    await run_in_threadpool(process, json.loads(raw))
    return {"ok": True}
