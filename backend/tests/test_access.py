"""Who may do what. The server decides from a signed session; the browser only asks to switch roles."""
import time

import pytest
from fastapi.testclient import TestClient

from app import main, registry, store
from app.main import app


@pytest.fixture(scope="module")
def api():
    with TestClient(app) as c:
        c.post("/api/demo/reset").raise_for_status()
        yield c
    store.reset()
    registry.reset_vendor_master()


def as_role(api, role):
    api.post("/api/session", json={"role": role}).raise_for_status()


def wait(api, case_id):
    for _ in range(600):
        d = api.get(f"/api/cases/{case_id}").json()
        if d["case"]["status"] != "running":
            return d
        time.sleep(0.05)


INTERNAL_READS = ["/api/cases", "/api/cases/V13", "/api/cases/V13/export", "/api/vendor-master", "/api/evaluation",
                  "/api/cases/V13/v/1/doc/pan_card"]
PUBLIC_READS = ["/api/meta", "/api/samples", "/api/metrics", "/api/health", "/api/session", "/api/vendor-inbox", "/api/test-companies"]


def test_no_session_is_the_analyst_view(api):
    api.cookies.clear()
    assert api.get("/api/session").json() == {"role": "analyst"}


def test_the_vendor_view_sees_only_what_a_vendor_may(api):
    as_role(api, "vendor")
    for path in PUBLIC_READS:
        assert api.get(path).status_code == 200, path
    for path in INTERNAL_READS:
        r = api.get(path)
        assert r.status_code == 403 and "internal" in r.json()["detail"], path
    run_id = api.get("/api/samples").json()  # public list of samples carries no internal data
    assert run_id
    assert api.post("/api/runs", json={"sample": "V13"}).status_code == 403
    assert api.post("/api/demo/reset").status_code == 403


def test_the_head_of_procurement_reads_everything_and_changes_nothing(api):
    as_role(api, "exec")
    for path in INTERNAL_READS + PUBLIC_READS:
        assert api.get(path).status_code == 200, path
    for path, body in [("/api/runs", {"sample": "V13"}), ("/api/runs/waiting", None), ("/api/demo/reset", None),
                       ("/api/evaluation/run", None), ("/api/cases/V10/review", {"action": "confirm"})]:
        r = api.post(path, json=body)
        assert r.status_code == 403 and "read only" in r.json()["detail"], path


def test_the_reviewer_is_the_session_never_the_request(api):
    as_role(api, "analyst")
    api.post("/api/runs", json={"sample": "V06"})
    wait(api, "V06")
    r = api.post("/api/cases/V06/review", json={"action": "propose_approve", "actor": "lead", "note": "Claiming to be the lead"})
    assert r.status_code == 403 and "acting as the Procurement analyst" in r.json()["detail"]
    assert api.post("/api/cases/V06/review", json={"action": "propose_approve", "note": "Same owner, checked"}).status_code == 200
    r = api.post("/api/cases/V06/review", json={"action": "confirm"})
    assert r.status_code == 400 and "Maker-checker" in r.json()["detail"], "the analyst can't confirm their own proposal"
    as_role(api, "lead")
    assert api.post("/api/cases/V06/review", json={"action": "confirm"}).json()["status"] == "approved"
    assert [x["actor"] for x in api.get("/api/cases/V06").json()["reviews"]] == ["analyst", "lead"]


@pytest.mark.parametrize("cookie", [
    "lead",                                    # no signature
    "lead.0000000000000000000000000000000",    # a made-up one
    "vendor." + "a" * 32,
    main._sign("lead") + "x",                  # tampered
    main._sign("admin").replace("admin", "lead"),
])
def test_a_forged_session_falls_back_to_the_default(api, cookie):
    api.cookies.clear()
    api.cookies.set(main.COOKIE, cookie)
    assert api.get("/api/session").json()["role"] == main.DEFAULT_ROLE
    api.cookies.clear()


def test_the_session_cookie_is_locked_down(api):
    r = api.post("/api/session", json={"role": "lead"})
    cookie = r.headers["set-cookie"].lower()
    assert "httponly" in cookie and "samesite=lax" in cookie and "path=/" in cookie
    https = api.post("/api/session", json={"role": "lead"}, headers={"x-forwarded-proto": "https"})
    assert "secure" in https.headers["set-cookie"].lower()
    assert api.post("/api/session", json={"role": "admin"}).status_code == 400
    as_role(api, "analyst")
