"""Phase 8 API tests covering all FastAPI routes, owner isolation, validation, and safe logging."""

from __future__ import annotations

import logging
from pathlib import Path

from fastapi.testclient import TestClient

from app.main import app

PROJECT_ROOT = Path(__file__).resolve().parents[2]
RAW_DIR = PROJECT_ROOT / "data" / "raw"

client = TestClient(app)


def _new_headers() -> dict[str, str]:
    resp = client.post("/api/v1/auth/session")
    assert resp.status_code == 200
    token = resp.json()["session_token"]
    return {"X-Session-Token": token}


def test_full_api_routes_and_privacy_isolation(caplog) -> None:
    caplog.set_level(logging.INFO, logger="vernacular_legal_aid.access")

    # Health, languages, privacy disclosure
    assert client.get("/api/v1/health").status_code == 200
    langs = client.get("/api/v1/languages").json()
    assert {l["code"] for l in langs} == {"en", "hi", "mr", "ta"}
    assert client.get("/api/v1/privacy/disclosure").status_code == 200

    # Unauthenticated upload blocked
    pdf_bytes = (RAW_DIR / "sample_consumer_judgment.pdf").read_bytes()
    unauth = client.post(
        "/api/v1/documents/upload",
        files={"file": ("sample.pdf", pdf_bytes, "application/pdf")},
    )
    assert unauth.status_code == 401

    user1 = _new_headers()
    user2 = _new_headers()

    # Reject non-PDF upload
    bad = client.post(
        "/api/v1/documents/upload",
        headers=user1,
        files={"file": ("notes.txt", b"hello world", "text/plain")},
    )
    assert bad.status_code == 400

    # Valid upload
    up = client.post(
        "/api/v1/documents/upload",
        headers=user1,
        files={"file": ("sample_consumer_judgment.pdf", pdf_bytes, "application/pdf")},
    )
    assert up.status_code == 201
    doc_id = up.json()["document_id"]
    assert up.json()["status"] == "ready"

    # Owner list & status
    assert any(d["document_id"] == doc_id for d in client.get("/api/v1/documents", headers=user1).json())
    assert client.get(f"/api/v1/documents/{doc_id}/status", headers=user1).json()["status"] == "ready"

    # Cross-owner isolation (user2 forbidden)
    assert client.get(f"/api/v1/documents/{doc_id}/status", headers=user2).status_code == 403
    assert client.get(f"/api/v1/documents/{doc_id}/summary", headers=user2).status_code == 403
    assert client.post(
        "/api/v1/qa/ask",
        headers=user2,
        json={"question": "What did the court order?", "document_id": doc_id, "language": "en"},
    ).status_code == 403

    # Summary & export & paragraphs
    summary = client.get(f"/api/v1/documents/{doc_id}/summary?language=en", headers=user1)
    assert summary.status_code == 200
    assert len(summary.json()["sections"]) >= 4

    # Unsupported language blocked with 400
    assert client.get(f"/api/v1/documents/{doc_id}/summary?language=fr", headers=user1).status_code == 400

    paras = client.get(f"/api/v1/documents/{doc_id}/paragraphs", headers=user1).json()
    assert len(paras) >= 5
    first_pid = paras[0]["paragraph_id"]
    assert client.get(f"/api/v1/documents/{doc_id}/paragraphs/{first_pid}", headers=user1).status_code == 200

    exp_sum = client.get(f"/api/v1/documents/{doc_id}/export-summary?language=en", headers=user1)
    assert exp_sum.status_code == 200
    assert "STRUCTURED SUMMARY" in exp_sum.text

    # Q&A
    qa_resp = client.post(
        "/api/v1/qa/ask",
        headers=user1,
        json={"question": "What did the court order Zenith Electronics to refund?", "document_id": doc_id, "language": "en"},
    )
    assert qa_resp.status_code == 200
    assert "42,500" in qa_resp.json()["answer"]

    # Deadlines + unconfirmed reminder blocked + confirmed saved
    dl = client.post("/api/v1/deadlines/extract", headers=user1, json={"document_id": doc_id})
    assert dl.status_code == 200
    assert len(dl.json()["items"]) >= 2

    unconfirmed_rem = client.post(
        "/api/v1/deadlines/reminders/confirm",
        headers=user1,
        json={
            "document_id": doc_id,
            "title": "Compliance deadline",
            "reminder_date": "2026-12-15",
            "confirmed": False,
        },
    )
    assert unconfirmed_rem.status_code == 400

    confirmed_rem = client.post(
        "/api/v1/deadlines/reminders/confirm",
        headers=user1,
        json={
            "document_id": doc_id,
            "title": "Compliance deadline",
            "reminder_date": "2026-12-15",
            "confirmed": True,
        },
    )
    assert confirmed_rem.status_code == 201
    assert len(client.get(f"/api/v1/deadlines/reminders?document_id={doc_id}", headers=user1).json()) >= 1

    # Legal aid rules + check
    assert client.get("/api/v1/legal-aid/rules").status_code == 200
    aid = client.post(
        "/api/v1/legal-aid/check",
        json={"state_or_ut": "Delhi", "eligibility_category": "none", "annual_income_inr": 250000, "language": "en"},
    )
    assert aid.status_code == 200
    assert aid.json()["outcome"] == "appears_to_meet_criteria"

    # Complaints workflow: templates -> extract-facts -> generate -> update -> export
    assert client.get("/api/v1/complaints/templates").status_code == 200
    facts = client.post("/api/v1/complaints/extract-facts", headers=user1, json={"document_id": doc_id})
    assert facts.status_code == 200
    assert facts.json()["suggested_fields"]["amount_paid_inr"] == "42,500"

    draft_resp = client.post(
        "/api/v1/complaints/generate",
        headers=user1,
        json={
            "document_id": doc_id,
            "confirmed_by_user": True,
            "confirmed_fields": {
                "district_or_state_name": "Pune",
                "complainant_name": "Ramesh Kulkarni",
                "opposite_party_name": "Zenith Electronics Pvt. Ltd.",
                "product_or_service": "Zenith Inverter Refrigerator",
                "amount_paid_inr": "42,500",
            },
        },
    )
    assert draft_resp.status_code == 201
    draft_id = draft_resp.json()["draft_id"]

    upd = client.put(
        f"/api/v1/complaints/{draft_id}",
        headers=user1,
        json={"draft_text": draft_resp.json()["draft_text"] + "\nAdditional user note."},
    )
    assert upd.status_code == 200

    assert client.get(f"/api/v1/complaints/{draft_id}/export?format=docx", headers=user1).content[:2] == b"PK"
    assert client.get(f"/api/v1/complaints/{draft_id}/export?format=pdf", headers=user1).content.startswith(b"%PDF-")

    # Safe logging check: must NOT contain sensitive PDF text
    joined_logs = "\n".join(r.message for r in caplog.records)
    assert "INV-88421" not in joined_logs
    assert "Zenith Inverter Refrigerator" not in joined_logs

    # Delete document cleanly
    del_resp = client.delete(f"/api/v1/documents/{doc_id}", headers=user1)
    assert del_resp.status_code == 200
    assert del_resp.json()["deleted"] is True
    assert client.get(f"/api/v1/documents/{doc_id}/status", headers=user1).status_code == 404
