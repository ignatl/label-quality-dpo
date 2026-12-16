from typing import Any

import pytest
from anthropic.types.messages import MessageBatchIndividualResponse

from judge import SYSTEM_PROMPT
from judge_pairs import (
    HAIKU_SYSTEM_PROMPT,
    agreement_by,
    build_request,
    cost,
    parse_args,
    parse_result,
)

PAIR: dict[str, Any] = {
    "id": "0123456789abcdef",
    "prompt": [{"role": "user", "content": "question"}],
    "chosen": [{"role": "assistant", "content": "good answer"}],
    "rejected": [{"role": "assistant", "content": "bad answer"}],
}


def make_response(result, order="candidate_first"):
    return MessageBatchIndividualResponse.model_validate(
        {"custom_id": f"{PAIR['id']}-{order}", "result": result}
    )


def succeeded(text, stop_reason="end_turn"):
    content = [{"type": "thinking", "thinking": "", "signature": "s"}]
    if text is not None:
        content.append({"type": "text", "text": text})
    return {
        "type": "succeeded",
        "message": {
            "id": "msg_1",
            "type": "message",
            "role": "assistant",
            "model": "claude-haiku-5-5",
            "content": content,
            "stop_reason": stop_reason,
            "stop_sequence": None,
            "usage": {"input_tokens": 100, "output_tokens": 20},
        },
    }


def verdict(value):
    return succeeded(f"because\n\nVerdict: {value}")


@pytest.mark.parametrize(
    ("order", "first", "second"),
    [
        ("candidate_first", "good answer", "bad answer"),
        ("baseline_first", "bad answer", "good answer"),
    ],
)
def test_build_request_order(order, first, second):
    request = build_request(PAIR, order)
    assert request["custom_id"] == f"{PAIR['id']}-{order}"
    (message,) = request["params"]["messages"]
    assert f"<response_1>\n{first}\n</response_1>" in message["content"]
    assert f"<response_2>\n{second}\n</response_2>" in message["content"]


def test_build_request_asks_for_plain_text():
    params = build_request(PAIR, "candidate_first")["params"]
    assert params["system"] == HAIKU_SYSTEM_PROMPT
    assert HAIKU_SYSTEM_PROMPT.startswith(SYSTEM_PROMPT)
    assert params["output_config"] == {"effort": "low"}  # no JSON schema


def test_build_request_does_not_change_pair():
    build_request(PAIR, "baseline_first")
    assert PAIR["chosen"][0]["content"] == "good answer"


def test_build_request_rejects_wrong_order():
    with pytest.raises(ValueError):
        build_request(PAIR, "other")


@pytest.mark.parametrize(
    ("value", "order", "winner"),
    [
        ("1", "candidate_first", "candidate"),
        ("2", "candidate_first", "baseline"),
        ("1", "baseline_first", "baseline"),
        ("2", "baseline_first", "candidate"),
        ("tie", "baseline_first", "tie"),
    ],
)
def test_parse_result_winner(value, order, winner):
    row = parse_result(make_response(verdict(value), order))
    assert (row["id"], row["order"]) == (PAIR["id"], order)
    assert (row["winner"], row["verdict"], row["error"]) == (winner, value, None)
    assert (row["prompt_tokens"], row["completion_tokens"]) == (100, 20)


@pytest.mark.parametrize(
    ("text", "value", "explanation"),
    [
        ('It says "yes" and "no".\nVerdict: 2', "2", 'It says "yes" and "no".'),
        ("Because.\n\n**Verdict: 1**", "1", "Because."),
        ("Because.\n\nVerdict: tie  \n\n", "tie", "Because."),
        ("First.\n\nSecond.\nVerdict: 1", "1", "First.\n\nSecond."),
        (
            "Verdict: 1 is tempting.\nVerdict: 1\nBut no.\nVerdict: 2",
            "2",
            "Verdict: 1 is tempting.\nVerdict: 1\nBut no.",
        ),
    ],
)
def test_parse_result_text(text, value, explanation):
    row = parse_result(make_response(succeeded(text)))
    assert (row["verdict"], row["explanation"]) == (value, explanation)
    assert row["error"] is None


@pytest.mark.parametrize(
    ("result", "error"),
    [
        (succeeded(None, "refusal"), "stop_reason: refusal"),
        (succeeded("bec", "max_tokens"), "stop_reason: max_tokens"),
        (succeeded(None), "no verdict"),
        (succeeded("Because."), "no verdict, last line: 'Because.'"),
        (succeeded("Because.\nVerdict: 3"), "no verdict"),
        (succeeded("Because. Verdict: 1"), "no verdict"),
        (succeeded("Verdict: 1\nBecause."), "no verdict"),
        (succeeded("Verdict: 1"), "no explanation"),
        ({"type": "expired"}, "expired"),
        ({"type": "canceled"}, "canceled"),
        (
            {
                "type": "errored",
                "error": {
                    "type": "error",
                    "request_id": None,
                    "error": {"type": "invalid_request_error", "message": "bad schema"},
                },
            },
            "invalid_request_error: bad schema",
        ),
    ],
)
def test_parse_result_without_verdict(result, error):
    row = parse_result(make_response(result))
    assert (row["winner"], row["verdict"], row["explanation"]) == (None, None, None)
    assert row["error"].startswith(error)


def test_cost():
    rows = [{"prompt_tokens": 1_000_000, "completion_tokens": 2_000_000}] * 2
    assert cost(rows) == pytest.approx(1.1)


def test_agreement_by():
    pairs = {"x": {"domain": "code"}, "y": {"domain": "code"}, "z": {"domain": "stem"}}
    winners = {
        "x": ("candidate", "candidate"),
        "y": ("candidate", "tie"),
        "z": (None, "candidate"),
    }
    rows = [
        {"id": i, "order": order, "winner": w}
        for i, both in winners.items()
        for order, w in zip(("candidate_first", "baseline_first"), both, strict=True)
    ]
    assert agreement_by(rows, pairs, lambda p: p["domain"]) == {
        "code": {"pairs": 2, "confirmed": 0.5},
        "stem": {"pairs": 1, "confirmed": 0.0},
    }


def test_collect_needs_batch_ids():
    with pytest.raises(SystemExit):
        parse_args(["collect"])
