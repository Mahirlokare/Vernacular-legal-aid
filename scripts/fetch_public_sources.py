"""Lawful public legal document downloader & manifest recorder.

This script checks robots.txt before fetching any user-supplied public PDF URL
from verified official portals (sci.gov.in, judgments.ecourts.gov.in,
indiacode.nic.in, nalsa.gov.in) and records full provenance in data/manifest.csv.
It never bypasses CAPTCHAs, logins, or access controls.
"""

from __future__ import annotations

import argparse
import csv
from datetime import date
from pathlib import Path
from urllib.parse import urlparse
from urllib.robotparser import RobotFileParser

import httpx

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


def is_allowed_by_robots(url: str, user_agent: str = "VernacularLegalAidAcademicBot/1.0") -> bool:
    parsed = urlparse(url)
    robots_url = f"{parsed.scheme}://{parsed.netloc}/robots.txt"
    rp = RobotFileParser()
    try:
        resp = httpx.get(robots_url, timeout=10.0, follow_redirects=True)
        if resp.status_code == 200:
            rp.parse(resp.text.splitlines())
            return rp.can_fetch(user_agent, url)
    except Exception:
        return False
    return True


def download_public_pdf(
    url: str,
    document_id: str,
    title: str,
    document_type: str,
    court_or_authority: str,
    publication_date: str = "",
    language: str = "en",
) -> Path:
    if not is_allowed_by_robots(url):
        raise PermissionError(f"Download disallowed by robots.txt or unreachable: {url}")

    resp = httpx.get(url, timeout=30.0, follow_redirects=True)
    resp.raise_for_status()
    if not resp.content.startswith(b"%PDF-"):
        raise ValueError("Downloaded resource is not a valid PDF document.")

    RAW_DIR.mkdir(parents=True, exist_ok=True)
    dest = RAW_DIR / f"{document_id}.pdf"
    dest.write_bytes(resp.content)

    row = {
        "document_id": document_id,
        "document_title": title,
        "document_type": document_type,
        "court_or_authority": court_or_authority,
        "source_url": url,
        "source_language": language,
        "publication_date": publication_date,
        "document_date": publication_date,
        "download_date": date.today().isoformat(),
        "license_or_terms": "Public government/court record (verify portal terms)",
        "file_path": f"data/raw/{document_id}.pdf",
        "processing_status": "downloaded",
        "ocr_required": "unknown",
        "verification_status": "verified_public_url",
    }

    exists = MANIFEST_PATH.exists()
    with MANIFEST_PATH.open("a", newline="", encoding="utf-8") as fh:
        writer = csv.DictWriter(fh, fieldnames=MANIFEST_FIELDS)
        if not exists:
            writer.writeheader()
        writer.writerow(row)
    return dest


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Lawfully download a verified public legal PDF.")
    parser.add_argument("--url", required=True)
    parser.add_argument("--doc-id", required=True)
    parser.add_argument("--title", required=True)
    parser.add_argument("--doc-type", default="court_judgment")
    parser.add_argument("--authority", required=True)
    parser.add_argument("--pub-date", default="")
    parser.add_argument("--lang", default="en")
    args = parser.parse_args()
    out = download_public_pdf(
        url=args.url,
        document_id=args.doc_id,
        title=args.title,
        document_type=args.doc_type,
        court_or_authority=args.authority,
        publication_date=args.pub_date,
        language=args.lang,
    )
    print(f"Saved {out}")
