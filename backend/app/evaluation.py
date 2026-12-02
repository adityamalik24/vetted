"""Accuracy: every submission in the dataset, run through the current rules and compared with the answer key.

The answer key was written when each case was designed, before any rule existed. The evaluation runs on the
dataset's own vendor master (registry.dataset_only), so whatever the demo has approved since can't move a result.

It also runs a basic checker next to it: the checks a plain onboarding form does (fields filled in, documents
attached, ID formats valid). The difference between the two is the work the rest of the pipeline does."""
from __future__ import annotations

import csv
import hashlib
import json
import shutil
import threading
import time
from pathlib import Path

from . import ids, pipeline, registry
from .config import DATA_DIR, OCR_SEED, STATE_DIR

RESULT = STATE_DIR / "evaluation.json"
APP_DIR = Path(__file__).resolve().parent
_lock = threading.Lock()
_state: dict = {"state": "idle", "done": 0, "total": 0, "result": None, "error": None}

BASIC_FIELDS = [("vendor", "legal_name"), ("vendor", "constitution"), ("vendor", "pan"), ("vendor", "gstin"),
                ("bank", "account_number"), ("bank", "ifsc"), ("contact", "email")]


def basic_check(sub: dict, policy: dict) -> tuple[str, list[str]]:
    """What a plain onboarding form validates: required fields, required documents attached, ID formats.
    It approves whatever passes those and never rejects."""
    problems = [f"{s}.{k} missing" for s, k in BASIC_FIELDS if not (sub.get(s) or {}).get(k)]
    v, b = sub.get("vendor") or {}, sub.get("bank") or {}
    if (sub.get("request") or {}).get("type") == "bank_change":
        need = policy["required_documents"]["bank_change"]
    else:
        need = list(policy["required_documents"].get(v.get("constitution"), []))
        if v.get("msme_declared"):
            need += policy["required_documents"]["if_msme_declared"]
    attached = {d["type"] for d in sub.get("documents", [])}
    problems += [f"{d} not attached" for d in need if d not in attached]
    if v.get("pan") and not ids.PAN_RE.match(v["pan"]):
        problems.append("PAN format")
    if v.get("gstin") and ids.gstin_problems(v["gstin"]):
        problems.append("GSTIN format")
    if b.get("ifsc") and not ids.IFSC_RE.match(b["ifsc"]):
        problems.append("IFSC format")
    return ("approved" if not problems else "pending"), problems


def fingerprint() -> str:
    """Changes when the data or the rules change, so a saved result is never shown for different inputs."""
    h = hashlib.sha256()
    for p in sorted(APP_DIR.glob("*.py")) + [DATA_DIR / "answer_key.csv", DATA_DIR / "submissions/index.csv",
                                              DATA_DIR / "company/onboarding_policy.json", DATA_DIR / "company/vendor_master.csv"] \
            + sorted((DATA_DIR / "registries").glob("*.csv")):
        h.update(p.name.encode())
        h.update(p.read_bytes())
    return h.hexdigest()[:16]


def evaluate(progress=lambda done, total: None) -> dict:
    t0 = time.time()
    policy = registry.policy()
    key = {r["submission_id"]: r for r in csv.DictReader(open(DATA_DIR / "answer_key.csv", newline=""))}
    index = list(csv.DictReader(open(DATA_DIR / "submissions/index.csv", newline="")))
    cases, first_results = [], {}
    with registry.dataset_only():
        for i, row in enumerate(index):
            folder = DATA_DIR / row["folder"]
            sub = json.loads((folder / "submission.json").read_text())
            prior = None
            if sub.get("in_reply_to"):  # a resubmission: only what changed is checked again, as in the live flow
                first_sub, first_res, first_folder = first_results[sub["in_reply_to"]]
                prior = {"findings": {f["id"]: f for f in first_res["findings"]},
                         "changed": pipeline.changed_inputs(first_sub, sub, first_folder, folder), "reads": first_res["reads"]}
            res = pipeline.run(sub, folder, policy, lambda t, p: None, prior=prior)
            first_results[sub["submission_id"]] = (sub, res, folder)
            d, k = res["decision"], key[sub["submission_id"]]
            basic, basic_problems = basic_check(sub, policy)
            cases.append({
                "submission_id": sub["submission_id"], "case": row["folder"].split("/")[1], "version": sub.get("version", 1),
                "vendor": row["vendor"], "kind": "routine" if k["evidence"] == "Routine clean submission" else "designed",
                "bank_change": (sub.get("request") or {}).get("type") == "bank_change",
                "expected": {"status": k["expected_status"], "reason": k["primary_reason"]},
                "actual": {"status": d["status"], "reason": d["primary_reason"]},
                "match": (d["status"], d["primary_reason"]) == (k["expected_status"], k["primary_reason"]),
                "basic": basic, "basic_problems": basic_problems, "checks": d["checks"], "reused": d["reused"],
            })
            progress(i + 1, len(index))
    statuses = ["approved", "pending", "rejected"]
    should_stop = [c for c in cases if c["expected"]["status"] != "approved"]
    return {
        "fingerprint": fingerprint(), "computed_at": time.time(), "duration_ms": round((time.time() - t0) * 1000),
        "policy_today": policy["today"], "total": len(cases),
        "matched": sum(c["match"] for c in cases),
        "status_matched": sum(c["expected"]["status"] == c["actual"]["status"] for c in cases),
        "confusion": {e: {a: sum(1 for c in cases if c["expected"]["status"] == e and c["actual"]["status"] == a) for a in statuses}
                      for e in statuses},
        "should_stop": len(should_stop),
        "stopped": sum(c["actual"]["status"] != "approved" for c in should_stop),
        "false_approvals": [c["submission_id"] for c in should_stop if c["actual"]["status"] == "approved"],
        "false_stops": [c["submission_id"] for c in cases if c["expected"]["status"] == "approved" and c["actual"]["status"] != "approved"],
        "basic_approved": sum(c["basic"] == "approved" for c in cases),
        "basic_false_approvals": [c["submission_id"] for c in should_stop if c["basic"] == "approved"],
        "cases": cases,
    }


# ------------------------------------------------------------------------------------------ running it in the app
def _save(result: dict) -> None:
    RESULT.write_text(json.dumps(result))


def _load(path: Path) -> dict | None:
    try:
        r = json.loads(path.read_text())
    except (OSError, json.JSONDecodeError):
        return None
    return r if r.get("fingerprint") == fingerprint() else None


def start() -> dict:
    """Run the evaluation in the background, unless it is already running."""
    with _lock:
        if _state["state"] == "running":
            return status()
        _state.update(state="running", done=0, total=0, error=None)

    def go():
        try:
            r = evaluate(lambda d, t: _state.update(done=d, total=t))
            _save(r)
            _state.update(state="done", result=r)
        except Exception as e:  # shown on the page; the demo itself is unaffected
            _state.update(state="error", error=str(e))
    threading.Thread(target=go, daemon=True).start()
    return status()


def startup() -> None:
    """Use the saved result if it was computed for this exact data and code: from an earlier run, or from the
    Docker build (next to the OCR seed). Otherwise compute it in the background."""
    seed = OCR_SEED.parent / "evaluation.json" if OCR_SEED else None
    if not RESULT.exists() and seed and seed.exists():
        shutil.copyfile(seed, RESULT)
    r = _load(RESULT) if RESULT.exists() else None
    if r:
        _state.update(state="done", result=r, done=r["total"], total=r["total"])
    else:
        start()


def status() -> dict:
    return {k: _state[k] for k in ("state", "done", "total", "error", "result")}
