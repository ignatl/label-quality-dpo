"""Compare two generation files pairwise with an LLM judge and log the run to W&B.

Every pair of responses is judged twice, once in each order, so the effect of
the position is measured on the same pairs. The result is the win rate of the
candidate against the baseline.

The judge model, its parameters and system prompt must stay the same for all
compared models; otherwise the win rates are not comparable. There are two judges:
gpt (JUDGE below with the prompt of judge_common.py, parallel requests) and haiku
(judge_haiku.py, Message Batches API). reports/eval_notes.md says which one is used.

Usage:
    uv run --env-file .env python eval/judge.py --judge haiku \
        --candidate eval/base_generations.jsonl \
        --baseline eval/base05_generations.jsonl \
        --out eval/judge_haiku_base_vs_base05.jsonl

Exits with code 1 if more than MAX_FAILED_SHARE of the pairs have no verdict in
at least one order. The output file is written in either case.
"""

import argparse
import json
import os
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any, Literal

from anthropic import Anthropic
from openai import OpenAI, OpenAIError
from pydantic import BaseModel, ValidationError

import judge_haiku
from generate import load_prompts, sha256, validate
from judge_common import (
    MAX_FAILED_SHARE,
    ORDERS,
    SYSTEM_PROMPT,
    build_messages,
    summarize,
    to_winner,
)

# Dated snapshot, not an alias: the judge must not change between comparisons.
JUDGE: dict[str, Any] = {
    "model": "gpt-5.4-mini-2026-03-17",
    "reasoning_effort": "low",
    # Includes reasoning tokens.
    "max_completion_tokens": 4096,
}
WORKERS = 16
MAX_RETRIES = 8  # the client retries 429, 5xx and connection errors with backoff


class Judgment(BaseModel):
    """Judge output. The explanation comes first so the verdict is based on it."""

    explanation: str
    verdict: Literal["1", "2", "tie"]


def load_generations(path: str, prompt_ids: list[str]) -> dict[str, dict[str, Any]]:
    """Read a file written by generate.py and check it against the prompts.

    Args:
        path: Path to the generations jsonl file.
        prompt_ids: ids of all heldout prompts.

    Returns:
        Generation rows by prompt id.

    Raises:
        OSError: The file cannot be opened (e.g. FileNotFoundError).
        json.JSONDecodeError: A line is not valid JSON.
        ValueError: The rows do not pass generate.validate.
    """
    with open(path) as f:
        rows = [json.loads(line) for line in f]
    problems = validate(rows, prompt_ids)
    if problems:
        raise ValueError(f"{path}: " + "; ".join(problems))
    return {r["id"]: r for r in rows}


def empty_row(
    prompt: dict[str, Any],
    candidate: dict[str, Any],
    baseline: dict[str, Any],
    order: str,
    judge: dict[str, Any],
) -> dict[str, Any]:
    """Build the output line of one pair in one order before it is judged.

    Args:
        prompt: Prompt object with id.
        candidate: Candidate's generation row for this prompt.
        baseline: Baseline's generation row for this prompt.
        order: "candidate_first" or "baseline_first".
        judge: Judge model and parameters, stored in the row.

    Returns:
        Output line. Identical responses already have a tie; otherwise winner,
        verdict and explanation are None.

    Raises:
        KeyError: prompt or a generation row lacks a required key.
    """
    identical = candidate["response"] == baseline["response"]
    return {
        "id": prompt["id"],
        "order": order,
        "candidate_model": candidate["model"],
        "baseline_model": baseline["model"],
        "winner": "tie" if identical else None,
        "verdict": "tie" if identical else None,
        "explanation": None,
        "error": None,
        "identical": identical,
        "judge": judge,
        "prompt_tokens": 0,
        "completion_tokens": 0,
    }


def judge_one(
    client: OpenAI,
    prompt: dict[str, Any],
    candidate: dict[str, Any],
    baseline: dict[str, Any],
    order: str,
) -> dict[str, Any]:
    """Judge one pair in one order.

    Identical responses get a tie without an API call. A failed request does
    not raise: the reason is stored in the row.

    Args:
        client: OpenAI client.
        prompt: Prompt object with id and context.
        candidate: Candidate's generation row for this prompt.
        baseline: Baseline's generation row for this prompt.
        order: "candidate_first" or "baseline_first".

    Returns:
        Output line. winner, verdict and explanation are None if the request
        failed, and error is None if it did not.

    Raises:
        KeyError: prompt or a generation row lacks a required key.
    """
    row = empty_row(prompt, candidate, baseline, order, JUDGE)
    if row["identical"]:
        return row

    pair = [candidate["response"], baseline["response"]]
    first, second = pair if order == ORDERS[0] else reversed(pair)
    try:
        completion = client.chat.completions.parse(
            messages=build_messages(prompt["context"], first, second),
            response_format=Judgment,
            **JUDGE,
        )
    # ValidationError: the output does not match the Judgment schema.
    except (OpenAIError, ValidationError) as e:
        return {**row, "error": f"{type(e).__name__}: {e}"}

    if completion.usage:
        row["prompt_tokens"] = completion.usage.prompt_tokens
        row["completion_tokens"] = completion.usage.completion_tokens
    message = completion.choices[0].message
    if message.parsed is None:
        return {**row, "error": f"no verdict, refusal: {message.refusal}"}
    return {
        **row,
        "winner": to_winner(message.parsed.verdict, order),
        "verdict": message.parsed.verdict,
        "explanation": message.parsed.explanation,
    }


def judge_batch(
    client: Anthropic,
    prompts: list[dict[str, Any]],
    candidate: dict[str, dict[str, Any]],
    baseline: dict[str, dict[str, Any]],
    judge: dict[str, Any],
) -> list[dict[str, Any]]:
    """Judge all pairs in both orders with judge_haiku.py and wait for the result.

    Identical responses get a tie without an API call, as in judge_one.

    Args:
        client: Anthropic client.
        prompts: Prompt objects with id and context.
        candidate: Candidate's generation rows by prompt id.
        baseline: Baseline's generation rows by prompt id.
        judge: Judge model and parameters, stored in the rows.

    Returns:
        Output lines as built by judge_one, for every prompt in the order of ORDERS.

    Raises:
        anthropic.APIError: A batch cannot be created or read.
        KeyError: The batch has no result for a request.
    """
    rows = [
        empty_row(p, candidate[p["id"]], baseline[p["id"]], order, judge)
        for p in prompts
        for order in ORDERS
    ]
    identical = {r["id"] for r in rows if r["identical"]}
    pairs = [
        {
            "id": p["id"],
            "prompt": p["context"],
            "chosen": [{"content": candidate[p["id"]]["response"]}],
            "rejected": [{"content": baseline[p["id"]]["response"]}],
        }
        for p in prompts
        if p["id"] not in identical
    ]
    batch_ids = judge_haiku.submit(client, pairs)
    results = {(r["id"], r["order"]): r for r in judge_haiku.collect(client, batch_ids)}
    return [
        r if r["identical"] else {**r, **results[r["id"], r["order"]]} for r in rows
    ]


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    """Parse command-line arguments.

    Args:
        argv: Arguments without the program name; None means sys.argv[1:].

    Returns:
        Namespace with judge, candidate, baseline, prompts and out.

    Raises:
        SystemExit: Arguments are invalid (e.g. --candidate missing), or
            --help was given.
    """
    p = argparse.ArgumentParser()
    # Required, so that a run cannot use the wrong judge by default.
    p.add_argument("--judge", required=True, choices=["gpt", "haiku"])
    p.add_argument("--candidate", required=True, help="generations to get a win rate")
    p.add_argument("--baseline", required=True, help="generations to compare against")
    p.add_argument("--prompts", default="eval/heldout_prompts.jsonl")
    p.add_argument("--out", required=True)
    return p.parse_args(argv)


if __name__ == "__main__":
    args = parse_args()

    import wandb

    # Before wandb.init, so wrong input files do not create a run.
    prompts = load_prompts(args.prompts)
    prompt_ids = [p["id"] for p in prompts]
    candidate = load_generations(args.candidate, prompt_ids)
    baseline = load_generations(args.baseline, prompt_ids)
    judge_config = JUDGE
    system_prompt = SYSTEM_PROMPT
    if args.judge == "haiku":
        judge_config = {
            "model": judge_haiku.MODEL,
            "effort": judge_haiku.EFFORT,
            "max_tokens": judge_haiku.MAX_TOKENS,
        }
        system_prompt = judge_haiku.HAIKU_SYSTEM_PROMPT

    run = wandb.init(
        project=os.environ.get("WANDB_PROJECT", "label-quality-dpo"),
        job_type="judge",
        name=f"judge:{Path(args.out).stem}",
        config={
            "judge": judge_config,
            "system_prompt": system_prompt,
            "candidate": args.candidate,
            "candidate_sha256": sha256(args.candidate),
            "baseline": args.baseline,
            "baseline_sha256": sha256(args.baseline),
            "prompts": args.prompts,
            "prompts_sha256": sha256(args.prompts),
            "out": args.out,
        },
    )

    jobs = [(p, order) for p in prompts for order in ORDERS]
    if args.judge == "haiku":
        rows = judge_batch(Anthropic(), prompts, candidate, baseline, judge_config)
    else:
        client = OpenAI(max_retries=MAX_RETRIES)
        with ThreadPoolExecutor(WORKERS) as pool:
            # map keeps the order of jobs.
            rows = list(
                pool.map(
                    lambda job: judge_one(
                        client,
                        job[0],
                        candidate[job[0]["id"]],
                        baseline[job[0]["id"]],
                        job[1],
                    ),
                    jobs,
                )
            )

    with open(args.out, "w") as f:
        for r in rows:
            f.write(json.dumps(r, ensure_ascii=False) + "\n")

    stats = summarize(rows)
    for name, value in stats.items():
        print(
            f"{name}: {value:.3f}" if isinstance(value, float) else f"{name}: {value}"
        )

    # Table for reading verdicts in the W&B UI next to both responses.
    table = wandb.Table(
        columns=[
            "id",
            "domain",
            "language",
            "last_user_turn",
            "candidate_response",
            "baseline_response",
            "order",
            "winner",
            "explanation",
            "error",
        ]
    )
    for (prompt, order), r in zip(jobs, rows, strict=True):
        table.add_data(
            r["id"],
            prompt["domain"],
            prompt["language"],
            prompt["context"][-1]["content"],
            candidate[r["id"]]["response"],
            baseline[r["id"]]["response"],
            order,
            r["winner"],
            r["explanation"],
            r["error"],
        )
    run.log({"judgments": table})
    run.summary.update(stats)
    artifact = wandb.Artifact(Path(args.out).stem, type="judgments")
    artifact.add_file(args.out)
    run.log_artifact(artifact)

    for r in rows:
        if r["error"] is not None:
            print(f"  {r['id']} {r['order']}: {r['error']}")
    if stats["failed"] > MAX_FAILED_SHARE * stats["pairs"]:
        print(f"too many failed pairs, max {MAX_FAILED_SHARE:.0%}")
        run.finish(exit_code=1)  # marks the W&B run as failed
        sys.exit(1)
    run.finish()
