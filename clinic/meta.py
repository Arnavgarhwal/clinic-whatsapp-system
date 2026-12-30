"""Creating and editing WhatsApp templates through Meta's Business Management API."""
import os
import httpx
from . import texts

SAMPLES = {"appointment_reminder": ["Asha", "Mon 05 Jan, 10:30 AM", "Dr. Sharma"], "follow_up": ["Asha", "Dr. Sharma"],
           "waitlist_offer": ["Dr. Sharma", "Mon 05 Jan, 10:30 AM"]}


class MetaError(Exception):
    pass


def _call(method, path, **kwargs):
    if not (os.environ.get("WABA_ID") and os.environ.get("WA_TOKEN")):
        raise MetaError("Add WABA_ID and WA_TOKEN in Vercel to manage templates from here.")
    url = f"https://graph.facebook.com/{os.environ.get('GRAPH_VERSION')}/{path}"
    try:
        r = httpx.request(method, url, headers={"Authorization": f"Bearer {os.environ['WA_TOKEN']}"}, timeout=15, **kwargs)
        data = r.json()
    except (httpx.HTTPError, ValueError):
        raise MetaError("Could not reach Meta. Try again.")
    if r.status_code >= 400:
        err = data.get("error", {})
        raise MetaError("Meta refused: " + (err.get("error_user_msg") or err.get("message") or str(r.status_code))[:300])
    return data


def listing():
    data = _call("GET", f"{os.environ.get('WABA_ID')}/message_templates", params={"fields": "name,language,status,category", "limit": 200})
    return {(x["name"], x["language"]): x for x in data.get("data", [])}


def components(name, lang):
    body = {"type": "BODY", "text": texts.t(lang, "tpl." + name)}
    sample = SAMPLES.get(name, SAMPLES["appointment_reminder"])
    if "{{1}}" in body["text"]:
        body["example"] = {"body_text": [sample]}
    out = [body]
    if texts.TEMPLATES[name]:
        out.append({"type": "BUTTONS", "buttons": [{"type": "QUICK_REPLY", "text": texts.t(lang, k)} for k in texts.TEMPLATES[name]]})
    return out


def submit(name, lang):
    """Creates the template, or sends the new wording if Meta already has it."""
    have = listing().get((name, lang))
    if have:
        _call("POST", have["id"], json={"components": components(name, lang)})
        return "updated"
    _call("POST", f"{os.environ.get('WABA_ID')}/message_templates",
          json={"name": name, "language": lang, "category": "UTILITY", "components": components(name, lang)})
    return "created"
