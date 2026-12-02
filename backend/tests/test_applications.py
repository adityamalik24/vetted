"""Applying as a new vendor from the supplier portal, and the test companies that make every registry check
reachable from the form."""
import copy
import csv
import json
import time

import pytest
from fastapi.testclient import TestClient

from app import registry, service, store
from app.config import DATA_DIR, UPLOAD_DIR
from app.main import app

TESTS = list(csv.DictReader(open(DATA_DIR / "test_companies/index.csv", newline="")))


@pytest.fixture(scope="module")
def api():
    with TestClient(app) as c:
        c.post("/api/demo/reset").raise_for_status()
        yield c
    store.reset()
    registry.reset_vendor_master()


@pytest.fixture(autouse=True)
def _fresh_limits():
    service._recent.clear()


def companies(api):
    return {c["key"]: c for c in api.get("/api/test-companies").json()}


def wait(api, case_id, timeout=60):
    t0 = time.time()
    while time.time() - t0 < timeout:
        d = api.get(f"/api/cases/{case_id}").json()
        if d["case"]["status"] != "running":
            return d
        time.sleep(0.05)
    raise AssertionError(f"{case_id} still running")


def apply(api, key, edit=None, docs=None, files=None, form=None, **extra):
    co = companies(api)[key]
    f = copy.deepcopy(form or co["form"])
    f["information_is_true"] = True
    if edit:
        edit(f)
    data = {"form": json.dumps(f), "test_company": key, "use_test_docs": ",".join(co["documents"] if docs is None else docs), **extra}
    return api.post("/api/applications", data=data, files=files or {})


def outcome(api, r):
    assert r.status_code == 200, r.text
    d = wait(api, r.json()["case_id"])
    return d, d["runs"][-1]["decision"]


# ------------------------------------------------------------------------------------------------ test companies
def test_eight_test_companies_cover_every_registry_situation(api):
    co = companies(api)
    assert sorted(co) == [f"T0{i}" for i in range(1, 9)]
    assert {c["expected_reason"] for c in co.values()} >= {"gst_cancelled", "company_struck_off", "pan_inoperative",
                                                          "gst_returns_not_filed", "bank_holder_not_entity", "debarred_supplier"}
    for c in co.values():
        assert c["form"]["vendor"]["legal_name"] == c["name"] and c["documents"]


@pytest.mark.parametrize("t", TESTS, ids=[t["key"] for t in TESTS])
def test_each_test_company_gets_its_expected_decision(api, t):
    d, dec = outcome(api, apply(api, t["key"]))
    assert (dec["status"], dec["primary_reason"]) == (t["expected_status"], t["expected_reason"])
    assert d["case"]["source"] == "application" and d["case"]["id"].startswith("A")


def test_a_test_company_document_downloads(api):
    r = api.get("/api/test-companies/T01/doc/pan_card")
    assert r.status_code == 200 and "T01-pan_card" in r.headers["content-disposition"]
    for bad in ("/api/test-companies/T99/doc/pan_card", "/api/test-companies/T01/doc/passport", "/api/test-companies/..%2F..%2Fsecrets/doc/pan_card"):
        assert api.get(bad).status_code == 404


# ------------------------------------------------------------------------------------------------ what a judge changes
def test_a_changed_bank_account_is_caught(api):
    _, dec = outcome(api, apply(api, "T01", lambda f: f["bank"].update(account_number="123456789012")))
    assert dec["status"] == "pending" and dec["lane"] == "vendor"
    assert "Account number on your cancelled cheque" in dec["vendor_asks"][0]["ask"]


def test_a_cancelled_gstin_typed_into_another_company_is_rejected(api):
    gstin = companies(api)["T03"]["form"]["vendor"]["gstin"]
    _, dec = outcome(api, apply(api, "T01", lambda f: f["vendor"].update(gstin=gstin)))
    assert dec["status"] == "rejected"


def test_a_directors_pan_gets_one_question(api):
    _, dec = outcome(api, apply(api, "T01", lambda f: f["vendor"].update(pan="abcpd1234k")))  # lower case is upper-cased
    assert [a["code"] for a in dec["vendor_asks"]] == ["pan_is_individual"]


def test_a_missing_document_gets_a_fix_link_that_works(api):
    docs = [d for d in companies(api)["T01"]["documents"] if d != "cancelled_cheque"]
    d, dec = outcome(api, apply(api, "T01", docs=docs))
    assert dec["primary_reason"] == "missing_documents" and d["fix_link"]
    cheque = service.test_company_doc("T01", "cancelled_cheque")
    r = api.post(f"/api/fix/{d['fix_link']['token']}", files={"cancelled_cheque": (cheque.name, cheque.read_bytes(), "image/png")})
    assert r.status_code == 200
    again = wait(api, d["case"]["id"])
    assert again["case"]["status"] == "approved" and again["case"]["current_version"] == 2


def test_the_vendors_own_upload_replaces_the_test_document(api):
    inc = service.test_company_doc("T01", "incorporation_certificate")
    docs = [d for d in companies(api)["T01"]["documents"] if d != "pan_card"]
    _, dec = outcome(api, apply(api, "T01", docs=docs, files={"pan_card": ("my_pan.png", inc.read_bytes(), "image/png")}))
    assert dec["primary_reason"] == "wrong_document"


def test_repeated_trials_of_one_test_company_are_not_duplicates_of_each_other(api):
    for _ in range(2):
        _, dec = outcome(api, apply(api, "T02"))
        assert dec["status"] == "approved"
    # another company using a trial's PAN is still a duplicate
    pan = companies(api)["T02"]["form"]["vendor"]
    _, dec = outcome(api, apply(api, "T01", lambda f: f["bank"].update(account_number=pan["pan"]) or f["vendor"].update(gstin=pan["gstin"])))
    assert dec["status"] != "approved"


def test_a_made_up_company_is_asked_for_everything_it_lacks(api):
    form = {"vendor": {"legal_name": "Invented Traders Private Limited", "constitution": "Private Limited Company", "pan": "AAACI1234Z"},
            "address": {"city": "Pune", "state": "Maharashtra"}, "contact": {"name": "A Tester", "email": "a@b.example"},
            "bank": {"account_number": "1234567890", "ifsc": "XBCB0123456"}, "information_is_true": True}
    r = api.post("/api/applications", data={"form": json.dumps(form)})
    d, dec = outcome(api, r)
    asks = " ".join(a["ask"] for a in dec["vendor_asks"])
    assert dec["lane"] == "vendor" and "upload" in asks.lower() and "PAN" in asks
    inbox = {i["case_id"]: i for i in api.get("/api/vendor-inbox").json()}
    assert inbox[d["case"]["id"]]["state"] == "Action needed" and inbox[d["case"]["id"]]["token"]


# ------------------------------------------------------------------------------------------------ what is refused
@pytest.mark.parametrize("change,status", [
    (lambda f: f["vendor"].update(legal_name=""), 400),
    (lambda f: f["vendor"].update(constitution="Trust"), 400),
    (lambda f: f["vendor"].update(nickname="x"), 400),
    (lambda f: f.update(sneaky={"a": 1}) or f["bank"].update(swift="x"), 400),
    (lambda f: f["vendor"].update(legal_name="x" * 201), 400),
    (lambda f: f["vendor"].update(pan=["A"]), 400),
    (lambda f: f.pop("information_is_true"), 400),
])
def test_bad_forms_are_refused_and_nothing_is_created(api, change, status):
    before = store.row("SELECT COUNT(*) AS n FROM cases")["n"]
    assert apply(api, "T01", change).status_code == status
    assert store.row("SELECT COUNT(*) AS n FROM cases")["n"] == before


@pytest.mark.parametrize("extra,files", [
    ({"test_company": "T99"}, {}),
    ({"test_company": "../T01"}, {}),
    ({}, {"pan_card": ("x.exe", b"MZ....", "application/octet-stream")}),
    ({}, {"pan_card": ("x.png", b"%PDF-1.7 not a png", "image/png")}),
    ({}, {"passport": ("x.png", b"\x89PNG\r\n\x1a\n", "image/png")}),
])
def test_bad_documents_and_unknown_test_companies_are_refused(api, extra, files):
    assert apply(api, "T01", files=files, **extra).status_code == 400


def test_garbled_and_oversized_requests_are_refused(api):
    assert api.post("/api/applications", data={"form": "{not json"}).status_code == 400
    from app.main import FIX_MAX_REQUEST
    r = api.post("/api/applications", content=b"x", headers={"content-length": str(FIX_MAX_REQUEST + 1),
                                                              "content-type": "multipart/form-data; boundary=x"})
    assert r.status_code == 413


def test_one_visitor_cannot_flood_the_demo(api, monkeypatch):
    monkeypatch.setattr(service, "APP_LIMIT_PER_VISITOR", 2)
    assert apply(api, "T01").status_code == 200
    assert apply(api, "T01").status_code == 200
    r = apply(api, "T01")
    assert r.status_code == 429 and "wait" in r.json()["detail"]
    other = api.post("/api/applications", data={"form": json.dumps({**companies(api)["T01"]["form"], "information_is_true": True}),
                                                "test_company": "T01", "use_test_docs": "pan_card"},
                     headers={"x-forwarded-for": "203.0.113.9"})
    assert other.status_code == 200, "another visitor is not blocked"


def test_the_demo_has_a_ceiling(api, monkeypatch):
    monkeypatch.setattr(service, "APP_LIMIT_TOTAL", store.row("SELECT COUNT(*) AS n FROM cases WHERE source='application'")["n"])
    r = apply(api, "T01")
    assert r.status_code == 429 and "reset" in r.json()["detail"]


def test_reset_removes_applications_and_their_files(api):
    d, _ = outcome(api, apply(api, "T01"))
    assert (UPLOAD_DIR / d["case"]["id"]).exists()
    api.post("/api/demo/reset").raise_for_status()
    assert store.row("SELECT COUNT(*) AS n FROM cases WHERE source='application'")["n"] == 0
    assert not any(UPLOAD_DIR.iterdir())
    assert not [r for r in registry.vendor_master() if r.get("trial_of")]
