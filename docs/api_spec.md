# API Specification — Vernacular Legal Aid & Judgment Simplifier

**Base URL:** `http://localhost:8000`  
**Interactive OpenAPI Docs:** `GET /docs` and `GET /redoc`

## Authentication & Privacy Isolation
All user-document endpoints require an `X-Session-Token` header obtained from `POST /api/v1/auth/session`. Tokens are HMAC-SHA256 signed and bind every uploaded document, reminder, and complaint draft strictly to its `owner_id`.

---

## Endpoints Summary

| Category | Method & Path | Description |
| :--- | :--- | :--- |
| **Health & Meta** | `GET /api/v1/health` | Service health & configured provider metadata |
| **Health & Meta** | `GET /api/v1/languages` | Supported languages (`en`, `hi`, `mr`, `ta`) |
| **Health & Meta** | `GET /api/v1/privacy/disclosure` | Retention policy & external API disclosure |
| **Auth** | `POST /api/v1/auth/session` | Create signed citizen session token |
| **Documents** | `POST /api/v1/documents/upload` | Upload PDF (`multipart/form-data`), validate, parse/OCR, chunk & index |
| **Documents** | `GET /api/v1/documents` | List documents belonging to the caller |
| **Documents** | `GET /api/v1/documents/{document_id}/status` | Check processing status (`processing`, `ready`, `failed`) |
| **Documents** | `GET /api/v1/documents/{document_id}/summary?language=en` | Generate structured summary with citations & disclaimers |
| **Documents** | `GET /api/v1/documents/{document_id}/paragraphs` | View all extracted original paragraphs (optional `?page=1`) |
| **Documents** | `GET /api/v1/documents/{document_id}/paragraphs/{paragraph_id}` | View a single original cited paragraph |
| **Documents** | `GET /api/v1/documents/{document_id}/export-summary?language=en` | Download summary text file |
| **Documents** | `DELETE /api/v1/documents/{document_id}` | Permanently delete raw PDF, JSON, SQLite record & Qdrant vectors |
| **Q&A** | `POST /api/v1/qa/ask` | Document-first or question-first grounded multilingual Q&A |
| **Deadlines** | `POST /api/v1/deadlines/extract` | Extract & classify dates/deadlines linked to paragraphs |
| **Deadlines** | `POST /api/v1/deadlines/reminders/confirm` | Save reminder ONLY when `confirmed=true` |
| **Deadlines** | `GET /api/v1/deadlines/reminders` | List saved user-confirmed reminders |
| **Legal Aid** | `GET /api/v1/legal-aid/rules` | Inspect verified NALSA / SLSA rules JSON |
| **Legal Aid** | `POST /api/v1/legal-aid/check` | Preliminary NALSA/SLSA eligibility check |
| **Complaints** | `GET /api/v1/complaints/templates` | List verified complaint templates |
| **Complaints** | `POST /api/v1/complaints/extract-facts` | Extract unconfirmed candidate facts from uploaded document |
| **Complaints** | `POST /api/v1/complaints/generate` | Generate preliminary draft from confirmed facts |
| **Complaints** | `PUT /api/v1/complaints/{draft_id}` | Save user edits to an existing draft |
| **Complaints** | `GET /api/v1/complaints/{draft_id}/export?format=docx\|pdf` | Export complaint draft as DOCX or PDF |

---

## Example Requests & Responses

### 1. Create Session
```json
POST /api/v1/auth/session
Response 200:
{
  "owner_id": "usr_a1b2c3d4e5f6a7b8",
  "session_token": "usr_a1b2c3d4e5f6a7b8.9f8e7d6c5b4a3210...",
  "token_header": "X-Session-Token"
}
```

### 2. Ask a Question (`POST /api/v1/qa/ask`)
```json
Request:
{
  "question": "What did the court order the opposite party to pay?",
  "document_id": "doc_1234567890ab",
  "language": "en",
  "include_external_sources": true
}

Response 200:
{
  "question": "What did the court order the opposite party to pay?",
  "document_id": "doc_1234567890ab",
  "language": "en",
  "answer": "The Opposite Party is directed to refund Rs. 42,500/- with 9% per annum interest...",
  "insufficient_evidence": false,
  "citations": [
    {
      "citation_id": "cit_1_p_2_005",
      "source_document": "doc_1234567890ab",
      "page_number": 2,
      "paragraph_id": "p_2_005",
      "original_source_text": "...",
      "source_type": "user_document"
    }
  ]
}
```

### 3. Check Legal-Aid Eligibility (`POST /api/v1/legal-aid/check`)
```json
Request:
{
  "state_or_ut": "Delhi",
  "court_forum": "high_court_or_district",
  "eligibility_category": "none",
  "annual_income_inr": 250000,
  "language": "en"
}

Response 200:
{
  "outcome": "appears_to_meet_criteria",
  "authority_name": "Delhi State Legal Services Authority (DSLSA)",
  "applicable_rule": "Section 12(h) — Delhi SLSA Ceiling",
  "helpline": "15100"
}
```
