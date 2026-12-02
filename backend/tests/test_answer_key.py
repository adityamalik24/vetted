"""Runs every generated submission through the pipeline and checks it against answer_key.csv,
plus targeted tests for the behaviours the edge cases were designed to show."""
import json

import pytest

from app import pipeline, registry
from app.config import DATA_DIR
from support import INDEX, KEY, run as _memo_run


def _run(folder, prior=None):
    if prior is None:
        return _memo_run(folder)
    sub = json.loads((DATA_DIR / folder / "submission.json").read_text())
    return sub, pipeline.run(sub, DATA_DIR / folder, registry.policy(), lambda t, p: None, prior=prior)


@pytest.mark.parametrize("row", INDEX, ids=[r["submission_id"] for r in INDEX])
def test_matches_answer_key(row):
    sub, res = _run(row["folder"])
    d, k = res["decision"], KEY[sub["submission_id"]]
    assert d["status"] == k["expected_status"]
    assert d["primary_reason"] == k["primary_reason"]


def test_vendor_asks_one_per_item():
    _, res = _run("submissions/V07")
    asks = res["decision"]["vendor_asks"]
    assert [a["doc"] for a in asks] == ["cancelled_cheque", "msme_certificate"]


def test_vendor_messages_never_name_the_other_firm():
    from app import messages
    sub, res = _run("submissions/V04")
    subject, body = messages.vendor_template(sub, res["decision"], None)
    assert "Sunrise" not in subject + body


def test_resubmission_reuses_unchanged_checks():
    v1, r1 = _run("submissions/V07")
    v2 = json.loads((DATA_DIR / "submissions/V07/resubmission/submission.json").read_text())
    changed = pipeline.changed_inputs(v1, v2, DATA_DIR / "submissions/V07", DATA_DIR / "submissions/V07/resubmission")
    prior = {"findings": {f["id"]: f for f in r1["findings"]}, "changed": changed, "reads": r1["reads"]}
    _, r2 = _run("submissions/V07/resubmission", prior=prior)
    assert r2["decision"]["status"] == "approved"
    rerun = {f["id"] for f in r2["findings"] if not f["reused"]}
    assert {"doc.cancelled_cheque", "doc.msme_certificate", "bank.holder", "reg.msme"} <= rerun
    assert "reg.gst" not in rerun and "doc.gst_certificate" not in rerun


@pytest.mark.parametrize("msme_type,days", [("Micro", 45), ("Small", 45), ("Medium", 60), (None, 60)])
def test_45_day_rule_covers_only_micro_and_small(msme_type, days):
    d = pipeline.decide([], registry.policy(), msme_type)
    assert d["status"] == "approved" and d["payment_terms_days"] == days


def test_one_mistake_gets_one_question():
    # V08 typed a director's personal PAN. That also breaks "GSTIN contains the PAN" and "PAN in the business's name",
    # but the vendor should get a single question about the PAN, with a slot to upload the right PAN card.
    _, res = _run("submissions/V08")
    asks = res["decision"]["vendor_asks"]
    assert [a["code"] for a in asks] == ["pan_is_individual"]
    assert asks[0]["doc"] == "pan_card"
    assert len(res["decision"]["reasons"]) >= 2  # the follow-on findings are still recorded as evidence


def test_document_names_keep_their_acronyms():
    assert pipeline._lc("GST registration certificate") == "GST registration certificate"
    assert pipeline._lc("PAN card") == "PAN card"
    assert pipeline._lc("Cancelled cheque") == "cancelled cheque"
    _, res = _run("submissions/V09")
    assert "Your GST registration certificate is too blurred" in res["decision"]["vendor_asks"][0]["ask"]


def test_bank_cut_off_inside_a_suffix_still_matches():
    from app import namematch
    rules = registry.policy()["name_match"]
    assert namematch.compare("SWIFTLINE COURIERS PRIVATE LIMI", "Swiftline Couriers Private Limited", rules)["match"]
    assert not namematch.compare("SWIFTLINE COURIERS PRIVATE LIMI", "Swiftway Couriers Private Limited", rules)["match"]
