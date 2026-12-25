# NyayaSetu — Vernacular Legal Aid & Judgment Simplifier

An explainable, document-grounded, multilingual legal assistance web application for Indian citizens. Built with **FastAPI**, **Next.js**, **LangChain**, **PyMuPDF**, **Tesseract OCR**, **Qdrant**, **Supabase**, and **AI4Bharat IndicTrans2**.

- **Live Website (Cloudflare Workers):** https://nyayasetu.mahirlokare.workers.dev
- **GitHub Repository:** https://github.com/Mahirlokare/Vernacular-legal-aid
- **Live Supabase Cloud Project:** https://pncwerdrufjypcypwhft.supabase.co

> **Disclaimer:** NyayaSetu provides general informational assistance only. AI-generated simplifications and translations may contain errors. It is not a substitute for a qualified lawyer. Always verify deadlines and procedures independently, or contact **NALSA Helpline 15100** (`https://nalsa.gov.in`).

---

## Key Features
- **PDF Parsing & Scanned OCR:** Validates uploads, extracts text with page/paragraph/bounding-box metadata via PyMuPDF, and applies OCR to scanned pages (RapidOCR from `requirements-ml.txt`, or a Tesseract binary).
- **Legal Structure Detection & Structure-Aware Chunking:** Identifies Indian legal sections (`Facts`, `Issues`, `Arguments`, `Relevant Laws`, `Court Reasoning`, `Final Order`, `Important Dates`) without inventing missing sections.
- **Local-first summaries:** The summary is built locally from source paragraphs. With `LLM_PROVIDER=gemini`, Gemini reviews it and only locally validated suggestions are applied; final-order text is never rewritten and Groq is never used.
- **Multilingual Support (`en`, `hi`, `mr`, `ta`):** Translates citizen questions and explanations while protecting names, dates, currency values, and statutory references, and keeping original English text accessible.
- **Hybrid Retrieval & Reranking:** Separates `user_documents` from `external_legal_sources` (India Code & NALSA) in Qdrant, combining dense vectors, BM25 keyword search, legal-reference matching, and reranking.
- **7-Step Citation Grounding:** Verifies every factual claim against retrieved passages, strips unsupported claims, and refuses cleanly when evidence is insufficient.
- **Independent Action Tools:**
  - **Deadline Extractor:** Distinguishes past dates, future hearings, explicit deadlines, and event-dependent periods with user-confirmed local reminders.
  - **NALSA / SLSA Legal-Aid Checker:** Deterministic Section 12 & 13(1) rules engine. Income ceilings are a local dataset that must be re-verified with the relevant Legal Services Authority.
  - **Consumer Complaint Draft Generator:** Two-step user-confirmed Section 35 CPA 2019 (e-Jagriti) template with DOCX and PDF export.
- **Privacy & Security Safeguards:** Session-isolated documents (`X-Session-Token`), metadata-only safe request logging, prompt-injection sanitization, and instant full deletion.

## Known Limitations
- Hindi/Marathi questions and translations need a translation provider (`TRANSLATION_PROVIDER=llm` with a key, or a local model). Offline mode shows English or refuses.
- A translation that loses a number, date or section is discarded and English is shown.
- Citation checks are rule-based. They catch changed numbers, many payer swaps and dropped negations, not every change of meaning.
- If the backend is unreachable, the web app falls back to a simpler in-browser engine that does not apply the backend checks. Browser-extracted text, reminders and local drafts stay in this browser, are treated as expired after 24 hours and purged on the next workspace access, and are not uploaded to the backend.
- The FastAPI backend stores data in SQLite and Qdrant. `STORAGE_BACKEND=supabase` is not wired into it.
- PDF export of complaint drafts does not shape Devanagari script reliably; use DOCX for Hindi or Marathi.

---

## Project Structure
```text
vernacular-legal-aid/
├── backend/              # FastAPI API, ingestion, chunking, retrieval, AI core, tools, pytest suite
├── frontend/             # Next.js 15 + TypeScript + Tailwind citizen-facing web UI (8 screens)
├── data/                 # Verified external legal JSONs, sample PDFs, manifest.csv, dev/test annotations
├── supabase/             # Supabase Postgres+pgvector migrations, seed.sql, and Deno Edge Functions
├── evaluation/           # Held-out scientific evaluation (ROUGE, citation precision, retrieval MRR, chrF, W&B)
├── scripts/              # Sample PDF generator, lawful downloader, Qdrant indexers
└── docs/                 # Architecture, API spec, dataset/annotation guides, privacy, deployment, final report
```

---

## Quick Start (Local CPU Development)

### 1. Prerequisites
- Python **3.12+**
- Node.js **20+** & npm
- Optional: **Tesseract OCR** binary (needed only for scanned image PDFs)

### 2. Configure Environment
```powershell
Copy-Item .env.example .env
```
By default `.env.example` runs in **offline CPU-friendly mode** (`LLM_PROVIDER=extractive_grounded`, `EMBEDDING_PROVIDER=local_lightweight`, `TRANSLATION_PROVIDER=glossary_fallback`, `QDRANT_MODE=local`). Set `GEMINI_API_KEY` or `OPENAI_API_KEY` (and `LLM_PROVIDER=gemini` or `openai`) to use a live LLM, and install `backend/requirements-ml.txt` to enable local `IndicTrans2` and `multilingual-e5-base`.

### 3. Install Backend & Index Verified Legal Sources
```powershell
python -m venv backend\.venv
backend\.venv\Scripts\python.exe -m pip install -r backend\requirements.txt
backend\.venv\Scripts\python.exe scripts\index_external_sources.py
```

### 4. Install & Build Frontend
```powershell
cd frontend
npm install
npm run build
cd ..
```

### 5. Run Backend and Frontend Simultaneously
**Terminal 1 (FastAPI Backend on port 8000):**
```powershell
cd backend
.\.venv\Scripts\python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 8000 --reload
```
**Terminal 2 (Next.js Frontend on port 3000):**
```powershell
cd frontend
npm run dev
```
Open `http://localhost:3000` in your browser (API docs at `http://localhost:8000/docs`).

---

## Running Tests & Scientific Evaluation
```powershell
# Run full backend unit, API, E2E, and evaluation tests
backend\.venv\Scripts\pytest.exe backend\tests -v

# Run held-out evaluation benchmark (writes a timestamped file; existing baselines are preserved)
backend\.venv\Scripts\python.exe evaluation\run_evaluation.py
```

---

## Documentation Index
- [System Architecture](docs/architecture.md)
- [API Specification](docs/api_spec.md)
- [Dataset Plan & Verified Sources](docs/dataset_plan.md)
- [Annotation Guide & Leakage Prevention](docs/annotation_guide.md)
- [Privacy, Security & Safeguards](docs/privacy_and_safeguards.md)
- **Deployment Guide (Local + Supabase Cloud)** — [deployment_guide.md](docs/deployment_guide.md)
  - Live Supabase Project: `https://pncwerdrufjypcypwhft.supabase.co` (Postgres + `pgvector` + RLS + Storage + 3 Edge Functions)
- [Final Project Report](docs/final_project_report.md)
- [Demo Workflow](docs/demo_workflow.md) & [Presentation Slides](docs/presentation_slides.md)
- [10-Week Team Schedule](docs/development_schedule.md)
