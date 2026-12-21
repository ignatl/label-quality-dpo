import math

import pytest

from reward_votes import (
    MAX_TOKENS,
    MODELS,
    agreement_scores,
    build_row,
    count_overlap,
    first_user_message,
    kept_ids,
    make_batches,
    parse_args,
    vote,
)


def row(pair_id, chosen, rejected):
    return {"id": pair_id, "score_chosen": chosen, "score_rejected": rejected}


@pytest.mark.parametrize(
    ("chosen", "rejected", "against"),
    [(1.0, 0.5, False), (0.5, 1.0, True), (1.0, 1.0, False), (-2.0, -1.0, True)],
)
def test_vote(chosen, rejected, against):
    assert vote(chosen, rejected) is against


def test_kept_ids_allows_one_vote_against():
    against = {"zero": 0, "one": 1, "two": 2, "three": 3}
    rows_by_model = {
        f"m{m}": [row(i, 0.0, 1.0 if m < n else -1.0) for i, n in against.items()]
        for m in range(3)
    }
    assert kept_ids(rows_by_model) == {"zero", "one"}
    assert kept_ids(rows_by_model, max_against=0) == {"zero"}


def test_kept_ids_equal_scores_are_not_against():
    rows = [row("x", 1.0, 1.0)]
    assert kept_ids({"m0": rows, "m1": rows, "m2": rows}) == {"x"}


def test_kept_ids_needs_a_score_from_every_model():
    good = [row("x", 1.0, 0.0), row("missing", 1.0, 0.0), row("failed", 1.0, 0.0)]
    rows_by_model = {
        "m0": good,
        "m1": good,
        "m2": [row("x", 1.0, 0.0), row("failed", None, 0.0)],
    }
    assert kept_ids(rows_by_model) == {"x"}


def test_kept_ids_without_models():
    with pytest.raises(ValueError):
        kept_ids({})


def test_agreement_scores():
    rows = [
        row("right", 2.0, 1.0),
        row("equal", 1.0, 1.0),
        row("wrong", 1.0, 2.0),
        row("failed", 1.0, None),
    ]
    assert agreement_scores(rows) == {"right": 1.0, "equal": 0.5, "wrong": 0.0}


def test_make_batches_keeps_the_budget():
    lengths = [3, 10, 1, 4, 5, 30]
    batches = make_batches(lengths, 10)
    assert batches == [[5], [1], [4, 3], [0, 2]]
    assert sorted(i for b in batches for i in b) == list(range(len(lengths)))


def test_first_user_message():
    messages = [
        {"role": "system", "content": "s"},
        {"role": "user", "content": "first"},
        {"role": "user", "content": "second"},
    ]
    assert first_user_message(messages) == "first"
    assert first_user_message(messages[:1]) is None


def test_count_overlap():
    def pair(prompt, chosen, rejected):
        messages = [{"role": "user", "content": prompt}]
        return {"prompt": messages, "chosen": chosen, "rejected": rejected}

    seen = {"p": {"a", "b"}, "q": {"c"}}
    pairs = [
        pair("p", "a\n", "b"),  # both responses, surrounding whitespace is ignored
        pair("p", "a", "x"),
        pair("p", "x", "y"),
        pair("q", "a", "b"),  # the responses belong to another prompt
        pair("new", "a", "b"),
    ]
    assert count_overlap(pairs, seen) == {
        "prompt": 4,
        "one_response": 2,
        "both_responses": 1,
    }


def test_build_row():
    model = {"id": "m", "revision": "r"}
    assert build_row("x", model, (1.0, 2.0), (10, MAX_TOKENS)) == {
        "id": "x",
        "model": "m",
        "revision": "r",
        "score_chosen": 1.0,
        "score_rejected": 2.0,
        "n_tokens_chosen": 10,
        "n_tokens_rejected": MAX_TOKENS,
        "truncated": False,
    }


def test_build_row_without_a_score():
    model = {"id": "m", "revision": "r"}
    cut = build_row("x", model, (1.0, None), (10, MAX_TOKENS + 1))
    assert cut["truncated"]
    assert cut["score_rejected"] is None
    assert build_row("x", model, (math.nan, 1.0), (1, 1))["score_chosen"] is None


def test_revisions_are_commits():
    assert all(len(m["revision"]) == 40 for m in MODELS.values())


def test_parse_args_rejects_unknown_model():
    with pytest.raises(SystemExit):
        parse_args(["score", "--model", "x", "--pairs", "human", "--out", "o"])
