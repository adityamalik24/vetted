"""Runs cases end to end: creates versions and runs, streams events to the log, performs stage 9
(record, message, route), and applies two-person review actions."""
from __future__ import annotations

import csv
import json
import secrets
import shutil
import statistics
import threading
import time
import traceback
from pathlib import Path

from . import messages, pipeline, registry, store
from .config import DATA_DIR, LIVE_STEP_DELAY, MANUAL_MINUTES_PER_VENDOR, UPLOAD_DIR

POLICY_VERSION = 1
DEMO_LIVE = ["V01", "V03", "V04", "V06", "V07", "V33", "V37"]   # left un-run after a reset, to run live in the demo
HUMAN_MINUTES = {"review": 4, "confirm": 1}         # assumed reviewer effort, stated on the dashboard


# ------------------------------------------------------------------------------------------ samples
def samples() -> list[dict]:
    out: list[dict] = []
    with open(DATA_DIR / "submissions/index.csv", newline="") as f:
        for r in csv.DictReader(f):
            if "resubmission" in r["folder"]:
                continue
            key = r["submission_id"].replace("SUB-", "")
            sub = json.loads((DATA_DIR / r["folder"] / "submission.json").read_text())
            case = store.row("SELECT status, lane, primary_reason FROM cases WHERE id=?", key)
            req = sub.get("request") or {}
            out.append({"key": key, "submission_id": r["submission_id"], "vendor": r["vendor"], "constitution": r["constitution"],
                        "documents": [d["type"] for d in sub["documents"]], "msme": sub["vendor"]["msme_declared"],
                        "folder": r["folder"], "case": case, "demo": key in DEMO_LIVE,
                        "request": {"type": req["type"], "vendor_id": req.get("vendor_id")} if req.get("type") else None})
    return out


def _sample_folder(key: str) -> Path:
    return DATA_DIR / "submissions" / key


# ------------------------------------------------------------------------------------------ runs
def start_sample(key: str, live: bool = True) -> dict:
    folder = _sample_folder(key)
    sub = json.loads((folder / "submission.json").read_text())
    with store.tx() as c:
        for t in ("versions", "messages", "reviews", "fix_links"):
            c.execute(f"DELETE FROM {t} WHERE case_id=?", (key,))
        c.execute("DELETE FROM events WHERE run_id IN (SELECT id FROM runs WHERE case_id=?)", (key,))
        c.execute("DELETE FROM runs WHERE case_id=?", (key,))
        c.execute("DELETE FROM cases WHERE id=?", (key,))
        now = time.time()
        c.execute("INSERT INTO cases (id, submission_id, vendor_name, constitution, source, status, current_version, created_at, updated_at) "
                  "VALUES (?,?,?,?,?,?,?,?,?)", (key, sub["submission_id"], sub["vendor"]["legal_name"], sub["vendor"]["constitution"],
                                                 "sample", "running", 1, now, now))
        c.execute("INSERT INTO versions VALUES (?,?,?,?,?,?)", (key, 1, sub.get("submitted_at"), str(folder), json.dumps(sub), "[]"))
    registry.remove_case(key)
    return _start_run(key, 1, live)


def run_waiting(live: bool = True) -> list[str]:
    """Starts every sample that has not been run yet, a moment apart so the dashboard shows them land one by one."""
    keys = [s["key"] for s in samples() if not s["case"]]

    def go():
        for k in keys:
            start_sample(k, live=live)
            time.sleep(0.6)

    threading.Thread(target=go, daemon=True).start()
    return keys


def _start_run(case_id: str, version: int, live: bool) -> dict:
    run_id = f"R-{case_id}-v{version}-{secrets.token_hex(3)}"
    with store.tx() as c:
        c.execute("INSERT INTO runs (id, case_id, version, mode, state, started_at, policy_version) VALUES (?,?,?,?,?,?,?)",
                  (run_id, case_id, version, "live" if live else "fast", "running", time.time(), POLICY_VERSION))
        c.execute("UPDATE cases SET status='running', current_version=?, updated_at=? WHERE id=?", (version, time.time(), case_id))
    t = threading.Thread(target=_execute, args=(run_id, case_id, version, live), daemon=True)
    t.start()
    if not live:
        t.join()
    return {"run_id": run_id, "case_id": case_id, "version": version}


def _execute(run_id: str, case_id: str, version: int, live: bool):
    t0 = time.time()
    emit = lambda typ, payload: store.add_event(run_id, typ, payload)  # noqa: E731
    try:
        ver = store.row("SELECT * FROM versions WHERE case_id=? AND version=?", case_id, version)
        sub = {**json.loads(ver["submission"]), "case_id": case_id}
        base = Path(ver["base_dir"])
        emit("start", {"case_id": case_id, "version": version, "vendor": sub["vendor"]["legal_name"],
                       "stages": [{"n": n, "name": nm, "blurb": b} for n, nm, b in pipeline.STAGES],
                       "policy_version": POLICY_VERSION, "changed": json.loads(ver["changed"] or "[]")})
        prior = None
        if version > 1:
            prev = store.row("SELECT result FROM runs WHERE case_id=? AND version=? AND state='done' ORDER BY started_at DESC LIMIT 1",
                             case_id, version - 1)
            if prev:
                pres = json.loads(prev["result"])
                prior = {"findings": {f["id"]: f for f in pres["findings"]}, "changed": set(json.loads(ver["changed"])),
                         "reads": pres.get("reads", {})}
        res = pipeline.run(sub, base, registry.policy(), emit, delay=LIVE_STEP_DELAY if live else 0.0, prior=prior)
        d = res["decision"]
        _act(run_id, case_id, version, sub, d, res, emit, live)
        dur = int((time.time() - t0) * 1000)
        with store.tx() as c:
            c.execute("UPDATE runs SET state='done', finished_at=?, duration_ms=?, decision=?, result=? WHERE id=?",
                      (time.time(), dur, json.dumps(d), json.dumps(res), run_id))
            c.execute("UPDATE cases SET status=?, lane=?, primary_reason=?, owner=?, review_state=?, updated_at=?, vendor_id=? WHERE id=?",
                      (d["status"], d["lane"], d["primary_reason"], d["owner"],
                       "awaiting_checker" if d["status"] == "rejected" else ("awaiting_owner" if d["lane"] == "internal" else None),
                       time.time(), d.get("vendor_id"), case_id))
        emit("done", {"decision": d, "duration_ms": dur})
    except Exception as e:
        traceback.print_exc()
        with store.tx() as c:
            c.execute("UPDATE runs SET state='error', finished_at=? WHERE id=?", (time.time(), run_id))
            c.execute("UPDATE cases SET status='error' WHERE id=?", (case_id,))
        emit("error", {"message": str(e)})


def _act_finding(fid, title, detail, result="pass", evidence=None):
    return {"id": fid, "stage": 9, "title": title, "result": result, "outcome": None, "code": None, "detail": detail,
            "evidence": evidence or [], "ask": None, "owner": None, "question": None, "doc": None, "reused": False}


def _act(run_id, case_id, version, sub, d, res, emit, live):
    emit("stage", {"n": 9, "name": "Act", "state": "running"})
    pause = (lambda: time.sleep(LIVE_STEP_DELAY)) if live else (lambda: None)
    acts = []
    fix_url = None
    if d["status"] == "approved":
        vid = _next_vendor_id()
        v, b = sub["vendor"], sub["bank"]
        registry.add_vendor({"vendor_id": vid, "legal_name": v["legal_name"], "constitution": v["constitution"], "pan": v["pan"],
                             "gstin": v["gstin"], "bank_account_number": b["account_number"], "ifsc": b["ifsc"],
                             "contact_name": sub["contact"]["name"], "contact_email": sub["contact"]["email"],
                             "msme_type": d["msme_type"] or "", "status": "Active", "onboarded_on": time.strftime("%Y-%m-%d"),
                             "payment_terms_days": d["payment_terms_days"], "bank_locked": True, "source_case": case_id})
        d["vendor_id"] = vid
        acts.append(_act_finding("act.record", "Written to the vendor master",
                                 f"{vid} created with bank details locked; payment terms {d['payment_terms_days']} days"
                                 + (f" (MSME {d['msme_type']}: legal cap of 45 days)" if d["msme_type"] in pipeline.MSME_45_DAY
                                    else f" (MSME {d['msme_type']}: outside the 45-day rule)" if d["msme_type"] else ""),
                                 evidence=[{"label": "Vendor ID", "value": vid}, {"label": "Payment terms", "value": f"{d['payment_terms_days']} days"},
                                           {"label": "Bank change", "value": "Locked: changes need out-of-band verification"}]))
    elif d["lane"] == "vendor":
        token = secrets.token_urlsafe(8)
        with store.tx() as c:
            c.execute("INSERT INTO fix_links VALUES (?,?,?,?,NULL)", (token, case_id, version, time.time()))
        fix_url = f"/fix/{token}"
        d["fix_token"] = token
        n = len(d["vendor_asks"])
        acts.append(_act_finding("act.fixlink", "Fix link sent to the vendor",
                                 f"{n} question{'s' if n != 1 else ''}, one per item; the vendor sees nothing else",
                                 evidence=[{"label": "Link", "value": fix_url}]))
    elif d["lane"] == "internal":
        change = (sub.get("request") or {}).get("type") == "bank_change"
        told = "We'll confirm by phone on the number on file; payments stay on the current account" if change else "Under review (no details)"
        acts.append(_act_finding("act.route", f"Routed to {d['owner']}", d["owner_question"] or "",
                                 evidence=[{"label": "Owner", "value": d["owner"]}, {"label": "Vendor told", "value": told}]))
    else:
        acts.append(_act_finding("act.route", "Rejection waits for a second person",
                                 f"{d['owner'] or 'Compliance'} must confirm before the vendor is told. {d['owner_question'] or ''}",
                                 result="warn", evidence=[{"label": "Owner", "value": d["owner"] or "Compliance"}]))
    for f in acts:
        emit("check", f)
        pause()
    subj, body = messages.vendor_template(sub, d, fix_url)
    subj, body, source = messages.polish(subj, body, must_keep=messages.facts(d, fix_url))
    with store.tx() as c:
        c.execute("INSERT INTO messages (case_id, version, audience, subject, body, source, ts) VALUES (?,?,?,?,?,?,?)",
                  (case_id, version, "vendor", subj, body, source, time.time()))
    held = d["status"] == "rejected"
    f = _act_finding("act.message", "Vendor message drafted" + (" (held until confirmed)" if held else ""),
                     f"Written by {'Gemini from the reason codes' if source == 'gemini' else 'template from the reason codes'}; "
                     "registry values are never shown to the vendor", evidence=[{"label": "Subject", "value": subj}])
    emit("check", f)
    acts.append(f)
    pause()
    n_events = store.row("SELECT COUNT(*) n FROM events WHERE run_id=?", run_id)["n"]
    f = _act_finding("act.audit", "Audit trail saved", f"{n_events + 1} events logged with policy v{POLICY_VERSION}; the case can be replayed")
    emit("check", f)
    acts.append(f)
    res["findings"].extend(acts)
    emit("stage", {"n": 9, "name": "Act", "state": "pass" if d["status"] == "approved" else "warn"})


def _next_vendor_id() -> str:
    nums = [int(r["vendor_id"].split("-")[1]) for r in registry.vendor_master() if r.get("vendor_id", "").startswith("VND-")]
    return f"VND-{(max(nums) if nums else 0) + 1:04d}"


# ------------------------------------------------------------------------------------------ fix links
def fix_view(token: str) -> dict | None:
    link = store.row("SELECT * FROM fix_links WHERE token=?", token)
    if not link:
        return None
    case = store.row("SELECT * FROM cases WHERE id=?", link["case_id"])
    run = store.row("SELECT decision FROM runs WHERE case_id=? AND version=? AND state='done' ORDER BY started_at DESC LIMIT 1",
                    link["case_id"], link["version"])
    d = json.loads(run["decision"]) if run else {}
    ver = store.row("SELECT submission FROM versions WHERE case_id=? AND version=?", link["case_id"], link["version"])
    sub = json.loads(ver["submission"])
    has_sample = (_sample_folder(link["case_id"]) / "resubmission").exists()
    return {"token": token, "used": bool(link["used_at"]), "vendor": sub["vendor"].get("trade_name") or sub["vendor"]["legal_name"],
            "contact": sub["contact"]["name"], "asks": d.get("vendor_asks", []), "case_id": link["case_id"],
            "version": link["version"], "sample_fix": has_sample}


UPLOAD_TYPES = {".pdf", ".png", ".jpg", ".jpeg"}
UPLOAD_MAX_BYTES = 10 * 1024 * 1024
UPLOAD_MAX_FILES = 6           # one per document slot
UPLOAD_MAX_PIXELS = 40_000_000  # a 10 MB file can still decode to a huge image; a phone photo is ~12 MP
UPLOAD_MAX_PAGE_PT = 3500      # PDF page side in points (A0 is 2384 x 3370)
MAGIC = {".pdf": (b"%PDF-",), ".png": (b"\x89PNG\r\n\x1a\n",), ".jpg": (b"\xff\xd8\xff",), ".jpeg": (b"\xff\xd8\xff",)}


def upload_problem(fname: str, data: bytes) -> str | None:
    """Why an uploaded file can't be accepted, or None. The name's extension, the file's first bytes and the
    file itself must all agree that it is a PDF, PNG or JPEG that opens, and it must be a sensible size."""
    ext = Path(fname).suffix.lower()
    if ext not in UPLOAD_TYPES:
        return "Please upload a PDF, JPG or PNG file."
    if not data or len(data) > UPLOAD_MAX_BYTES:
        return "Files must be between 1 byte and 10 MB."
    if not data.startswith(MAGIC[ext]):
        return f"{Path(fname).name} isn't a real {ext[1:].upper()} file. Please upload the document itself."
    try:
        if ext == ".pdf":
            import pymupdf
            with pymupdf.open(stream=data, filetype="pdf") as doc:
                if doc.page_count < 1 or doc.needs_pass:
                    return f"{Path(fname).name} has no readable pages (or is password-protected)."
                r = doc[0].rect
                if max(r.width, r.height) > UPLOAD_MAX_PAGE_PT:
                    return f"{Path(fname).name} has an unusually large page. Please upload a normal A4 scan."
        else:
            from io import BytesIO
            from PIL import Image
            with Image.open(BytesIO(data)) as im:
                if im.width * im.height > UPLOAD_MAX_PIXELS:
                    return f"{Path(fname).name} is too large an image. Please upload a smaller scan or photo."
                im.verify()
    except Exception:
        return f"{Path(fname).name} could not be opened. It may be damaged; please upload it again."
    return None
EDITABLE_FIELDS = {"vendor.legal_name", "vendor.trade_name", "vendor.pan", "vendor.gstin", "vendor.cin", "vendor.llpin",
                   "vendor.msme_number", "bank.account_holder_name", "bank.account_number", "bank.ifsc"}


def submit_fix(token: str, files: dict[str, tuple[str, bytes]], use_sample: bool = False, fields: dict | None = None) -> dict:
    link = store.row("SELECT * FROM fix_links WHERE token=?", token)
    if not link or link["used_at"]:
        raise ValueError("This link has already been used or does not exist.")
    # The fix link is the one public surface: accept only known document slots, real document files and known fields.
    from .docreader import DOC_LABELS
    if len(files) > UPLOAD_MAX_FILES:
        raise ValueError(f"Please send at most {UPLOAD_MAX_FILES} files.")
    for dtype, (fname, data) in files.items():
        if dtype not in DOC_LABELS:
            raise ValueError(f"Unknown document type: {dtype}")
        problem = upload_problem(fname, data)
        if problem:
            raise ValueError(problem)
    for path in (fields or {}):
        if path not in EDITABLE_FIELDS:
            raise ValueError(f"Unknown field: {path}")
    case_id, old_v = link["case_id"], link["version"]
    old = store.row("SELECT * FROM versions WHERE case_id=? AND version=?", case_id, old_v)
    old_sub, old_base = json.loads(old["submission"]), Path(old["base_dir"])
    new_v = old_v + 1
    if use_sample:
        base = _sample_folder(case_id) / "resubmission"
        new_sub = json.loads((base / "submission.json").read_text())
    else:
        base = UPLOAD_DIR / case_id / f"v{new_v}"
        if base.exists():
            shutil.rmtree(base)
        base.mkdir(parents=True)
        new_sub = json.loads(json.dumps(old_sub))
        new_sub["version"] = new_v
        new_sub["submitted_at"] = time.strftime("%Y-%m-%dT%H:%M:%S")
        docs = {d["type"]: str((old_base / d["file"]).resolve()) for d in old_sub["documents"]}
        for dtype, (fname, data) in files.items():
            ext = Path(fname).suffix.lower() or ".png"
            p = base / f"{dtype}{ext}"
            p.write_bytes(data)
            docs[dtype] = str(p)
        new_sub["documents"] = [{"type": t, "file": f} for t, f in docs.items()]
        for path, val in (fields or {}).items():
            sect, key = path.split(".", 1)
            if val:
                new_sub[sect][key] = val
    changed = pipeline.changed_inputs(old_sub, new_sub, old_base, base)
    with store.tx() as c:
        c.execute("INSERT OR REPLACE INTO versions VALUES (?,?,?,?,?,?)",
                  (case_id, new_v, new_sub.get("submitted_at"), str(base), json.dumps(new_sub), json.dumps(sorted(changed))))
        c.execute("UPDATE fix_links SET used_at=? WHERE token=?", (time.time(), token))
    return _start_run(case_id, new_v, live=True)


# ------------------------------------------------------------------------------------------ reviews
ACTORS = {"analyst": "Procurement analyst", "lead": "Finance lead"}
# A person deciding against, or instead of, the rules writes down why. Confirming someone else's proposal needs no
# new reason: the proposer's is already on the case.
NEEDS_REASON = {"propose_approve", "propose_reject", "decline"}
MIN_REASON = 10


def review(case_id: str, action: str, actor: str, note: str = "") -> dict:
    case = store.row("SELECT * FROM cases WHERE id=?", case_id)
    if not case:
        raise ValueError("No such case")
    note = (note or "").strip()
    if action in NEEDS_REASON and len(note) < MIN_REASON:
        raise ValueError(f"Write the reason for this decision (at least {MIN_REASON} characters). It is saved with the case.")
    last = store.row("SELECT * FROM reviews WHERE case_id=? ORDER BY id DESC LIMIT 1", case_id)
    state = case["review_state"]
    new_status, new_state = case["status"], state
    if action in ("propose_approve", "propose_reject"):
        if state not in ("awaiting_owner",):
            raise ValueError("Nothing to propose on this case")
        new_state = "proposed_approve" if action == "propose_approve" else "proposed_reject"
    elif action in ("confirm", "decline"):
        if state not in ("proposed_approve", "proposed_reject", "awaiting_checker"):
            raise ValueError("Nothing to confirm on this case")
        maker = last["actor"] if last else "system"
        if state != "awaiting_checker" and maker == actor:
            raise ValueError("Maker-checker: the person who proposed this cannot also confirm it")
        if action == "decline":
            new_state = "awaiting_owner"
            if state == "awaiting_checker":
                new_status = "pending"
        else:
            new_state = "confirmed"
            if state == "proposed_approve":
                new_status = "approved"
                _approve_after_review(case_id)
            elif state == "proposed_reject":
                new_status = "rejected"
    else:
        raise ValueError("Unknown action")
    with store.tx() as c:
        c.execute("INSERT INTO reviews (case_id, action, actor, note, ts) VALUES (?,?,?,?,?)", (case_id, action, actor, note, time.time()))
        c.execute("UPDATE cases SET status=?, review_state=?, updated_at=? WHERE id=?", (new_status, new_state, time.time(), case_id))
    return store.row("SELECT * FROM cases WHERE id=?", case_id)


def _approve_after_review(case_id: str):
    ver = store.row("SELECT * FROM versions WHERE case_id=? ORDER BY version DESC LIMIT 1", case_id)
    sub = json.loads(ver["submission"])
    v, b = sub["vendor"], sub["bank"]
    req = sub.get("request") or {}
    if req.get("type") == "bank_change":  # two people approved: the existing vendor's account changes, nothing new is created
        registry.change_vendor_bank(req["vendor_id"], b["account_number"], b["ifsc"], time.strftime("%Y-%m-%d"), case_id)
        with store.tx() as c:
            c.execute("UPDATE cases SET vendor_id=? WHERE id=?", (req["vendor_id"], case_id))
        return
    vid = _next_vendor_id()
    registry.add_vendor({"vendor_id": vid, "legal_name": v["legal_name"], "constitution": v["constitution"], "pan": v["pan"],
                         "gstin": v["gstin"], "bank_account_number": b["account_number"], "ifsc": b["ifsc"],
                         "contact_name": sub["contact"]["name"], "contact_email": sub["contact"]["email"], "msme_type": "",
                         "status": "Active", "onboarded_on": time.strftime("%Y-%m-%d"), "payment_terms_days": pipeline.STANDARD_PAYMENT_DAYS,
                         "bank_locked": True, "source_case": case_id, "approved_by_review": True})
    with store.tx() as c:
        c.execute("UPDATE cases SET vendor_id=? WHERE id=?", (vid, case_id))


# ------------------------------------------------------------------------------------------ views
def case_detail(case_id: str) -> dict | None:
    case = store.row("SELECT * FROM cases WHERE id=?", case_id)
    if not case:
        return None
    versions = store.rows("SELECT case_id, version, submitted_at, base_dir, submission, changed FROM versions WHERE case_id=? ORDER BY version", case_id)
    for v in versions:
        v["submission"] = json.loads(v["submission"])
        v["changed"] = json.loads(v["changed"] or "[]")
        v.pop("base_dir")
    runs = store.rows("SELECT id, version, mode, state, started_at, finished_at, duration_ms, policy_version, decision, result FROM runs "
                      "WHERE case_id=? ORDER BY started_at", case_id)
    for r in runs:
        r["decision"] = json.loads(r["decision"]) if r["decision"] else None
        r["result"] = json.loads(r["result"]) if r["result"] else None
    msgs = store.rows("SELECT * FROM messages WHERE case_id=? ORDER BY id", case_id)
    to = recipient(versions[-1]["submission"]) if versions else None
    for m in msgs:
        m["to"] = to
    revs = store.rows("SELECT * FROM reviews WHERE case_id=? ORDER BY id", case_id)
    link = store.row("SELECT token, used_at FROM fix_links WHERE case_id=? ORDER BY created_at DESC LIMIT 1", case_id)
    return {"case": case, "versions": versions, "runs": runs, "messages": msgs, "reviews": revs, "fix_link": link}


def recipient(sub: dict) -> str | None:
    """Who a vendor message goes to. A bank-change reply goes to the email already on file, never to the
    address the request came from: that address may be the fraudster's."""
    req = sub.get("request") or {}
    if req.get("type") == "bank_change":
        row = next((r for r in registry.vendor_master() if r["vendor_id"] == req.get("vendor_id")), None)
        if row:
            return row.get("contact_email")
    return (sub.get("contact") or {}).get("email")


def doc_path(case_id: str, version: int, dtype: str) -> Path | None:
    ver = store.row("SELECT * FROM versions WHERE case_id=? AND version=?", case_id, version)
    if not ver:
        return None
    sub = json.loads(ver["submission"])
    for d in sub["documents"]:
        if d["type"] == dtype:
            return (Path(ver["base_dir"]) / d["file"]).resolve()
    return None


def list_cases() -> list[dict]:
    cases = store.rows("SELECT * FROM cases ORDER BY updated_at DESC")
    kinds = {r["case_id"]: (json.loads(r["submission"]).get("request") or {})
             for r in store.rows("SELECT case_id, submission FROM versions WHERE version=1")}
    for c in cases:
        req = kinds.get(c["id"]) or {}
        c["request"] = {"type": req["type"], "vendor_id": req.get("vendor_id")} if req.get("type") else None
        r = store.row("SELECT duration_ms, decision FROM runs WHERE case_id=? AND state='done' ORDER BY started_at DESC LIMIT 1", c["id"])
        d = json.loads(r["decision"]) if r and r["decision"] else {}
        c["duration_ms"] = r["duration_ms"] if r else None
        c["headline"] = d.get("headline")
        c["asks"] = len(d.get("vendor_asks", []))
        c["checks"] = d.get("checks")
        c["signals"] = len(d.get("reviewer_signals", []))
    return cases


def metrics() -> dict:
    cases = [c for c in store.rows("SELECT * FROM cases") if c["status"] not in ("running", "error")]
    n = len(cases)
    by = {s: sum(1 for c in cases if c["status"] == s) for s in ("approved", "pending", "rejected")}
    reviews = store.rows("SELECT case_id, action FROM reviews")
    reviewed = {r["case_id"] for r in reviews}
    touchless = sum(1 for c in cases if c["status"] == "approved" and c["id"] not in reviewed)
    durs = [r["duration_ms"] for r in store.rows("SELECT duration_ms FROM runs WHERE state='done' AND duration_ms IS NOT NULL")]
    vers = store.rows("SELECT case_id, MAX(version) v FROM versions GROUP BY case_id")
    followups = sum(v["v"] - 1 for v in vers)
    human = sum(1 for c in cases if c["lane"] == "internal" or c["status"] == "rejected") * HUMAN_MINUTES["review"] \
        + len(reviews) * HUMAN_MINUTES["confirm"]
    saved_min = max(0, n * MANUAL_MINUTES_PER_VENDOR - human)
    asks = 0
    for r in store.rows("SELECT decision FROM runs WHERE state='done'"):
        asks += len(json.loads(r["decision"]).get("vendor_asks", []))
    return {"cases": n, **by, "touchless": touchless, "touchless_rate": round(100 * touchless / n) if n else 0,
            "median_seconds": round(statistics.median(durs) / 1000, 1) if durs else None,
            "followup_rounds": followups, "vendor_asks": asks, "human_minutes": human,
            "hours_saved": round(saved_min / 60, 1),
            "assumptions": {"manual_minutes_per_vendor": MANUAL_MINUTES_PER_VENDOR, **{f"{k}_minutes": v for k, v in HUMAN_MINUTES.items()}},
            "awaiting": {"owner": sum(1 for c in cases if c["review_state"] in ("awaiting_owner", "proposed_approve", "proposed_reject")),
                         "checker": sum(1 for c in cases if c["review_state"] == "awaiting_checker"),
                         "vendor": sum(1 for c in cases if c["status"] == "pending" and c["lane"] == "vendor")}}


def warm_ocr_cache():
    from . import docreader
    for folder in [_sample_folder(k) for k in DEMO_LIVE] + [_sample_folder("V07") / "resubmission"]:
        sub = json.loads((folder / "submission.json").read_text())
        for d in sub["documents"]:
            p = (folder / d["file"]).resolve()
            if p.exists():
                docreader.read(p)


def reset_demo(seed: bool = True):
    store.reset()
    registry.reset_vendor_master()
    if seed:
        for s in samples():
            if s["key"] not in DEMO_LIVE:
                start_sample(s["key"], live=False)
