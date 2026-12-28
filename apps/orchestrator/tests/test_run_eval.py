from __future__ import annotations

from typing import Any

import httpx
import pytest
from orchestrator import run_eval
from orchestrator.run_eval import ollama_digests, parse_args

TAGS = {"models": [{"name": "qwen3.8:27b-q4_K_M", "digest": "25b843619e94"}]}


@pytest.fixture
def ollama(monkeypatch: pytest.MonkeyPatch) -> list[str]:
    calls: list[str] = []

    def fake_get(url: str, **kwargs: Any) -> httpx.Response:
        calls.append(url)
        return httpx.Response(200, json=TAGS, request=httpx.Request("GET", url))

    monkeypatch.setattr(run_eval.httpx, "get", fake_get)
    return calls


def test_digests_are_recorded_for_ollama_models(ollama: list[str]) -> None:
    digests = ollama_digests("http://ollama:11434", {"ollama_chat/qwen3.8:27b-q4_K_M"})
    assert digests == {"qwen3.8:27b-q4_K_M": "25b843619e94"}
    assert ollama == ["http://ollama:11434/api/tags"]


def test_a_model_that_is_not_pulled_stops_before_the_run(ollama: list[str]) -> None:
    with pytest.raises(SystemExit, match="not pulled"):
        ollama_digests("http://ollama:11434", {"ollama_chat/qwen4:35b"})


def test_hosted_models_need_no_ollama(ollama: list[str]) -> None:
    assert ollama_digests("http://ollama:11434", {"anthropic/claude-sonnet-5-5"}) == {}
    assert ollama == []


def test_defaults_are_the_adr_0001_model_and_the_section_10_cap() -> None:
    args = parse_args(["--tasks", "0,1"])
    assert args.model == "ollama_chat/qwen3.8:27b-q4_K_M"
    assert (args.trials, args.concurrency, args.cost_cap, args.seed) == (1, 1, 2.0, 300)
    assert args.mode == "benchmark"  # needs no cluster


def test_scores_print_with_unknown_values() -> None:
    from agent_evals.core.scorers import score

    text = run_eval.format_scores(score([]))
    assert "pass^k=n/a" in text and "cost=$0.0000" in text and "p50=n/a" in text
