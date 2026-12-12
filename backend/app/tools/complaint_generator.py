"""Template-based consumer complaint draft generator with context-aware extraction and DOCX/PDF export (Part 12)."""

from __future__ import annotations

import io
import json
import re
import textwrap
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional

from docx import Document as DocxDocument
from reportlab.lib.pagesizes import A4
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.pdfgen import canvas

from app.ai_core.citation_grounder import split_legal_sentences
from app.config import get_settings
from app.schemas.complaint import (
    ComplaintDraft,
    ComplaintGenerateRequest,
    ExtractedComplaintFacts,
)
from app.schemas.document import LegalSectionType, ParsedDocument

_AMOUNT_RE = re.compile(r"(?:Rs\.?|₹)\s*([\d,]+(?:\.\d+)?)", re.IGNORECASE)
_MONTH_PAT = r"January|February|March|April|May|June|July|August|September|October|November|December|Jan|Feb|Mar|Apr|Jun|Jul|Aug|Sep|Sept|Oct|Nov|Dec"
_DATE_RE = re.compile(
    rf"\b(\d{{1,2}}(?:st|nd|rd|th)?\s+(?:{_MONTH_PAT})\.?\s+\d{{4}}|\d{{1,2}}[./-]\d{{1,2}}[./-]\d{{4}}|\d{{4}}-\d{{2}}-\d{{2}})\b",
    re.IGNORECASE,
)
_INVOICE_RE = re.compile(r"\b(?:Invoice\s+No\.?|Receipt\s+No\.?|Bill\s+No\.?)\s*([A-Za-z0-9\-/]+)", re.IGNORECASE)

_PURCHASE_HINT_RE = re.compile(r"\b(?:purchased|bought|booked|consideration|invoice|receipt|bill|price|paid\s+(?:Rs|₹|for))\b", re.IGNORECASE)
_CAUSE_HINT_RE = re.compile(r"\b(?:failed|defect|defective|refused|cancelled|denied|dishonoured|cause\s+of\s+action|dispute|complaint\s+dated)\b", re.IGNORECASE)
_AWARD_OR_CLAIM_HINT_RE = re.compile(r"\b(?:directed\s+to\s+refund|directed\s+to\s+pay|awarded|compensation\s+for\s+mental\s+agony|litigation\s+costs|punitive)\b", re.IGNORECASE)


def load_complaint_templates(path: Optional[Path] = None) -> List[Dict[str, Any]]:
    target = path or (get_settings().external_sources_dir / "complaint_templates.json")
    data = json.loads(target.read_text(encoding="utf-8"))
    return data.get("templates", [])


def get_template_by_id(template_id: str, path: Optional[Path] = None) -> Dict[str, Any]:
    for tpl in load_complaint_templates(path):
        if tpl["template_id"] == template_id:
            return tpl
    raise ValueError(f"Unknown complaint template_id: {template_id}")


def extract_candidate_complaint_facts(
    parsed_doc: ParsedDocument,
    template_id: str = "consumer_dispute_cpa2019_s35",
) -> ExtractedComplaintFacts:
    """Suggest candidate facts using section-role and sentence context (unconfirmed until user edits/confirms)."""
    tpl = get_template_by_id(template_id)
    full_text = "\n".join(p.original_text for p in parsed_doc.paragraphs)
    suggested: Dict[str, str] = {}

    if m_inv := _INVOICE_RE.search(full_text):
        suggested["invoice_or_receipt_no"] = m_inv.group(1)

    # Prioritize transaction/facts paragraphs over court award / relief_claimed paragraphs
    fact_paras = [p for p in parsed_doc.paragraphs if p.section_type in (LegalSectionType.FACTS, LegalSectionType.UNKNOWN)]
    other_paras = [p for p in parsed_doc.paragraphs if p.section_type not in (LegalSectionType.FACTS, LegalSectionType.UNKNOWN)]

    # 1. Context-aware amount_paid_inr
    for p in fact_paras + other_paras:
        for sent in split_legal_sentences(p.original_text):
            if _AWARD_OR_CLAIM_HINT_RE.search(sent):
                continue
            if _PURCHASE_HINT_RE.search(sent):
                if m_amt := _AMOUNT_RE.search(sent):
                    suggested["amount_paid_inr"] = m_amt.group(1)
                    break
        if "amount_paid_inr" in suggested:
            break
    if "amount_paid_inr" not in suggested:
        if m_amt := _AMOUNT_RE.search(full_text):
            suggested["amount_paid_inr"] = m_amt.group(1)

    # 2. Context-aware purchase_date and cause_of_action_date
    for p in fact_paras + other_paras:
        if p.section_type in (LegalSectionType.FINAL_ORDER, LegalSectionType.IMPORTANT_DATES):
            continue
        for sent in split_legal_sentences(p.original_text):
            m_dt = _DATE_RE.search(sent)
            if not m_dt:
                continue
            if _PURCHASE_HINT_RE.search(sent) and "purchase_date" not in suggested:
                suggested["purchase_date"] = m_dt.group(1)
            elif _CAUSE_HINT_RE.search(sent) and "cause_of_action_date" not in suggested:
                suggested["cause_of_action_date"] = m_dt.group(1)

    if "purchase_date" not in suggested or "cause_of_action_date" not in suggested:
        fallback_dates = [m.group(1) for m in _DATE_RE.finditer(full_text)]
        if fallback_dates and "purchase_date" not in suggested:
            suggested["purchase_date"] = fallback_dates[0]
        if len(fallback_dates) > 1 and "cause_of_action_date" not in suggested:
            suggested["cause_of_action_date"] = fallback_dates[1]

    # 3. Generalized Indian party extraction
    for para in parsed_doc.paragraphs:
        txt = para.original_text.strip()
        if "... Complainant" in txt and "complainant_name" not in suggested:
            suggested["complainant_name"] = txt.split("... Complainant")[0].strip().split(",")[0]
        elif (m := re.search(r"^(?:Complainant|Petitioner|Appellant)\s*[:\-]\s*([^,\n]+)", txt, re.IGNORECASE)) and "complainant_name" not in suggested:
            suggested["complainant_name"] = m.group(1).strip()

        if "... Opposite Party" in txt and "opposite_party_name" not in suggested:
            part = txt.split("VERSUS")[-1] if "VERSUS" in txt else txt
            suggested["opposite_party_name"] = part.split("... Opposite Party")[0].strip().split(",")[0]
        elif (m := re.search(r"^(?:Opposite\s+Party|Respondent|Defendant)\s*[:\-]\s*([^,\n]+)", txt, re.IGNORECASE)) and "opposite_party_name" not in suggested:
            suggested["opposite_party_name"] = m.group(1).strip()

        if any(sep in txt.lower() for sep in (" vs. ", " vs ", " versus ", " v. ")):
            vs_match = re.search(
                r"(?:^|[,:\n]\s*)([A-Z][A-Za-z.]+(?:\s+[A-Z][A-Za-z.]+){0,5})\s+(?:versus|vs\.?|v\.)\s+([A-Z][A-Za-z0-9.,&\s]{2,60}?)(?:\s*\.\.\.|$)",
                txt,
            )
            if vs_match:
                cand_comp = re.sub(r"\s+", " ", vs_match.group(1)).strip(" ,")
                cand_opp = re.sub(r"\s+", " ", vs_match.group(2)).strip(" ,")
                if cand_comp and "complainant_name" not in suggested:
                    suggested["complainant_name"] = cand_comp
                if cand_opp and "opposite_party_name" not in suggested:
                    suggested["opposite_party_name"] = cand_opp

    missing = [f for f in tpl["required_fields"] if not suggested.get(f)]
    return ExtractedComplaintFacts(
        document_id=parsed_doc.document_id,
        suggested_fields=suggested,
        missing_required_fields=missing,
    )


def generate_complaint_draft(
    req: ComplaintGenerateRequest,
    owner_id: str,
    templates_path: Optional[Path] = None,
) -> ComplaintDraft:
    """Generate an editable preliminary complaint strictly from user-confirmed facts."""
    if not req.confirmed_by_user:
        raise ValueError(
            "User confirmation is required before generating a complaint draft. "
            "Review extracted facts and set confirmed_by_user=True."
        )

    tpl = get_template_by_id(req.template_id, path=templates_path)
    confirmed = {k: str(v).strip() for k, v in req.confirmed_fields.items() if str(v).strip()}
    missing_fields: List[str] = [f for f in tpl["required_fields"] if f not in confirmed]

    def val(field: str, label: str) -> str:
        return confirmed[field] if field in confirmed else f"[MISSING: {label}]"

    level = confirmed.get("commission_level", "district").lower()
    if level == "state":
        commission_heading = "STATE CONSUMER DISPUTES REDRESSAL COMMISSION"
    elif level == "national":
        commission_heading = "NATIONAL CONSUMER DISPUTES REDRESSAL COMMISSION (NCDRC)"
    else:
        commission_heading = "DISTRICT CONSUMER DISPUTES REDRESSAL COMMISSION"

    relation = confirmed.get("complainant_parent_or_spouse", "")
    relation_line = f"S/o / D/o / W/o: {relation}" if relation else "[Optional: Father's / Spouse's Name]"
    inv_no = confirmed.get("invoice_or_receipt_no", "")
    invoice_clause = f" vide Invoice/Receipt No. {inv_no}" if inv_no else ""
    prior_comm = confirmed.get("prior_communication_date", "")
    prior_clause = (
        f"The Complainant contacted the Opposite Party on {prior_comm}, but the grievance remained unresolved."
        if prior_comm
        else "[MISSING: Details and dates of prior complaint/communication with Opposite Party, if any]"
    )
    comp_amt = confirmed.get("compensation_claimed_inr", "")
    cost_amt = confirmed.get("litigation_cost_inr", "")
    comp_parts = []
    if comp_amt:
        comp_parts.append(f"Also award Rs. {comp_amt}/- towards compensation for harassment and loss.")
    if cost_amt:
        comp_parts.append(f"Also award Rs. {cost_amt}/- towards litigation costs.")
    comp_clause = " ".join(comp_parts)
    supp_docs = confirmed.get("supporting_documents_list", "")
    supp_clause = supp_docs if supp_docs else "[MISSING: List invoices, emails/chats, warranty card, and notices to attach as Annexures]"
    ver_place = confirmed.get("district_or_state_name", "[City/District]")

    substitutions = {
        "commission_heading": commission_heading,
        "district_or_state_name": val("district_or_state_name", "District/State Name"),
        "complainant_name": val("complainant_name", "Complainant Full Name"),
        "complainant_relation_line": relation_line,
        "complainant_address": val("complainant_address", "Complainant Complete Address & PIN"),
        "opposite_party_name": val("opposite_party_name", "Opposite Party Name"),
        "opposite_party_address": val("opposite_party_address", "Opposite Party Registered Address & PIN"),
        "product_or_service": val("product_or_service", "Product or Service Description"),
        "purchase_date": val("purchase_date", "Purchase/Transaction Date"),
        "invoice_clause": invoice_clause,
        "amount_paid_inr": val("amount_paid_inr", "Consideration Paid in INR"),
        "grievance_summary": val("grievance_summary", "Clear Description of Defect or Deficiency"),
        "prior_communication_clause": prior_clause,
        "cause_of_action_date": val("cause_of_action_date", "Date Cause of Action Arose"),
        "requested_remedy": val("requested_remedy", "Specific Refund / Replacement / Repair Relief Requested"),
        "compensation_clause": comp_clause,
        "supporting_documents_clause": supp_clause,
        "verification_place": ver_place,
    }

    lines = [line.format(**substitutions) for line in tpl["template_body"]]
    draft_text = "\n".join(lines).strip()

    unverified_notes = []
    if missing_fields:
        unverified_notes.append(
            f"The following required details are missing and marked with placeholders: {', '.join(missing_fields)}."
        )
    unverified_notes.append(
        "Limitation (2 years under Section 69) and pecuniary jurisdiction (Section 34) must be verified before filing."
    )

    return ComplaintDraft(
        draft_id=f"draft_{uuid.uuid4().hex[:12]}",
        owner_id=owner_id,
        template_id=req.template_id,
        document_id=req.document_id,
        title=tpl["title"],
        draft_text=draft_text,
        confirmed_fields=confirmed,
        missing_fields=missing_fields,
        unverified_assumptions=unverified_notes,
        is_preliminary=True,
        legally_reviewed=False,
        filed=False,
        official_portal=tpl["official_portal"],
        ejagriti_bundle_checklist=tpl.get("mandatory_ejagriti_bundle", []),
        updated_at=datetime.now(timezone.utc).isoformat(),
    )


def export_draft_to_docx(draft: ComplaintDraft) -> bytes:
    doc = DocxDocument()
    doc.add_heading(draft.title, level=1)
    for para_line in draft.draft_text.splitlines():
        doc.add_paragraph(para_line)
    buf = io.BytesIO()
    doc.save(buf)
    return buf.getvalue()


def _resolve_unicode_pdf_font() -> tuple[str, bool]:
    candidates = [
        ("NyayaUnicode", Path("C:/Windows/Fonts/Nirmala.ttf")),
        ("NyayaUnicode", Path("C:/Windows/Fonts/arial.ttf")),
        ("NyayaUnicode", Path("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf")),
    ]
    for font_name, font_path in candidates:
        if font_path.exists():
            try:
                if font_name not in pdfmetrics.getRegisteredFontNames():
                    pdfmetrics.registerFont(TTFont(font_name, str(font_path)))
                return font_name, True
            except Exception:
                continue
    return "Helvetica", False


def export_draft_to_pdf(draft: ComplaintDraft) -> bytes:
    buf = io.BytesIO()
    c = canvas.Canvas(buf, pagesize=A4)
    _width, height = A4
    y = height - 50
    font_name, has_unicode = _resolve_unicode_pdf_font()

    c.setFont(font_name if has_unicode else "Helvetica-Bold", 11)
    title_str = draft.title if has_unicode else draft.title.replace("₹", "Rs. ")
    c.drawString(45, y, title_str[:88])
    y -= 22
    c.setFont(font_name, 9.5)

    for raw_line in draft.draft_text.splitlines():
        safe_line = raw_line if has_unicode else raw_line.replace("₹", "Rs. ").encode("latin-1", "replace").decode("latin-1")
        wrapped_segments = textwrap.wrap(safe_line, width=90) or [""]
        for seg in wrapped_segments:
            if y < 50:
                c.showPage()
                c.setFont(font_name, 9.5)
                y = height - 50
            c.drawString(45, y, seg)
            y -= 13
    c.save()
    return buf.getvalue()
