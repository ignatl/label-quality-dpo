"""Check the judge of eval/judge.py against the HelpSteer3 annotators.

build writes human-labeled validation pairs in the format that judge.py reads: the
response chosen by the annotators is the candidate, the rejected one the baseline.
The win rate of judge.py is then its agreement with the annotators. report splits
this agreement by domain, preference strength and response length.

Usage (PYTHONPATH is needed to import the scripts in data/):
    PYTHONPATH=data uv run python eval/judge_human_check.py build
    uv run --env-file .env python eval/judge.py --judge haiku \
        --prompts eval/human_prompts.jsonl --candidate eval/human_chosen.jsonl \
        --baseline eval/human_rejected.jsonl --out eval/judge_haiku_human.jsonl
    PYTHONPATH=data uv run python eval/judge_human_check.py report \
        --judgments eval/judge_haiku_human.jsonl
"""

import argparse
import json
import random
from collections import Counter, defaultdict
from collections.abc import Iterable
from typing import Any

from generate import build_row, load_prompts
from judge_common import BOOTSTRAP_SAMPLES, SCORES, SEED, bootstrap_ci, failed_ids
from make_heldout import key

PROMPTS = "eval/human_prompts.jsonl"
CHOSEN = "eval/human_chosen.jsonl"
REJECTED = "eval/human_rejected.jsonl"
LONGER = "chosen longer"
NOT_LONGER = "chosen not longer"


def build_pairs(
    rows: Iterable[dict[str, Any]], train_keys: set[str]
) -> tuple[list[dict[str, Any]], Counter[str]]:
    """Select human-labeled pairs, one per prompt.

    Args:
        rows: HelpSteer3 preference rows.
        train_keys: make_heldout.key of every train prompt.

    Returns:
        Pairs in row order, as dicts with id, domain, language, context,
        overall_preference, chosen and rejected; and the number of dropped rows per
        reason: train_overlap, tie, empty_response, same_responses, repeated_prompt.

    Raises:
        KeyError: A row lacks a required field.
    """
    seen: set[str] = set()
    pairs: list[dict[str, Any]] = []
    dropped: Counter[str] = Counter()
    for r in rows:
        k = key(r["context"])
        preference = r["overall_preference"]
        # Negative: response1 is better. Positive: response2 is better.
        chosen, rejected = r["response1"], r["response2"]
        if preference > 0:
            chosen, rejected = rejected, chosen
        if k in train_keys:
            dropped["train_overlap"] += 1
        elif preference == 0:
            dropped["tie"] += 1
        elif not chosen.strip() or not rejected.strip():
            dropped["empty_response"] += 1
        elif chosen == rejected:
            dropped["same_responses"] += 1
        elif k in seen:
            dropped["repeated_prompt"] += 1
        else:
            seen.add(k)
            pairs.append(
                {
                    "id": f"human_{len(pairs):03d}",
                    "domain": r["domain"],
                    "language": r["language"],
                    "context": r["context"],
                    "overall_preference": preference,
                    "chosen": chosen,
                    "rejected": rejected,
                }
            )
    return pairs, dropped


def pair_scores(rows: list[dict[str, Any]]) -> dict[str, float]:
    """Compute the agreement score of every pair, as in judge.summarize.

    Args:
        rows: Output lines of judge.py, both orders for every pair.

    Returns:
        Mean score over both orders by pair id, without failed pairs. 1 means that
        the judge picked the annotators' choice in both orders.

    Raises:
        KeyError: A row lacks a required key.
    """
    failed = set(failed_ids(rows))
    scores: defaultdict[str, list[float]] = defaultdict(list)
    for r in rows:
        if r["id"] not in failed:
            scores[r["id"]].append(SCORES[r["winner"]])
    return {i: sum(s) / len(s) for i, s in scores.items()}


def group_scores(
    scores: dict[str, float],
    prompts: list[dict[str, Any]],
    chosen: dict[str, str],
    rejected: dict[str, str],
) -> dict[str, list[float]]:
    """Split the pair scores into the groups of the report.

    Args:
        scores: Output of pair_scores.
        prompts: Prompt objects with id, domain and overall_preference.
        chosen: Chosen responses by pair id.
        rejected: Rejected responses by pair id.

    Returns:
        Scores by group name: "all", "domain <name>", "strength <1-3>", LONGER and
        NOT_LONGER (length in characters). A pair is in four groups.

    Raises:
        KeyError: A scored pair has no response, or a prompt lacks a required key.
    """
    groups: defaultdict[str, list[float]] = defaultdict(list)
    for p in prompts:
        i = p["id"]
        if i not in scores:
            continue
        longer = len(chosen[i]) > len(rejected[i])
        for name in (
            "all",
            f"domain {p['domain']}",
            f"strength {abs(p['overall_preference'])}",
            LONGER if longer else NOT_LONGER,
        ):
            groups[name].append(scores[i])
    return dict(groups)


def bootstrap_diff_ci(a: list[float], b: list[float]) -> tuple[float, float]:
    """Compute a 95% percentile bootstrap interval of mean(a) - mean(b).

    Args:
        a: Scores of one group of pairs.
        b: Scores of another group without common pairs.

    Returns:
        Lower and upper bound.

    Raises:
        IndexError: a or b is empty.
    """
    rng = random.Random(SEED)
    diffs = sorted(
        sum(rng.choices(a, k=len(a))) / len(a) - sum(rng.choices(b, k=len(b))) / len(b)
        for _ in range(BOOTSTRAP_SAMPLES)
    )
    return diffs[int(0.025 * BOOTSTRAP_SAMPLES)], diffs[
        int(0.975 * BOOTSTRAP_SAMPLES) - 1
    ]


def write_jsonl(path: str, rows: Iterable[dict[str, Any]]) -> None:
    """Write one JSON object per line.

    Args:
        path: Output path; an existing file is overwritten.
        rows: Objects to write.

    Returns:
        Nothing.

    Raises:
        OSError: The file cannot be written.
    """
    with open(path, "w") as f:
        for r in rows:
            f.write(json.dumps(r, ensure_ascii=False) + "\n")


def build() -> None:
    """Write the prompts and both response files.

    Returns:
        Nothing.

    Raises:
        OSError: A file cannot be written.
    """
    # Imported here, not at the top: report does not need it.
    from datasets import load_dataset

    from config import HS3_REVISION

    ds = load_dataset("nvidia/HelpSteer3", revision=HS3_REVISION)
    train_keys = {key(c) for c in ds["train"]["context"]}
    pairs, dropped = build_pairs(ds["validation"], train_keys)
    write_jsonl(
        PROMPTS,
        (
            {k: v for k, v in p.items() if k not in ("chosen", "rejected")}
            for p in pairs
        ),
    )
    for path, side in ((CHOSEN, "chosen"), (REJECTED, "rejected")):
        # judge.py needs the fields of generate.py; the token count is not known.
        # sampling is cleared: these responses were not generated by generate.py.
        write_jsonl(
            path,
            (
                {
                    **build_row(p["id"], f"helpsteer3-{side}", p[side], "stop", 0),
                    "n_tokens": None,
                    "sampling": None,
                }
                for p in pairs
            ),
        )
    longer = sum(len(p["chosen"]) > len(p["rejected"]) for p in pairs)
    print(f"pairs: {len(pairs)} | dropped: {dict(dropped)}")
    print(f"domains: {dict(Counter(p['domain'] for p in pairs))}")
    print(f"chosen longer: {longer / len(pairs):.3f}")


def print_agreement(
    scores: dict[str, float],
    prompts: list[dict[str, Any]],
    chosen: dict[str, str],
    rejected: dict[str, str],
) -> None:
    """Print the agreement per group and the difference by response length.

    Args:
        scores: Agreement with the annotators by pair id.
        prompts: Prompt objects with id, domain and overall_preference.
        chosen: Chosen responses by pair id.
        rejected: Rejected responses by pair id.

    Returns:
        Nothing.

    Raises:
        KeyError: A scored pair has no response, or LONGER or NOT_LONGER has no pairs.
    """
    groups = group_scores(scores, prompts, chosen, rejected)
    for name, values in sorted(groups.items()):
        low, high = bootstrap_ci(values)
        mean = sum(values) / len(values)
        print(f"{name}: {mean:.3f} ({low:.3f}-{high:.3f}), {len(values)} pairs")
    a, b = groups[LONGER], groups[NOT_LONGER]
    low, high = bootstrap_diff_ci(a, b)
    print(
        f"longer minus not longer: {sum(a) / len(a) - sum(b) / len(b):.3f} "
        f"({low:.3f} to {high:.3f})"
    )


def report(judgments: str) -> None:
    """Print the agreement with the annotators per group of pairs.

    Args:
        judgments: Output file of judge.py for the pairs written by build.

    Returns:
        Nothing.

    Raises:
        OSError: An input file cannot be opened.
    """
    rows = load_prompts(judgments)
    chosen, rejected = (
        {r["id"]: r["response"] for r in load_prompts(path)}
        for path in (CHOSEN, REJECTED)
    )
    print_agreement(pair_scores(rows), load_prompts(PROMPTS), chosen, rejected)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("build")
    commands.add_parser("report").add_argument("--judgments", required=True)
    args = parser.parse_args()
    if args.command == "build":
        build()
    else:
        report(args.judgments)
