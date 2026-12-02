"""Repository hygiene and cross-stack contracts: things no single module's tests would notice.

- The frontend and backend agree: every API path the UI calls exists, every reason code has a label,
  every document type has a name, every field the fix page edits is one the backend accepts.
- The OCR cache the fast test run uses still agrees with the current parsing code.
- No secrets are committed, and banned names never appear (checked by hash, so this file doesn't name them).
- The README's numbers match the data.
"""
import hashlib
import json
import re
import subprocess

import pytest
from fastapi.routing import APIRoute

from app import docreader, ids, pipeline, service
from app.config import OCR_CACHE, REPO_DIR
from app.main import app
from support import FIRST, INDEX, ROUTINE, csv_rows

WEB = REPO_DIR / "web" / "src"


def _ts_record_keys(path, name):
    src = (WEB / path).read_text()
    body = re.search(rf"export const {name}[^=]*=\s*{{(.*?)\n}}", src, re.S).group(1)
    return set(re.findall(r"^\s*([a-z_]+):", body, re.M))


def test_every_reason_code_has_a_label_in_the_ui():
    labels = _ts_record_keys("labels.ts", "REASONS")
    assert set(pipeline.PRIORITY) | {"all_checks_pass"} <= labels, set(pipeline.PRIORITY) - labels


def test_document_names_agree_between_ui_and_backend():
    assert _ts_record_keys("labels.ts", "DOCS") == set(docreader.DOC_LABELS)


def test_fix_page_only_edits_fields_the_backend_accepts():
    src = (WEB / "pages/FixPage.tsx").read_text()
    body = re.search(r"const FIELD_ASKS[^=]*=\s*{(.*?)\n}", src, re.S).group(1)
    pairs = re.findall(r"([a-z_]+): { field: '([a-z_.]+)'", body)
    assert pairs
    for code, field in pairs:
        assert code in pipeline.PRIORITY, code
        assert field in service.EDITABLE_FIELDS, field


def test_every_api_call_in_the_ui_has_a_route():
    routes = [(r.path, m) for r in app.routes if isinstance(r, APIRoute) for m in r.methods]
    patterns = [(re.compile("^" + re.sub(r"{[^}]+}", "[^/]+", p) + "$"), m) for p, m in routes]
    src = "\n".join(p.read_text() for p in WEB.rglob("*.ts*"))
    calls = set(re.findall(r"[`'](/api/[^`'?]*)", src))
    assert len(calls) >= 12
    for call in calls:
        path = re.sub(r"\$\{[^}]+\}", "x", call)
        assert any(rx.match(path) for rx, _ in patterns), f"UI calls {call}, which the API does not serve"


def test_ocr_cache_agrees_with_the_current_parsers():
    """The fast test run reuses cached OCR. If the classifier or extractor changed since a file was read,
    the cache would hide it; this re-derives the type and fields from each cached text."""
    if not OCR_CACHE.exists():
        pytest.skip("cold run: no cache in use")
    cache = json.loads(OCR_CACHE.read_text())
    assert cache
    for key, r in cache.items():
        assert docreader.classify(r["text"]) == r["type"], key
        fresh = docreader.extract(r["type"], r["text"])
        for k, val in fresh.items():
            if val and k in docreader.ID_FIELDS and not ids.well_formed(k, val):
                continue  # a malformed first-pass read may have been replaced by the second pass's well-formed one
            assert val is None or r["fields"].get(k) == val, (key, k, val, r["fields"].get(k))
        assert r["readable"] == (r["sharpness"] >= docreader.SHARPNESS_MIN and r["type"] is not None)


def _repo_text_files():
    out = subprocess.run(["git", "ls-files", "-co", "--exclude-standard"], cwd=REPO_DIR, capture_output=True, text=True)
    if out.returncode:
        pytest.skip("not a git checkout")
    for rel in out.stdout.splitlines():
        p = REPO_DIR / rel
        if p.suffix.lower() in {".png", ".jpg", ".jpeg", ".pdf", ".mp4", ".ico", ".woff2", ".woff", ".db"} or not p.is_file():
            continue
        try:
            yield rel, p.read_text(encoding="utf-8")
        except UnicodeDecodeError:
            continue


# sha256 of each banned word, lower-cased: the names of unrelated earlier work must never appear in this project
BANNED = {"a280be23352c6994ef2746965cb1cd502d3e76a26558589c6c22052790f51ce0",
          "8703423b6f4bd3c497a41a95b4d74feb198bb730f4201be53ab010605af15393"}


def test_banned_names_appear_nowhere():
    hits = []
    for rel, text in _repo_text_files():
        for w in set(re.findall(r"[a-z]+", text.lower())):
            if hashlib.sha256(w.encode()).hexdigest() in BANNED:
                hits.append(rel)
    assert not hits, f"banned name found in {sorted(set(hits))}"


SECRET = re.compile(r"sk-ant-[A-Za-z0-9_\-]{20,}|AKIA[0-9A-Z]{16}|-----BEGIN [A-Z ]*PRIVATE KEY-----|ghp_[A-Za-z0-9]{30,}")


def test_no_secrets_in_the_repository():
    hits = [rel for rel, text in _repo_text_files() if SECRET.search(text)]
    assert not hits, hits


def test_state_and_builds_are_not_committed():
    ignore = (REPO_DIR / ".gitignore").read_text()
    for entry in ("backend/state/", "backend/.venv/", "web/node_modules/", ".env"):
        assert entry in ignore, entry


def test_readme_numbers_match_the_data():
    readme = (REPO_DIR / "README.md").read_text()
    assert f"all {len(INDEX)} against the answer key" in readme
    assert f"{len(ROUTINE)} routine clean submissions" in readme
    assert f"vendor master of {len(csv_rows('company/vendor_master.csv'))} rows" in readme
    assert len(FIRST) == 62


def test_video_assets_the_landing_page_needs_exist():
    src = (WEB / "landing/OverviewVideo.tsx").read_text()
    for asset in re.findall(r"'(/media/[^']+)'", src):
        assert (REPO_DIR / "web/public" / asset.lstrip("/")).is_file(), asset


def test_docker_image_ships_what_the_app_reads():
    df = (REPO_DIR / "Dockerfile").read_text()
    for needed in ("COPY backend/app", "COPY data", "tesseract-ocr", "VETTED_DATA_DIR", "npm run build",
                   "python -m app.prewarm", "VETTED_OCR_SEED"):
        assert needed in df, needed
    # the build also computes the Accuracy page's evaluation, next to the OCR seed that startup reads it from
    import inspect
    from app import evaluation, prewarm
    assert "evaluation._save(r)" in inspect.getsource(prewarm.main)
    assert 'OCR_SEED.parent / "evaluation.json"' in inspect.getsource(evaluation.startup)


def test_readme_reuse_example_is_true():
    """The README quotes how many checks V07 v2 reuses; recompute it."""
    import json as _json
    from app import registry
    from app.config import DATA_DIR
    b1 = DATA_DIR / "submissions/V07"
    b2 = b1 / "resubmission"
    s1, s2 = (_json.loads((b / "submission.json").read_text()) for b in (b1, b2))
    r1 = pipeline.run(s1, b1, registry.policy(), lambda *a: None)
    prior = {"findings": {f["id"]: f for f in r1["findings"]}, "changed": pipeline.changed_inputs(s1, s2, b1, b2), "reads": r1["reads"]}
    d = pipeline.run(s2, b2, registry.policy(), lambda *a: None, prior=prior)["decision"]
    assert d["status"] == "approved"
    assert f"V07 v2 reuses {d['reused']} of {d['checks']} checks" in (REPO_DIR / "README.md").read_text()


def test_a_fresh_deploy_starts_from_the_ocr_read_at_build_time(tmp_path):
    """With no OCR cache in its state, startup copies the results the image computed at build time.
    startup() calls seed_ocr_cache(OCR_SEED, OCR_CACHE) first."""
    from app import main
    seed, cache = tmp_path / "seed.json", tmp_path / "state" / "ocr_cache.json"
    cache.parent.mkdir()
    seed.write_text('{"abc": {"type": "pan_card"}}')
    main.seed_ocr_cache(seed, cache)
    assert cache.read_text() == seed.read_text()
    cache.write_text("{}")
    main.seed_ocr_cache(seed, cache)
    assert cache.read_text() == "{}", "an existing cache is never overwritten"
    import inspect
    assert "seed_ocr_cache(OCR_SEED, OCR_CACHE)" in inspect.getsource(main.startup)
