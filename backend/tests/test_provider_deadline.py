"""Offline tests for Gemini invocation deadlines."""

import threading
from types import SimpleNamespace

import pytest
from langchain_core.messages import AIMessage
from langchain_core.prompts import ChatPromptTemplate
from langchain_core.runnables import RunnableLambda

from app.ai_core import llm_client


def test_gemini_deadline_returns_result():
    chain = SimpleNamespace(invoke=lambda values: values["answer"])
    assert llm_client._invoke_gemini_with_deadline(chain, {"answer": "ok"}, 1) == "ok"


def test_gemini_deadline_bounds_wait_and_prevents_parallel_calls():
    release = threading.Event()
    chain = SimpleNamespace(invoke=lambda _: release.wait(5))
    try:
        with pytest.raises(TimeoutError):
            llm_client._invoke_gemini_with_deadline(chain, {}, 0.02)
        with pytest.raises(TimeoutError):
            llm_client._invoke_gemini_with_deadline(chain, {}, 1)
    finally:
        release.set()
        assert llm_client._gemini_invocation_lock.acquire(timeout=5)
        llm_client._gemini_invocation_lock.release()


def test_router_activates_cooldown_after_deadline(monkeypatch):
    client = llm_client.LLMClient()
    client.settings = SimpleNamespace(
        llm_provider="gemini", groq_api_key="", strict_provider_errors=False
    )
    monkeypatch.setattr(llm_client, "_gemini_is_in_cooldown", lambda: False)
    activated = []
    monkeypatch.setattr(llm_client, "_activate_gemini_cooldown", lambda: activated.append(True))
    monkeypatch.setattr(client, "_get_langchain_model", lambda _: RunnableLambda(lambda _: AIMessage(content="ok")))

    def timeout(*args):
        raise TimeoutError()

    monkeypatch.setattr(llm_client, "_invoke_gemini_with_deadline", timeout)
    output, _, error = client.invoke_prompt_safe(
        ChatPromptTemplate.from_template("{question}"), {"question": "test"}, allow_groq_fallback=False
    )
    assert output == ""
    assert error
    assert activated == [True]


def test_router_recovers_after_cooldown(monkeypatch):
    clock = [100.0]
    monkeypatch.setattr(llm_client, "time", SimpleNamespace(monotonic=lambda: clock[0]))
    monkeypatch.setattr(llm_client, "_gemini_cooldown_until", 0.0)
    client = llm_client.LLMClient()
    client.settings = SimpleNamespace(
        llm_provider="gemini", groq_api_key="", strict_provider_errors=False
    )
    monkeypatch.setattr(client, "_get_langchain_model", lambda _: RunnableLambda(lambda _: AIMessage(content="ok")))
    attempts = []

    def invoke(chain, variables, timeout):
        attempts.append(True)
        if len(attempts) == 1:
            raise TimeoutError()
        return chain.invoke(variables)

    monkeypatch.setattr(llm_client, "_invoke_gemini_with_deadline", invoke)
    prompt = ChatPromptTemplate.from_template("{question}")
    values = {"question": "test"}
    assert client.invoke_prompt_safe(prompt, values, allow_groq_fallback=False)[2]
    assert client.invoke_prompt_safe(prompt, values, allow_groq_fallback=False)[2]
    assert len(attempts) == 1
    clock[0] += llm_client.GEMINI_COOLDOWN_SECONDS + 1
    assert client.invoke_prompt_safe(prompt, values, allow_groq_fallback=False) == ("ok", "gemini", None)
    assert len(attempts) == 2
