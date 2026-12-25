"""Hierarchical long-document legal judgment summarizer (Part 8A)."""

from __future__ import annotations

import json
import re
from dataclasses import dataclass
from typing import Dict, List, Optional, Tuple

from app.ai_core.citation_grounder import (
    _NEGATION_RE,
    _currency_numbers,
    _numbers,
    _party_amount_associations,
    _score_passage_support,
    _section_refs,
    split_legal_sentences,
)
from app.ai_core.llm_client import LLMClient, sanitize_untrusted_text
from app.ai_core.prompts import SUMMARY_REVIEW_PROMPT
from app.processing.languages import validate_language
from app.processing.translator import translate_text
from app.schemas.citation import Citation
from app.schemas.deadline import DateCategory
from app.schemas.document import ExtractedParagraph, LegalDocumentType, LegalSectionType, ParsedDocument
from app.schemas.qa import DisclaimerBlock, StructuredSummary, SummarySection
from app.schemas.retrieval import RetrievedPassage
from app.tools.deadline_extractor import extract_deadlines_from_document

@dataclass
class _PreservedLegalUnit:
    """Retain legal content together with its original source metadata."""

    original_text: str
    paragraph_id: str
    page_number: int
    section_type: LegalSectionType
    is_significant: bool = False
    preservation_reason: Optional[str] = None

@dataclass(frozen=True)
class _FinalOrderDirection:
    """Internal direction record retaining exact text and source provenance."""

    direction_number: Optional[str]
    responsible_parties: List[str]
    action: Optional[str]
    amount_expressions: List[str]
    liability_type: Optional[str]
    conditions: List[str]
    interest_details: List[str]
    deadline_details: List[str]
    source_paragraph_ids: List[str]
    original_text: str

def _format_review_evidence(
    paragraphs: List[ExtractedParagraph],
) -> str:
    """Format original paragraphs with IDs for source-grounded review."""
    ordered_paragraphs = sorted(
        paragraphs,
        key=lambda paragraph: paragraph.order_index,
    )

    evidence_lines = []

    for paragraph in ordered_paragraphs:
        clean_text = sanitize_untrusted_text(
            paragraph.original_text
        ).strip()

        if not clean_text:
            continue

        evidence_lines.append(
            f"[{paragraph.paragraph_id}] {clean_text}"
        )

    return "\n".join(evidence_lines)


def _liability_markers(text: str) -> set[str]:
    """Identify explicit liability classifications in legal text."""
    patterns = {
        "joint": r"\b(?:jointly|joint\s+liability|jointly\s+liable|joint\s+and\s+several)\b",
        "several": r"\b(?:severally|several\s+liability|joint\s+and\s+several)\b",
        "individual": r"\b(?:individually|individual(?:ly)?\s+liable|individual\s+liability|separately\s+liable)\b",
    }

    clean = sanitize_untrusted_text(text)

    return {
        marker
        for marker, pattern in patterns.items()
        if re.search(pattern, clean, re.IGNORECASE)
    }

def _interest_basis_markers(text: str) -> set[str]:
    """Identify explicit interest calculation bases in legal text."""
    patterns = {
        "per_annum": r"\b(?:per\s+annum|per\s+year|p\.?a\.?)\b",
        "per_month": r"\b(?:per\s+month|monthly)\b",
        "per_day": r"\b(?:per\s+day|daily)\b",
    }

    clean = sanitize_untrusted_text(text)

    return {
        marker
        for marker, pattern in patterns.items()
        if re.search(pattern, clean, re.IGNORECASE)
    }

def _deadline_trigger_markers(text: str) -> set[str]:
    """Identify explicit events from which a deadline is calculated."""
    patterns = {
        "receipt": r"\b(?:(?:from|upon)\s+(?:the\s+)?(?:date\s+of\s+)?(?:receipt|receiving)|within\s+\w+\s+(?:days?|weeks?|months?)\s+of\s+receipt)\b",
        "service": r"\b(?:(?:from|upon)\s+(?:the\s+)?(?:date\s+of\s+)?service|within\s+\w+\s+(?:days?|weeks?|months?)\s+of\s+service)\b",
        "order_date": r"\b(?:from|after)\s+(?:the\s+)?date\s+of\s+(?:this\s+)?order\b|\bhereof\b",
        "notice": r"\bafter\s+(?:service\s+of\s+)?notice\b",
    }
    clean = sanitize_untrusted_text(text)
    return {
        marker
        for marker, pattern in patterns.items()
        if re.search(pattern, clean, re.IGNORECASE)
    }


def _normalize_evidence_text(text: str) -> str:
    """Normalize whitespace only, retaining every source word and number."""
    return re.sub(r"\s+", " ", sanitize_untrusted_text(text)).strip()


def _is_review_proposal_supported(
    proposed_text: str,
    source_text: str,
) -> bool:
    """Require strong textual, numeric, and liability support for a review proposal."""
    proposed = sanitize_untrusted_text(proposed_text).strip()
    source = sanitize_untrusted_text(source_text).strip()

    if not proposed or not source:
        return False

    passage = RetrievedPassage(
        chunk_id="summary_review_validation",
        document_id="summary_review_validation",
        page_number=1,
        paragraph_id="summary_review_validation",
        original_text=source,
        source_type="user_document",
    )

    # A review proposal may combine separate source directions. Verify each
    # coordinated action independently before the association checks below.
    clauses = re.split(
        r"\s+and\s+(?=(?:pay|refund|reimburse|deposit|file|submit)\b)", proposed, flags=re.I
    )
    for clause in clauses:
        score, supported = _score_passage_support(clause, passage)
        if not supported or score < 0.65:
            return False

    if not _numbers(proposed).issubset(_numbers(source)):
        return False

    if not _currency_numbers(proposed).issubset(_currency_numbers(source)):
        return False
    source_party_amounts = _party_amount_associations(source)
    proposed_party_amounts = _party_amount_associations(proposed)

    # Check both directions: proposals cannot invent or swap a payer/amount
    # pair, or mention a source-associated amount without retaining its payer.
    for party, amounts in proposed_party_amounts.items():
        if party not in source_party_amounts:
            return False
        if not amounts.issubset(source_party_amounts[party]):
            return False

    proposed_numeric_values = _numbers(proposed)
    for party, amounts in source_party_amounts.items():
        for amount in amounts:
            # If a proposal mentions a source-associated amount, it must keep
            # the corresponding payer attached to that amount. This also
            # catches proposals that repeat the number without a currency sign.
            if amount in proposed_numeric_values and amount not in proposed_party_amounts.get(party, set()):
                return False

    if not _section_refs(proposed).issubset(_section_refs(source)):
        return False

    source_liability = _liability_markers(source)
    proposed_liability = _liability_markers(proposed)
    proposal_discusses_liability = bool(
        re.search(r"\b(?:liable|liability|respondents?|defendants?|pay|refund)\b", proposed, re.IGNORECASE)
    )
    if proposed_liability and not proposed_liability.issubset(source_liability):
        return False
    if source_liability and proposal_discusses_liability and not source_liability.issubset(proposed_liability):
        return False

    source_interest_basis = _interest_basis_markers(source)
    proposed_interest_basis = _interest_basis_markers(proposed)
    proposal_discusses_interest = bool(re.search(r"\binterest\b", proposed, re.IGNORECASE))
    if proposed_interest_basis and not proposed_interest_basis.issubset(source_interest_basis):
        return False
    if source_interest_basis and proposal_discusses_interest and not source_interest_basis.issubset(proposed_interest_basis):
        return False

    source_triggers = _deadline_trigger_markers(source)
    proposed_triggers = _deadline_trigger_markers(proposed)
    proposal_discusses_deadline = bool(
        re.search(r"\b(?:within|deadline|days?|weeks?|months?|comply|payment)\b", proposed, re.IGNORECASE)
    )
    if source_triggers and proposal_discusses_deadline and not source_triggers.issubset(proposed_triggers):
        return False

    return True

def _review_proposal_is_missing_from_summary(
    proposed_text: str,
    local_summary: str,
) -> bool:
    """Conservatively reject omission proposals already substantially covered."""
    proposed = _normalize_evidence_text(proposed_text).lower()
    summary = _normalize_evidence_text(local_summary).lower()
    if not proposed or not summary:
        return bool(proposed)
    if proposed in summary:
        return False

    stop_words = {
        "the", "and", "for", "with", "that", "this", "from", "was",
        "were", "are", "has", "have", "had", "shall", "must", "will",
        "into", "upon", "under", "their", "there", "hereby", "also",
        "such", "which", "who", "whom", "its", "his", "her",
    }
    token_pattern = re.compile(r"[a-z0-9]+(?:[.,][0-9]+)?", re.IGNORECASE)
    proposed_tokens = {
        token for token in token_pattern.findall(proposed)
        if len(token) > 2 and token not in stop_words
    }
    summary_tokens = {
        token for token in token_pattern.findall(summary)
        if len(token) > 2 and token not in stop_words
    }
    if not proposed_tokens:
        return False

    overlap = len(proposed_tokens & summary_tokens) / len(proposed_tokens)
    proposed_numbers = _numbers(proposed_text)
    numbers_already_present = proposed_numbers.issubset(_numbers(local_summary))
    proposed_currency = _currency_numbers(proposed_text)
    currency_already_present = proposed_currency.issubset(_currency_numbers(local_summary))

    # A high content-token overlap plus preserved numeric facts is a strong
    # signal that Gemini has paraphrased existing summary content, not found
    # a genuine omission. This deliberately favours avoiding duplicate claims.
    if overlap >= 0.72 and numbers_already_present and currency_already_present:
        return False
    return True


def _parse_summary_review_response(
    response: str,
    paragraphs: List[ExtractedParagraph],
    local_summary: Optional[str] = None,
) -> Optional[List[Dict[str, object]]]:
    """Parse review findings and retain only proposals grounded in source evidence."""
    # Gemini commonly wraps JSON in a Markdown code fence.
    if isinstance(response, str):
        fenced = re.fullmatch(r"\s*```(?:json)?\s*(.*?)\s*```\s*", response, re.DOTALL | re.IGNORECASE)
        if fenced:
            response = fenced.group(1)
    try:
        payload = json.loads(response)
    except (TypeError, json.JSONDecodeError):
        return None

    if not isinstance(payload, dict) or set(payload.keys()) != {"findings"}:
        return None

    findings = payload["findings"]

    if not isinstance(findings, list):
        return None

    allowed_types = {
        "omission",
        "correction",
        "contradiction",
        "clarity",
    }

    required_fields = {
        "type",
        "issue",
        "current_text",
        "proposed_text",
        "supporting_evidence",
        "source_paragraph_ids",
        "critical_fact",
    }

    source_by_id = {
        paragraph.paragraph_id: sanitize_untrusted_text(
            paragraph.original_text
        ).strip()
        for paragraph in paragraphs
    }

    validated_findings: List[Dict[str, object]] = []

    for finding in findings:
        if not isinstance(finding, dict):
            return None

        if set(finding.keys()) != required_fields:
            return None

        if (
            not isinstance(finding["type"], str)
            or finding["type"] not in allowed_types
        ):
            return None

        for field in (
            "issue",
            "current_text",
            "proposed_text",
            "supporting_evidence",
        ):
            if not isinstance(finding[field], str):
                return None

        if not finding["issue"].strip():
            return None

        if not finding["supporting_evidence"].strip():
            return None

        if not isinstance(finding["critical_fact"], bool):
            return None

        source_ids = finding["source_paragraph_ids"]

        if (
            not isinstance(source_ids, list)
            or not source_ids
            or not all(
                isinstance(source_id, str) and source_id.strip()
                for source_id in source_ids
            )
            or len(source_ids) != len(set(source_ids))
        ):
            return None

        if any(source_id not in source_by_id for source_id in source_ids):
            return None

        # Combine cited paragraphs in document order. A valid legal proposition
        # can depend on facts distributed across more than one paragraph.
        cited_paragraphs = sorted(
            (p for p in paragraphs if p.paragraph_id in source_ids),
            key=lambda paragraph: paragraph.order_index,
        )
        combined_source = "\n".join(
            source_by_id[paragraph.paragraph_id]
            for paragraph in cited_paragraphs
            if source_by_id[paragraph.paragraph_id]
        )
        supporting_evidence = _normalize_evidence_text(
            finding["supporting_evidence"]
        )
        normalized_combined_source = _normalize_evidence_text(combined_source)

        if not supporting_evidence or supporting_evidence not in normalized_combined_source:
            return None

        # Reject only this finding if its proposed wording is not supported by
        # the complete set of cited source paragraphs.
        proposed_text = finding["proposed_text"].strip()

        if (
            finding["type"] == "omission"
            and proposed_text
            and local_summary is not None
            and not _review_proposal_is_missing_from_summary(
                proposed_text,
                local_summary,
            )
        ):
            continue

        if not proposed_text:
            # Keep evidence-backed uncertainty findings for the summary's
            # uncertainty notes; they must never alter generated content.
            validated_findings.append(finding)
            continue

        if not _is_review_proposal_supported(proposed_text, combined_source):
            continue

        validated_findings.append(finding)

    return validated_findings

_SECTION_SPECS: List[Tuple[str, str, List[LegalSectionType], bool, int]] = [
    ("document_identification", "1. Document Identification & Case Background", [LegalSectionType.CASE_DETAILS], False, 8),
    ("facts", "3. Facts of the Case", [LegalSectionType.FACTS], True, 14),
    ("legal_issues", "4. Legal Issues", [LegalSectionType.ISSUES], True, 8),
    ("arguments", "5. Arguments of the Parties", [LegalSectionType.ARGUMENTS], False, 10),
    ("evidence", "6. Evidence Considered", [LegalSectionType.EVIDENCE], False, 12),
    ("findings", "7. Court / Commission Findings", [LegalSectionType.FINDINGS], False, 10),
    ("court_reasoning", "8. Court Reasoning", [LegalSectionType.COURT_REASONING], True, 10),
    ("relief_claimed", "9. Relief Originally Claimed", [LegalSectionType.RELIEF_CLAIMED], False, 8),
    ("final_order", "10. Final Order & Directions", [LegalSectionType.FINAL_ORDER], True, 25),
    ("important_dates", "11. Important Dates & Deadlines", [LegalSectionType.IMPORTANT_DATES], False, 12),
    ("relevant_laws", "12. Relevant Laws and Sections", [LegalSectionType.RELEVANT_LAWS], True, 8),
]

_EXHIBIT_LINE_RE = re.compile(r"^(?:Ex\.?\s*|Exhibit\s+|Annexure\s+)?(?:C|OP|R|P|A)-\d+\b\s*[:\-\s]", re.IGNORECASE)
_PARTY_ROLE_RE = re.compile(
    r"\b(?:Complainant|Petitioner|Appellant|Opposite\s+Part(?:y|ies)|Respondent|Defendant|OP\s*\d*|Versus|Vs\.?)\b",
    re.IGNORECASE,
)
_ORDER_AMOUNT_RE = re.compile(r"(?:Rs\.?\s*[\d,]+(?:\.\d+)?(?:/-)?|₹\s*[\d,]+(?:\.\d+)?)", re.IGNORECASE)

_LAW_RE = re.compile(
    r"\b(?:(?:Section|Sec\.|Article|Art\.|Order|Rule)\s+\d+(?:\([0-9A-Za-z]+\))*|"
    r"[A-Z][A-Za-z0-9,\s&()-]+Act,?\s*\d{4})\b",
    re.IGNORECASE,
)
_ORDER_HINT_RE = re.compile(
    r"\b(?:is\s+hereby\s+(?:ordered|directed)|hereby\s+ordered|"
    r"(?:opposite\s+part(?:y|ies)|respondents?|defendants?)\s+(?:is|are)\s+directed\s+to|"
    r"(?:complaint|appeal|petition)\s+is\s+(?:partly\s+)?(?:allowed|dismissed|disposed\s+of)|"
    r"you\s+are\s+hereby\s+called\s+upon)\b",
    re.IGNORECASE,
)
_INFO_HINT_RE = re.compile(
    r"(?:Rs\.?\s*[\d,]+|₹\s*[\d,]+|\bSection\s+\d+|\b\d{4}\b|"
    r"\bdirected\b|\bordered\b|\ballowed\b|\bdismissed\b|\bwithin\s+\d+\s+days\b)",
    re.IGNORECASE,
)

_OUTCOME_RE = re.compile(
    r"\b(complaint|appeal|petition|application|suit)\b[^.;]{0,60}?\b(?:is|stands)\s+(?:hereby\s+)?"
    r"(partly\s+|partially\s+)?(allowed|dismissed|disposed\s+of|decreed)\b",
    re.IGNORECASE,
)

def _legal_preservation_reason(
    text: str,
    section_key: str,
) -> Optional[str]:
    """Identify legal content that should be retained during local summarization."""
    clean = sanitize_untrusted_text(text).strip()

    if not clean or _is_bare_heading(clean):
        return None

    # Never discard non-heading content from the final order.
    if section_key == "final_order":
        return "final_order_content"

    if _ORDER_HINT_RE.search(clean):
        return "court_direction"

    if _ORDER_AMOUNT_RE.search(clean):
        return "monetary_amount"

    if _LAW_RE.search(clean):
        return "legal_provision"

    if re.search(r"\b(?:interest|rate of interest|per annum)\b", clean, re.IGNORECASE):
        return "interest_details"

    if re.search(
        r"\b(?:jointly|severally|joint and several|individually liable|"
        r"joint liability|individual liability)\b",
        clean,
        re.IGNORECASE,
    ):
        return "liability_details"

    if re.search(
        r"\b(?:within\s+\d+\s+days?|within\s+\d+\s+months?|"
        r"subject to|provided that|conditioned upon|"
        r"from the date of|with effect from)\b",
        clean,
        re.IGNORECASE,
    ):
        return "deadline_or_condition"

    return None

def _collect_preserved_legal_units(
    paragraphs: List[ExtractedParagraph],
    section_key: str,
) -> List[_PreservedLegalUnit]:
    """Collect legally significant paragraphs with their original source metadata."""
    preserved: List[_PreservedLegalUnit] = []

    for paragraph in sorted(paragraphs, key=lambda p: p.order_index):
        reason = _legal_preservation_reason(
            paragraph.original_text,
            section_key,
        )

        if reason is None:
            continue

        preserved.append(
            _PreservedLegalUnit(
                original_text=paragraph.original_text,
                paragraph_id=paragraph.paragraph_id,
                page_number=paragraph.page_number,
                section_type=paragraph.section_type,
                is_significant=True,
                preservation_reason=reason,
            )
        )

    return preserved

def _is_bare_heading(text: str) -> bool:
    s = text.strip()
    if not s:
        return True
    if len(s) <= 85 and (s.endswith(":") or (s.isupper() and len(s.split()) <= 10)):
        return True
    return False


def _extractive_section_summary(
    paragraphs_text: List[str],
    max_sentences: int = 4,
    preserve_lines: bool = False,
) -> str:
    body_chunks = [sanitize_untrusted_text(t) for t in paragraphs_text if t.strip() and not _is_bare_heading(t)]
    if not body_chunks:
        body_chunks = [sanitize_untrusted_text(t) for t in paragraphs_text if t.strip()]
    joined = "\n".join(body_chunks)
    sentences = [s for s in split_legal_sentences(joined) if not _is_bare_heading(s)]
    if not sentences:
        return joined[:800]
    sep = "\n" if preserve_lines else " "
    if len(sentences) <= max_sentences:
        return sep.join(sentences)

    # Rank sentences by legal information density while preserving reading order
    scored = []
    for idx, sent in enumerate(sentences):
        hits = len(_INFO_HINT_RE.findall(sent))
        is_numbered = 1.2 if re.match(r"^\d{1,2}\.\s+", sent) else 0.0
        len_bonus = 0.5 if 40 <= len(sent) <= 280 else 0.0
        scored.append((hits + is_numbered + len_bonus + (0.2 if idx == 0 else 0.0), idx, sent))
    top_indices = {idx for _sc, idx, _s in sorted(scored, key=lambda x: x[0], reverse=True)[:max_sentences]}
    chosen = [sent for idx, sent in enumerate(sentences) if idx in top_indices]
    return sep.join(chosen)


def _local_hierarchical_section_summary(
    paragraphs_text: List[str],
    max_sentences: int = 4,
    batch_size: int = 10,
    preserve_lines: bool = False,
    preserve_all: bool = False,
) -> str:
    """Create a local two-stage summary using deterministic map/reduce."""
    if not paragraphs_text:
        return ""

    if batch_size < 1:
        raise ValueError("batch_size must be at least 1")

    if preserve_all:
        separator = "\n" if preserve_lines else " "
        preserved = [
            sanitize_untrusted_text(text).strip()
            for text in paragraphs_text
            if text.strip()
        ]
        return separator.join(preserved)

    # MAP: summarize each batch independently.
    batch_summaries: List[str] = []

    for start in range(0, len(paragraphs_text), batch_size):
        batch = paragraphs_text[start : start + batch_size]

        mapped = _extractive_section_summary(
            batch,
            max_sentences=max_sentences,
            preserve_lines=preserve_lines,
        )

        if mapped.strip():
            batch_summaries.append(mapped)

    if not batch_summaries:
        return ""

    if len(batch_summaries) == 1:
        return batch_summaries[0]

    # REDUCE: combine all batch summaries without discarding legal information.
    separator = "\n" if preserve_lines else " "
    return separator.join(batch_summaries)

def _collect_final_order_directions(
    paragraphs: List[ExtractedParagraph],
) -> List[_FinalOrderDirection]:
    """Create conservative internal records for explicit final-order units.

    Only clearly formatted numbered or lettered list units are split within a
    paragraph. Other text is retained as one source unit rather than guessing
    where a direction ends.
    """
    records: List[_FinalOrderDirection] = []
    direction_start = re.compile(
        r"(?<!\S)(\d{1,2}[.)]|\([a-z]\)|[a-z][.)]|\([ivxlcdm]+\))\s+",
        re.IGNORECASE,
    )
    condition_re = re.compile(
        r"\b(?:subject\s+to|provided\s+that|within\s+\d+\s+(?:days?|months?|weeks?)|"
        r"from\s+(?:the\s+)?(?:date\s+of\s+)?(?:receipt|service|this\s+order))\b[^.;]*",
        re.IGNORECASE,
    )
    action_re = re.compile(
        r"\b(refund|reimburse|pay|deposit|compensate|repair|replace|deliver|return|"
        r"dismiss|allow|dispose|withdraw|execute|comply)\b",
        re.IGNORECASE,
    )

    for paragraph in sorted(paragraphs, key=lambda item: item.order_index):
        text = sanitize_untrusted_text(paragraph.original_text).strip()
        if not text or _is_bare_heading(text):
            continue

        markers = list(direction_start.finditer(text))
        units: List[Tuple[Optional[str], str]] = []
        if len(markers) >= 2 and markers[0].start() <= 2:
            for index, marker in enumerate(markers):
                end = markers[index + 1].start() if index + 1 < len(markers) else len(text)
                marker_value = marker.group(1)
                direction_number = (
                    marker_value.rstrip(".)")
                    if marker_value[0].isdigit()
                    else marker_value
                )
                units.append((direction_number, text[marker.start():end].strip()))
        else:
            units.append((None, text))

        for direction_number, unit_text in units:
            associations = _party_amount_associations(unit_text)
            liability = _liability_markers(unit_text)
            if "joint" in liability and "several" in liability:
                liability_type = "joint_and_several"
            elif "joint" in liability:
                liability_type = "joint"
            elif "several" in liability:
                liability_type = "several"
            elif "individual" in liability:
                liability_type = "individual"
            else:
                liability_type = None

            sentences = split_legal_sentences(unit_text)
            interest_details = [
                sentence for sentence in sentences
                if re.search(r"\binterest\b", sentence, re.IGNORECASE)
            ]
            deadline_details = [
                sentence for sentence in sentences
                if re.search(
                    r"\b(?:within|not\s+later\s+than|on\s+or\s+before|from\s+receipt|upon\s+receipt|by\s+\d{1,2})\b",
                    sentence,
                    re.IGNORECASE,
                )
            ]
            action_match = action_re.search(unit_text)

            records.append(
                _FinalOrderDirection(
                    direction_number=direction_number,
                    responsible_parties=sorted(associations),
                    action=action_match.group(1).lower() if action_match else None,
                    amount_expressions=list(dict.fromkeys(_ORDER_AMOUNT_RE.findall(unit_text))),
                    liability_type=liability_type,
                    conditions=[match.group(0).strip() for match in condition_re.finditer(unit_text)],
                    interest_details=interest_details,
                    deadline_details=deadline_details,
                    source_paragraph_ids=[paragraph.paragraph_id],
                    original_text=unit_text,
                )
            )

    return records


def _final_order_records_preserve_source(
    paragraphs: List[ExtractedParagraph],
    records: List[_FinalOrderDirection],
) -> bool:
    """Check that structured direction records retain every source paragraph and amount."""
    source_paragraphs = [
        paragraph for paragraph in sorted(paragraphs, key=lambda item: item.order_index)
        if paragraph.original_text.strip() and not _is_bare_heading(paragraph.original_text)
    ]
    if not source_paragraphs or not records:
        return not source_paragraphs and not records

    source_ids = {paragraph.paragraph_id for paragraph in source_paragraphs}
    record_ids = {pid for record in records for pid in record.source_paragraph_ids}
    if not source_ids.issubset(record_ids):
        return False

    for record in records:
        if not _normalize_evidence_text(record.original_text):
            return False
        if any(amount not in record.original_text for amount in record.amount_expressions):
            return False
        if sorted(_party_amount_associations(record.original_text)) != record.responsible_parties:
            return False
        if record.action and not re.search(rf"\b{re.escape(record.action)}\b", record.original_text, re.IGNORECASE):
            return False
        if record.liability_type:
            markers = _liability_markers(record.original_text)
            expected_liability = {
                "joint_and_several": {"joint", "several"},
                "joint": {"joint"},
                "several": {"several"},
                "individual": {"individual"},
            }.get(record.liability_type, set())
            if not expected_liability.issubset(markers):
                return False
        if any(detail not in record.original_text for detail in record.interest_details):
            return False
        if any(detail not in record.original_text for detail in record.deadline_details):
            return False
        if any(condition not in record.original_text for condition in record.conditions):
            return False

    source_amounts = {
        amount for paragraph in source_paragraphs
        for amount in _ORDER_AMOUNT_RE.findall(paragraph.original_text)
    }
    recorded_amounts = {
        amount for record in records for amount in record.amount_expressions
    }
    return source_amounts.issubset(recorded_amounts)


def _build_local_section_baseline(
    paragraphs: List[ExtractedParagraph],
    section_key: str,
    max_sentences: int = 4,
    preserve_lines: bool = False,
) -> str:
    """Build a local summary while retaining legally significant source paragraphs."""
    ordered_paragraphs = sorted(
        paragraphs,
        key=lambda paragraph: paragraph.order_index,
    )

    body_paragraphs = [
        paragraph
        for paragraph in ordered_paragraphs
        if paragraph.original_text.strip()
        and not _is_bare_heading(paragraph.original_text)
    ]

    if not body_paragraphs:
        return ""

    # Final-order content must never be compressed or discarded.
    if section_key == "final_order":
        direction_records = _collect_final_order_directions(body_paragraphs)
        if _final_order_records_preserve_source(body_paragraphs, direction_records):
            return "\n".join(
                direction.original_text
                for direction in direction_records
            )
        # If structured extraction ever fails its source-retention checks,
        # fall back to the complete original paragraph text, never a partial order.
        return "\n".join(paragraph.original_text for paragraph in body_paragraphs)

    preserved_units = _collect_preserved_legal_units(
        body_paragraphs,
        section_key,
    )

    preserved_ids = {
        unit.paragraph_id
        for unit in preserved_units
    }

    baseline_parts: List[str] = []
    ordinary_group: List[str] = []

    def flush_ordinary_group() -> None:
        if not ordinary_group:
            return

        summarized = _local_hierarchical_section_summary(
            ordinary_group,
            max_sentences=max_sentences,
            batch_size=10,
            preserve_lines=preserve_lines,
        )

        if summarized.strip():
            baseline_parts.append(summarized.strip())

        ordinary_group.clear()

    for paragraph in body_paragraphs:
        original_text = sanitize_untrusted_text(
            paragraph.original_text
        ).strip()

        if paragraph.paragraph_id in preserved_ids:
            # Summarize preceding ordinary paragraphs before preserving this one.
            flush_ordinary_group()

            # Retain legally significant content in its original form.
            baseline_parts.append(original_text)
        else:
            # Group consecutive ordinary paragraphs for contextual summarization.
            ordinary_group.append(original_text)

    # Process any remaining ordinary paragraphs.
    flush_ordinary_group()

    return "\n".join(baseline_parts)

def _date_summary_section(items, parsed_doc: ParsedDocument, translate) -> Optional[SummarySection]:
    """Render the same reconciled records returned by the deadlines API."""
    if not items:
        return None
    groups = (
        ("Explicit deadlines", DateCategory.EXPLICIT_DEADLINE),
        ("Relative deadlines", DateCategory.RELATIVE_DEADLINE),
        ("Event-dependent obligations", DateCategory.EVENT_DEPENDENT_DEADLINE),
        ("Scheduled proceedings", DateCategory.FUTURE_HEARING_DATE),
        ("Interest calculation dates", DateCategory.INTEREST_CALCULATION_DATE),
        ("Historical dates", DateCategory.PAST_DATE),
        ("Uncertain dates", DateCategory.UNCERTAIN_DATE),
        ("Rule-dependent periods", DateCategory.RULE_INFERRED_DEADLINE),
    )
    paragraphs = {p.paragraph_id: p for p in parsed_doc.paragraphs}
    lines, citations, seen = [], [], set()
    for title, category in groups:
        matches = [d for d in items if d.category == category]
        if not matches:
            continue
        lines.append(title + ":")
        for d in matches:
            details = [d.original_expression]
            if d.related_expressions:
                details.extend(d.related_expressions)
            if d.responsible_party:
                details.append("Party: " + d.responsible_party)
            if d.action:
                details.append("Action: " + d.action)
            if d.reference_date:
                details.append("Reference date: " + d.reference_date)
            if d.trigger_event:
                details.append("Reference: " + d.trigger_event)
            if d.interest_rate:
                details.append("Rate: " + d.interest_rate)
            if d.principal:
                details.append("Principal: " + d.principal)
            if d.interest_end:
                details.append(d.interest_end)
            if d.category == DateCategory.RELATIVE_DEADLINE and d.normalized_date:
                details.append("Calculated calendar date: " + d.normalized_date)
            if d.requires_external_verification:
                details.append("Verify: " + d.reason)
            lines.append("- " + " · ".join(details))
            for source in d.evidence:
                p = paragraphs.get(source.paragraph_id)
                if not p or p.paragraph_id in seen:
                    continue
                seen.add(p.paragraph_id)
                citations.append(Citation(
                    citation_id=f"sum_dates_{len(citations) + 1}", source_document=parsed_doc.document_id,
                    page_number=p.page_number, paragraph_id=p.paragraph_id,
                    original_source_text=p.original_text, source_type="user_document",
                ))
    content = "\n".join(lines)
    return SummarySection(key="important_dates", title="11. Important Dates & Deadlines",
                          content=content, translated_content=translate(content), citations=citations)


def _build_practical_meaning_text(
    order_sec: Optional[SummarySection],
    findings_sec: Optional[SummarySection],
    deadline_items: List[Any],
    full_text: str,
    doc_type: LegalDocumentType = LegalDocumentType.GENERAL_LEGAL,
) -> str:
    """Synthesize a plain-language citizen guide tailored to legal genre without copying Final Order verbatim."""
    parts: List[str] = []
    if doc_type == LegalDocumentType.LEGAL_NOTICE:
        parts.append(
            "In practical terms: This is a pre-litigation Legal Notice (a formal demand, not a binding court order). "
            "If you received it, verify the sender's demand amount and response timeline before replying or settling."
        )
    elif doc_type == LegalDocumentType.FIR_REPORT:
        parts.append(
            "In practical terms: This is a First Information Report (FIR) registering police investigation details—it is not a conviction or court judgment. "
            "Check the listed sections, informant/accused entries, and consult an advocate or DLSA for anticipatory bail or legal aid."
        )
    elif doc_type == LegalDocumentType.RENTAL_AGREEMENT:
        parts.append(
            "In practical terms: This is a Rental / Leave & License agreement setting contractual obligations (rent, security deposit, lock-in, and termination notice). "
            "Verify notice periods and deposit-refund conditions before vacating or renewing."
        )
    elif order_sec:
        order_body = order_sec.content
        # State an outcome only when the order names exactly one, using its own noun.
        outcomes = {
            (noun.lower(), bool(partly), verb.lower())
            for noun, partly, verb in _OUTCOME_RE.findall(re.sub(r"\bNo\.", "No", order_body))
        }
        if len(outcomes) == 1:
            noun, partly, verb = next(iter(outcomes))
            outcome_phrase = f"The {noun} was {'partly ' if partly else ''}{' '.join(verb.split())}."
        else:
            outcome_phrase = "Read the final order below for the outcome and the directions given."

        numbered_dirs = re.findall(r"(?:^|\n|\s)(\d{1,2})\.\s+", order_body)
        amounts = list(dict.fromkeys(_ORDER_AMOUNT_RE.findall(order_body)))
        detail_bits: List[str] = [outcome_phrase]
        if numbered_dirs:
            detail_bits.append(f"The order sets out {len(numbered_dirs)} numbered direction(s).")
        if amounts:
            detail_bits.append(
                "Financial liabilities ordered in the decision involve amounts: " + ", ".join(amounts[:6]) + "."
            )
        parts.append("In practical terms: " + " ".join(detail_bits))
    else:
        parts.append(
            "No final-order section was identified. Check the original text for directions or demands."
        )

    if findings_sec and order_sec:
        parts.append("Review Section 7 (Findings) & Section 8 (Court Reasoning) to see why liability was established.")

    actionable_deadlines = [
        d
        for d in deadline_items
        if d.category
        in (
            DateCategory.EXPLICIT_DEADLINE,
            DateCategory.RELATIVE_DEADLINE,
            DateCategory.EVENT_DEPENDENT_DEADLINE,
        )
    ]
    if actionable_deadlines:
        dl_summary = "; ".join(
            f"{d.responsible_party + ': ' if d.responsible_party else ''}"
            f"{d.action + ' — ' if d.action else ''}{d.original_expression}"
            f"{' (' + ', '.join(d.related_expressions) + ')' if d.related_expressions else ''}"
            f" ({d.category.value.replace('_', ' ')})"
            for d in actionable_deadlines
        )
        parts.append(f"Stated compliance periods: {dl_summary}. Verify whether they have been met.")
    hearings = [d.original_expression for d in deadline_items if d.category == DateCategory.FUTURE_HEARING_DATE]
    if hearings:
        parts.append("Scheduled proceedings: " + ", ".join(hearings) + ".")

    if any(d.category == DateCategory.EVENT_DEPENDENT_DEADLINE and
           re.search(r"receipt|receiv(?:e|es|ing|ed)", d.trigger_event or "", re.IGNORECASE)
           for d in deadline_items) and re.search(
               r"receipt\s+date\s+is\s+not\s+stated|actual\s+receipt\s+date\s+is\s+not\s+stated",
               full_text, re.IGNORECASE):
        parts.append(
            "The actual receipt date is not recorded in the text. Confirm the stated receipt trigger before calculating a due date."
        )

    parts.append(
        "Next steps: Keep certified order copies, invoices, and payment proofs safely; if unpaid or needing legal representation, contact a qualified advocate or NALSA Helpline 15100."
    )
    return "\n".join(parts)

def _review_local_section(
    title: str,
    local_summary: str,
    paragraphs: List[ExtractedParagraph],
    llm: LLMClient,
) -> Optional[List[Dict[str, object]]]:
    """Review a local summary using Gemini without changing the summary."""
    if not local_summary.strip() or not paragraphs:
        return None

    if llm.settings.llm_provider.strip().lower() != "gemini":
        return None

    evidence_text = _format_review_evidence(paragraphs)

    if not evidence_text:
        return None

    try:
        response, _provider, _error = llm.invoke_prompt_safe(
            SUMMARY_REVIEW_PROMPT,
            {
                "section_title": title,
                "local_summary": local_summary,
                "evidence_text": evidence_text,
            },
            allow_groq_fallback=False,
        )
    except RuntimeError:
        return None

    if not response:
        return None

    return _parse_summary_review_response(
        response,
        paragraphs,
        local_summary=local_summary,
    )

_NAME_TOKEN_RE = re.compile(r"\b[A-Z][A-Za-z'-]+")
_NON_NAME_WORDS = {"The", "This", "That", "These", "Those", "It", "He", "She", "They", "In", "On", "At", "A", "An", "As", "However"}


def _rewrite_preserves_facts(current_text: str, proposed_text: str) -> bool:
    """A rewrite may reword the summary but must not drop or flip any protected fact."""
    # Values may be corrected one for one (already validated against the source), never dropped.
    if any(len(check(proposed_text)) < len(check(current_text)) for check in (_numbers, _section_refs)):
        return False
    checks = (_liability_markers, _interest_basis_markers, _deadline_trigger_markers)
    if any(not check(current_text).issubset(check(proposed_text)) for check in checks):
        return False
    if bool(_NEGATION_RE.search(current_text)) != bool(_NEGATION_RE.search(proposed_text)):
        return False
    names = set(_NAME_TOKEN_RE.findall(current_text)) - _NON_NAME_WORDS
    return all(re.search(rf"\b{re.escape(n)}\b", proposed_text, re.IGNORECASE) for n in names)


def _apply_summary_review_findings(
    local_summary: str,
    findings: List[Dict[str, object]],
    section_key: str,
) -> str:
    """Apply only conservative, source-validated review suggestions."""
    if not local_summary.strip() or not findings:
        return local_summary

    # Never rewrite or append to the preserved original final-order content.
    if section_key == "final_order":
        return local_summary

    updated_summary = local_summary

    for finding in findings:
        proposed_text = str(finding["proposed_text"]).strip()

        if not proposed_text:
            continue

        finding_type = finding["type"]

        if finding_type == "omission":
            if proposed_text not in updated_summary:
                updated_summary = (
                    updated_summary.rstrip() + "\n" + proposed_text
                )

            continue

        current_text = str(finding["current_text"]).strip()

        # Corrections require an exact match with existing summary text.
        if (
            finding_type in ("correction", "contradiction", "clarity")
            and current_text
            and current_text in updated_summary
            and _rewrite_preserves_facts(current_text, proposed_text)
        ):
            updated_summary = updated_summary.replace(
                current_text,
                proposed_text,
                1,
            )

    return updated_summary

def _verify_section_citations(
    summary_text: str,
    candidate_paras: List[ExtractedParagraph],
    section_key: str,
    document_id: str,
    max_citations: int = 4,
) -> List[Citation]:
    """Attach only paragraphs that actually support claims in the section summary."""
    non_heading = [p for p in candidate_paras if not _is_bare_heading(p.original_text)] or candidate_paras
    passages = [
        RetrievedPassage(
            chunk_id=f"sum_p_{p.paragraph_id}",
            document_id=document_id,
            page_number=p.page_number,
            paragraph_id=p.paragraph_id,
            section_heading=p.section_heading,
            section_type=p.section_type.value,
            original_text=p.original_text,
            source_type="user_document",
        )
        for p in non_heading
    ]

    claims = split_legal_sentences(summary_text) or [summary_text]
    best_by_para: Dict[str, Tuple[float, ExtractedParagraph]] = {}

    for claim in claims:
        scored: List[Tuple[float, bool, ExtractedParagraph]] = []
        for p_obj, passage in zip(non_heading, passages):
            sc, ok = _score_passage_support(claim, passage)
            scored.append((sc, ok, p_obj))
        supported_scored = [item for item in scored if item[1] and item[0] >= 0.20]
        supported_scored.sort(key=lambda item: item[0], reverse=True)
        if supported_scored:
            sc, _ok, p_obj = supported_scored[0]
            prev = best_by_para.get(p_obj.paragraph_id)
            if prev is None or sc > prev[0]:
                best_by_para[p_obj.paragraph_id] = (sc, p_obj)

    ranked_hits = sorted(best_by_para.values(), key=lambda x: x[0], reverse=True)[:max_citations]
    return [
        Citation(
            citation_id=f"sum_{section_key}_{idx}",
            source_document=document_id,
            page_number=p_obj.page_number,
            paragraph_id=p_obj.paragraph_id,
            section_reference=p_obj.section_heading or p_obj.section_type.value,
            original_source_text=p_obj.original_text,
            source_type="user_document",
            relevance_score=round(sc, 4),
        )
        for idx, (sc, p_obj) in enumerate(ranked_hits, start=1)
    ]


def summarize_parsed_document(
    parsed_doc: ParsedDocument,
    target_language: str = "en",
    llm_client: Optional[LLMClient] = None,
) -> StructuredSummary:
    """Generate a hierarchical structured summary separating demands from final orders and verifying citations."""
    validate_language(target_language)
    llm = llm_client or LLMClient()

    if not parsed_doc.paragraphs:
        return StructuredSummary(
            document_id=parsed_doc.document_id,
            language=target_language,
            sections=[],
            uncertainties_and_missing_info=["No readable text was extracted from this document."],
            disclaimer=DisclaimerBlock(),
        )

    by_type: Dict[LegalSectionType, List[ExtractedParagraph]] = {}
    for p in parsed_doc.paragraphs:
        by_type.setdefault(p.section_type, []).append(p)

    sections: List[SummarySection] = []
    missing_notes: List[str] = []
    translation_fallback_noted = False

    def _translate_if_needed(txt: str) -> Optional[str]:
        nonlocal translation_fallback_noted
        if target_language == "en":
            return None
        res = translate_text(txt, target_lang=target_language, source_lang="en")
        if res.is_fallback and not translation_fallback_noted:
            translation_fallback_noted = True
        return res.translated_text

    only_unknown = set(by_type.keys()) == {LegalSectionType.UNKNOWN}

    if only_unknown:
        paras = by_type[LegalSectionType.UNKNOWN]
        # Step 1: Generate the document overview locally.
        text_summary = _build_local_section_baseline(
            paras,
            "overview",
            max_sentences=5,
        )

        # Step 2: Let Gemini review the local overview.
        review_findings = _review_local_section(
            "Document Overview",
            text_summary,
            paras,
            llm,
        )

        # Step 3: Apply only validated review suggestions.
        if review_findings:
            text_summary = _apply_summary_review_findings(
                text_summary,
                review_findings,
                "overview",
            )
            missing_notes.extend(
                f"Unresolved review concern in Document Overview: {finding['issue']}"
                for finding in review_findings
                if finding.get("critical_fact") is True
                and not str(finding.get("proposed_text", "")).strip()
            )
        citations = _verify_section_citations(text_summary, paras, "overview", parsed_doc.document_id)
        sections.append(
            SummarySection(
                key="document_overview",
                title="Document Overview (No Explicit Section Headings Detected)",
                content=text_summary,
                translated_content=_translate_if_needed(text_summary),
                citations=citations,
            )
        )
        date_items = extract_deadlines_from_document(parsed_doc).items
        date_section = _date_summary_section(date_items, parsed_doc, _translate_if_needed)
        if date_section:
            sections.append(date_section)
            practical = _build_practical_meaning_text(
                None, None, date_items, "\n".join(p.original_text for p in paras), parsed_doc.document_type
            )
            sections.append(SummarySection(
                key="practical_meaning", title="13. Practical Meaning for Citizens",
                content=practical, translated_content=_translate_if_needed(practical),
                citations=date_section.citations,
            ))
        missing_notes.append(
            "Explicit headings (e.g., Facts, Issues, Reasoning, Final Order) were not detected in this document; content is summarized directly from available paragraphs."
        )
    else:
        para_lookup = {p.paragraph_id: p for p in parsed_doc.paragraphs}
        deadline_res = extract_deadlines_from_document(parsed_doc)
        full_doc_text = "\n".join(p.original_text for p in parsed_doc.paragraphs)

        for key, title, sec_types, warn_if_absent, sec_max_sents in _SECTION_SPECS:
            matched_paras: List[ExtractedParagraph] = []
            for st in sec_types:
                matched_paras.extend(by_type.get(st, []))

            if key == "court_reasoning":
                # Never allow documentary exhibit rows (e.g. "C-1: ...") inside Court Reasoning
                matched_paras = [p for p in matched_paras if not _EXHIBIT_LINE_RE.match(p.original_text.strip())]
                if not matched_paras and by_type.get(LegalSectionType.FINDINGS):
                    matched_paras = [p for p in by_type[LegalSectionType.FINDINGS] if not _is_bare_heading(p.original_text)]

            if key == "important_dates":
                date_section = _date_summary_section(deadline_res.items, parsed_doc, _translate_if_needed)
                if date_section:
                    sections.append(date_section)
                continue

            # Conservative content scan ONLY when explicit section is missing (never pull RELIEF_CLAIMED into FINAL_ORDER!)
            if not matched_paras and key == "relevant_laws":
                matched_paras = [
                    p
                    for p in parsed_doc.paragraphs
                    if _LAW_RE.search(p.original_text) and not _is_bare_heading(p.original_text)
                ]
            elif not matched_paras and key == "final_order":
                matched_paras = [
                    p
                    for p in parsed_doc.paragraphs
                    if p.section_type not in (LegalSectionType.RELIEF_CLAIMED, LegalSectionType.ARGUMENTS, LegalSectionType.FACTS)
                    and _ORDER_HINT_RE.search(p.original_text)
                    and not _is_bare_heading(p.original_text)
                ]

            body_paras = [p for p in matched_paras if not _is_bare_heading(p.original_text)]
            if not body_paras:
                if warn_if_absent:
                    missing_notes.append(f"No explicit '{title.split('. ', 1)[-1]}' section was identified in the document.")
                continue

            preserve_lines = key in ("final_order", "evidence", "findings")

            # Step 1: NyayaSetu generates the primary summary locally.
            content = _build_local_section_baseline(
                body_paras,
                key,
                max_sentences=sec_max_sents,
                preserve_lines=preserve_lines,
            )

            # Final-order text is retained verbatim; review proposals are never
            # applied to it, so avoid a redundant model call for that section.
            review_findings = None
            if key != "final_order":
                review_findings = _review_local_section(
                    title,
                    content,
                    body_paras,
                    llm,
                )

            # Step 3: Apply only validated, conservative review suggestions.
            # Final-order content is protected by the application helper.
            if review_findings:
                content = _apply_summary_review_findings(
                    content,
                    review_findings,
                    key,
                )
                missing_notes.extend(
                    f"Unresolved review concern in {title}: {finding['issue']}"
                    for finding in review_findings
                    if finding.get("critical_fact") is True
                    and not str(finding.get("proposed_text", "")).strip()
                )

            citations = _verify_section_citations(
                content,
                body_paras,
                key,
                parsed_doc.document_id,
                max_citations=8 if key in ("final_order", "evidence", "facts") else 4,
            )

            sections.append(
                SummarySection(
                    key=key,
                    title=title,
                    content=content,
                    translated_content=_translate_if_needed(content),
                    citations=citations,
                )
            )

            # Immediately insert dedicated 2. Parties Involved right after Document Identification
            if key == "document_identification":
                party_lines = [
                    p.original_text.strip()
                    for p in parsed_doc.paragraphs
                    if p.section_type == LegalSectionType.CASE_DETAILS and _PARTY_ROLE_RE.search(p.original_text)
                ]
                if party_lines:
                    parties_text = "\n".join(list(dict.fromkeys(party_lines))[:6])
                    sections.append(
                        SummarySection(
                            key="parties_involved",
                            title="2. Parties Involved",
                            content=parties_text,
                            translated_content=_translate_if_needed(parties_text),
                            citations=_verify_section_citations(parties_text, body_paras, "parties_involved", parsed_doc.document_id),
                        )
                    )

        # 13. Practical Meaning in Simple Language: synthesized citizen guide (NOT verbatim final_order repeat!)
        order_sec = next((s for s in sections if s.key == "final_order"), None)
        findings_sec = next((s for s in sections if s.key == "findings"), None)
        dates_sec = next((s for s in sections if s.key == "important_dates"), None)
        practical_cits: List[Citation] = []
        if order_sec:
            practical_cits.extend(order_sec.citations[:2])
        if dates_sec:
            for cit in dates_sec.citations[:2]:
                if all(c.paragraph_id != cit.paragraph_id for c in practical_cits):
                    practical_cits.append(cit)

        practical_text = _build_practical_meaning_text(
            order_sec,
            findings_sec,
            deadline_res.items,
            full_doc_text,
            doc_type=getattr(parsed_doc, "document_type", LegalDocumentType.GENERAL_LEGAL),
        )
        sections.append(
            SummarySection(
                key="practical_meaning",
                title="13. Practical Meaning for Citizens",
                content=practical_text,
                translated_content=_translate_if_needed(practical_text),
                citations=practical_cits,
            )
        )

        if re.search(r"receipt\s+date\s+is\s+not\s+stated|actual\s+receipt\s+date\s+is\s+not\s+stated", full_doc_text, re.IGNORECASE):
            missing_notes.append("The actual date of receipt of the order by the opposite party/parties is not stated in the document.")

    for w in getattr(parsed_doc, "warnings", []):
        if w not in missing_notes:
            missing_notes.append(w)

    if parsed_doc.ocr_pages and not any("OCR" in n for n in missing_notes):
        missing_notes.append(
            f"Pages {parsed_doc.ocr_pages} were processed using OCR; verify exact numbers and names against the original scan."
        )

    if translation_fallback_noted:
        missing_notes.append(
            "Complete translation is unavailable or could not be verified for one or more sections; the English summary text is preserved for them."
        )

    if missing_notes:
        uncert_text = "\n".join(f"- {n}" for n in missing_notes)
        sections.append(
            SummarySection(
                key="uncertainties",
                title="14. Missing or Unverified Information",
                content=uncert_text,
                translated_content=_translate_if_needed(uncert_text),
                citations=[],
            )
        )

    return StructuredSummary(
        document_id=parsed_doc.document_id,
        language=target_language,
        sections=sections,
        uncertainties_and_missing_info=missing_notes,
        disclaimer=DisclaimerBlock(),
    )
