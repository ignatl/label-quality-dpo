"""Judge the HelpSteer3 pool with Claude, to select the pairs of sample d.

Every pair is judged twice, once in each order, by the judge of eval/judge_haiku.py.
The response chosen by the annotators is passed as the candidate, so the win rate
is the agreement of the judge with the annotators. When the samples were built, the
trained models were to be compared by another judge, so that sample d does not teach
the preferences of its own examiner. This judge later became the main one, see
reports/eval_notes.md.

Usage (PYTHONPATH is needed to import the judge from eval/):
    PYTHONPATH=eval uv run --env-file .env python data/judge_pairs.py submit
    PYTHONPATH=eval uv run --env-file .env python data/judge_pairs.py collect \
        --batch-ids <ids printed by submit>

collect waits until the batches end. It exits with code 1 if more than
MAX_FAILED_SHARE of the pairs have no verdict in at least one order. The output
file is written in either case.
"""

import argparse
import os
import sys
from collections import defaultdict
from collections.abc import Callable
from pathlib import Path
from typing import Any

from anthropic import Anthropic
from datasets import Dataset

from build_samples import VERDICTS, confirmed_ids, load_pool
from judge_common import MAX_FAILED_SHARE, failed_ids, summarize
from judge_haiku import (
    EFFORT,
    HAIKU_SYSTEM_PROMPT,
    MAX_TOKENS,
    MODEL,
    collect,
    submit,
)

# Batch prices in USD per 1M tokens, half of the standard ones (2026-12-10).
INPUT_PRICE = 0.05
OUTPUT_PRICE = 0.25


def cost(rows: list[dict[str, Any]]) -> float:
    """Compute the price of the judged requests.

    Args:
        rows: Output rows as built by judge_haiku.parse_result.

    Returns:
        Price in USD at batch rates.

    Raises:
        KeyError: A row lacks prompt_tokens or completion_tokens.
    """
    return (
        sum(r["prompt_tokens"] for r in rows) * INPUT_PRICE
        + sum(r["completion_tokens"] for r in rows) * OUTPUT_PRICE
    ) / 1e6


def agreement_by(
    rows: list[dict[str, Any]],
    pairs: dict[str, dict[str, Any]],
    group: Callable[[dict[str, Any]], str],
) -> dict[str, dict[str, float]]:
    """Compute the agreement of the judge with the annotators per group of pairs.

    Args:
        rows: Output rows as built by judge_haiku.parse_result, both orders for every pair.
        pairs: Pairs of the pool by id.
        group: Returns the group name of a pair.

    Returns:
        For every group, sorted by name: pairs (count, with failed ones) and
        confirmed (share of pairs where the judge agrees in both orders).

    Raises:
        KeyError: A row has an id that is not in pairs.
    """
    ids: defaultdict[str, set[str]] = defaultdict(set)
    for r in rows:
        ids[group(pairs[r["id"]])].add(r["id"])
    confirmed = confirmed_ids(rows)
    return {
        name: {"pairs": len(g), "confirmed": len(g & confirmed) / len(g)}
        for name, g in sorted(ids.items())
    }


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    """Parse command-line arguments.

    Args:
        argv: Arguments without the program name; None means sys.argv[1:].

    Returns:
        Namespace with command; limit for submit; batch_ids and out for collect.

    Raises:
        SystemExit: Arguments are invalid, or --help was given.
    """
    p = argparse.ArgumentParser()
    commands = p.add_subparsers(dest="command", required=True)
    s = commands.add_parser("submit")
    s.add_argument("--limit", type=int, help="judge only the first pairs of the pool")
    c = commands.add_parser("collect")
    c.add_argument("--batch-ids", nargs="+", required=True)
    c.add_argument("--out", default=str(VERDICTS))
    return p.parse_args(argv)


if __name__ == "__main__":
    args = parse_args()
    client = Anthropic()
    pool, _ = load_pool()

    if args.command == "submit":
        print("batch ids:", *submit(client, pool[: args.limit]))
        sys.exit()

    import wandb

    rows = collect(client, args.batch_ids)
    Path(args.out).parent.mkdir(exist_ok=True)
    Dataset.from_list(rows).to_parquet(args.out)

    pairs = {p["id"]: p for p in pool}
    stats = {
        **summarize(rows),
        "confirmed": len(confirmed_ids(rows)),
        "cost_usd": cost(rows),
        "by_domain": agreement_by(rows, pairs, lambda p: p["domain"]),
        "by_spread": agreement_by(rows, pairs, lambda p: str(p["spread"])),
        "by_strength": agreement_by(
            rows, pairs, lambda p: str(abs(p["overall_preference"]))
        ),
    }
    print(f"judged pairs: {stats['pairs']} of {len(pool)} in the pool")
    for name, value in stats.items():
        print(
            f"{name}: {value:.3f}" if isinstance(value, float) else f"{name}: {value}"
        )

    run = wandb.init(
        project=os.environ.get("WANDB_PROJECT", "label-quality-dpo"),
        job_type="judge-pairs",
        name=f"judge-pairs:{Path(args.out).stem}",
        config={
            "model": MODEL,
            "effort": EFFORT,
            "max_tokens": MAX_TOKENS,
            "system_prompt": HAIKU_SYSTEM_PROMPT,
            "batch_ids": args.batch_ids,
            "out": args.out,
        },
    )
    run.summary.update(stats)
    artifact = wandb.Artifact(Path(args.out).stem, type="judgments")
    artifact.add_file(args.out)
    run.log_artifact(artifact)

    if len(failed_ids(rows)) > MAX_FAILED_SHARE * stats["pairs"]:
        print(f"too many failed pairs, max {MAX_FAILED_SHARE:.0%}")
        run.finish(exit_code=1)  # marks the W&B run as failed
        sys.exit(1)
    run.finish()
