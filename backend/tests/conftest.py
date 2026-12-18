"""Shared fixtures.

FakeLLM stands in for Groq ONLY in these tests (this sandbox has no route to Groq).
It is never used by the running application.
"""
from __future__ import annotations

import dataclasses
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.config import BASE_DIR, Settings
from app.ingest import load_registry
from app.llm import LLMError
from app.main import create_app
from app.retrieval import KnowledgeBase


class FakeLLM:
    model = "fake-test-model"

    def __init__(self, answer="**Answer** [S1]", raise_on_complete=None, ping_result=(True, "reachable")):
        self.answer, self.raise_on_complete, self.ping_result = answer, raise_on_complete, ping_result
        self.calls: list[list[dict]] = []

    def complete(self, messages, max_tokens):
        self.calls.append(messages)
        if self.raise_on_complete:
            raise self.raise_on_complete
        return self.answer(messages) if callable(self.answer) else self.answer

    def ping(self):
        return self.ping_result


@pytest.fixture(scope="session")
def kb() -> KnowledgeBase:
    return KnowledgeBase.load(BASE_DIR / "knowledge_base", load_registry(BASE_DIR / "data"))


@pytest.fixture
def make_client(kb):
    def _make(llm=None, kb_override=None, **overrides):
        settings = dataclasses.replace(Settings.from_env(), groq_api_key="", **overrides)
        app = create_app(settings, llm=llm, kb=kb_override if kb_override is not None else kb)
        return TestClient(app, raise_server_exceptions=False)
    return _make
