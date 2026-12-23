"""Publish the LoRA adapters and the samples A-E on the Hugging Face Hub.

The adapters are downloaded from their W&B artifacts (train/dpo.py), the samples are
read from data/samples/<x>.parquet (data/build_samples.py, W&B artifact dpo-samples).
Repos are created private; --public makes new and existing repos public. Without
--public, existing repos keep their visibility.

Usage:
    uv run --env-file .env python train/publish_hf.py models --only a-seed42
    uv run --env-file .env python train/publish_hf.py models
    uv run --env-file .env python train/publish_hf.py dataset
    uv run --env-file .env python train/publish_hf.py models dataset --public

The metrics in the model cards are copied from README.md and reports/eval_notes.md.
"""

import argparse
import os
from dataclasses import dataclass
from pathlib import Path

GITHUB = "https://github.com/ignatl/label-quality-dpo"
BASE_MODEL = "Qwen/Qwen2.5-1.5B-Instruct"
MODEL_PREFIX = "label-quality-dpo-qwen2.5-1.5b"
DATASET_NAME = "label-quality-dpo-samples"
# The same as HS3_REVISION in data/config.py (checked by a test).
HS3_REVISION = "f6d145777bcbde96137596340fab89793acd1031"
SAMPLES = ("a", "b", "c", "d", "e")
# Files of the adapter artifact that are not uploaded: the pickled trainer
# arguments, and the card written by the trainer, which is replaced.
SKIP_FILES = ["training_args.bin", "README.md"]
IFEVAL_BASE = "0.407"

SAMPLE_TEXT = {
    "a": "any pairs",
    "b": "only pairs where all annotators gave the same score",
    "c": "the pairs of A, with chosen and rejected swapped in 2400 random ones (30%)",
    "d": (
        "only pairs where the LLM judge claude-haiku-5-5 picks the annotators' "
        "response in both orders"
    ),
    "e": (
        "only pairs that at most one of three reward models (GRM-Llama3.2-3B, "
        "Tulu 3 8B RM, Skywork-Reward-Llama-3.1-8B-v0.2) votes against"
    ),
}
SAMPLE_NOTE = {
    "c": (
        "30% of the labels in this sample were flipped on purpose. The adapter is a "
        "control for the experiment and is not meant for use."
    ),
    "d": (
        "The pairs of this sample were selected by claude-haiku-5-5, which is also the "
        "main judge, so its win rate may be too high."
    ),
}


@dataclass(frozen=True)
class Adapter:
    """One published adapter and its results.

    The metric fields hold the value with its 95% interval, as in README.md.
    gpt and ifeval are None where that evaluation was not run.
    """

    sample: str
    seed: int
    artifact: str
    haiku: str
    gpt: str | None
    ifeval: str | None


ADAPTERS = [
    Adapter(
        "a",
        42,
        "adapter-a",
        "0.599 (0.540–0.657)",
        "0.506 (0.449–0.564)",
        "0.421, difference 0.015 (−0.017 to 0.044)",
    ),
    Adapter("a", 43, "adapter-a-lr5e-06-seed43", "0.589 (0.531–0.647)", None, None),
    Adapter(
        "b",
        42,
        "adapter-b",
        "0.540 (0.481–0.599)",
        "0.515 (0.459–0.573)",
        "0.414, difference 0.007 (−0.022 to 0.037)",
    ),
    Adapter(
        "c",
        42,
        "adapter-c",
        "0.530 (0.475–0.584)",
        "0.468 (0.412–0.521)",
        "0.409, difference 0.002 (−0.024 to 0.026)",
    ),
    Adapter("c", 43, "adapter-c-lr5e-06-seed43", "0.496 (0.441–0.552)", None, None),
    Adapter(
        "d",
        42,
        "adapter-d",
        "0.579 (0.520–0.637)",
        "0.443 (0.385–0.502)",
        "0.431, difference 0.024 (−0.009 to 0.057)",
    ),
    Adapter(
        "d",
        43,
        "adapter-d-lr5e-06-seed43",
        "0.571 (0.511–0.630)",
        "0.495 (0.435–0.554)",
        None,
    ),
    Adapter(
        "e",
        42,
        "adapter-e-lr5e-06-seed42",
        "0.582 (0.520–0.642)",
        "0.497 (0.440–0.555)",
        "0.425, difference 0.018 (−0.017 to 0.054)",
    ),
    Adapter(
        "e",
        43,
        "adapter-e-lr5e-06-seed43",
        "0.603 (0.545–0.662)",
        "0.521 (0.460–0.583)",
        None,
    ),
]


def adapter_key(adapter: Adapter) -> str:
    """Build the key used by --only.

    Args:
        adapter: Published adapter.

    Returns:
        "<sample>-seed<seed>", e.g. "a-seed42".

    Raises:
        Nothing.
    """
    return f"{adapter.sample}-seed{adapter.seed}"


def model_repo_name(adapter: Adapter) -> str:
    """Build the Hub repo name of an adapter, without the namespace.

    Args:
        adapter: Published adapter.

    Returns:
        "<MODEL_PREFIX>-<sample>-seed<seed>".

    Raises:
        Nothing.
    """
    return f"{MODEL_PREFIX}-{adapter_key(adapter)}"


def select_adapters(only: list[str] | None) -> list[Adapter]:
    """Pick the adapters to publish.

    Args:
        only: Keys as built by adapter_key, or None for all adapters.

    Returns:
        The selected adapters in the order of ADAPTERS.

    Raises:
        ValueError: A key matches no adapter.
    """
    if only is None:
        return list(ADAPTERS)
    known = {adapter_key(a) for a in ADAPTERS}
    unknown = sorted(set(only) - known)
    if unknown:
        raise ValueError(f"unknown adapters: {unknown}, known: {sorted(known)}")
    return [a for a in ADAPTERS if adapter_key(a) in only]


def model_card(adapter: Adapter, namespace: str) -> str:
    """Write the README.md of an adapter repo.

    Args:
        adapter: Published adapter.
        namespace: Hub user or organization that owns the repos.

    Returns:
        Card text with YAML metadata.

    Raises:
        KeyError: adapter.sample is not one of SAMPLES.
    """
    repo_id = f"{namespace}/{model_repo_name(adapter)}"
    dataset_id = f"{namespace}/{DATASET_NAME}"
    sample = adapter.sample.upper()
    gpt = adapter.gpt or "not run for this seed"
    ifeval = (
        f"{adapter.ifeval}, base model {IFEVAL_BASE}"
        if adapter.ifeval
        else "not run for this seed"
    )
    note = f"\n{SAMPLE_NOTE[adapter.sample]}\n" if adapter.sample in SAMPLE_NOTE else ""
    return f"""---
base_model: {BASE_MODEL}
library_name: peft
license: apache-2.0
datasets:
- nvidia/HelpSteer3
- {dataset_id}
pipeline_tag: text-generation
tags:
- dpo
- lora
- trl
---

# {model_repo_name(adapter)}

LoRA adapter for [{BASE_MODEL}](https://huggingface.co/{BASE_MODEL}), trained with DPO on
sample {sample} of the [label-quality-dpo]({GITHUB}) project: {SAMPLE_TEXT[adapter.sample]}.
The project compares DPO on five samples of HelpSteer3 that differ only in how the pairs were
selected. Code, rules and full results: {GITHUB}.
{note}
## Training
- Data: config `{sample}` of [{dataset_id}](https://huggingface.co/datasets/{dataset_id}),
  8000 pairs from the train split of [nvidia/HelpSteer3](https://huggingface.co/datasets/nvidia/HelpSteer3).
- DPO with LoRA (r 16, alpha 32, dropout 0, all linear layers), beta 0.1, learning rate 5e-6
  (cosine, 10% warmup), 1 epoch, 500 steps of 16 pairs, max_length 2048, bf16, seed {adapter.seed}.
  The reference model is the base model with the adapter disabled.
- Trained with TRL `DPOTrainer`. W&B artifact `{adapter.artifact}:v0`.

## Evaluation
Win rate against the base model on 200 heldout HelpSteer3 validation prompts that do not occur in
train. Each pair is judged in both orders, a tie counts as 0.5. Intervals are 95% bootstrap
intervals over prompts.

- claude-haiku-5-5, the main judge: {adapter.haiku}
- gpt-5.4-mini, which failed the check against human labels and is reported only: {gpt}
- IFEval `prompt_level_strict_acc`, 541 prompts: {ifeval}

Results of all models: {GITHUB}#results.

Safety was not evaluated: it is not known how DPO changed refusals or harmful responses
compared with the base model.

## Usage
```python
from peft import PeftModel
from transformers import AutoModelForCausalLM, AutoTokenizer

base = AutoModelForCausalLM.from_pretrained("{BASE_MODEL}", dtype="auto")
model = PeftModel.from_pretrained(base, "{repo_id}")
tokenizer = AutoTokenizer.from_pretrained("{BASE_MODEL}")
```
"""


def dataset_card_text(namespace: str) -> str:
    """Write the text of the dataset card, without the YAML metadata.

    The metadata (configs, dataset_info) is written by push_to_hub and kept.

    Args:
        namespace: Hub user or organization that owns the repos.

    Returns:
        Markdown text of the card.

    Raises:
        Nothing.
    """
    rows = "\n".join(f"| {s.upper()} | {SAMPLE_TEXT[s]} |" for s in SAMPLES)
    adapters = "\n".join(
        f"- [{namespace}/{model_repo_name(a)}](https://huggingface.co/{namespace}/{model_repo_name(a)})"
        for a in ADAPTERS
    )
    return f"""
# {DATASET_NAME}

Five DPO training samples of [nvidia/HelpSteer3](https://huggingface.co/datasets/nvidia/HelpSteer3)
(preference config, revision `{HS3_REVISION}`) from the [label-quality-dpo]({GITHUB}) project.
They differ only in how the pairs were selected. Each config is one sample with 8000 pairs and the
same number of pairs per domain: general 4022, code 1646, multilingual 1261, stem 1071.

| config | pairs |
|---|---|
{rows}

All samples are taken from one pool of 18631 pairs of the HelpSteer3 train split, one pair per
prompt, after removing duplicates, ties, pairs with one annotator score and pairs longer than 2048
tokens with the Qwen2.5-1.5B-Instruct chat template. Details and checks:
[reports/data_notes.md]({GITHUB}/blob/main/reports/data_notes.md).

## Columns
- `id`: first 16 hex characters of the sha256 of the prompt and both responses of the HelpSteer3 row.
- `prompt`, `chosen`, `rejected`: message lists in the conversational format of TRL `DPOTrainer`.
- `domain`, `language`: from HelpSteer3.
- `overall_preference`: from HelpSteer3. Negative means response1 is better, positive means
  response2 is better. It is not changed in the swapped pairs of C.
- `spread`: highest minus lowest annotator score of the row.
- `flipped`: true where chosen and rejected were swapped (only in C, 2400 pairs).

## Usage
```python
from datasets import load_dataset

a = load_dataset("{namespace}/{DATASET_NAME}", "A", split="train")
```

## Models
LoRA adapters for Qwen/Qwen2.5-1.5B-Instruct trained on these samples:

{adapters}

## License
CC-BY-4.0, the license of HelpSteer3. The samples are derived from
[nvidia/HelpSteer3](https://huggingface.co/datasets/nvidia/HelpSteer3) by NVIDIA
([paper](https://arxiv.org/abs/2505.11475)). Changes: rows were filtered and selected as described
above, response1 and response2 were turned into chosen and rejected by `overall_preference`, and in C
the order was swapped in 30% of the pairs.
"""


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    """Parse command-line arguments.

    Args:
        argv: Arguments without the program name; None means sys.argv[1:].

    Returns:
        Namespace with what (list of "models" and/or "dataset"), only (list of
        adapter keys or None), public (bool) and data_dir.

    Raises:
        SystemExit: Arguments are invalid, or --help was given.
    """
    p = argparse.ArgumentParser()
    p.add_argument("what", nargs="+", choices=["models", "dataset"])
    p.add_argument("--only", nargs="+", help="adapter keys, e.g. a-seed42")
    p.add_argument("--public", action="store_true", help="make the repos public")
    p.add_argument("--data-dir", default="data/samples")
    return p.parse_args(argv)


if __name__ == "__main__":
    args = parse_args()
    adapters = select_adapters(args.only)

    # Imported here, not at the top: tests import this module.
    import wandb
    from datasets import Dataset
    from huggingface_hub import DatasetCard, HfApi

    hf = HfApi()
    namespace = hf.whoami()["name"]
    private = not args.public

    if "models" in args.what:
        wb = wandb.Api()
        project = os.environ.get("WANDB_PROJECT", "label-quality-dpo")
        for adapter in adapters:
            repo_id = f"{namespace}/{model_repo_name(adapter)}"
            path = wb.artifact(
                f"{wb.default_entity}/{project}/{adapter.artifact}:v0"
            ).download()
            hf.create_repo(repo_id, private=private, exist_ok=True)
            # Only towards public: a re-run must not hide repos linked from README.md.
            if args.public:
                hf.update_repo_settings(repo_id, private=False)
            hf.upload_folder(
                repo_id=repo_id,
                folder_path=path,
                ignore_patterns=SKIP_FILES,
                commit_message=f"Upload adapter from W&B artifact {adapter.artifact}:v0",
            )
            hf.upload_file(
                repo_id=repo_id,
                path_or_fileobj=model_card(adapter, namespace).encode(),
                path_in_repo="README.md",
                commit_message="Add model card",
            )
            print(f"{repo_id}: uploaded" + (", made public" if args.public else ""))

    if "dataset" in args.what:
        repo_id = f"{namespace}/{DATASET_NAME}"
        hf.create_repo(repo_id, repo_type="dataset", private=private, exist_ok=True)
        if args.public:
            hf.update_repo_settings(repo_id, repo_type="dataset", private=False)
        for sample in SAMPLES:
            data = Dataset.from_parquet(str(Path(args.data_dir) / f"{sample}.parquet"))
            assert isinstance(data, Dataset)
            data.push_to_hub(repo_id, config_name=sample.upper(), split="train")
        # push_to_hub wrote the configs into the card's metadata; keep it.
        card = DatasetCard.load(repo_id)
        card.data.license = "cc-by-4.0"
        card.data.task_categories = ["text-generation"]
        card.data.tags = ["dpo", "preference"]
        card.data.source_datasets = ["nvidia/HelpSteer3"]
        card.data.size_categories = ["1K<n<10K"]
        card.text = dataset_card_text(namespace)
        card.push_to_hub(repo_id, commit_message="Add dataset card")
        print(f"{repo_id}: uploaded" + (", made public" if args.public else ""))
