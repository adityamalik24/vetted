"""Business-name comparison used for bank holder names and registry names."""
import re
from rapidfuzz import fuzz
from rapidfuzz.distance import Levenshtein


def normalise(name: str, ignore_words: list[str]) -> str:
    s = (name or "").lower()
    s = s.replace("&", " and ")
    s = re.sub(r"[^a-z0-9/ ]", " ", s)
    words = [w for w in s.split() if w not in ignore_words]
    s = " ".join(words)
    return re.sub(r"\s+", " ", s.replace("/", " ")).strip()


def compare(a: str, b: str, rules: dict) -> dict:
    """Return {match, similarity, edits, how}. `a` may be a bank's truncated version of `b`."""
    ignore = [w.lower() for w in rules.get("ignore_words", [])]
    na, nb = normalise(a, ignore), normalise(b, ignore)
    if not na or not nb:
        return {"match": False, "similarity": 0, "edits": None, "how": "empty"}
    sim = round(fuzz.ratio(na, nb))
    edits = Levenshtein.distance(na, nb)
    if na == nb:
        return {"match": True, "similarity": 100, "edits": 0, "how": "same after removing suffixes"}
    if sim >= rules.get("min_similarity", 92) and edits <= rules.get("max_edits", 2):
        return {"match": True, "similarity": sim, "edits": edits, "how": "minor spelling difference"}
    if rules.get("bank_names_may_be_truncated") and len(na) >= 12:
        # a bank cut-off often lands inside a suffix word ("...PRIVATE LIMI"): drop that trailing fragment
        head, _, last = na.rpartition(" ")
        if head and any(w.startswith(last) for w in ignore):
            na = head
        if nb.startswith(na) and len(na) >= 0.75 * len(nb):
            return {"match": True, "similarity": sim, "edits": edits, "how": "bank truncated the name"}
    return {"match": False, "similarity": sim, "edits": edits, "how": "different name"}


def proprietor_and_trade(legal_name: str) -> tuple[str, str | None]:
    """'Anand Raghavan (Prop. Lakshmi Electricals)' -> ('Anand Raghavan', 'Lakshmi Electricals')."""
    m = re.match(r"^\s*(.+?)\s*\(\s*prop\.?\s*(.+?)\s*\)\s*$", legal_name or "", re.I)
    if m:
        return m.group(1), m.group(2)
    return legal_name, None
