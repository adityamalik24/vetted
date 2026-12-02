"""Load test: many people reading at once while new vendors apply, against a running server.

    .venv/bin/python loadtest.py http://localhost:8799 --users 30 --seconds 30 --applications 25

Phase 1: --users concurrent readers browse the internal screens for --seconds (cases, a case, metrics, the vendor
master, health). Phase 2: --applications new vendors apply at the same moment (the eight test companies in turn)
while the readers keep going, and every one must reach a decision with an intact audit trail.
Exits non-zero if any request failed with a server error, any run ended in error, or the audit trail of any run
doesn't verify."""
import argparse
import json
import random
import statistics
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor

import requests


def pct(xs, p):
    xs = sorted(xs)
    return xs[min(len(xs) - 1, int(len(xs) * p))] if xs else 0


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("base")
    ap.add_argument("--users", type=int, default=30)
    ap.add_argument("--seconds", type=int, default=30)
    ap.add_argument("--applications", type=int, default=25)
    a = ap.parse_args()
    base = a.base.rstrip("/")
    cases = [c["id"] for c in requests.get(f"{base}/api/cases", timeout=30).json()]
    tests = requests.get(f"{base}/api/test-companies", timeout=30).json()
    reads = [("/api/cases", 4), ("/api/metrics", 2), ("/api/vendor-master", 1), ("/api/health", 1), ("CASE", 4)]
    lat, codes, lock, stop = {}, {}, threading.Lock(), threading.Event()

    def reader():
        s = requests.Session()
        while not stop.is_set():
            path = random.choices([p for p, _ in reads], [w for _, w in reads])[0]
            if path == "CASE":
                path = f"/api/cases/{random.choice(cases)}"
            t0 = time.time()
            try:
                code = s.get(base + path, timeout=30).status_code
            except requests.RequestException:
                code = "conn"
            key = path if not path.startswith("/api/cases/") else "/api/cases/{id}"
            with lock:
                lat.setdefault(key, []).append((time.time() - t0) * 1000)
                codes[code] = codes.get(code, 0) + 1

    def apply(i):
        t = tests[i % len(tests)]
        form = {**t["form"], "information_is_true": True}
        t0 = time.time()
        r = requests.post(f"{base}/api/applications", timeout=60,
                          data={"form": json.dumps(form), "test_company": t["key"], "use_test_docs": ",".join(t["documents"])})
        return t, r, time.time() - t0

    t_start = time.time()
    with ThreadPoolExecutor(a.users + a.applications) as pool:
        readers = [pool.submit(reader) for _ in range(a.users)]
        time.sleep(a.seconds / 2)
        applied = list(pool.map(apply, range(a.applications)))  # all at once, mid-way through the reading
        time.sleep(a.seconds / 2)
        stop.set()
        for r in readers:
            r.result()
    elapsed = time.time() - t_start

    # every application must reach its decision
    ok_apps = [(t, r.json()) for t, r, _ in applied if r.status_code == 200]
    refused = [r.status_code for _, r, _ in applied if r.status_code != 200]
    pending = {x["run_id"]: (t, x["case_id"]) for t, x in ok_apps}
    t_dec, deadline, finished = time.time(), time.time() + 300, {}
    while pending and time.time() < deadline:
        for run_id, (t, case_id) in list(pending.items()):
            d = requests.get(f"{base}/api/cases/{case_id}", timeout=30).json()
            run = next(r for r in d["runs"] if r["id"] == run_id)
            if run["state"] != "running":
                finished[run_id] = (t, run, time.time() - t_dec)
                del pending[run_id]
        time.sleep(0.5)
    wrong = [(t["key"], run["state"], (run.get("decision") or {}).get("primary_reason")) for t, run, _ in finished.values()
             if run["state"] != "done" or run["decision"]["primary_reason"] != t["expected_reason"]]
    broken = [rid for rid in finished if not requests.get(f"{base}/api/runs/{rid}/verify", timeout=30).json()["ok"]]

    total = sum(codes.values())
    print(f"\nRead load: {a.users} users for {a.seconds}s -> {total} requests ({total / elapsed:.0f}/s)")
    print(f"{'endpoint':22} {'n':>6} {'p50 ms':>8} {'p95 ms':>8} {'p99 ms':>8}")
    for k, xs in sorted(lat.items()):
        print(f"{k:22} {len(xs):>6} {statistics.median(xs):>8.0f} {pct(xs, .95):>8.0f} {pct(xs, .99):>8.0f}")
    print(f"status codes: {dict(sorted(codes.items(), key=str))}")
    sub_lat = [s for _, r, s in applied if r.status_code == 200]
    print(f"\nApplications: {len(applied)} at once -> {len(ok_apps)} accepted, refused {refused or 'none'}; "
          f"submit p95 {pct(sub_lat, .95) * 1000:.0f} ms")
    if finished:
        print(f"decided {len(finished)}/{len(ok_apps)}; last decision {max(s for *_, s in finished.values()):.1f}s after submitting")
    print(f"wrong outcomes: {wrong or 'none'}; audit trails broken: {broken or 'none'}; still running: {len(pending)}")
    server_errors = sum(n for c, n in codes.items() if c == "conn" or (isinstance(c, int) and c >= 500))
    bad = server_errors or wrong or broken or pending or any(c >= 500 for c in refused)
    print("\nRESULT:", "FAIL" if bad else "PASS")
    sys.exit(1 if bad else 0)


if __name__ == "__main__":
    main()
