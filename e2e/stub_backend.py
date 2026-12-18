"""TEST-ONLY server for the browser tests.

Runs the REAL application (real knowledge base, retrieval, validation, sanitiser, CORS) but swaps the
Groq call for a stand-in that writes an answer out of the passages retrieval actually returned.
It exists because the test sandbox cannot reach Groq. It is never used by the real app.
"""
import re, sys, time
from pathlib import Path

BACKEND = Path(__file__).resolve().parent.parent / "backend"
sys.path.insert(0, str(BACKEND))

import dataclasses
import uvicorn
from app.config import Settings
from app.llm import LLMUnavailable
from app.main import create_app


class TestOnlyLLM:
    model = "TEST-ONLY-stub"

    def complete(self, messages, max_tokens):
        system, user = messages[0]["content"], messages[-1]["content"]
        if "search query" in system:                      # the Tamil -> English search rewrite
            return "arrest rights"
        question = user.split("QUESTION:")[-1].strip()
        if "simulate-error" in question:
            raise LLMUnavailable("test")
        time.sleep(1.0)                                    # lets the browser observe the loading state
        if "reply in simple, natural Tamil" in system:
            return "இது சோதனைப் பதில் [S1]. **முக்கிய சொல்** பதிவு செய்யப்படும்."
        srcs = re.findall(r"^\[S(\d+)\] (.+?)(?: \||$)", user, re.M)
        if not srcs:
            return "The knowledge base has no supporting passage.\n\n## General explanation (not from the knowledge base)\n\nThis is outside what I can verify."
        a = srcs[0][0]
        b = srcs[1][0] if len(srcs) > 1 else a
        return (
            "## What the sources say\n\n"
            f"1. **First step** - information may be given orally or electronically [S{a}].\n"
            f"2. **Second step** - the officer records it [S{b}].\n\n"
            "| Item | Detail |\n|---|---|\n"
            f"| Who | Any informant [S{a}] |\n| Where | Police station |\n\n"
            "> A blockquote used for emphasis.\n\n"
            "- bullet one\n- bullet two\n\n"
            "Also see Section 999 for more.&#x20;\\*\\*escaped\\*\\* and `code` [S9]"
        )

    def ping(self):
        return True, "reachable"


if __name__ == "__main__":
    s = dataclasses.replace(Settings.from_env(), groq_api_key="", chat_rate_limit_per_minute=200)
    uvicorn.run(create_app(s, llm=TestOnlyLLM()), host="127.0.0.1", port=8000, log_level="warning")
