# Data Licensing, Terms of Use & Privacy Notes

## 1. Public Legal Documents & External Sources
- **Indian Government & Court Portals (`sci.gov.in`, `judgments.ecourts.gov.in`, `indiacode.nic.in`, `nalsa.gov.in`, `e-jagriti.gov.in`):** Publicly accessible judicial orders, statutes, and citizen legal-aid guidelines published for public access. Users and researchers must respect each portal's Terms of Use and `robots.txt` policies.
- **Synthetic Test Fixtures:** Sample PDFs generated locally in `data/raw/` for offline automated testing are clearly tagged `synthetic_test_fixture` in `data/manifest.csv` and contain fictional party names and synthetic dispute facts.

## 2. Software & Model Licenses
- **PyMuPDF (`fitz`):** Licensed under **GNU AGPLv3**. Suitable for academic/open-source research and evaluation. Any closed-source commercial SaaS deployment requires a commercial license from Artifex Software.
- **AI4Bharat IndicTrans2 (`dist-200M` / `1B`), `intfloat/multilingual-e5-base`, `BAAI/bge-m3`:** Licensed under **MIT License**.
- **Qdrant & Tesseract OCR:** Licensed under **Apache 2.0**.

## 3. Citizen Uploaded Document Privacy
- **Minimal Collection:** Only the uploaded file, derived text chunks, and user-confirmed reminders/drafts are stored for the active session.
- **Owner Isolation:** Every uploaded document is bound to an authenticated `owner_id` (signed session token) and verified on every read, Q&A, export, and delete endpoint.
- **No Sensitive Logging:** Request logs record HTTP method, route path, status code, and latency only — never uploaded PDF contents, extracted paragraphs, or user questions.
- **User-Initiated Deletion:** Deleting a document immediately removes the raw PDF, processed JSON, SQLite metadata, and Qdrant vectors for that `document_id`.
- **External API Disclosure:** If the administrator configures `LLM_PROVIDER=gemini` or `openai`, retrieved text passages are sent to that external provider API subject to the provider's retention terms; the UI explicitly notifies citizens before submission.
