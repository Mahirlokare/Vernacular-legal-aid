# Annotation Guide & Data Separation Protocol

## 1. Purpose
This guide ensures both project team members annotate legal documents consistently to build a trustworthy evaluation dataset (`data/annotations/`).

## 2. Required Fields Per Annotated Document
For each selected document, record:
1. `document_id`: Exact ID matching `data/manifest.csv`.
2. `document_title`: Document title.
3. `facts`: Concise summary of the core undisputed facts stated in the document.
4. `legal_issues`: Key legal questions/disputes addressed.
5. `court_order_or_conclusion`: Final operative order, relief granted, or notice demand.
6. `important_dates`: List of `{date_text, normalized_date, category, paragraph_id}`.
7. `relevant_source_paragraphs`: Key paragraph IDs (`p_...`) supporting the facts and final order.
8. `reference_summary`: 4–7 sentence plain-language reference summary used for ROUGE / BERTScore / human comparison.
9. `qa_pairs`: List of citizen-style questions including:
   - **Answerable document questions** (with `expected_answer`, `expected_citations` `[paragraph_id]`, `question_type: "document_grounded"`, and optional `regional_translations`).
   - **Unanswerable questions** (`question_type: "unanswerable"`, `expected_behavior: "refusal"` — e.g., asking for facts not present in the document).
   - **External-rule questions** (`question_type: "requires_external_verification"` — e.g., asking about statutory limitation periods or appeal rules not stated verbatim in the document).

## 3. Consistency Rules for Both Annotators
- **Never invent information** not present in the document text.
- **Exact paragraph citations:** Record the exact `paragraph_id` and `page_number` where the evidence appears, not merely the document ID.
- **No automatic deadline assumptions:** Only label a date as `explicit_deadline` if the text explicitly requires an action by that date or period. Historical incident dates must be labeled `past_date`.
- **Cross-check disagreements:** Both members independently annotate 20% overlap during calibration and resolve discrepancies before finalizing labels.

## 4. Strict Dev / Test Separation (Preventing Data Leakage)
- Documents in `data/annotations/dev_annotations.json` are used exclusively during prompt engineering, chunker tuning, and retrieval threshold calibration.
- Documents in `data/annotations/test_annotations.json` are **strictly held out** and never inspected when tuning prompts or heuristics.
- **Automated Enforcement:** `evaluation/run_evaluation.py` and `backend/tests/test_dataset.py` assert that the intersection of `document_id` sets between `dev_annotations.json` and `test_annotations.json` is **empty (`set_dev & set_test == set()`)**.
