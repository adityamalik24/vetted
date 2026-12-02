"""Reads one uploaded document: sharpness, OCR text, document type, key fields, edit signals.

We never trust a PDF's hidden text layer: every page is rendered to pixels and read with OCR,
which is what a person would see."""
import hashlib
import json
import logging
import re
import threading
from pathlib import Path

import cv2
import numpy as np
import pymupdf
import pytesseract
from PIL import Image, ImageOps

from .config import OCR_CACHE

log = logging.getLogger("vetted.docreader")

OCR_TIMEOUT = 30  # seconds per Tesseract pass; a pathological image must never hold a worker for minutes
SHARPNESS_MIN = 150  # Laplacian variance; below this a page is too blurred to rely on
EDIT_TOOLS = re.compile(r"photoshop|gimp|canva|illustrator|pixelmator|affinity|paint\.net|picsart|snapseed", re.I)

DOC_LABELS = {
    "gst_certificate": "GST registration certificate",
    "pan_card": "PAN card",
    "incorporation_certificate": "Certificate of incorporation",
    "msme_certificate": "MSME registration certificate",
    "cancelled_cheque": "Cancelled cheque",
}

_lock = threading.Lock()


def _cache() -> dict:
    if OCR_CACHE.exists():
        try:
            return json.loads(OCR_CACHE.read_text())
        except json.JSONDecodeError:
            return {}
    return {}


def _save_cache(key: str, value: dict) -> None:
    with _lock:
        c = _cache()
        c[key] = value
        OCR_CACHE.write_text(json.dumps(c))


def _load_image(path: Path) -> Image.Image:
    if path.suffix.lower() == ".pdf":
        page = pymupdf.open(path)[0]
        pix = page.get_pixmap(dpi=200)
        return Image.frombytes("RGB", (pix.width, pix.height), pix.samples)
    return Image.open(path).convert("RGB")


def _edit_signal(path: Path) -> str | None:
    try:
        if path.suffix.lower() == ".pdf":
            meta = pymupdf.open(path).metadata or {}
            text = " ".join(str(meta.get(k) or "") for k in ("producer", "creator"))
        else:
            im = Image.open(path)
            text = str(im.info.get("Software", ""))
            try:
                text += " " + str(im.getexif().get(305, ""))
            except Exception:
                pass
        m = EDIT_TOOLS.search(text)
        return text.strip() if m else None
    except Exception:
        return None


def classify(text: str) -> str | None:
    t = text.upper()
    if "PERMANENT ACCOUNT NUMBER" in t:
        return "pan_card"
    if "CERTIFICATE OF INCORPORATION" in t or "CORPORATE IDENTITY NUMBER" in t:
        return "incorporation_certificate"
    if "MSME REGISTRATION" in t:
        return "msme_certificate"
    if "GST REG" in t or ("REGISTRATION CERTIFICATE" in t and "GST" in t):
        return "gst_certificate"
    if "IFSC" in t and re.search(r"PAY|BEARER|A/?C|RUPEES", t):
        return "cancelled_cheque"
    return None


def _after(label: str, text: str, pattern: str) -> str | None:
    """First value matching `pattern` after `label`; OCR sometimes splits an ID with a space."""
    m = re.search(label + r"[^A-Z0-9]{0,40}([A-Z0-9][A-Z0-9 \-]{0,30})", text)
    if not m:
        return None
    window = re.sub(r"(?<=[A-Z0-9]) (?=[A-Z0-9-])|(?<=-) ", "", m.group(1))
    v = re.match(pattern, window)
    return v.group(0) if v else None


def extract(doc_type: str | None, text: str) -> dict:
    t = text.upper()
    f: dict = {}
    if doc_type == "gst_certificate":
        f["gstin"] = _after(r"REGISTRATION NUMBER", t, r"[A-Z0-9]{13,17}")
        m = re.search(r"LEGAL NAME\s+(.+)", t)
        f["legal_name"] = m.group(1).strip() if m else None
    elif doc_type == "pan_card":
        cands = re.findall(r"\b[A-Z0-9]{10}\b", t)
        cands = [c for c in cands if sum(ch.isdigit() for ch in c) >= 3 and sum(ch.isalpha() for ch in c) >= 5]
        f["pan"] = cands[0] if cands else None
    elif doc_type == "incorporation_certificate":
        f["cin"] = _after(r"CIN\)?:?", t, r"[A-Z0-9]{19,23}") or _after(r"LLPIN\)?:?", t, r"[A-Z0-9]{3}-[0-9]{4}")
    elif doc_type == "msme_certificate":
        m = re.search(r"MSME-[A-Z0-9]{2}-[A-Z0-9]{2}-[0-9]{6,8}", t)
        f["msme_number"] = m.group(0) if m else None
        m = re.search(r"TYPE OF ENTERPRISE\s+(MICRO|SMALL|MEDIUM)", t)
        f["enterprise_type"] = m.group(1).title() if m else None
        # the financial year the classification is for, e.g. "Small (2025-26)"; it is renewed every year
        m = re.search(r"TYPE OF ENTERPRISE\s+(?:MICRO|SMALL|MEDIUM)\s*\(\s*(20\d{2})\s*[-\u2013]\s*(\d{2})\s*\)", t)
        f["classification_year"] = f"{m.group(1)}-{m.group(2)}" if m else None
    elif doc_type == "cancelled_cheque":
        f["ifsc"] = _after(r"IFSC", t, r"[A-Z0-9]{11}")
        runs = re.findall(r"\b[0-9]{9,18}\b", t)
        f["account_number"] = max(runs, key=len) if runs else None
    return f


def _clean_reads(fields: dict) -> bool:
    from .ids import well_formed
    return all(well_formed(k, v) for k, v in fields.items() if v and k != "legal_name" and k in ID_FIELDS)


ID_FIELDS = {"gstin", "pan", "cin", "msme_number", "ifsc", "account_number"}


def merge_reads(first: dict, second: dict) -> dict:
    """Two OCR passes over one document: per field, the read that is a well-formed ID wins, then any read at all."""
    from .ids import well_formed
    out = {}
    for k in set(first) | set(second):
        a, b = first.get(k), second.get(k)
        if k in ID_FIELDS and not well_formed(k, a) and well_formed(k, b):
            out[k] = b
        else:
            out[k] = a or b
    return out


def read(path: Path) -> dict:
    """Returns {sha, sharpness, readable, text, type, fields, edit_signal, cached}."""
    path = Path(path)
    data = path.read_bytes()
    key = hashlib.sha256(data).hexdigest()
    cached = _cache().get(key)
    if cached:
        return {**cached, "cached": True}
    try:
        return _read_fresh(path, key)
    except Exception as e:  # a file that won't decode, or OCR that ran out of time: ask for a clearer copy, never crash
        timed_out = "timeout" in str(e).lower()
        log.warning("could not read %s: %s", path.name, e)
        return {"sha": key, "sharpness": 0, "readable": False, "text": "", "type": None, "fields": {}, "edit_signal": None,
                "size": [0, 0], "cached": False, "failed": "timeout" if timed_out else "unreadable"}


def _read_fresh(path: Path, key: str) -> dict:
    im = _load_image(path)
    gray = cv2.cvtColor(np.array(im), cv2.COLOR_RGB2GRAY)
    sharp = float(cv2.Laplacian(gray, cv2.CV_64F).var())
    text = pytesseract.image_to_string(im, timeout=OCR_TIMEOUT)
    doc_type = classify(text)
    fields = extract(doc_type, text)
    if sharp >= SHARPNESS_MIN and (doc_type is None or not all(fields.values()) or not _clean_reads(fields)):
        # Second pass (greyscale, stretched contrast): for phone photos, and for an ID that came out malformed
        text2 = pytesseract.image_to_string(ImageOps.autocontrast(im.convert("L")), timeout=OCR_TIMEOUT)
        type2 = classify(text2)
        if doc_type is None and type2:
            doc_type, text, fields = type2, text2, extract(type2, text2)
        elif type2 == doc_type:
            fields = merge_reads(fields, extract(type2, text2))
    out = {
        "sha": key,
        "sharpness": round(sharp),
        "readable": sharp >= SHARPNESS_MIN and doc_type is not None,
        "text": text,
        "type": doc_type,
        "fields": fields,
        "edit_signal": _edit_signal(path),
        "size": list(im.size),
    }
    _save_cache(key, out)
    return {**out, "cached": False}
