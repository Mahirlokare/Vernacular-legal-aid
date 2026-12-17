
from types import SimpleNamespace

from langchain_core.messages import AIMessage
from langchain_core.prompts import ChatPromptTemplate
from langchain_core.runnables import RunnableLambda

from app.ai_core.llm_client import LLMClient


def _make_client(monkeypatch):
    client = LLMClient()

    client.settings = SimpleNamespace(
        llm_provider="gemini",
        gemini_api_key="test-gemini-key",
        groq_api_key="test-groq-key",
        strict_provider_errors=False,
    )

    monkeypatch.setattr(
        "app.ai_core.llm_client._gemini_is_in_cooldown",
        lambda: False,
    )

    attempted_providers = []

    def fake_get_model(provider=None):
        attempted_providers.append(provider)

        if provider == "gemini":
            raise RuntimeError("Simulated Gemini failure")

        if provider == "groq":
            return RunnableLambda(
                lambda _: AIMessage(content="Groq test response")
            )

        return None

    monkeypatch.setattr(client, "_get_langchain_model", fake_get_model)

    return client, attempted_providers


def test_router_uses_groq_fallback_by_default(monkeypatch):
    client, attempted = _make_client(monkeypatch)
    prompt = ChatPromptTemplate.from_template("Test: {question}")

    output, engine, error = client.invoke_prompt_safe(
        prompt,
        {"question": "Test question"},
    )

    assert output == "Groq test response"
    assert engine == "groq_fallback"
    assert error is None
    assert attempted == ["gemini", "groq"]


def test_router_can_disable_groq_fallback(monkeypatch):
    client, attempted = _make_client(monkeypatch)
    prompt = ChatPromptTemplate.from_template("Test: {question}")

    output, engine, error = client.invoke_prompt_safe(
        prompt,
        {"question": "Test question"},
        allow_groq_fallback=False,
    )

    assert output == ""
    assert engine == "extractive_grounded (degraded)"
    assert error is not None
    assert attempted == ["gemini"]
