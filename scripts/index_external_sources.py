"""Index verified India Code provisions and NALSA guidelines into Qdrant external_legal_sources."""

from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Optional

PROJECT_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT_ROOT / "backend"))

from app.retrieval.qdrant_store import QdrantStore  # noqa: E402


def index_external_sources(store: Optional[QdrantStore] = None) -> int:
    qstore = store or QdrantStore()
    ext_dir = PROJECT_ROOT / "data" / "external_sources"
    records = []

    india_code_path = ext_dir / "india_code_provisions.json"
    if india_code_path.exists():
        provisions = json.loads(india_code_path.read_text(encoding="utf-8"))
        for item in provisions:
            records.append(
                {
                    "document_id": item["provision_id"],
                    "chunk_id": item["provision_id"],
                    "page_number": 1,
                    "paragraph_id": item["section_number"],
                    "section_heading": f"{item['act_name']} - {item['section_number']} ({item['section_title']})",
                    "section_type": "relevant_laws",
                    "original_text": (
                        f"{item['act_name']}, {item['section_number']} ({item['section_title']}): "
                        f"{item['section_text']} [{item.get('amendment_info', '')}]"
                    ).strip(),
                    "document_type": "statute",
                    "source_url": item["source_url"],
                    "language": "en",
                    "legal_citations": [f"{item['section_number']} of {item['act_name']}"],
                }
            )

    nalsa_path = ext_dir / "nalsa_eligibility_rules.json"
    if nalsa_path.exists():
        nalsa = json.loads(nalsa_path.read_text(encoding="utf-8"))
        categories = "; ".join(f"{c['section']}: {c['label']}" for c in nalsa.get("categorical_exemptions", []))
        records.append(
            {
                "document_id": "nalsa_section12_summary",
                "chunk_id": "nalsa_section12_summary",
                "page_number": 1,
                "paragraph_id": "Section 12",
                "section_heading": "NALSA Free Legal Aid Eligibility (Section 12)",
                "section_type": "relevant_laws",
                "original_text": (
                    f"Under Section 12 of the Legal Services Authorities Act, 1987, free legal aid categories include: "
                    f"{categories}. Supreme Court SCLSC annual income ceiling is Rs. {nalsa['supreme_court_ceiling_inr']}. "
                    f"NALSA Helpline: {nalsa['helpline']['national_toll_free']}."
                ),
                "document_type": "legal_aid_guideline",
                "source_url": "https://nalsa.gov.in",
                "language": "en",
                "legal_citations": ["Section 12 of Legal Services Authorities Act, 1987"],
            }
        )

    count = qstore.index_external_records(records)
    if store is None:
        qstore.client.close()
    return count


if __name__ == "__main__":
    count = index_external_sources()
    print(f"Indexed {count} verified external legal source records.")
