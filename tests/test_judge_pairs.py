import pytest

from judge_pairs import agreement_by, cost, parse_args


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
