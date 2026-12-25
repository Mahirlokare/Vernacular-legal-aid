# NyayaSetu functional review

## Scope and execution

The existing repository on `main` was used. Existing uncommitted changes and
evaluation baselines were preserved. This review covers functional behavior
and local tests. A cybersecurity review and security-focused tests were outside
the scope of this work. Production privacy and security assurances remain
unverified.

## Architecture

```mermaid
flowchart TD
    UI[Next.js pages] --> API[FastAPI routes]
    API --> PDF[PyMuPDF and OCR]
    PDF --> Structure[Section detection and chunking]
    Structure --> Index[Qdrant document index]
    Structure --> Summary[Local summary]
    Summary --> Review[Optional Gemini review]
    Review --> Validate[Local proposal validation]
    Summary --> Validate
    Validate --> UI
    API --> Retrieve[Hybrid retrieval and reranking]
    Index --> Retrieve
    External[Local legal sources] --> Retrieve
    Retrieve --> QA[Q&A generation]
    QA --> Ground[Local citation grounding]
    Ground --> UI
    API --> Tools[Deadline, eligibility and complaint tools]
    Tools --> UI
    API --> Translate[Translation provider]
    Translate --> UI
```

The browser also has a separate offline PDF workflow. It has different
capabilities from the FastAPI workflow and should be identified as such during
demonstrations. The default lightweight embedding provider uses hashed
features. Configure `EMBEDDING_PROVIDER=sentence_transformers` and
`EMBEDDING_MODEL=intfloat/multilingual-e5-base` to use E5 when its optional
dependencies and model are available.

## Feature status

| Feature | Status | Evidence or limitation |
| --- | --- | --- |
| PDF extraction, OCR and structure | Implemented but not fully verified | Ingestion and multi-genre tests passed, including OCR cases. Large and varied real scans need evaluation. |
| Local summaries and final orders | Implemented but not fully verified | AI core tests cover structured output and preservation of directions. |
| Gemini summary review | Blocked by an external dependency | Mock tests passed. Review is restricted to Gemini and disables Groq fallback. A live Q&A probe timed out after 35 seconds. |
| Retrieval and citations | Implemented but not fully verified | Hybrid ranking and grounding tests passed. Rule-based checks cannot establish every semantic equivalence. |
| External legal provision lookup | Implemented but not fully verified | Local India Code entries are indexed separately. Currentness and applicability require independent review. |
| English, Hindi and Marathi Q&A | Implemented but not fully verified | Regression tests cover regional queries using offline behavior. Live translation accuracy remains unverified. |
| Complete-order Q&A | Implemented but not fully verified | A local PDF-to-answer regression preserved 18 directions and returned citations. Provider context limits and later grounding can still affect other documents. |
| E5 embeddings and neural reranking | Implemented but not fully verified | Optional neural-stack test was excluded. Lightweight embeddings and heuristic reranking were used locally. |
| Translation | Partially implemented | Local preservation and fallback tests passed. Live Gemini translation quality and all language directions need human review. |
| Deadlines and reminders | Implemented but not fully verified | Explicit, historical and event-dependent extraction cases are covered. Reminder persistence needs further verification. |
| Legal aid | Implemented but not fully verified | Local rules and API passed tests. Rule data and thresholds still require current verification with the relevant authority. |
| Complaint drafts and export | Implemented but not fully verified | Confirmed facts, draft generation and exports have tests. Drafts require user review. |
| Browser-only workflow | Partially implemented | The browser engine provides a separate fallback with fewer capabilities than the backend. Interactive behavior was not tested. |
| Evaluation | Implemented but not fully verified | Metric and held-out runner tests passed. Existing baselines were preserved. |
| Frontend pages | Complete and verified | Type checking, static export and local HTTP page requests passed for the tested pages. |
| Interactive browser workflows | Implemented but not fully verified | HTTP requests do not exercise browser interactions or rendering. |
| Supabase | Outside assigned scope | The application retains SQLite and Qdrant. The teammate's integration is outside this review and is not a readiness blocker. |
| Privacy and security | Unverified | No cybersecurity review or security-focused test run was performed. |

## Changes in this review

- `backend/app/retrieval/hybrid_retriever.py` retains all final-order chunks for
  explicit complete-order queries.
- `backend/app/ai_core/qa_engine.py` removes the sentence cap in the local
  complete-order fallback.
- `backend/app/ai_core/citation_grounder.py` retains distinct fragments of
  oversized paragraphs that share a paragraph ID.
- `backend/tests/test_complete_order_retrieval.py` adds coverage for an
  18-direction fictional order, ordinary query limits, split paragraphs and
  the PDF-to-index-to-grounded-answer workflow.

## Verification

- An earlier selected backend functional and integration run passed 128 tests, with
  10 deselected. Security-focused cases and the optional local neural stack
  test were excluded.
- Frontend TypeScript checking passed with `tsc --noEmit --incremental false`.
- `npm.cmd run build` passed and exported all 11 pages.
- A local smoke run started FastAPI and Next.js, fetched eight frontend routes
  successfully, and exercised fictional PDF upload, summary, Q&A, deadlines,
  legal aid and complaint generation. It used offline providers and isolated
  temporary storage.
- Live Gemini probes did not confirm successful generation. See provider
  diagnostics below.
- `git diff --check` passed.
- The offline held-out evaluation runner completed with its output in temporary
  storage. Existing baseline files were left unchanged.
- The complete backend suite was not run. Live provider tests, browser
  walkthroughs and production deployment verification remain outstanding.

## Local run

Follow the installation and environment steps in the root README. Start the
backend from `backend` with `python -m uvicorn app.main:app --host 127.0.0.1 --port 8000`
and the frontend from `frontend` with `npm.cmd run dev`. Open
`http://localhost:3000`.

## Provider diagnostics

The installed `langchain-google-genai` 2.1.12 adapter maps
`request_timeout` to the SDK timeout and passes it to `generate_content`.
The application sets 15 seconds and disables LangChain retries. The configured
model was `gemini-3.8-flash`. Its availability was not confirmed.

Cold client initialization took about 24 seconds. A minimal fictional request
with a five-second SDK timeout still had not returned when the probe ended
after 50 seconds. The exact transport or service cause remains unknown.
The application now bounds the invocation wait independently at 15 seconds
and activates its existing cooldown on timeout. Model initialization remains
outside that deadline. A timed-out SDK call may continue in its daemon thread.
Only one Gemini invocation can run at a time.

The subsequent live probe returned an error after about 17 seconds including
model initialization and activated cooldown. A later probe confirmed the
next invocation was immediately skipped during cooldown. Offline tests cover
recovery after cooldown expires. No successful live response was confirmed.
Summary review still disables Groq fallback. The exact underlying cause of
the stalled SDK request remains unconfirmed.

The assigned application uses SQLite and Qdrant. Supabase is outside scope
and requires no configuration for this workflow.

## Latest backend verification

The latest functional run passed 132 tests, with 14 deselected and two test
modules ignored. Security-focused tests, the optional neural-stack test and
the out-of-scope Supabase module were excluded. This is not a complete
backend-suite result. TypeScript checking and the production build passed
again.

The earlier 15 deselections included security-focused or mixed-purpose tests,
the optional neural-stack test, and the Supabase configuration test. The latest
run excludes the entire Supabase test module as outside scope. The optional
neural test can load models and was not run. The ignored API test and the
security-focused portions of the deselected tests remain unverified.

The latest local smoke run started both services with temporary SQLite/Qdrant
storage and offline providers. Fictional PDF upload reached ready status.
Summary, Q&A, deadlines and legal aid returned HTTP 200, and complaint creation
returned HTTP 201. Seven frontend routes returned successfully. This verifies
HTTP responses and backend workflows, without exercising browser interactions.

From `backend`, the command was

```powershell
python -m pytest -q --disable-warnings --ignore=tests/test_api.py --ignore=tests/test_supabase_integration.py -k 'not prompt_injection and not privacy and not isolation and not deletion_purge and not validate_rejects and not expired_complaint_drafts and not legal_demand_wording and not local_cpu_neural and not session_token and not production_secret and not retention_cleanup and not unconfigured_guard and not error_handling_corrupted'
```

The repository is ready for a code review of these functional changes. It is
not yet verified for production or a final GitHub submission. Review the
existing working-tree changes separately before committing.

## Working tree snapshot

Branch: main. Existing changes were preserved.

```text
 M .env.example
 M .gitignore
 M README.md
 M backend/app/ai_core/citation_grounder.py
 M backend/app/ai_core/llm_client.py
 M backend/app/ai_core/prompts.py
 M backend/app/ai_core/qa_engine.py
 M backend/app/ai_core/summarizer.py
 M backend/app/api/v1/documents.py
 M backend/app/api/v1/qa.py
 M backend/app/core/privacy.py
 M backend/app/core/services.py
 M backend/app/core/storage.py
 M backend/app/main.py
 M backend/app/processing/translator.py
 M backend/app/retrieval/hybrid_retriever.py
 M backend/app/tools/complaint_generator.py
 M backend/app/tools/deadline_extractor.py
 M backend/app/tools/legal_aid_checker.py
 M backend/tests/test_ai_core.py
 M backend/tests/test_regression_doc_b_and_unseen.py
 M backend/tests/test_tools.py
 M data/external_sources/nalsa_eligibility_rules.json
 M docs/dataset_plan.md
 M docs/deployment_guide.md
 M docs/final_project_report.md
 M docs/privacy_and_safeguards.md
 M evaluation/run_evaluation.py
 M frontend/src/app/legal-aid/page.tsx
 M frontend/src/components/PrivacyNotice.tsx
 M frontend/src/lib/api.ts
 M frontend/src/lib/browserPdfEngine.ts
 M supabase/functions/legal-aid-check/index.ts
 M supabase/seed.sql
?? backend/tests/test_complete_order_retrieval.py
?? backend/tests/test_legal_safety_regressions.py
?? backend/tests/test_provider_deadline.py
?? docs/audit_report.md
?? docs/functional_review.md
?? evaluation/results/baseline_eval_original.json
```
