import pytest

from judge_common import (
    BOOTSTRAP_SAMPLES,
    ORDERS,
    build_messages,
    failed_ids,
    interval,
    is_cut,
    summarize,
    to_winner,
)

CONTEXT = [
    {"role": "user", "content": "first question"},
    {"role": "assistant", "content": "first answer"},
    {"role": "user", "content": "second question"},
]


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
    system, user = build_messages(CONTEXT, "resp one", "resp two")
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


def test_interval_cuts_2_5_percent_on_each_side():
    values = [float(i) for i in range(BOOTSTRAP_SAMPLES)]
    low, high = interval(values)
    assert sum(v < low for v in values) == sum(v > high for v in values)
    assert sum(v < low for v in values) == 0.025 * BOOTSTRAP_SAMPLES
