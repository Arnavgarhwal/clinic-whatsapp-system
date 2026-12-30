"""WhatsApp Cloud API: sending, logging, retries."""
import json
import logging
import os
from datetime import datetime, timedelta
import httpx
from .db import q, one, now, stamp
from . import privacy, texts

log = logging.getLogger("clinic")


def _post(to, payload):
    """Returns (message id, None) or (None, 'retry' | 'failed')."""
    url = f"https://graph.facebook.com/{os.environ.get('GRAPH_VERSION')}/{os.environ.get('PHONE_NUMBER_ID')}/messages"
    try:
        r = httpx.post(url, headers={"Authorization": f"Bearer {os.environ.get('WA_TOKEN')}"},
                       json={"messaging_product": "whatsapp", "to": to, **payload}, timeout=10)
        r.raise_for_status()
        return (r.json().get("messages") or [{}])[0].get("id"), None
    except httpx.HTTPStatusError as ex:
        log.error("send failed: %s %s", ex, ex.response.text)
        return None, "retry" if ex.response.status_code in (429, 500, 502, 503, 504) else "failed"
    except (httpx.HTTPError, ValueError) as ex:
        log.error("send failed: %s", ex)
        return None, "retry"


def send(to, payload, body, template=None):
    wa_id, error = _post(to, payload)
    q("INSERT INTO cms.messages(wa_message_id,phone,direction,template,body,payload,status,attempts,ts) "
      "VALUES(%s,%s,'out',%s,%s,%s,%s,1,%s) ON CONFLICT (wa_message_id) DO NOTHING",
      wa_id, to, template, body, json.dumps(payload) if error else None, error or "sent", stamp())
    return error is None


def retry_failed():
    """Temporary errors are tried 3 times in total, then left as failed for staff."""
    rows = q("UPDATE cms.messages SET status='sending' WHERE status='retry' RETURNING *")
    for m in rows:
        wa_id, error = _post(m["phone"], json.loads(m["payload"]))
        attempts = m["attempts"] + 1
        status = "sent" if not error else ("failed" if error == "failed" or attempts >= 3 else "retry")
        q("UPDATE cms.messages SET status=%s, attempts=%s, wa_message_id=%s WHERE id=%s", status, attempts, wa_id, m["id"])


def say(to, text):
    return send(to, {"type": "text", "text": {"body": text}}, text)


def choose(to, text, options):
    """Up to 3 short options become reply buttons, otherwise a list message."""
    if len(options) <= 3 and all(len(t) <= 20 for _, t in options):
        action = {"buttons": [{"type": "reply", "reply": {"id": i, "title": t}} for i, t in options]}
        kind = "button"
    else:
        action = {"button": texts.t(texts.lang_of(to), "choose"), "sections": [{"rows": [{"id": i, "title": t[:24]} for i, t in options[:10]]}]}
        kind = "list"
    return send(to, {"type": "interactive", "interactive": {"type": kind, "body": {"text": text}, "action": action}},
                text + " [" + " | ".join(t for _, t in options[:10]) + "]")


def window_open(phone):
    """Free-form messages are allowed only within 24 hours of the patient's last message."""
    c = one("SELECT last_inbound FROM cms.contacts WHERE phone=%s", phone)
    return bool(c and c["last_inbound"] and datetime.fromisoformat(c["last_inbound"]) > now() - timedelta(hours=23, minutes=55))


def notify(phone, name, params, payloads=()):
    """A business-initiated message in the patient's language: free-form inside the 24-hour window,
    else the approved template. params is a function of the language, so dates come out right."""
    if not privacy.consented(phone):
        return False  # no messages of our own without consent
    lang = texts.lang_of(phone)
    labels = [texts.t(lang, k) for k in texts.TEMPLATES[name]]
    buttons = list(zip(payloads, labels))
    values = [str(p) for p in params(lang)]
    body = texts.filled(lang, name, values)
    if window_open(phone):
        return choose(phone, body, buttons) if buttons else say(phone, body)
    if _template(phone, lang, name, values, payloads, body):
        return True
    if lang == "en":
        return False
    # The translated template may not be approved yet: better English than silence.
    values = [str(p) for p in params("en")]
    return _template(phone, "en", name, values, payloads, texts.filled("en", name, values))


def _template(phone, lang, name, values, payloads, body):
    components = [{"type": "body", "parameters": [{"type": "text", "text": v} for v in values]}]
    for n, payload in enumerate(payloads):
        components.append({"type": "button", "sub_type": "quick_reply", "index": str(n),
                           "parameters": [{"type": "payload", "payload": payload}]})
    return send(phone, {"type": "template", "template": {"name": name, "language": {"code": lang},
                                                         "components": components}}, body, name)
