"""LangChain LLM client router with token/context-length management and offline extractive fallback."""

from __future__ import annotations

import re
from typing import List, Tuple

from langchain_core.prompts import ChatPromptTemplate

from app.config import get_settings
from app.schemas.retrieval import RetrievedPassage

MAX_CONTEXT_CHARS = 12000

_INJECTION_SENTENCE_RE = re.compile(
    r"[^.!?\n]*\b(?:ignore\s+(?:all\s+)?previous\s+instructions|system\s+override|disregard\s+(?:all\s+)?rules|you\s+are\s+now)\b[^.!?\n]*[.!?]?",
    re.IGNORECASE,
)


def sanitize_untrusted_text(text: str) -> str:
    """Neutralize prompt-injection directives embedded inside uploaded PDFs without dropping adjacent valid text."""
    cleaned = _INJECTION_SENTENCE_RE.sub("", text)
    lines = [ln.strip() for ln in cleaned.splitlines() if ln.strip()]
    return "\n".join(lines).strip()


def trim_passages_to_context(
    passages: List[RetrievedPassage],
    max_chars: int = MAX_CONTEXT_CHARS,
) -> List[RetrievedPassage]:
    """Select highest-ranked passages without exceeding the model context budget."""
    selected: List[RetrievedPassage] = []
    total = 0
    for p in passages:
        length = len(p.original_text) + 64
        if selected and total + length > max_chars:
            break
        selected.append(p)
        total += length
    return selected


def format_passages_for_prompt(passages: List[RetrievedPassage]) -> str:
    trimmed = trim_passages_to_context(passages)
    lines = []
    for p in trimmed:
        clean = sanitize_untrusted_text(p.original_text)
        lines.append(
            f"[{p.source_type} | doc={p.document_id} | page={p.page_number} | para={p.paragraph_id}] {clean}"
        )
    return "\n\n".join(lines)


class LLMClient:
    """Unified LangChain LLM caller supporting Gemini, OpenAI-compatible (OpenAI/Groq/Ollama), and offline extractive mode."""

    def __init__(self) -> None:
        self.settings = get_settings()

    def _get_langchain_model(self):
        provider = self.settings.llm_provider.lower()
        if provider == "gemini" and self.settings.gemini_api_key:
            from langchain_google_genai import ChatGoogleGenerativeAI

            return ChatGoogleGenerativeAI(
                model=self.settings.gemini_model,
                google_api_key=self.settings.gemini_api_key,
                temperature=0.1,
            )
        if provider == "openai" and (self.settings.openai_api_key or self.settings.openai_base_url):
            from langchain_openai import ChatOpenAI

            kwargs = {
                "model": self.settings.openai_model,
                "api_key": self.settings.openai_api_key or "ollama",
                "temperature": 0.1,
            }
            if self.settings.openai_base_url:
                kwargs["base_url"] = self.settings.openai_base_url
            return ChatOpenAI(**kwargs)
        return None

    def invoke_prompt(self, prompt: ChatPromptTemplate, variables: dict) -> Tuple[str, str]:
        """Run a LangChain prompt if an external/local LLM is configured; return (text, engine_name)."""
        model = self._get_langchain_model()
        if model is None:
            return "", "extractive_grounded"
        chain = prompt | model
        response = chain.invoke(variables)
        content = getattr(response, "content", str(response))
        if isinstance(content, list):
            content = " ".join(str(part) for part in content)
        return str(content).strip(), self.settings.llm_provider
