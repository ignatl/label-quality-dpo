import json
import random
from collections import Counter
from typing import Any

from datasets import load_dataset
from transformers import AutoTokenizer

from config import HS3_REVISION

SEED = 42
N = 200
MAX_PROMPT_TOKENS = 3000


def key(ctx: list[dict[str, Any]]) -> str:
    return json.dumps(ctx, ensure_ascii=False, sort_keys=True)


if __name__ == "__main__":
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

    random.seed(SEED)
    random.shuffle(pool)
    sample = pool[:N]
    for i, r in enumerate(sample):
        r["id"] = f"heldout_{i:03d}"

    with open("eval/heldout_prompts.jsonl", "w") as f:
        for r in sample:
            f.write(json.dumps(r, ensure_ascii=False) + "\n")

    print(
        f"pool: {len(pool)} | dropped: {dict(drop)} | domains: {Counter(r['domain'] for r in sample)}"
    )
