"""Phase 2 tests for dataset manifest, verified external sources, and dev/test separation."""

import csv
import json
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[2]
DATA_DIR = PROJECT_ROOT / "data"

EXPECTED_MANIFEST_COLUMNS = [
    "document_id",
    "document_title",
    "document_type",
    "court_or_authority",
    "source_url",
    "source_language",
    "publication_date",
    "document_date",
    "download_date",
    "license_or_terms",
    "file_path",
    "processing_status",
    "ocr_required",
    "verification_status",
]


def test_manifest_schema_and_files_exist() -> None:
    manifest = DATA_DIR / "manifest.csv"
    assert manifest.exists()
    with manifest.open("r", encoding="utf-8") as fh:
        reader = csv.DictReader(fh)
        assert reader.fieldnames == EXPECTED_MANIFEST_COLUMNS
        rows = list(reader)
    assert len(rows) >= 5
    for row in rows:
        pdf_path = PROJECT_ROOT / row["file_path"]
        assert pdf_path.exists(), f"Missing dataset file: {pdf_path}"
        assert pdf_path.read_bytes().startswith(b"%PDF-")


def test_external_sources_valid_json() -> None:
    ic = json.loads((DATA_DIR / "external_sources" / "india_code_provisions.json").read_text(encoding="utf-8"))
    assert len(ic) >= 5
    for item in ic:
        assert item["source_url"] == "https://www.indiacode.nic.in"

    nalsa = json.loads((DATA_DIR / "external_sources" / "nalsa_eligibility_rules.json").read_text(encoding="utf-8"))
    assert nalsa["helpline"]["national_toll_free"] == "15100"
    assert "Delhi" in nalsa["state_income_ceilings_inr"]

    templates = json.loads((DATA_DIR / "external_sources" / "complaint_templates.json").read_text(encoding="utf-8"))
    assert len(templates["templates"]) >= 1
    assert templates["templates"][0]["official_portal"] == "https://e-jagriti.gov.in"


def test_no_dev_test_annotation_leakage() -> None:
    dev = json.loads((DATA_DIR / "annotations" / "dev_annotations.json").read_text(encoding="utf-8"))
    test = json.loads((DATA_DIR / "annotations" / "test_annotations.json").read_text(encoding="utf-8"))
    dev_ids = {d["document_id"] for d in dev}
    test_ids = {d["document_id"] for d in test}
    assert dev_ids and test_ids
    assert dev_ids.isdisjoint(test_ids), f"Data leakage detected between dev and test: {dev_ids & test_ids}"
