"""Judge the HelpSteer3 pool with Claude, to select the pairs of sample d.

Every pair is judged twice, once in each order, with the prompt of eval/judge.py
and one more sentence: the answer is plain text and its last line is the verdict.
With JSON output some explanations broke off where a quotation mark should follow.
The response chosen by the annotators is passed as the candidate, so the win rate
is the agreement of the judge with the annotators. When the samples were built, the
trained models were to be compared by another judge, so that sample d does not teach
the preferences of its own examiner. This judge later became the main one, see
reports/eval_notes.md.

Usage (PYTHONPATH is needed to import eval/judge.py):
    PYTHONPATH=eval uv run --env-file .env python data/judge_pairs.py submit
    PYTHONPATH=eval uv run --env-file .env python data/judge_pairs.py collect \
        --batch-ids <ids printed by submit>

collect waits until the batches end. It exits with code 1 if more than
MAX_FAILED_SHARE of the pairs have no verdict in at least one order. The output
file is written in either case.
"""

import argparse
import os
import re
import sys
import time
from collections import defaultdict
from collections.abc import Callable
from pathlib import Path
from typing import Any, Literal

from anthropic import Anthropic
from anthropic.types.message_create_params import MessageCreateParamsNonStreaming
from anthropic.types.messages import MessageBatchIndividualResponse
from anthropic.types.messages.batch_create_params import Request
from datasets import Dataset

from build_samples import VERDICTS, confirmed_ids, load_pool
from judge import (
    MAX_FAILED_SHARE,
    ORDERS,
    SYSTEM_PROMPT,
    build_messages,
    failed_ids,
    summarize,
    to_winner,
)

MODEL = "claude-haiku-5-5"
EFFORT: Literal["low"] = "low"
MAX_TOKENS = 4096  # includes thinking tokens
# SYSTEM_PROMPT itself stays as it is: the gpt judge uses it with a JSON schema.
# The annotation is for mypy: it cannot infer the type because of the circular import.
HAIKU_SYSTEM_PROMPT: str = (
    SYSTEM_PROMPT
    + "\n\nWrite plain text and make the last line exactly Verdict: 1, Verdict: 2 or "
    "Verdict: tie, with nothing else on that line."
)
VERDICT_LINE = re.compile(r"(?:\*\*)?Verdict: (1|2|tie)(?:\*\*)?")
# Batch prices in USD per 1M tokens, half of the standard ones (2026-12-10).
INPUT_PRICE = 0.05
OUTPUT_PRICE = 0.25
# A batch is limited to 256 MB. A pair has at most about 4000 tokens, so this is far below.
BATCH_SIZE = 8000
POLL_SECONDS = 60


def build_request(pair: dict[str, Any], order: str) -> Request:
    """Build the judge request for one pair in one order.

    Args:
        pair: Pair as built by build_samples.to_pair.
        order: "candidate_first" (chosen is shown first) or "baseline_first".

    Returns:
        Batch request with custom_id "<pair id>-<order>".

    Raises:
        ValueError: order has another value.
    """
    if order not in ORDERS:
        raise ValueError(f"order={order!r}")
    responses = [pair["chosen"][0]["content"], pair["rejected"][0]["content"]]
    if order != ORDERS[0]:
        responses.reverse()
    _, user = build_messages(pair["prompt"], *responses)
    return Request(
        custom_id=f"{pair['id']}-{order}",
        params=MessageCreateParamsNonStreaming(
            model=MODEL,
            max_tokens=MAX_TOKENS,
            system=HAIKU_SYSTEM_PROMPT,
            messages=[{"role": "user", "content": str(user["content"])}],
            output_config={"effort": EFFORT},
        ),
    )


def parse_result(response: MessageBatchIndividualResponse) -> dict[str, Any]:
    """Convert one batch result to an output row.

    The verdict is read from the last non-empty line, the explanation is everything
    before it. A response without one of them does not raise: the row gets an error.

    Args:
        response: Result of a request built by build_request.

    Returns:
        Row with the fields that judge.summarize needs. winner is "candidate" if
        the judge picked the response chosen by the annotators. winner, verdict and
        explanation are None if there is no verdict, and error is None if there is.

    Raises:
        ValueError: custom_id does not have the format of build_request.
    """
    pair_id, order = response.custom_id.rsplit("-", 1)
    row: dict[str, Any] = {
        "id": pair_id,
        "order": order,
        "winner": None,
        "verdict": None,
        "explanation": None,
        "error": None,
        "identical": False,  # such pairs are not in the pool
        "prompt_tokens": 0,
        "completion_tokens": 0,
    }
    result = response.result
    if result.type == "errored":
        error = result.error.error
        return {**row, "error": f"{error.type}: {error.message}"}
    if result.type != "succeeded":
        return {**row, "error": result.type}

    message = result.message
    row["prompt_tokens"] = message.usage.input_tokens
    row["completion_tokens"] = message.usage.output_tokens
    # A refusal or a cut-off response has no verdict to rely on.
    if message.stop_reason != "end_turn":
        return {**row, "error": f"stop_reason: {message.stop_reason}"}
    # Thinking blocks can come before the text.
    text = "".join(b.text for b in message.content if b.type == "text")
    explanation, _, last_line = text.strip().rpartition("\n")
    match = VERDICT_LINE.fullmatch(last_line.strip())
    if match is None:
        return {**row, "error": f"no verdict, last line: {last_line!r}"}
    explanation = explanation.strip()
    if not explanation:
        return {**row, "error": "no explanation"}
    return {
        **row,
        "winner": to_winner(match[1], order),
        "verdict": match[1],
        "explanation": explanation,
    }


def cost(rows: list[dict[str, Any]]) -> float:
    """Compute the price of the judged requests.

    Args:
        rows: Output rows as built by parse_result.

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
        rows: Output rows as built by parse_result, both orders for every pair.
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


def submit(client: Anthropic, pool: list[dict[str, Any]]) -> list[str]:
    """Send the pairs to the Message Batches API.

    Args:
        client: Anthropic client.
        pool: Pairs to judge.

    Returns:
        ids of the created batches. Each is also printed as soon as it exists, so
        it is not lost if a later batch fails.

    Raises:
        anthropic.APIError: A batch cannot be created.
    """
    requests = [build_request(p, order) for p in pool for order in ORDERS]
    batch_ids = []
    for i in range(0, len(requests), BATCH_SIZE):
        chunk = requests[i : i + BATCH_SIZE]
        batch = client.messages.batches.create(requests=chunk)
        print(f"{batch.id}: {len(chunk)} requests", flush=True)
        batch_ids.append(batch.id)
    return batch_ids


def collect(client: Anthropic, batch_ids: list[str]) -> list[dict[str, Any]]:
    """Wait for the batches and read their results.

    Args:
        client: Anthropic client.
        batch_ids: ids printed by submit.

    Returns:
        Output rows sorted by pair id and order: the API returns results in any order.

    Raises:
        anthropic.APIError: A batch cannot be read.
    """
    rows = []
    for batch_id in batch_ids:
        while True:
            batch = client.messages.batches.retrieve(batch_id)
            if batch.processing_status == "ended":
                break
            print(f"{batch_id}: {batch.request_counts.processing} left", flush=True)
            time.sleep(POLL_SECONDS)
        rows += [parse_result(r) for r in client.messages.batches.results(batch_id)]
    return sorted(rows, key=lambda r: (r["id"], r["order"]))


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
