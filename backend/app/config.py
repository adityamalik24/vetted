import os
from pathlib import Path

BACKEND_DIR = Path(__file__).resolve().parent.parent
REPO_DIR = BACKEND_DIR.parent

# The generated PS-2 dataset (submissions, registries, vendor master, policy).
DATA_DIR = Path(os.environ.get("VETTED_DATA_DIR", REPO_DIR / "data")).resolve()
# Writable state: SQLite database, OCR cache, uploaded files.
STATE_DIR = Path(os.environ.get("VETTED_STATE_DIR", BACKEND_DIR / "state")).resolve()
STATE_DIR.mkdir(parents=True, exist_ok=True)
UPLOAD_DIR = STATE_DIR / "uploads"
UPLOAD_DIR.mkdir(exist_ok=True)
DB_PATH = STATE_DIR / "vetted.db"
OCR_CACHE = STATE_DIR / "ocr_cache.json"
WEB_DIST = Path(os.environ.get("VETTED_WEB_DIST", REPO_DIR / "web" / "dist")).resolve()

# Manual baseline we state openly on the dashboard (minutes of analyst time per vendor).
MANUAL_MINUTES_PER_VENDOR = 25
# Pause between checks during a live run so people can follow the run view (seconds).
LIVE_STEP_DELAY = float(os.environ.get("VETTED_STEP_DELAY", "0.35"))

ANTHROPIC_MODEL = os.environ.get("VETTED_MODEL", "claude-opus-5-5")
