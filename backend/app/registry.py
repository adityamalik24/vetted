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
BANK_CHANGES = STATE_DIR / "vendor_bank_changes.json"   # approved bank-detail changes, applied over the master


def _bank_changes() -> list[dict]:
    return json.loads(BANK_CHANGES.read_text()) if BANK_CHANGES.exists() else []


def vendor_master() -> list[dict]:
    rows = _rows("company/vendor_master.csv")
    if VENDOR_MASTER_ADDED.exists():
        rows += json.loads(VENDOR_MASTER_ADDED.read_text())
    by_id = {r["vendor_id"]: r for r in rows}
    for ch in _bank_changes():
        r = by_id.get(ch["vendor_id"])
        if r:
            r.update(previous_account=r["bank_account_number"], previous_ifsc=r["ifsc"], bank_account_number=ch["bank_account_number"],
                     ifsc=ch["ifsc"], bank_changed_on=ch["changed_on"], bank_change_case=ch["source_case"])
    return rows


def change_vendor_bank(vendor_id: str, account: str, ifsc_code: str, changed_on: str, source_case: str) -> None:
    changes = [c for c in _bank_changes() if c["source_case"] != source_case]
    changes.append({"vendor_id": vendor_id, "bank_account_number": account, "ifsc": ifsc_code, "changed_on": changed_on,
                    "source_case": source_case})
    BANK_CHANGES.write_text(json.dumps(changes, indent=2))


def remove_case(case_id: str) -> None:
    """Undo whatever an earlier run of this case wrote to the vendor master."""
    if VENDOR_MASTER_ADDED.exists():
        VENDOR_MASTER_ADDED.write_text(json.dumps([r for r in json.loads(VENDOR_MASTER_ADDED.read_text())
                                                   if r.get("source_case") != case_id], indent=2))
    if BANK_CHANGES.exists():
        BANK_CHANGES.write_text(json.dumps([c for c in _bank_changes() if c["source_case"] != case_id], indent=2))


def health(row: dict) -> list[str]:
    """Re-checks an existing vendor against the registries today. Onboarding is one moment; registrations
    lapse later, and a vendor that was fine last year can be cancelled now."""
    out = []
    g = gst(row.get("gstin"))
    if g and g["status"] != "Active":
        out.append(f"GST {g['status'].lower()}" + (f" since {g['status_date']}" if g.get("status_date") else ""))
    p = pan(row.get("pan"))
    if p and p["status"] != "Valid":
        out.append(f"PAN {p['status'].lower()}")
    m = next((r for r in tables()["mca"].values() if r["entity_name"] == (row.get("legal_name") or "").upper()), None)
    if m and m["status"] != "Active":
        out.append(f"Company {m['status'].lower()} at the Registrar")
    return out


def add_vendor(record: dict, exclude_submission: str | None = None) -> None:
    added = json.loads(VENDOR_MASTER_ADDED.read_text()) if VENDOR_MASTER_ADDED.exists() else []
    added = [r for r in added if r.get("source_submission") != record.get("source_submission")]
    added.append(record)
    VENDOR_MASTER_ADDED.write_text(json.dumps(added, indent=2))


def reset_vendor_master() -> None:
    for f in (VENDOR_MASTER_ADDED, BANK_CHANGES):
        if f.exists():
            f.unlink()


def policy() -> dict:
    return json.loads((DATA_DIR / "company/onboarding_policy.json").read_text())
