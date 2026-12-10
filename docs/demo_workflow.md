# Live Demo Workflow Script

1. **Start Services (2 Terminals):**
   - Backend: `cd backend; .\.venv\Scripts\python.exe -m uvicorn app.main:app --port 8000`
   - Frontend: `cd frontend; npm run dev`
2. **Home Screen (`http://localhost:3000`):** Show project purpose, privacy notice, mandatory disclaimers, and language selector (`English`, `हिन्दी`, `मराठी`, `தமிழ்`).
3. **Question-First Guard:** Type `"What did the court decide in this document?"` on Home -> lands on `/qa` and prompts user to upload their document rather than guessing.
4. **Upload Judgment (`/upload`):** Upload `data/raw/sample_consumer_judgment.pdf`. Show validation, page count (`2`), and `ready` status.
5. **Structured Summary (`/documents/<id>/summary`):** Show extracted sections (`Document Identification`, `Facts`, `Relevant Laws`, `Court Reasoning`, `Final Order`, `Practical Meaning`). Switch global language to **Hindi (`हिन्दी`)** and toggle **Original English Text** to verify preservation of `Rs. 42,500/-` and `15 December 2026`.
6. **Multilingual Q&A & Source Evidence (`/qa` & `/documents/<id>/evidence`):**
   - Ask `"What did the court order Zenith Electronics to pay?"` -> show grounded answer + clickable citation (`Page 2 · p_2_005`) -> click **Open in Evidence View** to highlight the exact paragraph.
   - Ask an unanswerable question (`"What was the serial number of the compressor motor?"`) -> show honest refusal message.
7. **Deadline Extractor (`/deadlines`):** Extract dates, highlight distinction between `past_date` (`10 March 2026`), `explicit_deadline` (`15 December 2026`), and `future_hearing_date` (`12 January 2027`). Confirm a reminder explicitly.
8. **Legal-Aid Checker (`/legal-aid`):** Test both a categorical exemption (`Maharashtra` + `woman`) and an income-based check (`Delhi` + `250000`), showing official `nalsa.gov.in` links and Helpline `15100`.
9. **Complaint Draft (`/complaints`):** Click **Suggest Facts from Document**, review missing fields, check the confirmation box, generate preliminary draft, edit text, and export `.docx` / `.pdf`.
10. **Privacy Deletion (`/upload`):** Click **Delete** to purge the PDF, JSON, SQLite record, and Qdrant vectors.
