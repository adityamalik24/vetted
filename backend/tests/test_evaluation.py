"""The accuracy page's numbers: every submission against the answer key, isolated from the demo's history,
next to a basic checker that only validates the form."""
import json

from app import evaluation, pipeline, registry
from app.config import DATA_DIR
from support import INDEX, KEY, load


def test_every_submission_matches_and_nothing_risky_is_approved():
    r = evaluation.evaluate()
    assert r["total"] == len(INDEX) and r["matched"] == r["total"] == r["status_matched"]
    assert r["false_approvals"] == [] and r["false_stops"] == []
    assert r["should_stop"] == sum(1 for k in KEY.values() if k["expected_status"] != "approved") == r["stopped"]
    assert sum(sum(row.values()) for row in r["confusion"].values()) == r["total"]
    assert all(r["confusion"][s][s] for s in ("approved", "pending", "rejected"))


def test_the_basic_check_would_let_the_fraud_cases_through():
    r = evaluation.evaluate()
    let_through = set(r["basic_false_approvals"])
    # a bank account owned by another vendor, a payment-diversion request, a debarred supplier, a struck-off company
    assert {"SUB-V06", "SUB-V37", "SUB-V48", "SUB-V10"} <= let_through
    assert "SUB-V07" not in let_through, "missing documents are the one thing a form catches"
    assert all(c["basic"] == "approved" for c in r["cases"] if c["kind"] == "routine")


def test_the_basic_check_is_only_fields_documents_and_formats():
    pol = registry.policy()
    assert evaluation.basic_check(load("submissions/V08"), pol)[0] == "approved", "a director's PAN is still a valid PAN"
    status, problems = evaluation.basic_check(load("submissions/V07"), pol)
    assert status == "pending" and problems == ["cancelled_cheque not attached", "msme_certificate not attached"]
    bad = json.loads(json.dumps(load("submissions/V01")))
    bad["vendor"]["gstin"] = bad["vendor"]["gstin"][:-1] + ("A" if bad["vendor"]["gstin"][-1] != "A" else "B")
    assert "GSTIN format" in evaluation.basic_check(bad, pol)[1]


def test_the_demo_history_cannot_change_the_result():
    """A vendor approved in the demo shares V01's bank account. A live run of V01 now stops as a duplicate;
    the evaluation still uses the dataset's vendor master and still matches the answer key."""
    v01 = load("submissions/V01")
    registry.add_vendor({"vendor_id": "VND-9999", "legal_name": "Someone Else Pvt Ltd", "constitution": "Private Limited Company",
                         "pan": "AAAAA0000A", "gstin": "", "bank_account_number": v01["bank"]["account_number"],
                         "ifsc": v01["bank"]["ifsc"], "contact_name": "", "contact_email": "", "msme_type": "", "status": "Active",
                         "onboarded_on": "2026-11-30", "source_case": "TEST-ISOLATION"})
    try:
        live = pipeline.run(v01, DATA_DIR / "submissions/V01", registry.policy(), lambda *a: None)
        assert live["decision"]["primary_reason"] == "bank_account_on_existing_vendor"
        r = evaluation.evaluate()
        assert r["matched"] == r["total"]
    finally:
        registry.remove_case("TEST-ISOLATION")


def test_a_saved_result_is_used_only_for_the_same_data_and_code(tmp_path, monkeypatch):
    saved = tmp_path / "evaluation.json"
    saved.write_text(json.dumps({"fingerprint": "stale", "total": 1}))
    assert evaluation._load(saved) is None
    saved.write_text(json.dumps({"fingerprint": evaluation.fingerprint(), "total": 1}))
    assert evaluation._load(saved)["total"] == 1


def test_startup_takes_the_result_computed_at_build_time(tmp_path, monkeypatch):
    seed_dir, state = tmp_path / "seed", tmp_path / "state"
    seed_dir.mkdir(), state.mkdir()
    (seed_dir / "evaluation.json").write_text(json.dumps({"fingerprint": evaluation.fingerprint(), "total": 7, "cases": []}))
    monkeypatch.setattr(evaluation, "OCR_SEED", seed_dir / "ocr_cache.json")
    monkeypatch.setattr(evaluation, "RESULT", state / "evaluation.json")
    started = []
    monkeypatch.setattr(evaluation, "start", lambda: started.append(1))
    evaluation.startup()
    assert not started and evaluation.status()["result"]["total"] == 7
    assert (state / "evaluation.json").exists()
