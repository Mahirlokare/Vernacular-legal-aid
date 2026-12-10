"""Scientific evaluation metrics for summarization, retrieval, citation grounding, and translation (Part 16)."""

from __future__ import annotations

import re
from collections import Counter
from typing import Dict, Iterable, List, Sequence, Set

_WORD_RE = re.compile(r"[a-zA-Z0-9\u0900-\u097F\u0B80-\u0BFF]+")


def _tokenize(text: str) -> List[str]:
    return _WORD_RE.findall((text or "").lower())


def _ngrams(tokens: Sequence[str], n: int) -> Counter:
    return Counter(tuple(tokens[i : i + n]) for i in range(max(0, len(tokens) - n + 1)))


def _lcs_length(a: Sequence[str], b: Sequence[str]) -> int:
    if not a or not b:
        return 0
    dp = [0] * (len(b) + 1)
    for tok_a in a:
        prev = 0
        for j, tok_b in enumerate(b, start=1):
            cur = dp[j]
            if tok_a == tok_b:
                dp[j] = prev + 1
            else:
                dp[j] = max(dp[j], dp[j - 1])
            prev = cur
    return dp[-1]


def compute_rouge_scores(hypothesis: str, reference: str) -> Dict[str, float]:
    """Compute ROUGE-1, ROUGE-2, and ROUGE-L F1 scores."""
    hyp = _tokenize(hypothesis)
    ref = _tokenize(reference)
    if not hyp or not ref:
        return {"rouge1_f1": 0.0, "rouge2_f1": 0.0, "rougeL_f1": 0.0}

    def _f1_ngram(n: int) -> float:
        hc = _ngrams(hyp, n)
        rc = _ngrams(ref, n)
        overlap = sum((hc & rc).values())
        if overlap == 0:
            return 0.0
        prec = overlap / max(1, sum(hc.values()))
        rec = overlap / max(1, sum(rc.values()))
        return round(2 * prec * rec / (prec + rec), 4)

    lcs = _lcs_length(hyp, ref)
    p_l = lcs / len(hyp)
    r_l = lcs / len(ref)
    rouge_l = round(2 * p_l * r_l / (p_l + r_l), 4) if (p_l + r_l) > 0 else 0.0
    return {"rouge1_f1": _f1_ngram(1), "rouge2_f1": _f1_ngram(2), "rougeL_f1": rouge_l}


def compute_token_f1_or_bertscore(hypothesis: str, reference: str) -> Dict[str, float]:
    """Compute BERTScore if installed, alongside deterministic token-F1 proxy."""
    hyp = Counter(_tokenize(hypothesis))
    ref = Counter(_tokenize(reference))
    overlap = sum((hyp & ref).values())
    if overlap == 0:
        token_f1 = 0.0
    else:
        p = overlap / max(1, sum(hyp.values()))
        r = overlap / max(1, sum(ref.values()))
        token_f1 = round(2 * p * r / (p + r), 4)

    bert_f1 = None
    try:
        from bert_score import score as bert_score_fn

        _, _, f1 = bert_score_fn([hypothesis], [reference], lang="en", verbose=False)
        bert_f1 = round(float(f1[0]), 4)
    except Exception:
        bert_f1 = None

    return {"token_f1": token_f1, "bertscore_f1": bert_f1}


def compute_chrf(hypothesis: str, reference: str, max_n: int = 6, beta: float = 2.0) -> float:
    """Compute character n-gram F-score (chrF) without requiring external downloads."""
    h = (hypothesis or "").strip()
    r = (reference or "").strip()
    if not h or not r:
        return 0.0

    precisions = []
    recalls = []
    for n in range(1, max_n + 1):
        hc = Counter(h[i : i + n] for i in range(max(0, len(h) - n + 1)))
        rc = Counter(r[i : i + n] for i in range(max(0, len(r) - n + 1)))
        if not hc or not rc:
            continue
        overlap = sum((hc & rc).values())
        precisions.append(overlap / sum(hc.values()))
        recalls.append(overlap / sum(rc.values()))

    if not precisions or not recalls:
        return 0.0
    avg_p = sum(precisions) / len(precisions)
    avg_r = sum(recalls) / len(recalls)
    if avg_p + avg_r == 0:
        return 0.0
    b2 = beta * beta
    return round((1 + b2) * avg_p * avg_r / (b2 * avg_p + avg_r), 4)


def compute_retrieval_metrics(
    ranked_ids: Sequence[str],
    relevant_ids: Set[str],
    k: int = 3,
) -> Dict[str, float]:
    """Compute Recall@k, Precision@k, and Mean Reciprocal Rank (MRR)."""
    if not relevant_ids:
        return {"recall_at_k": 0.0, "precision_at_k": 0.0, "mrr": 0.0}

    top = list(ranked_ids[:k])
    hits = [rid for rid in top if rid in relevant_ids]
    recall = round(len(set(hits)) / len(relevant_ids), 4)
    precision = round(len(hits) / max(1, len(top)), 4)

    rr = 0.0
    for idx, rid in enumerate(ranked_ids, start=1):
        if rid in relevant_ids:
            rr = round(1.0 / idx, 4)
            break

    return {"recall_at_k": recall, "precision_at_k": precision, "mrr": rr}
