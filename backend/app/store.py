"""SQLite storage: cases, versions, runs, the event log (audit trail), messages, reviews, fix links."""
import json
import sqlite3
import threading
import time
from contextlib import contextmanager

from .config import DB_PATH

SCHEMA = """
CREATE TABLE IF NOT EXISTS cases (
  id TEXT PRIMARY KEY, submission_id TEXT, vendor_name TEXT, constitution TEXT, source TEXT,
  status TEXT, lane TEXT, primary_reason TEXT, owner TEXT, review_state TEXT,
  current_version INTEGER, created_at REAL, updated_at REAL, vendor_id TEXT);
CREATE TABLE IF NOT EXISTS versions (
  case_id TEXT, version INTEGER, submitted_at TEXT, base_dir TEXT, submission TEXT, changed TEXT,
  PRIMARY KEY (case_id, version));
CREATE TABLE IF NOT EXISTS runs (
  id TEXT PRIMARY KEY, case_id TEXT, version INTEGER, mode TEXT, state TEXT, started_at REAL,
  finished_at REAL, duration_ms INTEGER, policy_version INTEGER, decision TEXT, result TEXT);
CREATE TABLE IF NOT EXISTS events (
  run_id TEXT, seq INTEGER, ts REAL, type TEXT, payload TEXT, PRIMARY KEY (run_id, seq));
CREATE TABLE IF NOT EXISTS messages (
  id INTEGER PRIMARY KEY AUTOINCREMENT, case_id TEXT, version INTEGER, audience TEXT, subject TEXT,
  body TEXT, source TEXT, ts REAL);
CREATE TABLE IF NOT EXISTS reviews (
  id INTEGER PRIMARY KEY AUTOINCREMENT, case_id TEXT, action TEXT, actor TEXT, note TEXT, ts REAL);
CREATE TABLE IF NOT EXISTS fix_links (
  token TEXT PRIMARY KEY, case_id TEXT, version INTEGER, created_at REAL, used_at REAL);
"""

_local = threading.local()
_write_lock = threading.Lock()


def conn() -> sqlite3.Connection:
    c = getattr(_local, "c", None)
    if c is None:
        c = sqlite3.connect(DB_PATH, check_same_thread=False, timeout=30)
        c.row_factory = sqlite3.Row
        c.execute("PRAGMA journal_mode=WAL")
        _local.c = c
    return c


def init():
    with _write_lock:
        conn().executescript(SCHEMA)
        conn().commit()


@contextmanager
def tx():
    with _write_lock:
        c = conn()
        try:
            yield c
            c.commit()
        except Exception:
            c.rollback()
            raise


def reset():
    with tx() as c:
        for t in ("cases", "versions", "runs", "events", "messages", "reviews", "fix_links"):
            c.execute(f"DELETE FROM {t}")


def rows(sql, *args):
    return [dict(r) for r in conn().execute(sql, args).fetchall()]


def row(sql, *args):
    r = conn().execute(sql, args).fetchone()
    return dict(r) if r else None


def add_event(run_id: str, type_: str, payload: dict):
    with tx() as c:
        seq = c.execute("SELECT COALESCE(MAX(seq), 0) + 1 FROM events WHERE run_id=?", (run_id,)).fetchone()[0]
        c.execute("INSERT INTO events VALUES (?,?,?,?,?)", (run_id, seq, time.time(), type_, json.dumps(payload)))


def events_after(run_id: str, seq: int):
    out = rows("SELECT seq, ts, type, payload FROM events WHERE run_id=? AND seq>? ORDER BY seq", run_id, seq)
    for e in out:
        e["payload"] = json.loads(e["payload"])
    return out
