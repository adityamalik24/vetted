"""Mock versions of the outside services a real deployment would call (GST, PAN, MCA, MSME, IFSC,
penny-drop bank verification) plus the buyer's own vendor master. All backed by CSVs."""
import csv
import json
from functools import lru_cache

from .config import DATA_DIR, STATE_DIR


def _rows(rel: str) -> list[dict]:
    with open(DATA_DIR / rel, newline="", encoding="utf-8") as f:
        return list(csv.DictReader(f))


@lru_cache(maxsize=None)
def tables() -> dict:
    return {
        "gst": {r["gstin"]: r for r in _rows("registries/gstin_registry.csv")},
        "pan": {r["pan"]: r for r in _rows("registries/pan_registry.csv")},
        "mca": {r["cin_or_llpin"]: r for r in _rows("registries/mca_registry.csv")},
        "msme": {r["msme_number"]: r for r in _rows("registries/msme_registry.csv")},
        "ifsc": {r["ifsc"]: r for r in _rows("registries/ifsc_directory.csv")},
        "bank": {(r["ifsc"], r["account_number"]): r for r in _rows("registries/bank_account_verification.csv")},
    }


def gst(gstin):
    return tables()["gst"].get(gstin)


def pan(p):
    return tables()["pan"].get(p)


def mca(cid):
    return tables()["mca"].get(cid)


def msme(n):
    return tables()["msme"].get(n)


def ifsc(code):
    return tables()["ifsc"].get(code)


def penny_drop(ifsc_code, account):
    return tables()["bank"].get((ifsc_code, account))


VENDOR_MASTER_ADDED = STATE_DIR / "vendor_master_added.json"


def vendor_master() -> list[dict]:
    rows = _rows("company/vendor_master.csv")
    if VENDOR_MASTER_ADDED.exists():
        rows += json.loads(VENDOR_MASTER_ADDED.read_text())
    return rows


def add_vendor(record: dict, exclude_submission: str | None = None) -> None:
    added = json.loads(VENDOR_MASTER_ADDED.read_text()) if VENDOR_MASTER_ADDED.exists() else []
    added = [r for r in added if r.get("source_submission") != record.get("source_submission")]
    added.append(record)
    VENDOR_MASTER_ADDED.write_text(json.dumps(added, indent=2))


def reset_vendor_master() -> None:
    if VENDOR_MASTER_ADDED.exists():
        VENDOR_MASTER_ADDED.unlink()


def policy() -> dict:
    return json.loads((DATA_DIR / "company/onboarding_policy.json").read_text())
