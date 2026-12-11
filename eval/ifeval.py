"""Run IFEval on a model with lm-evaluation-harness and log the run to W&B.

The same script and parameters are used for the base model and the DPO models
A-D (via --lora). The main metric is prompt_level_strict_acc: the share of
prompts where the response follows all instructions.

Usage:
    uv run --env-file .env python eval/ifeval.py \
        --model Qwen/Qwen2.5-1.5B-Instruct --out eval/ifeval_base.jsonl

Exits with code 1 if the results do not cover each IFEval prompt exactly once.
The output file is written in either case.
"""

import argparse
import json
import os
from collections import Counter
from importlib.metadata import version
from pathlib import Path
from typing import Any

from generate import hard_exit, sha256

TASK = "ifeval"
N_PROMPTS = 541  # size of google/IFEval
SEED = 42
# Generation parameters are not set here: the lm-eval task defines them (greedy,
# at most 1280 tokens), which keeps the score comparable with published ones.
MODEL_ARGS: dict[str, Any] = {
    "max_model_len": 4096,  # IFEval prompts are short; leaves room for 1280 new tokens
    "seed": SEED,
}
MAX_LORA_RANK = 64  # lm-eval's default is 16; vLLM rejects adapters above the limit
METRICS = (
    "prompt_level_strict_acc",
    "inst_level_strict_acc",
    "prompt_level_loose_acc",
    "inst_level_loose_acc",
)


def build_model_args(model: str, lora: str | None) -> dict[str, Any]:
    """Build the arguments of lm-eval's vLLM backend.

    Args:
        model: Hugging Face model name or local path.
        lora: Path to a LoRA adapter, or None.

    Returns:
        MODEL_ARGS with the model and, if given, the adapter.

    Raises:
        Nothing.
    """
    args = {"pretrained": model, **MODEL_ARGS}
    if lora:
        args |= {"lora_local_path": lora, "max_lora_rank": MAX_LORA_RANK}
    return args


def build_row(sample: dict[str, Any], model: str) -> dict[str, Any]:
    """Build one output line from an lm-eval sample.

    Args:
        sample: Element of results["samples"]["ifeval"].
        model: Model name; "<base>+<adapter path>" for a LoRA model.

    Returns:
        Dict with keys key (IFEval prompt id), model, prompt, response,
        instruction_id_list and the four METRICS. Prompt-level metrics are one
        bool, instruction-level metrics one bool per instruction.

    Raises:
        KeyError: sample lacks a required key.
        IndexError: sample has no response.
    """
    doc = sample["doc"]
    return {
        "key": doc["key"],
        "model": model,
        "prompt": doc["prompt"],
        "response": sample["filtered_resps"][0],
        "instruction_id_list": doc["instruction_id_list"],
        **{m: sample[m] for m in METRICS},
    }


def extract_metrics(results: dict[str, Any]) -> dict[str, float]:
    """Read the IFEval scores from the lm-eval output.

    Args:
        results: Return value of lm_eval.simple_evaluate.

    Returns:
        The four METRICS, and "<metric>_stderr" for those where lm-eval
        computes a standard error (it gives "N/A" for the others).

    Raises:
        KeyError: The output has no ifeval results or lacks one of METRICS.
    """
    scores = results["results"][TASK]
    metrics = {}
    for m in METRICS:
        # lm-eval keys are "<metric>,<filter>"; ifeval has no filter ("none").
        metrics[m] = scores[f"{m},none"]
        stderr = scores.get(f"{m}_stderr,none", "N/A")
        if stderr != "N/A":
            metrics[f"{m}_stderr"] = stderr
    return metrics


def validate(rows: list[dict[str, Any]]) -> list[str]:
    """Check that the rows cover each IFEval prompt exactly once.

    Empty responses are not a problem: IFEval scores them as not following
    the instructions.

    Args:
        rows: Output lines as built by build_row.

    Returns:
        One string per problem; an empty list means the output is usable.

    Raises:
        KeyError: A row has no "key" key.
    """
    problems = []
    if len(rows) != N_PROMPTS:
        problems.append(f"rows: {len(rows)}, expected {N_PROMPTS}")
    for key, c in sorted(Counter(r["key"] for r in rows).items()):
        if c > 1:
            problems.append(f"{key}: repeated {c} times")
    return problems


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    """Parse command-line arguments.

    Args:
        argv: Arguments without the program name; None means sys.argv[1:].

    Returns:
        Namespace with model, out and lora (None if not given).

    Raises:
        SystemExit: Arguments are invalid (e.g. --model or --out missing),
            or --help was given.
    """
    p = argparse.ArgumentParser()
    p.add_argument("--model", required=True)
    p.add_argument("--out", required=True)
    p.add_argument("--lora", help="path to a LoRA adapter")
    return p.parse_args(argv)


if __name__ == "__main__":
    args = parse_args()

    # Imported here, not at the top: lm-eval and langdetect are in the gpu extra,
    # which is not installed in CI, and tests import this module.
    import wandb
    from langdetect import DetectorFactory
    from lm_eval import simple_evaluate

    # Some instructions check the response language. Without a seed langdetect
    # can give different answers for the same text.
    DetectorFactory.seed = 0

    model_name = f"{args.model}+{args.lora}" if args.lora else args.model
    model_args = build_model_args(args.model, args.lora)
    run = wandb.init(
        project=os.environ.get("WANDB_PROJECT", "label-quality-dpo"),
        job_type="ifeval",
        name=f"ifeval:{Path(args.out).stem}",
        config={
            "model": args.model,
            "lora": args.lora,
            "out": args.out,
            "model_args": model_args,
            "apply_chat_template": True,
            "lm_eval_version": version("lm-eval"),
            "vllm_version": version("vllm"),
        },
    )

    results = simple_evaluate(
        model="vllm",
        # A copy: the logged config must not change if lm-eval modifies the dict.
        model_args=dict(model_args),
        tasks=[TASK],
        batch_size="auto",
        apply_chat_template=True,
        log_samples=True,
    )
    run.config.update(
        {
            "task_version": results["versions"][TASK],
            "generation_kwargs": results["configs"][TASK]["generation_kwargs"],
        }
    )

    rows = [build_row(s, model_name) for s in results["samples"][TASK]]
    # Write before validating so bad results can be inspected.
    with open(args.out, "w") as f:
        for r in rows:
            f.write(json.dumps(r, ensure_ascii=False) + "\n")

    metrics = extract_metrics(results)
    for name, value in metrics.items():
        print(f"{name}: {value:.4f}")
    empty = sum(not r["response"].strip() for r in rows)
    print(f"rows: {len(rows)} | empty responses: {empty}")
    problems = validate(rows)

    # Table for reading responses in the W&B UI next to the failed instructions.
    table = wandb.Table(
        columns=["key", "prompt", "response", "follows_all", "failed_instructions"]
    )
    for r in rows:
        failed = [
            i
            for i, ok in zip(
                r["instruction_id_list"], r["inst_level_strict_acc"], strict=True
            )
            if not ok
        ]
        table.add_data(
            r["key"],
            r["prompt"],
            r["response"],
            r["prompt_level_strict_acc"],
            ", ".join(failed),
        )
    run.log({"ifeval": table})
    run.summary.update(
        {
            **metrics,
            "rows": len(rows),
            "empty": empty,
            "problems": len(problems),
            "out_sha256": sha256(args.out),
        }
    )
    artifact = wandb.Artifact(Path(args.out).stem, type="ifeval")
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
