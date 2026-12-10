from collections import Counter, defaultdict
from collections.abc import Iterable, Sequence
from itertools import permutations
from typing import Any

from datasets import load_dataset

from check_duplicates import full_key, row_key
from config import HS3_REVISION


def clean_rows(rows: Iterable[dict[str, Any]]) -> list[dict[str, Any]]:
    """Remove duplicates as decided in reports/data_notes.md.

    Exact copies are reduced to one row. Rows with the same prompt and responses
    but different other fields are all dropped.

    Args:
        rows: HelpSteer3 preference rows.

    Returns:
        The remaining rows, in order of first occurrence.

    Raises:
        Nothing.
    """
    variants: defaultdict[str, dict[str, dict[str, Any]]] = defaultdict(dict)
    for r in rows:
        variants[row_key(r)].setdefault(full_key(r), r)
    return [next(iter(v.values())) for v in variants.values() if len(v) == 1]


def scores(row: dict[str, Any]) -> list[int]:
    """Get the annotator scores of a row.

    Args:
        row: HelpSteer3 preference row.

    Returns:
        One score per annotator, from -3 to 3.

    Raises:
        Nothing.
    """
    return [p["score"] for p in row["individual_preference"]]


def spread(row_scores: Sequence[int]) -> int:
    """Compute the distance between the highest and the lowest score of a row.

    Args:
        row_scores: Annotator scores of one row.

    Returns:
        max - min; 0 means that all annotators gave the same score.

    Raises:
        ValueError: If there are fewer than two scores.
    """
    if len(row_scores) < 2:
        raise ValueError("spread needs at least two scores")
    return max(row_scores) - min(row_scores)


def weighted_kappa(score_lists: Iterable[Sequence[int]]) -> float:
    """Compute quadratic-weighted kappa over all pairs of scores within a row.

    Annotators have no ids, so each pair is counted in both orders: the result
    does not depend on the order of scores in a row. Rows with one score give no pairs.

    Args:
        score_lists: Annotator scores, one sequence per row.

    Returns:
        1 for full agreement, 0 for agreement expected by chance.

    Raises:
        ValueError: If no row has two scores, or if all paired scores are equal.
    """
    pairs = Counter(p for s in score_lists for p in permutations(s, 2))
    total = pairs.total()
    if total == 0:
        raise ValueError("kappa needs at least one row with two scores")

    # Both orders are counted, so the first and the second score have the same distribution.
    marginal: Counter[int] = Counter()
    for (a, _), n in pairs.items():
        marginal[a] += n

    observed = sum(n * (a - b) ** 2 for (a, b), n in pairs.items()) / total
    expected = (
        sum(
            n * m * (a - b) ** 2
            for a, n in marginal.items()
            for b, m in marginal.items()
        )
        / total**2
    )
    if expected == 0:
        raise ValueError("kappa is undefined when all scores are equal")
    return 1 - observed / expected


if __name__ == "__main__":
    train = load_dataset("nvidia/HelpSteer3", revision=HS3_REVISION)["train"]
    rows = clean_rows(train)
    print(f"dataset revision: {HS3_REVISION}")
    print(f"train rows: {len(train)} | after cleaning: {len(rows)}")

    by_count = Counter(len(scores(r)) for r in rows)
    print("rows by number of scores:", dict(sorted(by_count.items())))

    groups: defaultdict[str, list[list[int]]] = defaultdict(list)
    for r in rows:
        s = scores(r)
        if len(s) >= 2:
            groups["all"].append(s)
            groups[r["domain"]].append(s)

    print("\nrows with at least two scores:")
    print(
        f"{'domain':<13}{'rows':>7}{'spread 0':>10}{'spread 1':>10}{'spread 2':>10}"
        f"{'opp. signs':>12}{'kappa':>8}"
    )
    for domain in ["all", *sorted(groups.keys() - {"all"})]:
        group = groups[domain]
        n = len(group)
        spreads = Counter(spread(s) for s in group)
        if max(spreads) > 2:
            raise ValueError(f"unexpected spread in {domain}: {dict(spreads)}")
        opposite = sum(min(s) < 0 < max(s) for s in group)
        print(
            f"{domain:<13}{n:>7}"
            + "".join(f"{spreads[k] / n:>10.1%}" for k in range(3))
            + f"{opposite / n:>12.1%}{weighted_kappa(group):>8.3f}"
        )
