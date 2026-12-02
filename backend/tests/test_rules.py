"""The rules, tested beyond the 33 fixtures.

1. Invariants every decision must satisfy, checked on every submission in the dataset.
2. Mutation tests: take clean vendors of all four business types, break exactly one thing, and check the
   process lands on the right status with exactly one question for the vendor.
3. Incremental re-runs (which reuse unchanged checks) must decide exactly what a full re-run decides.
4. Unit tests for the decision function, name matching and ID formats.
"""
import copy
import re

import pytest

from app import ids, namematch, pipeline, registry
from app.config import DATA_DIR
from support import INDEX, ROUTINE, csv_rows, load, mutate, run, run_sub

POLICY = registry.policy()
RULES = POLICY["name_match"]
RESULTS = {"pass", "fail", "warn", "info", "skip"}
OUTCOMES = {"reject", "pending_vendor", "pending_internal"}
ALL = [r["folder"] for r in INDEX]


# ------------------------------------------------------------------------------------------------ 1. invariants
@pytest.mark.parametrize("folder", ALL)
def test_decision_is_internally_consistent(folder):
    _, res = run(folder)
    d, fs = res["decision"], res["findings"]
    fails = [f for f in fs if f["result"] == "fail"]

    assert d["status"] in {"approved", "pending", "rejected"}
    assert {f["result"] for f in fs} <= RESULTS
    assert len({f["id"] for f in fs}) == len(fs), "check ids must be unique within a run"
    assert all(1 <= f["stage"] <= 7 for f in fs)
    assert d["checks"] == len(fs)
    for f in fails:
        assert f["outcome"] in OUTCOMES, f
        assert f["code"] in pipeline.PRIORITY, f"{f['code']} has no place in the priority order"
    assert all(f["outcome"] is None for f in fs if f["result"] != "fail")

    if d["status"] == "approved":
        assert not fails and d["lane"] is None and d["primary_reason"] == "all_checks_pass"
        assert d["payment_terms_days"] == (45 if d["msme_type"] in ("Micro", "Small") else 60)
        assert not d["vendor_asks"]
    else:
        assert fails, "anything not approved must point at a failed check"
        assert d["primary_reason"] in {f["code"] for f in fails}
        assert d["reasons"][0]["code"] == d["primary_reason"], "the UI shows reasons[0] as the headline"
        assert d["payment_terms_days"] is None

    if d["status"] == "rejected":
        assert d["lane"] == "reject" and d["needs_second_person"] and d["owner"]
        assert d["owner_question"], "a rejection must tell the checker what they are confirming"
        assert not d["vendor_asks"]
    if d["status"] == "pending" and d["lane"] == "internal":
        assert d["owner"] and d["owner_question"], "an internal hold must name the owner and the question"
        assert not d["vendor_asks"]
    if d["status"] == "pending" and d["lane"] == "vendor":
        asks = d["vendor_asks"]
        assert asks, "the vendor must always be told what is needed"
        assert len({a["ask"] for a in asks}) == len(asks), "no question is asked twice"
        for a in asks:
            assert a["ask"].strip() and a["ask"].rstrip()[-1] in ".?", a
            assert a["code"] in pipeline.PRIORITY


@pytest.mark.parametrize("folder", ALL)
def test_live_view_events_are_complete(folder):
    _, res = run(folder)
    stage_events = [p for t, p in res["events"] if t == "stage"]
    for n in range(1, 9):
        states = [p["state"] for p in stage_events if p["n"] == n]
        assert states[0] == "running" and states[-1] in {"pass", "warn", "fail"}, (n, states)
    checks = [p for t, p in res["events"] if t == "check"]
    assert [c["id"] for c in checks] == [f["id"] for f in res["findings"]], "every finding is streamed, in order"


def _vendor_facing_text(sub, d):
    from app import messages
    subj, body = messages.vendor_template(sub, d, "/fix/token")
    return " ".join([subj, body] + [a["ask"] for a in d["vendor_asks"]]).lower()


def _registry_names(sub):
    """Every name a registry returns for the IDs on this form. None may reach the vendor unless the vendor wrote it."""
    v, b = sub["vendor"], sub["bank"]
    names = []
    if (g := registry.gst(v.get("gstin"))):
        names += [g["legal_name"], g["trade_name"]] + g["partners_or_directors"].split(";")
    if (p := registry.pan(v.get("pan"))):
        names.append(p["name_on_pan"])
    if (m := registry.mca(v.get("cin") or v.get("llpin"))):
        names += [m["entity_name"]] + [x.split("(")[0] for x in m["directors_or_partners"].split(";")]
    if (pd := registry.penny_drop(b.get("ifsc"), b.get("account_number"))):
        names.append(pd["name_at_bank"])
    for r in registry.vendor_master():
        if r["pan"] == v.get("pan") or r["gstin"] == v.get("gstin") or r["bank_account_number"] == b.get("account_number"):
            names += [r["legal_name"], r["contact_name"], r["vendor_id"]]
    return {n.strip().lower() for n in names if n and len(n.strip()) > 3}


@pytest.mark.parametrize("folder", ALL)
def test_vendor_never_sees_registry_values(folder):
    """Policy: never reveal registry values to the vendor. Checked on every message and every question."""
    sub, res = run(folder)
    text = _vendor_facing_text(sub, res["decision"])
    own = " ".join(str(x) for x in [sub["vendor"].get("legal_name"), sub["vendor"].get("trade_name"),
                                    sub["bank"].get("account_holder_name"), sub["contact"].get("name")]).lower()
    leaked = [n for n in _registry_names(sub) if n in text and n not in own]
    assert not leaked, f"vendor-facing text reveals {leaked}"
    assert "vnd-" not in text or res["decision"]["status"] == "approved", "only an approved vendor learns a vendor ID"


def test_the_leak_check_itself_catches_a_leak():
    """Control: plant the director's name (from the registry) in V03's question and the check must see it."""
    sub, res = run("submissions/V03")
    d = copy.deepcopy(res["decision"])
    names = _registry_names(sub)
    planted = next(n for n in names if n not in sub["vendor"]["legal_name"].lower())
    d["vendor_asks"][0]["ask"] += f" The account belongs to {planted.title()}."
    assert planted in _vendor_facing_text(sub, d)


@pytest.mark.parametrize("folder", ["submissions/V01", "submissions/V04", "submissions/V07", "submissions/V13"])
def test_same_input_same_decision(folder):
    sub = load(folder)
    a, b = run_sub(sub, folder)["decision"], run_sub(sub, folder)["decision"]
    assert a == b


# ------------------------------------------------------------------------------------------------ 2. mutations
# One clean vendor of each business type from the routine set.
CLEAN = {}
for r in ROUTINE:
    CLEAN.setdefault(r["constitution"], r["folder"])
assert len(CLEAN) == 4, CLEAN
CLEAN_IDS = [f"{c.split()[0]}-{f.split('/')[-1]}" for c, f in CLEAN.items()]


def _set(path, value):
    def fn(sub):
        sect, key = path.split(".")
        sub[sect][key] = value
    return fn


def _gstin_typo(sub):
    g = sub["vendor"]["gstin"]
    sub["vendor"]["gstin"] = g[:14] + ("A" if g[14] != "A" else "B")


def _drop(dtype):
    return lambda sub: sub.__setitem__("documents", [d for d in sub["documents"] if d["type"] != dtype])


def _swap(slot, with_file_of):
    def fn(sub):
        files = {d["type"]: d["file"] for d in sub["documents"]}
        for d in sub["documents"]:
            if d["type"] == slot:
                d["file"] = files[with_file_of]
    return fn


def _personal_pan(sub):
    p = sub["vendor"]["pan"]
    sub["vendor"]["pan"] = p[:3] + "P" + p[4:]


# name -> (mutation, expected status, expected lane, expected primary reason or a set of acceptable ones)
ONE_MISTAKE = {
    "gstin check-digit typo": (_gstin_typo, "pending", "vendor", "gstin_format"),
    "PAN missing a character": (lambda s: _set("vendor.pan", s["vendor"]["pan"][:-1])(s), "pending", "vendor", "pan_format"),
    "IFSC missing its zero": (lambda s: _set("bank.ifsc", s["bank"]["ifsc"][:4] + s["bank"]["ifsc"][5:])(s), "pending", "vendor", "ifsc_format"),
    "account number differs from cheque": (_set("bank.account_number", "11112222333344"), "pending", "vendor", "document_mismatch"),
    "cheque not uploaded": (_drop("cancelled_cheque"), "pending", "vendor", "missing_documents"),
    "PAN card not uploaded": (_drop("pan_card"), "pending", "vendor", "missing_documents"),
    "cheque uploaded in the PAN slot": (_swap("pan_card", "cancelled_cheque"), "pending", "vendor", "wrong_document"),
    "legal name left blank": (_set("vendor.legal_name", ""), "pending", "vendor", "missing_fields"),
    "contact email left blank": (lambda s: s["contact"].__setitem__("email", ""), "pending", "vendor", "missing_fields"),
}


@pytest.mark.parametrize("folder", CLEAN.values(), ids=CLEAN_IDS)
@pytest.mark.parametrize("case", ONE_MISTAKE, ids=list(ONE_MISTAKE))
def test_one_mistake_gets_one_question(case, folder):
    fn, status, lane, reason = ONE_MISTAKE[case]
    _, res = mutate(folder, fn)
    d = res["decision"]
    assert (d["status"], d["lane"], d["primary_reason"]) == (status, lane, reason)
    assert len(d["vendor_asks"]) == 1, [a["ask"] for a in d["vendor_asks"]]


@pytest.mark.parametrize("folder", [f for c, f in CLEAN.items() if c != "Proprietorship"],
                         ids=[i for i, c in zip(CLEAN_IDS, CLEAN) if c != "Proprietorship"])
def test_personal_pan_for_a_business_is_one_question(folder):
    _, res = mutate(folder, _personal_pan)
    d = res["decision"]
    assert d["status"] == "pending" and d["primary_reason"] == "pan_is_individual"
    assert [a["doc"] for a in d["vendor_asks"]] == ["pan_card"]


@pytest.mark.parametrize("folder", CLEAN.values(), ids=CLEAN_IDS)
def test_every_missing_document_is_its_own_line(folder):
    _, res = mutate(folder, lambda s: s.__setitem__("documents", []))
    d = res["decision"]
    sub = load(folder)
    assert d["status"] == "pending" and d["primary_reason"] == "missing_documents"
    assert sorted(a["doc"] for a in d["vendor_asks"]) == sorted(x["type"] for x in sub["documents"])


@pytest.mark.parametrize("folder", CLEAN.values(), ids=CLEAN_IDS)
def test_declared_related_party_goes_to_procurement(folder):
    _, res = mutate(folder, lambda s: s["declarations"].__setitem__("related_party_with_buyer", True))
    d = res["decision"]
    assert (d["status"], d["lane"], d["primary_reason"], d["owner"]) == ("pending", "internal", "related_party", "Procurement")


@pytest.mark.parametrize("folder", CLEAN.values(), ids=CLEAN_IDS)
def test_existing_vendors_bank_account_is_held_for_a_person(folder):
    other = next(r for r in registry.vendor_master() if r["status"] == "Active")

    def fn(sub):
        sub["bank"]["account_number"], sub["bank"]["ifsc"] = other["bank_account_number"], other["ifsc"]
    _, res = mutate(folder, fn)
    d = res["decision"]
    assert (d["status"], d["lane"], d["primary_reason"]) == ("pending", "internal", "bank_account_on_existing_vendor")
    assert other["vendor_id"] in d["owner_question"], "the reviewer is told which vendor it collides with"


def test_blocked_vendor_reapplying_is_held():
    blocked = next(r for r in registry.vendor_master() if r["status"] == "Blocked")
    folder = CLEAN["Partnership Firm"]

    def fn(sub):
        sub["vendor"].update(legal_name=blocked["legal_name"], pan=blocked["pan"], gstin=blocked["gstin"])
    _, res = mutate(folder, fn)
    d = res["decision"]
    assert d["status"] != "approved" and d["lane"] == "internal" and d["primary_reason"] == "matches_blocked_vendor"


def test_someone_elses_gstin_is_rejected_not_asked():
    """Another business's GSTIN is hard evidence: rejected, and held for a second person, never auto-sent."""
    other = next(r for r in csv_rows("registries/gstin_registry.csv") if r["status"] == "Active")
    _, res = mutate(CLEAN["Private Limited Company"], _set("vendor.gstin", other["gstin"]))
    d = res["decision"]
    assert d["status"] == "rejected" and d["primary_reason"] == "gstin_belongs_to_other_entity"
    assert d["needs_second_person"]


def test_a_bad_photo_is_never_a_rejection():
    """Policy: blur means 'send a clearer copy', never 'rejected'."""
    for folder in ALL:
        _, res = run(folder)
        for f in res["findings"]:
            if f["code"] == "document_unreadable" and f["result"] == "fail":
                assert f["outcome"] == "pending_vendor"


# ------------------------------------------------------------------------------------------------ 3. incremental = full
EDITS = {
    "IFSC typo": lambda s: _set("bank.ifsc", s["bank"]["ifsc"][:4] + s["bank"]["ifsc"][5:])(s),
    "legal name blank": _set("vendor.legal_name", ""),
    "legal name changed": _set("vendor.legal_name", "Completely Different Traders"),
    "PAN typo": lambda s: _set("vendor.pan", s["vendor"]["pan"][:-1])(s),
    "MSME switched off": _set("vendor.msme_declared", False),
    "cheque removed": _drop("cancelled_cheque"),
    "related party declared": lambda s: s["declarations"].__setitem__("related_party_with_buyer", True),
    "account number changed": _set("bank.account_number", "11112222333344"),
}


def _signature(res):
    d = res["decision"]
    return (d["status"], d["lane"], d["primary_reason"], [a["ask"] for a in d["vendor_asks"]], d["owner_question"],
            sorted((f["id"], f["result"], f["code"] if f["result"] == "fail" else None) for f in res["findings"]))


def _incremental(old_sub, old_res, new_sub, folder):
    changed = pipeline.changed_inputs(old_sub, new_sub, DATA_DIR / folder, DATA_DIR / folder)
    prior = {"findings": {f["id"]: f for f in old_res["findings"]}, "changed": changed, "reads": old_res["reads"]}
    return run_sub(new_sub, folder, prior=prior)


@pytest.mark.parametrize("folder", CLEAN.values(), ids=CLEAN_IDS)
@pytest.mark.parametrize("edit", EDITS, ids=list(EDITS))
def test_resubmission_decides_exactly_like_a_full_run(edit, folder):
    """Re-runs only redo checks whose inputs changed. That shortcut must never change an answer:
    both directions (break a clean vendor; fix a broken one) must equal a run from scratch."""
    clean, clean_res = run(folder)
    broken = copy.deepcopy(clean)
    EDITS[edit](broken)
    full_broken = run_sub(broken, folder)
    assert _signature(_incremental(clean, clean_res, broken, folder)) == _signature(full_broken)
    fixed = _incremental(broken, full_broken, clean, folder)
    assert _signature(fixed) == _signature(clean_res)
    assert fixed["decision"]["status"] == "approved"


def test_unchanged_resubmission_reuses_every_check():
    folder = CLEAN["Private Limited Company"]
    sub, res = run(folder)
    again = _incremental(sub, res, copy.deepcopy(sub), folder)
    reusable = [f for f in again["findings"] if not f["id"].startswith("vm.")]  # vendor-master checks always re-run
    assert all(f["reused"] for f in reusable)


# ------------------------------------------------------------------------------------------------ 4. units
def test_follow_on_graph_has_no_cycles():
    """If A hides B and B hides A, a vendor could end up with no question at all."""
    graph = {k: set(v) for k, v in pipeline.FOLLOW_ON.items()}
    seen, stack = set(), set()

    def visit(n):
        assert n not in stack, f"cycle through {n}"
        if n in seen:
            return
        stack.add(n)
        for m in graph.get(n, ()):
            visit(m)
        stack.discard(n)
        seen.add(n)
    for k in graph:
        visit(k)
    codes_and_checks = set(pipeline.PRIORITY) | {k for k in graph if "." in k}
    assert set(graph) <= codes_and_checks and set().union(*graph.values()) <= set(pipeline.PRIORITY)


def _f(code, outcome, fid=None):
    return pipeline._finding(fid or f"x.{code}", 4, code, "fail", outcome=outcome, code=code, ask=f"Fix {code}.")


def test_reject_outranks_internal_outranks_vendor():
    v, i, r = _f("pan_format", "pending_vendor"), _f("duplicate_vendor", "pending_internal"), _f("gst_cancelled", "reject")
    assert pipeline.decide([v, i, r], POLICY, None)["status"] == "rejected"
    assert pipeline.decide([v, i], POLICY, None)["lane"] == "internal"
    assert pipeline.decide([v], POLICY, None)["lane"] == "vendor"
    assert pipeline.decide([], POLICY, None)["status"] == "approved"


def test_warnings_never_block_approval():
    w = pipeline._finding("doc.gst_certificate.edits", 2, "edit stamp", "warn", detail="Saved by Photoshop")
    d = pipeline.decide([w], POLICY, None)
    assert d["status"] == "approved" and d["reviewer_signals"] == ["Saved by Photoshop"]


def test_priority_order_has_no_duplicates():
    assert len(pipeline.PRIORITY) == len(set(pipeline.PRIORITY))


@pytest.mark.parametrize("bank,form,match", [
    ("SWIFTLINE COURIERS PRIVATE LIMI", "Swiftline Couriers Private Limited", True),    # cut inside a suffix
    ("M/S SHREE GANESH ENTERPRIS", "Shree Ganesh Enterprises", True),                    # prefix and truncation
    ("LUMEN RETAIL LIGHTING PVT LTD", "Lumen Retail Lighting Private Limited", True),    # suffix spelled differently
    ("KESAR DAIRY PRODUCTS", "Kesar Dairy Produts", True),                               # one typo
    ("Gupta & Sons", "Gupta and Sons", True),
    ("SWIFTLINE COURIERS PRIVATE LIMI", "Swiftway Couriers Private Limited", False),
    ("SWIFTLINE", "Swiftline Couriers Private Limited", False),                          # too short to be a cut-off
    ("VIKRAM SETHI", "Sethi Logistics Private Limited", False),                          # a person, not the company
    ("RAJ TRADERS", "Raj Traders and Logistics", False),                                 # short names get no truncation leniency
    ("", "Anything Private Limited", False),
])
def test_name_matching(bank, form, match):
    assert namematch.compare(bank, form, RULES)["match"] is match


def test_proprietor_and_trade_name_split():
    assert namematch.proprietor_and_trade("Anand Raghavan (Prop. Lakshmi Electricals)") == ("Anand Raghavan", "Lakshmi Electricals")
    assert namematch.proprietor_and_trade("Kesar Dairy Products") == ("Kesar Dairy Products", None)


def test_every_clean_gstin_has_a_valid_check_digit_and_typos_are_caught():
    for r in ROUTINE:
        g = load(r["folder"])["vendor"]["gstin"]
        assert ids.gstin_problems(g) == [], g
        for i in range(15):
            ch = "Z" if g[i] != "Z" else "Y"
            bad = g[:i] + ch + g[i + 1:]
            assert ids.gstin_problems(bad), f"single-character change at {i} not caught: {bad}"


@pytest.mark.parametrize("read,typed,expected", [
    ("27ABCDE1234F1Z5", "27ABCDE1234F1Z5", "match"),
    ("27ABCDE1234F1ZS", "27ABCDE1234F1Z5", "match"),     # OCR read S for 5
    ("27ABCDE1234F1Z5", "27ABCDE1234F1Z9", "close"),     # one character of noise
    ("29ZZZZZ9999Z1Z5", "27ABCDE1234F1Z5", "mismatch"),
    (None, "27ABCDE1234F1Z5", "unread"),
])
def test_ocr_reads_are_compared_safely(read, typed, expected):
    assert ids.compare_read(read, typed) == expected


def test_masking_keeps_only_the_last_four():
    assert ids.mask("79840922078236") == "••••••••••8236"
    assert ids.mask("") == ""


def test_regexes_accept_every_clean_id():
    for r in ROUTINE:
        sub = load(r["folder"])
        v = sub["vendor"]
        assert ids.PAN_RE.match(v["pan"]) and ids.IFSC_RE.match(sub["bank"]["ifsc"])
        if v.get("cin"):
            assert ids.CIN_RE.match(v["cin"])
        if v.get("llpin"):
            assert ids.LLPIN_RE.match(v["llpin"])
        if v.get("msme_number"):
            assert ids.MSME_RE.match(v["msme_number"])
        assert re.fullmatch(r"[^@\s]+@[^@\s]+\.[a-z]+", sub["contact"]["email"])
