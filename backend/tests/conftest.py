"""Test setup, applied before any app module is imported.

- Every test session gets its own empty state folder, so tests never touch the demo database.
- OCR results are content-addressed (sha256 of the file), so by default the session starts from a copy of the
  local OCR cache and runs in about a minute. Set VETTED_COLD_OCR=1 to read every document from scratch.
  test_hygiene.py separately proves the cached reads still agree with the current parsing code.
- Live runs have no pauses, and the Gemini API is never called: messages come from templates, so every
  run is deterministic and offline.
"""
import logging
import os
import shutil
import tempfile
from pathlib import Path

_STATE = Path(tempfile.mkdtemp(prefix="vetted-test-"))
os.environ["VETTED_STATE_DIR"] = str(_STATE)
os.environ["VETTED_STEP_DELAY"] = "0"
for _k in ("GEMINI_API_KEY", "GOOGLE_API_KEY"):
    os.environ.pop(_k, None)

# Tests delete and rewrite data, so they never use a DATABASE_URL from the environment. By default they run on
# SQLite in the session's state folder; VETTED_TEST_PG=1 starts a throwaway PostgreSQL server (pgserver) instead.
os.environ.pop("DATABASE_URL", None)
logging.getLogger("pgserver").setLevel(logging.WARNING)  # its start/stop chatter is not test output
_PG = None
if os.environ.get("VETTED_TEST_PG") == "1":
    import pgserver
    _PG = pgserver.get_server(Path(tempfile.mkdtemp(prefix="vetted-pg-")), cleanup_mode="delete")
    os.environ["DATABASE_URL"] = _PG.get_uri()

_LOCAL_CACHE = Path(__file__).resolve().parents[1] / "state" / "ocr_cache.json"
if os.environ.get("VETTED_COLD_OCR") != "1" and _LOCAL_CACHE.exists():
    shutil.copy(_LOCAL_CACHE, _STATE / "ocr_cache.json")


def pytest_report_header(config):
    cold = os.environ.get("VETTED_COLD_OCR") == "1" or not _LOCAL_CACHE.exists()
    db = "PostgreSQL (throwaway server)" if _PG else "SQLite"
    return f"vetted: {db}; state in {_STATE}; OCR {'from scratch (cold)' if cold else 'from the content-addressed cache'}"


import pytest  # noqa: E402


@pytest.fixture(autouse=True)
def _fresh_rate_limits():
    """Rate limits protect the public demo; each test starts with a clean budget."""
    from app import main, service
    main._hits.clear()
    service._recent.clear()


def pytest_sessionfinish(session, exitstatus):
    """Stop the run workers and close the database before the throwaway PostgreSQL server shuts down."""
    try:
        import time
        from app import evaluation, service, store
        for _ in range(100):  # a background evaluation a test started may still be reading
            if evaluation.status()["state"] != "running":
                break
            time.sleep(0.1)
        service.stop_workers(timeout=5)
        store.close()
    except Exception:
        pass
