"""The dataset is part of the product: if it is inconsistent, a passing answer key means nothing.
These checks prove the submissions, registries and answer key agree with each other, and that the
routine (clean) vendors really are clean on every axis the process looks at."""
import json
from collections import Counter

import pymupdf
import pytest
from PIL import Image

from app import ids, pipeline, registry
from app.config import DATA_DIR
from app.docreader import DOC_LABELS
from support import DESIGNED, FIRST, INDEX, KEY, ROUTINE, csv_rows, load

POLICY = registry.policy()


def test_index_answer_key_and_folders_agree():
    folders = {p.parent.relative_to(DATA_DIR).as_posix() for p in (DATA_DIR / "submissions").rglob("submission.json")}
    assert folders == {r["folder"] for r in INDEX}, "every folder is indexed, every index row has a folder"
    assert set(KEY) == {r["submission_id"] for r in INDEX}, "every submission has exactly one expected outcome"
    assert len(INDEX) == len({r["submission_id"] for r in INDEX})


@pytest.mark.parametrize("row", INDEX, ids=[r["submission_id"] for r in INDEX])
def test_submission_is_well_formed(row):
    sub = load(row["folder"])
    assert sub["submission_id"] == row["submission_id"]
    assert sub["vendor"]["legal_name"] == row["vendor"] and sub["vendor"]["constitution"] == row["constitution"]
    assert sub["vendor"]["constitution"] in POLICY["required_documents"]
    for section in ("vendor", "bank", "contact", "declarations", "documents"):
        assert section in sub, section
    types = [d["type"] for d in sub["documents"]]
    assert len(types) == len(set(types)), "one file per document slot"
    assert set(types) <= set(DOC_LABELS)
    for d in sub["documents"]:
        p = (DATA_DIR / row["folder"] / d["file"]).resolve()
        assert p.is_file(), f"{row['submission_id']}: {d['file']} is missing"
        # every file must actually open, as an image or a PDF page
        if p.suffix.lower() == ".pdf":
            assert pymupdf.open(p).page_count >= 1
        else:
            with Image.open(p) as im:
                im.verify()


@pytest.mark.parametrize("rel,key", [
    ("registries/gstin_registry.csv", ("gstin",)),
    ("registries/pan_registry.csv", ("pan",)),
    ("registries/mca_registry.csv", ("cin_or_llpin",)),
    ("registries/msme_registry.csv", ("msme_number",)),
    ("registries/ifsc_directory.csv", ("ifsc",)),
    ("registries/bank_account_verification.csv", ("ifsc", "account_number")),
    ("company/vendor_master.csv", ("vendor_id",)),
])
def test_registry_keys_are_unique(rel, key):
    rows = csv_rows(rel)
    dupes = [k for k, n in Counter(tuple(r[c] for c in key) for r in rows).items() if n > 1]
    assert rows and not dupes, f"{rel}: duplicate keys {dupes[:3]}"


def test_answer_key_uses_known_outcomes_and_reasons():
    for k in KEY.values():
        assert k["expected_status"] in {"approved", "pending", "rejected"}
        assert k["primary_reason"] in set(pipeline.PRIORITY) | {"all_checks_pass"}
        assert (k["expected_status"] == "approved") == (k["primary_reason"] == "all_checks_pass")


def test_designed_cases_cover_every_outcome():
    """PS-2 asks for approved, pending and rejected with reasons; the designed set must show all of them,
    including both kinds of pending (the vendor can fix it / a person must decide)."""
    got = {(KEY[r["submission_id"]]["expected_status"]) for r in DESIGNED}
    assert got == {"approved", "pending", "rejected"}
    reasons = Counter(KEY[r["submission_id"]]["primary_reason"] for r in DESIGNED)
    assert len(reasons) >= 9, "the designed cases each test something different"
    assert "bank_account_on_existing_vendor" in reasons  # a pending that needs a person, not the vendor


def test_designed_cases_are_untouched_by_the_routine_set():
    """The routine vendors were appended later; none may collide with a designed case."""
    def ids_of(rows):
        out = set()
        for r in rows:
            s = load(r["folder"])
            out |= {s["vendor"]["pan"], s["vendor"]["gstin"], (s["bank"]["ifsc"], s["bank"]["account_number"])}
        return out
    assert not ids_of(DESIGNED) & ids_of(ROUTINE)


@pytest.mark.parametrize("row", ROUTINE, ids=[r["submission_id"] for r in ROUTINE])
def test_routine_vendor_is_clean_on_every_axis(row):
    """Clean means clean: valid IDs, every registry agrees, documents present. Nothing is approved by fiat."""
    sub = load(row["folder"])
    v, b = sub["vendor"], sub["bank"]
    cons = v["constitution"]
    assert KEY[row["submission_id"]]["expected_status"] == "approved"
    assert ids.gstin_problems(v["gstin"]) == []
    assert v["gstin"][2:12] == v["pan"], "GSTIN carries the PAN"
    assert v["pan"][3] == POLICY["pan_fourth_letter"][cons]
    assert ids.GST_STATE_CODES[v["gstin"][:2]] == v["registered_address"]["state"]
    g = registry.gst(v["gstin"])
    assert g and g["status"] == "Active"
    assert g["last_return_filed"] == pipeline.latest_return_due(POLICY["today"]), "files GST returns on time"
    p = registry.pan(v["pan"])
    assert p and p["status"] == "Valid"
    if cons in ("Private Limited Company", "Limited Liability Partnership"):
        m = registry.mca(v.get("cin") or v.get("llpin"))
        assert m and m["status"] == "Active"
    if v["msme_declared"]:
        u = registry.msme(v["msme_number"])
        assert u and u["linked_pan"] == v["pan"]
    assert registry.ifsc(b["ifsc"])
    pd = registry.penny_drop(b["ifsc"], b["account_number"])
    assert pd and pd["account_status"] == "Active"
    required = set(POLICY["required_documents"][cons]) | (set(POLICY["required_documents"]["if_msme_declared"]) if v["msme_declared"] else set())
    assert required == {d["type"] for d in sub["documents"]}
    assert not sub["declarations"]["related_party_with_buyer"]


def test_routine_vendors_are_not_already_vendors():
    master = registry.vendor_master()
    taken = {r["pan"] for r in master} | {r["gstin"] for r in master} | {(r["ifsc"], r["bank_account_number"]) for r in master}
    for r in ROUTINE:
        s = load(r["folder"])
        assert not {s["vendor"]["pan"], s["vendor"]["gstin"], (s["bank"]["ifsc"], s["bank"]["account_number"])} & taken, r["submission_id"]


def test_routine_set_is_diverse():
    """A routine set that was all one shape would make the approval rate meaningless."""
    subs = [load(r["folder"]) for r in ROUTINE]
    assert len({s["vendor"]["constitution"] for s in subs}) == 4
    assert len({s["vendor"]["registered_address"]["state"] for s in subs}) >= 8
    assert any(s["vendor"]["msme_declared"] for s in subs) and any(not s["vendor"]["msme_declared"] for s in subs)
    exts = Counter(d["file"].rsplit(".", 1)[1] for s in subs for d in s["documents"])
    assert exts["pdf"] and (exts["png"] or exts["jpg"]), exts
    names_at_bank = [registry.penny_drop(s["bank"]["ifsc"], s["bank"]["account_number"])["name_at_bank"] for s in subs]
    assert any(n.upper() != s["vendor"]["legal_name"].upper() for n, s in zip(names_at_bank, subs)), \
        "some banks must return a name that differs from the form (truncation, suffixes), or the name matcher is untested"


def test_resubmission_exists_for_the_fix_flow_demo():
    assert (DATA_DIR / "submissions/V07/resubmission/submission.json").exists()
    assert KEY["SUB-V07-v2"]["expected_status"] == "approved"


def test_mix_matches_what_the_readme_says():
    assert len(FIRST) == 62 and len(INDEX) == 63 and len(DESIGNED) == 20 and len(ROUTINE) == 42
    first = Counter(KEY[r["submission_id"]]["expected_status"] for r in FIRST)
    assert first["approved"] == 45, first  # 3 designed + 42 routine


def test_bank_change_requests_are_for_real_active_vendors():
    """V36/V37 ask to change an existing vendor's account: identity exactly as on file, only the cheque attached,
    and the new account is not one the vendor already had."""
    master = {r["vendor_id"]: r for r in registry.vendor_master()}
    changes = [load(r["folder"]) for r in FIRST if load(r["folder"]).get("request")]
    assert len(changes) == 2
    for sub in changes:
        req, v, b = sub["request"], sub["vendor"], sub["bank"]
        assert req["type"] == "bank_change" and req["reason"]
        row = master[req["vendor_id"]]
        assert row["status"] == "Active" and (row["pan"], row["gstin"], row["legal_name"]) == (v["pan"], v["gstin"], v["legal_name"])
        assert [d["type"] for d in sub["documents"]] == POLICY["required_documents"]["bank_change"]
        assert (b["ifsc"], b["account_number"]) != (row["ifsc"], row["bank_account_number"])
        assert registry.penny_drop(b["ifsc"], b["account_number"]), "the bank can verify the new account"


def test_registry_states_the_new_cases_rely_on():
    v34, v35 = load("submissions/V34")["vendor"], load("submissions/V35")["vendor"]
    assert registry.pan(v34["pan"])["status"] == "Inoperative" and v34["constitution"] == "Proprietorship", \
        "PAN-Aadhaar linking applies to individuals, so the inoperative PAN belongs to a proprietor"
    assert registry.gst(v35["gstin"])["last_return_filed"] < pipeline.latest_return_due(POLICY["today"])


def test_policy_is_complete():
    for cons in ("Private Limited Company", "Limited Liability Partnership", "Partnership Firm", "Proprietorship"):
        assert cons in POLICY["required_documents"] and cons in POLICY["pan_fourth_letter"]
        assert {"gst_certificate", "pan_card", "cancelled_cheque"} <= set(POLICY["required_documents"][cons])
    assert POLICY["msme_payment_terms_days"] == 45
    assert POLICY["required_documents"]["bank_change"] == ["cancelled_cheque"]
    assert POLICY["gst_returns_max_periods_behind"] >= 1 and POLICY["bank_change"]["approvals"] == 2
    assert POLICY["never_reveal_registry_values_to_vendor"] is True
    json.dumps(POLICY)


# ------------------------------------------------------------------------------------------------ test companies
def test_test_companies_are_registered_but_are_not_submissions():
    import json
    from app import registry
    tests = csv_rows("test_companies/index.csv")
    assert len(tests) == 8
    names = {r["vendor"] for r in INDEX}
    today = registry.policy()["today"]
    for t in tests:
        sub = json.loads((DATA_DIR / "test_companies" / t["key"] / "submission.json").read_text())
        v = sub["vendor"]
        assert t["name"] == v["legal_name"] and t["name"] not in names, "a test company is never one of the submissions"
        assert registry.gst(v["gstin"]) and registry.pan(v["pan"]), t["key"]
        assert all((DATA_DIR / "test_companies" / t["key"] / d["file"]).exists() for d in sub["documents"])
        hit = registry.debarred(v["pan"], v["gstin"], [v["legal_name"], v["trade_name"]], today)
        assert (hit["match"] == "id") == (t["key"] == "T08") and (t["key"] == "T08" or hit["similarity"] < 75), t["key"]
