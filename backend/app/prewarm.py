"""Read every document in the dataset once and save the OCR results, so a fresh deploy starts with them.

The Docker build runs this (python -m app.prewarm) into an image folder; on first start the API copies that
file into its state folder when it has no OCR cache yet. Reading ~200 documents from scratch takes over a minute.
It also saves the accuracy evaluation next to it, so the accuracy page has its numbers on first start."""
from pathlib import Path

from . import docreader, evaluation
from .config import DATA_DIR, OCR_CACHE

DOC_TYPES = {".png", ".jpg", ".jpeg", ".pdf"}


def main() -> None:
    files = sorted(p for d in ("submissions", "test_companies") for p in (DATA_DIR / d).rglob("*") if p.suffix.lower() in DOC_TYPES)
    for p in files:
        docreader.read(p)
    print(f"read {len(files)} documents into {OCR_CACHE}")
    # the accuracy page's numbers, computed for exactly this data and code (see evaluation.startup)
    r = evaluation.evaluate()
    evaluation._save(r)
    print(f"evaluation: {r['matched']}/{r['total']} match the answer key -> {evaluation.RESULT}")


if __name__ == "__main__":
    main()
