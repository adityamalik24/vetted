"""Tests that hunt for bugs instead of checking known cases: Hypothesis generates many random inputs and, when one
breaks a rule, shrinks it to the smallest example. Runs on SQLite and on PostgreSQL."""
import copy
import json
import string
import time

import pytest
from fastapi.testclient import TestClient
from hypothesis import HealthCheck, assume, given, settings
from hypothesis import strategies as st

from app import ids, pipeline, registry, service, store
from app.config import DATA_DIR
from app.main import app
from support import load

SETTINGS = settings(deadline=None, suppress_health_check=[HealthCheck.function_scoped_fixture, HealthCheck.too_slow])
CODES = pipeline.PRIORITY + ["unknown_code"]
OUTCOMES = ["reject", "pending_internal", "pending_vendor"]
ID_CHARS = string.ascii_uppercase + string.digits


# ------------------------------------------------------------------------------------------------ the decision rules
@st.composite
def findings(draw):
    out = []
    for i in range(draw(st.integers(0, 12))):
        result = draw(st.sampled_from(["pass", "fail", "warn", "skip", "info"]))
        outcome = draw(st.sampled_from(OUTCOMES)) if result == "fail" else None
        code = draw(st.sampled_from(CODES)) if result == "fail" else None
        ask = draw(st.one_of(st.none(), st.text(min_size=1, max_size=40))) if outcome == "pending_vendor" else None
        f = pipeline._finding(f"chk.{i}", draw(st.integers(1, 7)), "a check", result, outcome=outcome, code=code,
                              detail=draw(st.text(max_size=30)), ask=ask)
        out.append(f)
    return out


@SETTINGS
@given(findings())
def test_the_decision_is_always_consistent(fs):
    d = pipeline.decide(fs, registry.policy(), None)
    fails = [f for f in fs if f["result"] == "fail"]
    assert (d["status"] == "approved") == (not fails)
    if any(f["outcome"] == "reject" for f in fails):
        assert d["status"] == "rejected" and d["lane"] == "reject"
    elif any(f["outcome"] == "pending_internal" for f in fails):
        assert (d["status"], d["lane"]) == ("pending", "internal")
    elif fails:
        assert (d["status"], d["lane"]) == ("pending", "vendor")
    if fails:
        assert d["primary_reason"] in {f["code"] for f in fails} and d["reasons"][0]["code"] == d["primary_reason"]
    asks = [a["ask"] for a in d["vendor_asks"]]
    assert len(asks) == len(set(asks)), "the vendor is never asked the same thing twice"
    assert d["status"] == "pending" or not asks, "only a pending case asks the vendor anything"
    assert d["payment_terms_days"] is None or d["status"] == "approved"


# ------------------------------------------------------------------------------------------------ IDs
gst_prefix = st.tuples(st.sampled_from(sorted(ids.GST_STATE_CODES)), st.text(string.ascii_uppercase, min_size=5, max_size=5),
                       st.text(string.digits, min_size=4, max_size=4), st.sampled_from(string.ascii_uppercase),
                       st.sampled_from("123456789")).map(lambda t: f"{t[0]}{t[1]}{t[2]}{t[3]}{t[4]}Z")


@SETTINGS
@given(gst_prefix, st.integers(0, 14), st.sampled_from(ID_CHARS))
def test_every_valid_gstin_passes_and_any_one_typo_fails(prefix, pos, ch):
    good = prefix + ids.gstin_checksum(prefix)
    assert ids.gstin_problems(good) == []
    bad = good[:pos] + ch + good[pos + 1:]
    assume(bad != good)
    assert ids.gstin_problems(bad), f"{good} -> {bad} should not pass"


@SETTINGS
@given(st.text(max_size=40), st.integers(0, 8))
def test_masking_never_shows_more_than_the_last_digits(value, keep):
    m = ids.mask(value, keep)
    shown = min(keep, len(value))
    assert len(m) == len(value) and m == "•" * (len(value) - shown) + (value[len(value) - shown:] if shown else "")


@SETTINGS
@given(st.one_of(st.none(), st.text(max_size=20)), st.one_of(st.none(), st.text(max_size=20)))
def test_comparing_an_ocr_read_never_crashes(read, typed):
    assert ids.compare_read(read, typed) in {"match", "close", "mismatch", "unread"}


# ------------------------------------------------------------------------------------------------ the pipeline
V01 = load("submissions/V01")
FIELDS = [("vendor", "pan"), ("vendor", "gstin"), ("bank", "account_number"), ("bank", "ifsc"), ("vendor", "legal_name")]


@settings(SETTINGS, max_examples=40)
@given(st.sampled_from(FIELDS), st.text(ID_CHARS + " ", min_size=1, max_size=20))
def test_changing_an_identity_field_never_approves(field, value):
    section, key = field
    assume(value.strip() and value.strip().upper() != str(V01[section][key]).upper())
    sub = copy.deepcopy(V01)
    sub[section][key] = value
    with registry.dataset_only():
        d = pipeline.run(sub, DATA_DIR / "submissions/V01", registry.policy(), lambda *a: None)["decision"]
    assert d["status"] != "approved", f"{section}.{key}={value!r} was approved"


# ------------------------------------------------------------------------------------------------ uploads
@SETTINGS
@given(st.binary(max_size=4000), st.sampled_from([".pdf", ".png", ".jpg", ".jpeg", ".exe", ".PDF", "", ".png.exe"]),
       st.sampled_from([b"", b"%PDF-", b"\x89PNG\r\n\x1a\n", b"\xff\xd8\xff"]))
def test_upload_checks_never_crash_and_accept_only_real_files(data, ext, magic):
    blob = magic + data
    problem = service.upload_problem("file" + ext, blob)
    assert problem is None or isinstance(problem, str)
    if problem is None:
        assert ext.lower() in service.UPLOAD_TYPES and blob.startswith(service.MAGIC[ext.lower()])


# ------------------------------------------------------------------------------------------------ the public API
@pytest.fixture(scope="module")
def api():
    with TestClient(app) as c:
        c.post("/api/demo/reset").raise_for_status()
        yield c
        for _ in range(600):  # let every fuzzed run finish before tidying up
            if not store.row("SELECT COUNT(*) AS n FROM runs WHERE state='running'")["n"]:
                break
            time.sleep(0.1)
    store.reset()
    registry.reset_vendor_master()


text = st.text(max_size=60)
form = st.fixed_dictionaries({
    "vendor": st.fixed_dictionaries({"legal_name": st.text(min_size=1, max_size=60),
                                     "constitution": st.sampled_from(list(registry.policy()["pan_fourth_letter"])),
                                     "pan": text, "gstin": text, "msme_declared": st.booleans(), "msme_number": text}),
    "address": st.fixed_dictionaries({"line1": text, "city": text, "state": st.sampled_from(["", "Maharashtra", "Atlantis"]), "pincode": text}),
    "contact": st.fixed_dictionaries({"name": text, "email": text}),
    "bank": st.fixed_dictionaries({"account_number": text, "ifsc": text, "account_holder_name": text}),
    "information_is_true": st.just(True),
})
junk = st.recursive(st.one_of(st.none(), st.booleans(), st.integers(), st.text(max_size=20)),
                    lambda inner: st.one_of(st.lists(inner, max_size=3), st.dictionaries(st.text(max_size=10), inner, max_size=4)), max_leaves=12)


@settings(SETTINGS, max_examples=25)
@given(st.one_of(form, junk))
def test_random_applications_never_break_the_server(api, body):
    service._recent.clear()
    r = api.post("/api/applications", data={"form": json.dumps(body)})
    assert r.status_code in (200, 400), r.text
    if r.status_code == 200:
        run_id = r.json()["run_id"]
        for _ in range(600):
            run = store.row("SELECT state, error FROM runs WHERE id=?", run_id)
            if run["state"] != "running":
                break
            time.sleep(0.05)
        assert run["state"] == "done", f"the run for {body} ended in {run['state']}: {run['error']}"
        assert api.get(f"/api/runs/{run_id}/verify").json()["ok"]


@settings(SETTINGS, max_examples=30)
@given(st.text(max_size=30), st.one_of(st.none(), st.text(max_size=300)), st.sampled_from(["", "analyst", "lead", "exec", "x"]))
def test_random_review_requests_never_break_the_server(api, action, note, actor):
    r = api.post("/api/cases/V10/review", json={"action": action, "note": note, "actor": actor})
    assert r.status_code in (200, 400, 403, 422), r.text


@settings(SETTINGS, max_examples=30)
@given(st.text(string.ascii_letters + string.digits + "-_.~", min_size=1, max_size=40).filter(lambda s: s not in (".", "..")))
def test_random_fix_tokens_are_a_clean_404(api, token):
    assert api.get(f"/api/fix/{token}").status_code == 404
