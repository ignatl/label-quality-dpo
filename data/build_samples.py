"""Build the DPO training samples A-E from HelpSteer3 train and log them to W&B.

All samples have SAMPLE_SIZE pairs, one pair per prompt, and the same number of
pairs per domain. They differ in how the pairs or labels are chosen:
    a: any pairs of the pool;
    b: pairs where all annotators gave the same score;
    c: the pairs of a, with chosen and rejected swapped in FLIP_SHARE of them;
    d: pairs where the LLM judge picked the same response as the annotators in
       both orders (verdicts come from judge_pairs.py);
    e: pairs that at most one of three reward models votes against (scores come
       from reward_votes.py).

Usage:
    uv run --env-file .env python data/build_samples.py

Without the verdicts file d is not built, without all REWARD_SCORES files e is not.
--no-wandb skips the upload.
"""

import argparse
import hashlib
import json
import os
import random
from collections import Counter
from collections.abc import Callable, Iterable
from pathlib import Path
from typing import Any

from datasets import Dataset, load_dataset

from agreement import clean_rows, scores, spread
from check_duplicates import key, row_key
from config import HS3_REVISION
from reward_votes import kept_ids

SEED = 42
SAMPLE_SIZE = 8000
FLIP_SHARE = 0.3
# Prompt + response with the chat template. max_length in DPO must not be lower,
# otherwise pairs are cut or dropped, and not equally in all samples.
MAX_TOKENS = 2048
TOKENIZER = "Qwen/Qwen2.5-1.5B-Instruct"
OUT_DIR = Path("data/samples")
VERDICTS = OUT_DIR / "pair_verdicts.parquet"
# Scores of the three voting models, see "Sample E" in reports/eval_notes.md.
REWARD_SCORES = [
    OUT_DIR / f"scores_{name}_pool.parquet" for name in ("grm", "tulu", "skywork")
]


def to_pair(row: dict[str, Any]) -> dict[str, Any]:
    """Convert a HelpSteer3 row to the conversational format of DPOTrainer.

    Args:
        row: HelpSteer3 preference row with at least two annotator scores.

    Returns:
        Dict with prompt, chosen and rejected as message lists, and id, domain,
        language, overall_preference, spread, flipped (always False).

    Raises:
        ValueError: overall_preference is 0, or there are fewer than two scores.
    """
    preference = row["overall_preference"]
    if preference == 0:
        raise ValueError("a tie has no chosen response")
    # Negative: response1 is better. Positive: response2 is better.
    chosen, rejected = row["response1"], row["response2"]
    if preference > 0:
        chosen, rejected = rejected, chosen
    return {
        "id": hashlib.sha256(row_key(row).encode()).hexdigest()[:16],
        "prompt": [
            {"role": m["role"], "content": m["content"]} for m in row["context"]
        ],
        "chosen": [{"role": "assistant", "content": chosen}],
        "rejected": [{"role": "assistant", "content": rejected}],
        "domain": row["domain"],
        "language": row["language"],
        "overall_preference": preference,
        "spread": spread(scores(row)),
        "flipped": False,
    }


def drop_reason(
    row: dict[str, Any], count_tokens: Callable[[list[dict[str, Any]]], int]
) -> str | None:
    """Decide whether a row can be used for training.

    Args:
        row: HelpSteer3 preference row.
        count_tokens: Returns the number of tokens of a message list.

    Returns:
        "tie", "one_score", "empty_response", "same_responses" or "too_long";
        None if the row is usable.

    Raises:
        KeyError: The row lacks a required field.
    """
    responses = (row["response1"], row["response2"])
    if row["overall_preference"] == 0:
        return "tie"
    if len(scores(row)) < 2:
        return "one_score"
    if not all(r.strip() for r in responses):
        return "empty_response"
    if responses[0] == responses[1]:
        return "same_responses"
    for r in responses:
        if count_tokens([*row["context"], {"role": "assistant", "content": r}]) > (
            MAX_TOKENS
        ):
            return "too_long"
    return None


def build_pool(
    rows: Iterable[dict[str, Any]],
    count_tokens: Callable[[list[dict[str, Any]]], int],
) -> tuple[list[dict[str, Any]], Counter[str]]:
    """Filter and shuffle the rows, then keep one pair per prompt.

    Args:
        rows: HelpSteer3 preference rows after agreement.clean_rows.
        count_tokens: Returns the number of tokens of a message list.

    Returns:
        Pairs as built by to_pair, in shuffled order, and the number of dropped
        rows per reason ("repeated_prompt" in addition to those of drop_reason).

    Raises:
        KeyError: A row lacks a required field.
    """
    dropped: Counter[str] = Counter()
    usable = []
    for r in rows:
        reason = drop_reason(r, count_tokens)
        if reason is None:
            usable.append(r)
        else:
            dropped[reason] += 1
    random.Random(SEED).shuffle(usable)

    pool: dict[str, dict[str, Any]] = {}
    for r in usable:
        k = key(r["context"])
        if k in pool:
            dropped["repeated_prompt"] += 1
        else:
            pool[k] = to_pair(r)
    return list(pool.values()), dropped


def domain_quotas(pool: list[dict[str, Any]], size: int) -> dict[str, int]:
    """Split the sample size between domains in proportion to the pool.

    Args:
        pool: Pairs with a domain.
        size: Number of pairs in a sample.

    Returns:
        Number of pairs per domain; the sum is size. Rounding leftovers go to
        the domains with the largest remainders.

    Raises:
        ZeroDivisionError: The pool is empty.
    """
    counts = Counter(p["domain"] for p in pool)
    quotas = {d: size * n // len(pool) for d, n in counts.items()}
    by_remainder = sorted(counts, key=lambda d: (-(size * counts[d] % len(pool)), d))
    for d in by_remainder[: size - sum(quotas.values())]:
        quotas[d] += 1
    return quotas


def take(
    pool: list[dict[str, Any]],
    quotas: dict[str, int],
    accept: Callable[[dict[str, Any]], bool],
) -> list[dict[str, Any]]:
    """Take the first accepted pairs of every domain.

    Args:
        pool: Pairs in shuffled order.
        quotas: Number of pairs to take per domain.
        accept: Returns True if the pair may be in the sample.

    Returns:
        The taken pairs, in pool order.

    Raises:
        ValueError: A domain has fewer accepted pairs than its quota.
    """
    left = dict(quotas)
    sample = []
    for p in pool:
        if left.get(p["domain"], 0) > 0 and accept(p):
            left[p["domain"]] -= 1
            sample.append(p)
    missing = {d: n for d, n in left.items() if n > 0}
    if missing:
        raise ValueError(f"not enough pairs, missing per domain: {missing}")
    return sample


def flip(sample: list[dict[str, Any]], share: float) -> list[dict[str, Any]]:
    """Swap chosen and rejected in a random part of the pairs.

    Args:
        sample: Pairs as built by to_pair. They are not changed.
        share: Share of pairs to swap, from 0 to 1.

    Returns:
        All pairs in the same order; swapped ones have flipped=True.
        overall_preference stays as in the dataset.

    Raises:
        ValueError: share is not between 0 and 1.
    """
    if not 0 <= share <= 1:
        raise ValueError(f"share={share}")
    chosen = set(
        random.Random(SEED).sample(range(len(sample)), round(share * len(sample)))
    )
    return [
        {**p, "chosen": p["rejected"], "rejected": p["chosen"], "flipped": True}
        if i in chosen
        else p
        for i, p in enumerate(sample)
    ]


def confirmed_ids(verdicts: Iterable[dict[str, Any]]) -> set[str]:
    """Find pairs where the judge agrees with the annotators in both orders.

    Args:
        verdicts: Rows written by judge_pairs.py. The winner is "candidate" if
            the judge picked the response chosen by the annotators.

    Returns:
        ids of these pairs. Pairs with a failed or missing request are not included.

    Raises:
        KeyError: A row lacks id, order or winner.
    """
    agreed = {(v["id"], v["order"]) for v in verdicts if v["winner"] == "candidate"}
    orders = Counter(pair_id for pair_id, _ in agreed)
    return {pair_id for pair_id, n in orders.items() if n == 2}


def describe(sample: list[dict[str, Any]], a_ids: set[str]) -> dict[str, Any]:
    """Compute the composition of a sample.

    Args:
        sample: Pairs of one sample.
        a_ids: ids of the pairs in sample a.

    Returns:
        Dict with rows, domains (counts), strength and spread (shares by value of
        abs(overall_preference) and spread), chosen_longer (share of pairs where
        chosen has more characters than rejected), flipped (count) and in_a
        (share of pairs that are also in a).

    Raises:
        ZeroDivisionError: The sample is empty.
    """
    n = len(sample)

    def shares(values: Iterable[int]) -> dict[str, float]:
        return {str(k): round(c / n, 3) for k, c in sorted(Counter(values).items())}

    longer = sum(
        len(p["chosen"][0]["content"]) > len(p["rejected"][0]["content"])
        for p in sample
    )
    return {
        "rows": n,
        "domains": dict(sorted(Counter(p["domain"] for p in sample).items())),
        "strength": shares(abs(p["overall_preference"]) for p in sample),
        "spread": shares(p["spread"] for p in sample),
        "chosen_longer": round(longer / n, 3),
        "flipped": sum(p["flipped"] for p in sample),
        "in_a": round(sum(p["id"] in a_ids for p in sample) / n, 3),
    }


def load_pool() -> tuple[list[dict[str, Any]], Counter[str]]:
    """Load HelpSteer3 train and the tokenizer, and build the pool.

    Args:
        None.

    Returns:
        Same as build_pool.

    Raises:
        OSError: The dataset or the tokenizer cannot be loaded.
    """
    from transformers import AutoTokenizer

    tok = AutoTokenizer.from_pretrained(TOKENIZER)
    train = load_dataset("nvidia/HelpSteer3", revision=HS3_REVISION)["train"]

    def count_tokens(messages: list[dict[str, Any]]) -> int:
        text = tok.apply_chat_template(messages, tokenize=False)
        return len(tok(text).input_ids)

    return build_pool(clean_rows(train), count_tokens)


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    """Parse command-line arguments.

    Args:
        argv: Arguments without the program name; None means sys.argv[1:].

    Returns:
        Namespace with no_wandb.

    Raises:
        SystemExit: Arguments are invalid, or --help was given.
    """
    p = argparse.ArgumentParser()
    p.add_argument("--no-wandb", action="store_true", help="do not upload the samples")
    return p.parse_args(argv)


if __name__ == "__main__":
    args = parse_args()

    pool, dropped = load_pool()
    quotas = domain_quotas(pool, SAMPLE_SIZE)
    print(f"dataset revision: {HS3_REVISION}")
    print(f"pool: {len(pool)} | dropped: {dict(dropped)} | quotas: {quotas}")

    samples = {"a": take(pool, quotas, lambda p: True)}
    samples["b"] = take(pool, quotas, lambda p: p["spread"] == 0)
    samples["c"] = flip(samples["a"], FLIP_SHARE)
    if VERDICTS.exists():
        confirmed = confirmed_ids(Dataset.from_parquet(str(VERDICTS)))
        print(f"pairs confirmed by the judge: {len(confirmed)}")
        samples["d"] = take(pool, quotas, lambda p: p["id"] in confirmed)
    else:
        print(f"{VERDICTS} not found, d is not built")
    missing_scores = [str(path) for path in REWARD_SCORES if not path.exists()]
    if missing_scores:
        print(f"{', '.join(missing_scores)} not found, e is not built")
    else:
        kept = kept_ids(
            {
                path.stem: Dataset.from_parquet(str(path)).to_list()
                for path in REWARD_SCORES
            }
        )
        print(f"pairs kept by the reward models: {len(kept)}")
        samples["e"] = take(pool, quotas, lambda p: p["id"] in kept)

    with open("eval/prompts/heldout_prompts.jsonl") as f:
        heldout = {key(json.loads(line)["context"]) for line in f}
    if any(key(p["prompt"]) in heldout for p in pool):
        raise ValueError("a heldout prompt is in the pool")

    OUT_DIR.mkdir(exist_ok=True)
    a_ids = {p["id"] for p in samples["a"]}
    stats = {}
    for name, sample in samples.items():
        path = OUT_DIR / f"{name}.parquet"
        Dataset.from_list(sample).to_parquet(str(path))
        digest = hashlib.sha256(path.read_bytes()).hexdigest()
        stats[name] = {**describe(sample, a_ids), "sha256": digest}
        print(f"\n{path}")
        for field, value in stats[name].items():
            print(f"  {field}: {value}")

    if not args.no_wandb:
        import wandb

        run = wandb.init(
            project=os.environ.get("WANDB_PROJECT", "label-quality-dpo"),
            job_type="build-samples",
            name=f"samples:{''.join(samples)}",
            config={
                "dataset_revision": HS3_REVISION,
                "seed": SEED,
                "sample_size": SAMPLE_SIZE,
                "flip_share": FLIP_SHARE,
                "max_tokens": MAX_TOKENS,
                "tokenizer": TOKENIZER,
                "reward_scores": [str(path) for path in REWARD_SCORES],
            },
        )
        run.summary.update({"pool": len(pool), "dropped": dict(dropped), **stats})
        artifact = wandb.Artifact("dpo-samples", type="dataset")
        for name in samples:
            artifact.add_file(str(OUT_DIR / f"{name}.parquet"))
        run.log_artifact(artifact)
        run.finish()
