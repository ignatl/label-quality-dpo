import json
from collections import defaultdict
from typing import Any

from datasets import load_dataset

from config import HS3_REVISION


def key(ctx: list[dict[str, Any]]) -> str:
    return json.dumps(ctx, ensure_ascii=False, sort_keys=True)


def row_key(r):
    return key(r["context"]) + r["response1"] + r["response2"]


def full_key(r):
    return json.dumps(r, sort_keys=True, ensure_ascii=False)


def short(v, n=120):
    s = v if isinstance(v, str) else json.dumps(v, ensure_ascii=False)
    return s if len(s) <= n else s[:n] + "..."


if __name__ == "__main__":
    ds = load_dataset("nvidia/HelpSteer3", revision=HS3_REVISION)
    train, val = ds["train"], ds["validation"]
    print(f"dataset revision: {HS3_REVISION}")
    print(f"train rows: {len(train)} | validation rows: {len(val)}")

    # validation <-> train
    train_prompts = {key(c) for c in train["context"]}
    prompt_overlap = sum(key(c) in train_prompts for c in val["context"])
    print("validation rows whose prompt is in train:", prompt_overlap)

    train_labels = defaultdict(list)
    for r in train:
        train_labels[row_key(r)].append(r["overall_preference"])

    full = same = diff = 0
    for r in val:
        labels = train_labels.get(row_key(r))
        if labels is None:
            continue
        full += 1
        if all(label == r["overall_preference"] for label in labels):
            same += 1
        else:
            diff += 1
    print(
        "validation rows whose full row (context+response1+response2) is in train:",
        full,
    )
    print("  same overall_preference:", same, "| different:", diff)

    # duplicates inside train
    print("train duplicates by row key:", len(train) - len(train_labels))
    full_rows = {full_key(r) for r in train}
    print("train exact duplicates (all fields):", len(train) - len(full_rows))

    # rows with the same row key but different other fields
    # row_key -> {full_key: [train indices]}
    variants: defaultdict[str, dict[str, list[int]]] = defaultdict(dict)
    for i, r in enumerate(train):
        variants[row_key(r)].setdefault(full_key(r), []).append(i)

    conflicts = {k: v for k, v in variants.items() if len(v) > 1}
    extra = sum(len(v) - 1 for v in conflicts.values())
    print(
        f"row keys with differing other fields: {len(conflicts)} groups,"
        f" {extra} rows beyond the first variant"
    )
    for g, v in enumerate(conflicts.values(), 1):
        idx = [ids[0] for ids in v.values()]
        rows = [train[i] for i in idx]
        fields = sorted(f for f in rows[0] if any(r[f] != rows[0][f] for r in rows))
        print(f"\n--- group {g}: {len(v)} variants | differing fields: {fields}")
        print(f"  context: {short(rows[0]['context'])}")
        for ids, r in zip(v.values(), rows, strict=True):
            print(f"  train idx {ids}:")
            for f in fields:
                print(f"    {f}: {short(r[f], 300)}")
