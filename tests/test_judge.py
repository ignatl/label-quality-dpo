import json
from types import SimpleNamespace
from typing import Any

import pytest
from anthropic import Anthropic
from openai import OpenAIError

from generate import build_row
from judge import (
    JUDGE,
    ORDERS,
    Judgment,
    build_messages,
    failed_ids,
    is_cut,
    judge_batch,
    judge_one,
    load_generations,
    parse_args,
    summarize,
    to_winner,
)

PROMPT: dict[str, Any] = {
    "id": "heldout_000",
    "context": [
        {"role": "user", "content": "first question"},
        {"role": "assistant", "content": "first answer"},
        {"role": "user", "content": "second question"},
    ],
}


def generation(text, model="m"):
    return build_row("heldout_000", model, text, "stop", 1)


def fake_client(result):
    """Client whose parse() records its arguments and returns or raises result."""
    calls = []

    def parse(**kwargs):
        calls.append(kwargs)
        if isinstance(result, Exception):
            raise result
        return result

    completions = SimpleNamespace(parse=parse)
    return SimpleNamespace(chat=SimpleNamespace(completions=completions), calls=calls)


def completion(parsed, refusal=None):
    return SimpleNamespace(
        usage=SimpleNamespace(prompt_tokens=100, completion_tokens=20),
        choices=[
            SimpleNamespace(message=SimpleNamespace(parsed=parsed, refusal=refusal))
        ],
    )


def pair(i, first_order_winner, second_order_winner, **extra):
    """Both rows of one pair, in the order of ORDERS."""
    return [
        {
            "id": i,
            "order": order,
            "winner": winner,
            "explanation": "why.",
            "error": None,
            "identical": False,
            "prompt_tokens": 10,
            "completion_tokens": 1,
            **extra,
        }
        for order, winner in zip(
            ORDERS, (first_order_winner, second_order_winner), strict=True
        )
    ]


@pytest.mark.parametrize(
    ("verdict", "order", "winner"),
    [
        ("1", "candidate_first", "candidate"),
        ("2", "candidate_first", "baseline"),
        ("tie", "candidate_first", "tie"),
        ("1", "baseline_first", "baseline"),
        ("2", "baseline_first", "candidate"),
        ("tie", "baseline_first", "tie"),
    ],
)
def test_to_winner(verdict, order, winner):
    assert to_winner(verdict, order) == winner


@pytest.mark.parametrize(("verdict", "order"), [("3", ORDERS[0]), ("1", "x")])
def test_to_winner_unknown_value(verdict, order):
    with pytest.raises(ValueError):
        to_winner(verdict, order)


def test_build_messages():
    system, user = build_messages(PROMPT["context"], "resp one", "resp two")
    assert system["role"] == "system"
    assert user["role"] == "user"
    assert user["content"] == (
        "<conversation>\n"
        "<user>\nfirst question\n</user>\n"
        "<assistant>\nfirst answer\n</assistant>\n"
        "<user>\nsecond question\n</user>\n"
        "</conversation>\n\n"
        "<response_1>\nresp one\n</response_1>\n\n"
        "<response_2>\nresp two\n</response_2>"
    )


@pytest.mark.parametrize(
    ("order", "shown", "winner"),
    [
        ("candidate_first", ("cand", "base"), "candidate"),
        ("baseline_first", ("base", "cand"), "baseline"),
    ],
)
def test_judge_one(order, shown, winner):
    client = fake_client(completion(Judgment(explanation="why", verdict="1")))
    row = judge_one(
        client,
        PROMPT,
        generation("cand", "model-x"),
        generation("base", "model-y"),
        order,
    )
    [call] = client.calls
    assert call["messages"] == build_messages(PROMPT["context"], *shown)
    assert "model-x" not in str(call["messages"])
    assert "model-y" not in str(call["messages"])
    assert call["model"] == JUDGE["model"]
    assert row == {
        "id": "heldout_000",
        "order": order,
        "candidate_model": "model-x",
        "baseline_model": "model-y",
        "winner": winner,
        "verdict": "1",
        "explanation": "why",
        "error": None,
        "identical": False,
        "judge": JUDGE,
        "prompt_tokens": 100,
        "completion_tokens": 20,
    }


def test_judge_one_identical_responses_skip_api():
    client = fake_client(AssertionError("must not be called"))
    row = judge_one(client, PROMPT, generation("x"), generation("x"), ORDERS[0])
    assert client.calls == []
    assert (row["winner"], row["identical"], row["error"]) == ("tie", True, None)


def test_judge_one_api_error():
    client = fake_client(OpenAIError("boom"))
    row = judge_one(client, PROMPT, generation("x"), generation("y"), ORDERS[0])
    assert (row["winner"], row["error"]) == (None, "OpenAIError: boom")


def test_judge_one_refusal():
    client = fake_client(completion(None, refusal="cannot help"))
    row = judge_one(client, PROMPT, generation("x"), generation("y"), ORDERS[0])
    assert (row["winner"], row["error"]) == (None, "no verdict, refusal: cannot help")
    assert row["prompt_tokens"] == 100


def test_judge_batch(monkeypatch):
    sent = []

    def submit(client, pairs):
        sent.extend(pairs)
        return ["batch"]

    def collect(client, batch_ids):
        assert batch_ids == ["batch"]
        # The batch returns rows in another order than the prompts.
        return [
            {
                "id": "p1",
                "order": order,
                "winner": winner,
                "verdict": "1",
                "explanation": "why",
                "error": None,
                "identical": False,
                "prompt_tokens": 100,
                "completion_tokens": 20,
            }
            for order, winner in (
                ("baseline_first", "baseline"),
                ("candidate_first", "candidate"),
            )
        ]

    monkeypatch.setattr("judge_pairs.submit", submit)
    monkeypatch.setattr("judge_pairs.collect", collect)
    client = Anthropic(api_key="unused")
    prompts = [{**PROMPT, "id": i} for i in ("p0", "p1")]
    candidate = {"p0": generation("same"), "p1": generation("cand", "model-x")}
    baseline = {"p0": generation("same"), "p1": generation("base", "model-y")}
    rows = judge_batch(client, prompts, candidate, baseline, {"model": "j"})

    assert sent == [
        {
            "id": "p1",
            "prompt": PROMPT["context"],
            "chosen": [{"content": "cand"}],
            "rejected": [{"content": "base"}],
        }
    ]
    assert [(r["id"], r["order"], r["winner"]) for r in rows] == [
        ("p0", "candidate_first", "tie"),
        ("p0", "baseline_first", "tie"),
        ("p1", "candidate_first", "candidate"),
        ("p1", "baseline_first", "baseline"),
    ]
    assert rows[2]["candidate_model"] == "model-x"
    assert rows[2]["baseline_model"] == "model-y"
    assert all(r["judge"] == {"model": "j"} for r in rows)


def test_summarize_judge_always_picks_first_position():
    s = summarize(
        pair("a", "candidate", "baseline") + pair("b", "candidate", "baseline")
    )
    assert s["win_rate"] == 0.5
    assert (s["win_rate_candidate_first"], s["win_rate_candidate_second"]) == (1, 0)
    assert s["position_gap"] == 1
    assert s["order_agreement"] == 0
    assert (s["wins"], s["ties"], s["losses"]) == (0, 2, 0)


def test_summarize_judge_always_picks_candidate():
    s = summarize(
        pair("a", "candidate", "candidate") + pair("b", "candidate", "candidate")
    )
    assert (s["win_rate"], s["win_rate_low"], s["win_rate_high"]) == (1, 1, 1)
    assert s["position_gap"] == 0
    assert s["order_agreement"] == 1
    assert (s["wins"], s["ties"], s["losses"]) == (2, 0, 0)


def test_summarize_mixed():
    s = summarize(
        pair("a", "candidate", "candidate")  # 1
        + pair("b", "candidate", "tie")  # 0.75
        + pair("c", "tie", "tie", identical=True)  # 0.5
        + pair("d", "baseline", "baseline")  # 0
    )
    assert s["win_rate"] == 2.25 / 4
    assert s["win_rate_low"] < s["win_rate"] < s["win_rate_high"]
    assert (s["wins"], s["ties"], s["losses"]) == (2, 1, 1)
    assert s["identical"] == 1
    assert s["order_agreement"] == 2 / 3  # without the identical pair
    assert (s["prompt_tokens"], s["completion_tokens"]) == (80, 8)


def test_summarize_excludes_pair_failed_in_one_order():
    failed = pair("b", "baseline", None)
    failed[1]["error"] = "x"
    rows = pair("a", "candidate", "candidate") + failed
    assert failed_ids(rows) == ["b"]
    s = summarize(rows)
    assert (s["pairs"], s["failed"], s["win_rate"]) == (2, 1, 1)


def test_summarize_all_failed():
    s = summarize(pair("a", None, None, error="x"))
    assert (s["pairs"], s["failed"]) == (1, 1)
    assert "win_rate" not in s


@pytest.mark.parametrize(
    ("explanation", "cut"),
    [
        ("Response 1 is correct.", False),
        ("Response 1 is correct. \n", False),
        ("Is it correct?", False),
        ("Response 1 is correct (mostly)", False),
        ('It says "yes"', False),
        ("It says “yes”", False),
        ("Response 2 says ", True),
        ("Response 2 is wrong (", True),
        ("Response 2 is wrong,", True),
        ("", True),
    ],
)
def test_is_cut(explanation, cut):
    assert is_cut(explanation) is cut


def test_summarize_counts_cut_explanations():
    rows = pair("a", "candidate", "candidate", explanation="It says")
    rows += pair("b", "baseline", "baseline")
    rows += pair("c", "tie", "tie", identical=True, explanation=None)
    s = summarize(rows)
    assert s["cut_explanations"] == 2  # verdicts, not pairs
    assert (s["failed"], s["win_rate"]) == (0, 0.5)  # they are not excluded


def test_load_generations(tmp_path):
    path = tmp_path / "g.jsonl"
    path.write_text(json.dumps(generation("x")) + "\n")
    assert load_generations(str(path), ["heldout_000"]) == {
        "heldout_000": generation("x")
    }
    with pytest.raises(ValueError, match="heldout_001: missing"):
        load_generations(str(path), ["heldout_000", "heldout_001"])


def test_parse_args():
    args = parse_args(
        ["--judge", "haiku", "--candidate", "c", "--baseline", "b", "--out", "o"]
    )
    assert (args.judge, args.candidate, args.baseline, args.out) == (
        "haiku",
        "c",
        "b",
        "o",
    )
    assert args.prompts == "eval/heldout_prompts.jsonl"


@pytest.mark.parametrize("missing", ["--judge", "--candidate", "--baseline", "--out"])
def test_parse_args_required(missing):
    given = {"--judge": "gpt", "--candidate": "v", "--baseline": "v", "--out": "v"}
    del given[missing]
    argv = [x for item in given.items() for x in item]
    with pytest.raises(SystemExit):
        parse_args(argv)
