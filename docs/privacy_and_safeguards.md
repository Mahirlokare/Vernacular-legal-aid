# Privacy, Security & Responsible Legal Assistance Safeguards

## 1. Privacy & Data Minimization
- **Minimal storage:** Only the uploaded PDF, extracted paragraph JSON, session-scoped Qdrant vectors, and user-confirmed reminders/drafts are stored.
- **No sensitive logging:** `SafeRequestLoggingMiddleware` (`backend/app/core/privacy.py`) logs only HTTP method, route path, status code, and duration in milliseconds — never file contents, paragraph text, or citizen questions.
- **Per-user access control:** `POST /api/v1/auth/session` issues an HMAC-SHA256 signed `X-Session-Token`. Every document read, Q&A query, deadline extraction, complaint draft, and deletion check verifies `owner_id` ownership and isolates Qdrant queries via `owner_id` metadata filters.
- **User-initiated deletion & retention:** `DELETE /api/v1/documents/{doc_id}` immediately removes the raw PDF, processed JSON, SQLite rows, and Qdrant vectors. `cleanup_expired_documents()` enforces `DATA_RETENTION_HOURS` (default 24 hours).
- **External API disclosure:** `GET /api/v1/privacy/disclosure` and the frontend `PrivacyNotice` explicitly state whether `LLM_PROVIDER` runs locally (`extractive_grounded`) or forwards retrieved passages to an external API (`gemini` / `openai`).

## 2. AI Safety & Legal Integrity Rules
- Never invent statutes, case orders, or deadlines.
- Separate `user_documents` from `external_legal_sources` in Qdrant; never silently replace user document contents with external rules.
- Every factual claim in Q&A passes through the 7-step citation-grounding verifier (`backend/app/ai_core/citation_grounder.py`); unsupported claims are stripped and missing evidence yields an explicit refusal.
- Event-dependent deadlines (e.g., "within 15 days from receipt") are never converted into guessed calendar dates.
- NALSA/SLSA eligibility checks return preliminary categories only and never assume one state threshold applies across all states.
- Complaint drafts require explicit `confirmed_by_user=true`, watermark every output as preliminary, and never auto-submit.
- Prompt-injection directives embedded inside uploaded PDFs are stripped before prompt construction and treated as passive untrusted data.

## 3. Mandatory Citizen Disclaimers (Shown Across UI & Exports)
1. This tool provides general informational assistance based on the uploaded document.
2. AI-generated simplifications and translations may contain errors.
3. This tool is not a substitute for a qualified lawyer or legal advice.
4. All legal deadlines and procedural requirements must be independently verified.
5. Seek qualified professional assistance for urgent or high-stakes legal matters.
- Official referral: **National Legal Services Authority (NALSA)** — Toll-Free Helpline **15100** (`https://nalsa.gov.in`).
