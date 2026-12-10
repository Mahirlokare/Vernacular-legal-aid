# Presentation Slides Outline — Vernacular Legal Aid and Judgment Simplifier

1. **Title Slide:** NyayaSetu — Vernacular Legal Aid & Judgment Simplifier (Team Members, Guide, Final-Year Engineering Project).
2. **Problem Statement:** Why ordinary Indian citizens struggle with court orders, legal notices, and consumer disputes, and why generic AI chatbots hallucinate.
3. **Project Objectives:** Plain-language simplification, regional languages (`EN`, `HI`, `MR`, `TA`), exact citations, deadline extraction, NALSA legal-aid checking, and confirmed complaint drafting.
4. **5-Layer System Architecture:** User (Next.js) -> Processing (PyMuPDF, Tesseract, Chunker, IndicTrans2) -> AI Core (Qdrant Hybrid Retrieval, Reranker, LangChain, Citation Grounder) -> Independent Action Tools -> Safe Citizen Output.
5. **Document Ingestion & Structure-Aware Chunking:** Preserving page numbers, paragraph IDs, bounding boxes, OCR confidence, and legal citations without arbitrary character slicing.
6. **Hybrid Retrieval & Source Isolation:** Separate Qdrant collections (`user_documents` vs. `external_legal_sources`) combining dense vectors + BM25 + legal-reference matching + reranking.
7. **7-Step Citation Grounding & Safety:** Claim decomposition, numeric/entity verification, stripping unsupported claims, refusal on weak evidence, and prompt-injection defenses.
8. **Independent Citizen Action Tools:**
   - 6-category Deadline Extractor + User-Confirmed Reminders
   - Deterministic NALSA / SLSA Section 12 Rules Engine
   - User-Confirmed Consumer Complaint Generator (DOCX/PDF export)
9. **Live Demo Flow:** Home -> PDF Upload -> Structured Summary + Original Toggle -> Hindi Q&A + Source Evidence -> Deadlines -> Legal Aid -> Complaint Draft.
10. **Evaluation & Measured Results:** Held-out test metrics (`Unanswerable refusal = 100%`, `Citation correctness = 1.0`, `ROUGE-1 = 0.3876`) + planned user comprehension study.
11. **Privacy, Security & Disclaimers:** Session isolation, metadata-only logging, user deletion, and 5 mandatory disclaimers.
12. **Conclusion & Future Work:** Full IndicTrans2 benchmarks, all-state SLSA coverage, and citizen user study execution.
