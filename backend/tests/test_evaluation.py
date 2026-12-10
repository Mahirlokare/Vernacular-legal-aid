"""Phase 11 tests for evaluation metrics, dev/test leakage guard, and evaluation runner."""

from __future__ import annotations

import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(PROJECT_ROOT))

from evaluation.metrics import (  # noqa: E402
    compute_chrf,
    compute_retrieval_metrics,
    compute_rouge_scores,
)
from evaluation.run_evaluation import assert_no_dev_test_leakage, run_evaluation  # noqa: E402


def test_metrics_computation() -> None:
    rouge = compute_rouge_scores(
        "The company must refund Rs. 42,500 before 15 December 2026.",
        "The company must refund Rs. 42,500 by 15 December 2026.",
    )
    assert rouge["rouge1_f1"] > 0.8
    assert rouge["rougeL_f1"] > 0.8

    ret = compute_retrieval_metrics(["p_2_005", "p_1_001", "p_1_002"], {"p_2_005", "p_1_009"}, k=3)
    assert ret["recall_at_k"] == 0.5
    assert ret["mrr"] == 1.0

    chrf = compute_chrf("सुरक्षा जमा राशि 90,000 रुपये", "सुरक्षा जमा राशि 90,000 रुपये")
    assert chrf == 1.0


def test_run_evaluation_produces_heldout_report(tmp_path: Path) -> None:
    assert_no_dev_test_leakage(
        PROJECT_ROOT / "data" / "annotations" / "dev_annotations.json",
        PROJECT_ROOT / "data" / "annotations" / "test_annotations.json",
    )
    out = tmp_path / "eval_out.json"
    report = run_evaluation(output_path=out)
    assert out.exists()
    assert report["qa_and_citations"]["total_questions"] >= 4
    assert report["qa_and_citations"]["unanswerable_refusal_accuracy"] == 1.0
    assert report["qa_and_citations"]["avg_citation_correctness"] >= 0.8
