import pytest

from check_duplicates import key
from judge_human_check import (
    LONGER,
    NOT_LONGER,
    bootstrap_diff_ci,
    build_pairs,
    group_scores,
    pair_scores,
)


def context(text):
    return [{"role": "user", "content": text}]


def row(prompt, preference, response1="one", response2="two"):
    return {
        "domain": "general",
        "language": "english",
        "context": context(prompt),
        "response1": response1,
        "response2": response2,
        "overall_preference": preference,
    }


def judged(i, first, second, error=None):
    """Both judge rows of one pair."""
    return [
        {"id": i, "winner": first, "error": None},
        {"id": i, "winner": second, "error": error},
    ]


@pytest.mark.parametrize(
    ("preference", "chosen", "rejected"), [(-2, "one", "two"), (1, "two", "one")]
)
def test_build_pairs_chosen_side(preference, chosen, rejected):
    [pair], dropped = build_pairs([row("p", preference)], set())
    assert (pair["chosen"], pair["rejected"]) == (chosen, rejected)
    assert (pair["id"], pair["overall_preference"]) == ("human_000", preference)
    assert not dropped


def test_build_pairs_drops_unusable_rows():
    rows = [
        row("in train", 1),
        row("tie", 0),
        row("empty", 1, response1=" "),
        row("same", 1, response1="x", response2="x"),
        row("kept", 1),
        row("kept", -1),
        row("tie", 2),  # the prompt is usable: its first row was dropped
    ]
    pairs, dropped = build_pairs(rows, {key(context("in train"))})
    assert [(p["id"], p["context"]) for p in pairs] == [
        ("human_000", context("kept")),
        ("human_001", context("tie")),
    ]
    assert dropped == {
        "train_overlap": 1,
        "tie": 1,
        "empty_response": 1,
        "same_responses": 1,
        "repeated_prompt": 1,
    }


def test_pair_scores():
    rows = (
        judged("a", "candidate", "candidate")
        + judged("b", "candidate", "baseline")
        + judged("c", "tie", "baseline")
        + judged("d", "candidate", None, error="x")
    )
    assert pair_scores(rows) == {"a": 1.0, "b": 0.5, "c": 0.25}


def test_group_scores():
    prompts = [
        {"id": "a", "domain": "code", "overall_preference": -3},
        {"id": "b", "domain": "stem", "overall_preference": 3},
        {"id": "failed", "domain": "stem", "overall_preference": 1},
    ]
    groups = group_scores(
        {"a": 1.0, "b": 0.5},
        prompts,
        {"a": "long", "b": "same"},
        {"a": "x", "b": "size"},
    )
    assert groups == {
        "all": [1.0, 0.5],
        "domain code": [1.0],
        "domain stem": [0.5],
        "strength 3": [1.0, 0.5],
        LONGER: [1.0],
        NOT_LONGER: [0.5],
    }


def test_bootstrap_diff_ci():
    assert bootstrap_diff_ci([1.0, 1.0], [0.0, 0.0]) == (1.0, 1.0)
    low, high = bootstrap_diff_ci([0.0, 1.0] * 20, [0.0, 1.0] * 20)
    assert low < 0 < high
