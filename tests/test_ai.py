"""Tests of src/ai.py: request payloads and backend failures. No network, no model."""

import asyncio

import aiohttp
import pytest

from src import ai
from src.ai import deepseek_payload, ollama_payload


def test_ollama_payload_carries_guardian_options():
    """The radar's num_gpu/num_thread/num_ctx go in options (plus num_predict = max_tokens); keep_alive
    and think=false go at the top level."""
    p = ollama_payload("m", "s", "u", True, 700, {"num_gpu": 10, "num_thread": 4, "num_ctx": 4096,
                                                  "temperature": 0.2}, keep_alive="30s", think=False)
    assert p["keep_alive"] == "30s" and p["think"] is False and p["format"] == "json"
    assert p["options"] == {"num_gpu": 10, "num_thread": 4, "num_ctx": 4096, "temperature": 0.2, "num_predict": 700}


def test_ollama_payload_unchanged_without_radar_options():
    """Classic bot with qwen3 thinking: the payload stays as it was before the radar."""
    assert ollama_payload("m", "s", "u", False, 500) == {"model": "m", "system": "s", "prompt": "u", "stream": False}


def test_ollama_sets_num_predict_when_thinking_off():
    assert ollama_payload("m", "s", "u", False, 260, think=False)["options"] == {"num_predict": 260}


def test_deepseek_payload_requests_json_object():
    d = deepseek_payload("deepseek-chat", "s", "u", 100, True)
    assert d["response_format"] == {"type": "json_object"} and d["messages"][0]["role"] == "system"


def test_backend_connection_error_raises_aierror(monkeypatch):
    async def caido(*_a, **_k):
        raise aiohttp.ClientConnectionError("conexión rechazada")

    monkeypatch.setattr(ai, "_post_json", caido)
    with pytest.raises(ai.AIError):
        asyncio.run(ai.complete("s", "u", backend="ollama"))


def test_deepseek_response_without_choices_raises_aierror():
    with pytest.raises(ai.AIError):
        ai.texto_deepseek({"error": {"message": "rate limit"}})


def test_deepseek_text_strips_think_tags():
    assert ai.texto_deepseek({"choices": [{"message": {"content": "<think>x</think> hola"}}]}) == "hola"
