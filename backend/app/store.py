"""The database: PostgreSQL when DATABASE_URL is set, otherwise SQLite (same schema, same SQL).

Two kinds of tables:
- app state: cases, versions, runs, the event log (audit trail), messages, reviews, fix links, vendors added by
  approvals and approved bank-detail changes;
- reference data: the registries (GST, PAN, MCA, MSME, IFSC, bank verification), the debarred-supplier list and the
  buyer's vendor master. They are loaded from the dataset's CSV files when the database is first created, or when
  those files change; after that, everything is read from the database.

SQL is written once with ? placeholders; for PostgreSQL they become %s."""
from __future__ import annotations

import csv
import hashlib
import json
import logging
import sqlite3
import threading
import time
from contextlib import contextmanager

from .config import DATA_DIR, DATABASE_URL, DB_PATH

PG = bool(DATABASE_URL)
FLOAT = "DOUBLE PRECISION" if PG else "REAL"   # PostgreSQL's REAL is 4 bytes: too coarse for timestamps
SERIAL = "BIGSERIAL PRIMARY KEY" if PG else "INTEGER PRIMARY KEY AUTOINCREMENT"

APP_SCHEMA = f"""
CREATE TABLE IF NOT EXISTS cases (
  id TEXT PRIMARY KEY, submission_id TEXT, vendor_name TEXT, constitution TEXT, source TEXT,
  status TEXT, lane TEXT, primary_reason TEXT, owner TEXT, review_state TEXT,
  current_version INTEGER, created_at {FLOAT}, updated_at {FLOAT}, vendor_id TEXT);
CREATE TABLE IF NOT EXISTS versions (
  case_id TEXT, version INTEGER, submitted_at TEXT, base_dir TEXT, submission TEXT, changed TEXT,
  PRIMARY KEY (case_id, version));
CREATE TABLE IF NOT EXISTS runs (
  id TEXT PRIMARY KEY, case_id TEXT, version INTEGER, mode TEXT, state TEXT, started_at {FLOAT},
  finished_at {FLOAT}, duration_ms INTEGER, policy_version INTEGER, decision TEXT, result TEXT);
CREATE INDEX IF NOT EXISTS runs_case ON runs (case_id, version);
CREATE TABLE IF NOT EXISTS events (
  run_id TEXT, seq INTEGER, ts {FLOAT}, type TEXT, payload TEXT, PRIMARY KEY (run_id, seq));
CREATE TABLE IF NOT EXISTS messages (
  id {SERIAL}, case_id TEXT, version INTEGER, audience TEXT, subject TEXT, body TEXT, source TEXT, ts {FLOAT});
CREATE TABLE IF NOT EXISTS reviews (
  id {SERIAL}, case_id TEXT, action TEXT, actor TEXT, note TEXT, ts {FLOAT});
CREATE TABLE IF NOT EXISTS fix_links (
  token TEXT PRIMARY KEY, case_id TEXT, version INTEGER, created_at {FLOAT}, used_at {FLOAT});
CREATE TABLE IF NOT EXISTS vendor_bank_changes (
  source_case TEXT PRIMARY KEY, vendor_id TEXT, bank_account_number TEXT, ifsc TEXT, changed_on TEXT);
CREATE TABLE IF NOT EXISTS meta (key TEXT PRIMARY KEY, value TEXT);
CREATE TABLE IF NOT EXISTS schema_migrations (version INTEGER PRIMARY KEY, name TEXT, applied_at {FLOAT});
"""
APP_TABLES = ("cases", "versions", "runs", "events", "messages", "reviews", "fix_links")

# Reference data: table -> (CSV in the dataset, primary key). Columns come from the CSV header.
REFERENCE = {
    "gst_registry": ("registries/gstin_registry.csv", ["gstin"]),
    "pan_registry": ("registries/pan_registry.csv", ["pan"]),
    "mca_registry": ("registries/mca_registry.csv", ["cin_or_llpin"]),
    "msme_registry": ("registries/msme_registry.csv", ["msme_number"]),
    "ifsc_directory": ("registries/ifsc_directory.csv", ["ifsc"]),
    "bank_account_verification": ("registries/bank_account_verification.csv", ["ifsc", "account_number"]),
    "debarred_suppliers": ("registries/debarred_suppliers.csv", ["pan", "name"]),
    "vendor_master": ("company/vendor_master.csv", ["vendor_id"]),
}
# The vendor master also holds vendors approved here; these columns describe them (empty for the dataset's rows).
VENDOR_EXTRA = {"payment_terms_days": "INTEGER", "bank_locked": "INTEGER", "approved_by_review": "INTEGER", "source_case": "TEXT",
                "trial_of": "TEXT"}

log = logging.getLogger("vetted.store")
_local = threading.local()
_write_lock = threading.Lock()
_init_lock = threading.Lock()
_pool = None
_ready = False


# ------------------------------------------------------------------------------------------ connections
def _pg_args(args):
    """PostgreSQL text can't hold a NUL byte; strip it rather than fail (input is cleaned before this anyway)."""
    return tuple(a.replace("\x00", "") if isinstance(a, str) else a for a in args) if args else None


class _PgConn:
    """A pooled PostgreSQL connection that accepts the ? placeholders the app's SQL is written with."""
    def __init__(self, c):
        self.c = c

    def execute(self, sql, args=()):
        return self.c.execute(sql.replace("?", "%s"), _pg_args(args))


def _pg_pool():
    global _pool
    if _pool is None:
        from psycopg.rows import dict_row
        from psycopg_pool import ConnectionPool
        # check: a connection the server dropped (restart, idle timeout) is replaced before use, not handed out
        _pool = ConnectionPool(DATABASE_URL, min_size=1, max_size=10, open=True, timeout=30, check=ConnectionPool.check_connection,
                               kwargs={"row_factory": dict_row, "autocommit": True, "connect_timeout": 10})
    return _pool


def _sqlite() -> sqlite3.Connection:
    c = getattr(_local, "c", None)
    if c is None:
        c = sqlite3.connect(DB_PATH, check_same_thread=False, timeout=30)
        c.row_factory = sqlite3.Row
        c.execute("PRAGMA journal_mode=WAL")
        _local.c = c
    return c


@contextmanager
def _raw_tx():
    """One transaction: committed when the block ends, rolled back if it raises."""
    with _write_lock:
        if PG:
            with _pg_pool().connection() as c, c.transaction():
                yield _PgConn(c)
        else:
            c = _sqlite()
            try:
                yield c
                c.commit()
            except Exception:
                c.rollback()
                raise


def _transient() -> tuple[type[Exception], ...]:
    if PG:
        import psycopg
        import psycopg_pool
        return (psycopg.OperationalError, psycopg_pool.PoolTimeout)
    return (sqlite3.OperationalError,)


def _query(sql, args, tries: int = 3):
    """A read. Reads are safe to repeat, so a dropped connection or a busy database is retried with a short backoff."""
    for attempt in range(tries):
        try:
            if PG:
                with _pg_pool().connection() as c:
                    return c.execute(sql.replace("?", "%s"), _pg_args(args)).fetchall()
            return [dict(r) for r in _sqlite().execute(sql, args).fetchall()]
        except _transient() as e:
            if attempt == tries - 1:
                raise
            log.warning("database read failed (%s); retrying", e)
            time.sleep(0.2 * 2 ** attempt)


def close() -> None:
    """Close the connection pool (on shutdown), so a stopping server leaves no half-open connections behind."""
    global _pool
    if _pool is not None:
        _pool.close()
        _pool = None


# ------------------------------------------------------------------------------------------ public API
def backend() -> str:
    return "PostgreSQL" if PG else "SQLite"


def ready() -> None:
    """Create the schema and load the reference data once per process; every read and write calls this first."""
    global _ready
    if _ready:
        return
    with _init_lock:
        if _ready:
            return
        delay = 0.5
        for attempt in range(12):  # the database may still be starting (a fresh deploy, a restart): wait up to ~1 minute
            try:
                with _raw_tx() as c:
                    if PG:
                        c.execute(APP_SCHEMA)
                    else:
                        c.executescript(APP_SCHEMA)
                break
            except _transient() as e:
                if attempt == 11:
                    raise
                log.warning("database not reachable yet (%s); retrying in %.1fs", e, delay)
                time.sleep(delay)
                delay = min(delay * 2, 8)
        _load_reference()
        migrate()
        _ready = True


def init():
    ready()


@contextmanager
def tx():
    ready()
    with _raw_tx() as c:
        yield c


def rows(sql, *args) -> list[dict]:
    ready()
    return [dict(r) for r in _query(sql, args)]


def row(sql, *args) -> dict | None:
    r = rows(sql, *args)
    return r[0] if r else None


def reset():
    with tx() as c:
        for t in APP_TABLES:
            c.execute(f"DELETE FROM {t}")


def _get(r, key, i):
    return None if r is None else (r[key] if isinstance(r, dict) else r[i])


def event_hash(prev: str, run_id: str, seq: int, ts: float, type_: str, payload: str) -> str:
    """Each event's hash covers the previous one's, so editing, removing or reordering any event breaks every hash after it."""
    return hashlib.sha256(f"{prev}|{run_id}|{seq}|{ts:.6f}|{type_}|{payload}".encode()).hexdigest()


def add_event(run_id: str, type_: str, payload: dict):
    with tx() as c:
        last = c.execute("SELECT seq, hash FROM events WHERE run_id=? ORDER BY seq DESC LIMIT 1", (run_id,)).fetchone()
        seq, prev = (_get(last, "seq", 0) or 0) + 1, _get(last, "hash", 1) or ""
        ts, body = time.time(), json.dumps(payload)
        c.execute("INSERT INTO events (run_id, seq, ts, type, payload, prev_hash, hash) VALUES (?,?,?,?,?,?,?)",
                  (run_id, seq, ts, type_, body, prev, event_hash(prev, run_id, seq, ts, type_, body)))


def verify_events(run_id: str) -> dict:
    """Recompute a run's hash chain. Returns {ok, events, broken_at}."""
    prev, n = "", 0
    for e in rows("SELECT seq, ts, type, payload, prev_hash, hash FROM events WHERE run_id=? ORDER BY seq", run_id):
        n += 1
        if e["seq"] != n or e["prev_hash"] != prev or e["hash"] != event_hash(prev, run_id, e["seq"], e["ts"], e["type"], e["payload"]):
            return {"ok": False, "events": n, "broken_at": e["seq"]}
        prev = e["hash"]
    return {"ok": True, "events": n, "broken_at": None, "last_hash": prev}


def events_after(run_id: str, seq: int):
    out = rows("SELECT seq, ts, type, payload FROM events WHERE run_id=? AND seq>? ORDER BY seq", run_id, seq)
    for e in out:
        e["payload"] = json.loads(e["payload"])
    return out


# ------------------------------------------------------------------------------------------ reference data
def dataset_fingerprint() -> str:
    h = hashlib.sha256()
    for rel, _ in REFERENCE.values():
        h.update(rel.encode())
        h.update((DATA_DIR / rel).read_bytes())
    return h.hexdigest()[:16]


def _csv(rel: str) -> tuple[list[str], list[dict]]:
    with open(DATA_DIR / rel, newline="", encoding="utf-8") as f:
        r = csv.DictReader(f)
        return list(r.fieldnames or []), list(r)


# ------------------------------------------------------------------------------------------ migrations
# Versioned and applied once each, in order, recorded in schema_migrations. Each is safe to re-run, so a database
# from any earlier version (or created half-way through a failed deploy) ends up the same.
def _add_columns(c, table: str, cols: dict[str, str]) -> None:
    have = _columns(c, table)
    for col, typ in cols.items():
        if have and col not in have:
            c.execute(f"ALTER TABLE {table} ADD COLUMN {col} {typ}")


MIGRATIONS = [
    (1, "vendor master: columns for vendors approved here", lambda c: _add_columns(c, "vendor_master", VENDOR_EXTRA)),
    (2, "runs: a durable queue (claim, heartbeat, attempts, error)",
     lambda c: _add_columns(c, "runs", {"claimed_by": "TEXT", "heartbeat": FLOAT, "attempts": "INTEGER", "error": "TEXT"})),
    (3, "events: a hash chain for a tamper-evident audit trail",
     lambda c: _add_columns(c, "events", {"prev_hash": "TEXT", "hash": "TEXT"})),
    (4, "runs: index for the queue", lambda c: c.execute("CREATE INDEX IF NOT EXISTS runs_queue ON runs (state, claimed_by, started_at)")),
]


def migrate() -> list[int]:
    applied = []
    with _raw_tx() as c:
        done = {_get(r, "version", 0) for r in c.execute("SELECT version FROM schema_migrations").fetchall()}
    for version, name, fn in MIGRATIONS:
        if version in done:
            continue
        with _raw_tx() as c:
            fn(c)
            c.execute("INSERT INTO schema_migrations (version, name, applied_at) VALUES (?,?,?)", (version, name, time.time()))
        applied.append(version)
        log.info("migration %s applied: %s", version, name)
    return applied


def schema_version() -> int:
    r = row("SELECT MAX(version) AS v FROM schema_migrations")
    return (r or {}).get("v") or 0


def _columns(c, table: str) -> set[str]:
    if PG:
        got = c.execute("SELECT column_name FROM information_schema.columns WHERE table_name=?", (table,)).fetchall()
        return {r["column_name"] for r in got}
    return {r[1] for r in c.execute(f"PRAGMA table_info({table})").fetchall()}


def _load_reference() -> None:
    """(Re)load the reference tables from the dataset when they are missing or the CSV files have changed.
    Vendors approved in this deployment stay; bank changes stay. A changed dataset replaces only its own rows."""
    fp = dataset_fingerprint()
    with _raw_tx() as c:
        have = c.execute("SELECT value FROM meta WHERE key='dataset'").fetchone()
        have = (have["value"] if isinstance(have, dict) else have[0]) if have else None
        if have == fp:
            return
        for table, (rel, key) in REFERENCE.items():
            cols, data = _csv(rel)
            defs = [f"{col} TEXT" for col in cols]
            if table == "vendor_master":
                defs += [f"{col} {typ}" for col, typ in VENDOR_EXTRA.items()]
            c.execute(f"CREATE TABLE IF NOT EXISTS {table} ({', '.join(defs)}, PRIMARY KEY ({', '.join(key)}))")
            if table == "vendor_master":
                c.execute("DELETE FROM vendor_master WHERE source_case IS NULL")
            else:
                c.execute(f"DELETE FROM {table}")
            marks = ", ".join("?" for _ in cols)
            sql = f"INSERT INTO {table} ({', '.join(cols)}) VALUES ({marks})"
            for r in data:
                c.execute(sql, tuple(r[col] for col in cols))
        c.execute("DELETE FROM meta WHERE key='dataset'")
        c.execute("INSERT INTO meta (key, value) VALUES ('dataset', ?)", (fp,))
