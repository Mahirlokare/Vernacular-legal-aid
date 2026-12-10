# 10-Week Development Schedule (2-Member Team)

| Week | Milestone | Member A Ownership | Member B Ownership | Shared Verification Gate |
| :--- | :--- | :--- | :--- | :--- |
| **Week 1** | Setup & Architecture | Python venv, FastAPI skeleton, `.env.example`, Qdrant config | Next.js + Tailwind scaffold, GitHub repo setup, Mermaid architecture | Both servers start; `test_health.py` passes |
| **Week 2** | Dataset & Legal Sources | Official judgment/India Code verification, `manifest.csv` | NALSA/SLSA rules JSON, Consumer template JSON, `annotation_guide.md` | `test_dataset.py` passes (zero dev/test leakage) |
| **Week 3** | PDF Parsing & OCR | PyMuPDF extractor, file validation, raw vs. JSON storage | Tesseract OCR fallback, rule+layout legal structure detector | `test_ingestion.py` passes (digital, scanned, corrupt, headingless) |
| **Week 4** | Chunking & Translation | Structure-aware chunker, SHA-256 IDs, citation/date metadata | Language registry (`en/hi/mr/ta`), IndicTrans2 & entity protection | `test_processing.py` passes |
| **Week 5** | Hybrid Retrieval | Qdrant isolated collections, embedding providers | BM25 + legal-ref RRF fusion, cross-reranker, indexing script | `test_retrieval.py` passes |
| **Week 6** | AI Core & Grounding | Hierarchical summarizer, LangChain prompt router | 7-step citation-grounding verifier, refusal logic, Q&A engine | `test_ai_core.py` passes |
| **Week 7** | Action Tools | Deadline extractor, reminder confirmation, complaint DOCX/PDF export | Deterministic NALSA/SLSA rules engine & unit tests | `test_tools.py` passes |
| **Week 8** | Full Backend & Frontend | SQLite, HMAC auth, safe logging, all FastAPI v1 routes | Next.js 8 screens, `DisclaimerBanner`, `CitationCard`, API client | `test_api.py` passes & `npm run build` succeeds |
| **Week 9** | Integration & Safeguards | All 10 Part 15 E2E tests + prompt-injection tests | Live HTTP integration testing, `privacy_and_safeguards.md` | `test_e2e_integration.py` passes (12/12) |
| **Week 10** | Evaluation & Final Docs | Held-out evaluation script, W&B tracking, `final_project_report.md` | User study protocol, `deployment_guide.md`, slides, demo rehearsal | All pytest suites pass; final report & demo ready |
