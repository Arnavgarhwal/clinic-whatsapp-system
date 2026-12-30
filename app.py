import hmac
import os
from pathlib import Path
from dotenv import load_dotenv
from fastapi import FastAPI, Request, Depends, HTTPException
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse
from clinic import api, backup, jobs, notice, privacy, webhook
from clinic.booking import BookingError
from clinic.db import session

load_dotenv()
app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)
app.include_router(api.router)
app.include_router(webhook.router)
PAGE = Path(__file__).parent / "static" / "index.html"


@app.middleware("http")
async def headers(request: Request, call_next):
    response = await call_next(request)
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["X-Frame-Options"] = "DENY"
    response.headers["Referrer-Policy"] = "same-origin"
    if request.url.path.startswith("/api"):
        response.headers["Cache-Control"] = "no-store"
    return response


@app.exception_handler(BookingError)
def booking_error(request: Request, ex: BookingError):
    return JSONResponse({"detail": str(ex)}, status_code=409)


def job_auth(request: Request):
    secret = os.environ.get("CRON_SECRET", "")
    if not secret or not hmac.compare_digest(request.headers.get("authorization", "").encode(), f"Bearer {secret}".encode()):
        raise HTTPException(401)


@app.post("/jobs/tick", dependencies=[Depends(job_auth)])
def run_tick():
    with session():
        jobs.tick()
    return {"ok": True}


@app.post("/jobs/report", dependencies=[Depends(job_auth)])
def run_report():
    with session():
        jobs.daily_report()
    return {"ok": True}


@app.post("/jobs/backup", dependencies=[Depends(job_auth)])
def run_backup():
    with session():
        privacy.purge()
        try:
            made = backup.make()
        except backup.NoKey as ex:
            raise HTTPException(503, str(ex))
    return {"ok": True, "bytes": made["bytes"], "emailed": made["emailed"]}


@app.get("/privacy", response_class=HTMLResponse)
def privacy_notice():
    with session():
        return notice.page()


@app.get("/")
def health():
    return {"ok": True}


@app.get("/staff", response_class=HTMLResponse)
def dashboard():
    return PAGE.read_text(encoding="utf-8")
