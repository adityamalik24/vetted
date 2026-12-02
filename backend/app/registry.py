"""Mock versions of the outside services a real deployment would call (GST, PAN, MCA, MSME, IFSC,
penny-drop bank verification, a debarred-supplier list) plus the buyer's own vendor master.

All of it lives in the database (see store.py): each lookup here is one query, the way a call to the real service
would be one request. The dataset's CSV files are only the seed the reference tables are loaded from."""
from __future__ import annotations

import json
import os
import threading
import time
from contextlib import contextmanager
from contextvars import ContextVar

from . import store
from .config import DATA_DIR


# ------------------------------------------------------------------------------------------ circuit breakers
# In production each lookup is a call to an outside service that can be slow or down. A failed lookup raises
# RegistryUnavailable, and the pipeline turns that into "a registry didn't answer": the case waits for a person and
# is never approved on a check that couldn't run. After FAIL_LIMIT failures in a row a registry's breaker opens and it
# isn't called at all for COOL_OFF seconds (no pile-up of slow calls), then one call is let through to test it.
# VETTED_REGISTRY_OUTAGE=gst,pan simulates an outage, for drills.
FAIL_LIMIT = 3
COOL_OFF = 30.0


class RegistryUnavailable(Exception):
    def __init__(self, registry: str, why: str):
        super().__init__(f"The {LABELS.get(registry, registry)} didn't answer ({why})")
        self.registry = registry


LABELS = {"gst": "GST registry", "pan": "PAN registry", "mca": "company registry (MCA)", "msme": "MSME registry",
          "ifsc": "IFSC directory", "bank": "bank account verification", "debarred": "debarred-supplier list"}


class Breaker:
    def __init__(self, name: str):
        self.name, self.failures, self.opened_at = name, 0, None
        self._lock = threading.Lock()

    def state(self) -> str:
        if self.opened_at is None:
            return "closed"
        return "open" if time.time() - self.opened_at < COOL_OFF else "half-open"

    def call(self, fn, *args):
        if self.name in {s.strip() for s in os.environ.get("VETTED_REGISTRY_OUTAGE", "").split(",")}:
            raise RegistryUnavailable(self.name, "simulated outage")
        if self.state() == "open":
            raise RegistryUnavailable(self.name, "circuit open after repeated failures")
        try:
            out = fn(*args)
        except Exception as e:
            if not _is_outage(e):
                raise  # a bug or bad input is not an outage: it must not open the breaker for everyone
            with self._lock:
                self.failures += 1
                if self.failures >= FAIL_LIMIT or self.opened_at is not None:
                    self.opened_at = time.time()
            raise RegistryUnavailable(self.name, type(e).__name__) from e
        with self._lock:
            self.failures, self.opened_at = 0, None
        return out


BREAKERS = {name: Breaker(name) for name in LABELS}


def _is_outage(e: Exception) -> bool:
    """Only failures of the service itself count: a dropped connection, a timeout, a busy database."""
    return isinstance(e, (ConnectionError, TimeoutError, OSError) + store._transient())


def _clean_key(v) -> str | None:
    """A lookup key is a short printable string. Anything else can't be in a registry, so it isn't looked up."""
    if not isinstance(v, str) or not v or len(v) > 64 or not v.isprintable():
        return None
    return v


def breaker_states() -> dict[str, str]:
    return {name: b.state() for name, b in BREAKERS.items()}


def _one(registry: str, sql: str, *args) -> dict | None:
    if any(_clean_key(a) is None for a in args):
        return None  # e.g. an ID with invisible characters: not found, and the registry is never asked
    return BREAKERS[registry].call(store.row, sql, *args)


def gst(gstin):
    return _one("gst", "SELECT * FROM gst_registry WHERE gstin=?", gstin) if gstin else None


def pan(p):
    return _one("pan", "SELECT * FROM pan_registry WHERE pan=?", p) if p else None


def mca(cid):
    return _one("mca", "SELECT * FROM mca_registry WHERE cin_or_llpin=?", cid) if cid else None


def msme(n):
    return _one("msme", "SELECT * FROM msme_registry WHERE msme_number=?", n) if n else None


def ifsc(code):
    return _one("ifsc", "SELECT * FROM ifsc_directory WHERE ifsc=?", code) if code else None


def penny_drop(ifsc_code, account):
    if not (ifsc_code and account):
        return None
    return _one("bank", "SELECT * FROM bank_account_verification WHERE ifsc=? AND account_number=?", ifsc_code, account)


def tables() -> dict:
    """Whole reference tables, keyed the way they are looked up. For tests and tools; the app queries per key."""
    return {
        "gst": {r["gstin"]: r for r in store.rows("SELECT * FROM gst_registry")},
        "pan": {r["pan"]: r for r in store.rows("SELECT * FROM pan_registry")},
        "mca": {r["cin_or_llpin"]: r for r in store.rows("SELECT * FROM mca_registry")},
        "msme": {r["msme_number"]: r for r in store.rows("SELECT * FROM msme_registry")},
        "ifsc": {r["ifsc"]: r for r in store.rows("SELECT * FROM ifsc_directory")},
        "bank": {(r["ifsc"], r["account_number"]): r for r in store.rows("SELECT * FROM bank_account_verification")},
        "debarred": store.rows("SELECT * FROM debarred_suppliers ORDER BY debarred_on, name"),
    }


def debarred(pan: str | None, gstin: str | None, names: list[str], today: str) -> dict:
    """Screens a supplier against the debarred-supplier list. An ID match is hard evidence. A similar name alone
    is not: many unrelated firms share a name, so it only goes to a person. Debarments that have ended are ignored."""
    in_force = BREAKERS["debarred"].call(store.rows, "SELECT * FROM debarred_suppliers WHERE debarred_until = '' OR "
                                         "debarred_until >= ? ORDER BY debarred_on, name", today)
    return _debarred_in(in_force, pan, gstin, names)


def _debarred_in(in_force: list[dict], pan: str | None, gstin: str | None, names: list[str]) -> dict:
    from rapidfuzz import fuzz
    from .namematch import normalise
    rules = policy()
    ignore = [w.lower() for w in rules["name_match"]["ignore_words"]]
    min_sim = rules["debarred_suppliers"]["name_similarity"]
    for r in in_force:
        if (pan and r["pan"] == pan) or (gstin and r["gstin"] and r["gstin"] == gstin):
            return {"match": "id", "row": r, "similarity": 100, "checked": len(in_force)}
    best, best_sim = None, 0
    for r in in_force:
        listed = normalise(r["name"], ignore)
        for n in names:
            sim = round(fuzz.token_sort_ratio(normalise(n, ignore), listed)) if n and listed else 0
            if sim > best_sim:
                best, best_sim = r, sim
    if best is not None and best_sim >= min_sim:
        return {"match": "name", "row": best, "similarity": best_sim, "checked": len(in_force)}
    return {"match": None, "row": None, "similarity": best_sim, "checked": len(in_force)}


# ------------------------------------------------------------------------------------------ the vendor master
# Inside dataset_only(), the vendor master is the dataset's own, without vendors this deployment has approved or
# changed since. The accuracy evaluation runs there, so the demo's history can't change its results.
_DATASET_ONLY: ContextVar[bool] = ContextVar("dataset_only", default=False)
_BOOL = ("bank_locked", "approved_by_review")


@contextmanager
def dataset_only():
    token = _DATASET_ONLY.set(True)
    try:
        yield
    finally:
        _DATASET_ONLY.reset(token)


def _clean(r: dict) -> dict:
    """Vendor rows as the API has always returned them: no empty extra columns, booleans as booleans."""
    out = {k: v for k, v in r.items() if v is not None}
    for k in _BOOL:
        if k in out:
            out[k] = bool(out[k])
    return out


def vendor_master() -> list[dict]:
    if _DATASET_ONLY.get():
        return [_clean(r) for r in store.rows("SELECT * FROM vendor_master WHERE source_case IS NULL ORDER BY vendor_id")]
    rows = [_clean(r) for r in store.rows("SELECT * FROM vendor_master ORDER BY vendor_id")]
    by_id = {r["vendor_id"]: r for r in rows}
    for ch in store.rows("SELECT * FROM vendor_bank_changes ORDER BY changed_on, source_case"):
        r = by_id.get(ch["vendor_id"])
        if r:
            r.update(previous_account=r["bank_account_number"], previous_ifsc=r["ifsc"], bank_account_number=ch["bank_account_number"],
                     ifsc=ch["ifsc"], bank_changed_on=ch["changed_on"], bank_change_case=ch["source_case"])
    return rows


COLUMNS = ("vendor_id", "legal_name", "constitution", "pan", "gstin", "bank_account_number", "ifsc", "contact_name",
           "contact_email", "msme_type", "status", "onboarded_on", "payment_terms_days", "bank_locked", "approved_by_review",
           "source_case", "trial_of")


def add_vendor(record: dict) -> None:
    """A vendor approved here. One row per approved case: approving the same case again replaces its row."""
    vals = {k: record.get(k) for k in COLUMNS}
    for k in _BOOL:
        vals[k] = int(bool(vals[k]))
    with store.tx() as c:
        c.execute("DELETE FROM vendor_master WHERE source_case=? OR vendor_id=?", (vals["source_case"], vals["vendor_id"]))
        c.execute(f"INSERT INTO vendor_master ({', '.join(COLUMNS)}) VALUES ({', '.join('?' for _ in COLUMNS)})",
                  tuple(vals[k] for k in COLUMNS))


def change_vendor_bank(vendor_id: str, account: str, ifsc_code: str, changed_on: str, source_case: str) -> None:
    with store.tx() as c:
        c.execute("DELETE FROM vendor_bank_changes WHERE source_case=?", (source_case,))
        c.execute("INSERT INTO vendor_bank_changes (source_case, vendor_id, bank_account_number, ifsc, changed_on) VALUES (?,?,?,?,?)",
                  (source_case, vendor_id, account, ifsc_code, changed_on))


def remove_case(case_id: str) -> None:
    """Undo whatever an earlier run of this case wrote to the vendor master."""
    with store.tx() as c:
        c.execute("DELETE FROM vendor_master WHERE source_case=?", (case_id,))
        c.execute("DELETE FROM vendor_bank_changes WHERE source_case=?", (case_id,))


def reset_vendor_master() -> None:
    with store.tx() as c:
        c.execute("DELETE FROM vendor_master WHERE source_case IS NOT NULL")
        c.execute("DELETE FROM vendor_bank_changes")


def _in(registry: str, table: str, col: str, values: list) -> dict:
    """One query for many keys: {key: row}."""
    vals = sorted({v for v in values if _clean_key(v)})
    if not vals:
        return {}
    marks = ",".join("?" for _ in vals)
    return {r[col]: r for r in BREAKERS[registry].call(store.rows, f"SELECT * FROM {table} WHERE {col} IN ({marks})", *vals)}


def health_many(rows: list[dict]) -> list[list[str]]:
    """health() for the whole vendor master in a handful of queries instead of several per vendor."""
    try:
        gsts = _in("gst", "gst_registry", "gstin", [r.get("gstin") for r in rows])
        pans = _in("pan", "pan_registry", "pan", [r.get("pan") for r in rows])
        mcas = _in("mca", "mca_registry", "entity_name", [(r.get("legal_name") or "").upper() for r in rows])
        today = policy()["today"]
        listed = BREAKERS["debarred"].call(store.rows, "SELECT * FROM debarred_suppliers WHERE debarred_until = '' OR "
                                                         "debarred_until >= ? ORDER BY debarred_on, name", today)
    except RegistryUnavailable as e:
        return [[f"Not re-checked: {e}"] for _ in rows]
    return [_alerts(r, gsts.get(r.get("gstin")), pans.get(r.get("pan")), mcas.get((r.get("legal_name") or "").upper()),
                    _debarred_in(listed, r.get("pan"), r.get("gstin"), [r.get("legal_name")])) for r in rows]


def _alerts(row, g, p, m, d) -> list[str]:
    out = []
    if g and g["status"] != "Active":
        out.append(f"GST {g['status'].lower()}" + (f" since {g['status_date']}" if g.get("status_date") else ""))
    if p and p["status"] != "Valid":
        out.append(f"PAN {p['status'].lower()}")
    if m and m["status"] != "Active":
        out.append(f"Company {m['status'].lower()} at the Registrar")
    if d["match"] == "id":
        out.append(f"Debarred since {d['row']['debarred_on']}")
    elif d["match"] == "name":
        out.append("Name similar to a debarred supplier")
    return out


def health(row: dict) -> list[str]:
    """Re-checks an existing vendor against the registries today. Onboarding is one moment; registrations
    lapse later, and a vendor that was fine last year can be cancelled or debarred now."""
    return health_many([row])[0]


def policy() -> dict:
    return json.loads((DATA_DIR / "company/onboarding_policy.json").read_text())
