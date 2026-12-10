# System Architecture — Vernacular Legal Aid and Judgment Simplifier

## 1. Five-Layer Architecture Diagram

```mermaid
flowchart TD
    subgraph L1["Layer 1: User Interface (Next.js)"]
        U_Up["Document Upload & Validation"]
        U_Lang["Language Selector (EN, HI, MR, TA)"]
        U_QA["Q&A & Structured Summary Views"]
        U_Ev["Original Source & Citation Viewer"]
        U_Act["Action Tool UIs (Deadlines / Legal Aid / Drafts)"]
    end

    subgraph API["FastAPI Backend Gateway (Auth, Rate Limit, Safe Logging)"]
        GW["REST API + Async Job Status"]
    end

    subgraph L2["Layer 2: Document Processing & Translation"]
        P_PDF["A. PDF Parser (PyMuPDF) + Scanned Page OCR (Tesseract)"]
        P_Struct["B. Legal-Structure Detector & Structure-Aware Chunker"]
        P_Trans["C. Translation Layer (IndicTrans2, Original Text Preserved)"]
    end

    subgraph L3["Layer 3: AI Core (LangChain Orchestration)"]
        AI_Ret["A. Hybrid Retriever (Qdrant Dense + BM25 + Legal Ref) & Reranker"]
        AI_LLM["B. Evidence-Grounded Summarizer & Q&A LLM"]
        AI_Cite["C. Citation-Grounding & Claim Verification Checker"]
    end

    subgraph Store["Isolated Data Stores"]
        S_Raw["Original Document Storage (User-Scoped)"]
        S_QDoc["Qdrant: user_documents Collection"]
        S_QExt["Qdrant: external_legal_sources Collection"]
        S_Meta["SQLite: Sessions, Status, Reminders, Drafts"]
    end

    subgraph L4["Layer 4: Independent Action Tools"]
        T_Dead["A. Deadline Extractor & User-Confirmed Reminders"]
        T_Comp["B. Template-Based Complaint Draft Generator"]
        T_Aid["C. NALSA / SLSA Rules-Based Legal-Aid Checker"]
    end

    subgraph L5["Layer 5: Citizen-Safe Output Assembly"]
        O_Fmt["Plain-Language Answer + Structured Summary"]
        O_Cit["Verified Citations (Page, Para ID, Original Text)"]
        O_Safe["Disclaimers + NALSA Referral + Export (PDF/DOCX)"]
    end

    L1 <--> GW
    GW --> P_PDF
    P_PDF --> S_Raw
    P_PDF --> P_Struct
    P_Struct --> S_QDoc

    GW --> P_Trans
    P_Trans <--> AI_Ret
    S_QDoc --> AI_Ret
    S_QExt --> AI_Ret
    AI_Ret --> AI_LLM
    AI_LLM --> AI_Cite

    GW -. "On-demand only" .-> T_Dead
    GW -. "On-demand only" .-> T_Comp
    GW -. "On-demand only" .-> T_Aid
    P_Struct -.-> T_Dead
    P_Struct -.-> T_Comp
    S_QExt -.-> T_Aid
    T_Dead --> S_Meta

    AI_Cite --> O_Fmt
    AI_Cite --> O_Cit
    T_Dead -.-> O_Fmt
    T_Comp -.-> O_Safe
    T_Aid -.-> O_Safe
    O_Fmt --> P_Trans
    P_Trans --> O_Safe
    O_Cit --> O_Safe
    O_Safe --> GW
```

## 2. End-to-End Regional-Language Judgment Q&A Workflow

```mermaid
sequenceDiagram
    actor Citizen as User (Regional Language)
    participant UI as Next.js Frontend
    participant API as FastAPI Backend
    participant Proc as PDF/OCR & Legal Chunker
    participant Trans as Translation Layer
    participant Ret as Hybrid Retriever & Reranker
    participant LLM as Q&A LLM & Citation Grounder
    participant Tools as Action Tools (Optional)

    Citizen->>UI: 1. Upload court judgment PDF & select language
    UI->>API: POST /api/v1/documents/upload
    API->>Proc: Validate, parse text (PyMuPDF) or OCR (Tesseract), detect structure & chunk
    Proc-->>API: Store original PDF + index chunks in Qdrant (owner-scoped)
    API-->>UI: Document ID & status = ready

    Citizen->>UI: 2. Ask question in regional language
    UI->>API: POST /api/v1/qa/ask (doc_id, question, target_lang)
    API->>Trans: Detect language & translate question to English
    Trans-->>API: English query (preserving names, dates, section numbers)

    API->>Ret: Hybrid search (Qdrant dense + BM25 + legal refs) + Reranker
    Ret-->>API: Ranked evidence passages (page_no, para_id, source_type)

    API->>LLM: Generate grounded answer strictly from retrieved passages
    LLM->>LLM: Extract claims -> verify against passages -> remove unsupported claims
    alt Insufficient evidence
        LLM-->>API: Exact refusal message
    else Verified claims
        LLM-->>API: Verified answer + exact verbatim citations
    end

    opt User explicitly invokes action tool
        API->>Tools: Deadline Extractor / Legal-Aid Rules / Complaint Draft
        Tools-->>API: Structured, source-linked output
    end

    API->>Trans: Translate plain-language answer to target regional language
    Trans-->>API: Translated answer (original legal citations kept verbatim)
    API-->>UI: Final response + source citations + legal disclaimer
```

## 3. Technology Stack, Licensing, Cost & Hardware Notes

| Component | Technology | License | Execution Mode | CPU / RAM / GPU Notes |
| :--- | :--- | :--- | :--- | :--- |
| Language | Python 3.12 | PSF | Local | Minimal footprint |
| Orchestration | LangChain (`langchain-core`) | MIT | Local | Single orchestration framework |
| PDF Extraction | PyMuPDF (`fitz`) | **GNU AGPLv3** | Local CPU | Free for academic/open-source use; closed-source commercial SaaS requires an Artifex commercial license |
| OCR | Tesseract OCR (`pytesseract`) | Apache 2.0 | Local CPU | Requires host Tesseract binary installed |
| Translation | AI4Bharat IndicTrans2 (`dist-200M`) | **MIT** | Local CPU / HF | 1B models need 6-8 GB GPU VRAM; 200M distilled models run on CPU (~2-4 GB RAM); offline `glossary_fallback` runs without weights |
| LLM | Pluggable (Gemini API / OpenAI-compatible / Ollama / Offline extractive) | API / Apache / MIT | External API or Local | CPU-only laptops should use API keys or quantized local models; external API usage requires user privacy disclosure |
| Embeddings | `intfloat/multilingual-e5-base` (768d) or `BAAI/bge-m3` (1024d) | **MIT** | Local CPU | E5-base needs ~2-3 GB RAM on CPU; BGE-M3 needs ~4-6 GB RAM; `local_lightweight` runs in <50 MB RAM for tests |
| Vector DB | Qdrant (`qdrant-client`) | **Apache 2.0** | Local disk or Docker | Local persistent disk mode works with zero Docker overhead |
| Backend | FastAPI + Pydantic v2 + Uvicorn | MIT | Local | Async REST API with OpenAPI docs |
| Frontend | Next.js + TypeScript + Tailwind CSS | MIT | Local | Citizen-facing multi-screen web UI |
| Eval Tracking | Weights & Biases (`wandb`) | MIT client | Cloud free tier / Offline | Defaults to `WANDB_MODE=offline` |
| Testing | `pytest` | MIT | Local | Automated unit, integration & E2E gates |
