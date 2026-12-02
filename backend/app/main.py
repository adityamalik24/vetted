import asyncio
import json
import logging
import re
import hashlib
import hmac
import os
import secrets
import shutil
import threading
import time

from fastapi import FastAPI, File, Form, HTTPException, Request, UploadFile
from fastapi.responses import FileResponse, JSONResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from . import evaluation, pipeline, registry, service, store
from .config import OCR_CACHE, OCR_SEED, WEB_DIST
from .ids import GST_STATE_CODES

class _JsonLogs(logging.Formatter):
    """One JSON object per line, so a log service can search and alert on any field."""
    def format(self, r: logging.LogRecord) -> str:
        out = {"ts": round(r.created, 3), "level": r.levelname, "logger": r.name, "msg": r.getMessage()}
        out.update(getattr(r, "fields", {}))
        if r.exc_info:
            out["error"] = self.formatException(r.exc_info)
        return json.dumps(out, default=str)


_h = logging.StreamHandler()
_h.setFormatter(_JsonLogs())
logging.basicConfig(level=logging.INFO, handlers=[_h], force=True)
log = logging.getLogger("vetted.api")
app = FastAPI(title="Vetted · vendor onboarding")
STARTED = time.time()

# Write endpoints, each with its own budget per visitor per window (new applications have their own, in service).
RATE_WINDOW = 600
RATE_LIMITS = [
    (re.compile(r"^/api/runs(/waiting)?$"), "runs", 60),
    (re.compile(r"^/api/cases/[^/]+/review$"), "reviews", 120),
    (re.compile(r"^/api/demo/reset$"), "reset", 10),
    (re.compile(r"^/api/fix/[^/]+$"), "fix", 30),
    (re.compile(r"^/api/evaluation/run$"), "evaluation", 10),
]
_hits: dict[tuple[str, str], list[float]] = {}

# ---------------------------------------------------------------------------------------- who is asking
# The server decides who you are, from a signed session cookie; the browser only asks to switch. Every API route has
# a rule: public, internal read (the three internal views) or internal write (the two that act). A reviewer is the
# session's role, never a name the request claims. In production the session would come from SSO; here the "Viewing
# as" switcher issues it, because judges play every role.
ROLES = ("analyst", "lead", "exec", "vendor")
INTERNAL = {"analyst", "lead", "exec"}
ACTING = {"analyst", "lead"}
DEFAULT_ROLE = "analyst"
SECRET = (os.environ.get("VETTED_SECRET") or secrets.token_hex(32)).encode()
COOKIE = "vetted_session"
ACCESS = [  # first match wins: (method, path pattern, roles allowed; None = anyone)
    ("GET", r"^/api/(meta|samples|metrics|health|session|vendor-inbox|test-companies(/.*)?|fix/[^/]+)$", None),
    ("POST", r"^/api/(session|applications|fix/[^/]+)$", None),
    ("GET", r"^/api/.*$", INTERNAL),
    ("POST", r"^/api/.*$", ACTING),
]
ACCESS = [(m, re.compile(p), roles) for m, p, roles in ACCESS]


def _sign(role: str) -> str:
    return f"{role}.{hmac.new(SECRET, role.encode(), hashlib.sha256).hexdigest()[:32]}"


def role_of(request: Request) -> str:
    raw = request.cookies.get(COOKIE, "")
    role = raw.split(".", 1)[0]
    if role in ROLES and hmac.compare_digest(raw, _sign(role)):
        return role
    return DEFAULT_ROLE


def _forbidden(request: Request, role: str) -> str | None:
    for method, pattern, roles in ACCESS:
        if request.method == method and pattern.match(request.url.path):
            if roles is None or role in roles:
                return None
            return ("The head of procurement's view is read only." if role == "exec"
                    else "This is internal to Halcyon Retail. Switch to the procurement view to see it.")
    return None
_hits_lock = threading.Lock()


TRUSTED_PROXIES = int(os.environ.get("VETTED_TRUSTED_PROXIES", "1"))  # Railway and Render put one proxy in front


def _visitor(request: Request) -> str:
    """The client's address as our own proxy saw it. X-Forwarded-For is a list the client can start with anything,
    so only the entries added by trusted proxies (counted from the right) can be believed."""
    hops = [h.strip() for h in request.headers.get("x-forwarded-for", "").split(",") if h.strip()]
    if hops and TRUSTED_PROXIES > 0:
        return hops[-min(TRUSTED_PROXIES, len(hops))]
    return request.client.host if request.client else "unknown"


def _over_limit(request: Request) -> str | None:
    if request.method != "POST":
        return None
    for pattern, bucket, limit in RATE_LIMITS:
        if pattern.match(request.url.path):
            key, now = (_visitor(request), bucket), time.time()
            with _hits_lock:
                hits = [h for h in _hits.get(key, []) if now - h < RATE_WINDOW]
                if len(hits) >= limit:
                    _hits[key] = hits
                    return bucket
                _hits[key] = hits + [now]
    return None


@app.middleware("http")
async def requests(request: Request, call_next):
    """Every request gets an ID (returned in X-Request-ID and logged). Too many writes get a 429. Any error we didn't
    expect becomes a short message with a reference to find it in the logs, never a stack trace."""
    rid = request.headers.get("x-request-id") or secrets.token_hex(6)
    t0 = time.time()
    request.state.role = role_of(request)
    bucket = _over_limit(request)
    denied = _forbidden(request, request.state.role) if request.url.path.startswith("/api/") else None
    if bucket:
        resp = JSONResponse({"detail": "Too many requests in the last few minutes. Please wait a little and try again."}, status_code=429)
    elif denied:
        resp = JSONResponse({"detail": denied}, status_code=403)
    else:
        try:
            resp = await call_next(request)
        except Exception:
            ref = f"ERR-{secrets.token_hex(4).upper()}"
            log.exception("unhandled error", extra={"fields": {"rid": rid, "ref": ref, "path": request.url.path}})
            resp = JSONResponse({"detail": f"Something went wrong on our side. Reference {ref}."}, status_code=500)
    resp.headers["X-Request-ID"] = rid
    if request.url.path.startswith("/api/"):
        log.info("request", extra={"fields": {"rid": rid, "role": request.state.role, "method": request.method, "path": request.url.path,
                                              "status": resp.status_code, "ms": round((time.time() - t0) * 1000)}})
    return resp


def seed_ocr_cache(seed, cache) -> None:
    """A fresh deploy has no OCR results yet; start from the ones read when the image was built."""
    if seed and seed.exists() and not cache.exists():
        shutil.copyfile(seed, cache)


@app.on_event("startup")
def startup():
    seed_ocr_cache(OCR_SEED, OCR_CACHE)
    store.init()  # waits for the database if it is still starting, then applies migrations
    if not store.row("SELECT id FROM cases LIMIT 1"):
        service.reset_demo(seed=True)
    service.ensure_workers()  # also picks up runs a previous process left unfinished
    # Pre-read the demo cases' documents so a live demo never waits on first-time OCR.
    threading.Thread(target=service.warm_ocr_cache, daemon=True).start()
    evaluation.startup()


@app.on_event("shutdown")
def shutdown():
    service.stop_workers()
    store.close()


_tesseract: dict = {}


def _tesseract_version() -> str | None:
    if "v" not in _tesseract:
        try:
            import pytesseract
            _tesseract["v"] = str(pytesseract.get_tesseract_version())
        except Exception:
            _tesseract["v"] = None
    return _tesseract["v"]


@app.get("/api/health")
def health():
    """For the host's health check: 200 when the app can do its job, 503 (with what is wrong) when it can't."""
    out: dict = {"uptime_s": round(time.time() - STARTED), "database": store.backend()}
    problems = []
    try:
        store.row("SELECT 1 AS ok")
        out["schema_version"] = store.schema_version()
        out["queued_runs"] = store.row("SELECT COUNT(*) AS n FROM runs WHERE state='running' AND claimed_by IS NULL")["n"]
        out["running_runs"] = store.row("SELECT COUNT(*) AS n FROM runs WHERE state='running' AND claimed_by IS NOT NULL")["n"]
    except Exception as e:
        problems.append(f"database: {type(e).__name__}")
    out["workers"] = service.workers_alive()
    if out["workers"] < 1:
        problems.append("no run workers")
    out["registries"] = registry.breaker_states()  # an open breaker is reported, not fatal: cases wait, nothing is approved
    out["ocr"] = _tesseract_version()
    if not out["ocr"]:
        problems.append("tesseract missing")
    out["status"] = "ok" if not problems else "degraded"
    out["problems"] = problems
    return JSONResponse(out, status_code=200 if not problems else 503)


# ---------------------------------------------------------------------------------------- session
class SessionReq(BaseModel):
    role: str


@app.get("/api/session")
def session_get(request: Request):
    return {"role": request.state.role}


@app.post("/api/session")
def session_set(req: SessionReq, request: Request):
    if req.role not in ROLES:
        raise HTTPException(400, "Unknown role")
    resp = JSONResponse({"role": req.role})
    https = request.headers.get("x-forwarded-proto", request.url.scheme) == "https"
    resp.set_cookie(COOKIE, _sign(req.role), max_age=30 * 24 * 3600, httponly=True, samesite="lax", secure=https, path="/")
    return resp


# ---------------------------------------------------------------------------------------- reference
@app.get("/api/meta")
def meta():
    p = registry.policy()
    return {"buyer": p["buyer"], "stages": [{"n": n, "name": nm, "blurb": b} for n, nm, b in pipeline.STAGES],
            "policy_version": service.POLICY_VERSION, "actors": service.ACTORS, "database": store.backend(),
            "states": sorted(GST_STATE_CODES.values()), "required_documents": p["required_documents"]}


@app.get("/api/samples")
def samples():
    return service.samples()


# ---------------------------------------------------------------------------------------- runs
class RunReq(BaseModel):
    sample: str
    live: bool = True


@app.post("/api/runs")
def start_run(req: RunReq):
    if not re.fullmatch(r"V\d{2,3}", req.sample) or not (service.DATA_DIR / "submissions" / req.sample / "submission.json").exists():
        raise HTTPException(404, "Unknown sample")
    return service.start_sample(req.sample, live=req.live)


@app.post("/api/runs/waiting")
def run_waiting():
    """Runs, live, every sample vendor that has not been run since the last reset."""
    return {"started": service.run_waiting()}


@app.get("/api/runs/{run_id}/verify")
def run_verify(run_id: str):
    """Recompute the run's hash chain: proof that its audit trail has not been edited since it was written."""
    if not store.row("SELECT id FROM runs WHERE id=?", run_id):
        raise HTTPException(404, "Unknown run")
    return store.verify_events(run_id)


@app.get("/api/runs/{run_id}/events")
async def run_events(run_id: str, request: Request, after: int = 0):
    if not store.row("SELECT id FROM runs WHERE id=?", run_id):
        raise HTTPException(404, "Unknown run")

    async def gen():
        seq = after
        idle = 0
        while True:
            if await request.is_disconnected():
                return
            evs = await asyncio.to_thread(store.events_after, run_id, seq)  # never block the event loop on the database
            for e in evs:
                seq = e["seq"]
                yield f"id: {seq}\nevent: {e['type']}\ndata: {json.dumps({**e['payload'], '_seq': seq, '_ts': e['ts']})}\n\n"
                if e["type"] in ("done", "error"):
                    return
            idle = 0 if evs else idle + 1
            if idle and idle % 100 == 0:
                yield ": keep-alive\n\n"
            await asyncio.sleep(0.12)

    return StreamingResponse(gen(), media_type="text/event-stream",
                             headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})


# ---------------------------------------------------------------------------------------- cases
@app.get("/api/cases")
def cases():
    return service.list_cases()


@app.get("/api/cases/{case_id}")
def case(case_id: str):
    d = service.case_detail(case_id)
    if not d:
        raise HTTPException(404, "Unknown case")
    return d


@app.get("/api/cases/{case_id}/export")
def case_export(case_id: str):
    """The whole case as one file for an auditor: every version, run, finding, message and review, plus the policy
    the decision was made under."""
    d = service.case_detail(case_id)
    if not d:
        raise HTTPException(404, "Unknown case")
    body = {"exported_at": time.strftime("%Y-%m-%dT%H:%M:%S%z"), "generated_by": "Vetted", "policy_version": service.POLICY_VERSION,
            "policy": registry.policy(), **d}
    return JSONResponse(body, headers={"Content-Disposition": f'attachment; filename="{case_id}-case-file.json"'})


@app.get("/api/cases/{case_id}/v/{version}/doc/{dtype}")
def case_doc(case_id: str, version: int, dtype: str):
    p = service.doc_path(case_id, version, dtype)
    if not p or not p.exists():
        raise HTTPException(404, "No such document")
    if p.suffix.lower() == ".pdf":
        import pymupdf
        pix = pymupdf.open(p)[0].get_pixmap(dpi=110)
        from fastapi import Response
        return Response(pix.tobytes("png"), media_type="image/png")
    return FileResponse(p)


class ReviewReq(BaseModel):
    action: str
    actor: str = ""  # optional; if given it must match the session
    note: str = ""


@app.post("/api/cases/{case_id}/review")
def case_review(case_id: str, req: ReviewReq, request: Request):
    actor = request.state.role  # the session decides who is acting; a request can't claim to be someone else
    if req.actor and req.actor != actor:
        raise HTTPException(403, f"You are acting as the {service.ACTORS.get(actor, actor)}. Switch view to act as someone else.")
    try:
        return service.review(case_id, req.action, actor, req.note)
    except ValueError as e:
        raise HTTPException(400, str(e))


@app.get("/api/metrics")
def metrics():
    return service.metrics()


@app.get("/api/vendor-master")
def vendor_master():
    """The vendor master, each row re-checked against the registries today."""
    rows = list(reversed(registry.vendor_master()))
    return [{**r, "alerts": a} for r, a in zip(rows, registry.health_many(rows))]


@app.get("/api/vendor-inbox")
def vendor_inbox():
    """What each vendor can see: only messages sent to them, never internal findings."""
    out = []
    for c in store.rows("SELECT * FROM cases WHERE status NOT IN ('running','error') ORDER BY updated_at DESC"):
        msg = store.row("SELECT subject, body, ts, version FROM messages WHERE case_id=? AND audience='vendor' ORDER BY id DESC LIMIT 1", c["id"])
        link = store.row("SELECT token, used_at FROM fix_links WHERE case_id=? ORDER BY created_at DESC LIMIT 1", c["id"])
        held = c["status"] == "rejected" and c["review_state"] != "confirmed"
        if c["status"] == "approved":
            state = "Approved"
        elif c["status"] == "rejected" and not held:
            state = "Not approved"
        elif c["status"] == "pending" and c["lane"] == "vendor" and link and not link["used_at"]:
            state = "Action needed"
        else:
            state = "Under review"
        ver = store.row("SELECT submission FROM versions WHERE case_id=? ORDER BY version DESC LIMIT 1", c["id"])
        sub = json.loads(ver["submission"]) if ver else {}
        out.append({"case_id": c["id"], "vendor": c["vendor_name"], "contact": (sub.get("contact") or {}).get("name"),
                    "email": service.recipient(sub) if sub else None, "state": state,
                    "message": None if (held or not msg) else msg,
                    "token": link["token"] if state == "Action needed" else None})
    return out


@app.get("/api/evaluation")
def evaluation_status():
    return evaluation.status()


@app.post("/api/evaluation/run")
def evaluation_run():
    return evaluation.start()


@app.post("/api/demo/reset")
def demo_reset():
    service.reset_demo(seed=True)
    return {"ok": True}


# ---------------------------------------------------------------------------------------- vendor fix link
@app.get("/api/fix/{token}")
def fix_view(token: str):
    v = service.fix_view(token)
    if not v:
        raise HTTPException(404, "This link is not valid")
    return v


# The whole request, checked before anything is read: every file slot at the per-file limit, plus the form.
FIX_MAX_REQUEST = service.UPLOAD_MAX_FILES * service.UPLOAD_MAX_BYTES + 1024 * 1024


@app.post("/api/fix/{token}")
async def fix_submit(token: str, request: Request):
    try:
        size = int(request.headers.get("content-length") or 0)
    except ValueError:
        raise HTTPException(400, "Bad request")
    if size > FIX_MAX_REQUEST:
        raise HTTPException(413, "That upload is too large. Each file can be up to 10 MB.")
    try:
        form = await request.form(max_files=service.UPLOAD_MAX_FILES + 1, max_fields=40)
    except Exception:
        raise HTTPException(400, "The upload could not be read. Please try again with fewer or smaller files.")
    files, fields, use_sample = {}, {}, form.get("use_sample") == "true"
    for k, val in form.multi_items():
        if hasattr(val, "filename") and val.filename:
            files[k] = (val.filename, await val.read())
        elif k.startswith(("vendor.", "bank.")):
            fields[k] = val
    try:
        return service.submit_fix(token, files, use_sample=use_sample, fields=fields)
    except ValueError as e:
        raise HTTPException(400, str(e))


# ---------------------------------------------------------------------------------------- new applications
@app.get("/api/test-companies")
def test_companies():
    return service.test_companies()


@app.get("/api/test-companies/{key}/doc/{dtype}")
def test_company_doc(key: str, dtype: str):
    p = service.test_company_doc(key, dtype)
    if not p or not p.exists():
        raise HTTPException(404, "No such document")
    return FileResponse(p, filename=f"{key}-{p.name}")


@app.post("/api/applications")
async def apply(request: Request):
    try:
        size = int(request.headers.get("content-length") or 0)
    except ValueError:
        raise HTTPException(400, "Bad request")
    if size > FIX_MAX_REQUEST:
        raise HTTPException(413, "That upload is too large. Each file can be up to 10 MB.")
    try:
        form = await request.form(max_files=service.UPLOAD_MAX_FILES + 1, max_fields=40)
    except Exception:
        raise HTTPException(400, "The application could not be read. Please try again with fewer or smaller files.")
    files, fields = {}, None
    for k, val in form.multi_items():
        if hasattr(val, "filename") and val.filename:
            files[k] = (val.filename, await val.read())
    try:
        fields = json.loads(form.get("form") or "{}")
    except (TypeError, json.JSONDecodeError):
        raise HTTPException(400, "The application form could not be read.")
    use = [d for d in (form.get("use_test_docs") or "").split(",") if d]
    try:
        return service.create_application(fields, files, test_company=form.get("test_company") or None,
                                          use_test_docs=use, visitor=_visitor(request))
    except ValueError as e:
        raise HTTPException(400, str(e))
    except PermissionError as e:
        raise HTTPException(429, str(e))


# ---------------------------------------------------------------------------------------- frontend
if (WEB_DIST / "assets").exists():
    app.mount("/assets", StaticFiles(directory=WEB_DIST / "assets"), name="assets")


@app.get("/{path:path}")
def spa(path: str):
    """The built frontend. A file is served only from inside the build folder: "../" in any spelling must never
    reach the rest of the server (the data, the database, the environment). Every other path is the app itself."""
    root = WEB_DIST.resolve()
    if path.startswith("api/"):
        raise HTTPException(404, "Not Found")
    f = (root / path).resolve()
    if path and f.is_relative_to(root) and f.is_file():
        return FileResponse(f)
    index = root / "index.html"
    if not index.is_file():
        raise HTTPException(404, "The frontend is not built")
    return FileResponse(index)
