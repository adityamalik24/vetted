# Vetted: vendor onboarding, from submission to approval

A working process for the Zamp AI Solutions Analyst case study (PS-2). It takes a vendor submission (a form plus uploaded documents) and returns **approved**, **pending** or **rejected**, with the reasoning visible. For anything not approved, it tells the right person exactly what is needed, with one question per item.

**Live: https://vetted-production.up.railway.app**

## Try it in two minutes

1. **Overview** → **Run all**: the seven demo vendors run live, stage by stage. Open any case to see every check, the evidence and the decision.
2. **New run → Apply as a new vendor**: pick a **test company** (each is registered in a known situation: clean, GST cancelled, struck off, debarred…), change anything you like (the bank account, the PAN, a document), and submit. Every check, the registry ones included, runs on what you sent.
3. **Supplier portal** (switch **Viewing as → Vendor**): what a vendor sees, and the fix link that asks only for what's missing.
4. **Review queue** as the analyst, then as the **finance lead**: one person proposes with a written reason, a different person confirms.
5. **Accuracy**: every submission in the dataset against the answer key (63/63), and what a basic form check would have let through.
6. On any case, **Decision memo**: one page for an auditor, with the audit trail's hash chain verified.

**Reset demo** on the Overview puts everything back to the starting state.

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

**Storage.** PostgreSQL holds everything the app reads and writes: cases, versions, runs, the event log (audit trail), messages, reviews, fix links, the vendor master with every vendor approved here, approved bank changes, and the mock registries and debarred-supplier list. The dataset's CSV files are only the seed those reference tables are loaded from on first start (and reloaded from if the files change). With no `DATABASE_URL` the same schema runs on SQLite, which the Docker build uses and which keeps a quick local run dependency-free.

**AI reads, rules decide.** OCR (Tesseract) reads documents. An LLM (Google Gemini, free tier) only rewrites vendor messages, and only when an API key is set. Every decision comes from code and from `data/company/onboarding_policy.json`. Document text is only matched against the form and the registries: it is never followed, and never sent to a language model. Every PDF page is rendered to pixels before OCR, so hidden text in a PDF's text layer is never read at all.

## Architecture

| Layer | Technology |
|---|---|
| Frontend | React 19, TypeScript, Vite, Tailwind CSS, React Router |
| API | Python 3.12, FastAPI, Uvicorn; live run view over Server-Sent Events |
| Database | PostgreSQL (psycopg 3 with a connection pool); SQLite when no `DATABASE_URL` is set |
| Documents | Tesseract OCR, PyMuPDF (PDF pages rendered to pixels), OpenCV (blur score), Pillow |
| Matching | RapidFuzz (business names, bank names, debarred-list screening) |
| AI (optional) | Google Gemini, only to reword vendor emails behind a guard that keeps every fact |
| Deploy | One Docker image (frontend and API), on Railway with managed PostgreSQL |
| Tests | pytest (on SQLite and PostgreSQL), Hypothesis, Puppeteer in Chrome, a load-test script |

```
 Vendor side                                Internal side
 Supplier portal · Apply form · Fix link    Overview · Review queue · Vendor master · Insights · Accuracy · Memo
                │                                         │
                └────────────────────┬────────────────────┘
                                     ▼
            FastAPI ─ middleware: request ID, JSON log, rate limit, signed session → role → access rule
                │     /api/health · routes (public / internal read / internal write)
                ▼
       service layer: cases, versions, two-person review, fix links, applications, upload checks
                │  queues a run
                ▼
       worker pool ─ claims runs (FOR UPDATE SKIP LOCKED), heartbeats, recovers abandoned runs, retries
                │
                ▼
       9-stage pipeline (rules) ──► docreader: OCR + cache
                │                └► registry: GST · PAN · MCA · MSME · IFSC · bank · debarred (circuit breakers)
                ▼
       every finding is an event (hash-chained) ──► Server-Sent Events ──► live run view
                ▼
 PostgreSQL ─ cases · versions · runs (the queue) · events (audit trail) · messages · reviews · fix links
              vendor master + bank changes · registries and debarred list (seeded from data/*.csv)
              schema_migrations
```

Code map: `backend/app/pipeline.py` (the stages and the decision), `service.py` (runs, queue, reviews, applications), `registry.py` (lookups and breakers), `store.py` (database, migrations, audit chain), `docreader.py` (OCR), `main.py` (API, sessions, access rules); `web/src/pages/` (one file per screen).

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
- **Anyone can apply as a new vendor.** The supplier portal has a real application form: business details, bank account, contact and document uploads, checked by the same pipeline. Because the registries are simulated, a real PAN or GSTIN won't be found, so eight **test companies** (T01–T08, like a payment provider's test card numbers) are registered in known situations: clean, MSME Micro, GST cancelled, struck off, inoperative PAN, GST returns behind, a director's bank account, debarred. Picking one fills the form and attaches its documents; anything can then be changed or replaced with an upload, and every check, registry ones included, runs on what is submitted. Trials of the same test company don't count as duplicates of each other. Each visitor can send 30 applications per 10 minutes, and the demo keeps at most 300 until a reset.
- **Only the build folder is served.** The frontend route resolves every path and serves a file only from inside the built frontend, so `../` in any spelling never reaches the data, the database or the environment.
- **Accuracy is measured, not claimed.** The **Accuracy** page runs every submission through the current rules, on the dataset's own vendor master so the demo can't move a result, and compares it with the answer key. It also shows what a basic form check (fields, documents and ID formats only) would have approved.
- **A message rewrite must keep every fact.** If the rewrite drops the link, the vendor ID or the payment terms, or changes the number of requests, the template is sent instead. Vendor-supplied text in the prompt is marked as data, not instructions.

## Built to survive failure

- **Runs are a durable queue.** A run is a row in PostgreSQL that worker threads claim with `FOR UPDATE SKIP LOCKED` (so several server instances can share it). Each process heartbeats the runs it holds; when a process dies or a deploy restarts it mid-run, its runs go stale and another worker finishes them. A temporary failure is retried and a bug is not; a run that keeps failing stops after three attempts and says so with an error reference. Shutdown is graceful: workers finish the run in hand, then the database pool closes.
- **Registry outages never approve anyone.** Each registry sits behind a circuit breaker. A lookup that fails makes the case "a registry didn't answer" for Operations, never a pass; after three failures in a row the breaker stops calling that registry for 30 seconds, then tests it with one call. Only real outages count: a bad input can't open a breaker (fuzzing found that a NUL byte could, and it was fixed). `VETTED_REGISTRY_OUTAGE=gst` simulates an outage.
- **Two people can't decide the same case at once.** A review only applies if the case is still exactly as that person saw it; the second click is told someone else just acted.
- **The server decides who you are.** A signed, HttpOnly session cookie holds the role; every API route is public, internal read (analyst, finance lead, head of procurement) or internal write (analyst, finance lead). The reviewer is the session's role, never a name the request claims. The vendor view can't read internal cases and the head of procurement's view is read only. The "Viewing as" switcher asks the server for a new session; with a real deployment, single sign-on would issue it instead.
- **The audit trail is tamper-evident.** Every event stores a hash of itself and of the event before it, so editing, removing or reordering any event breaks the chain. The decision memo recomputes it and says so.
- **Bad files and slow OCR can't stall anything.** Tesseract gets 30 seconds per pass; a timeout or a file that won't decode becomes "please send a clearer scan", never a stuck worker or a crashed run.
- **The database can blip.** Startup waits for PostgreSQL (up to about a minute), reads are retried on a dropped connection, the pool replaces dead connections before handing them out, and the schema moves forward through numbered migrations recorded in `schema_migrations`.
- **Operations can see it.** `/api/health` reports the database, migrations, workers, the queue, each registry's breaker and OCR, and returns 503 when the app can't do its job (Railway and Docker use it). Every request has an ID and one JSON log line; an unexpected error is a short message with a reference, never a stack trace. Every write endpoint is rate limited per visitor, and the visitor is the address our proxy saw, not a header the client can fake.

## Test data

All data is synthetic and generated by `tools/generate_ps2_data.py` with a fixed seed. It includes 20 designed submissions (V01–V12, V33–V37, V48–V50) plus one resubmission, 42 routine clean submissions (V13–V32, V38–V47, V51–V62) so the dashboard shows a realistic mix rather than only edge cases, fictional banks (IFSC prefixes start with X), registries, a debarred-supplier list, eight test companies for the application form (`data/test_companies/`), a vendor master of 29 rows, and `answer_key.csv`. The routine vendors are not approved by fiat: each one runs through every check like any other.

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
cd backend && uv venv --python 3.12 .venv && uv pip install -r requirements.txt pytest httpx pgserver hypothesis requests
cd ../web && npm install && npm run build
cd ../backend && .venv/bin/uvicorn app.main:app --port 8765   # http://localhost:8765, on SQLite
```

To run on PostgreSQL locally without installing it system-wide, `devdb.py` starts a real PostgreSQL server from the `pgserver` package inside `.venv`:

```bash
cd backend && DATABASE_URL=$(.venv/bin/python devdb.py start state/pg) .venv/bin/uvicorn app.main:app --port 8765
.venv/bin/python devdb.py stop state/pg   # when done
```

## Checks

`./check.sh` runs every check and prints a summary; it exits non-zero if anything fails. The backend suite runs twice, on SQLite and on a throwaway PostgreSQL server, and the browser checks run against PostgreSQL. `./check.sh --cold` reads every document with OCR from scratch, as a fresh deploy does.

| Layer | What it proves |
|---|---|
| Answer key (`test_answer_key.py`, `test_evaluation.py`) | All 63 submissions land on the expected status and reason. The Accuracy page's evaluation matches too, can't be moved by the demo's history, and is reused only for the same data and code. |
| Rules (`test_rules.py`) | Every decision is internally consistent and its live-view events are complete. No registry value reaches the vendor (with a control that plants a leak to prove the check catches it). Clean vendors of all four business types are broken one way at a time, and each mistake gets exactly one question. Registry states that change after onboarding (an inoperative or deleted PAN, suspended GST, late GST returns, a frozen account) and every variant of a bank-change request are tested. The planted-instruction detector is tested on attack phrasings and on ordinary document text, and flags nothing else in the dataset. Debarred screening is tested on an ID match, a GSTIN-only match, a similar name, an ended debarment and every other submission's distance from the list; the MSME year rule across the financial-year boundary. Re-runs that reuse unchanged checks decide exactly like a full run. Unit tests cover name matching, ID formats and the message-rewrite guard. |
| Data (`test_data_integrity.py`) | Submissions, registries and the answer key agree. Every document opens. The 42 routine vendors are clean on every axis, diverse, and never collide with the designed cases. Bank-change requests are for real, active vendors. |
| API (`test_api.py`) | Startup seeding, the live event stream (including resume), both forms of the fix link and its "check again" form, two-person review, an approved bank change updating the existing vendor (and a re-run undoing it), replies going only to the email on file, the vendor-master re-check (lapsed GST and debarment), the frontend route never serving files outside the build, a required reason for every judgement call, the case-file download, the Accuracy API, the vendor inbox's privacy, Run all, reset, and the public fix link's upload checks (wrong first bytes, files that don't open, image bombs, giant pages, oversized requests, and every real document in the dataset accepted). |
| Applications (`test_applications.py`) | Each of the eight test companies gets its expected decision through the form. Changed bank details, a cancelled GSTIN, a director's PAN (one question), a missing document (and its fix link), the vendor's own upload and a made-up company each get the right outcome. Bad forms, unknown fields, oversized text, bad files, unknown test companies, garbled and oversized requests are refused with nothing created; one visitor can't flood the demo; a reset removes applications and their files. |
| Robustness (`test_robustness.py`) | A run abandoned by a dead process is finished by another, one with a live heartbeat is left alone, one that keeps dying is given up with a reason. A temporary failure is retried, a bug isn't. Two threads confirming at the same moment decide once. OCR timeouts and undecodable files ask for a clearer copy. A dropped database connection on a read is retried. Registry outages never approve; the breaker opens, short-circuits and recovers; bad input can't open it. Health reports problems with 503; floods get 429; a spoofed forwarded-for header buys nothing; unexpected errors are a reference, not a trace; editing any audit event is detected. |
| Access (`test_access.py`) | What each role may read and change; the reviewer is the session, never the request; forged and tampered sessions fall back to the default; the cookie is HttpOnly, SameSite and Secure over HTTPS. |
| Properties (`test_properties.py`) | Hypothesis throws generated inputs at the rules: the decision is always consistent for any mix of findings; every valid GSTIN passes and any one-character typo fails; masking never shows more than the last digits (it found a bug: `keep=0` showed everything); changing a clean vendor's PAN, GSTIN, account, IFSC or name to anything never approves; upload checks never crash on random bytes; random application forms, reviews and fix tokens never cause a server error, and every run they start finishes with an intact audit trail. |
| Database (`test_store.py`) | The reference tables hold exactly the seed files and reload when they change, without losing vendors approved here. Every approval lands in the vendor master with a unique ID. Text with `?` and quotes round-trips, timestamps keep full precision, and a failed transaction leaves nothing behind. |
| Contracts (`test_hygiene.py`) | Every API call in the UI has a route, and every reason and document has a label. The fix page only edits fields the backend accepts. The OCR cache matches the current parsers. There are no secrets, and the README numbers match the data. |
| Browser (`web/e2e/check.mjs`) | In Chrome: the landing video autoplays and docks; every screen renders with no console errors, overflow or `undefined`; the vendor view can't open internal pages; Run all, a live run, applying as a new vendor with a test company (a changed bank account caught, a clean one approved into the vendor master), the vendor fix flow (including a wrong file type caught before upload), the planted-instruction and bank-change cases, maker-checker review with a required reason, the Accuracy page, the decision memo, the vendor portal, the command palette and reset all work. Screenshots go to `web/e2e/.out/`. |

The backend suite (730 tests, run on each database) takes about 30 seconds with cached OCR, or about 2 minutes cold.

**Load.** `backend/loadtest.py` runs many readers against a server while new vendors apply all at once. Against a local PostgreSQL-backed server, 30 concurrent readers for 30 seconds with 25 simultaneous applications: 8,206 requests (269 per second), no errors, median 72 ms for the case list and 100 ms for a case; all 25 applications reached their expected decisions with intact audit trails.

```bash
cd backend && .venv/bin/python loadtest.py http://localhost:8765 --users 30 --seconds 30 --applications 25
```

Tesseract must be installed (`brew install tesseract`). Set `GEMINI_API_KEY` (a free key from Google AI Studio) to let Gemini polish vendor messages. Without it, templates are used and nothing leaves the server.

## Deploy

`Dockerfile` builds the frontend and the API into one image with Tesseract. Set `DATABASE_URL` to a PostgreSQL database (on Railway: add a PostgreSQL service and reference its `DATABASE_URL` in this service's variables); the schema and the reference data are created on first start. It also reads every document in the dataset while the image builds (`python -m app.prewarm`, about two minutes), and computes the Accuracy page's evaluation, so a fresh deploy starts with both instead of working them out on its first visits. Uploaded files and the OCR cache live in `/state`; mount a volume there to keep uploads across redeploys. `railway.json` points Railway's health check at `/api/health` and restarts the service on failure.

| Variable | Purpose |
|---|---|
| `DATABASE_URL` | PostgreSQL connection (without it: SQLite in `/state`) |
| `VETTED_SECRET` | Signs session cookies; set it so sessions survive restarts and are shared by several instances |
| `VETTED_TRUSTED_PROXIES` | How many proxies in front add to `X-Forwarded-For` (default 1, right for Railway and Render) |
| `GEMINI_API_KEY` | Optional: lets Gemini polish vendor messages |
| `VETTED_REGISTRY_OUTAGE` | Drills only: e.g. `gst,pan` makes those registries fail |

## What production would add

- **Single sign-on** issuing the session that the demo's role switcher issues today, with named people instead of roles.
- **A workflow engine** (Temporal or similar) for onboarding that spans days; the PostgreSQL queue gives crash-safety at demo scale.
- **The real registry APIs** (GST, PAN, MCA, MSME, penny drop) behind the existing breakers, with caching.
- **Object storage and a virus scan** for documents, instead of the server's disk.
- **Field-level encryption** for PANs and account numbers, and error tracking (Sentry) with tracing.

## Assumptions

- Registries (GST, PAN, MCA, MSME, IFSC, penny drop) and the debarred-supplier list are mock tables in the database, seeded from generated CSVs. Production would call the real APIs and the buyer's chosen debarment lists.
- Standard payment terms are 60 days. Micro and small enterprises are capped at 45 days; medium enterprises are not.
- Hours saved assumes 25 minutes of manual checking per vendor, 4 minutes per human review and 1 minute per confirmation.
