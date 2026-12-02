"""Format rules for Indian business identifiers, plus helpers to compare OCR reads safely."""
import re

B36 = "0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZ"

GST_STATE_CODES = {
    "01": "Jammu and Kashmir", "02": "Himachal Pradesh", "03": "Punjab", "04": "Chandigarh",
    "05": "Uttarakhand", "06": "Haryana", "07": "Delhi", "08": "Rajasthan", "09": "Uttar Pradesh",
    "10": "Bihar", "11": "Sikkim", "12": "Arunachal Pradesh", "13": "Nagaland", "14": "Manipur",
    "15": "Mizoram", "16": "Tripura", "17": "Meghalaya", "18": "Assam", "19": "West Bengal",
    "20": "Jharkhand", "21": "Odisha", "22": "Chhattisgarh", "23": "Madhya Pradesh", "24": "Gujarat",
    "26": "Dadra and Nagar Haveli and Daman and Diu", "27": "Maharashtra", "29": "Karnataka", "30": "Goa",
    "31": "Lakshadweep", "32": "Kerala", "33": "Tamil Nadu", "34": "Puducherry",
    "35": "Andaman and Nicobar Islands", "36": "Telangana", "37": "Andhra Pradesh", "38": "Ladakh",
}

PAN_RE = re.compile(r"^[A-Z]{5}[0-9]{4}[A-Z]$")
GSTIN_RE = re.compile(r"^[0-9]{2}[A-Z]{5}[0-9]{4}[A-Z][1-9A-Z]Z[0-9A-Z]$")
CIN_RE = re.compile(r"^[LU][0-9]{5}[A-Z]{2}[0-9]{4}[A-Z]{3}[0-9]{6}$")
LLPIN_RE = re.compile(r"^[A-Z]{3}-[0-9]{4}$")
IFSC_RE = re.compile(r"^[A-Z]{4}0[A-Z0-9]{6}$")
MSME_RE = re.compile(r"^MSME-[A-Z]{2}-00-[0-9]{7}$")

PAN_HOLDER = {"C": "company", "F": "firm or LLP", "P": "individual", "H": "HUF", "A": "association",
              "T": "trust", "B": "body of individuals", "L": "local authority", "J": "artificial juridical person",
              "G": "government"}


def gstin_checksum(first14: str) -> str:
    total = 0
    for i, ch in enumerate(first14):
        v = B36.index(ch) * (2 if i % 2 else 1)
        total += v // 36 + v % 36
    return B36[(36 - total % 36) % 36]


def gstin_problems(g: str) -> list[str]:
    """Empty list = a well-formed GSTIN."""
    if not g:
        return ["missing"]
    g = g.strip().upper()
    if len(g) != 15:
        return [f"has {len(g)} characters, needs 15"]
    out = []
    if not GSTIN_RE.match(g):
        out.append("pattern is wrong")
    if g[:2] not in GST_STATE_CODES:
        out.append(f"state code {g[:2]} does not exist")
    if all(c in B36 for c in g[:14]) and gstin_checksum(g[:14]) != g[14]:
        out.append("check digit is wrong (likely a typo)")
    return out


# OCR confuses these. We fold them ONLY to decide whether a read and a typed value are the same;
# we never "correct" a value with them.
_FOLD = str.maketrans({"O": "0", "Q": "0", "D": "0", "I": "1", "L": "1", "S": "5", "B": "8", "Z": "2", "G": "6"})


def fold(s: str) -> str:
    return re.sub(r"[^A-Z0-9]", "", (s or "").upper()).translate(_FOLD)


def same_id(read: str, typed: str) -> bool:
    return bool(read) and bool(typed) and fold(read) == fold(typed)


def mask(value: str, keep: int = 4) -> str:
    if not value:
        return ""
    v = str(value)
    shown = v[-keep:] if keep > 0 else ""  # v[-0:] would be the whole value: keep=0 must hide everything
    return "•" * (len(v) - len(shown)) + shown


ACCOUNT_RE = re.compile(r"^[0-9]{9,18}$")


def well_formed(kind: str, value: str | None) -> bool:
    """Whether an OCR read is even a possible value of its kind (a GSTIN with a valid check digit, a PAN of the right
    shape...). A read that isn't is OCR noise, not evidence that the document says something else."""
    if not value:
        return False
    v = value.strip().upper()
    if kind == "gstin":
        return not gstin_problems(v)
    pattern = {"pan": PAN_RE, "ifsc": IFSC_RE, "msme_number": MSME_RE, "account_number": ACCOUNT_RE}.get(kind)
    if kind == "cin":
        return bool(CIN_RE.match(v) or LLPIN_RE.match(v))
    return bool(pattern.match(v)) if pattern else True


def compare_read(read: str | None, typed: str | None) -> str:
    """How an OCR read of an ID relates to what the vendor typed.
    match: identical once look-alike characters are folded
    close: 1-2 character differences, typical OCR noise; treated as the same, noted for the reviewer
    mismatch: clearly a different value
    unread: OCR could not find the value"""
    from rapidfuzz.distance import Levenshtein
    if not read:
        return "unread"
    if not typed:
        return "mismatch"
    a, b = fold(read), fold(typed)
    if a == b:
        return "match"
    return "close" if Levenshtein.distance(a, b) <= 2 else "mismatch"
