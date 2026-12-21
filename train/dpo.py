"""Train a LoRA DPO adapter on one of the samples A-E and log the run to W&B.

Models that are compared with each other must differ only in --sample.
--learning-rate and --seed are for the learning rate control and for repeated runs.
--limit takes the first N pairs of the sample, for a short check of the pipeline.

Usage:
    uv run --env-file .env python train/dpo.py --sample a --limit 512

The adapter is saved to checkpoints/dpo-<tag> and logged as the W&B artifact
adapter-<tag>. The tag holds the sample, the learning rate and the seed, e.g.
a-lr2e-05-seed42, or a-smoke-lr2e-05-seed42 if --limit is given. The first runs
(learning rate 5e-6, seed 42) used only the sample name: adapter-a to adapter-d.
"""

import argparse
import hashlib
import os
from collections.abc import Iterable
from pathlib import Path
from typing import Any

MODEL = "Qwen/Qwen2.5-1.5B-Instruct"
SEED = 42
LEARNING_RATE = 5e-6
COLUMNS = ("prompt", "chosen", "rejected")
# r stays at or below MAX_LORA_RANK in eval/ifeval.py, otherwise vLLM rejects it.
LORA: dict[str, Any] = {
    "r": 16,
    "lora_alpha": 32,
    "lora_dropout": 0.0,
    "target_modules": "all-linear",
    "task_type": "CAUSAL_LM",
}
# Passed to DPOConfig together with --learning-rate. No ref_model is given to the
# trainer: with LoRA it uses the base model with the adapter disabled as the reference.
DPO: dict[str, Any] = {
    # The samples keep only pairs where prompt + response is at most 2048 tokens
    # (MAX_TOKENS in data/build_samples.py). The default 1024 would cut pairs.
    "max_length": 2048,
    "beta": 0.1,
    "lr_scheduler_type": "cosine",
    "warmup_steps": 0.1,  # a float below 1 is a share of all steps
    "num_train_epochs": 1,
    "per_device_train_batch_size": 2,
    "gradient_accumulation_steps": 8,  # 16 pairs per optimizer step
    "gradient_checkpointing": True,
    "bf16": True,
    "logging_steps": 1,
    # Only the final adapter is saved, by save_model after training.
    "save_strategy": "no",
}


def run_tag(sample: str, limit: int | None, learning_rate: float, seed: int) -> str:
    """Build the tag used in the run name, output dir and artifact name.

    The learning rate and the seed are part of the tag, so a run with other
    values does not overwrite an existing adapter.

    Args:
        sample: Sample name, a-e.
        limit: Number of pairs taken, or None for the whole sample.
        learning_rate: Learning rate of the run.
        seed: Seed of the run.

    Returns:
        "<sample>-lr<learning rate>-seed<seed>", with "-smoke" after the sample
        name if limit is given.

    Raises:
        Nothing.
    """
    name = f"{sample}-smoke" if limit is not None else sample
    return f"{name}-lr{learning_rate}-seed{seed}"


def select_columns(
    rows: Iterable[dict[str, Any]], limit: int | None
) -> list[dict[str, Any]]:
    """Keep the DPO columns of the first rows.

    Args:
        rows: Pairs as written by data/build_samples.py.
        limit: Number of rows to keep, or None for all.

    Returns:
        Dicts with only prompt, chosen and rejected, in input order.

    Raises:
        KeyError: A row lacks one of the DPO columns.
        ValueError: limit is not positive.
    """
    if limit is not None and limit <= 0:
        raise ValueError(f"limit={limit}")
    out: list[dict[str, Any]] = []
    for r in rows:
        if limit is not None and len(out) == limit:
            break
        out.append({c: r[c] for c in COLUMNS})
    return out


def count_too_long(rows: Iterable[dict[str, Any]], max_length: int) -> int:
    """Count tokenized pairs that DPOTrainer will cut.

    Args:
        rows: Rows of the trainer's tokenized dataset, with prompt_ids,
            chosen_ids and rejected_ids.
        max_length: max_length of the DPO config.

    Returns:
        Number of rows where prompt plus the longer response exceeds max_length.

    Raises:
        KeyError: A row lacks one of the id columns.
    """
    return sum(
        len(r["prompt_ids"]) + max(len(r["chosen_ids"]), len(r["rejected_ids"]))
        > max_length
        for r in rows
    )


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    """Parse command-line arguments.

    Args:
        argv: Arguments without the program name; None means sys.argv[1:].

    Returns:
        Namespace with sample, data_dir, limit (None if not given),
        learning_rate and seed.

    Raises:
        SystemExit: Arguments are invalid (e.g. --sample missing or not a-e),
            or --help was given.
    """
    p = argparse.ArgumentParser()
    p.add_argument("--sample", required=True, choices=["a", "b", "c", "d", "e"])
    p.add_argument("--data-dir", default="data/samples")
    p.add_argument("--limit", type=int, help="take only the first N pairs")
    p.add_argument("--learning-rate", type=float, default=LEARNING_RATE)
    p.add_argument("--seed", type=int, default=SEED)
    return p.parse_args(argv)


if __name__ == "__main__":
    args = parse_args()

    # Imported here, not at the top: torch is slow to import and tests import this module.
    import torch
    import wandb
    from datasets import Dataset
    from peft import LoraConfig
    from trl import DPOConfig, DPOTrainer

    tag = run_tag(args.sample, args.limit, args.learning_rate, args.seed)
    dpo = {**DPO, "learning_rate": args.learning_rate}
    data_path = Path(args.data_dir) / f"{args.sample}.parquet"
    out_dir = Path("checkpoints") / f"dpo-{tag}"

    # Started before the trainer so the run has these fields; the trainer's
    # W&B callback logs into this run instead of creating a new one.
    run = wandb.init(
        project=os.environ.get("WANDB_PROJECT", "label-quality-dpo"),
        job_type="train",
        name=f"dpo:{tag}",
        config={
            "model": MODEL,
            "sample": args.sample,
            "data": str(data_path),
            "data_sha256": hashlib.sha256(data_path.read_bytes()).hexdigest(),
            "limit": args.limit,
            "seed": args.seed,
            "lora": LORA,
            "dpo": dpo,
        },
    )

    rows = select_columns(Dataset.from_parquet(str(data_path)), args.limit)
    print(f"{data_path}: {len(rows)} pairs")
    trainer = DPOTrainer(
        model=MODEL,
        args=DPOConfig(
            output_dir=str(out_dir),
            run_name=f"dpo:{tag}",
            report_to="wandb",
            seed=args.seed,
            **dpo,
        ),
        train_dataset=Dataset.from_list(rows),
        peft_config=LoraConfig(**LORA),
    )
    # Tokenized by the trainer: prompt_ids, chosen_ids, rejected_ids.
    assert isinstance(trainer.train_dataset, Dataset)
    too_long = count_too_long(trainer.train_dataset, DPO["max_length"])
    print(f"pairs over max_length {DPO['max_length']}: {too_long}")

    result = trainer.train()
    trainer.save_model(str(out_dir))

    peak_gb = torch.cuda.max_memory_allocated() / 2**30
    sec_per_step = result.metrics["train_runtime"] / result.global_step
    print(
        f"steps: {result.global_step} | sec/step: {sec_per_step:.1f} | "
        f"peak memory: {peak_gb:.1f} GB | adapter: {out_dir}"
    )
    run.summary.update(
        {
            "pairs": len(rows),
            "too_long": too_long,
            "sec_per_step": sec_per_step,
            "peak_memory_gb": peak_gb,
            "gpu": torch.cuda.get_device_name(),
        }
    )
    artifact = wandb.Artifact(f"adapter-{tag}", type="model")
    artifact.add_dir(str(out_dir))
    run.log_artifact(artifact)
    run.finish()
