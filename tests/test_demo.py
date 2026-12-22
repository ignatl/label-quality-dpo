import json
from types import SimpleNamespace
from typing import Any

import pytest

import app
import generate
from app import answer, compare, example_prompts, parse_args, request_kwargs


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


def write_prompts(path, rows):
    path.write_text("".join(json.dumps(r) + "\n" for r in rows))


def row(prompt_id, *turns):
    roles = ["user", "assistant"]
    context = [{"role": roles[i % 2], "content": t} for i, t in enumerate(turns)]
    return {
        "id": prompt_id,
        "domain": "general",
        "language": "english",
        "context": context,
    }


def test_example_prompts_in_order_of_ids(tmp_path):
    path = tmp_path / "p.jsonl"
    write_prompts(path, [row("x", "first"), row("y", "second")])
    assert example_prompts(str(path), ["y", "x"]) == ["second", "first"]


def test_example_prompts_multi_turn(tmp_path):
    path = tmp_path / "p.jsonl"
    write_prompts(path, [row("x", "q", "a", "q2")])
    with pytest.raises(ValueError, match="x: 3 turns"):
        example_prompts(str(path), ["x"])


def test_example_prompts_missing_id(tmp_path):
    path = tmp_path / "p.jsonl"
    write_prompts(path, [row("x", "q")])
    with pytest.raises(KeyError):
        example_prompts(str(path), ["y"])


def test_example_prompts_real_file():
    prompts = example_prompts("eval/heldout_prompts.jsonl", app.EXAMPLE_IDS)
    assert len(prompts) == len(app.EXAMPLE_IDS)
    assert all(p.strip() for p in prompts)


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
