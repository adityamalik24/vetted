"""Test setup, applied before any app module is imported.

- Every test session gets its own empty state folder, so tests never touch the demo database.
- OCR results are content-addressed (sha256 of the file), so by default the session starts from a copy of the
  local OCR cache and runs in about a minute. Set VETTED_COLD_OCR=1 to read every document from scratch.
  test_hygiene.py separately proves the cached reads still agree with the current parsing code.
- Live runs have no pauses, and the Claude API is never called: messages come from templates, so every
  run is deterministic and offline.
"""
import os
import shutil
import tempfile
from pathlib import Path

_STATE = Path(tempfile.mkdtemp(prefix="vetted-test-"))
os.environ["VETTED_STATE_DIR"] = str(_STATE)
os.environ["VETTED_STEP_DELAY"] = "0"
for _k in ("ANTHROPIC_API_KEY", "ANTHROPIC_AUTH_TOKEN"):
    os.environ.pop(_k, None)

_LOCAL_CACHE = Path(__file__).resolve().parents[1] / "state" / "ocr_cache.json"
if os.environ.get("VETTED_COLD_OCR") != "1" and _LOCAL_CACHE.exists():
    shutil.copy(_LOCAL_CACHE, _STATE / "ocr_cache.json")


def pytest_report_header(config):
    cold = os.environ.get("VETTED_COLD_OCR") == "1" or not _LOCAL_CACHE.exists()
    return f"vetted: state in {_STATE}; OCR {'from scratch (cold)' if cold else 'from the content-addressed cache'}"
