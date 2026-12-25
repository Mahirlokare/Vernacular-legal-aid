"""Conservative question decomposition and lexical evidence ranking."""

import re

_WORDS = re.compile(r"[a-z0-9]+|[\u0900-\u0d7f]+", re.I)
_STOP = set("a an the what which who whom whose when where why how is are was were be been do did does of to in on for from with and or this that it its their please tell give explain document case court commission authority".split())
_FORMS = {
    "directions": "direction", "directed": "direction", "ordered": "order",
    "orders": "order", "awarded": "award", "awards": "award",
    "payments": "pay", "payment": "pay", "paid": "pay",
    "complaints": "complaint", "complainants": "complainant",
    "respondents": "respondent", "sections": "section", "provisions": "provision",
    "findings": "finding", "dates": "date", "amounts": "amount",
    "requested": "request", "claimed": "claim", "claims": "claim",
    "evidence": "evidence", "exhibits": "exhibit",
}


def terms(text: str) -> set[str]:
    return {_FORMS.get(w, w) for w in _WORDS.findall(text.lower()) if w not in _STOP}


def question_parts(question: str) -> list[str]:
    """Split explicit questions, leaving ordinary lists and names intact."""
    parts = re.split(
        r"[?;]\s*|\s+(?:and|also|then)\s+(?=(?:what|which|who|when|where|why|how|whether)\b)",
        question.strip(), flags=re.I,
    )
    return [p.strip(" ,?") for p in parts if p.strip(" ,?")]


def evidence_score(question: str, text: str) -> float:
    wanted = terms(question)
    if not wanted:
        return 0.0
    return len(wanted & terms(text)) / len(wanted)


def assess_parts(question: str, answer: str) -> tuple[float | None, list[str]]:
    """Estimate explicit subquestion coverage; abstain when structure is unclear."""
    parts = question_parts(question)
    if len(parts) < 2 or any(not terms(p) for p in parts):
        return None, []
    # Match each part separately. This is a lexical estimate, not proof of an answer.
    missing = [p for p in parts if evidence_score(p, answer) < 0.6]
    return round((len(parts) - len(missing)) / len(parts), 3), missing
