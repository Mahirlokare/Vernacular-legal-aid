"""Generate synthetic sample PDFs (digital & scanned) and populate data/manifest.csv.

Note: These files are explicitly marked `synthetic_test_fixture` in data/manifest.csv
so automated tests and offline evaluations run deterministically without claiming
to be official court downloads.
"""

from __future__ import annotations

import csv
from pathlib import Path
from typing import Dict, List

import fitz  # PyMuPDF
from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parents[1]
RAW_DIR = ROOT / "data" / "raw"
MANIFEST_PATH = ROOT / "data" / "manifest.csv"

MANIFEST_FIELDS = [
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


def _write_digital_pdf(path: Path, pages_lines: List[List[str]]) -> None:
    doc = fitz.open()
    for lines in pages_lines:
        page = doc.new_page(width=595, height=842)
        y = 56
        for line in lines:
            if not line.strip():
                y += 10
                continue
            is_heading = line.isupper() or line.endswith(":")
            fontsize = 11.5 if is_heading else 10.5
            rect = fitz.Rect(50, y, 545, y + 60)
            written_height = page.insert_textbox(
                rect,
                line,
                fontsize=fontsize,
                fontname="helv",
                align=fitz.TEXT_ALIGN_LEFT,
            )
            # Estimate lines wrapped
            line_count = max(1, (len(line) // 78) + 1)
            y += max(18, line_count * 15 + 6)
            if y > 780:
                page = doc.new_page(width=595, height=842)
                y = 56
    doc.save(path)
    doc.close()


def _write_scanned_pdf(path: Path, lines: List[str]) -> None:
    img = Image.new("RGB", (1240, 1754), color=(252, 252, 250))
    draw = ImageDraw.Draw(img)
    font = ImageFont.load_default()
    y = 90
    for line in lines:
        draw.text((80, y), line, fill=(20, 20, 20), font=font)
        y += 34
    img_bytes_path = path.with_suffix(".png")
    img.save(img_bytes_path, format="PNG")

    doc = fitz.open()
    page = doc.new_page(width=595, height=842)
    page.insert_image(fitz.Rect(0, 0, 595, 842), filename=str(img_bytes_path))
    doc.save(path)
    doc.close()
    img_bytes_path.unlink(missing_ok=True)


def generate_all() -> List[Dict[str, str]]:
    RAW_DIR.mkdir(parents=True, exist_ok=True)

    # 1. Multi-page Consumer Judgment (Dev set)
    judgment_pages = [
        [
            "IN THE DISTRICT CONSUMER DISPUTES REDRESSAL COMMISSION, PUNE",
            "Consumer Complaint No. CC/2025/412",
            "Date of Judgment: 15 November 2026",
            "BETWEEN:",
            "Ramesh Kulkarni, residing at Kothrud, Pune ... Complainant",
            "VERSUS",
            "Zenith Electronics Pvt. Ltd., Mumbai ... Opposite Party",
            "FACTS OF THE CASE:",
            "1. The Complainant purchased a Zenith Inverter Refrigerator (Model ZR-320) from the Opposite Party on 10 March 2026 vide Invoice No. INV-88421 for Rs. 42,500/-.",
            "2. Within twenty days of installation, on 30 March 2026, the compressor failed completely. Despite written complaints dated 02 April 2026 and 18 April 2026, the Opposite Party neither repaired nor replaced the defective appliance.",
            "LEGAL ISSUES:",
            "Whether selling a defective refrigerator and failing to honour the 2-year warranty constitutes deficiency in service and unfair trade practice under Section 2(7) and Section 35 of the Consumer Protection Act, 2019.",
            "ARGUMENTS OF THE PARTIES:",
            "The Complainant argued that multiple service tickets remained unresolved for over six months. The Opposite Party contended that voltage fluctuation caused the compressor damage, though no technician inspection report was produced.",
        ],
        [
            "RELEVANT LAWS AND SECTIONS:",
            "The Commission examined Section 2(7), Section 34, Section 35, and Section 69 of the Consumer Protection Act, 2019.",
            "COURT REASONING:",
            "The burden of proving external voltage damage rested on the Opposite Party once the defect occurred within the warranty period. No technical report was filed on record. Therefore, deficiency in service is clearly established.",
            "FINAL ORDER:",
            "1. The complaint is partly allowed.",
            "2. The Opposite Party is directed to refund Rs. 42,500/- with 9% per annum interest from 02 April 2026 and pay Rs. 10,000/- as compensation for mental agony plus Rs. 5,000/- toward litigation costs.",
            "IMPORTANT DATES AND COMPLIANCE:",
            "The Opposite Party must comply with this order and pay the awarded sum on or before 15 December 2026 (within 30 days from the date of this order).",
            "A compliance reporting hearing is scheduled for 12 January 2027.",
        ],
    ]
    _write_digital_pdf(RAW_DIR / "sample_consumer_judgment.pdf", judgment_pages)

    # 2. Legal Notice (Test set)
    notice_pages = [
        [
            "LEGAL NOTICE FOR REFUND OF SECURITY DEPOSIT",
            "Date of Notice: 01 December 2026",
            "To: Mr. Arvind Deshmukh (Landlord), Indiranagar, Bengaluru",
            "From: Ms. Priya Nair (Tenant), represented through Legal Aid Counsel",
            "FACTS:",
            "1. Under the Rental Agreement dated 01 January 2025, my client paid a refundable security deposit of Rs. 90,000/-.",
            "2. My client vacated the premises peacefully and handed over keys on 15 October 2026 after giving 30 days prior notice.",
            "3. Despite repeated reminders on 25 October 2026 and 10 November 2026, you have withheld Rs. 90,000/- without furnishing any damage invoice.",
            "DEMAND AND TIMELINE:",
            "You are hereby called upon to refund Rs. 90,000/- within 15 days from receipt of this notice, failing which my client shall initiate civil recovery proceedings before the competent court.",
        ]
    ]
    _write_digital_pdf(RAW_DIR / "sample_legal_notice.pdf", notice_pages)

    # 3. Order with no deadline (Dev set)
    no_deadline_pages = [
        [
            "IN THE COURT OF CIVIL JUDGE (JUNIOR DIVISION), NAGPUR",
            "Miscellaneous Application No. 89 of 2026",
            "Date of Order: 04 August 2026",
            "Parties: Suresh Patil vs. Municipal Corporation Nagpur",
            "FACTS:",
            "The applicant sought certified copies of property tax assessment records for the year 2023-2024.",
            "ORDER:",
            "The record clerk reports that the certified copies were already supplied to the applicant on 22 July 2026. Accordingly, the miscellaneous application is disposed of as infructuous. No further action is required.",
        ]
    ]
    _write_digital_pdf(RAW_DIR / "sample_no_deadline_order.pdf", no_deadline_pages)

    # 4. Headingless Order (Test set)
    headingless_pages = [
        [
            "In the Consumer Disputes Redressal Commission, Chennai. Complaint No. 118 of 2026.",
            "Complainant Anita Sundaram booked domestic flight tickets through Horizon Travel Portal on 05 May 2026 for Rs. 18,400/-.",
            "The flight was cancelled by the airline on 12 May 2026, yet the travel portal deducted a convenience fee and refunded only Rs. 14,000/-.",
            "Section 35 of the Consumer Protection Act, 2019 applies to unfair trade practice in withholding refunds for cancelled tickets.",
            "Horizon Travel Portal is directed to refund the remaining Rs. 4,400/- along with Rs. 3,000/- compensation by 20 January 2027.",
        ]
    ]
    _write_digital_pdf(RAW_DIR / "sample_headingless_order.pdf", headingless_pages)

    # 5. Scanned Image PDF for OCR testing (Test set)
    scanned_lines = [
        "DISTRICT CONSUMER COMMISSION THANE",
        "Case No CC 2026 77",
        "Date 18 November 2026",
        "Complainant Meena Joshi vs Metro Broadband Services",
        "ORDER",
        "Opposite Party is directed to restore fiber connection and refund Rs 2400",
        "Compliance required on or before 28 December 2026",
    ]
    _write_scanned_pdf(RAW_DIR / "sample_scanned_order.pdf", scanned_lines)

    rows = [
        {
            "document_id": "doc_consumer_judgment_001",
            "document_title": "Ramesh Kulkarni vs Zenith Electronics Pvt. Ltd.",
            "document_type": "court_judgment",
            "court_or_authority": "District Consumer Disputes Redressal Commission, Pune",
            "source_url": "local://synthetic_test_fixture/sample_consumer_judgment.pdf",
            "source_language": "en",
            "publication_date": "2026-11-15",
            "document_date": "2026-11-15",
            "download_date": "2026-12-10",
            "license_or_terms": "synthetic_test_fixture (CC0)",
            "file_path": "data/raw/sample_consumer_judgment.pdf",
            "processing_status": "ready",
            "ocr_required": "false",
            "verification_status": "synthetic_test_fixture",
        },
        {
            "document_id": "doc_legal_notice_002",
            "document_title": "Security Deposit Refund Legal Notice - Priya Nair",
            "document_type": "legal_notice",
            "court_or_authority": "Legal Aid Counsel Notice (Bengaluru)",
            "source_url": "local://synthetic_test_fixture/sample_legal_notice.pdf",
            "source_language": "en",
            "publication_date": "2026-12-01",
            "document_date": "2026-12-01",
            "download_date": "2026-12-10",
            "license_or_terms": "synthetic_test_fixture (CC0)",
            "file_path": "data/raw/sample_legal_notice.pdf",
            "processing_status": "ready",
            "ocr_required": "false",
            "verification_status": "synthetic_test_fixture",
        },
        {
            "document_id": "doc_no_deadline_003",
            "document_title": "Suresh Patil vs Municipal Corporation Nagpur",
            "document_type": "court_order",
            "court_or_authority": "Civil Judge Junior Division, Nagpur",
            "source_url": "local://synthetic_test_fixture/sample_no_deadline_order.pdf",
            "source_language": "en",
            "publication_date": "2026-08-04",
            "document_date": "2026-08-04",
            "download_date": "2026-12-10",
            "license_or_terms": "synthetic_test_fixture (CC0)",
            "file_path": "data/raw/sample_no_deadline_order.pdf",
            "processing_status": "ready",
            "ocr_required": "false",
            "verification_status": "synthetic_test_fixture",
        },
        {
            "document_id": "doc_headingless_004",
            "document_title": "Anita Sundaram vs Horizon Travel Portal",
            "document_type": "court_order",
            "court_or_authority": "Consumer Disputes Redressal Commission, Chennai",
            "source_url": "local://synthetic_test_fixture/sample_headingless_order.pdf",
            "source_language": "en",
            "publication_date": "2026-11-20",
            "document_date": "2026-11-20",
            "download_date": "2026-12-10",
            "license_or_terms": "synthetic_test_fixture (CC0)",
            "file_path": "data/raw/sample_headingless_order.pdf",
            "processing_status": "ready",
            "ocr_required": "false",
            "verification_status": "synthetic_test_fixture",
        },
        {
            "document_id": "doc_scanned_order_005",
            "document_title": "Meena Joshi vs Metro Broadband Services (Scanned)",
            "document_type": "court_order",
            "court_or_authority": "District Consumer Commission, Thane",
            "source_url": "local://synthetic_test_fixture/sample_scanned_order.pdf",
            "source_language": "en",
            "publication_date": "2026-11-18",
            "document_date": "2026-11-18",
            "download_date": "2026-12-10",
            "license_or_terms": "synthetic_test_fixture (CC0)",
            "file_path": "data/raw/sample_scanned_order.pdf",
            "processing_status": "ready",
            "ocr_required": "true",
            "verification_status": "synthetic_test_fixture",
        },
    ]

    with MANIFEST_PATH.open("w", newline="", encoding="utf-8") as fh:
        writer = csv.DictWriter(fh, fieldnames=MANIFEST_FIELDS)
        writer.writeheader()
        writer.writerows(rows)

    return rows


if __name__ == "__main__":
    created = generate_all()
    print(f"Generated {len(created)} sample PDFs and updated {MANIFEST_PATH}")
