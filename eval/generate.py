"""Generate one response per heldout prompt with vLLM and log the run to W&B.

The same script and sampling parameters are used for every model that is
compared by the judge: the base model, Qwen2.5-0.5B-Instruct (judge sanity
check) and the DPO models A-D (via --lora).

Usage:
    uv run --env-file .env python eval/generate.py \
        --model Qwen/Qwen2.5-1.5B-Instruct --out eval/generations/base_generations.jsonl

Exits with code 1 if any response is empty, the ids do not match the prompts
one-to-one, or more than MAX_TRUNCATED_SHARE of the responses are truncated.
The output file is written in either case.
"""

import argparse
import hashlib
import json
import multiprocessing
import os
import sys
from collections import Counter
from collections.abc import Iterable
from pathlib import Path
from typing import Any

SEED = 42
# Passed to SamplingParams explicitly: without them vLLM uses each model's own
# generation_config.json, and the compared models could get different settings.
SAMPLING: dict[str, Any] = {
    # temperature/top_p/top_k/repetition_penalty: values from
    # Qwen2.5-1.5B-Instruct generation_config.json.
    # Sampling instead of greedy: small models loop more often under greedy decoding.
    "temperature": 0.7,
    "top_p": 0.8,
    "top_k": 20,
    # Penalizes tokens that were already generated, against loops.
    "repetition_penalty": 1.1,
    # Room for long answers (e.g. code) so they are not cut off.
    "max_tokens": 8192,
    # Does not make reruns identical: vLLM results also depend on how requests
    # are batched. The saved output file is the reference, not the seed.
    "seed": SEED,
}
MAX_MODEL_LEN = 12288  # prompt <= 3000 tokens + response <= 8192
# Small models sometimes loop until max_tokens. That is model behavior, so a few
# truncated responses are kept and counted instead of being regenerated.
MAX_TRUNCATED_SHARE = 0.02


def load_prompts(path: str) -> list[dict[str, Any]]:
    """Read the prompts jsonl file.

    Args:
        path: Path to a jsonl file with one {id, domain, language, context}
            object per line; context is a list of {role, content} messages.

    Returns:
        The prompt objects in file order.

    Raises:
        OSError: The file cannot be opened (e.g. FileNotFoundError).
        json.JSONDecodeError: A line is not valid JSON.
    """
    with open(path) as f:
        return [json.loads(line) for line in f]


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


def build_row(
    prompt_id: str, model: str, text: str, finish_reason: str | None, n_tokens: int
) -> dict[str, Any]:
    """Build one output line.

    Sampling parameters are stored in every line so the file alone shows
    how the responses were generated.

    Args:
        prompt_id: id of the prompt from the prompts file.
        model: Model name; "<base>+<adapter path>" for a LoRA model.
        text: Generated response.
        finish_reason: vLLM finish reason: "stop" if the model ended the
            response itself, "length" if it hit max_tokens.
        n_tokens: Number of tokens in the response.

    Returns:
        Dict with keys id, model, response, finish_reason, n_tokens, sampling.

    Raises:
        Nothing.
    """
    return {
        "id": prompt_id,
        "model": model,
        "response": text,
        "finish_reason": finish_reason,
        "n_tokens": n_tokens,
        "sampling": SAMPLING,
    }


def truncated_ids(rows: list[dict[str, Any]]) -> list[str]:
    """Find responses that were cut off at max_tokens.

    Args:
        rows: Output lines as built by build_row.

    Returns:
        ids of rows with finish_reason "length", in row order.

    Raises:
        KeyError: A row has no "id" or "finish_reason" key.
    """
    return [r["id"] for r in rows if r["finish_reason"] == "length"]


def validate(rows: list[dict[str, Any]], prompt_ids: list[str]) -> list[str]:
    """Check generated rows against the prompts.

    Checks that every prompt has exactly one response (no missing, extra or
    repeated ids), that no response is empty or whitespace-only, that every
    finish_reason is "stop" or "length", and that at most MAX_TRUNCATED_SHARE
    of the responses are truncated ("length").

    Args:
        rows: Output lines as built by build_row.
        prompt_ids: ids of all prompts that were sent to the model.

    Returns:
        One "<id>: <problem>" string per bad row, plus one "truncated: ..."
        string if too many responses are truncated; an empty list means the
        output is usable.

    Raises:
        KeyError: A row has no "id", "response" or "finish_reason" key.
    """
    problems = []
    ids = [r["id"] for r in rows]
    counts = Counter(ids)
    expected = set(prompt_ids)
    for i in sorted(expected - counts.keys()):
        problems.append(f"{i}: missing")
    for i in sorted(counts.keys() - expected):
        problems.append(f"{i}: not in prompts")
    for i, c in sorted(counts.items()):
        if c > 1:
            problems.append(f"{i}: repeated {c} times")
    for r in rows:
        if not r["response"].strip():
            problems.append(f"{r['id']}: empty response")
        if r["finish_reason"] not in ("stop", "length"):
            problems.append(f"{r['id']}: finish_reason={r['finish_reason']}")
    n_truncated = len(truncated_ids(rows))
    if n_truncated > MAX_TRUNCATED_SHARE * len(rows):
        problems.append(
            f"truncated: {n_truncated} of {len(rows)}, max {MAX_TRUNCATED_SHARE:.0%}"
        )
    return problems


def summarize(rows: list[dict[str, Any]]) -> dict[str, Any]:
    """Compute summary statistics of generated rows.

    Args:
        rows: Output lines as built by build_row.

    Returns:
        Dict with keys rows (row count), n_tokens_mean and n_tokens_max
        (response length in tokens), finish_reason (count per value).

    Raises:
        ZeroDivisionError: rows is empty.
        KeyError: A row has no "n_tokens" or "finish_reason" key.
    """
    n_tokens = [r["n_tokens"] for r in rows]
    return {
        "rows": len(rows),
        "n_tokens_mean": sum(n_tokens) / len(n_tokens),
        "n_tokens_max": max(n_tokens),
        "finish_reason": dict(Counter(r["finish_reason"] for r in rows)),
    }


def sha256(path: str) -> str:
    """Hash a file's bytes.

    Logged to W&B so runs can be checked to use the same prompts file.

    Args:
        path: Path to the file.

    Returns:
        Hex digest of the sha256 of the file's bytes.

    Raises:
        OSError: The file cannot be read (e.g. FileNotFoundError).
    """
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def hard_exit(code: int) -> None:
    """Kill child processes, flush output and end the process at once.

    After vLLM has run, a normal exit can hang while waiting for vLLM's
    background processes. os._exit alone leaves them running, and the engine
    process keeps its GPU memory, so the next script on the same GPU runs out
    of memory. Call this after run.finish(): the output file and the W&B run
    are complete by then, so skipping cleanup loses nothing.

    Args:
        code: Process exit code.

    Returns:
        Nothing; the process ends.

    Raises:
        Nothing.
    """
    children = multiprocessing.active_children()
    for child in children:
        child.kill()
    for child in children:
        child.join(timeout=10)
    sys.stdout.flush()
    sys.stderr.flush()
    os._exit(code)


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    """Parse command-line arguments.

    Args:
        argv: Arguments without the program name; None means sys.argv[1:].

    Returns:
        Namespace with model, prompts, out and lora (None if not given).

    Raises:
        SystemExit: Arguments are invalid (e.g. --model or --out missing),
            or --help was given.
    """
    p = argparse.ArgumentParser()
    p.add_argument("--model", required=True)
    p.add_argument("--prompts", default="eval/prompts/heldout_prompts.jsonl")
    p.add_argument("--out", required=True)
    p.add_argument("--lora", help="path to a LoRA adapter")
    return p.parse_args(argv)


if __name__ == "__main__":
    args = parse_args()

    # Imported here, not at the top: vllm does not install on macOS and is not
    # in the CI dependencies, and tests import this module.
    import wandb
    from vllm import LLM, SamplingParams
    from vllm.lora.request import LoRARequest

    # Written into every output line; base model and adapter for A-D.
    model_name = f"{args.model}+{args.lora}" if args.lora else args.model
    run = wandb.init(
        project=os.environ.get("WANDB_PROJECT", "label-quality-dpo"),
        job_type="generate",
        name=f"generate:{Path(args.out).stem}",
        config={
            "model": args.model,
            "lora": args.lora,
            "prompts": args.prompts,
            "prompts_sha256": sha256(args.prompts),
            "out": args.out,
            "sampling": SAMPLING,
            "max_model_len": MAX_MODEL_LEN,
        },
    )

    prompts = load_prompts(args.prompts)
    llm = LLM(
        model=args.model,
        seed=SEED,
        max_model_len=MAX_MODEL_LEN,
        enable_lora=bool(args.lora),
    )
    # Name and integer id are required by vLLM; one adapter per run, so fixed values.
    lora = LoRARequest("adapter", 1, args.lora) if args.lora else None
    # llm.chat applies the model's chat template to each messages list
    # (multi-turn contexts are passed as is) and returns outputs in input order.
    outs = llm.chat(
        [r["context"] for r in prompts],
        SamplingParams(**SAMPLING),
        lora_request=lora,
    )

    rows = []
    for prompt, o in zip(prompts, outs, strict=True):
        c = o.outputs[0]  # one completion per prompt (n=1)
        rows.append(
            build_row(
                prompt["id"], model_name, c.text, c.finish_reason, len(c.token_ids)
            )
        )

    # Write before validating so bad responses can be inspected.
    write_jsonl(args.out, rows)

    stats = summarize(rows)
    print(
        f"rows: {stats['rows']} | n_tokens mean: {stats['n_tokens_mean']:.0f}, "
        f"max: {stats['n_tokens_max']} | finish_reason: {stats['finish_reason']}"
    )
    truncated = truncated_ids(rows)
    if truncated:
        print(f"truncated: {len(truncated)} ({', '.join(truncated)})")
    problems = validate(rows, [r["id"] for r in prompts])

    # Table for reading responses in the W&B UI next to the prompt's last user turn.
    table = wandb.Table(
        columns=[
            "id",
            "domain",
            "language",
            "last_user_turn",
            "response",
            "finish_reason",
            "n_tokens",
        ]
    )
    for prompt, r in zip(prompts, rows, strict=True):
        table.add_data(
            r["id"],
            prompt["domain"],
            prompt["language"],
            prompt["context"][-1]["content"],
            r["response"],
            r["finish_reason"],
            r["n_tokens"],
        )
    run.log({"generations": table})
    run.summary.update(
        {**stats, "truncated": len(truncated), "problems": len(problems)}
    )
    # The output file as a versioned artifact, named after the file (e.g. base_generations).
    artifact = wandb.Artifact(Path(args.out).stem, type="generations")
    artifact.add_file(args.out)
    run.log_artifact(artifact)

    if problems:
        print(f"{len(problems)} problems:")
        for line in problems:
            print(f"  {line}")
        run.finish(exit_code=1)  # marks the W&B run as failed
        hard_exit(1)
    run.finish()
    hard_exit(0)
