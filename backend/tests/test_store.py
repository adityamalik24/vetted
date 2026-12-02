"""The database layer. These run on SQLite by default and on PostgreSQL with VETTED_TEST_PG=1 (check.sh runs both)."""
import csv
import time

import pytest

from app import registry, service, store
from app.config import DATA_DIR


def test_the_database_in_use_is_the_one_configured():
    import os
    assert store.backend() == ("PostgreSQL" if os.environ.get("DATABASE_URL") else "SQLite")


@pytest.mark.parametrize("table", sorted(store.REFERENCE))
def test_reference_tables_hold_exactly_the_seed_files(table):
    rel, key = store.REFERENCE[table]
    with open(DATA_DIR / rel, newline="", encoding="utf-8") as f:
        seed = list(csv.DictReader(f))
    where = " WHERE source_case IS NULL" if table == "vendor_master" else ""
    rows = store.rows(f"SELECT * FROM {table}{where}")
    assert len(rows) == len(seed)
    got = {tuple(r[k] for k in key): r for r in rows}
    for s in seed:
        r = got[tuple(s[k] for k in key)]
        assert all(r[c] == s[c] for c in s), (table, s)


def test_registry_lookups_are_database_queries():
    gstin = next(iter(registry.tables()["gst"]))
    assert registry.gst(gstin)["gstin"] == gstin
    assert registry.gst("NOT-A-GSTIN") is None and registry.gst(None) is None
    acct = next(iter(registry.tables()["bank"].values()))
    assert registry.penny_drop(acct["ifsc"], acct["account_number"])["name_at_bank"] == acct["name_at_bank"]


def test_a_changed_dataset_is_reloaded_and_approved_vendors_stay():
    registry.add_vendor({"vendor_id": "VND-8888", "legal_name": "Kept Pvt Ltd", "source_case": "TEST-KEEP", "status": "Active",
                         "bank_locked": True})
    try:
        with store.tx() as c:
            c.execute("UPDATE meta SET value='stale' WHERE key='dataset'")
            c.execute("DELETE FROM pan_registry")
        store._load_reference()
        assert len(registry.tables()["pan"]) > 50, "the PAN registry came back from the seed file"
        assert store.row("SELECT value FROM meta WHERE key='dataset'")["value"] == store.dataset_fingerprint()
        kept = [r for r in registry.vendor_master() if r["vendor_id"] == "VND-8888"]
        assert kept and kept[0]["bank_locked"] is True, "a vendor approved here survives a reload of the dataset"
    finally:
        registry.remove_case("TEST-KEEP")


def test_every_approval_lands_in_the_vendor_master():
    """Each approved case adds its own row. (An earlier version kept only the most recent approval.)"""
    service.reset_demo(seed=True)
    deadline = time.time() + 60
    while any(c["status"] == "running" for c in store.rows("SELECT status FROM cases")) and time.time() < deadline:
        time.sleep(0.1)
    approved = {c["id"] for c in store.rows("SELECT id FROM cases WHERE status='approved'")}
    added = [r for r in registry.vendor_master() if r.get("source_case")]
    assert approved and {r["source_case"] for r in added} == approved
    ids = [r["vendor_id"] for r in registry.vendor_master()]
    assert len(ids) == len(set(ids)), "vendor IDs are unique"
    # running one case again replaces its row instead of adding a second one
    before = len(added)
    case = sorted(approved)[0]
    service.start_sample(case, live=False)
    while store.row("SELECT status FROM cases WHERE id=?", case)["status"] == "running":
        time.sleep(0.05)
    assert len([r for r in registry.vendor_master() if r.get("source_case")]) == before


def test_text_with_question_marks_and_quotes_is_stored_as_given():
    note = "Is it the same owner? O'Brien said \"yes\"; 100% sure? -- ok"
    with store.tx() as c:
        c.execute("INSERT INTO reviews (case_id, action, actor, note, ts) VALUES (?,?,?,?,?)", ("TEST-Q", "confirm", "lead", note, 1.5))
    try:
        assert store.row("SELECT note FROM reviews WHERE case_id=?", "TEST-Q")["note"] == note
    finally:
        with store.tx() as c:
            c.execute("DELETE FROM reviews WHERE case_id=?", ("TEST-Q",))


def test_timestamps_keep_their_precision():
    ts = 1764500000.123456
    with store.tx() as c:
        c.execute("INSERT INTO fix_links VALUES (?,?,?,?,NULL)", ("TEST-TS", "X", 1, ts))
    try:
        assert abs(store.row("SELECT created_at FROM fix_links WHERE token=?", "TEST-TS")["created_at"] - ts) < 1e-6
    finally:
        with store.tx() as c:
            c.execute("DELETE FROM fix_links WHERE token=?", ("TEST-TS",))


def test_a_failed_transaction_leaves_nothing_behind():
    with pytest.raises(RuntimeError):
        with store.tx() as c:
            c.execute("INSERT INTO fix_links VALUES (?,?,?,?,NULL)", ("TEST-RB", "X", 1, 1.0))
            raise RuntimeError("boom")
    assert store.row("SELECT token FROM fix_links WHERE token=?", "TEST-RB") is None


def test_migrations_bring_an_older_database_up_to_date():
    """A database from an earlier version (here: missing a column and the record of migration 1) is brought up to
    date by migrate(); every migration is recorded once, and running migrate() again changes nothing."""
    with store.tx() as c:
        c.execute("ALTER TABLE vendor_master DROP COLUMN trial_of")
        c.execute("DELETE FROM schema_migrations WHERE version=1")
    with store.tx() as c:
        assert "trial_of" not in store._columns(c, "vendor_master")
    assert store.migrate() == [1]
    with store.tx() as c:
        assert "trial_of" in store._columns(c, "vendor_master")
    assert store.migrate() == [], "already applied"
    assert store.schema_version() == max(v for v, _, _ in store.MIGRATIONS)
    versions = [r["version"] for r in store.rows("SELECT version FROM schema_migrations ORDER BY version")]
    assert versions == [v for v, _, _ in store.MIGRATIONS]
    registry.add_vendor({"vendor_id": "VND-7777", "legal_name": "Migrated", "source_case": "TEST-MIG", "trial_of": "T01"})
    try:
        assert [r for r in registry.vendor_master() if r["vendor_id"] == "VND-7777"][0]["trial_of"] == "T01"
    finally:
        registry.remove_case("TEST-MIG")
