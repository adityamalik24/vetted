"""What happens when things go wrong: crashes mid-run, failures, races, bad files, a busy or broken database,
floods of requests, and tampering with the audit trail. Runs on SQLite and on PostgreSQL."""
import threading
import time
import uuid

import pytest
from fastapi.testclient import TestClient

from app import docreader, pipeline, registry, service, store
from app.main import app


@pytest.fixture(scope="module")
def api():
    with TestClient(app) as c:
        c.post("/api/demo/reset").raise_for_status()
        yield c
    # leave nothing behind for the pipeline-only tests that share this process
    store.reset()
    registry.reset_vendor_master()


def wait_run(run_id, timeout=60):
    t0 = time.time()
    while time.time() - t0 < timeout:
        r = store.row("SELECT * FROM runs WHERE id=?", run_id)
        if r["state"] != "running":
            return r
        time.sleep(0.05)
    raise AssertionError(f"{run_id} still running")


def orphan_run(case="V13", attempts=1, heartbeat_age=600):
    """A run some other process claimed and then died holding: claimed, no recent heartbeat."""
    service.start_sample(case, live=False)
    run_id = f"R-{case}-orphan-{uuid.uuid4().hex[:6]}"
    with store.tx() as c:
        c.execute("INSERT INTO runs (id, case_id, version, mode, state, started_at, policy_version, claimed_by, heartbeat, attempts) "
                  "VALUES (?,?,?,?,?,?,?,?,?,?)", (run_id, case, 1, "fast", "running", time.time(), 1, "dead-host-1-abc",
                                                   time.time() - heartbeat_age, attempts))
        c.execute("UPDATE cases SET status='running' WHERE id=?", (case,))
    return run_id


# ------------------------------------------------------------------------------------------------ crashes and retries
def test_a_run_abandoned_by_a_dead_process_is_finished_by_another(api):
    run_id = orphan_run()
    assert service.sweep_stale_runs() >= 1
    r = wait_run(run_id)
    assert r["state"] == "done" and r["attempts"] == 2 and r["claimed_by"] == service.PROCESS
    assert store.row("SELECT status FROM cases WHERE id='V13'")["status"] == "approved"
    assert store.verify_events(run_id)["ok"]


def test_a_run_with_a_recent_heartbeat_is_left_alone(api):
    run_id = orphan_run(heartbeat_age=1)
    service.sweep_stale_runs()
    assert store.row("SELECT claimed_by FROM runs WHERE id=?", run_id)["claimed_by"] == "dead-host-1-abc"
    with store.tx() as c:  # tidy up: let it be recovered
        c.execute("UPDATE runs SET heartbeat=0 WHERE id=?", (run_id,))
    service.sweep_stale_runs()
    wait_run(run_id)


def test_a_run_that_keeps_dying_is_given_up_and_says_so(api):
    run_id = orphan_run(attempts=service.MAX_ATTEMPTS)
    service.sweep_stale_runs()
    r = store.row("SELECT * FROM runs WHERE id=?", run_id)
    assert r["state"] == "error" and "too many times" in r["error"]
    assert store.row("SELECT status FROM cases WHERE id='V13'")["status"] == "error"
    service.start_sample("V13", live=False)  # running it again recovers the case


def test_a_temporary_failure_is_retried(api, monkeypatch):
    real, calls = pipeline.run, []

    def flaky(*a, **k):
        calls.append(1)
        if len(calls) == 1:
            raise ConnectionError("registry timed out")
        return real(*a, **k)
    monkeypatch.setattr(pipeline, "run", flaky)
    started = service.start_sample("V13", live=True)
    r = wait_run(started["run_id"])
    assert r["state"] == "done" and len(calls) == 2
    types = [e["type"] for e in store.events_after(started["run_id"], 0)]
    assert types[0] == "start" and "retry" in types and types[-1] == "done" and types.count("start") == 2
    assert store.verify_events(started["run_id"])["ok"]


def test_a_bug_is_not_retried_and_gives_a_reference(api, monkeypatch):
    monkeypatch.setattr(pipeline, "run", lambda *a, **k: (_ for _ in ()).throw(KeyError("vendor")))
    started = service.start_sample("V13", live=True)
    r = wait_run(started["run_id"])
    assert r["state"] == "error" and r["attempts"] == 1 and r["error"].startswith("ERR-")
    last = store.events_after(started["run_id"], 0)[-1]
    assert last["type"] == "error" and last["payload"]["reference"] in last["payload"]["message"]
    monkeypatch.undo()
    service.start_sample("V13", live=False)


def test_workers_stop_gracefully_and_start_again():
    service.stop_workers(timeout=10)
    assert service.workers_alive() == 0
    service.ensure_workers()
    assert service.workers_alive() == service.WORKERS


# ------------------------------------------------------------------------------------------------ races
def test_two_people_confirming_at_the_same_moment_decide_it_once(api):
    service.start_sample("V06", live=False)
    service.review("V06", "propose_approve", "analyst", "Same owner, checked by phone")
    barrier, results = threading.Barrier(2), []

    def confirm():
        barrier.wait()
        try:
            service.review("V06", "confirm", "lead")
            results.append("ok")
        except ValueError as e:
            results.append(str(e))
    threads = [threading.Thread(target=confirm) for _ in range(2)]
    [t.start() for t in threads]
    [t.join() for t in threads]
    assert results.count("ok") == 1 and any("just acted" in r for r in results if r != "ok")
    assert len([r for r in store.rows("SELECT * FROM vendor_master WHERE source_case='V06'")]) == 1
    assert [r["action"] for r in store.rows("SELECT action FROM reviews WHERE case_id='V06' ORDER BY id")] == ["propose_approve", "confirm"]


def test_a_made_up_reviewer_is_refused(api):
    service.start_sample("V06", live=False)
    with pytest.raises(ValueError, match="Unknown reviewer"):
        service.review("V06", "propose_approve", "lead2", "Pretending to be a second person")


# ------------------------------------------------------------------------------------------------ bad files
def test_ocr_that_runs_out_of_time_asks_for_a_clearer_copy(tmp_path, monkeypatch):
    from PIL import Image
    p = tmp_path / "scan.png"
    Image.new("RGB", (400, 300), (250, 250, 250)).save(p)
    def slow(*a, **k):
        raise RuntimeError("Tesseract process timeout")
    monkeypatch.setattr(docreader.pytesseract, "image_to_string", slow)
    r = docreader.read(p)
    assert r["failed"] == "timeout" and not r["readable"]
    assert docreader._cache().get(r["sha"]) is None, "a timeout is not remembered: the next try reads again"


def test_a_file_that_wont_decode_never_crashes_a_run(tmp_path):
    p = tmp_path / "pan_card.png"
    p.write_bytes(b"\x89PNG\r\n\x1a\n" + b"\x00garbage" * 50)
    assert docreader.read(p)["failed"] == "unreadable"
    from support import load
    from app import registry
    from app.config import DATA_DIR
    sub = load("submissions/V01")
    base = DATA_DIR / "submissions/V01"
    sub["documents"] = [d if d["type"] != "pan_card" else {"type": "pan_card", "file": str(p)} for d in sub["documents"]]
    d = pipeline.run(sub, base, registry.policy(), lambda *a: None)["decision"]
    assert d["status"] == "pending" and "couldn't read your PAN card" in d["vendor_asks"][0]["ask"]


# ------------------------------------------------------------------------------------------------ the database
def test_a_dropped_database_connection_on_a_read_is_retried(monkeypatch):
    real, failed = store._sqlite, []
    if store.PG:
        real_pool = store._pg_pool

        class Flaky:
            def connection(self):
                if not failed:
                    failed.append(1)
                    import psycopg
                    raise psycopg.OperationalError("server closed the connection unexpectedly")
                return real_pool().connection()
        monkeypatch.setattr(store, "_pg_pool", lambda: Flaky())
    else:
        def flaky():
            if not failed:
                failed.append(1)
                import sqlite3
                raise sqlite3.OperationalError("database is locked")
            return real()
        monkeypatch.setattr(store, "_sqlite", flaky)
    assert store.row("SELECT 1 AS one")["one"] == 1 and failed == [1]


# ------------------------------------------------------------------------------------------------ the API under stress
def test_health_reports_ok_and_says_what_is_wrong_when_not(api, monkeypatch):
    h = api.get("/api/health")
    assert h.status_code == 200 and h.json()["status"] == "ok" and h.json()["workers"] >= 1 and h.json()["ocr"]
    assert h.json()["schema_version"] == max(v for v, _, _ in store.MIGRATIONS)
    monkeypatch.setattr(service, "workers_alive", lambda: 0)
    bad = api.get("/api/health")
    assert bad.status_code == 503 and "no run workers" in bad.json()["problems"]
    monkeypatch.undo()
    monkeypatch.setattr(store, "schema_version", lambda: (_ for _ in ()).throw(RuntimeError("db down")))
    bad = api.get("/api/health")
    assert bad.status_code == 503 and bad.json()["problems"][0].startswith("database")


def test_too_many_writes_from_one_visitor_are_slowed_down(api, monkeypatch):
    from app import main
    monkeypatch.setattr(main, "RATE_LIMITS", [(p, b, 2 if b == "evaluation" else n) for p, b, n in main.RATE_LIMITS])
    codes = [api.post("/api/evaluation/run").status_code for _ in range(3)]
    assert codes == [200, 200, 429]
    assert api.post("/api/evaluation/run", headers={"x-forwarded-for": "198.51.100.7"}).status_code == 200, "others aren't blocked"
    assert api.get("/api/evaluation").status_code == 200, "reads are never limited"


def test_an_unexpected_error_is_a_short_message_with_a_reference(api, monkeypatch):
    monkeypatch.setattr(service, "metrics", lambda: 1 / 0)
    r = api.get("/api/metrics")
    assert r.status_code == 500 and r.json()["detail"].startswith("Something went wrong on our side. Reference ERR-")
    assert "Traceback" not in r.text and "ZeroDivision" not in r.text
    assert r.headers["x-request-id"]
    assert api.get("/api/meta", headers={"x-request-id": "trace-me"}).headers["x-request-id"] == "trace-me"


# ------------------------------------------------------------------------------------------------ the audit trail
def test_editing_any_audit_event_is_detected(api):
    started = service.start_sample("V05", live=False)
    run_id = started["run_id"]
    ok = api.get(f"/api/runs/{run_id}/verify").json()
    assert ok["ok"] and ok["events"] > 10
    with store.tx() as c:
        c.execute("UPDATE events SET payload=payload || ' ' WHERE run_id=? AND seq=5", (run_id,))  # one extra space
    bad = api.get(f"/api/runs/{run_id}/verify").json()
    assert not bad["ok"] and bad["broken_at"] == 5
    with store.tx() as c:
        c.execute("DELETE FROM events WHERE run_id=? AND seq=7", (run_id,))
    service.start_sample("V05", live=False)
    assert api.get("/api/runs/nope/verify").status_code == 404


# ------------------------------------------------------------------------------------------------ registry outages
@pytest.fixture
def breakers():
    for b in registry.BREAKERS.values():
        b.failures, b.opened_at = 0, None
    yield registry.BREAKERS
    for b in registry.BREAKERS.values():
        b.failures, b.opened_at = 0, None


@pytest.mark.parametrize("down", ["gst", "pan", "bank", "debarred"])
def test_a_registry_outage_never_approves(breakers, monkeypatch, down):
    from support import load
    from app.config import DATA_DIR
    monkeypatch.setenv("VETTED_REGISTRY_OUTAGE", down)
    d = pipeline.run(load("submissions/V01"), DATA_DIR / "submissions/V01", registry.policy(), lambda *a: None)["decision"]
    assert (d["status"], d["lane"], d["primary_reason"], d["owner"]) == ("pending", "internal", "registry_unavailable", "Operations")
    assert registry.LABELS[down] in d["owner_question"]


def test_the_breaker_opens_after_repeated_failures_and_recovers(breakers, monkeypatch):
    calls = []

    def broken(*a):
        calls.append(1)
        raise ConnectionError("timed out")
    b = breakers["gst"]
    for _ in range(registry.FAIL_LIMIT):
        with pytest.raises(registry.RegistryUnavailable):
            b.call(broken)
    assert b.state() == "open" and len(calls) == registry.FAIL_LIMIT
    with pytest.raises(registry.RegistryUnavailable, match="circuit open"):
        b.call(broken)
    assert len(calls) == registry.FAIL_LIMIT, "an open breaker doesn't call the registry at all"
    b.opened_at -= registry.COOL_OFF + 1
    assert b.state() == "half-open"
    assert b.call(lambda: "back") == "back" and b.state() == "closed" and b.failures == 0
    for _ in range(registry.FAIL_LIMIT - 1):  # a half-open breaker that fails once is open again at once
        with pytest.raises(registry.RegistryUnavailable):
            b.call(broken)
    b.opened_at = time.time() - registry.COOL_OFF - 1
    with pytest.raises(registry.RegistryUnavailable):
        b.call(broken)
    assert b.state() == "open"


def quiet(timeout=60):
    """Wait until no run or evaluation is working in the background (their lookups would reset a breaker)."""
    from app import evaluation
    t0 = time.time()
    while time.time() - t0 < timeout:
        if not store.row("SELECT COUNT(*) AS n FROM runs WHERE state='running'")["n"] and evaluation.status()["state"] != "running":
            return
        time.sleep(0.1)


def test_health_and_the_vendor_master_report_an_outage(api, breakers, monkeypatch):
    quiet()
    breakers["mca"].opened_at = time.time()
    h = api.get("/api/health").json()
    assert h["registries"]["mca"] == "open" and h["status"] == "ok", "a registry outage is reported, not fatal"
    monkeypatch.setenv("VETTED_REGISTRY_OUTAGE", "gst")
    rows = api.get("/api/vendor-master").json()
    assert all(any(a.startswith("Not re-checked") for a in r["alerts"]) for r in rows)


def test_a_spoofed_forwarded_for_header_cannot_dodge_the_limits(api, monkeypatch):
    """A client can put anything first in X-Forwarded-For; only the entry our proxy added (the last) is believed."""
    from app import main
    monkeypatch.setattr(main, "RATE_LIMITS", [(p, b, 2 if b == "evaluation" else n) for p, b, n in main.RATE_LIMITS])
    real = {"x-forwarded-for": "203.0.113.50"}
    codes = [api.post("/api/evaluation/run", headers={"x-forwarded-for": f"10.0.0.{i}, 203.0.113.50"}).status_code for i in range(3)]
    assert codes == [200, 200, 429], "a made-up first hop doesn't buy a fresh budget"
    assert api.post("/api/evaluation/run", headers=real).status_code == 429


def test_invisible_characters_cannot_open_a_breaker_for_everyone(api, breakers):
    """Found by fuzzing: on PostgreSQL a NUL byte in a GSTIN made the lookup fail, three of those opened the GST
    breaker, and for 30 seconds every vendor waited. Now the input is cleaned, a malformed key is never looked up,
    and only real outages count."""
    import json
    service._recent.clear()
    co = {c["key"]: c for c in api.get("/api/test-companies").json()}["T01"]
    for _ in range(registry.FAIL_LIMIT + 2):
        form = {**co["form"], "information_is_true": True}
        form["vendor"] = {**form["vendor"], "gstin": "27AB\x00\x01CD", "legal_name": "Nul\x00 Traders"}
        r = api.post("/api/applications", data={"form": json.dumps(form), "test_company": "T01", "use_test_docs": ",".join(co["documents"])})
        assert r.status_code == 200
        run = wait_run(r.json()["run_id"])
        assert run["state"] == "done"
    assert breakers["gst"].state() == "closed" and breakers["gst"].failures == 0
    assert registry.gst("27AB\x00CD") is None
    case = store.row("SELECT vendor_name FROM cases WHERE id=?", r.json()["case_id"])
    assert case["vendor_name"] == "Nul Traders", "control characters are dropped at the door"


def test_a_bug_or_bad_input_is_not_counted_as_an_outage(breakers):
    b = breakers["pan"]
    for _ in range(registry.FAIL_LIMIT + 1):
        with pytest.raises(ValueError):
            b.call(lambda: (_ for _ in ()).throw(ValueError("bad input")))
    assert b.state() == "closed"
