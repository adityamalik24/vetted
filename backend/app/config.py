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
# PostgreSQL when a URL is given (Railway, Render and most hosts provide DATABASE_URL); otherwise a SQLite file in
# the state folder, so the app still runs with no database server (the Docker build, a quick local run).
DATABASE_URL = os.environ.get("DATABASE_URL", "").strip()
OCR_CACHE = STATE_DIR / "ocr_cache.json"
# OCR results computed when the image was built (see app/prewarm.py); copied in when the state has none.
OCR_SEED = Path(os.environ["VETTED_OCR_SEED"]).resolve() if os.environ.get("VETTED_OCR_SEED") else None
WEB_DIST = Path(os.environ.get("VETTED_WEB_DIST", REPO_DIR / "web" / "dist")).resolve()

# Manual baseline we state openly on the dashboard (minutes of analyst time per vendor).
MANUAL_MINUTES_PER_VENDOR = 25
# Pause between checks during a live run so people can follow the run view (seconds).
LIVE_STEP_DELAY = float(os.environ.get("VETTED_STEP_DELAY", "0.35"))

# Gemini model for the optional email rewrite. The "latest" alias follows Google's current Flash model.
GEMINI_MODEL = os.environ.get("VETTED_GEMINI_MODEL", "gemini-flash-latest")
