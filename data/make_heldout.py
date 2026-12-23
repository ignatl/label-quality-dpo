"""Select the heldout and dev prompts from HelpSteer3 validation.

Both sets come from one shuffled pool: the first N prompts are heldout, the next
N are dev. Heldout is for comparing the models, dev only for choosing the
learning rate.

Usage:
    uv run python data/make_heldout.py
"""

import json
import random
from collections import Counter
from typing import Any

from datasets import load_dataset

from check_duplicates import key
from config import HS3_REVISION

SEED = 42
N = 200
MAX_PROMPT_TOKENS = 3000


def split_pool(
    pool: list[dict[str, Any]],
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """Shuffle the pool and take the heldout and dev prompts from it.

    Args:
        pool: Prompt objects with domain, language and context, all different.

    Returns:
        Heldout and dev prompts, N each, with ids heldout_000... and dev_000...
        The pool itself is not changed.

    Raises:
        ValueError: The pool has fewer than 2 * N prompts.
    """
    if len(pool) < 2 * N:
        raise ValueError(f"pool has {len(pool)} prompts, need {2 * N}")
    shuffled = list(pool)
    random.Random(SEED).shuffle(shuffled)
    heldout, dev = (
        [{**r, "id": f"{name}_{i:03d}"} for i, r in enumerate(part)]
        for name, part in (("heldout", shuffled[:N]), ("dev", shuffled[N : 2 * N]))
    )
    return heldout, dev


if __name__ == "__main__":
    # Imported here, not at the top: it takes seconds, and tests import this module.
    from transformers import AutoTokenizer

    tok = AutoTokenizer.from_pretrained("Qwen/Qwen2.5-1.5B-Instruct")
    ds = load_dataset("nvidia/HelpSteer3", revision=HS3_REVISION)
    train_keys = {key(c) for c in ds["train"]["context"]}

    seen, pool = set(), []
    drop: Counter[str] = Counter()
    for r in ds["validation"]:
        ctx, k = r["context"], key(r["context"])
        if k in seen:
            drop["dup"] += 1
            continue
        if k in train_keys:
            drop["train_overlap"] += 1
            continue
        if ctx[-1]["role"] != "user":
            drop["not_user"] += 1
            continue
        text = tok.apply_chat_template(ctx, tokenize=False, add_generation_prompt=True)
        if len(tok(text).input_ids) > MAX_PROMPT_TOKENS:
            drop["too_long"] += 1
            continue
        seen.add(k)
        pool.append(
            {
                "domain": r["domain"],
                "language": r["language"],
                "context": ctx,
            }
        )

    print(f"pool: {len(pool)} | dropped: {dict(drop)}")
    heldout, dev = split_pool(pool)
    for name, sample in (("heldout", heldout), ("dev", dev)):
        with open(f"eval/prompts/{name}_prompts.jsonl", "w") as f:
            for r in sample:
                f.write(json.dumps(r, ensure_ascii=False) + "\n")
        print(f"{name} domains: {dict(Counter(r['domain'] for r in sample))}")
