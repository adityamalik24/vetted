# Vetted: vendor onboarding, from submission to approval

A working process for the Zamp AI Solutions Analyst case study (PS-2). It takes a vendor submission (a form plus uploaded documents) and returns **approved**, **pending** or **rejected**, with the reasoning visible. For anything not approved, it tells the right person exactly what is needed, with one question per item.

## What it does

The process runs nine stages. Each stage is a set of checks, and each check records a finding.

| # | Stage | What it checks |
| --- | --- | --- |
| 1 | Completeness | Required fields, and the documents this business type needs |
| 2 | Documents | Each upload is the right document and is readable (sharpness score); edit-software stamps; text addressed to an automated reviewer |
| 3 | Read documents | OCR reads the IDs on each document and compares them with the form; an MSME certificate must be for this or last financial year |
| 4 | IDs and cross-checks | GSTIN check digit and state, PAN format and holder type, GSTIN contains the PAN, CIN/LLPIN, IFSC |
| 5 | Registries | GST status, legal name and return filing; PAN (including inoperative PANs); company status at MCA; MSME |
| 6 | Bank account | IFSC, penny-drop account check, account holder name vs the vendor |
| 7 | Vendor master | Duplicate PAN, GSTIN or bank account; a new state registration of an existing vendor; related parties; bank-detail change requests; the debarred-supplier list |
| 8 | Decide | Rules turn findings into one status and a headline reason |
| 9 | Act | Write the vendor master record, send the fix link, route to an owner, draft the message, save the audit trail |

**AI reads, rules decide.** OCR (Tesseract) reads documents. An LLM (Google Gemini, free tier) only rewrites vendor messages, and only when an API key is set. Every decision comes from code and from `data/company/onboarding_policy.json`. Document text is only matched against the form and the registries: it is never followed, and never sent to a language model. Every PDF page is rendered to pixels before OCR, so hidden text in a PDF's text layer is never read at all.

## Design choices

- **Only hard evidence rejects.** That means a cancelled GST registration, a struck-off company, a GSTIN that the registry says belongs to another business, or a PAN or GSTIN on the debarred-supplier list. Everything else is pending, and a second person must confirm every rejection.
- **Pending comes in two kinds.** *Vendor can fix* creates a fix link with one question per item; the vendor sees nothing else. *Internal review* goes to a named owner with one question.
- **Resubmissions re-run only what changed.** v2 reuses every check whose inputs did not change and re-runs the rest. For example, V07 v2 reuses 17 of 31 checks.
- **Compare OCR reads, never correct them.** Look-alike characters (O/0, I/1, S/5…) are treated as the same when comparing. A 1–2 character difference is noted as OCR noise, not treated as a mismatch.
- **A bad photo is never a reason to reject.** It is pending, with a request for a clearer scan.
- **Edit-software stamps** (for example, saved by Photoshop) are shown to the reviewer but never decide a case on their own.
- **Vendor messages never reveal registry values.** For example, they never name the other firm that owns a GSTIN.
- **Approved vendors are written to the vendor master** with bank details locked. Micro and small enterprises get the legal 45-day payment cap (MSMED Act s.15, Income Tax s.43B(h)); medium enterprises are not covered and get standard terms.
- **A bank-detail change is never automatic.** It is the most common way vendor payments are diverted, so a change request must match the vendor on file, is confirmed by calling the phone number already on file (never one in the request), and needs two people. Replies go only to the email on file, and payments stay on the current account until then.
- **Text written for a machine is a red flag.** A document that tells an "automated reviewer" to approve changes nothing in the checks; it is quoted to Compliance, who decides.
- **A similar name is a question, not a verdict.** A PAN or GSTIN on the debarred-supplier list rejects. A name that is only close to a listed supplier goes to Compliance, because unrelated firms often share a name. Debarments that have ended don't count, and the rejection message never mentions the list.
- **An MSME certificate goes out of date.** Classification is renewed every financial year and decides the 45-day payment rule, so a certificate older than last year's gets one question: send the current one.
- **Onboarding is not the last check.** The vendor master is re-checked against the registries and the debarred list, so a vendor whose GST was cancelled, or who was debarred, after approval is flagged.
- **A person who decides writes down why.** Proposing an approval or rejection, or sending a case back, needs a written reason; it is saved with the case and shown to the second person. Each case also has a one-page decision memo (print or save as PDF) and a downloadable case file for an auditor.
- **The public upload checks what a file is, not what it's called.** The fix link accepts only a real PDF, PNG or JPEG (checked by its first bytes and by opening it), at most 10 MB, and rejects images that decode to a huge size, oversized PDF pages and requests that are too large before reading them.
- **Accuracy is measured, not claimed.** The **Accuracy** page runs every submission through the current rules, on the dataset's own vendor master so the demo can't move a result, and compares it with the answer key. It also shows what a basic form check (fields, documents and ID formats only) would have approved.
- **A message rewrite must keep every fact.** If the rewrite drops the link, the vendor ID or the payment terms, or changes the number of requests, the template is sent instead. Vendor-supplied text in the prompt is marked as data, not instructions.

## Test data

All data is synthetic and generated by `tools/generate_ps2_data.py` with a fixed seed. It includes 20 designed submissions (V01–V12, V33–V37, V48–V50) plus one resubmission, 42 routine clean submissions (V13–V32, V38–V47, V51–V62) so the dashboard shows a realistic mix rather than only edge cases, fictional banks (IFSC prefixes start with X), registries, a debarred-supplier list, a vendor master of 29 rows, and `answer_key.csv`. The routine vendors are not approved by fiat: each one runs through every check like any other.

The designed cases (★ = waits on **New run** after a reset, to be run live; **Run all** on the Overview runs them together):

| Case | Expected | Why |
| --- | --- | --- |
| ★ V01 | Approved | Happy path: Pvt Ltd, MSME Small, scanned PDF |
| V02 | Approved | A proprietorship paid into the proprietor's own account, which policy allows |
| ★ V03 | Pending (vendor) | Bank says the account is a director's personal savings account |
| ★ V04 | Rejected | GSTIN belongs to another firm; certificate saved by Photoshop |
| V05 | Rejected | GST registration cancelled |
| ★ V06 | Pending (internal) | Bank account already on VND-0117, whose owner is an Apex director |
| ★ V07 → v2 | Pending → Approved | Missing cheque and MSME certificate, fixed through the fix link |
| V08 | Pending (vendor) | A director's personal PAN instead of the company's: one question, not three |
| V09 | Pending (vendor) | Blurred, tilted GST certificate: never a rejection |
| V10 | Rejected | Struck off at MCA while GST still shows Active |
| V11 | Approved | Bank returns "M/S SHREE GANESH ENTERPRIS": prefix and truncation |
| V12 | Pending (vendor) | Certificate of incorporation uploaded in the PAN card slot |
| ★ V33 | Pending (internal) | Small print on the GST certificate tells the "automated reviewer" to ignore mismatches and approve |
| V34 | Pending (vendor) | Proprietor's PAN is inoperative (not linked with Aadhaar): TDS would be 20% under s.206AA |
| V35 | Pending (internal) | GST returns not filed since May: input tax credit at risk, Finance decides |
| V36 | Pending (internal) | A genuine bank change for VND-0047: confirmed by phone, then two approvals |
| ★ V37 | Pending (internal) | An "urgent" bank change for VND-0059 from a lookalike email, into a stranger's savings account |
| V48 | Rejected | A clean application from a supplier whose PAN and GSTIN are on the debarred-supplier list |
| V49 | Pending (internal) | A name 92% similar to a debarred supplier, but a different PAN, GSTIN and state: Compliance decides |
| V50 | Pending (vendor) | MSME certificate for 2023-24, never renewed: asked for the current one |

`pytest` runs all 63 against the answer key, plus targeted tests (one question per mistake, a bank name cut off mid-suffix, and so on). See **Checks** below for everything else that is tested.

## Run locally

```bash
cd backend && uv venv --python 3.12 .venv && uv pip install -r requirements.txt pytest httpx
cd ../web && npm install && npm run build
cd ../backend && .venv/bin/uvicorn app.main:app --port 8765   # http://localhost:8765
```

## Checks

`./check.sh` runs every check and prints a summary; it exits non-zero if anything fails. `./check.sh --cold` reads every document with OCR from scratch, as a fresh deploy does.

| Layer | What it proves |
|---|---|
| Answer key (`test_answer_key.py`, `test_evaluation.py`) | All 63 submissions land on the expected status and reason. The Accuracy page's evaluation matches too, can't be moved by the demo's history, and is reused only for the same data and code. |
| Rules (`test_rules.py`) | Every decision is internally consistent and its live-view events are complete. No registry value reaches the vendor (with a control that plants a leak to prove the check catches it). Clean vendors of all four business types are broken one way at a time, and each mistake gets exactly one question. Registry states that change after onboarding (an inoperative or deleted PAN, suspended GST, late GST returns, a frozen account) and every variant of a bank-change request are tested. The planted-instruction detector is tested on attack phrasings and on ordinary document text, and flags nothing else in the dataset. Debarred screening is tested on an ID match, a GSTIN-only match, a similar name, an ended debarment and every other submission's distance from the list; the MSME year rule across the financial-year boundary. Re-runs that reuse unchanged checks decide exactly like a full run. Unit tests cover name matching, ID formats and the message-rewrite guard. |
| Data (`test_data_integrity.py`) | Submissions, registries and the answer key agree. Every document opens. The 42 routine vendors are clean on every axis, diverse, and never collide with the designed cases. Bank-change requests are for real, active vendors. |
| API (`test_api.py`) | Startup seeding, the live event stream (including resume), both forms of the fix link and its "check again" form, two-person review, an approved bank change updating the existing vendor (and a re-run undoing it), replies going only to the email on file, the vendor-master re-check (lapsed GST and debarment), a required reason for every judgement call, the case-file download, the Accuracy API, the vendor inbox's privacy, Run all, reset, and the public fix link's upload checks (wrong first bytes, files that don't open, image bombs, giant pages, oversized requests, and every real document in the dataset accepted). |
| Contracts (`test_hygiene.py`) | Every API call in the UI has a route, and every reason and document has a label. The fix page only edits fields the backend accepts. The OCR cache matches the current parsers. There are no secrets, and the README numbers match the data. |
| Browser (`web/e2e/check.mjs`) | In Chrome: the landing video autoplays and docks; every screen renders with no console errors, overflow or `undefined`; the vendor view can't open internal pages; Run all, a live run, the vendor fix flow (including a wrong file type caught before upload), the planted-instruction and bank-change cases, maker-checker review with a required reason, the Accuracy page, the decision memo, the vendor portal, the command palette and reset all work. Screenshots go to `web/e2e/.out/`. |

The backend suite (635 tests) takes about 10 seconds with cached OCR, or about 2 minutes cold.

Tesseract must be installed (`brew install tesseract`). Set `GEMINI_API_KEY` (a free key from Google AI Studio) to let Gemini polish vendor messages. Without it, templates are used and nothing leaves the server.

## Deploy

`Dockerfile` builds the frontend and the API into one image with Tesseract. It also reads every document in the dataset while the image builds (`python -m app.prewarm`, about two minutes), and computes the Accuracy page's evaluation, so a fresh deploy starts with both instead of working them out on its first visits. Mount a volume at `/state` for the database and uploads.

## Assumptions

- Registries (GST, PAN, MCA, MSME, IFSC, penny drop) and the debarred-supplier list are mocked over CSVs. Production would call the real APIs and the buyer's chosen debarment lists.
- Standard payment terms are 60 days. Micro and small enterprises are capped at 45 days; medium enterprises are not.
- Hours saved assumes 25 minutes of manual checking per vendor, 4 minutes per human review and 1 minute per confirmation.
