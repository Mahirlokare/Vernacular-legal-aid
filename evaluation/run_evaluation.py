"""Reproducible scientific evaluation runner on strictly held-out test_annotations.json."""

from __future__ import annotations

import json
import os
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List

from qdrant_client import QdrantClient

PROJECT_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT_ROOT))
sys.path.insert(0, str(PROJECT_ROOT / "backend"))

from app.ai_core.qa_engine import GroundedQAEngine  # noqa: E402
from app.ai_core.summarizer import summarize_parsed_document  # noqa: E402
from app.config import get_settings  # noqa: E402
from app.ingestion.pdf_parser import parse_pdf_document  # noqa: E402
from app.processing.chunker import chunk_parsed_document  # noqa: E402
from app.processing.translator import translate_text  # noqa: E402
from app.retrieval.hybrid_retriever import HybridRetriever  # noqa: E402
from app.retrieval.qdrant_store import QdrantStore  # noqa: E402
from app.schemas.qa import QARequest  # noqa: E402
from app.schemas.retrieval import RetrievalQuery  # noqa: E402
from evaluation.metrics import (  # noqa: E402
    compute_chrf,
    compute_retrieval_metrics,
    compute_rouge_scores,
    compute_token_f1_or_bertscore,
)
from scripts.index_external_sources import index_external_sources  # noqa: E402


def assert_no_dev_test_leakage(dev_path: Path, test_path: Path) -> None:
    dev = json.loads(dev_path.read_text(encoding="utf-8"))
    test = json.loads(test_path.read_text(encoding="utf-8"))
    dev_ids = {d["document_id"] for d in dev}
    test_ids = {d["document_id"] for d in test}
    overlap = dev_ids & test_ids
    if overlap:
        raise AssertionError(f"Data leakage detected between dev and test sets: {overlap}")


def run_evaluation(output_path: Path | None = None) -> Dict[str, Any]:
    dev_path = PROJECT_ROOT / "data" / "annotations" / "dev_annotations.json"
    test_path = PROJECT_ROOT / "data" / "annotations" / "test_annotations.json"
    assert_no_dev_test_leakage(dev_path, test_path)

    test_docs = json.loads(test_path.read_text(encoding="utf-8"))
    settings = get_settings()

    client = QdrantClient(":memory:")
    store = QdrantStore(client=client)
    index_external_sources(store=store)
    retriever = HybridRetriever(store=store)
    qa_engine = GroundedQAEngine(retriever=retriever)
    owner_id = "eval_runner"

    summarization_scores: List[Dict[str, Any]] = []
    qa_scores: List[Dict[str, Any]] = []
    retrieval_ablation: Dict[str, List[Dict[str, float]]] = {
        "keyword_only": [],
        "semantic_only": [],
        "hybrid": [],
        "hybrid_reranked": [],
    }
    translation_chrf_scores: List[float] = []

    for doc_entry in test_docs:
        doc_id = doc_entry["document_id"]
        pdf_path = PROJECT_ROOT / doc_entry["file_path"]
        parsed = parse_pdf_document(pdf_path.read_bytes(), pdf_path.name, doc_id)
        chunks = chunk_parsed_document(parsed, max_chunk_chars=1200, overlap_paragraphs=1)
        store.index_user_chunks(chunks, owner_id=owner_id)

        # 1. Summarization evaluation
        summary = summarize_parsed_document(parsed, target_language="en")
        generated_summary = " ".join(
            s.content for s in summary.sections if s.key != "uncertainties"
        )
        rouge = compute_rouge_scores(generated_summary, doc_entry["reference_summary"])
        sem_f1 = compute_token_f1_or_bertscore(generated_summary, doc_entry["reference_summary"])
        summarization_scores.append({"document_id": doc_id, **rouge, **sem_f1})

        # 2. Q&A, Citation & Retrieval ablation evaluation
        relevant_para_ids = set(doc_entry.get("relevant_source_paragraphs", []))
        for qa in doc_entry.get("qa_pairs", []):
            resp = qa_engine.answer_question(
                QARequest(question=qa["question"], document_id=doc_id, language=qa["language"]),
                owner_id=owner_id,
            )

            expected_kw = [kw.lower() for kw in qa.get("expected_keywords", [])]
            ans_lower = resp.original_english_answer.lower()
            kw_hit_rate = (
                sum(1 for kw in expected_kw if kw in ans_lower) / len(expected_kw)
                if expected_kw
                else 1.0
            )

            is_unanswerable = qa["question_type"] == "unanswerable"
            refusal_correct = (resp.insufficient_evidence is True) if is_unanswerable else (not resp.insufficient_evidence)

            qa_scores.append(
                {
                    "question_id": qa["question_id"],
                    "question_type": qa["question_type"],
                    "keyword_match_rate": round(kw_hit_rate, 3),
                    "refusal_or_answered_correctly": refusal_correct,
                    "citation_completeness": resp.grounding.citation_completeness if resp.grounding else 0.0,
                    "citation_correctness": resp.grounding.citation_correctness if resp.grounding else 0.0,
                    "citation_precision": resp.grounding.citation_precision if resp.grounding else 0.0,
                }
            )

            def _expand_para_ids(passages_list) -> List[str]:
                seen = []
                for p_item in passages_list:
                    spans = getattr(p_item, "paragraph_spans", None) or [{"paragraph_id": p_item.paragraph_id}]
                    for sp in spans:
                        pid = sp["paragraph_id"]
                        if pid not in seen:
                            seen.append(pid)
                return seen

            if qa["question_type"] == "document_grounded" and qa["language"] == "en" and relevant_para_ids:
                corpus = store.fetch_user_passages(owner_id=owner_id, document_ids=[doc_id])
                bm25_scores = retriever._bm25_rank(qa["question"], corpus)
                kw_ranked = _expand_para_ids(sorted(corpus, key=lambda x: bm25_scores.get(x.chunk_id, 0.0), reverse=True))
                sem_hits = store.search_semantic("user_documents", qa["question"], limit=10, owner_id=owner_id, document_ids=[doc_id])
                sem_ranked = _expand_para_ids(sem_hits)
                ret = retriever.retrieve(
                    RetrievalQuery(query=qa["question"], owner_id=owner_id, document_ids=[doc_id], include_external_sources=False, top_k=5)
                )
                corpus_by_cid = {p.chunk_id: p for p in corpus}
                hybrid_ranked = _expand_para_ids(
                    [corpus_by_cid[cid] for cid in (ret.comparison.before_rerank_ids if ret.comparison else []) if cid in corpus_by_cid]
                )
                reranked_ids = _expand_para_ids(ret.user_passages)

                retrieval_ablation["keyword_only"].append(compute_retrieval_metrics(kw_ranked, relevant_para_ids, k=3))
                retrieval_ablation["semantic_only"].append(compute_retrieval_metrics(sem_ranked, relevant_para_ids, k=3))
                retrieval_ablation["hybrid"].append(compute_retrieval_metrics(hybrid_ranked, relevant_para_ids, k=3))
                retrieval_ablation["hybrid_reranked"].append(compute_retrieval_metrics(reranked_ids, relevant_para_ids, k=3))

            if qa["language"] != "en":
                trans_ref = qa["expected_answer"]
                translation_chrf_scores.append(compute_chrf(resp.answer, trans_ref))

    def _avg(items: List[Dict[str, Any]], key: str) -> float:
        vals = [float(i[key]) for i in items if i.get(key) is not None]
        return round(sum(vals) / len(vals), 4) if vals else 0.0

    grounded_qas = [q for q in qa_scores if q["question_type"] != "unanswerable"]
    unanswerable_qas = [q for q in qa_scores if q["question_type"] == "unanswerable"]

    report: Dict[str, Any] = {
        "evaluated_at": datetime.now(timezone.utc).isoformat(),
        "dataset_split": "test_annotations.json (held-out)",
        "model_config": {
            "llm_provider": settings.llm_provider,
            "embedding_provider": settings.embedding_provider,
            "reranker_provider": settings.reranker_provider,
            "translation_provider": settings.translation_provider,
            "prompt_version": "v1.0",
        },
        "summarization": {
            "avg_rouge1_f1": _avg(summarization_scores, "rouge1_f1"),
            "avg_rouge2_f1": _avg(summarization_scores, "rouge2_f1"),
            "avg_rougeL_f1": _avg(summarization_scores, "rougeL_f1"),
            "avg_token_f1": _avg(summarization_scores, "token_f1"),
            "per_document": summarization_scores,
        },
        "qa_and_citations": {
            "total_questions": len(qa_scores),
            "grounded_keyword_match_rate": _avg(grounded_qas, "keyword_match_rate"),
            "unanswerable_refusal_accuracy": round(
                sum(1 for q in unanswerable_qas if q["refusal_or_answered_correctly"]) / max(1, len(unanswerable_qas)),
                4,
            ),
            "avg_citation_completeness": _avg(grounded_qas, "citation_completeness"),
            "avg_citation_correctness": _avg(grounded_qas, "citation_correctness"),
            "avg_citation_precision": _avg(grounded_qas, "citation_precision"),
            "per_question": qa_scores,
        },
        "retrieval_ablation": {
            mode: {
                "avg_recall_at_3": _avg(rows, "recall_at_k"),
                "avg_precision_at_3": _avg(rows, "precision_at_k"),
                "avg_mrr": _avg(rows, "mrr"),
            }
            for mode, rows in retrieval_ablation.items()
        },
        "translation": {
            "avg_chrf": round(sum(translation_chrf_scores) / len(translation_chrf_scores), 4)
            if translation_chrf_scores
            else None,
            "samples_evaluated": len(translation_chrf_scores),
        },
    }

    run_stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    dest = output_path or (PROJECT_ROOT / "evaluation" / "results" / f"evaluation_{run_stamp}.json")
    dest.parent.mkdir(parents=True, exist_ok=True)
    dest.write_text(json.dumps(report, indent=2), encoding="utf-8")

    # Optional Weights & Biases logging (offline-safe by default)
    try:
        os.environ.setdefault("WANDB_MODE", settings.wandb_mode)
        import wandb

        run = wandb.init(
            project=settings.wandb_project,
            config=report["model_config"],
            notes="Held-out baseline evaluation run",
            reinit=True,
        )
        wandb.log(
            {
                "rouge1_f1": report["summarization"]["avg_rouge1_f1"],
                "rougeL_f1": report["summarization"]["avg_rougeL_f1"],
                "qa_keyword_match": report["qa_and_citations"]["grounded_keyword_match_rate"],
                "unanswerable_refusal_acc": report["qa_and_citations"]["unanswerable_refusal_accuracy"],
                "citation_correctness": report["qa_and_citations"]["avg_citation_correctness"],
                "hybrid_reranked_mrr": report["retrieval_ablation"]["hybrid_reranked"]["avg_mrr"],
            }
        )
        run.finish()
    except Exception:
        pass

    return report


if __name__ == "__main__":
    res = run_evaluation()
    print(json.dumps(res, indent=2))
