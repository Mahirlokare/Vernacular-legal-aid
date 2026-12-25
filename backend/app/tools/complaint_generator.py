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
    FieldProvenance,
    OppositePartyEntry,
)
from app.schemas.document import LegalSectionType, ParsedDocument

_AMOUNT_RE = re.compile(r"(?:Rs\.?|₹)\s*(\d+(?:,\d+)*(?:\.\d+)?)", re.IGNORECASE)
_MONTH_PAT = r"January|February|March|April|May|June|July|August|September|October|November|December|Jan|Feb|Mar|Apr|Jun|Jul|Aug|Sep|Sept|Oct|Nov|Dec"
_DATE_RE = re.compile(
    rf"\b(\d{{1,2}}(?:st|nd|rd|th)?\s+(?:{_MONTH_PAT})\.?\s+\d{{4}}|\d{{1,2}}[./-]\d{{1,2}}[./-]\d{{4}}|\d{{4}}-\d{{2}}-\d{{2}})\b",
    re.IGNORECASE,
)
_INVOICE_RE = re.compile(r"\b(?:Invoice\s+(?:Number|No\.?)|Receipt\s+(?:Number|No\.?)|Bill\s+(?:Number|No\.?))\s*[:\-]?\s*([A-Za-z0-9\-/]+)", re.IGNORECASE)

_PURCHASE_HINT_RE = re.compile(r"\b(?:purchased|bought|booked|consideration|invoice|receipt|bill|price|total\s+(?:amount\s+)?paid|paid\s+(?:Rs|₹|for))\b", re.IGNORECASE)
_CAUSE_HINT_RE = re.compile(r"\b(?:failed|failure|stopped|defect|defective|fault|refused|cancelled|denied|dishonoured|cause\s+of\s+action|dispute|complaint\s+dated)\b", re.IGNORECASE)
_AWARD_OR_CLAIM_HINT_RE = re.compile(r"\b(?:directed\s+to\s+refund|directed\s+to\s+pay|directed\s+to\s+reimburse|must\s+(?:refund|reimburse|pay)|awarded|compensation\s+for\s+mental\s+agony|punitive)\b", re.IGNORECASE)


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
    """Suggest candidate facts using section roles, multi-OP detection, financial classification, and provenance."""
    tpl = get_template_by_id(template_id)
    full_text = "\n".join(p.original_text for p in parsed_doc.paragraphs)
    suggested: Dict[str, str] = {}
    provenance: Dict[str, FieldProvenance] = {}
    financial_breakdown: Dict[str, str] = {}
    opposite_parties: List[OppositePartyEntry] = []
    seen_opp_names: set[str] = set()

    def _record(field: str, value: str, para: Any, conf: float = 0.85) -> None:
        clean_val = value.strip()
        if not clean_val:
            return
        suggested[field] = clean_val
        provenance[field] = FieldProvenance(
            field=field,
            value=clean_val,
            page_number=para.page_number,
            paragraph_id=para.paragraph_id,
            confidence=round(conf, 2),
            verified=False,
        )

    def _add_opp(name: str, role: str = "", address: str = "") -> None:
        clean = re.sub(r"\s+", " ", name).strip(" ,.;:")
        if not clean or clean.lower() in seen_opp_names:
            return
        seen_opp_names.add(clean.lower())
        opposite_parties.append(OppositePartyEntry(name=clean, role=role, address=address))

    # 1. Commission & jurisdiction (strictly from caption/case details)
    for para in parsed_doc.paragraphs:
        txt = para.original_text.strip()
        if "national consumer" in txt.lower():
            _record("commission_level", "national", para, 0.92)
        elif "state consumer" in txt.lower():
            _record("commission_level", "state", para, 0.92)
        elif "district consumer" in txt.lower():
            _record("commission_level", "district", para, 0.92)
        m_comm_loc = re.search(
            r"(?:District|State|National)\s+Consumer\s+Disputes\s+Redressal\s+Commission[,:\s]+([A-Za-z][A-Za-z\s,]{2,65}?)(?:\n|$|Consumer\s+Complaint)",
            txt,
            re.IGNORECASE,
        )
        if m_comm_loc and "district_or_state_name" not in suggested:
            _record("district_or_state_name", m_comm_loc.group(1).strip(" ,."), para, 0.88)

    # 2. Invoice / receipt number
    for para in parsed_doc.paragraphs:
        if m_inv := _INVOICE_RE.search(para.original_text):
            _record("invoice_or_receipt_no", m_inv.group(1).rstrip(".,;"), para, 0.90)
            break

    # 3. Section-role financial classification (FACTS vs RELIEF_CLAIMED vs FINAL_ORDER)
    fact_paras = [p for p in parsed_doc.paragraphs if p.section_type in (LegalSectionType.FACTS, LegalSectionType.UNKNOWN)]
    evidence_paras = [p for p in parsed_doc.paragraphs if p.section_type == LegalSectionType.EVIDENCE]
    relief_paras = [p for p in parsed_doc.paragraphs if p.section_type == LegalSectionType.RELIEF_CLAIMED]
    order_paras = [p for p in parsed_doc.paragraphs if p.section_type == LegalSectionType.FINAL_ORDER]
    other_paras = [
        p
        for p in parsed_doc.paragraphs
        if p.section_type not in (LegalSectionType.FACTS, LegalSectionType.UNKNOWN, LegalSectionType.RELIEF_CLAIMED, LegalSectionType.FINAL_ORDER)
    ]

    total_paid_para = None
    price_para = None

    for p in fact_paras + evidence_paras:
        for sent in split_legal_sentences(p.original_text):
            if m_tot := re.search(
                r"\b(?:total\s+(?:amount\s+)?paid|consideration\s+paid)\b[^.;₹Rs]{0,25}(?:Rs\.?|₹)\s*(\d+(?:,\d+)*(?:\.\d+)?)",
                sent,
                re.IGNORECASE,
            ):
                amt = m_tot.group(1)
                financial_breakdown["total_amount_paid_inr"] = amt
                total_paid_para = (amt, p)
            if (
                m_inst := re.search(
                    r"\binstallation\s+(?:charges?|fees?)\b[^.;₹Rs]{0,25}(?:Rs\.?|₹)\s*(\d+(?:,\d+)*(?:\.\d+)?)",
                    sent,
                    re.IGNORECASE,
                )
            ) and "installation_charges_inr" not in financial_breakdown:
                financial_breakdown["installation_charges_inr"] = m_inst.group(1)
            if (
                m_temp := re.search(
                    r"\btemporary\b[^.;₹Rs]{0,35}(?:Rs\.?|₹)\s*(\d+(?:,\d+)*(?:\.\d+)?)",
                    sent,
                    re.IGNORECASE,
                )
            ) and "temporary_expense_inr" not in financial_breakdown:
                financial_breakdown["temporary_expense_inr"] = m_temp.group(1)
            if (
                not _AWARD_OR_CLAIM_HINT_RE.search(sent)
                and "product_price_inr" not in financial_breakdown
                and (
                    m_price := re.search(
                        r"\b(?:product\s+price|purchase\s+price|price|purchased[^.;₹Rs]{0,40}for|bought[^.;₹Rs]{0,40}for)\b[^.;₹Rs]{0,25}(?:Rs\.?|₹)\s*(\d+(?:,\d+)*(?:\.\d+)?)",
                        sent,
                        re.IGNORECASE,
                    )
                )
            ):
                financial_breakdown["product_price_inr"] = m_price.group(1)
                price_para = (m_price.group(1), p)

    if total_paid_para is not None:
        _record("amount_paid_inr", total_paid_para[0], total_paid_para[1], 0.93)
    elif price_para is not None:
        _record("amount_paid_inr", price_para[0], price_para[1], 0.90)
    else:
        for p in fact_paras + other_paras:
            for sent in split_legal_sentences(p.original_text):
                if _AWARD_OR_CLAIM_HINT_RE.search(sent):
                    continue
                if _PURCHASE_HINT_RE.search(sent) and (m_amt := _AMOUNT_RE.search(sent)):
                    _record("amount_paid_inr", m_amt.group(1), p, 0.82)
                    break
            if "amount_paid_inr" in suggested:
                break

    # Claimed compensation & relief strictly from RELIEF_CLAIMED
    if relief_paras:
        relief_sents = [
            s
            for p in relief_paras
            for s in split_legal_sentences(p.original_text)
            if not (s.isupper() or (s.endswith(":") and len(s) < 60))
        ]
        if relief_sents:
            _record("requested_remedy", " ".join(relief_sents[:3]), relief_paras[0], 0.86)
            for s in relief_sents:
                if m_c := re.search(
                    r"\bcompensation\b[^.;₹Rs]{0,25}(?:Rs\.?|₹)\s*(\d+(?:,\d+)*(?:\.\d+)?)",
                    s,
                    re.IGNORECASE,
                ):
                    financial_breakdown["compensation_claimed_inr"] = m_c.group(1)
                    _record("compensation_claimed_inr", m_c.group(1), relief_paras[0], 0.85)
                if m_l := re.search(
                    r"\b(?:complaint|litigation)\s+(?:expenses?|costs?)\b[^.;₹Rs]{0,25}(?:Rs\.?|₹)\s*(\d+(?:,\d+)*(?:\.\d+)?)",
                    s,
                    re.IGNORECASE,
                ):
                    financial_breakdown["litigation_expenses_claimed_inr"] = m_l.group(1)

    # Record FINAL_ORDER awards separately so they are never confused with amount paid or claimed
    for p in order_paras:
        for s in split_legal_sentences(p.original_text):
            if m_tot_ord := re.search(
                r"\btotal\s+(?:ordered|payable)\b[^.;₹Rs]{0,25}(?:Rs\.?|₹)\s*(\d+(?:,\d+)*(?:\.\d+)?)",
                s,
                re.IGNORECASE,
            ):
                financial_breakdown["total_ordered_inr"] = m_tot_ord.group(1)
            if (
                "compensation_awarded_inr" not in financial_breakdown
                and (
                    m_comp_ord := re.search(
                        r"(?:pay\s*(?:Rs\.?|₹)\s*(\d+(?:,\d+)*(?:\.\d+)?)\s*(?:towards|as)?\s*compensation|\bcompensation\b[^.;₹Rs]{0,25}(?:Rs\.?|₹)\s*(\d+(?:,\d+)*(?:\.\d+)?))",
                        s,
                        re.IGNORECASE,
                    )
                )
            ):
                financial_breakdown["compensation_awarded_inr"] = m_comp_ord.group(1) or m_comp_ord.group(2)
            if (
                "litigation_expenses_awarded_inr" not in financial_breakdown
                and (
                    m_cost_ord := re.search(
                        r"(?:pay\s*(?:Rs\.?|₹)\s*(\d+(?:,\d+)*(?:\.\d+)?)\s*(?:towards|as)?\s*(?:complaint|litigation)\s+(?:expenses?|costs?)|\b(?:complaint|litigation)\s+(?:expenses?|costs?)\b[^.;₹Rs]{0,25}(?:Rs\.?|₹)\s*(\d+(?:,\d+)*(?:\.\d+)?))",
                        s,
                        re.IGNORECASE,
                    )
                )
            ):
                financial_breakdown["litigation_expenses_awarded_inr"] = m_cost_ord.group(1) or m_cost_ord.group(2)
            if (
                "refund_ordered_inr" not in financial_breakdown
                and (
                    m_ref_ord := re.search(
                        r"\brefund\b[^.;₹Rs]{0,20}(?:Rs\.?|₹)\s*(\d+(?:,\d+)*(?:\.\d+)?)",
                        s,
                        re.IGNORECASE,
                    )
                )
            ):
                financial_breakdown["refund_ordered_inr"] = m_ref_ord.group(1)

    # 4. Product/service, purchase date, cause of action date, grievance summary
    for p in fact_paras + other_paras:
        if p.section_type in (LegalSectionType.FINAL_ORDER, LegalSectionType.IMPORTANT_DATES, LegalSectionType.RELIEF_CLAIMED):
            continue
        for sent in split_legal_sentences(p.original_text):
            if "product_or_service" not in suggested:
                if m_prod := re.search(
                    r"\b(?:Product(?:\s+or\s+Service)?\s*[:\-]|purchased\s+(?:a|an|the)?\s*)([A-Za-z0-9][A-Za-z0-9\s\-()/]{3,75}?)(?=\s+(?:on|dated|from|for|vide)\b|[.,;\n]|$)",
                    sent,
                    re.IGNORECASE,
                ):
                    cand_p = m_prod.group(1).strip(" ,.")
                    if len(cand_p) >= 4:
                        _record("product_or_service", cand_p, p, 0.85)
            m_dt = _DATE_RE.search(sent)
            if m_dt:
                if _PURCHASE_HINT_RE.search(sent) and "purchase_date" not in suggested:
                    _record("purchase_date", m_dt.group(1), p, 0.88)
                elif _CAUSE_HINT_RE.search(sent) and "cause_of_action_date" not in suggested:
                    _record("cause_of_action_date", m_dt.group(1), p, 0.84)

    if "purchase_date" not in suggested or "cause_of_action_date" not in suggested:
        fallback_dates = [
            (m.group(1), p)
            for p in fact_paras + other_paras
            for m in _DATE_RE.finditer(p.original_text)
        ]
        if fallback_dates and "purchase_date" not in suggested:
            _record("purchase_date", fallback_dates[0][0], fallback_dates[0][1], 0.65)
        if len(fallback_dates) > 1 and "cause_of_action_date" not in suggested:
            _record("cause_of_action_date", fallback_dates[1][0], fallback_dates[1][1], 0.65)

    # Defect / grievance summary strictly from non-order FACTS
    grievance_sents: List[str] = []
    grievance_para = None
    for p in fact_paras:
        for sent in split_legal_sentences(p.original_text):
            if _CAUSE_HINT_RE.search(sent):
                grievance_sents.append(sent)
                grievance_para = grievance_para or p
                if len(grievance_sents) >= 3:
                    break
        if len(grievance_sents) >= 3:
            break
    if grievance_sents and grievance_para is not None:
        _record("grievance_summary", " ".join(grievance_sents), grievance_para, 0.82)

    # Supporting annexures from EVIDENCE section
    if evidence_paras:
        ex_items = [
            p.original_text.strip()
            for p in evidence_paras
            if not (p.original_text.strip().endswith(":") and len(p.original_text.strip()) < 50)
        ]
        if ex_items:
            _record("supporting_documents_list", "; ".join(ex_items[:8]), evidence_paras[0], 0.86)

    # 5. Generalized Complainant & Multiple Opposite-Party extraction
    party_stop = (
        r"(?=\s+(?:Opposite\s+Part(?:y|ies)|OP\s*\d+|Respondent|Defendant|"
        r"Filing\s+Date|Order\s+Date|Date\s+of|Complaint\s+No|In\s+the\s+matter|Before\s+the|\.\.\.)|\s*[,\n;]|$)"
    )
    first_party_para = None
    first_opp_para = None
    for para in parsed_doc.paragraphs:
        txt = para.original_text.strip()
        if "... Complainant" in txt and "complainant_name" not in suggested:
            _record("complainant_name", txt.split("... Complainant")[0].strip().split(",")[0], para, 0.92)
            first_party_para = first_party_para or para
        elif (
            m := re.search(
                rf"\b(?:Complainant|Petitioner|Appellant)\s*[:\-]\s*([^\n;]+?){party_stop}",
                txt,
                re.IGNORECASE,
            )
        ) and "complainant_name" not in suggested:
            _record("complainant_name", m.group(1).strip(), para, 0.90)
            first_party_para = first_party_para or para

        # Explicit numbered opposite parties: "Opposite Party 1: Name" / "OP 1: Name"
        for m_op in re.finditer(
            rf"\b(?:Opposite\s+Party(?:\s+No\.?)?\s*(\d*)|OP\s*(\d+)|Respondent(?:\s+No\.?)?\s*(\d*)|Defendant(?:\s+No\.?)?\s*(\d*))\s*[:\-]\s*([^\n;]+?){party_stop}",
            txt,
            re.IGNORECASE,
        ):
            op_num = m_op.group(1) or m_op.group(2) or m_op.group(3) or m_op.group(4) or ""
            op_val = m_op.group(5).strip(" ,.")
            role_label = f"Opposite Party {op_num}".strip()
            _add_opp(op_val, role=role_label)
            first_opp_para = first_opp_para or para

        if "... Opposite Party" in txt:
            part = txt.split("VERSUS")[-1] if "VERSUS" in txt else txt
            _add_opp(part.split("... Opposite Party")[0].strip().split(",")[0], role="Opposite Party")
            first_opp_para = first_opp_para or para

        if any(sep in txt.lower() for sep in (" vs. ", " vs ", " versus ", " v. ")):
            vs_match = re.search(
                r"(?:^|[,:\n]\s*)([A-Z][A-Za-z.]+(?:\s+[A-Z][A-Za-z.]+){0,5})\s+(?:versus|vs\.?|v\.)\s+([A-Z][A-Za-z0-9.,&\s]{2,60}?)(?:\s*\.\.\.|$)",
                txt,
            )
            if vs_match:
                cand_comp = re.sub(r"\s+", " ", vs_match.group(1)).strip(" ,")
                cand_opp = re.sub(r"\s+", " ", vs_match.group(2)).strip(" ,")
                if cand_comp and "complainant_name" not in suggested:
                    _record("complainant_name", cand_comp, para, 0.86)
                if cand_opp and not opposite_parties:
                    _add_opp(cand_opp, role="Opposite Party")
                    first_opp_para = first_opp_para or para

    if opposite_parties and first_opp_para is not None:
        _record(
            "opposite_party_name",
            "; ".join(op.name for op in opposite_parties),
            first_opp_para,
            0.90,
        )

    missing = [f for f in tpl["required_fields"] if not suggested.get(f)]
    return ExtractedComplaintFacts(
        document_id=parsed_doc.document_id,
        suggested_fields=suggested,
        missing_required_fields=missing,
        opposite_parties=opposite_parties,
        field_provenance=provenance,
        financial_breakdown=financial_breakdown,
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
    opp_entries = [op for op in (req.opposite_parties or []) if op.name.strip()]
    if len(opp_entries) == 1:
        confirmed.setdefault("opposite_party_name", opp_entries[0].name.strip())
        if opp_entries[0].address.strip():
            confirmed.setdefault("opposite_party_address", opp_entries[0].address.strip())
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

    if len(opp_entries) >= 2:
        opp_name_display = "\n".join(
            f"Opposite Party No. {idx}: {op.name.strip()}"
            + (f" ({op.role.strip()})" if op.role.strip() else "")
            for idx, op in enumerate(opp_entries, start=1)
        )
        opp_addr_display = "\n".join(
            f"OP {idx} Address: {op.address.strip() or '[MISSING: Opposite Party Registered Address & PIN]'}"
            for idx, op in enumerate(opp_entries, start=1)
        )
    else:
        opp_name_display = val("opposite_party_name", "Opposite Party Name")
        opp_addr_display = val("opposite_party_address", "Opposite Party Registered Address & PIN")

    substitutions = {
        "commission_heading": commission_heading,
        "district_or_state_name": val("district_or_state_name", "District/State Name"),
        "complainant_name": val("complainant_name", "Complainant Full Name"),
        "complainant_relation_line": relation_line,
        "complainant_address": val("complainant_address", "Complainant Complete Address & PIN"),
        "opposite_party_name": opp_name_display,
        "opposite_party_address": opp_addr_display,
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
        opposite_parties=opp_entries,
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
