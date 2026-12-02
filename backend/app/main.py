import asyncio
import json
import logging
import re
import shutil

from fastapi import FastAPI, File, Form, HTTPException, Request, UploadFile
from fastapi.responses import FileResponse, JSONResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from . import pipeline, registry, service, store
from .config import OCR_CACHE, OCR_SEED, WEB_DIST

logging.basicConfig(level=logging.INFO)
app = FastAPI(title="Vetted · vendor onboarding")


def seed_ocr_cache(seed, cache) -> None:
    """A fresh deploy has no OCR results yet; start from the ones read when the image was built."""
    if seed and seed.exists() and not cache.exists():
        shutil.copyfile(seed, cache)


@app.on_event("startup")
def startup():
    seed_ocr_cache(OCR_SEED, OCR_CACHE)
    store.init()
    if not store.row("SELECT id FROM cases LIMIT 1"):
        service.reset_demo(seed=True)
    # Pre-read the demo cases' documents so a live demo never waits on first-time OCR.
    import threading
    threading.Thread(target=service.warm_ocr_cache, daemon=True).start()


# ---------------------------------------------------------------------------------------- reference
@app.get("/api/meta")
def meta():
    p = registry.policy()
    return {"buyer": p["buyer"], "stages": [{"n": n, "name": nm, "blurb": b} for n, nm, b in pipeline.STAGES],
            "policy_version": service.POLICY_VERSION, "actors": service.ACTORS}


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
            evs = store.events_after(run_id, seq)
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
    actor: str
    note: str = ""


@app.post("/api/cases/{case_id}/review")
def case_review(case_id: str, req: ReviewReq):
    try:
        return service.review(case_id, req.action, req.actor, req.note)
    except ValueError as e:
        raise HTTPException(400, str(e))


@app.get("/api/metrics")
def metrics():
    return service.metrics()


@app.get("/api/vendor-master")
def vendor_master():
    """The vendor master, each row re-checked against the registries today."""
    return [{**r, "alerts": registry.health(r)} for r in reversed(registry.vendor_master())]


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


@app.post("/api/fix/{token}")
async def fix_submit(token: str, request: Request):
    form = await request.form()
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


# ---------------------------------------------------------------------------------------- frontend
if WEB_DIST.exists():
    app.mount("/assets", StaticFiles(directory=WEB_DIST / "assets"), name="assets")

    @app.get("/{path:path}")
    def spa(path: str):
        f = WEB_DIST / path
        if path and f.is_file():
            return FileResponse(f)
        return FileResponse(WEB_DIST / "index.html")
