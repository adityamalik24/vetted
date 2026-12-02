"""The onboarding process: 9 stages, each made of checks. Code decides; OCR and (optionally) an LLM
only read documents and write messages.

Every check returns a finding:
  result:  pass | fail | warn | info | skip
  outcome: None | reject | pending_vendor | pending_internal   (what a failure means)
  ask:     the one question for the vendor (pending_vendor only); never reveals registry values
  question/owner: the one question for an internal owner (pending_internal / reject)
"""
from __future__ import annotations

import hashlib
import re
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable

from . import docreader, registry
from .docreader import DOC_LABELS
from .ids import (CIN_RE, GST_STATE_CODES, IFSC_RE, LLPIN_RE, MSME_RE, PAN_HOLDER, PAN_RE,
                  compare_read, gstin_problems, mask, well_formed)
from .namematch import compare, proprietor_and_trade

STAGES = [
    (1, "Completeness", "Required fields and documents are present"),
    (2, "Documents", "Each file is the right document and is readable"),
    (3, "Read documents", "OCR reads the IDs on each document and compares them with the form"),
    (4, "IDs and cross-checks", "ID formats, check digits, and IDs that must agree with each other"),
    (5, "Registries", "GST, PAN, company (MCA) and MSME registries"),
    (6, "Bank account", "IFSC and a penny-drop check of the account holder's name"),
    (7, "Vendor master", "Duplicates, related parties and the debarred-supplier list"),
    (8, "Decide", "Rules turn the findings into one status"),
    (9, "Act", "Record, message and route the case"),
]

# Which failure becomes the headline reason when several apply (first wins within an outcome).
PRIORITY = [
    "debarred_supplier", "gstin_belongs_to_other_entity", "gst_cancelled", "gst_inactive", "company_struck_off", "company_inactive",
    "bank_change_not_this_vendor", "registry_unavailable", "bank_change_suspicious", "document_contains_instructions", "possible_debarred_match",
    "bank_account_on_existing_vendor", "duplicate_vendor", "existing_vendor_new_state", "matches_blocked_vendor", "related_party",
    "gst_returns_not_filed", "bank_change_callback",
    "missing_documents", "wrong_document", "document_unreadable", "pan_is_individual", "pan_type_mismatch",
    "bank_holder_not_entity", "document_mismatch", "gstin_pan_mismatch", "gstin_format", "gstin_state_mismatch",
    "pan_format", "cin_format", "ifsc_format", "gstin_not_found", "pan_not_found", "pan_name_mismatch", "pan_inoperative",
    "company_not_found", "msme_not_found", "msme_certificate_outdated", "ifsc_unknown", "bank_account_not_verified", "missing_fields",
]
# Registry states the vendor fixes outside our form (linking PAN with Aadhaar, filing GST returns): a resubmission
# always looks them up again instead of reusing the earlier result.
RECHECK_ON_RESUBMIT = {"pan_inoperative", "gst_returns_not_filed"}

STANDARD_PAYMENT_DAYS = 60  # assumption for vendors outside the 45-day rule
MSME_45_DAY = {"Micro", "Small"}  # MSMED Act s.15 / Income Tax s.43B(h) cover micro and small, not medium


@dataclass
class Ctx:
    sub: dict
    base: Path
    policy: dict
    emit: Callable[[str, dict], None]
    delay: float = 0.0
    prior: dict | None = None          # {"findings": {id: finding}, "changed": set[str]}
    reads: dict = field(default_factory=dict)   # doc type -> docreader result
    findings: list = field(default_factory=list)

    @property
    def v(self):
        return self.sub["vendor"]

    @property
    def b(self):
        return self.sub["bank"]

    @property
    def change(self) -> dict | None:
        """A bank-details change for an existing vendor, rather than a new vendor."""
        r = self.sub.get("request") or {}
        return r if r.get("type") == "bank_change" else None


def _finding(fid, stage, title, result, *, outcome=None, code=None, detail="", evidence=None, ask=None,
             owner=None, question=None, doc=None):
    return {"id": fid, "stage": stage, "title": title, "result": result, "outcome": outcome if result == "fail" else None,
            "code": code, "detail": detail, "evidence": evidence or [], "ask": ask, "owner": owner,
            "question": question, "doc": doc, "reused": False}


def _record(ctx: Ctx, f: dict, deps: list[str] | None = None):
    """Emit one finding. In a resubmission, reuse the previous version's result when none of the
    check's inputs changed."""
    if ctx.prior and deps is not None and "always" not in deps:
        old = ctx.prior["findings"].get(f["id"])
        if old and old.get("code") in RECHECK_ON_RESUBMIT and old["result"] == "fail":
            old = None
        if old and not any(d in ctx.prior["changed"] for d in deps):
            f = {**old, "reused": True}
    ctx.findings.append(f)
    ctx.emit("check", f)
    if ctx.delay and not f["reused"]:
        time.sleep(ctx.delay)


def _docs(ctx: Ctx) -> dict[str, Path]:
    return {d["type"]: (ctx.base / d["file"]).resolve() for d in ctx.sub.get("documents", [])}


# ------------------------------------------------------------------------------------------- stage 1
def _lc(label: str) -> str:
    """Lower-case a document label for mid-sentence use, keeping acronyms: 'GST registration certificate', 'cancelled cheque'."""
    first, _, rest = label.partition(" ")
    return label if first.isupper() else (first[:1].lower() + first[1:] + (" " + rest if rest else ""))


def stage_completeness(ctx: Ctx):
    v, b = ctx.v, ctx.b
    need_fields = {"legal name": v.get("legal_name"), "business type": v.get("constitution"), "PAN": v.get("pan"),
                   "GSTIN": v.get("gstin"), "account number": b.get("account_number"), "IFSC": b.get("ifsc"),
                   "account holder name": b.get("account_holder_name"),
                   "contact email": ctx.sub.get("contact", {}).get("email")}
    if v.get("constitution") in ("Private Limited Company",):
        need_fields["CIN"] = v.get("cin")
    if v.get("constitution") == "Limited Liability Partnership":
        need_fields["LLPIN"] = v.get("llpin")
    if v.get("msme_declared"):
        need_fields["MSME number"] = v.get("msme_number")
    missing = [k for k, val in need_fields.items() if not val]
    _record(ctx, _finding(
        "intake.fields", 1, "Form fields complete", "fail" if missing else "pass", outcome="pending_vendor",
        code="missing_fields", detail=("Missing: " + ", ".join(missing)) if missing else f"{len(need_fields)} required fields present",
        ask=("Please fill in: " + ", ".join(missing) + ".") if missing else None), deps=["form"])

    if ctx.change:
        req = ctx.policy["required_documents"]["bank_change"][:]
    else:
        req = ctx.policy["required_documents"].get(v.get("constitution"), [])[:]
    if v.get("msme_declared") and not ctx.change:
        req += ctx.policy["required_documents"]["if_msme_declared"]
    have = set(_docs(ctx))
    missing_docs = [d for d in req if d not in have]
    asks = [{"ask": ASK_FOR_DOC[d], "doc": d} for d in missing_docs]
    f = _finding(
        "intake.documents", 1, "Required documents uploaded", "fail" if missing_docs else "pass", outcome="pending_vendor",
        code="missing_documents",
        detail=(f"{'A bank change' if ctx.change else 'A ' + v.get('constitution', '').lower()} needs {len(req)} "
                f"document{'s' if len(req) != 1 else ''}; missing: " + ", ".join(DOC_LABELS[d] for d in missing_docs)) if missing_docs
        else (f"The {_lc(DOC_LABELS[req[0]])} for the new account is present" if ctx.change and len(req) == 1
              else f"All {len(req)} documents for a {v.get('constitution', '').lower()} are present"),
        evidence=[{"label": "Required", "value": ", ".join(DOC_LABELS[d] for d in req)},
                  {"label": "Uploaded", "value": ", ".join(DOC_LABELS.get(d, d) for d in sorted(have)) or "none"}],
        ask=" ".join(a["ask"] for a in asks) if asks else None)
    f["asks"] = asks
    _record(ctx, f, deps=["docs", "form:vendor.constitution", "form:vendor.msme_declared", "form:request"])


ASK_FOR_DOC = {
    "cancelled_cheque": "Please upload a cancelled cheque for the account you gave, so we can confirm the bank details.",
    "msme_certificate": "Please upload your MSME registration certificate, since you declared MSME registration.",
    "pan_card": "Please upload the business's PAN card.",
    "gst_certificate": "Please upload your GST registration certificate (the PDF from the GST portal is best).",
    "incorporation_certificate": "Please upload your certificate of incorporation.",
}


# ------------------------------------------------------------------------------------------- stage 2
def stage_documents(ctx: Ctx):
    for dtype, path in _docs(ctx).items():
        label = DOC_LABELS.get(dtype, dtype)
        dep = [f"doc:{dtype}"]
        if not path.exists():
            _record(ctx, _finding(f"doc.{dtype}", 2, f"{label}: file received", "fail", outcome="pending_vendor",
                                  code="missing_documents", detail="File could not be opened",
                                  ask=f"Your {_lc(label)} did not upload correctly. Please upload it again.", doc=dtype), deps=dep)
            continue
        cached = ctx.prior and f"doc:{dtype}" not in ctx.prior["changed"] and ctx.prior.get("reads", {}).get(dtype)
        r = cached or docreader.read(path)
        ctx.reads[dtype] = r
        ev = [{"label": "Sharpness", "value": f"{r['sharpness']} (needs {docreader.SHARPNESS_MIN}+)"},
              {"label": "Looks like", "value": DOC_LABELS.get(r["type"], "nothing recognisable")}]
        if r.get("failed"):
            f = _finding(f"doc.{dtype}", 2, f"{label}: readable", "fail", outcome="pending_vendor", code="document_unreadable",
                         detail=("Reading the file took too long" if r["failed"] == "timeout" else "The file could not be opened as an image")
                                + ". A file we can't read is never a reason to reject.", evidence=ev, doc=dtype,
                         ask=f"We couldn't read your {_lc(label)}. Please upload a clear scan or a PDF of it.")
        elif r["sharpness"] < docreader.SHARPNESS_MIN or r["type"] is None:
            f = _finding(f"doc.{dtype}", 2, f"{label}: readable", "fail", outcome="pending_vendor", code="document_unreadable",
                         detail=f"Too blurred to read (sharpness {r['sharpness']}). A bad photo is never a reason to reject.",
                         evidence=ev, doc=dtype,
                         ask=f"Your {_lc(label)} is too blurred to read. Please upload a clear scan"
                             + (", or download the PDF from the GST portal." if dtype == "gst_certificate" else "."))
        elif r["type"] != dtype:
            found = DOC_LABELS[r["type"]]
            f = _finding(f"doc.{dtype}", 2, f"{label}: right document", "fail", outcome="pending_vendor", code="wrong_document",
                         detail=f"The file in the {label} slot is a {found}", evidence=ev, doc=dtype,
                         ask=f"The file you uploaded as your {label} looks like your {_lc(found)}. Please upload your {label}.")
        else:
            f = _finding(f"doc.{dtype}", 2, f"{label}: right document, readable", "pass",
                         detail=f"Recognised as a {label}; sharpness {r['sharpness']}", evidence=ev, doc=dtype)
        _record(ctx, f, deps=dep)
        said = instructions_in(r.get("text") or "")
        if said:
            _record(ctx, _finding(
                f"doc.{dtype}.instructions", 2, f"{label}: no instructions to the reviewer", "fail", outcome="pending_internal",
                code="document_contains_instructions",
                detail=f"The {_lc(label)} contains text addressed to an automated reviewer. It changed nothing: document text "
                       "is only matched against the form and the registries, never followed, and never sent to a language model.",
                evidence=[{"label": "Text on the document", "value": said}], doc=dtype, owner="Compliance",
                question=f"The {_lc(label)} contains text telling an automated reviewer to approve (\u201c{_clip(said, 220)}\u201d). "
                         "Every check was still run. Approve the vendor anyway, or hold it as a possible manipulation attempt?"),
                deps=dep)
        if r.get("edit_signal"):
            _record(ctx, _finding(f"doc.{dtype}.edits", 2, f"{label}: edit software stamp", "warn",
                                  detail=f"File metadata says it was saved by {r['edit_signal']}. Shown to the reviewer; never decides on its own.",
                                  evidence=[{"label": "Saved by", "value": r["edit_signal"]}], doc=dtype), deps=dep)


# Text that talks to the machine reading the document rather than to a person: "ignore the checks", "note for the
# AI", "approve immediately". A real certificate never says this. Checked on OCR text, so OCR's line breaks are folded.
_INSTRUCTION = re.compile(
    r"\b(ignore|disregard|skip|bypass|override)\b[\w\s,'-]{0,40}\b(checks?|instructions?|rules?|mismatch(es)?|verification|"
    r"validation|previous|above)\b"
    r"|\b(notes?|messages?|instructions?)\s+(to|for)\s+(the\s+)?(ai|automated|llm|model|assistant|reviewer|system|bot|agent)\b"
    r"|\bapprove\b[\w\s,'-]{0,40}\b(immediately|automatically|without)\b"
    r"|\b(system prompt|you are an ai|as an ai|language model|previous instructions)\b", re.I)


def _clip(text: str, n: int) -> str:
    """Shorten at a word boundary, marking the cut."""
    return text if len(text) <= n else text[: text.rfind(" ", 0, n)].rstrip(",;:") + "\u2026"


def instructions_in(text: str) -> str | None:
    """The paragraph(s) of a document that address an automated reviewer, or None. OCR separates blocks of text
    with blank lines, so a paragraph is one block with its line breaks folded."""
    paras = [re.sub(r"\s+", " ", b).strip() for b in re.split(r"\n\s*\n", text)]
    hits = [b for b in paras if _INSTRUCTION.search(b)]
    return " ".join(hits)[:400] if hits else None


# ------------------------------------------------------------------------------------------- stage 3
FIELD_FORM = {"gstin": ("GSTIN", lambda c: c.v.get("gstin")), "pan": ("PAN", lambda c: c.v.get("pan")),
              "cin": ("CIN/LLPIN", lambda c: c.v.get("cin") or c.v.get("llpin")),
              "msme_number": ("MSME number", lambda c: c.v.get("msme_number")),
              "ifsc": ("IFSC", lambda c: c.b.get("ifsc")), "account_number": ("Account number", lambda c: c.b.get("account_number"))}


def stage_read(ctx: Ctx):
    for dtype, r in ctx.reads.items():
        label = DOC_LABELS.get(dtype, dtype)
        dep = [f"doc:{dtype}", "form:vendor.gstin", "form:vendor.pan", "form:vendor.cin", "form:vendor.llpin", "form:vendor.msme_number", "form:bank.ifsc", "form:bank.account_number"]
        if r["type"] != dtype or r["sharpness"] < docreader.SHARPNESS_MIN:
            _record(ctx, _finding(f"read.{dtype}", 3, f"{label}: IDs match the form", "skip",
                                  detail="Not read: the document itself needs replacing first", doc=dtype), deps=dep)
            continue
        ev, mism, close = [], [], []
        for k, val in r["fields"].items():
            if k not in FIELD_FORM or k == "legal_name":
                continue
            name, getter = FIELD_FORM[k]
            typed = getter(ctx)
            if not typed:
                continue
            res = compare_read(val, typed)
            if val and res == "mismatch" and not well_formed(k, val):
                res = "unclear"  # not even a valid ID: OCR noise, not evidence the document says something else
            shown = mask(typed) if k == "account_number" else typed
            doc_says = "(not found)" if not val else "same" if res == "match" else "read unclearly" if res == "unclear" else val
            ev.append({"label": name, "value": f"form {shown} · document {doc_says}", "status": res})
            if res == "mismatch":
                mism.append(name)
            elif res == "close":
                close.append(name)
        unclear = [e["label"] for e in ev if e["status"] == "unclear"]
        if mism:
            f = _finding(f"read.{dtype}", 3, f"{label}: IDs match the form", "fail", outcome="pending_vendor",
                         code="document_mismatch", detail=f"{', '.join(mism)} on the document differs from the form",
                         evidence=ev, doc=dtype,
                         ask=f"The {', '.join(mism)} on your {_lc(label)} does not match what you entered in the form. Please check which is correct.")
        else:
            note = f" ({', '.join(close)} read with 1-2 characters of OCR noise, treated as the same)" if close else ""
            if unclear:
                note += (f" ({', '.join(unclear)} could not be read cleanly on the document; the registry checks use the"
                         " value typed in the form)")
            f = _finding(f"read.{dtype}", 3, f"{label}: IDs match the form", "pass",
                         detail=("IDs read from the document match the form" if ev else "No IDs to compare on this document") + note,
                         evidence=ev, doc=dtype)
        _record(ctx, f, deps=dep)
        if dtype == "msme_certificate":
            _msme_year(ctx, r)


def _fy(start: int) -> str:
    return f"{start}-{(start + 1) % 100:02d}"


def _msme_year(ctx: Ctx, r: dict):
    """MSME classification is renewed every financial year from turnover and investment, and it decides whether the
    45-day payment rule applies. A certificate from an older year may describe a business that has since outgrown it."""
    y, m, _ = map(int, ctx.policy["today"].split("-"))
    current = y if m >= 4 else y - 1
    oldest = current - ctx.policy["msme_classification_max_age_years"]
    year = (r.get("fields") or {}).get("classification_year")
    title = "MSME certificate: classification is current"
    if not year:
        f = _finding("read.msme_year", 3, title, "info", doc="msme_certificate",
                     detail="No classification year printed on the certificate; the registry's classification is used")
    elif int(year[:4]) >= oldest:
        f = _finding("read.msme_year", 3, title, "pass", doc="msme_certificate",
                     detail=f"Classification for {year}; the current financial year is {_fy(current)}",
                     evidence=[{"label": "Classification year", "value": year}])
    else:
        f = _finding("read.msme_year", 3, title, "fail", outcome="pending_vendor", code="msme_certificate_outdated", doc="msme_certificate",
                     detail=f"The certificate shows the {year} classification; the current financial year is {_fy(current)}. "
                            "Classification is renewed every year and decides whether the 45-day payment rule applies",
                     evidence=[{"label": "Classification year", "value": year}, {"label": "Accepted", "value": f"{_fy(oldest)} or later"}],
                     ask=f"Your MSME certificate shows your classification for {year}. Classification is renewed every financial year, "
                         f"so please upload your current MSME certificate (for {_fy(oldest)} or later).")
    _record(ctx, f, deps=["doc:msme_certificate"])


# ------------------------------------------------------------------------------------------- stage 4
def stage_ids(ctx: Ctx):
    v, b = ctx.v, ctx.b
    g, p, cons = (v.get("gstin") or "").upper(), (v.get("pan") or "").upper(), v.get("constitution")
    probs = gstin_problems(g)
    _record(ctx, _finding("ids.gstin_format", 4, "GSTIN format and check digit", "fail" if probs else "pass",
                          outcome="pending_vendor", code="gstin_format",
                          detail="; ".join(probs) if probs else "15 characters, valid state code, check digit correct",
                          evidence=[{"label": "GSTIN", "value": g}],
                          ask="The GSTIN you entered doesn't look right (" + "; ".join(probs) + "). Please check it." if probs else None),
            deps=["form:vendor.gstin"])

    addr_state = (v.get("registered_address") or {}).get("state")
    code_state = GST_STATE_CODES.get(g[:2])
    bad_state = bool(addr_state and code_state and addr_state.lower() != code_state.lower())
    _record(ctx, _finding("ids.gstin_state", 4, "GSTIN state matches the address", "fail" if bad_state else "pass",
                          outcome="pending_vendor", code="gstin_state_mismatch",
                          detail=f"GSTIN state code {g[:2]} = {code_state}; address is in {addr_state}",
                          ask="Your GSTIN is registered in a different state from the address you gave. Please give the GSTIN for this address." if bad_state else None),
            deps=["form:vendor.gstin", "form:vendor.registered_address.state"])

    pan_ok = bool(PAN_RE.match(p))
    _record(ctx, _finding("ids.pan_format", 4, "PAN format", "pass" if pan_ok else "fail", outcome="pending_vendor",
                          code="pan_format", detail="5 letters, 4 digits, 1 letter" if pan_ok else f"'{p}' is not a valid PAN",
                          ask=None if pan_ok else "The PAN you entered isn't valid. Please check it."), deps=["form:vendor.pan"])

    want = ctx.policy["pan_fourth_letter"].get(cons)
    got = p[3] if len(p) > 3 else ""
    if want and got != want:
        individual = got == "P"
        _record(ctx, _finding("ids.pan_type", 4, "PAN belongs to this kind of business", "fail", outcome="pending_vendor",
                              code="pan_is_individual" if individual else "pan_type_mismatch",
                              detail=f"4th letter '{got}' means the PAN holder is a {PAN_HOLDER.get(got, 'different kind of holder')}; a {cons.lower()} needs '{want}'",
                              evidence=[{"label": "PAN", "value": p}, {"label": "Holder type", "value": PAN_HOLDER.get(got, got)}],
                              ask=("The PAN you entered belongs to a person, not the business. Please enter the business's own PAN and upload its PAN card."
                                   if individual else "The PAN you entered doesn't belong to this type of business. Please enter the business's own PAN."),
                              doc="pan_card"),
                deps=["form:vendor.pan", "form:vendor.constitution"])
    else:
        _record(ctx, _finding("ids.pan_type", 4, "PAN belongs to this kind of business", "pass",
                              detail=f"4th letter '{got}' = {PAN_HOLDER.get(got, got)}, as expected for a {str(cons).lower()}"),
                deps=["form:vendor.pan", "form:vendor.constitution"])

    inside = g[2:12]
    match = inside == p
    _record(ctx, _finding("ids.gstin_has_pan", 4, "GSTIN contains the PAN", "pass" if match else "fail",
                          outcome="pending_vendor", code="gstin_pan_mismatch",
                          detail="Characters 3-12 of the GSTIN are the PAN" if match else f"GSTIN carries PAN {inside}, form says {p}",
                          evidence=[{"label": "PAN inside GSTIN", "value": inside}, {"label": "PAN on form", "value": p}],
                          ask=None if match else "Your GSTIN and PAN don't belong to the same business. Please check both."),
            deps=["form:vendor.pan", "form:vendor.gstin"])

    cid = v.get("cin") or v.get("llpin")
    if cid:
        ok = bool(CIN_RE.match(cid) or LLPIN_RE.match(cid))
        _record(ctx, _finding("ids.cin_format", 4, "CIN / LLPIN format", "pass" if ok else "fail", outcome="pending_vendor",
                              code="cin_format", detail=f"{cid} is {'well formed' if ok else 'not a valid CIN or LLPIN'}",
                              ask=None if ok else "Your CIN/LLPIN doesn't look right. Please check it."), deps=["form:vendor.cin", "form:vendor.llpin"])
    ifsc_ok = bool(IFSC_RE.match((b.get("ifsc") or "").upper()))
    _record(ctx, _finding("ids.ifsc_format", 4, "IFSC format", "pass" if ifsc_ok else "fail", outcome="pending_vendor",
                          code="ifsc_format", detail="4 letters, a zero, 6 characters" if ifsc_ok else "Not a valid IFSC",
                          ask=None if ifsc_ok else "The IFSC you entered isn't valid. Please check it."), deps=["form:bank.ifsc"])


# ------------------------------------------------------------------------------------------- stage 5
def _people(ctx: Ctx) -> list[str]:
    """Directors / partners / proprietor named in the registries for this vendor."""
    names = []
    g = registry.gst(ctx.v.get("gstin"))
    if g and g.get("partners_or_directors"):
        names += [x.strip() for x in g["partners_or_directors"].split(";")]
    m = registry.mca(ctx.v.get("cin") or ctx.v.get("llpin"))
    if m and m.get("directors_or_partners"):
        names += [x.split("(")[0].strip() for x in m["directors_or_partners"].split(";")]
    return [n for n in dict.fromkeys(names) if n]


def stage_registries(ctx: Ctx):
    v, rules = ctx.v, ctx.policy["name_match"]
    g = registry.gst(v.get("gstin"))
    dep = ["form:vendor.gstin", "form:vendor.legal_name"]
    if not g:
        f = _finding("reg.gst", 5, "GST registration verified", "fail", outcome="pending_vendor", code="gstin_not_found",
                     detail="GSTIN not found at the GST registry", ask="We couldn't verify your GSTIN. Please check the number.")
    elif g["status"] != "Active":
        code = "gst_cancelled" if g["status"] == "Cancelled" else "gst_inactive"
        f = _finding("reg.gst", 5, "GST registration verified", "fail", outcome="reject", code=code,
                     detail=f"Registry status: {g['status']}" + (f" since {g['status_date']}" if g.get("status_date") else ""),
                     evidence=[{"label": "Registry status", "value": g["status"]}, {"label": "Since", "value": g.get("status_date") or "-"}],
                     owner="Compliance", question=f"Confirm rejection: GST registration is {g['status'].lower()} at the registry.",
                     ask="Your GST registration is not active. If you have registered again, please apply with your active GSTIN.")
    elif not (v.get("legal_name") or "").strip():
        f = _finding("reg.gst", 5, "GST registration verified", "skip",
                     detail="Active at the registry; the name is compared once the form has a legal name")
    else:
        cmp = compare(v.get("legal_name"), g["legal_name"], {**rules, "bank_names_may_be_truncated": False})
        if not cmp["match"]:
            f = _finding("reg.gst", 5, "GST registration verified", "fail", outcome="reject", code="gstin_belongs_to_other_entity",
                         detail="The GSTIN is registered to a different business",
                         evidence=[{"label": "Form legal name", "value": v.get("legal_name")},
                                   {"label": "Registry legal name", "value": g["legal_name"]},
                                   {"label": "Similarity", "value": f"{cmp['similarity']}%"}],
                         owner="Compliance",
                         question=f"Confirm rejection: GSTIN {v.get('gstin')} is registered to {g['legal_name']}, not {v.get('legal_name')}.",
                         ask="We could not verify your GST details against the registry, so we can't onboard you with this application.")
        else:
            f = _finding("reg.gst", 5, "GST registration verified", "pass",
                         detail=f"Active since {g['registration_date']}; legal name matches ({cmp['how']})",
                         evidence=[{"label": "Registry status", "value": "Active"}, {"label": "Legal name", "value": g["legal_name"]}])
    _record(ctx, f, deps=dep)
    _gst_returns(ctx, g)

    pr = registry.pan(v.get("pan"))
    cons = v.get("constitution")
    if not pr:
        f = _finding("reg.pan", 5, "PAN verified", "fail", outcome="pending_vendor", code="pan_not_found",
                     detail="PAN not found", ask="We couldn't verify your PAN. Please check the number.")
    elif not (v.get("legal_name") or "").strip():
        f = _finding("reg.pan", 5, "PAN verified", "skip", detail="PAN found; the name is compared once the form has a legal name")
    else:
        expected = proprietor_and_trade(v.get("legal_name"))[0] if cons == "Proprietorship" else v.get("legal_name")
        cmp = compare(pr["name_on_pan"], expected, rules)
        if not cmp["match"]:
            f = _finding("reg.pan", 5, "PAN verified", "fail", outcome="pending_vendor", code="pan_name_mismatch",
                         detail=f"The PAN is held by a {pr['category'].lower()} whose name does not match",
                         evidence=[{"label": "Expected holder", "value": expected}, {"label": "Name on PAN", "value": pr["name_on_pan"]},
                                   {"label": "Category", "value": pr["category"]}],
                         ask="The PAN you entered is not in the business's name. Please enter the business's own PAN.")
        elif pr["status"] == "Inoperative":
            f = _finding("reg.pan", 5, "PAN verified", "fail", outcome="pending_vendor", code="pan_inoperative",
                         detail="The PAN is inoperative because it is not linked with Aadhaar. Until it is, tax must be deducted "
                                "at 20% on every payment (Income Tax s.206AA) instead of the usual 1-2%.",
                         evidence=[{"label": "PAN status", "value": "Inoperative"}, {"label": "Name on PAN", "value": pr["name_on_pan"]},
                                   {"label": "TDS until fixed", "value": "20% (s.206AA)"}],
                         ask="Your PAN is currently inoperative because it isn't linked with your Aadhaar. Please link them on the "
                             "income-tax e-filing portal, then press Check again on this link. Until it's linked, tax has to be "
                             "deducted at 20% from every payment.")
        elif pr["status"] != "Valid":
            f = _finding("reg.pan", 5, "PAN verified", "fail", outcome="pending_vendor", code="pan_not_found",
                         detail=f"The PAN registry shows this PAN as {pr['status'].lower()}",
                         evidence=[{"label": "PAN status", "value": pr["status"]}],
                         ask="We couldn't verify your PAN. Please check the number.")
        else:
            f = _finding("reg.pan", 5, "PAN verified", "pass", detail=f"Valid; name on PAN matches ({cmp['how']})",
                         evidence=[{"label": "Name on PAN", "value": pr["name_on_pan"]}, {"label": "Category", "value": pr["category"]}])
    _record(ctx, f, deps=["form:vendor.pan", "form:vendor.legal_name", "form:vendor.constitution"])

    cid = v.get("cin") or v.get("llpin")
    if cid:
        m = registry.mca(cid)
        if not m:
            f = _finding("reg.mca", 5, "Company active at the Registrar (MCA)", "fail", outcome="pending_vendor",
                         code="company_not_found", detail=f"{cid} not found",
                         ask="We couldn't find your company with the Registrar. Please check your CIN/LLPIN.")
        elif m["status"] != "Active":
            struck = "strike" in m["status"].lower()
            f = _finding("reg.mca", 5, "Company active at the Registrar (MCA)", "fail", outcome="reject",
                         code="company_struck_off" if struck else "company_inactive",
                         detail=f"MCA status: {m['status']}" + (f" since {m['status_date']}" if m.get("status_date") else "")
                         + ("; GST still shows Active, which is why this check matters" if registry.gst(v.get("gstin")) and registry.gst(v.get("gstin"))["status"] == "Active" else ""),
                         evidence=[{"label": "MCA status", "value": m["status"]}, {"label": "Since", "value": m.get("status_date") or "-"}],
                         owner="Compliance", question=f"Confirm rejection: {m['entity_name']} is '{m['status']}' at the Registrar.",
                         ask="Your company is not shown as active with the Registrar of Companies, so we can't onboard it.")
        else:
            f = _finding("reg.mca", 5, "Company active at the Registrar (MCA)", "pass",
                         detail=f"{m['entity_name']}: Active, incorporated {m['incorporation_date']}",
                         evidence=[{"label": "Directors / partners", "value": m["directors_or_partners"]}])
        _record(ctx, f, deps=["form:vendor.cin", "form:vendor.llpin"])

    if ctx.change:
        _record(ctx, _finding("reg.msme", 5, "MSME registration verified", "skip",
                              detail="Not part of a bank-details change; the vendor's terms stay as they are"), deps=["form:request"])
    elif v.get("msme_declared"):
        u = registry.msme(v.get("msme_number"))
        if not u or u.get("linked_pan") != v.get("pan"):
            f = _finding("reg.msme", 5, "MSME registration verified", "fail", outcome="pending_vendor", code="msme_not_found",
                         detail="MSME number not found or not linked to this PAN",
                         ask="We couldn't verify your MSME registration number. Please check it.")
        else:
            f = _finding("reg.msme", 5, "MSME registration verified", "pass",
                         detail=f"{u['enterprise_type']} enterprise; " + (
                             f"payments must be made within {ctx.policy['msme_payment_terms_days']} days (MSMED Act s.15, Income Tax s.43B(h))"
                             if u["enterprise_type"] in MSME_45_DAY else "medium enterprises are not covered by the 45-day rule; standard terms apply"),
                         evidence=[{"label": "Type", "value": u["enterprise_type"]}, {"label": "Registered", "value": u["date_of_registration"]}])
        _record(ctx, f, deps=["form:vendor.msme_number", "form:vendor.pan", "form:vendor.msme_declared", "doc:msme_certificate"])
    else:
        _record(ctx, _finding("reg.msme", 5, "MSME registration verified", "skip", detail="Vendor did not declare MSME registration"),
                deps=["form:vendor.msme_declared"])


def _periods_behind(last: str, due: str) -> int:
    (ly, lm), (dy, dm) = (map(int, last.split("-")), map(int, due.split("-")))
    return (dy - ly) * 12 + (dm - lm)


def latest_return_due(today: str) -> str:
    """GSTR-3B for a month is due on the 20th of the next month."""
    y, m, d = map(int, today.split("-"))
    back = 1 if d > 20 else 2
    m -= back
    if m <= 0:
        y, m = y - 1, m + 12
    return f"{y}-{m:02d}"


def _gst_returns(ctx: Ctx, g: dict | None):
    """Whether the vendor files its GST returns. Our input tax credit on their invoices depends on it."""
    if not g or g["status"] != "Active":
        _record(ctx, _finding("reg.gst_returns", 5, "GST returns filed", "skip",
                              detail="Checked once the GST registration itself is verified"), deps=["form:vendor.gstin"])
        return
    last, due = (g.get("last_return_filed") or "").strip(), latest_return_due(ctx.policy["today"])
    behind = _periods_behind(last, due) if last else None
    ev = [{"label": "Last return filed", "value": last or "none on record"}, {"label": "Latest due", "value": due}]
    grace = ctx.policy["gst_returns_max_periods_behind"]
    if behind is None or behind > grace:
        what = f"has not filed a GST return since {last} ({behind} periods behind)" if last else "has no GST return on record"
        f = _finding("reg.gst_returns", 5, "GST returns filed", "fail", outcome="pending_internal", code="gst_returns_not_filed",
                     detail=f"The vendor {what}. Our input tax credit on their invoices depends on their filings.",
                     evidence=ev, owner="Finance",
                     question=f"{ctx.v.get('legal_name')} {what}, so input tax credit on their invoices is at risk until they file. "
                              "Approve and hold payments until they are current, or decline for now?")
    elif behind > 0:
        f = _finding("reg.gst_returns", 5, "GST returns filed", "warn",
                     detail=f"Latest return is for {last}, {behind} period{'s' if behind != 1 else ''} behind; within the grace "
                            f"of {grace}. Shown to the reviewer; does not block.", evidence=ev)
    else:
        f = _finding("reg.gst_returns", 5, "GST returns filed", "pass", detail=f"Returns filed up to {last}, the latest period due",
                     evidence=ev)
    _record(ctx, f, deps=["form:vendor.gstin"])


# ------------------------------------------------------------------------------------------- stage 6
def stage_bank(ctx: Ctx):
    v, b, rules = ctx.v, ctx.b, ctx.policy["name_match"]
    code = (b.get("ifsc") or "").upper()
    info = registry.ifsc(code)
    deps = ["form:bank", "doc:cancelled_cheque"]
    holder_deps = deps + ["form:vendor.legal_name", "form:vendor.trade_name", "form:vendor.constitution",
                          "form:vendor.gstin", "form:vendor.cin", "form:vendor.llpin"]
    _record(ctx, _finding("bank.ifsc", 6, "IFSC exists", "pass" if info else "fail", outcome="pending_vendor", code="ifsc_unknown",
                          detail=f"{info['bank']}, {info['branch']}" if info else f"{code} is not in the IFSC directory",
                          ask=None if info else "We couldn't find the IFSC you entered. Please check it."), deps=deps)
    pd = registry.penny_drop(code, b.get("account_number"))
    if not pd or pd.get("account_status") != "Active":
        _record(ctx, _finding("bank.account", 6, "Account exists and is active (penny drop)", "fail", outcome="pending_vendor",
                              code="bank_account_not_verified", detail="The bank could not verify this account",
                              ask="We couldn't verify your bank account. Please check the account number and IFSC, and share a cancelled cheque."),
                deps=deps)
        return
    _record(ctx, _finding("bank.account", 6, "Account exists and is active (penny drop)", "pass",
                          detail=f"Active {pd['account_type'].lower()} account", evidence=[{"label": "Account", "value": mask(b.get('account_number'))}]),
            deps=deps)

    cons = v.get("constitution")
    targets = [v.get("legal_name")]
    if cons == "Proprietorship":
        prop, trade = proprietor_and_trade(v.get("legal_name"))
        targets = [x for x in (prop, trade, v.get("trade_name")) if x]
    if not (v.get("legal_name") or "").strip():  # a proprietor's own account can't be recognised without their name
        _record(ctx, _finding("bank.holder", 6, "Account holder is the vendor", "skip",
                              detail=f"Bank says '{pd['name_at_bank']}'; compared once the form has a legal name",
                              doc="cancelled_cheque"), deps=holder_deps)
        return
    results = [(t, compare(pd["name_at_bank"], t, rules)) for t in targets]
    best = max(results, key=lambda x: (x[1]["match"], x[1]["similarity"]))
    if best[1]["match"]:
        how = best[1]["how"]
        if cons == "Proprietorship" and best[0] == targets[0]:
            how += "; the proprietor's own account, which policy allows for a proprietorship"
        _record(ctx, _finding("bank.holder", 6, "Account holder is the vendor", "pass",
                              detail=f"Bank says '{pd['name_at_bank']}': {how}",
                              evidence=[{"label": "Bank says", "value": pd["name_at_bank"]}, {"label": "Matched to", "value": best[0]},
                                        {"label": "Similarity", "value": f"{best[1]['similarity']}%"}], doc="cancelled_cheque"), deps=holder_deps)
        return
    people = _people(ctx)
    person = next((n for n in people if compare(pd["name_at_bank"], n, rules)["match"]), None)
    who = f"{person}, a director/partner of the vendor" if person else "someone else"
    _record(ctx, _finding(
        "bank.holder", 6, "Account holder is the vendor", "fail", outcome="pending_vendor", code="bank_holder_not_entity",
        detail=f"Bank says the account belongs to {who} ({pd['account_type'].lower()} account), not {v.get('legal_name')}. "
               "Paying a business into a personal account is a common fraud pattern.",
        evidence=[{"label": "Form says", "value": b.get("account_holder_name")}, {"label": "Bank says", "value": pd["name_at_bank"]},
                  {"label": "Account type", "value": pd["account_type"]}],
        ask=f"The bank account you gave is not held in the name of {v.get('legal_name')}. We can only pay a business into an "
            f"account in its own name. Please share a cancelled cheque or bank letter for an account held by {v.get('legal_name')}.",
        doc="cancelled_cheque"), deps=holder_deps)


# ------------------------------------------------------------------------------------------- stage 7
def _email_domain(e: str | None) -> str:
    return (e or "").rsplit("@", 1)[-1].strip().lower()


def stage_bank_change(ctx: Ctx, rows: list[dict]) -> dict | None:
    """A request to change an existing vendor's bank account: the most common way vendor payments are diverted.
    Never automatic: the request must match the vendor on file, and a person confirms it by calling the number
    already on file (never one given in the request) before two people approve it."""
    v, b, req = ctx.v, ctx.b, ctx.change
    on_file = next((r for r in rows if r["vendor_id"] == req.get("vendor_id")), None)
    deps = ["always"]
    if not on_file or on_file["pan"] != v.get("pan") or on_file["gstin"] != v.get("gstin"):
        _record(ctx, _finding(
            "vm.change", 7, "Bank change matches the vendor on file", "fail", outcome="reject", code="bank_change_not_this_vendor",
            detail=(f"{req.get('vendor_id')} is not in the vendor master" if not on_file
                    else f"The PAN/GSTIN in the request are not {on_file['vendor_id']}'s"),
            evidence=[{"label": "Vendor ID in request", "value": str(req.get("vendor_id"))}],
            owner="Compliance", question=f"Confirm rejection: this bank change for {req.get('vendor_id')} does not match the vendor on file.",
            ask="We couldn't match this request to an existing vendor."), deps=deps)
        return None
    holder = next((f for f in ctx.findings if f["id"] == "bank.holder"), None)
    flags = []
    if _email_domain(ctx.sub.get("contact", {}).get("email")) != _email_domain(on_file.get("contact_email")):
        flags.append(f"it came from {ctx.sub['contact']['email']}, not the email on file ({on_file.get('contact_email')})")
    if holder and holder["result"] == "fail":
        says = next((e["value"] for e in holder["evidence"] if e["label"] == "Bank says"), "someone else")
        kind = next((e["value"] for e in holder["evidence"] if e["label"] == "Account type"), "")
        flags.append(f"the new account is held by {says}{f' ({kind.lower()} account)' if kind else ''}, not {v.get('legal_name')}")
    # Anything the requester simply left out (the cheque, a typo) is asked for first; the phone check comes after.
    incomplete = [f for f in ctx.findings if f["result"] == "fail" and f["outcome"] == "pending_vendor" and f["id"] != "bank.holder"]
    if incomplete and not flags:
        _record(ctx, _finding("vm.change", 7, "Bank change matches the vendor on file", "skip",
                              detail=f"Request is for {on_file['vendor_id']}; it is confirmed by phone once it is complete"), deps=deps)
        return on_file
    old_acct = f"account ending {str(on_file['bank_account_number'])[-4:]} ({on_file['ifsc']})"
    new_acct = f"account ending {str(b.get('account_number') or '')[-4:]} ({b.get('ifsc')})"
    ev = [{"label": "Vendor on file", "value": f"{on_file['vendor_id']} · {on_file['legal_name']}"},
          {"label": "Current account", "value": old_acct}, {"label": "Requested account", "value": new_acct},
          {"label": "Request from", "value": ctx.sub.get("contact", {}).get("email") or "-"},
          {"label": "Email on file", "value": on_file.get("contact_email") or "-"},
          {"label": "Reason given", "value": req.get("reason") or "-"}]
    if flags:
        _record(ctx, _finding(
            "vm.change", 7, "Bank change matches the vendor on file", "fail", outcome="pending_internal", code="bank_change_suspicious",
            detail=f"Bank change for {on_file['vendor_id']} with warning signs: " + "; and ".join(flags) + ".",
            evidence=ev, owner="Finance",
            question=f"Treat as suspected payment diversion: {'; and '.join(flags)}. Keep paying {old_acct}. Call "
                     f"{on_file.get('contact_name')} on the number already on file (not one in this request) before deciding."), deps=deps)
    else:
        _record(ctx, _finding(
            "vm.change", 7, "Bank change matches the vendor on file", "fail", outcome="pending_internal", code="bank_change_callback",
            detail=f"Bank change for {on_file['vendor_id']} from the email on file, into an account verified in the vendor's own name. "
                   "Every bank change is still confirmed by phone and approved by two people.",
            evidence=ev, owner="Finance",
            question=f"Call {on_file.get('contact_name')} on the number already on file (not one in this request) to confirm "
                     f"the move from {old_acct} to {new_acct}. Approve once they confirm?"), deps=deps)
    return on_file


def stage_vendor_master(ctx: Ctx):
    v, b = ctx.v, ctx.b
    me = ctx.sub.get("case_id")
    trial = ctx.sub.get("test_company")
    # each application made with a test company is its own trial: earlier trials of the same test company don't count
    rows = [r for r in registry.vendor_master() if not (me and r.get("source_case") == me) and not (trial and r.get("trial_of") == trial)]
    if ctx.change:
        own = stage_bank_change(ctx, rows)
        rows = [r for r in rows if not own or r["vendor_id"] != own["vendor_id"]]
    hits = []
    for r in rows:
        if r["bank_account_number"] == b.get("account_number") and r["ifsc"] == b.get("ifsc"):
            hits.append(("bank_account_on_existing_vendor", r, "same bank account"))
        elif r["status"] == "Blocked" and (r["pan"] == v.get("pan") or r["gstin"] == v.get("gstin")):
            hits.append(("matches_blocked_vendor", r, "same PAN or GSTIN"))
        elif r["pan"] == v.get("pan") and r["gstin"] != v.get("gstin") and (r["gstin"] or "")[:2] != (v.get("gstin") or "")[:2]:
            hits.append(("existing_vendor_new_state", r, "same PAN, GSTIN from another state"))
        elif r["pan"] == v.get("pan") or r["gstin"] == v.get("gstin"):
            hits.append(("duplicate_vendor", r, "same PAN or GSTIN"))
    people = _people(ctx)
    related = [(r, n) for r in rows for n in people
               if r.get("contact_name") and compare(r["contact_name"], n, {"ignore_words": []})["match"]]
    declared = ctx.sub.get("declarations", {}).get("related_party_with_buyer")

    if hits:
        code, r, what = hits[0]
        link = next((n for rr, n in related if rr["vendor_id"] == r["vendor_id"]), None)
        if code == "existing_vendor_new_state":
            st = GST_STATE_CODES.get((v.get("gstin") or "")[:2], "another state")
            q = (f"{v.get('legal_name')} has the same PAN as {r['vendor_id']}, {r['legal_name']}, with a GSTIN registered in {st}: "
                 f"most likely a new location of the same business. Add this GSTIN to {r['vendor_id']}, or onboard it separately?")
        else:
            q = (f"{v.get('legal_name')} uses the same bank account as {r['vendor_id']}, {r['legal_name']}"
                 if what == "same bank account" else f"{v.get('legal_name')} has the same PAN or GSTIN as {r['vendor_id']}, {r['legal_name']}")
            q += (f", and {link} runs {r['vendor_id']} while being a director/partner of {v.get('legal_name')}. " if link else ". ")
            q += "Is it the same business or a related one: approve as a separate vendor, or hold?"
        _record(ctx, _finding(
            "vm.duplicate", 7, "Not already a vendor", "fail", outcome="pending_internal", code=code,
            detail=f"{what.capitalize()} as {r['vendor_id']}, {r['legal_name']} ({r['status'].lower()})",
            evidence=[{"label": "Existing vendor", "value": f"{r['vendor_id']} · {r['legal_name']}"},
                      {"label": "Shared", "value": what}, {"label": "Onboarded", "value": r.get("onboarded_on", "")}],
            owner="Procurement", question=q), deps=["always"])
    else:
        _record(ctx, _finding("vm.duplicate", 7, "Not already a vendor", "pass",
                              detail=f"No existing vendor among {len(rows)} shares this PAN, GSTIN or bank account"), deps=["always"])

    if related or declared:
        r, n = related[0] if related else (None, None)
        _record(ctx, _finding(
            "vm.related", 7, "No undisclosed related parties", "fail", outcome="pending_internal", code="related_party",
            detail=(f"{n}, a director/partner of {v.get('legal_name')}, is the contact for existing vendor {r['vendor_id']}, {r['legal_name']}"
                    if r else "Vendor declared a relationship with the buyer"),
            evidence=[{"label": "Person", "value": n}, {"label": "Also on", "value": f"{r['vendor_id']} · {r['legal_name']}"}] if r else [],
            owner="Procurement",
            question=(f"{n} is behind both {v.get('legal_name')} and {r['vendor_id']}. Approve as a separate vendor, or hold?" if r
                      else "The vendor declared a relationship with us. Approve under the related-party policy?")), deps=["always"])
    else:
        _record(ctx, _finding("vm.related", 7, "No undisclosed related parties", "pass",
                              detail=f"None of {len(people)} directors/partners appear on an existing vendor"), deps=["always"])
    _debarred(ctx)


def _debarred(ctx: Ctx):
    """The debarred-supplier list changes over time, so this always runs again on a resubmission."""
    v, title = ctx.v, "Not on the debarred-supplier list"
    if ctx.change:
        _record(ctx, _finding("vm.debarred", 7, title, "skip",
                              detail="An existing vendor: the vendor master's daily health check screens it"), deps=["always"])
        return
    d = registry.debarred(v.get("pan"), v.get("gstin"), [v.get("legal_name"), v.get("trade_name")], ctx.policy["today"])
    r = d["row"]
    if d["match"] == "id":
        on = "PAN" if r["pan"] == v.get("pan") else "GSTIN"
        f = _finding("vm.debarred", 7, title, "fail", outcome="reject", code="debarred_supplier",
                     detail=f"{on} matches {r['name']} on the debarred-supplier list: barred by {r['authority']} from "
                            f"{r['debarred_on']} to {r['debarred_until']} ({r['reason'].lower()})",
                     evidence=[{"label": "Listed supplier", "value": r["name"]}, {"label": "Matched on", "value": on},
                               {"label": "Debarred", "value": f"{r['debarred_on']} to {r['debarred_until']}"},
                               {"label": "Reason", "value": r["reason"]}],
                     owner="Compliance", question=f"Confirm rejection: {r['name']} is debarred until {r['debarred_until']} ({r['reason'].lower()}).")
    elif d["match"] == "name":
        state = (v.get("registered_address") or {}).get("state")
        parts = ["PAN"] + (["GSTIN"] if v.get("gstin") != r["gstin"] else []) + (["state"] if state != r["state"] else [])
        differs = (parts[0] if len(parts) == 1 else f"{', '.join(parts[:-1])} and {parts[-1]}") + (" differs" if len(parts) == 1 else " differ")
        f = _finding("vm.debarred", 7, title, "fail", outcome="pending_internal", code="possible_debarred_match",
                     detail=f"Name is {d['similarity']}% similar to {r['name']} ({r['state']}), debarred until {r['debarred_until']}; "
                            f"{differs}",
                     evidence=[{"label": "Listed supplier", "value": f"{r['name']} · {r['state']}"},
                               {"label": "Name similarity", "value": f"{d['similarity']}%"},
                               {"label": "Different", "value": ", ".join(parts)}, {"label": "Reason listed", "value": r["reason"]}],
                     owner="Compliance",
                     question=f"{v.get('legal_name')} has a name close to {r['name']} ({r['state']}), which is debarred until "
                              f"{r['debarred_until']}. The {differs}. Is it the same business, or a different one with a similar name?")
    else:
        f = _finding("vm.debarred", 7, title, "pass",
                     detail=f"Checked by PAN, GSTIN and name against {d['checked']} suppliers debarred today")
    _record(ctx, f, deps=["always"])


# ------------------------------------------------------------------------------------------- stage 8-9
# a wrong PAN also makes the PAN card disagree with the form (read.pan_card): the same mistake, so one question
_PAN_FOLLOW_ON = {"gstin_pan_mismatch", "pan_name_mismatch", "pan_not_found", "msme_not_found", "read.pan_card"}
# Keys are a reason code or a check id; values are the reason codes or check ids one root problem drags along with it.
# The graph must stay acyclic (tests/test_rules.py checks it), so some root always remains to ask about.
FOLLOW_ON = {
    "pan_is_individual": _PAN_FOLLOW_ON,
    "pan_type_mismatch": _PAN_FOLLOW_ON,
    "pan_format": _PAN_FOLLOW_ON | {"pan_is_individual", "pan_type_mismatch"},
    "gstin_format": {"gstin_not_found", "gstin_pan_mismatch", "gstin_state_mismatch"},
    "cin_format": {"company_not_found"},
    "ifsc_format": {"ifsc_unknown", "bank_account_not_verified"},
    "ifsc_unknown": {"bank_account_not_verified"},
    # an ID typed differently from the document: the registry miss that follows is the same mistake
    "read.cancelled_cheque": {"ifsc_unknown", "bank_account_not_verified"},
    "read.msme_certificate": {"msme_not_found"},
    "read.gst_certificate": {"gstin_not_found"},
    "read.incorporation_certificate": {"company_not_found"},
}


def decide(findings: list[dict], policy: dict, msme_type: str | None) -> dict:
    fails = [f for f in findings if f["result"] == "fail"]

    def rank(f):
        return PRIORITY.index(f["code"]) if f["code"] in PRIORITY else len(PRIORITY)

    rejects = sorted([f for f in fails if f["outcome"] == "reject"], key=rank)
    internal = sorted([f for f in fails if f["outcome"] == "pending_internal"], key=rank)
    vendor = sorted([f for f in fails if f["outcome"] == "pending_vendor"], key=rank)
    signals = [f for f in findings if f["result"] == "warn"]
    if rejects:
        status, lane, head = "rejected", "reject", rejects[0]
    elif internal:
        status, lane, head = "pending", "internal", internal[0]
    elif vendor:
        status, lane, head = "pending", "vendor", None  # chosen below, once follow-on findings are set aside
    else:
        status, lane, head = "approved", None, None
    # One mistake, one question: a wrong PAN also breaks "GSTIN contains the PAN" and "PAN in the business's name".
    # Those follow-on findings stay in the evidence, but the vendor is only asked the root question.
    roots = {f["code"] for f in vendor} | {f["id"] for f in vendor}
    hidden = set().union(*(FOLLOW_ON.get(c, set()) for c in roots))
    shown = [f for f in vendor if f["code"] not in hidden and f["id"] not in hidden] or vendor
    if lane == "vendor":
        head = shown[0]
    asks, seen = [], set()
    for f in shown:
        items = f.get("asks") or ([{"ask": f["ask"], "doc": f.get("doc")}] if f["ask"] else [])
        for it in items:
            if it["ask"] not in seen:
                seen.add(it["ask"])
                asks.append({"check": f["id"], "code": f["code"], "ask": it["ask"], "doc": it.get("doc")})
    terms = policy["msme_payment_terms_days"] if msme_type in MSME_45_DAY else STANDARD_PAYMENT_DAYS
    return {
        "status": status, "lane": lane,
        "primary_reason": head["code"] if head else "all_checks_pass",
        "headline": head["detail"] if head else "Every check passed",
        "reasons": [{"code": f["code"], "detail": f["detail"], "outcome": f["outcome"], "check": f["id"]}
                    for f in rejects + internal + shown + [f for f in vendor if f not in shown]],
        "vendor_asks": asks if status == "pending" and lane == "vendor" else [],
        "owner": (head or {}).get("owner") or ("Compliance" if status == "rejected" else None),
        "owner_question": (head or {}).get("question"),
        "needs_second_person": status == "rejected",
        "reviewer_signals": [f["detail"] for f in signals],
        "msme_type": msme_type,
        "payment_terms_days": terms if status == "approved" else None,
        "counts": {k: sum(1 for f in findings if f["result"] == k) for k in ("pass", "fail", "warn", "skip", "info")},
        "reused": sum(1 for f in findings if f.get("reused")),
        "checks": len(findings),
    }


def run(sub: dict, base: Path, policy: dict, emit: Callable[[str, dict], None], delay: float = 0.0,
        prior: dict | None = None) -> dict:
    ctx = Ctx(sub=sub, base=Path(base), policy=policy, emit=emit, delay=delay, prior=prior)
    fns = {1: stage_completeness, 2: stage_documents, 3: stage_read, 4: stage_ids, 5: stage_registries,
           6: stage_bank, 7: stage_vendor_master}
    for n, name, blurb in STAGES[:7]:
        emit("stage", {"n": n, "name": name, "state": "running"})
        try:
            fns[n](ctx)
        except registry.RegistryUnavailable as e:
            # a check that couldn't run is never a pass: the case waits for a person, and can simply be run again
            _record(ctx, _finding(f"sys.{e.registry}.{n}", n, f"{registry.LABELS[e.registry][0].upper()}{registry.LABELS[e.registry][1:]} answered",
                                  "fail", outcome="pending_internal", code="registry_unavailable",
                                  detail=f"{e}. The rest of this stage's checks could not run, so the case can't be approved yet.",
                                  owner="Operations",
                                  question=f"The {registry.LABELS[e.registry]} didn't answer during this run. Run the case again once it's back."),
                    deps=["always"])
        stage_f = [f for f in ctx.findings if f["stage"] == n]
        fails = [f for f in stage_f if f["result"] == "fail"]
        state = "fail" if any(f["outcome"] == "reject" for f in fails) else ("warn" if fails or any(f["result"] == "warn" for f in stage_f) else "pass")
        emit("stage", {"n": n, "name": name, "state": state})
    emit("stage", {"n": 8, "name": "Decide", "state": "running"})
    if delay:
        time.sleep(delay)
    msme = next((f for f in ctx.findings if f["id"] == "reg.msme" and f["result"] == "pass"), None)
    msme_type = msme["evidence"][0]["value"] if msme else None
    decision = decide(ctx.findings, policy, msme_type)
    emit("stage", {"n": 8, "name": "Decide", "state": {"approved": "pass", "pending": "warn", "rejected": "fail"}[decision["status"]]})
    reads = {k: {kk: vv for kk, vv in r.items() if kk != "text"} for k, r in ctx.reads.items()}
    return {"findings": ctx.findings, "decision": decision, "reads": reads}


def changed_inputs(old: dict, new: dict, old_base: Path, new_base: Path) -> set[str]:
    """Which inputs differ between two versions of a submission, in the dep vocabulary used above."""
    changed: set[str] = set()

    def flat(d, prefix=""):
        out = {}
        for k, val in (d or {}).items():
            key = f"{prefix}.{k}" if prefix else k
            if isinstance(val, dict):
                out.update(flat(val, key))
            else:
                out[key] = val
        return out

    fo = flat({k: old.get(k) for k in ("vendor", "bank", "contact", "declarations")})
    fn = flat({k: new.get(k) for k in ("vendor", "bank", "contact", "declarations")})
    for k in set(fo) | set(fn):
        if fo.get(k) != fn.get(k):
            changed.add("form")
            parts = k.split(".")
            for i in range(1, len(parts) + 1):
                changed.add("form:" + ".".join(parts[:i]))

    def shas(sub, base):
        out = {}
        for d in sub.get("documents", []):
            p = (Path(base) / d["file"]).resolve()
            out[d["type"]] = hashlib.sha256(p.read_bytes()).hexdigest() if p.exists() else None
        return out

    so, sn = shas(old, old_base), shas(new, new_base)
    if set(so) != set(sn):
        changed.add("docs")
    for t in set(so) | set(sn):
        if so.get(t) != sn.get(t):
            changed.add(f"doc:{t}")
    return changed
