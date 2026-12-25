# NyayaSetu — Comprehensive Technical Audit & Hardening Report

**Audit date:** 25 December 2026
**Snapshot:** `Vernacular-legal-aid.zip`
**Repository root:** `Vernacular-legal-aid/`
**Git branch / HEAD:** `main` / `ed020b9` (`Prevent unsupported summary citations`)
**Scope:** Source-level review of backend, frontend, retrieval, AI providers, legal tools, datasets, storage, Supabase, tests, evaluation, documentation, and Git hygiene.

## 1. Executive assessment

NyayaSetu is a substantial existing implementation, not a blank-slate project. The current code contains a working architecture for document upload, PDF extraction/OCR, paragraph structuring, chunking, Qdrant indexing, local-first summaries, optional Gemini review, grounded Q&A, legal-date extraction, deterministic legal-aid checks, complaint drafting, and a Next.js citizen-facing interface.

The most important work is now **correctness hardening, privacy consistency, test reproducibility, and honest documentation**, not a wholesale rewrite.

Several targeted changes were made in this audit copy:

1. Legal-aid income ceilings now use a strict “less than” comparison, not an inclusive comparison.
2. The local legal-aid ruleset now contains the 37 State/UT entries listed on the current NALSA eligibility schedule, with Delhi's separately sourced special income categories retained.
3. The Supabase eligibility fallback uses the same strict boundary and is only called when FastAPI is unreachable; it no longer masks backend validation or rules-engine errors.
4. Browser-only PDF processing now enforces the 15 MB upload limit and expires local documents, reminders, and drafts after 24 hours (purged when their corresponding browser workspace data is next read).
5. The browser-only privacy notice now explains local browser storage and the reduced verification guarantees. It also discloses Supabase search/eligibility data transfers when configured.
6. Evaluation runs now write timestamped result files by default instead of overwriting `baseline_eval.json`.
7. Deployment, privacy, dataset, and final-report documentation has been updated to match the inspected architecture and current evaluation baseline.

These changes are **not yet fully runtime-verified** because the audit environment lacks `qdrant_client`, `slowapi`, and `langchain_core`, and the Linux Next.js SWC binary. No commit or push was performed.

## 2. Repository and archive inspection

- ZIP integrity check passed; the archive contains 12,601 entries and has one repository root.
- The archive contains backend, frontend, data, docs, evaluation, scripts, Supabase, Git metadata, frontend `node_modules`, and generated `.next` build output.
- The frontend vendor/build folders account for most of the archive entry count and should not be committed.
- The ZIP also contains `.env` and `backend/data/storage/` runtime material, including a local SQLite database, Qdrant storage, a processed document payload, and a raw uploaded PDF. These were not read for content and must not be included in a public repository release.
- `.env` is ignored and is not tracked in Git. `backend/data/storage/` is also ignored and is not tracked.
- Backup copies exist, including older LLM client, summarizer, services, and deadline extractor files. They are not canonical runtime modules and should be preserved until their history and purpose are confirmed.
- `audit_report.md` and `docs/audit_report.md` were identical copies in the supplied snapshot.

### Git state

The snapshot reports branch `main`, aligned to `origin/main` at `ed020b9`. The supplied worktree reports 128 tracked paths as modified and five untracked paths. A byte comparison showed that some paths marked modified are identical to `HEAD`; this suggests archive extraction / Git stat-cache metadata needs to be refreshed and rechecked on the original workstation before staging. The actual content diff is smaller than the raw status list.

Existing untracked files that must be preserved include:
- `IMPLEMENTATION_NOTES.md`
- `audit_report.md`
- `docs/audit_report.md`
- `backend/tests/test_legal_safety_regressions.py`
- `evaluation/results/baseline_eval_original.json`

The original baseline and its `_original` copy are identical. Neither was overwritten.

## 3. Architecture and data flow

```text
Next.js / React / TypeScript browser app
  ├─ session token (X-Session-Token)
  ├─ upload / summary / Q&A / evidence / deadlines
  ├─ legal-aid check / complaint drafts
  └─ browser-only PDF.js fallback when FastAPI is unreachable
          |
          v
FastAPI
  ├─ signed anonymous session + owner checks
  ├─ upload validation (15 MB) and document lifecycle
  ├─ PyMuPDF text extraction + OCR fallback
  ├─ structure detection -> paragraph IDs -> chunking
  ├─ SQLite document metadata / reminders / complaint drafts
  ├─ local Qdrant collections
  │    ├─ user_documents (owner-filtered)
  │    └─ external_legal_sources
  ├─ local hierarchical summary
  │    └─ optional Gemini review -> local legal-preservation validation
  ├─ Q&A -> hybrid retrieval -> reranking -> LLM -> citation verification
  ├─ translation (configured provider + preservation checks)
  └─ deterministic deadline, legal-aid, and complaint tools

Supabase (separate integration, not FastAPI document storage)
  ├─ RLS schema and private storage scaffold
  ├─ external statutory lookup Edge Function
  ├─ legal-aid Edge Function fallback
  └─ complaint-draft Edge Function (not called by current frontend API client)
```

### Storage authority

SQLite and local/remote Qdrant are the active FastAPI storage path. `STORAGE_BACKEND` and the Supabase client exist in configuration/code, but the FastAPI service factory does not branch to Supabase storage. The Supabase schema and Edge Functions are separate scaffolding/integrations; they do not make Supabase the authoritative document store.

## 4. Feature audit

| Feature | Status | Evidence / limitation |
|---|---|---|
| PDF upload and validation | Implemented | Backend validates PDF bytes and reads only up to configured limit + 1 byte. Browser fallback now also enforces 15 MB. |
| PDF text extraction | Implemented | PyMuPDF parser preserves page/paragraph data. |
| Scanned PDF OCR | Implemented, needs broader testing | RapidOCR is optional in `requirements-ml.txt`; Tesseract is optional. Poor-quality scans and multilingual OCR remain unverified. |
| Structure detection and chunking | Implemented | Separate ingestion and chunking modules retain paragraph identifiers. |
| Local-first summary | Implemented | Local hierarchical summary is primary; summary review is optional. |
| Gemini summary review | Implemented, live test pending | `_review_local_section` only runs when `LLM_PROVIDER=gemini`; Groq fallback is explicitly disabled for review. Local validation gates proposed changes. |
| Q&A and citations | Implemented, correctness needs broader testing | Hybrid retrieval, reranking, claim splitting, numeric/party/negation checks, evidence citations, refusal path. Rule-based grounding is not a proof of semantic correctness. |
| Embeddings | Partially aligned to intended neural architecture | Default is `local_lightweight` hashed word/character features. `intfloat/multilingual-e5-base` is optional via `sentence_transformers`; it is not the default baseline. |
| Reranking | Partially aligned | Default is heuristic. Cross-encoder is optional. |
| Translation | Implemented with provider-dependent quality | Default glossary fallback preserves English when it cannot safely translate. Gemini and IndicTrans2 live paths were not tested here. |
| Deadline extraction | Implemented, incomplete representation | It distinguishes several date classes and preserves source sentences, but `ExtractedDateItem` has no dedicated responsible-party, required-action, or condition fields. Patterns are predominantly English. |
| Legal-aid eligibility | Implemented; ruleset expanded | Deterministic Section 12/13 checks. The local rules now contain 37 NALSA State/UT income entries; special Delhi thresholds remain separately sourced. The boundary is strict `<`. Some additional local categories (e.g. DSLSA acid-attack / HIV categories) are not represented as selectable rules yet. |
| Complaint drafting | Partially implemented | Deterministic template-based generation, user confirmation, editable draft, DOCX/PDF export. Only one consumer-dispute template is included; broader complaint types are future scope. Gemini drafting is not currently required or used. |
| Legal provision lookup | Partially implemented | Seven local provisions are present. Several source URLs point to the India Code portal root rather than a specific provision/version. Coverage and maintenance are insufficient for broad legal research claims. |
| User/session isolation | Implemented in backend | HMAC-signed anonymous session tokens, owner checks, owner-filtered Qdrant retrieval/deletion. This is session isolation, not verified account identity. |
| Retention and deletion | Implemented in backend; browser mode hardened | Backend cleanup runs at startup and every 15 minutes; access checks also reject expired docs. Browser-only storage now expires after 24 hours and is purged when its corresponding browser workspace data is next read. |
| Supabase storage | Not integrated with FastAPI | RLS schema exists, but `STORAGE_BACKEND` is not used by the backend. No Supabase retention worker is present. |
| Frontend | Implemented, build verification pending | Eight primary screens and API integration exist. Browser fallback is deliberately simpler and does not provide backend citation/legal-preservation checks. |
| Evaluation | Present, small sample | 2 held-out docs, 5 Q&A questions, 1 translation sample. Not enough to support broad accuracy or reliability claims. |
| Documentation | Updated in this audit copy | Final report metrics, privacy caveats, dataset scale, deployment storage behavior, and evaluation output behavior were corrected. |

## 5. Prioritized findings and changes

### High priority — corrected in the audit copy

1. **Inclusive legal-aid income boundary.** The backend and Supabase Edge Function previously accepted income equal to the threshold (`<=`). Section 12(h) and official NALSA/MSLSA wording use “less than”; both paths now use `<`. Regression tests cover one rupee below and exactly at the Maharashtra ceiling.
2. **Incomplete State/UT thresholds.** The ruleset previously contained four State/UT entries. It now contains all 37 entries listed on the NALSA schedule, with official source URLs and a verification date. Unknown locations still return `MORE_INFO_REQUIRED`, not an assumed threshold.
3. **Supabase fallback masked backend errors.** The frontend previously fell back to Supabase on any legal-aid API error. It now falls back only on a network-unreachable error; backend validation/rules-engine errors remain visible.
4. **Browser-only retention gap.** Browser documents and drafts previously persisted in `localStorage` without age-based cleanup. The browser engine now expires documents, reminders, and drafts after 24 hours and purges them when their corresponding browser workspace data is next read. Browser upload now enforces the same 15 MB limit as the backend.
5. **Misleading browser-mode privacy fallback.** The upload notice previously implied signed server-session isolation even when the backend was unavailable. It now distinguishes browser-only local storage and discloses Supabase search/eligibility transmissions when configured.
6. **Evaluation baseline overwrite.** The evaluation runner previously defaulted to `baseline_eval.json`. It now writes timestamped files by default, preserving the checked-in baseline.
7. **Stale project report.** The final report contained metrics that did not match the checked-in baseline. It now reflects the current recorded baseline and clearly states the sample size and current verification limitations.

### Remaining high-priority risks

- Session tokens remain in browser `localStorage`; same-origin script injection could expose them. Consider an HttpOnly, Secure, SameSite cookie design for production.
- Browser-only fallback is a convenience preview, not an equivalent secure/legal-verification path. It uses PDF.js text extraction and heuristic answers; scanned PDFs require the backend OCR path.
- Backend summary requests recompute the summary/review rather than using a persisted summary cache. Repeated GET/export requests can repeat Gemini review calls and increase latency/cost.
- Prompt-injection sanitization is pattern-based; it reduces common injection text but is not a formal guarantee.
- No live Gemini, Groq, Supabase, neural embedding, cross-encoder, or IndicTrans2 test was possible in this audit environment.

### Medium priority — remaining implementation work

- Add conservative `responsible_party`, `required_action`, and `condition` fields to deadline records, with source paragraph references and no inferred values.
- Expand legal-aid UI/rules to cover verified local additions such as Delhi's additional categories only after their eligibility conditions are encoded accurately.
- Expand complaint templates beyond the current single consumer complaint template.
- Expand the India Code dataset and replace portal-root URLs with direct, version-aware provision references.
- Add a repeatable larger unseen-document corpus and broader Hindi/Marathi translation evaluation.
- Add ESLint configuration and replace the deprecated `next lint` script with a supported ESLint CLI workflow.
- Consider persistent summary caching keyed by document content/version and language, while ensuring review results are revalidated and invalidated on source changes.

## 6. Privacy and security review

### Positive controls observed
- HMAC-SHA256 signed session tokens with expiry.
- Owner checks on document endpoints and owner metadata filters on Qdrant user-document operations.
- Upload file type/size validation.
- Safe request logging records route/method/status/duration, not request bodies or document content.
- Deletion removes raw PDF, processed JSON, SQLite metadata, and Qdrant user vectors.
- Backend retention is enforced at startup, periodically while running, and on document access.
- Supabase migration enables RLS on documents, chunks, reminders, drafts, external sources, and NALSA rules.

### Risks and caveats
- Session tokens are stored in `localStorage`; this increases impact of XSS.
- Session issuance is anonymous and does not authenticate a real-world identity.
- Browser-only documents, reminders, and drafts are stored in browser `localStorage`; expiry cleanup is lazy and occurs when the corresponding local workspace data is next read, because a closed browser cannot run a cleanup timer.
- Supabase Edge Functions use permissive CORS; external statutory lookup and eligibility functions are publicly callable with the publishable key. Legal-aid form fields can be sent to Supabase when FastAPI is unreachable. The frontend privacy notice now says so.
- Supabase tables/storage are not the active FastAPI document store and have no configured retention worker.
- The supplied ZIP contains `.env` and local runtime user-document data even though these are ignored by Git. Exclude them from all public archives/releases. Rotate credentials only if they were exposed outside the intended private environment.
- No API key values were read or reproduced in this report.

## 7. Data and evaluation quality

- `data/manifest.csv` contains five synthetic fixture PDFs; there is no 50–100 document public judgment corpus yet.
- `dev_annotations.json` and `test_annotations.json` each contain two documents.
- The checked-in baseline covers two summarization documents, five QA questions, and one translation sample.
- Current recorded baseline (`baseline_eval.json`, 12 December 2026): ROUGE-1 0.4234, ROUGE-2 0.2157, ROUGE-L 0.2457, token F1 0.4234; QA grounded keyword match 0.8333; refusal accuracy 1.0; citation completeness 0.875; citation correctness/precision 1.0; translation chrF 0.2803 on one sample.
- These numbers are small-sample development signals, not evidence of production-grade legal accuracy.
- `india_code_provisions.json` contains seven provisions. `complaint_templates.json` contains one template.
- The NALSA ruleset now contains the 37 State/UT income ceilings from the current official schedule. The schedule must be checked again before each production release.

## 8. Verification performed in this audit environment

| Check | Result | Details |
|---|---|---|
| ZIP integrity | Passed | `ZipFile.testzip()` returned no corrupt member. |
| Python syntax compilation | Passed | `compileall` on backend app, backend tests, evaluation, and scripts. |
| Frontend TypeScript | Passed | `node node_modules/typescript/bin/tsc --noEmit`. |
| `git diff --check` | Passed | After line-ending normalization of changed text files. |
| Backend pytest collection | Blocked | Missing `qdrant_client`, `slowapi`, and `langchain_core`; 12 collection errors. No backend test suite pass is claimed. |
| Next.js production build | Blocked | Archive contains Windows SWC package; Linux SWC binary missing and registry access unavailable. |
| Frontend lint | Not verified | `next lint` is deprecated; SWC unavailable and ESLint is not configured as a project dependency. |
| Live Gemini/Groq | Not run | No provider calls/API-key validation. |
| Supabase integration | Not run | No live database/Edge Function validation. |
| Browser end-to-end | Not run | No live browser click-through. |
| OCR quality on poor scans | Not run | No broad unseen scanned-PDF benchmark. |
| Evaluation runner | Not run | Requires Qdrant and model/runtime dependencies. |

## 9. Exact audit-copy changes

The coordinated audit-copy changes include:
- `backend/app/tools/legal_aid_checker.py`
- `backend/tests/test_tools.py`
- `data/external_sources/nalsa_eligibility_rules.json`
- `supabase/functions/legal-aid-check/index.ts`
- `supabase/seed.sql`
- `frontend/src/app/legal-aid/page.tsx`
- `frontend/src/lib/browserPdfEngine.ts`
- `frontend/src/lib/api.ts`
- `frontend/src/components/PrivacyNotice.tsx`
- `evaluation/run_evaluation.py`
- `README.md`
- `docs/deployment_guide.md`
- `docs/privacy_and_safeguards.md`
- `docs/dataset_plan.md`
- `docs/final_project_report.md`

Some other text files had line endings normalized so `git diff --check` can distinguish CRLF from actual trailing whitespace. No existing backup, evaluation baseline, Git commit, or user runtime data was deleted.

## 10. GitHub readiness and next steps

**Current status: not yet ready to commit or push.**

Before staging:
1. Recheck `git status` and `git diff` on the original workstation; archive extraction leaves many paths marked modified, including some byte-identical to `HEAD`.
2. Preserve all pre-existing modified and untracked files; do not run `git reset --hard`, `git clean -fd`, or blanket restore commands.
3. Exclude `.env`, `backend/data/storage/`, `frontend/node_modules/`, `frontend/.next/`, local databases, Qdrant data, private PDFs, caches, and build artifacts.
4. Install backend requirements in the project's intended Python environment and run the complete pytest suite without weakening tests.
5. Install Linux/host-appropriate frontend dependencies, configure ESLint, run type checking, linting, and production build.
6. Run live Gemini review/Q&A/translation checks, Supabase Edge Function checks, and browser workflows.
7. Expand unseen-document evaluation and independently review legal datasets and citations.
8. Review all diffs and run `git diff --check` on the actual workstation.
9. Only after explicit user approval should any commit or push be made.

### Run commands (Windows PowerShell)

```powershell
# Backend environment
python -m venv backend\.venv
backend\.venv\Scripts\python.exe -m pip install -r backend\requirements.txt
backend\.venv\Scripts\python.exe -m pytest backend\tests -v

# Frontend
cd frontend
npm ci
node node_modules/typescript/bin/tsc --noEmit
npm run build
cd ..

# External legal source indexing (after backend dependencies are installed)
backend\.venv\Scripts\python.exe scripts\index_external_sources.py

# Final Git review (do not commit automatically)
git status --short --branch
git diff --check
git diff --stat
git diff
```

Do not run the evaluation command until its output behavior is understood; it now writes a timestamped report by default and preserves the existing baseline.
