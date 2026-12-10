"""Deterministic NALSA / State Legal Services Authority eligibility rules engine (Part 11)."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Dict, Optional

from app.config import get_settings
from app.processing.languages import validate_language
from app.processing.translator import translate_text
from app.schemas.legal_aid import (
    CourtForum,
    EligibilityOutcome,
    LegalAidCheckRequest,
    LegalAidCheckResult,
)


def load_nalsa_rules(rules_path: Optional[Path] = None) -> Dict[str, Any]:
    path = rules_path or (get_settings().external_sources_dir / "nalsa_eligibility_rules.json")
    return json.loads(path.read_text(encoding="utf-8"))


def evaluate_legal_aid_eligibility(
    req: LegalAidCheckRequest,
    rules_path: Optional[Path] = None,
) -> LegalAidCheckResult:
    """Evaluate preliminary legal-aid eligibility deterministically from verified NALSA/SLSA rules."""
    validate_language(req.language)
    rules = load_nalsa_rules(rules_path)

    categories_map = {c["code"]: c for c in rules.get("categorical_exemptions", [])}
    cat_code = (req.eligibility_category or "none").strip().lower()
    state_input = req.state_or_ut.strip()

    state_ceilings: Dict[str, Dict[str, Any]] = rules.get("state_income_ceilings_inr", {})
    matched_state_key = next(
        (k for k in state_ceilings if k.lower() == state_input.lower()),
        None,
    )

    if req.court_forum == CourtForum.SUPREME_COURT:
        authority = rules.get("supreme_court_authority", "Supreme Court Legal Services Committee (SCLSC)")
        sources = list(rules.get("official_sources", []))
    elif matched_state_key:
        authority = state_ceilings[matched_state_key]["authority"]
        sources = list(dict.fromkeys([state_ceilings[matched_state_key]["source_url"], *rules.get("official_sources", [])]))
    else:
        authority = f"{state_input} State Legal Services Authority (SLSA) / District Legal Services Authority (DLSA)"
        sources = list(rules.get("official_sources", []))

    # 1. Categorical Section 12(a)-(g) exemption check (income-exempt)
    if cat_code != "none":
        if cat_code not in categories_map:
            return LegalAidCheckResult(
                outcome=EligibilityOutcome.MORE_INFO_REQUIRED,
                authority_name=authority,
                applicable_rule="Legal Services Authorities Act, 1987 — Section 12",
                satisfied_criteria=[],
                missing_or_uncertain_criteria=[
                    f"Unrecognized eligibility category '{req.eligibility_category}'. Select a verified Section 12 category or 'none'."
                ],
                plain_language_explanation=(
                    "We could not match the entered category to a verified Section 12 category. "
                    "Please choose a listed category or verify with NALSA Helpline 15100."
                ),
                required_documents=rules.get("general_income_required_documents", []),
                official_sources=sources,
            )

        cat = categories_map[cat_code]
        explanation = (
            f"Based on the entered category ({cat['label']}), the applicant appears to meet the categorical "
            f"eligibility criteria under {cat['section']} of the Legal Services Authorities Act, 1987, without an income ceiling. "
            f"Note: {rules['prima_facie_requirement']}"
        )
        translated = (
            translate_text(explanation, target_lang=req.language, source_lang="en").translated_text
            if req.language != "en"
            else None
        )
        return LegalAidCheckResult(
            outcome=EligibilityOutcome.APPEARS_TO_MEET,
            authority_name=authority,
            applicable_rule=f"Legal Services Authorities Act, 1987 — {cat['section']}",
            satisfied_criteria=[f"{cat['section']}: {cat['label']} (income-exempt category)"],
            missing_or_uncertain_criteria=[
                "Prima facie case assessment by the concerned Legal Services Authority (Section 13(1))."
            ],
            plain_language_explanation=explanation,
            translated_explanation=translated,
            required_documents=cat.get("required_documents", []),
            official_sources=sources,
        )

    # 2. Income-based Section 12(h) check
    if req.annual_income_inr is None:
        explanation = (
            "No income-exempt Section 12 category was selected, and annual income was not provided. "
            "Please enter your approximate annual income to check Section 12(h) thresholds."
        )
        translated = (
            translate_text(explanation, target_lang=req.language, source_lang="en").translated_text
            if req.language != "en"
            else None
        )
        return LegalAidCheckResult(
            outcome=EligibilityOutcome.MORE_INFO_REQUIRED,
            authority_name=authority,
            applicable_rule="Legal Services Authorities Act, 1987 — Section 12(h)",
            satisfied_criteria=[],
            missing_or_uncertain_criteria=["Annual income (in INR) is required for general Section 12(h) assessment."],
            plain_language_explanation=explanation,
            translated_explanation=translated,
            required_documents=rules.get("general_income_required_documents", []),
            official_sources=sources,
        )

    if req.court_forum == CourtForum.SUPREME_COURT:
        threshold = int(rules["supreme_court_ceiling_inr"])
        rule_name = "Section 12(h) — Supreme Court (SCLSC Central Ceiling)"
    elif matched_state_key:
        state_cfg = state_ceilings[matched_state_key]
        special_key = (req.special_status or "").strip().lower()
        special_map = state_cfg.get("special_categories", {})
        if special_key in special_map:
            threshold = int(special_map[special_key])
            rule_name = f"Section 12(h) — {matched_state_key} ({special_key} threshold)"
        else:
            threshold = int(state_cfg["general_ceiling_inr"])
            rule_name = f"Section 12(h) — {matched_state_key} SLSA Ceiling"
    else:
        # Never assume one threshold applies to every state
        explanation = (
            f"Verified state-specific Section 12(h) income ceiling data for '{req.state_or_ut}' is not loaded in this tool's local ruleset. "
            "State income ceilings vary across India. Please verify the current income limit with your State Legal Services Authority or call NALSA Helpline 15100."
        )
        translated = (
            translate_text(explanation, target_lang=req.language, source_lang="en").translated_text
            if req.language != "en"
            else None
        )
        return LegalAidCheckResult(
            outcome=EligibilityOutcome.MORE_INFO_REQUIRED,
            authority_name=authority,
            applicable_rule="Legal Services Authorities Act, 1987 — Section 12(h) (State threshold unverified)",
            satisfied_criteria=[],
            missing_or_uncertain_criteria=[
                f"Verified Section 12(h) annual income ceiling for {req.state_or_ut} is required before making a preliminary determination."
            ],
            plain_language_explanation=explanation,
            translated_explanation=translated,
            required_documents=rules.get("general_income_required_documents", []),
            official_sources=sources,
        )

    if req.annual_income_inr <= threshold:
        explanation = (
            f"Your stated annual income (Rs. {req.annual_income_inr:,}) is within the verified ceiling of Rs. {threshold:,} "
            f"for {authority}. You appear to meet the financial criteria under Section 12(h), subject to a prima facie case check under Section 13(1)."
        )
        translated = (
            translate_text(explanation, target_lang=req.language, source_lang="en").translated_text
            if req.language != "en"
            else None
        )
        return LegalAidCheckResult(
            outcome=EligibilityOutcome.APPEARS_TO_MEET,
            authority_name=authority,
            applicable_rule=rule_name,
            satisfied_criteria=[f"Annual income Rs. {req.annual_income_inr:,} <= Rs. {threshold:,} ceiling"],
            missing_or_uncertain_criteria=[
                "Income affidavit / certificate verification and Section 13(1) prima facie case review."
            ],
            plain_language_explanation=explanation,
            translated_explanation=translated,
            required_documents=rules.get("general_income_required_documents", []),
            official_sources=sources,
        )

    explanation = (
        f"Your stated annual income (Rs. {req.annual_income_inr:,}) exceeds the verified general ceiling of Rs. {threshold:,} "
        f"for {authority}, and no Section 12(a)-(g) exemption was selected. You do not appear to meet the listed free legal-aid criteria, "
        "though you may still check whether any special category or middle-income scheme (such as Supreme Court MIG Legal Aid) applies."
    )
    translated = (
        translate_text(explanation, target_lang=req.language, source_lang="en").translated_text
        if req.language != "en"
        else None
    )
    return LegalAidCheckResult(
        outcome=EligibilityOutcome.DOES_NOT_APPEAR_TO_MEET,
        authority_name=authority,
        applicable_rule=rule_name,
        satisfied_criteria=[],
        missing_or_uncertain_criteria=[
            f"Stated income Rs. {req.annual_income_inr:,} is above the Rs. {threshold:,} ceiling."
        ],
        plain_language_explanation=explanation,
        translated_explanation=translated,
        required_documents=rules.get("general_income_required_documents", []),
        official_sources=sources,
    )
