"""The HTTP API, end to end, the way the UI and the vendor use it: startup seeding, the live event stream,
the vendor fix link (prepared resubmission and real uploads), two-person review, the vendor inbox's privacy
guarantees, Run all, reset, and input validation on the one public surface (the fix link)."""
import json
import time

import pytest
from fastapi.testclient import TestClient

from app import registry, service, store
from app.config import DATA_DIR
from app.main import app
from support import FIRST, KEY

DEMO = set(service.DEMO_LIVE)
SEEDED = len(FIRST) - len(DEMO)


@pytest.fixture(scope="module")
def api():
    with TestClient(app) as c:
        c.post("/api/demo/reset").raise_for_status()
        yield c
    # leave nothing behind for the pipeline-only tests that share this process
    store.reset()
    registry.reset_vendor_master()



def act(api, path, body):
    """A review as the person the body names: the session is switched first, as the UI's role switcher does."""
    api.post("/api/session", json={"role": body["actor"]}).raise_for_status()
    return api.post(path, json=body)

def wait(api, case_id, timeout=60):
    t0 = time.time()
    while time.time() - t0 < timeout:
        c = api.get(f"/api/cases/{case_id}")
        if c.status_code == 200 and c.json()["case"]["status"] not in ("running",):
            return c.json()
        time.sleep(0.1)
    raise AssertionError(f"{case_id} still running after {timeout}s")


def sse(api, run_id, after=0):
    events = []
    with api.stream("GET", f"/api/runs/{run_id}/events?after={after}") as r:
        assert r.headers["content-type"].startswith("text/event-stream")
        typ = None
        for line in r.iter_lines():
            if line.startswith("event: "):
                typ = line[7:]
            elif line.startswith("data: "):
                events.append((typ, json.loads(line[6:])))
    return events


def expected(key):
    k = KEY[f"SUB-{key}"]
    return k["expected_status"], k["primary_reason"]


# ------------------------------------------------------------------------------------------------ startup and reads
def test_startup_seeds_everything_but_the_live_demo_cases(api):
    m = api.get("/api/metrics").json()
    assert m["cases"] == SEEDED
    assert m["approved"] + m["pending"] + m["rejected"] == m["cases"]
    assert m["touchless"] == m["approved"] and m["touchless_rate"] == round(100 * m["approved"] / m["cases"])
    assert m["touchless_rate"] >= 75, "the seeded mix is mostly clean, as real onboarding traffic is"
    assert m["median_seconds"] is not None and m["hours_saved"] > 0
    cases = api.get("/api/cases").json()
    assert len(cases) == SEEDED and not any(c["status"] in ("running", "error") for c in cases)
    for c in cases:
        assert (c["status"], c["primary_reason"]) == expected(c["id"]), c["id"]


def test_samples_mark_the_demo_cases_as_waiting(api):
    s = api.get("/api/samples").json()
    assert len(s) == len(FIRST)
    assert {x["key"] for x in s if x["case"] is None} == DEMO
    assert all(x["demo"] == (x["key"] in DEMO) for x in s)


def test_meta_lists_nine_stages(api):
    m = api.get("/api/meta").json()
    assert [s["n"] for s in m["stages"]] == list(range(1, 10))
    assert m["buyer"] and m["policy_version"] == service.POLICY_VERSION


@pytest.mark.parametrize("path", ["/api/cases/NOPE", "/api/fix/not-a-token", "/api/cases/V13/v/9/doc/pan_card",
                                  "/api/cases/V13/v/1/doc/passport", "/api/runs/R-NOPE/events"])
def test_unknown_things_are_404(api, path):
    assert api.get(path).status_code == 404


@pytest.mark.parametrize("sample", ["NOPE", "../V01", "V01/../V02", "V01/resubmission", "", "v01"])
def test_run_rejects_anything_but_a_sample_key(api, sample):
    assert api.post("/api/runs", json={"sample": sample}).status_code in (404, 422)


def test_documents_are_served_as_images(api):
    sub = json.loads((DATA_DIR / "submissions/V13/submission.json").read_text())
    for d in sub["documents"]:
        r = api.get(f"/api/cases/V13/v/1/doc/{d['type']}")
        assert r.status_code == 200 and r.headers["content-type"].startswith("image/"), d
        assert len(r.content) > 5000


# ------------------------------------------------------------------------------------------------ a live run
def test_live_run_streams_every_stage_and_ends_with_the_decision(api):
    r = api.post("/api/runs", json={"sample": "V03"}).json()
    events = sse(api, r["run_id"])
    types = [t for t, _ in events]
    assert types[0] == "start" and types[-1] == "done"
    seqs = [p["_seq"] for _, p in events]
    assert seqs == sorted(seqs) and len(seqs) == len(set(seqs))
    finished = {p["n"] for t, p in events if t == "stage" and p["state"] != "running"}
    assert finished == set(range(1, 10))
    done = events[-1][1]["decision"]
    assert (done["status"], done["primary_reason"]) == expected("V03")
    assert done["fix_token"], "a vendor-lane case gets a fix link"
    # a reconnecting browser resumes where it left off
    later = sse(api, r["run_id"], after=seqs[len(seqs) // 2])
    assert [p["_seq"] for _, p in later] == seqs[len(seqs) // 2 + 1:]
    detail = wait(api, "V03")
    assert detail["case"]["status"] == "pending" and detail["runs"][-1]["mode"] == "live"
    assert detail["messages"][-1]["audience"] == "vendor" and detail["fix_link"]["token"] == done["fix_token"]


# ------------------------------------------------------------------------------------------------ vendor fix link
def test_fix_link_with_the_prepared_resubmission(api):
    api.post("/api/runs", json={"sample": "V07"})
    d = wait(api, "V07")
    token = d["fix_link"]["token"]
    view = api.get(f"/api/fix/{token}").json()
    assert [a["doc"] for a in view["asks"]] == ["cancelled_cheque", "msme_certificate"]
    assert view["sample_fix"] and not view["used"]
    assert "findings" not in view and "evidence" not in json.dumps(view), "the vendor sees questions, not internals"

    r = api.post(f"/api/fix/{token}", data={"use_sample": "true"})
    assert r.status_code == 200 and r.json()["version"] == 2
    d = wait(api, "V07")
    assert d["case"]["status"] == "approved" and d["case"]["current_version"] == 2
    v2 = d["runs"][-1]["decision"]
    assert v2["reused"] > 0, "unchanged checks were reused, not redone"
    assert {"doc:cancelled_cheque", "doc:msme_certificate"} <= set(d["versions"][-1]["changed"])
    assert d["case"]["vendor_id"].startswith("VND-")
    # a link works once
    assert api.post(f"/api/fix/{token}", data={"use_sample": "true"}).status_code == 400
    assert api.get(f"/api/fix/{token}").json()["used"]


def test_fix_link_with_real_uploads(api):
    api.post("/api/runs", json={"sample": "V07"})
    token = wait(api, "V07")["fix_link"]["token"]
    docs = DATA_DIR / "submissions/V07/resubmission/documents"
    files = {t: (f"{t}.png", (docs / f"{t}.png").read_bytes(), "image/png") for t in ("cancelled_cheque", "msme_certificate")}
    assert api.post(f"/api/fix/{token}", files=files).status_code == 200
    d = wait(api, "V07")
    assert d["case"]["status"] == "approved", d["runs"][-1]["decision"]["primary_reason"]


def test_fix_link_typed_correction(api):
    """A vendor fixes a typed value (no file) through the link: the IFSC field."""
    api.post("/api/runs", json={"sample": "V07"})
    token = wait(api, "V07")["fix_link"]["token"]
    good_ifsc = json.loads((DATA_DIR / "submissions/V07/submission.json").read_text())["bank"]["ifsc"]
    r = api.post(f"/api/fix/{token}", data={"bank.ifsc": good_ifsc})
    assert r.status_code == 200
    d = wait(api, "V07")
    assert d["case"]["current_version"] == 2
    assert d["case"]["status"] == "pending", "an unchanged IFSC doesn't supply the missing documents"


def test_upload_checks_accept_every_real_document_in_the_dataset():
    """The content checks must never refuse a genuine scan, photo or PDF."""
    files = [p for p in (DATA_DIR / "submissions").rglob("*") if p.suffix.lower() in service.UPLOAD_TYPES]
    assert len(files) > 150
    for p in files:
        assert service.upload_problem(p.name, p.read_bytes()) is None, p


def test_upload_refuses_an_image_bomb_and_a_giant_page():
    from io import BytesIO
    from PIL import Image
    import pymupdf
    buf = BytesIO()
    Image.new("1", (9000, 9000)).save(buf, "PNG")  # 81 MP that compresses to a few KB
    assert len(buf.getvalue()) < service.UPLOAD_MAX_BYTES
    assert "too large an image" in service.upload_problem("scan.png", buf.getvalue())
    doc = pymupdf.open()
    doc.new_page(width=14000, height=14000)
    assert "unusually large page" in service.upload_problem("scan.pdf", doc.tobytes())


def test_fix_link_refuses_an_oversized_request_before_reading_it(api):
    api.post("/api/runs", json={"sample": "V07"})
    token = wait(api, "V07")["fix_link"]["token"]
    from app.main import FIX_MAX_REQUEST
    r = api.post(f"/api/fix/{token}", content=b"x", headers={"content-length": str(FIX_MAX_REQUEST + 1),
                                                               "content-type": "multipart/form-data; boundary=x"})
    assert r.status_code == 413
    many = {f"f{i}": ("a.png", b"\x89PNG", "image/png") for i in range(service.UPLOAD_MAX_FILES + 2)}
    assert api.post(f"/api/fix/{token}", files=many).status_code == 400
    assert not api.get(f"/api/fix/{token}").json()["used"]


@pytest.mark.parametrize("bad", [
    {"files": {"../../escape": ("x.png", b"\x89PNG....", "image/png")}},
    {"files": {"pan_card": ("x.exe", b"MZ....", "application/octet-stream")}},
    {"files": {"pan_card": ("x.png", b"", "image/png")}},
    {"files": {"pan_card": ("x.pdf", b"MZ\x90\x00 renamed program", "application/pdf")}},        # wrong first bytes
    {"files": {"pan_card": ("x.png", b"%PDF-1.7 a pdf called png", "image/png")}},               # extension and content disagree
    {"files": {"pan_card": ("x.pdf", b"%PDF-1.7\n%%EOF garbage", "application/pdf")}},          # looks like a PDF, doesn't open
    {"files": {"pan_card": ("x.png", b"\x89PNG\r\n\x1a\n" + b"\x00" * 64, "image/png")}},       # a PNG header and nothing else
    {"data": {"vendor.contact_override": "x"}},
    {"data": {"bank.__class__": "x"}},
])
def test_fix_link_refuses_anything_unexpected(api, bad):
    api.post("/api/runs", json={"sample": "V07"})
    token = wait(api, "V07")["fix_link"]["token"]
    r = api.post(f"/api/fix/{token}", **bad)
    assert r.status_code == 400, r.text
    assert not api.get(f"/api/fix/{token}").json()["used"], "a refused upload does not use up the link"
    from app.config import STATE_DIR
    assert not list(STATE_DIR.rglob("escape*")), "nothing was written outside the case's upload folder"


# ------------------------------------------------------------------------------------------------ two-person review
REASON = "Checked with the vendor by phone"


def test_a_judgement_call_needs_a_written_reason(api):
    """Proposing, or sending a case back, means deciding instead of the rules: the person writes down why.
    The reason is saved with the case and shown to the second person."""
    api.post("/api/runs", json={"sample": "V06"})
    wait(api, "V06")
    for note in ("", "   ", "ok"):
        r = act(api, "/api/cases/V06/review", {"action": "propose_approve", "actor": "analyst", "note": note})
        assert r.status_code == 400 and "reason" in r.json()["detail"]
    assert api.get("/api/cases/V06").json()["case"]["review_state"] == "awaiting_owner", "a refused proposal changes nothing"
    assert act(api, "/api/cases/V06/review", {"action": "propose_approve", "actor": "analyst",
                                                     "note": "  Same owner, separate GST registration  "}).status_code == 200
    r = act(api, "/api/cases/V06/review", {"action": "decline", "actor": "lead", "note": "no"})
    assert r.status_code == 400, "sending back needs a reason too"
    assert act(api, "/api/cases/V06/review", {"action": "confirm", "actor": "lead"}).status_code == 200, "confirming does not"
    notes = [(x["action"], x["note"]) for x in api.get("/api/cases/V06").json()["reviews"]]
    assert ("propose_approve", "Same owner, separate GST registration") in notes


def test_internal_case_needs_two_different_people(api):
    api.post("/api/runs", json={"sample": "V06"})
    d = wait(api, "V06")
    assert d["case"]["review_state"] == "awaiting_owner"
    assert act(api, "/api/cases/V06/review", {"action": "confirm", "actor": "lead"}).status_code == 400
    assert act(api, "/api/cases/V06/review", {"action": "propose_approve", "actor": "analyst", "note": REASON}).status_code == 200
    r = act(api, "/api/cases/V06/review", {"action": "confirm", "actor": "analyst"})
    assert r.status_code == 400 and "Maker-checker" in r.json()["detail"]
    r = act(api, "/api/cases/V06/review", {"action": "confirm", "actor": "lead"}).json()
    assert r["status"] == "approved" and r["review_state"] == "confirmed" and r["vendor_id"]
    assert any(v.get("source_case") == "V06" and v.get("approved_by_review") for v in api.get("/api/vendor-master").json())
    m = api.get("/api/metrics").json()
    assert m["touchless"] == m["approved"] - 1, "an approval a person made is not counted as touchless"


def test_send_back_returns_the_case_to_its_owner(api):
    api.post("/api/runs", json={"sample": "V06"})
    wait(api, "V06")
    act(api, "/api/cases/V06/review", {"action": "propose_reject", "actor": "analyst", "note": REASON})
    r = act(api, "/api/cases/V06/review", {"action": "decline", "actor": "lead", "note": REASON}).json()
    assert r["review_state"] == "awaiting_owner" and r["status"] == "pending"


def test_rejection_is_held_until_a_second_person_confirms(api):
    api.post("/api/runs", json={"sample": "V04"})
    wait(api, "V04")
    inbox = {i["case_id"]: i for i in api.get("/api/vendor-inbox").json()}
    assert inbox["V04"]["state"] == "Under review" and inbox["V04"]["message"] is None, "nothing is sent before confirmation"
    assert act(api, "/api/cases/V04/review", {"action": "bogus", "actor": "lead"}).status_code == 400
    r = act(api, "/api/cases/V04/review", {"action": "confirm", "actor": "lead"}).json()
    assert r["status"] == "rejected" and r["review_state"] == "confirmed"
    msg = {i["case_id"]: i for i in api.get("/api/vendor-inbox").json()}["V04"]
    assert msg["state"] == "Not approved" and msg["message"]
    assert "Sunrise" not in json.dumps(msg), "the rejection never names the business the GSTIN belongs to"


def test_vendor_inbox_shows_only_what_was_sent(api):
    inbox = api.get("/api/vendor-inbox").json()
    raw = json.dumps(inbox)
    for leak in ("findings", "evidence", "owner_question", "name_at_bank", "VIKRAM SETHI", "RAKESH MEHTA", "automated reviewer"):
        assert leak not in raw, leak
    states = {i["state"] for i in inbox}
    assert states <= {"Approved", "Not approved", "Action needed", "Under review"}
    for i in inbox:
        assert (i["token"] is not None) == (i["state"] == "Action needed")


# ------------------------------------------------------------------------------------------------ bank changes, re-checks
def _vendor(api, vid):
    return next(v for v in api.get("/api/vendor-master").json() if v["vendor_id"] == vid)


def test_an_approved_bank_change_updates_the_existing_vendor(api):
    """Two people approve a bank change after the phone check; the vendor keeps its ID and gets the new account.
    Nothing new is created, and re-running the case undoes it."""
    before = _vendor(api, "VND-0047")
    n_before = len(api.get("/api/vendor-master").json())
    api.post("/api/runs", json={"sample": "V36"})
    d = wait(api, "V36")
    assert (d["case"]["status"], d["case"]["primary_reason"], d["case"]["owner"]) == ("pending", "bank_change_callback", "Finance")
    assert [c for c in api.get("/api/cases").json() if c["id"] == "V36"][0]["request"] == {"type": "bank_change", "vendor_id": "VND-0047"}
    assert act(api, "/api/cases/V36/review", {"action": "propose_approve", "actor": "analyst", "note": REASON}).status_code == 200
    assert act(api, "/api/cases/V36/review", {"action": "confirm", "actor": "analyst"}).status_code == 400
    r = act(api, "/api/cases/V36/review", {"action": "confirm", "actor": "lead"}).json()
    assert r["status"] == "approved" and r["vendor_id"] == "VND-0047"
    after = _vendor(api, "VND-0047")
    new = json.loads((DATA_DIR / "submissions/V36/submission.json").read_text())["bank"]
    assert (after["bank_account_number"], after["ifsc"]) == (new["account_number"], new["ifsc"])
    assert after["previous_account"] == before["bank_account_number"] and after["bank_changed_on"]
    assert len(api.get("/api/vendor-master").json()) == n_before, "a bank change creates no new vendor"
    api.post("/api/runs", json={"sample": "V36"})
    wait(api, "V36")
    assert _vendor(api, "VND-0047")["bank_account_number"] == before["bank_account_number"], "re-running undoes the change"


def test_a_bank_change_reply_goes_only_to_the_email_on_file(api):
    api.post("/api/runs", json={"sample": "V37"})
    d = wait(api, "V37")
    assert d["case"]["primary_reason"] == "bank_change_suspicious"
    on_file = _vendor(api, "VND-0059")["contact_email"]
    inbox = {i["case_id"]: i for i in api.get("/api/vendor-inbox").json()}["V37"]
    assert inbox["email"] == on_file and "-payments" not in json.dumps(inbox)
    assert all(m["to"] == on_file for m in d["messages"])
    body = d["messages"][-1]["body"]
    assert "phone number we already have on file" in body and "RAKESH" not in body
    assert _vendor(api, "VND-0059")["bank_account_number"] != json.loads(
        (DATA_DIR / "submissions/V37/submission.json").read_text())["bank"]["account_number"], "payments stay on the old account"


def test_vendor_master_is_rechecked_against_the_registries(api):
    """Approved vendors whose registration lapsed, or who were debarred, after onboarding are flagged, not silently kept."""
    rows = api.get("/api/vendor-master").json()
    flagged = {r["vendor_id"]: r["alerts"] for r in rows if r["alerts"]}
    gst = {r["gstin"]: r for r in registry.tables()["gst"].values()}
    debarred = {d["pan"] for d in registry.tables()["debarred"]}
    for r in rows:
        g = gst.get(r["gstin"])
        lapsed = bool(g and g["status"] != "Active")
        assert (r["vendor_id"] in flagged) == (lapsed or r["pan"] in debarred), r["vendor_id"]
    assert any(a.startswith("GST ") for alerts in flagged.values() for a in alerts)
    assert flagged["VND-0099"] == ["Debarred since 2026-10-02"], "debarred a year after onboarding: flagged on the master"


def test_an_inoperative_pan_is_checked_again_from_the_fix_link(api, monkeypatch):
    """Nothing to upload: the vendor links PAN and Aadhaar elsewhere, then asks us to check again."""
    api.post("/api/runs", json={"sample": "V34"})
    d = wait(api, "V34")
    assert d["case"]["primary_reason"] == "pan_inoperative"
    token = d["fix_link"]["token"]
    view = api.get(f"/api/fix/{token}").json()
    assert [a["code"] for a in view["asks"]] == ["pan_inoperative"]
    real = registry.pan
    monkeypatch.setattr(registry, "pan", lambda p: {**real(p), "status": "Valid"} if real(p) else None)
    assert api.post(f"/api/fix/{token}", data={}).status_code == 200
    d = wait(api, "V34")
    assert d["case"]["status"] == "approved" and d["case"]["current_version"] == 2


# ------------------------------------------------------------------------------------------------ run all, re-runs, reset
def test_rerunning_an_approved_vendor_is_not_a_duplicate_of_itself(api):
    api.post("/api/runs", json={"sample": "V13"})
    first = wait(api, "V13")["case"]
    api.post("/api/runs", json={"sample": "V13"})
    again = wait(api, "V13")["case"]
    assert first["status"] == again["status"] == "approved"
    owned = [v for v in api.get("/api/vendor-master").json() if v.get("source_case") == "V13"]
    assert len(owned) == 1, "a re-run replaces the vendor record instead of adding a second one"


def test_run_all_runs_every_waiting_vendor_concurrently(api):
    api.post("/api/demo/reset")
    started = api.post("/api/runs/waiting").json()["started"]
    assert set(started) == DEMO
    time.sleep(0.2)
    for k in started:
        d = wait(api, k)
        assert (d["case"]["status"], d["case"]["primary_reason"]) == expected(k), k
    assert api.post("/api/runs/waiting").json()["started"] == []
    m = api.get("/api/metrics").json()
    assert m["cases"] == len(FIRST) and not [c for c in api.get("/api/cases").json() if c["status"] == "error"]


def test_reset_returns_to_the_starting_state(api):
    api.post("/api/demo/reset")
    assert api.get("/api/metrics").json()["cases"] == SEEDED
    assert not [v for v in api.get("/api/vendor-master").json() if v.get("source_case") in DEMO]
    assert {x["key"] for x in api.get("/api/samples").json() if x["case"] is None} == DEMO


# ------------------------------------------------------------------------------------------------ the site itself
def test_site_routes_serve_the_app(api):
    from app.config import WEB_DIST
    if not (WEB_DIST / "index.html").exists():
        pytest.skip("web/dist not built")
    for path in ("/", "/overview", "/cases/V13", "/fix/anything", "/portal"):
        r = api.get(path)
        assert r.status_code == 200 and "<div id=\"root\">" in r.text, path
    v = api.get("/media/vetted-overview.mp4", headers={"Range": "bytes=0-1023"})
    assert v.status_code in (200, 206) and v.headers["content-type"] == "video/mp4"
    assert api.get("/media/vetted-overview-poster.jpg").headers["content-type"] == "image/jpeg"


# ------------------------------------------------------------------------------------------------ accuracy and case file
def test_the_accuracy_page_api_runs_and_reports(api):
    r = api.post("/api/evaluation/run").json()
    assert r["state"] in ("running", "done")
    for _ in range(300):
        s = api.get("/api/evaluation").json()
        if s["state"] == "done":
            break
        time.sleep(0.1)
    assert s["state"] == "done" and s["result"]["matched"] == s["result"]["total"] == len(FIRST) + 1


def test_the_case_file_downloads_with_everything_an_auditor_needs(api):
    api.post("/api/runs", json={"sample": "V06"})
    wait(api, "V06")
    act(api, "/api/cases/V06/review", {"action": "propose_reject", "actor": "analyst", "note": "Same account as VND-0117"})
    r = api.get("/api/cases/V06/export")
    assert r.status_code == 200 and 'attachment; filename="V06-case-file.json"' == r.headers["content-disposition"]
    body = r.json()
    assert body["policy"]["buyer"] and body["runs"][-1]["result"]["findings"]
    assert body["reviews"][-1]["note"] == "Same account as VND-0117"
    assert api.get("/api/cases/NOPE/export").status_code == 404


# ------------------------------------------------------------------------------------------------ serving the frontend
def test_the_frontend_route_never_serves_files_outside_the_build(api, tmp_path, monkeypatch):
    """A public server must not hand out its own files: "../" in any spelling stays inside the build folder."""
    from app import main
    dist = tmp_path / "dist"
    (dist / "assets").mkdir(parents=True)
    (dist / "index.html").write_text("<!doctype html><title>app</title>")
    (dist / "logo.svg").write_text("<svg/>")
    (tmp_path / "secret.txt").write_text("TOP SECRET")
    monkeypatch.setattr(main, "WEB_DIST", dist)
    assert api.get("/logo.svg").text == "<svg/>"
    assert "<title>app</title>" in api.get("/cases/V01").text, "app routes get the app"
    for attack in ("/..%2Fsecret.txt", "/%2e%2e/secret.txt", "/..%2F..%2F..%2Fetc%2Fpasswd", "/%2e%2e%2f%2e%2e%2fREADME.md",
                   "/..%5csecret.txt", "/proc/self/environ"):
        r = api.get(attack)
        assert "TOP SECRET" not in r.text and "root:" not in r.text and "GEMINI" not in r.text, attack
    assert api.get("/api/no-such-thing").status_code == 404, "unknown API paths are a 404, not the app"
