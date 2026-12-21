"""Score pairs with open reward models, to select the pairs of sample e.

Each response is scored after its conversation. A model votes against a pair if the
response rejected by the annotators gets the higher score. build_samples.py takes the
pairs that at most one of the three models votes against. The models, the checks they
have to pass and the vote are fixed in reports/eval_notes.md, "Sample E: rules set
before the runs".

Usage (PYTHONPATH is needed to import the scripts in eval/):
    PYTHONPATH=eval uv run python data/reward_votes.py overlap --model grm
    PYTHONPATH=eval uv run --env-file .env python data/reward_votes.py score \
        --model grm --pairs human --out data/samples/scores_grm_human.parquet
    PYTHONPATH=eval uv run python data/reward_votes.py report \
        --pairs human --scores data/samples/scores_grm_human.parquet

score needs a GPU. It exits with code 1 if more than MAX_FAILED_SHARE of the pairs have
no score. The output file is written in either case. report prints the agreement of the
model with the annotators, overlap the share of pairs whose prompt or responses occur in
the open training data of the model.
"""

import argparse
import math
import os
import sys
import time
from collections.abc import Iterable
from pathlib import Path
from typing import Any

# The candidates of the rules that load in the locked environment, in their order.
# ArmoRM and InternLM2 do not, see reports/eval_notes.md. The revisions are commits on
# Hugging Face. preference_data: open datasets the model was trained on.
MODELS: dict[str, dict[str, Any]] = {
    "grm": {
        "id": "Ray2333/GRM-Llama3.2-3B-rewardmodel-ft",
        "revision": "a41cd27677d7f3c1aa2a48cc6c3705eb294cd557",
        "preference_data": [
            (
                "hendrydong/preference_700K",
                "dbb8ccabefc8e02350200e044f637b6496c319fc",
            ),
            (
                "Skywork/Skywork-Reward-Preference-80K-v0.2",
                "9757870d81894c90216e92536bad48f41475d5d0",
            ),
        ],
    },
    "tulu": {
        "id": "allenai/Llama-3.1-Tulu-3-8B-RM",
        "revision": "84e607acab8adab64fa8cdaa26a9391d28362802",
        "preference_data": [
            (
                "allenai/llama-3.1-tulu-3-8b-preference-mixture",
                "78a6f00785946cd24276c5dd075f83a143a3b1e6",
            )
        ],
    },
    "skywork": {
        "id": "Skywork/Skywork-Reward-Llama-3.1-8B-v0.2",
        "revision": "d4117fbfd81b72f41b96341238baa1e3e90a4ce1",
        "preference_data": [
            (
                "Skywork/Skywork-Reward-Preference-80K-v0.2",
                "9757870d81894c90216e92536bad48f41475d5d0",
            )
        ],
    },
}
# Longer texts get no score.
MAX_TOKENS = 8192
# Padded tokens per batch. One text of MAX_TOKENS always fits.
BATCH_TOKENS = 16384
# The template of grm inserts the current date if none is given, so the scores would
# depend on the day of the run. The other templates have this default or no date.
TEMPLATE_DATE = "26 Jul 2024"


def vote(score_chosen: float, score_rejected: float) -> bool:
    """Decide whether a model votes against the label of a pair.

    Args:
        score_chosen: Score of the response chosen by the annotators.
        score_rejected: Score of the other response.

    Returns:
        True if the rejected response has the higher score. Equal scores are not a
        vote against.

    Raises:
        Nothing.
    """
    return score_rejected > score_chosen


def has_scores(row: dict[str, Any]) -> bool:
    """Check whether both responses of a pair were scored.

    Args:
        row: Output row as built by build_row.

    Returns:
        False if at least one score is missing.

    Raises:
        KeyError: The row lacks score_chosen or score_rejected.
    """
    return row["score_chosen"] is not None and row["score_rejected"] is not None


def kept_ids(
    rows_by_model: dict[str, list[dict[str, Any]]], max_against: int = 1
) -> set[str]:
    """Find pairs that at most max_against models vote against.

    Args:
        rows_by_model: Output rows of score by model name.
        max_against: Largest number of votes against the label.

    Returns:
        ids of these pairs. A pair without a score from one of the models is not
        included.

    Raises:
        KeyError: A row lacks id or a score.
        ValueError: rows_by_model is empty.
    """
    if not rows_by_model:
        raise ValueError("no models")
    votes = [
        {
            r["id"]: vote(r["score_chosen"], r["score_rejected"])
            for r in rows
            if has_scores(r)
        }
        for rows in rows_by_model.values()
    ]
    scored = set.intersection(*(set(v) for v in votes))
    return {i for i in scored if sum(v[i] for v in votes) <= max_against}


def agreement_scores(rows: list[dict[str, Any]]) -> dict[str, float]:
    """Compute the agreement of one model with the annotators for every pair.

    Args:
        rows: Output rows of score.

    Returns:
        By pair id: 1 if chosen has the higher score, 0.5 if the scores are equal,
        0 otherwise. Pairs without a score are not included.

    Raises:
        KeyError: A row lacks id or a score.
    """
    return {
        r["id"]: 0.5
        if r["score_chosen"] == r["score_rejected"]
        else 1.0 - vote(r["score_chosen"], r["score_rejected"])
        for r in rows
        if has_scores(r)
    }


def make_batches(lengths: list[int], max_tokens: int) -> list[list[int]]:
    """Group texts of similar length, so that little padding is needed.

    Args:
        lengths: Number of tokens per text.
        max_tokens: Largest number of tokens in a batch, with padding.

    Returns:
        Batches of indices into lengths, longest texts first, so that a lack of GPU
        memory shows at the start. A text longer than max_tokens is a batch of its own.

    Raises:
        Nothing.
    """
    batches: list[list[int]] = []
    for i in sorted(range(len(lengths)), key=lambda i: -lengths[i]):
        # The first text of a batch is its longest.
        if batches and lengths[batches[-1][0]] * (len(batches[-1]) + 1) <= max_tokens:
            batches[-1].append(i)
        else:
            batches.append([i])
    return batches


def first_user_message(messages: Iterable[dict[str, Any]]) -> str | None:
    """Return the first message of the user.

    Args:
        messages: Conversation as {role, content} messages.

    Returns:
        Its content, or None if there is no user message.

    Raises:
        KeyError: A message has no "role" or "content" key.
    """
    return next((m["content"] for m in messages if m["role"] == "user"), None)


def build_row(
    pair_id: str,
    model: dict[str, Any],
    scores: tuple[float | None, float | None],
    n_tokens: tuple[int, int],
) -> dict[str, Any]:
    """Build the output row of one pair.

    Args:
        pair_id: id of the pair.
        model: Entry of MODELS.
        scores: Scores of the chosen and the rejected response; None if not scored.
        n_tokens: Number of tokens of both texts, conversation included.

    Returns:
        Dict with id, model, revision, score_chosen, score_rejected,
        n_tokens_chosen, n_tokens_rejected and truncated (True if a text is longer
        than MAX_TOKENS). A score that is not finite is stored as None.

    Raises:
        KeyError: model lacks id or revision.
    """
    chosen, rejected = (
        s if s is not None and math.isfinite(s) else None for s in scores
    )
    return {
        "id": pair_id,
        "model": model["id"],
        "revision": model["revision"],
        "score_chosen": chosen,
        "score_rejected": rejected,
        "n_tokens_chosen": n_tokens[0],
        "n_tokens_rejected": n_tokens[1],
        "truncated": max(n_tokens) > MAX_TOKENS,
    }


def load_pairs(source: str) -> list[dict[str, Any]]:
    """Load the pairs to score.

    Args:
        source: "pool" for the training pool, "human" for the human-labeled pairs
            written by eval/judge_human_check.py.

    Returns:
        Dicts with id, domain, overall_preference, prompt (messages), chosen and
        rejected (texts).

    Raises:
        OSError: The dataset or a file cannot be loaded.
        KeyError: A prompt has no response.
    """
    if source == "pool":
        from build_samples import load_pool

        pool, _ = load_pool()
        return [
            {
                "id": p["id"],
                "domain": p["domain"],
                "overall_preference": p["overall_preference"],
                "prompt": p["prompt"],
                "chosen": p["chosen"][0]["content"],
                "rejected": p["rejected"][0]["content"],
            }
            for p in pool
        ]

    from generate import load_prompts
    from judge_human_check import CHOSEN, PROMPTS, REJECTED

    chosen, rejected = (
        {r["id"]: r["response"] for r in load_prompts(path)}
        for path in (CHOSEN, REJECTED)
    )
    return [
        {
            "id": p["id"],
            "domain": p["domain"],
            "overall_preference": p["overall_preference"],
            "prompt": p["context"],
            "chosen": chosen[p["id"]],
            "rejected": rejected[p["id"]],
        }
        for p in load_prompts(PROMPTS)
    ]


def load_model(model: dict[str, Any], path: str | None = None) -> tuple[Any, Any]:
    """Load a reward model in bf16 and its tokenizer.

    Args:
        model: Entry of MODELS.
        path: Local directory to load instead of the Hugging Face repository.

    Returns:
        The model on the GPU if there is one, and the tokenizer, which pads on the
        right.

    Raises:
        OSError: The model cannot be loaded.
        RuntimeError: Weights are missing, unexpected or have another shape.
    """
    import torch
    from transformers import AutoModelForSequenceClassification, AutoTokenizer

    source = path or model["id"]
    revision = None if path else model["revision"]
    tok = AutoTokenizer.from_pretrained(source, revision=revision)
    tok.padding_side = "right"
    if tok.pad_token is None:
        tok.pad_token = tok.eos_token
    reward_model, info = AutoModelForSequenceClassification.from_pretrained(
        source, revision=revision, dtype=torch.bfloat16, output_loading_info=True
    )
    # A head that is not in the checkpoint would be initialized at random, and the
    # model would still return scores.
    problems = {k: v for k, v in info.items() if v}
    if problems:
        raise RuntimeError(f"{source}: {problems}")
    # Without it the score is not read at the last token of a padded text.
    reward_model.config.pad_token_id = tok.pad_token_id
    device = "cuda" if torch.cuda.is_available() else "cpu"
    return reward_model.to(device).eval(), tok


def score_pairs(
    pairs: list[dict[str, Any]], model: dict[str, Any], reward_model: Any, tok: Any
) -> list[dict[str, Any]]:
    """Score both responses of every pair.

    Args:
        pairs: Pairs as returned by load_pairs.
        model: Entry of MODELS.
        reward_model: Model as returned by load_model.
        tok: Tokenizer as returned by load_model.

    Returns:
        Rows as built by build_row, in the order of pairs.

    Raises:
        torch.OutOfMemoryError: A batch does not fit into the GPU memory.
    """
    import torch

    # Tokenized by the template, not from the rendered text: that would add a second
    # BOS token for templates that already contain one.
    texts: list[list[int]] = [
        tok.apply_chat_template(
            [*p["prompt"], {"role": "assistant", "content": p[side]}],
            tokenize=True,
            return_dict=False,
            date_string=TEMPLATE_DATE,
        )
        for p in pairs
        for side in ("chosen", "rejected")
    ]
    lengths = [len(t) for t in texts]
    fitting = [i for i, n in enumerate(lengths) if n <= MAX_TOKENS]
    batches = make_batches([lengths[i] for i in fitting], BATCH_TOKENS)
    scores: list[float | None] = [None] * len(texts)
    start = time.monotonic()
    for done, batch in enumerate(batches, 1):
        idx = [fitting[i] for i in batch]
        inputs = tok.pad({"input_ids": [texts[i] for i in idx]}, return_tensors="pt")
        with torch.no_grad():
            logits = reward_model(
                input_ids=inputs["input_ids"].to(reward_model.device),
                attention_mask=inputs["attention_mask"].to(reward_model.device),
                use_cache=False,
            ).logits
        for i, s in zip(idx, logits.float().view(-1).tolist(), strict=True):
            scores[i] = s
        if done % 100 == 0 or done == len(batches):
            print(
                f"batch {done}/{len(batches)}, {time.monotonic() - start:.0f} s",
                flush=True,
            )
    return [
        build_row(
            p["id"],
            model,
            (scores[2 * n], scores[2 * n + 1]),
            (lengths[2 * n], lengths[2 * n + 1]),
        )
        for n, p in enumerate(pairs)
    ]


def score(name: str, source: str, out: str) -> bool:
    """Score the pairs, write them to a parquet file and log the run to W&B.

    Args:
        name: Key of MODELS.
        source: "pool" or "human", see load_pairs.
        out: Path of the output file.

    Returns:
        False if more than MAX_FAILED_SHARE of the pairs have no score.

    Raises:
        OSError: The model or the pairs cannot be loaded.
        RuntimeError: The model does not load as the rules require.
    """
    import wandb
    from datasets import Dataset

    from judge_common import MAX_FAILED_SHARE

    model = MODELS[name]
    pairs = load_pairs(source)
    # Loaded before wandb.init, so a model that does not load leaves no empty run.
    reward_model, tok = load_model(model)
    run = wandb.init(
        project=os.environ.get("WANDB_PROJECT", "label-quality-dpo"),
        job_type="reward-scores",
        name=f"reward-scores:{Path(out).stem}",
        config={
            "model": model["id"],
            "revision": model["revision"],
            "pairs": source,
            "max_tokens": MAX_TOKENS,
            "batch_tokens": BATCH_TOKENS,
            "template_date": TEMPLATE_DATE,
            "dtype": "bfloat16",
            "out": out,
        },
    )
    start = time.monotonic()
    rows = score_pairs(pairs, model, reward_model, tok)
    seconds = time.monotonic() - start
    Path(out).parent.mkdir(exist_ok=True)
    Dataset.from_list(rows).to_parquet(out)

    agreement = agreement_scores(rows)
    failed = len(rows) - len(agreement)
    stats = {
        "pairs": len(rows),
        "failed": failed,
        "truncated": sum(r["truncated"] for r in rows),
        "equal_scores": sum(s == 0.5 for s in agreement.values()),
        "agreement": sum(agreement.values()) / len(agreement) if agreement else None,
        "seconds": seconds,
    }
    for field, value in stats.items():
        print(f"{field}: {value}")
    run.summary.update(stats)
    artifact = wandb.Artifact(Path(out).stem, type="reward-scores")
    artifact.add_file(out)
    run.log_artifact(artifact)
    ok = failed <= MAX_FAILED_SHARE * len(rows)
    if not ok:
        print(f"too many failed pairs, max {MAX_FAILED_SHARE:.0%}")
    run.finish(exit_code=0 if ok else 1)
    return ok


def report(scores_path: str, source: str) -> None:
    """Print the agreement with the annotators per group of pairs.

    Args:
        scores_path: Output file of score.
        source: The --pairs value the file was written with.

    Returns:
        Nothing.

    Raises:
        OSError: An input file cannot be opened.
        KeyError: The file was written for other pairs.
    """
    from datasets import Dataset

    from judge_human_check import print_agreement

    rows = Dataset.from_parquet(scores_path).to_list()
    scores = agreement_scores(rows)
    pairs = load_pairs(source)
    unknown = scores.keys() - {p["id"] for p in pairs}
    if unknown:
        raise KeyError(f"{len(unknown)} ids are not in the {source} pairs")
    print(f"{rows[0]['model']}: {len(rows)} pairs, {len(rows) - len(scores)} failed")
    print_agreement(
        scores,
        pairs,
        {p["id"]: p["chosen"] for p in pairs},
        {p["id"]: p["rejected"] for p in pairs},
    )


def count_overlap(
    pairs: list[dict[str, Any]], seen: dict[str, set[str]]
) -> dict[str, int]:
    """Count pairs whose prompt or responses occur in the training data of a model.

    Args:
        pairs: Pairs as returned by load_pairs.
        seen: Responses in the training data by first user message, without
            surrounding whitespace.

    Returns:
        Number of pairs whose first user message occurs in the data (prompt), and of
        those where also one or both (one_response) or both (both_responses) of the
        responses to this message do.

    Raises:
        KeyError: A pair lacks prompt, chosen or rejected.
    """
    counts = {"prompt": 0, "one_response": 0, "both_responses": 0}
    for p in pairs:
        message = first_user_message(p["prompt"])
        if message is None or message not in seen:
            continue
        found = {p["chosen"].strip(), p["rejected"].strip()} & seen[message]
        counts["prompt"] += 1
        counts["one_response"] += len(found) > 0
        counts["both_responses"] += len(found) == 2
    return counts


def overlap(name: str) -> None:
    """Print how many pairs occur in the open training data of a model.

    Args:
        name: Key of MODELS.

    Returns:
        Nothing.

    Raises:
        OSError: A dataset cannot be loaded.
    """
    from datasets import load_dataset

    pairs = {source: load_pairs(source) for source in ("pool", "human")}
    wanted = {first_user_message(p["prompt"]) for ps in pairs.values() for p in ps}
    seen: dict[str, set[str]] = {}
    for dataset, revision in MODELS[name]["preference_data"]:
        train = load_dataset(dataset, revision=revision, split="train")
        for batch in train.select_columns(["chosen", "rejected"]).iter(1000):
            for sides in zip(batch["chosen"], batch["rejected"], strict=True):
                message = first_user_message(sides[0])
                if message is not None and message in wanted:
                    seen.setdefault(message, set()).update(
                        side[-1]["content"].strip() for side in sides if side
                    )
    for source, ps in pairs.items():
        for field, n in count_overlap(ps, seen).items():
            print(f"{name}, {source}, {field}: {n} of {len(ps)} ({n / len(ps):.2%})")


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    """Parse command-line arguments.

    Args:
        argv: Arguments without the program name; None means sys.argv[1:].

    Returns:
        Namespace with command; model, pairs and out for score; scores and pairs for
        report; model for overlap.

    Raises:
        SystemExit: Arguments are invalid, or --help was given.
    """
    p = argparse.ArgumentParser()
    commands = p.add_subparsers(dest="command", required=True)
    s = commands.add_parser("score")
    s.add_argument("--model", required=True, choices=list(MODELS))
    s.add_argument("--pairs", required=True, choices=["pool", "human"])
    s.add_argument("--out", required=True)
    r = commands.add_parser("report")
    r.add_argument("--scores", required=True)
    r.add_argument("--pairs", required=True, choices=["pool", "human"])
    o = commands.add_parser("overlap")
    o.add_argument("--model", required=True, choices=list(MODELS))
    return p.parse_args(argv)


if __name__ == "__main__":
    args = parse_args()
    if args.command == "score":
        sys.exit(0 if score(args.model, args.pairs, args.out) else 1)
    elif args.command == "report":
        report(args.scores, args.pairs)
    else:
        overlap(args.model)
