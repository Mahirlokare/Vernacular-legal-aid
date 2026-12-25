# Deployment Guide — Vernacular Legal Aid & Judgment Simplifier

## 1. Hardware, Memory & API Requirements

| Mode | CPU / RAM | GPU | External APIs |
| :--- | :--- | :--- | :--- |
| **Offline / CPU Development Mode (Default)** | 4-core CPU, 4–8 GB RAM | Not required | None (`extractive_grounded` + `local_lightweight` + `glossary_fallback`) |
| **API-Assisted Production Mode (Recommended on CPU Hosts)** | 4-core CPU, 8 GB RAM | Not required | `GEMINI_API_KEY`; Groq is reserved for controlled Q&A fallback |
| **Full Local Neural ML Mode (`requirements-ml.txt`)** | 8+ core CPU, 16 GB RAM | Optional 6–8 GB VRAM for IndicTrans2 1B; CPU works with `dist-200M` + `multilingual-e5-base` | None (or HF Hub for initial weight download) |

### Host Software Prerequisites
- Python **3.12+**
- Node.js **20+** & npm
- **Tesseract OCR** (required only for scanned image PDFs):
  - Windows: Download installer from UB Mannheim / Tesseract OCR and add `C:\Program Files\Tesseract-OCR\tesseract.exe` to `TESSERACT_CMD` in `.env` (or system `PATH`).
  - Ubuntu/Debian: `sudo apt-get install tesseract-ocr`
- Optional: Docker & Docker Compose (only needed if running Qdrant as a separate service instead of local persistent disk mode).

---

## 2. Local Deployment (Recommended First)

### Step A: Configure Environment
```powershell
Copy-Item .env.example .env
# Edit .env to set APP_SECRET_KEY and optional LLM_PROVIDER / GEMINI_API_KEY / TESSERACT_CMD
```

### Step B: Backend Setup & Index Verified Legal Sources
```powershell
python -m venv backend\.venv
backend\.venv\Scripts\python.exe -m pip install -r backend\requirements.txt
backend\.venv\Scripts\python.exe scripts\index_external_sources.py
```

### Step C: Frontend Setup
```powershell
cd frontend
npm install
npm run build
cd ..
```

### Step D: Run Backend & Frontend Simultaneously
Open **Terminal 1 (FastAPI Backend)**:
```powershell
cd backend
.\.venv\Scripts\python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 8000 --reload
```
Open **Terminal 2 (Next.js Frontend)**:
```powershell
cd frontend
npm run dev
```
- Citizen Web App: `http://localhost:3000`
- Backend OpenAPI Docs: `http://localhost:8000/docs`

### Optional: Full Neural ML Mode
To enable local `intfloat/multilingual-e5-base`, `cross-encoder/ms-marco-MiniLM-L-6-v2`, `ai4bharat/indictrans2-*-dist-200M`, BERTScore, and W&B syncing:
```powershell
backend\.venv\Scripts\python.exe -m pip install -r backend\requirements-ml.txt
```
Then update `.env`:
```env
EMBEDDING_PROVIDER=sentence_transformers
RERANKER_PROVIDER=cross_encoder
TRANSLATION_PROVIDER=indictrans2
```

---

## 3. Live Cloud Deployments (Cloudflare Workers + Supabase)

- **Live Frontend Web App (Cloudflare Workers Static Assets):** https://nyayasetu.mahirlokare.workers.dev
- **GitHub Repository:** https://github.com/Mahirlokare/Vernacular-legal-aid
- **Supabase API URL:** `https://pncwerdrufjypcypwhft.supabase.co` (`ap-south-1`, Mumbai)
- **Dashboard:** `https://supabase.com/dashboard/project/pncwerdrufjypcypwhft`
- **Tables (RLS Enabled):** `public.documents`, `public.document_chunks` (`vector(768)` + `tsvector`), `public.external_legal_sources` (7 seeded India Code provisions), `public.nalsa_rules`, `public.reminders`, `public.complaint_drafts`
- **Private Storage Bucket:** `legal-documents` (PDF only, 15 MB limit, owner-scoped RLS)
- **Live Edge Functions:**
  - `https://pncwerdrufjypcypwhft.supabase.co/functions/v1/legal-aid-check`
  - `https://pncwerdrufjypcypwhft.supabase.co/functions/v1/external-sources-search`
  - `https://pncwerdrufjypcypwhft.supabase.co/functions/v1/complaint-draft` (JWT-protected)

Note: the FastAPI backend does not yet read `STORAGE_BACKEND`; it always uses SQLite and local/remote Qdrant. The settings below are for a future cloud adapter. To prepare them, copy `.env.example` to `.env`, set `STORAGE_BACKEND=supabase`, `SUPABASE_URL=https://pncwerdrufjypcypwhft.supabase.co`, and add your `SUPABASE_SERVICE_ROLE_KEY` from the Supabase Dashboard (never put `service_role` in `frontend/`).

---

## 4. Cloud Deployment Options & Realistic Limits

> **Important:** Do not assume a free-tier serverless platform (512 MB–1 GB RAM) can run PyTorch, IndicTrans2, BGE-M3, and heavy OCR pipelines in one container.

1. **Frontend (`Next.js`):** Deploy on **Vercel** (`NEXT_PUBLIC_API_BASE_URL=https://api.yourdomain.com`).
2. **Backend (`FastAPI` + `PyMuPDF` + `Tesseract`):** Deploy via Docker (`docker-compose.yml` or container platform such as **Railway**, **Render**, or **Fly.io** with >= 2 GB RAM for API-LLM mode, or a **GCP/AWS VM** with >= 8–16 GB RAM if self-hosting neural translation/embeddings).
3. **Vector Database (`Qdrant`):** Use **Qdrant Cloud** (`QDRANT_MODE=remote`, `QDRANT_URL`, `QDRANT_API_KEY`) or self-hosted Qdrant container with persistent volume.
4. **Document Storage:** Attach persistent encrypted volume (or private object storage with strict `DATA_RETENTION_HOURS` auto-purge).
5. **PyMuPDF Licensing Note:** PyMuPDF is licensed under **GNU AGPLv3**. Academic/open-source deployments comply by keeping source code open under AGPLv3; closed-source commercial SaaS requires a commercial license from Artifex Software.
