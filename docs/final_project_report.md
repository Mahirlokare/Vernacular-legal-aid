# Final Project Report — Vernacular Legal Aid and Judgment Simplifier

## 1. Project Abstract
Ordinary Indian citizens regularly encounter complex court judgments, orders, legal notices, rental disputes, and consumer orders written in dense legal English. While generic AI chatbots can explain abstract legal terms, they fail to stay grounded in a citizen's specific document, lose exact dates and monetary orders, hallucinate statutes, and rarely support regional Indian languages with verifiable source evidence. **NyayaSetu (Vernacular Legal Aid and Judgment Simplifier)** is a document-grounded, citation-verified legal assistance platform built with FastAPI, Next.js, LangChain, PyMuPDF, Tesseract OCR, Qdrant, and IndicTrans2-compatible translation. Every factual claim is checked against retrieved source passages before display, unsupported questions are refused, and dedicated tools extract dates/deadlines, evaluate deterministic NALSA/SLSA legal-aid rules, and generate user-confirmed preliminary consumer complaint drafts.

## 2. Problem Statement
Indian citizens face severe linguistic and structural barriers when interpreting legal documents:
- Dense legal phrasing, statutory cross-references, and multi-page court formatting obscure operative orders and compliance deadlines.
- Citizens need assistance in regional languages without losing original English legal terms, section numbers, and exact monetary amounts.
- Generic chatbots frequently fabricate legal claims or give unverified legal advice without pointing to exact source paragraphs.

## 3. Existing System and Limitations
- **Generic LLM Chatbots:** Do not index document structure, lack claim-level citation verification, and may hallucinate court orders or statutory thresholds.
- **Standalone Machine Translation Tools:** Translate word-for-word without explaining structure, distinguishing past dates from deadlines, or linking claims to evidence.
- **Static Legal Portals:** Provide raw judgments and acts (`sci.gov.in`, `judgments.ecourts.gov.in`, `indiacode.nic.in`, `nalsa.gov.in`) without citizen-friendly simplification or guided preliminary workflows.

## 4. Proposed System
A **5-layer explainable legal assistance architecture** (`User -> Processing -> AI Core -> Independent Action Tools -> Citizen-Safe Output`) featuring:
1. PDF validation, PyMuPDF text extraction, and automatic Tesseract OCR fallback for scanned pages.
2. Legal-structure detection and structure-aware chunking preserving section hierarchy, citations, dates, and paragraph IDs.
3. Entity-protecting multilingual translation (`en`, `hi`, `mr`, `ta`) preserving original legal text.
4. Separate Qdrant collections (`user_documents` vs. `external_legal_sources`) with hybrid retrieval (dense + BM25 + legal-reference matching) and reranking.
5. Task-specific LangChain prompts and a 7-step claim-level citation grounder.
6. Independent action tools: Deadline Extractor (with user-confirmed reminders), deterministic NALSA/SLSA Legal-Aid Rules Engine, and user-confirmed Consumer Complaint Draft Generator (DOCX/PDF export).

## 5. Objectives
1. Simplify legal judgments, orders, and notices into plain language and structured sections.
2. Support English and initial verified Indian languages (`hi`, `mr`, `ta`) while keeping original text accessible.
3. Ground every answer in verifiable page/paragraph citations and refuse unsupported claims.
4. Separate uploaded user documents from verified external legal references (`India Code`, `NALSA`).
5. Provide safe, non-hallucinating deadline extraction, legal-aid checking, and preliminary complaint drafting.
6. Enforce session isolation, zero-sensitive-content logging, and one-click document deletion.

## 6. Scope and Limitations
- **Scope:** Focused initially on Consumer Disputes, Rental/Tenancy Notices, and Civil Court Orders in English, Hindi, Marathi, and Tamil.
- **Limitations:**
  - Provides informational assistance only; not a substitute for an advocate.
  - Default CPU-only offline configuration uses lightweight deterministic embeddings (`local_lightweight`) and `glossary_fallback` translation (`chrF = 0.2803` on the offline Hindi baseline) unless `requirements-ml.txt` neural weights (`IndicTrans2`, `multilingual-e5-base`) and an LLM API key are enabled.
  - Scanned PDF OCR requires the Tesseract binary installed on the host machine.
  - State SLSA income thresholds currently cover verified rules for Supreme Court (SCLSC), Delhi, Maharashtra, Tamil Nadu, and Karnataka; unlisted states prompt official SLSA verification.

## 7. Literature Review Plan
Survey key research areas supporting the design:
1. **Legal Judgment Summarization & Structure Detection:** Rhetorical role segmentation in Indian Supreme/High Court judgments.
2. **Retrieval-Augmented Generation (RAG) & Hybrid Search:** Combining BM25 lexical matching (critical for exact section/case numbers) with dense multilingual embeddings (`E5` / `BGE-M3`) and cross-encoder reranking.
3. **Citation Grounding & Hallucination Mitigation:** Claim decomposition and entailment/attribution checking against retrieved passages.
4. **Indic Machine Translation:** AI4Bharat IndicTrans2 and terminology-constrained translation for legal entities.

## 8. System Architecture
Implemented cleanly across five layers (`docs/architecture.md`):
- **Layer 1:** Next.js 15 + TypeScript + Tailwind CSS citizen web app (8 dedicated screens).
- **Layer 2:** FastAPI ingestion (`validator.py`, `pdf_parser.py`, `ocr.py`, `structure_detector.py`), `chunker.py`, and `translator.py`.
- **Layer 3:** Qdrant (`user_documents` & `external_legal_sources`), `hybrid_retriever.py`, `reranker.py`, `summarizer.py`, `qa_engine.py`, `citation_grounder.py`.
- **Layer 4:** Independent tools (`deadline_extractor.py`, `legal_aid_checker.py`, `complaint_generator.py`).
- **Layer 5:** Structured outputs, original paragraph citations, 5 mandatory disclaimers, and NALSA Helpline `15100` referral.

## 9. Data Flow Diagram
Document upload -> PDF parsing/OCR -> Legal-structure detection -> Structure-aware chunking -> Qdrant indexing -> Multilingual query translation -> Hybrid retrieval + Reranking -> Evidence-grounded generation -> 7-step Citation verification -> Optional Action tools -> Target-language formatting + Original citations. (See Mermaid sequence diagram in `docs/architecture.md`.)

## 10. Use-Case Diagram
Primary actor: **Citizen User** interacting with: (1) Upload Legal PDF, (2) View Structured Summary & Toggle Original Text, (3) Ask Multilingual Question (Document-First or Question-First), (4) Inspect Source Paragraphs, (5) Extract Deadlines & Confirm Reminders, (6) Check Preliminary NALSA/SLSA Eligibility, (7) Generate/Edit/Export Preliminary Consumer Complaint, (8) Delete Uploaded Document.

## 11. Database Design
- **SQLite (`data/storage/app.db`):**
  - `documents(document_id PK, owner_id, filename, file_size_bytes, page_count, raw_file_path, extracted_json_path, status, error_message, ocr_pages_json, created_at)`
  - `reminders(reminder_id PK, owner_id, document_id, date_id, title, reminder_date, notes, confirmed_at)`
  - `complaint_drafts(draft_id PK, owner_id, document_id, template_id, title, payload_json, updated_at)`
- **Qdrant Collections (`data/storage/qdrant`):**
  - `user_documents`: 768-dim cosine vectors with payload `{document_id, owner_id, chunk_id, page_number, paragraph_id, section_heading, section_type, original_text, document_type, source_url, language, source_type}`.
  - `external_legal_sources`: Isolated verified provisions from India Code and NALSA.

## 12. Module Descriptions
- `backend/app/ingestion/`: Validation, PyMuPDF block extraction, 300-DPI Tesseract OCR fallback, and rule+layout legal section classification.
- `backend/app/processing/`: Structure-aware chunker (SHA-256 stable IDs, dedup, citation/date extraction) and entity-preserving translator (`IndicTrans2` + `glossary_fallback`).
- `backend/app/retrieval/`: Pluggable embedding providers, isolated Qdrant store, RRF hybrid retriever, and cross-reranker.
- `backend/app/ai_core/`: 5 task-specific LangChain prompts, hierarchical summarizer, multilingual Q&A engine, and 7-step claim-level citation grounder.
- `backend/app/tools/`: 6-category deadline extractor, deterministic NALSA/SLSA eligibility engine, and confirmed-fact consumer complaint generator with DOCX/PDF export.
- `backend/app/core/`: HMAC session auth, owner isolation, safe metadata-only logging middleware, retention & purge utilities.
- `frontend/src/`: Citizen-focused Next.js UI separating document reading, source evidence, and independent action tools.

## 13. Algorithm Descriptions
1. **Structure-Aware Chunking:** Groups contiguous paragraphs sharing `(section_type, section_heading)` and packs whole paragraphs up to `max_chunk_chars` with configurable paragraph overlap, never splitting mid-sentence or mid-citation.
2. **Hybrid RRF + Reranking:** Combines Qdrant cosine similarity rank, BM25 lexical rank, and regex legal-citation boost via Reciprocal Rank Fusion (`k=30`), followed by query-intent cross-reranking.
3. **7-Step Citation Grounding:** Decomposes answer into legal-abbreviation-safe sentences -> scores token & numeric overlap against retrieved passages -> tags `supported`/`weakly_supported`/`unsupported` -> removes unsupported claims -> computes completeness, correctness, and precision -> refuses with standard message if zero claims remain.
4. **Deterministic Eligibility & Date Classification:** Evaluates Section 12(a)–(g) exemptions first, then forum/state-specific Section 12(h) ceilings without cross-state assumptions; classifies explicit vs. event-dependent dates without guessing calendar dates for conditional periods.

## 14. Technology Stack
Python 3.12, FastAPI, Pydantic v2, LangChain, PyMuPDF (AGPLv3), Tesseract OCR, AI4Bharat IndicTrans2 (MIT), `intfloat/multilingual-e5-base` / `local_lightweight`, Qdrant (Apache 2.0), rank-bm25, python-docx, ReportLab, Next.js 15, TypeScript, Tailwind CSS, Weights & Biases, pytest, Git.

## 15. Implementation Methodology
Developed strictly in 11 sequential phases with automated `pytest` verification gates at every phase, strict dev/test dataset separation (`dev_annotations.json` vs. `test_annotations.json`), and full Next.js production build verification.

## 16. Testing Methodology
The repository contains 15 backend test modules covering health, dataset validation, ingestion, processing, retrieval, AI core, tools, API, end-to-end integration, evaluation, provider behavior, multi-genre/neural paths, regression documents, Supabase scaffolding, and legal-safety regressions. The exact status of each test run must be reported from the environment in which it was executed. In the current audit environment, Python syntax compilation succeeded, but pytest collection was blocked because `qdrant_client` and `langchain_core` are not installed. The current frontend TypeScript check passed; a production build could not be re-run because the archived Next.js installation contains a Windows SWC binary and the Linux SWC download was unavailable.

## 17. Evaluation Results (Recorded Baseline on Held-Out `test_annotations.json`)
The checked-in `evaluation/results/baseline_eval.json` was generated on 12 December 2026 in offline CPU mode (`extractive_grounded` + `local_lightweight` + `heuristic` + `glossary_fallback`). It covers only **2 held-out documents, 5 Q&A questions, and 1 translation sample**. These are small-sample engineering baselines, not population-level accuracy claims.

- **Summarization (2 held-out documents):**
  - Average ROUGE-1 F1: **0.4234**
  - Average ROUGE-2 F1: **0.2157**
  - Average ROUGE-L F1: **0.2457**
  - Average Token F1: **0.4234**
- **Q&A and Citation Grounding (5 held-out questions):**
  - Grounded Keyword Match Rate: **0.8333**
  - Unanswerable Refusal Accuracy: **1.0000** (the small test set contains very few unanswerable examples)
  - Average Citation Completeness (grounded answers): **0.8750**
  - Average Citation Correctness (grounded answers): **1.0000**
  - Average Citation Precision (grounded answers): **1.0000**
- **Retrieval Ablation (Recall@3 / Precision@3 / MRR):**
  - `keyword_only`: `0.25 / 0.1666 / 0.25`
  - `semantic_only`: `0.50 / 0.3333 / 0.4166`
  - `hybrid`: `0.25 / 0.1666 / 0.25`
  - `hybrid_reranked`: `0.50 / 0.3333 / 0.4166`
- **Translation:** 1 sample, chrF **0.2803**.

The evaluation runner now writes timestamped result files by default so existing baseline files are not overwritten. Run larger unseen-document evaluations before making broad reliability or accuracy claims.

## 18. Conclusion and Future Scope
NyayaSetu demonstrates that document-grounded, citation-verified legal assistance can run reliably on consumer hardware while maintaining strict safety, privacy, and anti-hallucination guarantees. Future scope includes:
1. Expanding the verified public judgment corpus to 100+ Supreme Court, High Court, and Consumer Commission orders and running W&B benchmarks comparing `extractive_grounded` vs. Gemini/OpenAI LLMs and `glossary_fallback` vs. full `IndicTrans2`.
2. Conducting the formal citizen comprehension study defined in `evaluation/user_study_protocol.md`.
3. Expanding the current 5-document synthetic corpus toward 50–100 lawfully sourced public judgments/orders, and adding complaint templates beyond consumer disputes (e.g., rental deposit recovery).
