from types import SimpleNamespace
from typing import Any

import pytest

import app
import generate
from app import answer, compare, parse_args, request_kwargs


def test_models_served_names():
    assert app.MODELS == {
        "base": "Qwen/Qwen2.5-1.5B-Instruct",
        "A: all pairs": "a",
        "C: 30% flipped": "c",
        "E: reward model vote": "e",
    }
    assert app.DEFAULT_LEFT in app.MODELS
    assert app.DEFAULT_RIGHT in app.MODELS


def test_sampling_matches_eval_except_max_tokens():
    assert app.SAMPLING.keys() == generate.SAMPLING.keys()
    for k, v in generate.SAMPLING.items():
        if k != "max_tokens":
            assert app.SAMPLING[k] == v, k
    assert app.SAMPLING["max_tokens"] < generate.SAMPLING["max_tokens"]


def test_request_kwargs():
    assert request_kwargs("a", "hi") == {
        "model": "a",
        "messages": [{"role": "user", "content": "hi"}],
        "temperature": 0.7,
        "top_p": 0.8,
        "max_tokens": 2048,
        "seed": 42,
        "extra_body": {"top_k": 20, "repetition_penalty": 1.1},
    }


class StubClient:
    """Records requests and answers with the served model name.

    Has only the part of the OpenAI client that answer uses, so tests type
    it as Any.
    """

    def __init__(self):
        self.requests = []
        self.chat = SimpleNamespace(completions=SimpleNamespace(create=self.create))

    def create(self, **kwargs):
        self.requests.append(kwargs)
        message = SimpleNamespace(content=f"from {kwargs['model']}")
        return SimpleNamespace(choices=[SimpleNamespace(message=message)])


def test_answer_fake():
    assert answer(None, "C: 30% flipped", "hi") == "C: 30% flipped response to: hi"


def test_answer_unknown_label():
    with pytest.raises(KeyError):
        answer(None, "Z", "hi")


def test_answer_sends_request():
    client: Any = StubClient()
    assert answer(client, "E: reward model vote", "hi") == "from e"
    assert client.requests == [request_kwargs("e", "hi")]


def test_compare_keeps_left_right_order():
    client: Any = StubClient()
    assert compare(client, "hi", "base", "A: all pairs") == (
        "from Qwen/Qwen2.5-1.5B-Instruct",
        "from a",
    )


def test_parse_args_defaults():
    args = parse_args([])
    assert args.base_url == "http://localhost:8000/v1"
    assert args.port == 7860
    assert args.fake is False
