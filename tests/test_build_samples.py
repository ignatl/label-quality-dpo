from collections import Counter

import pytest

from build_samples import (
    MAX_TOKENS,
    build_pool,
    confirmed_ids,
    describe,
    domain_quotas,
    drop_reason,
    flip,
    take,
    to_pair,
)
from reward_votes import kept_ids


def make_row(prompt="x", preference=-2, row_scores=(-2, -2), **fields):
    return {
        "domain": "general",
        "language": "english",
        "context": [{"role": "user", "content": prompt}],
        "response1": "first",
        "response2": "second",
        "overall_preference": preference,
        "individual_preference": [{"score": s} for s in row_scores],
        **fields,
    }


def make_pairs(domains):
    return [to_pair(make_row(prompt=str(i), domain=d)) for i, d in enumerate(domains)]


def short(messages):
    return 10


@pytest.mark.parametrize(
    ("preference", "chosen", "rejected"),
    [(-1, "first", "second"), (3, "second", "first")],
)
def test_to_pair_label_direction(preference, chosen, rejected):
    pair = to_pair(make_row(preference=preference))
    assert pair["prompt"] == [{"role": "user", "content": "x"}]
    assert pair["chosen"] == [{"role": "assistant", "content": chosen}]
    assert pair["rejected"] == [{"role": "assistant", "content": rejected}]


def test_to_pair_rejects_tie():
    with pytest.raises(ValueError):
        to_pair(make_row(preference=0))


@pytest.mark.parametrize(
    ("row", "reason"),
    [
        (make_row(), None),
        (make_row(preference=0, row_scores=(-1, 1)), "tie"),
        (make_row(row_scores=(-2,)), "one_score"),
        (make_row(response2=" \n"), "empty_response"),
        (make_row(response2="first"), "same_responses"),
    ],
)
def test_drop_reason(row, reason):
    assert drop_reason(row, short) == reason


@pytest.mark.parametrize("long_response", ["first", "second"])
def test_drop_reason_checks_length_of_both_responses(long_response):
    def count(messages):
        return MAX_TOKENS + (messages[-1]["content"] == long_response)

    assert drop_reason(make_row(), count) == "too_long"


def test_drop_reason_allows_max_tokens():
    assert drop_reason(make_row(), lambda messages: MAX_TOKENS) is None


def test_build_pool_keeps_one_pair_per_prompt():
    rows = [
        make_row("x"),
        make_row("x", response1="other"),
        make_row("y"),
        make_row("z", preference=0),
    ]
    pool, dropped = build_pool(rows, short)
    assert sorted(p["prompt"][0]["content"] for p in pool) == ["x", "y"]
    assert dropped == {"repeated_prompt": 1, "tie": 1}


def test_build_pool_is_reproducible():
    rows = [make_row(str(i)) for i in range(50)]
    first, _ = build_pool(rows, short)
    assert first == build_pool(rows, short)[0]
    assert [p["prompt"][0]["content"] for p in first] != [str(i) for i in range(50)]


def test_domain_quotas_sum_to_size():
    # Exact shares of 10: 4.29, 4.29, 1.43. The leftover goes to the largest remainder.
    pool = make_pairs(["a"] * 3 + ["b"] * 3 + ["c"])
    assert domain_quotas(pool, 10) == {"a": 4, "b": 4, "c": 2}


def test_take_fills_quotas_in_pool_order():
    pool = make_pairs(["a", "b", "a", "a", "b"])
    sample = take(pool, {"a": 2, "b": 1}, lambda p: p is not pool[0])
    assert sample == [pool[1], pool[2], pool[3]]


def test_take_fails_if_domain_is_short():
    pool = make_pairs(["a", "b"])
    with pytest.raises(ValueError, match="'b': 1"):
        take(pool, {"a": 1, "b": 2}, lambda p: True)


def test_flip_swaps_exact_share():
    sample = make_pairs(["a"] * 100)
    flipped = flip(sample, 0.3)
    assert [p["id"] for p in flipped] == [p["id"] for p in sample]
    assert Counter(p["flipped"] for p in flipped) == {True: 30, False: 70}
    for before, after in zip(sample, flipped, strict=True):
        if after["flipped"]:
            assert after["chosen"] == before["rejected"]
            assert after["rejected"] == before["chosen"]
        else:
            assert after == before
    assert not any(p["flipped"] for p in sample)


@pytest.mark.parametrize("share", [-0.1, 1.1])
def test_flip_rejects_wrong_share(share):
    with pytest.raises(ValueError):
        flip([], share)


def test_confirmed_ids_needs_both_orders():
    def verdict(pair_id, order, winner):
        return {"id": pair_id, "order": order, "winner": winner}

    first, second = "candidate_first", "baseline_first"
    verdicts = [
        verdict("both", first, "candidate"),
        verdict("both", second, "candidate"),
        verdict("one", first, "candidate"),
        verdict("one", second, "baseline"),
        verdict("tie", first, "candidate"),
        verdict("tie", second, "tie"),
        verdict("failed", first, "candidate"),
        verdict("failed", second, None),
        verdict("missing", first, "candidate"),
    ]
    assert confirmed_ids(verdicts) == {"both"}


def test_sample_e_takes_pairs_kept_by_the_votes():
    pool = make_pairs(["a", "a", "a", "b", "b"])
    # Number of models that vote against each pair of the pool.
    against = [2, 1, 0, 3, 0]
    rows_by_model = {
        f"m{m}": [
            {
                "id": p["id"],
                "score_chosen": 0.0,
                "score_rejected": 1.0 if m < n else -1.0,
            }
            for p, n in zip(pool, against, strict=True)
        ]
        for m in range(3)
    }
    kept = kept_ids(rows_by_model)
    sample = take(pool, {"a": 2, "b": 1}, lambda p: p["id"] in kept)
    assert sample == [pool[1], pool[2], pool[4]]
    with pytest.raises(ValueError, match="'b': 1"):
        take(pool, {"a": 2, "b": 2}, lambda p: p["id"] in kept)


def test_describe():
    sample = flip(make_pairs(["a", "b"]), 0.5)
    stats = describe(sample, {sample[0]["id"]})
    assert stats == {
        "rows": 2,
        "domains": {"a": 1, "b": 1},
        "strength": {"2": 1.0},
        "spread": {"0": 1.0},
        "chosen_longer": 0.5,  # "second" is longer and is chosen only after the swap
        "flipped": 1,
        "in_a": 0.5,
    }
