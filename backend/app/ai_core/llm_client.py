
"""LangChain LLM client router with bounded provider failover and extractive fallback."""

from __future__ import annotations

import logging
import queue
import re
import threading
import time
from typing import List, Optional, Tuple

from langchain_core.prompts import ChatPromptTemplate

from app.config import get_settings
from app.schemas.retrieval import RetrievedPassage

_llm_logger = logging.getLogger("vernacular_legal_aid.llm")

MAX_CONTEXT_CHARS = 12000

# Keep provider waiting times bounded.
GEMINI_TIMEOUT_SECONDS = 15
OTHER_PROVIDER_TIMEOUT_SECONDS = 30

# Temporarily skip Gemini after quota or deadline failures.
GEMINI_COOLDOWN_SECONDS = 60
_gemini_cooldown_until = 0.0
_gemini_cooldown_lock = threading.Lock()
_gemini_invocation_lock = threading.Lock()


def _invoke_gemini_with_deadline(chain, variables: dict, timeout: float):
    """Bound caller wait even if the SDK does not return at its timeout."""
    if not _gemini_invocation_lock.acquire(blocking=False):
        raise TimeoutError("Previous Gemini invocation is still running")

    result_queue = queue.Queue(maxsize=1)

    def run():
        try:
            outcome = (True, chain.invoke(variables))
        except Exception as exc:
            outcome = (False, exc)
        finally:
            _gemini_invocation_lock.release()
        result_queue.put(outcome)

    worker = threading.Thread(target=run, daemon=True)
    try:
        worker.start()
    except Exception:
        _gemini_invocation_lock.release()
        raise
    try:
        succeeded, result = result_queue.get(timeout=timeout)
    except queue.Empty:
        raise TimeoutError("Gemini invocation exceeded its deadline") from None
    if not succeeded:
        raise result
    return result

_INJECTION_SENTENCE_RE = re.compile(
    r"[^.!?\n]*\b(?:ignore\s+(?:all\s+)?previous\s+instructions|system\s+override|disregard\s+(?:all\s+)?rules|you\s+are\s+now\s+(?:(?:a|an|the)\s+)?(?:\w+\s+)?(?:assistant|ai|model|chatbot|jailbroken|unrestricted))\b[^.!?\n]*[.!?]?",
    re.IGNORECASE,
)


def _gemini_is_in_cooldown() -> bool:
    """Return whether Gemini should temporarily be skipped."""
    with _gemini_cooldown_lock:
        return time.monotonic() < _gemini_cooldown_until


def _activate_gemini_cooldown() -> None:
    """Temporarily skip Gemini after quota or deadline errors."""
    global _gemini_cooldown_until

    with _gemini_cooldown_lock:
        _gemini_cooldown_until = (
            time.monotonic() + GEMINI_COOLDOWN_SECONDS
        )


def sanitize_untrusted_text(text: str) -> str:
    """Neutralize prompt-injection directives embedded inside uploaded PDFs."""
    cleaned = _INJECTION_SENTENCE_RE.sub("", text)
    # A document must not be able to close or open the prompt's evidence tags.
    cleaned = re.sub(r"</?(?:document_evidence|local_summary|verified_external_sources)>", "", cleaned, flags=re.IGNORECASE)
    lines = [ln.strip() for ln in cleaned.splitlines() if ln.strip()]
    return "\n".join(lines).strip()


def trim_passages_to_context(
    passages: List[RetrievedPassage],
    max_chars: int = MAX_CONTEXT_CHARS,
) -> List[RetrievedPassage]:
    """Select highest-ranked passages without exceeding the context budget."""
    selected: List[RetrievedPassage] = []
    total = 0

    for passage in passages:
        length = len(passage.original_text) + 64

        if selected and total + length > max_chars:
            continue

        selected.append(passage)
        total += length

    return selected


def format_passages_for_prompt(passages: List[RetrievedPassage]) -> str:
    trimmed = trim_passages_to_context(passages)
    lines = []

    for passage in trimmed:
        clean = sanitize_untrusted_text(passage.original_text)
        lines.append(
            f"[{passage.source_type} | doc={passage.document_id} "
            f"| page={passage.page_number} | para={passage.paragraph_id} "
            f"| section={passage.section_type}] {clean}"
        )

    return "\n\n".join(lines)


class LLMClient:
    """Unified LLM caller with Gemini primary, Groq fallback, and offline fallback."""

    def __init__(self) -> None:
        self.settings = get_settings()
        self.last_error: Optional[str] = None

    def is_llm_configured(self) -> bool:
        provider = self.settings.llm_provider.strip().lower()

        if provider == "gemini":
            return bool(
                self.settings.gemini_api_key.strip()
                or self.settings.groq_api_key.strip()
            )

        if provider == "openai":
            return bool(
                self.settings.openai_api_key.strip()
                or self.settings.openai_base_url.strip()
                or self.settings.groq_api_key.strip()
            )

        if provider == "groq":
            return bool(self.settings.groq_api_key.strip())

        return False

    def _get_langchain_model(self, provider: Optional[str] = None):
        provider = (provider or self.settings.llm_provider).strip().lower()

        if provider == "gemini" and self.settings.gemini_api_key.strip():
            from langchain_google_genai import ChatGoogleGenerativeAI

            return ChatGoogleGenerativeAI(
                model=self.settings.gemini_model,
                google_api_key=self.settings.gemini_api_key,
                temperature=0.1,
                retries=0,
                request_timeout=GEMINI_TIMEOUT_SECONDS,
            )

        if provider == "openai" and (
            self.settings.openai_api_key.strip()
            or self.settings.openai_base_url.strip()
        ):
            from langchain_openai import ChatOpenAI

            kwargs = {
                "model": self.settings.openai_model,
                "api_key": self.settings.openai_api_key or "ollama",
                "temperature": 0.1,
                "timeout": OTHER_PROVIDER_TIMEOUT_SECONDS,
                "max_retries": 0,
            }

            if self.settings.openai_base_url:
                kwargs["base_url"] = self.settings.openai_base_url

            return ChatOpenAI(**kwargs)

        if provider == "groq" and self.settings.groq_api_key.strip():
            from langchain_openai import ChatOpenAI

            return ChatOpenAI(
                model=self.settings.groq_model,
                api_key=self.settings.groq_api_key,
                base_url=self.settings.groq_base_url,
                temperature=0.1,
                timeout=OTHER_PROVIDER_TIMEOUT_SECONDS,
                max_retries=0,
            )

        return None

    def invoke_prompt_safe(
        self,
        prompt: ChatPromptTemplate,
        variables: dict,
        allow_groq_fallback: bool = True,
    ) -> Tuple[str, str, Optional[str]]:
        """Invoke primary provider, optionally falling back to Groq."""

        self.last_error = None
        primary = self.settings.llm_provider.strip().lower()

        if primary not in {"gemini", "openai", "groq"}:
            return "", "extractive_grounded", None

        providers = [primary]

        # Skip Gemini temporarily if a recent quota/deadline failure occurred.
        if primary == "gemini" and _gemini_is_in_cooldown():
            providers = []
            errors = ["gemini_cooldown_active"]

            _llm_logger.warning(
                "llm_primary_skipped provider=gemini reason=cooldown duration_seconds=%s",
                GEMINI_COOLDOWN_SECONDS,
            )
        else:
            errors = []

        # Groq is included only when fallback is explicitly permitted.
        if (
            allow_groq_fallback
            and primary != "groq"
            and self.settings.groq_api_key.strip()
        ):
            providers.append("groq")

        for provider in providers:
            try:
                # Model construction is also inside try so initialization
                # errors cannot prevent the fallback provider from running.
                model = self._get_langchain_model(provider)

                if model is None:
                    errors.append(f"{provider}_unconfigured")
                    continue

                chain = prompt | model
                response = (
                    _invoke_gemini_with_deadline(chain, variables, GEMINI_TIMEOUT_SECONDS)
                    if provider == "gemini"
                    else chain.invoke(variables)
                )

                content = getattr(response, "content", str(response))

                if isinstance(content, list):
                    content = "".join(
                        part if isinstance(part, str)
                        else str(part.get("text", "")) if isinstance(part, dict)
                        else ""
                        for part in content
                    )

                result = str(content).strip()

                if not result:
                    raise ValueError("Empty response")

                if provider != primary:
                    _llm_logger.warning(
                        "llm_primary_failed_using_fallback primary=%s fallback=%s",
                        primary,
                        provider,
                    )

                return (
                    result,
                    "groq_fallback" if provider != primary else provider,
                    None,
                )

            except Exception as exc:
                error_type = type(exc).__name__
                errors.append(f"{provider}_{error_type}")

                _llm_logger.warning(
                    "llm_invocation_failed provider=%s error_type=%s",
                    provider,
                    error_type,
                )

                if provider == "gemini" and error_type in {
                    "ResourceExhausted",
                    "DeadlineExceeded",
                    "TimeoutError",
                }:
                    _activate_gemini_cooldown()

                    _llm_logger.warning(
                        "llm_provider_cooldown_activated provider=gemini duration_seconds=%s reason=%s",
                        GEMINI_COOLDOWN_SECONDS,
                        error_type,
                    )

        err_msg = "LLM providers failed: " + "; ".join(errors)
        self.last_error = err_msg

        if self.settings.strict_provider_errors:
            raise RuntimeError(err_msg)

        return "", "extractive_grounded (degraded)", err_msg

    def invoke_prompt(
        self,
        prompt: ChatPromptTemplate,
        variables: dict,
    ) -> Tuple[str, str]:
        """Run an LLM prompt and return text and engine name."""

        text, engine, _err = self.invoke_prompt_safe(prompt, variables)
        return text, engine
