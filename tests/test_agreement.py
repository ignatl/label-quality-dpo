import pytest

from agreement import clean_rows, scores, spread, weighted_kappa


def make_row(prompt, row_scores):
    return {
        "context": [{"role": "user", "content": prompt}],
        "response1": "a",
        "response2": "b",
        "individual_preference": [{"score": s, "reasoning": ""} for s in row_scores],
    }


def test_clean_rows_keeps_one_of_exact_copies():
    row, other = make_row("x", [1, 2]), make_row("y", [1, 2])
    assert clean_rows([row, other, make_row("x", [1, 2])]) == [row, other]


def test_clean_rows_drops_all_conflicting_rows():
    other = make_row("y", [1, 2])
    rows = [make_row("x", [1, 2]), make_row("x", [1, 2]), make_row("x", [3, 3]), other]
    assert clean_rows(rows) == [other]


def test_scores():
    assert scores(make_row("x", [-1, -3, -2])) == [-1, -3, -2]


def test_spread():
    assert spread([-1, 1, 1]) == 2
    assert spread([2, 2]) == 0


@pytest.mark.parametrize("row_scores", [[], [3]])
def test_spread_needs_two_scores(row_scores):
    with pytest.raises(ValueError):
        spread(row_scores)


def test_kappa_is_one_for_full_agreement():
    assert weighted_kappa([[-2, -2, -2], [3, 3]]) == 1


def test_kappa_matches_manual_calculation():
    # Pairs: (1,2), (2,1), (3,3), (3,3). Observed = 2/4.
    # Expected = 2 * variance of [1, 2, 3, 3] = 2 * 0.6875. 1 - 0.5 / 1.375 = 7/11.
    assert weighted_kappa([[1, 2], [3, 3]]) == pytest.approx(7 / 11)


def test_kappa_does_not_depend_on_score_order():
    assert weighted_kappa([[1, 2, 3], [-1, 1]]) == weighted_kappa([[3, 1, 2], [1, -1]])


def test_kappa_ignores_rows_with_one_score():
    assert weighted_kappa([[1, 2], [3, 3], [-3]]) == weighted_kappa([[1, 2], [3, 3]])


@pytest.mark.parametrize("score_lists", [[], [[1], [2]], [[2, 2], [2, 2]]])
def test_kappa_undefined(score_lists):
    with pytest.raises(ValueError):
        weighted_kappa(score_lists)
