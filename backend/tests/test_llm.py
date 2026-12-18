"""Tests for the Groq wrapper using the REAL SDK exception classes and a stubbed client (no network)."""
from types import SimpleNamespace

import groq
import httpx
import pytest

from app.llm import GroqLLM, LLMBusy, LLMError, LLMMisconfigured, LLMUnavailable

REQ = httpx.Request("POST", "https://api.groq.com/x")


def resp(status):
    return httpx.Response(status, request=REQ)


def make(model="llama-3.3-70b-versatile", client=None):
    llm = GroqLLM("gsk_dummy", model)
    if client is not None:
        llm._client = client
    return llm


class Completions:
    def __init__(self, result=None, exc=None):
        self.result, self.exc, self.kwargs = result, exc, None

    def create(self, **kw):
        self.kwargs = kw
        if self.exc:
            raise self.exc
        return self.result


def client_with(completions):
    return SimpleNamespace(chat=SimpleNamespace(completions=completions))


def ok_result(text):
    return SimpleNamespace(choices=[SimpleNamespace(message=SimpleNamespace(content=text))])


def test_complete_passes_expected_parameters_for_llama():
    c = Completions(ok_result("  hello  "))
    assert make(client=client_with(c)).complete([{"role": "user", "content": "x"}], 321) == "hello"
    assert c.kwargs["model"] == "llama-3.3-70b-versatile" and c.kwargs["max_completion_tokens"] == 321
    assert "reasoning_effort" not in c.kwargs and c.kwargs["temperature"] == 0.2


def test_reasoning_models_get_low_reasoning_effort():
    c = Completions(ok_result("hi"))
    make(model="openai/gpt-oss-20b", client=client_with(c)).complete([], 100)
    assert c.kwargs["reasoning_effort"] == "low"


def test_empty_completion_is_an_error_not_a_blank_answer():
    for bad in (ok_result(""), ok_result(None), SimpleNamespace(choices=[])):
        with pytest.raises(LLMError):
            make(client=client_with(Completions(bad))).complete([], 10)


@pytest.mark.parametrize("exc,expected", [
    (groq.AuthenticationError("bad key gsk_X", response=resp(401), body=None), LLMMisconfigured),
    (groq.NotFoundError("no such model", response=resp(404), body=None), LLMMisconfigured),
    (groq.RateLimitError("slow down", response=resp(429), body=None), LLMBusy),
    (groq.APIConnectionError(request=REQ), LLMUnavailable),
    (groq.APITimeoutError(request=REQ), LLMUnavailable),
    (groq.InternalServerError("boom", response=resp(500), body=None), LLMError),
])
def test_sdk_errors_are_translated_without_leaking_provider_text(exc, expected):
    with pytest.raises(expected) as info:
        make(client=client_with(Completions(exc=exc))).complete([], 10)
    assert type(info.value) is expected
    assert "gsk_X" not in info.value.public_message and "slow down" not in info.value.public_message


class Models:
    def __init__(self, ids=None, exc=None):
        self.ids, self.exc = ids, exc

    def list(self):
        if self.exc:
            raise self.exc
        return SimpleNamespace(data=[SimpleNamespace(id=i) for i in self.ids])


def models_client(models):
    return SimpleNamespace(with_options=lambda **kw: SimpleNamespace(models=models))


def test_ping_confirms_the_configured_model_exists():
    assert make(client=models_client(Models(["llama-3.3-70b-versatile", "x"]))).ping() == (True, "reachable")


def test_ping_reports_unknown_model_name():
    assert make(model="openai/gpt-oss-20b", client=models_client(Models(["llama-3.3-70b-versatile"]))).ping() == (False, "model_not_found")


def test_ping_reports_bad_key_and_network_problems():
    bad = groq.AuthenticationError("x", response=resp(401), body=None)
    assert make(client=models_client(Models(exc=bad))).ping() == (False, "llm_misconfigured")
    assert make(client=models_client(Models(exc=groq.APIConnectionError(request=REQ)))).ping() == (False, "llm_unavailable")
