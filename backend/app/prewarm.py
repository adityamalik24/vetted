"""Read every document in the dataset once and save the OCR results, so a fresh deploy starts with them.

The Docker build runs this (python -m app.prewarm) into an image folder; on first start the API copies that
file into its state folder when it has no OCR cache yet. Reading ~200 documents from scratch takes over a minute."""
from pathlib import Path

from . import docreader
from .config import DATA_DIR, OCR_CACHE

DOC_TYPES = {".png", ".jpg", ".jpeg", ".pdf"}


def main() -> None:
    files = sorted(p for p in (DATA_DIR / "submissions").rglob("*") if p.suffix.lower() in DOC_TYPES)
    for p in files:
        docreader.read(p)
    print(f"read {len(files)} documents into {OCR_CACHE}")


if __name__ == "__main__":
    main()
