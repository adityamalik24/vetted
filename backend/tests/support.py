"""Shared helpers for the test modules: the dataset tables and a memoised pipeline runner."""
import copy
import csv
import json
from functools import lru_cache
from pathlib import Path

from app import pipeline, registry
from app.config import DATA_DIR

KEY = {r["submission_id"]: r for r in csv.DictReader(open(DATA_DIR / "answer_key.csv", newline=""))}
INDEX = list(csv.DictReader(open(DATA_DIR / "submissions/index.csv", newline="")))
FIRST = [r for r in INDEX if "resubmission" not in r["folder"]]
DESIGNED = [r for r in FIRST if int(r["submission_id"].split("V")[1]) <= 12]
ROUTINE = [r for r in FIRST if int(r["submission_id"].split("V")[1]) > 12]


def load(folder: str) -> dict:
    return json.loads((DATA_DIR / folder / "submission.json").read_text())


def run_sub(sub: dict, folder: str, prior=None) -> dict:
    events = []
    res = pipeline.run(sub, DATA_DIR / folder, registry.policy(), lambda t, p: events.append((t, p)), prior=prior)
    res["events"] = events
    return res


@lru_cache(maxsize=None)
def _cached(folder: str) -> str:
    return json.dumps(run_sub(load(folder), folder))


def run(folder: str) -> tuple[dict, dict]:
    """(submission, result) for a dataset folder. Memoised: each folder goes through the pipeline once per session."""
    return load(folder), json.loads(_cached(folder))


def mutate(folder: str, fn) -> tuple[dict, dict]:
    """Run a deliberately altered copy of a submission (documents unchanged unless `fn` changes them)."""
    sub = copy.deepcopy(load(folder))
    fn(sub)
    return sub, run_sub(sub, folder)


def csv_rows(rel: str) -> list[dict]:
    return list(csv.DictReader(open(DATA_DIR / rel, newline="", encoding="utf-8")))


def folder_of(key: str) -> str:
    return f"submissions/{key}"


def repo_root() -> Path:
    return Path(__file__).resolve().parents[2]
