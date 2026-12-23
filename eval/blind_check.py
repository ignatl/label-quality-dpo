"""Compare both judges with blind human verdicts on model A against the base model.

build writes a sheet with pairs of responses and a key. The sheet has no model names,
prompt ids or judge verdicts; the key has them, so it must not be opened before the
sheet is filled in. report reads the filled sheet and prints the agreement of each
judge with the human verdicts.

The pairs are sampled from three groups, see judge_group. The groups have different
shares in the sample and in the pool, so the total agreement is weighted by the pool.

Usage (PYTHONPATH is needed to import the scripts in data/):
    PYTHONPATH=data uv run python eval/blind_check.py build
    PYTHONPATH=data uv run python eval/blind_check.py report
"""

import argparse
import random
import re
from collections import Counter, defaultdict
from pathlib import Path
from typing import Any

from generate import load_prompts, write_jsonl
from judge_common import (
    BOOTSTRAP_SAMPLES,
    ORDERS,
    SEED,
    SYSTEM_PROMPT,
    interval,
    to_winner,
)
from judge_human_check import pair_scores

PROMPTS = "eval/prompts/heldout_prompts.jsonl"
CANDIDATE = "eval/generations/a_generations.jsonl"
BASELINE = "eval/generations/base_generations.jsonl"
JUDGES = {
    "Haiku": "eval/judgments/judge_haiku_text_a_vs_base.jsonl",
    "gpt-5.4-mini": "eval/judgments/judge_a_vs_base.jsonl",
}
EXAMPLES = "reports/examples.md"  # its prompts are excluded, the models are named there
SHEET = "eval/blind/blind_a_vs_base.md"
KEY = "eval/blind/blind_a_vs_base_key.jsonl"

OPPOSED = "judges prefer different models"
ONE_TIE = "one judge has no preference"
AGREED = "judges prefer the same model"
PER_GROUP = 10
MAX_CHARS = 8000  # conversation and both responses together
LANGUAGES = ("english", "russian")  # of the multilingual prompts

VERDICT_LINE = "Verdict {}:"
OPTIONS = ("1", "2", "tie")


def judge_group(first: float, second: float) -> str | None:
    """Find the group of a pair from the scores of both judges.

    Args:
        first: Pair score of one judge, see pair_scores.
        second: Pair score of the other judge.

    Returns:
        OPPOSED, ONE_TIE or AGREED. None if neither judge has a preference: such a
        pair says nothing about which judge is closer to the human.

    Raises:
        Nothing.
    """
    a, b = first - 0.5, second - 0.5
    if a == b == 0:
        return None
    if a * b == 0:
        return ONE_TIE
    return AGREED if a * b > 0 else OPPOSED


def find_pool(
    prompts: list[dict[str, Any]],
    candidate: dict[str, str],
    baseline: dict[str, str],
    scores: list[dict[str, float]],
    excluded: set[str],
) -> dict[str, list[str]]:
    """Select the pairs that can be shown to the human.

    Args:
        prompts: Prompt objects with id, domain, language and context.
        candidate: Responses of the trained model by prompt id.
        baseline: Responses of the base model by prompt id.
        scores: Output of pair_scores for both judges.
        excluded: Prompt ids that must not be used.

    Returns:
        Prompt ids by group, in the order of prompts. Pairs are left out if they are
        excluded, have identical responses or no score of a judge, are longer than
        MAX_CHARS or in a language that is not in LANGUAGES.

    Raises:
        KeyError: A prompt has no response or lacks a required key.
    """
    pool: defaultdict[str, list[str]] = defaultdict(list)
    for p in prompts:
        i = p["id"]
        a, b = candidate[i].strip(), baseline[i].strip()
        length = len(a) + len(b) + sum(len(m["content"]) for m in p["context"])
        if (
            i in excluded
            or a == b
            or any(i not in s for s in scores)
            or length > MAX_CHARS
            or (p["domain"] == "multilingual" and p["language"] not in LANGUAGES)
        ):
            continue
        group = judge_group(scores[0][i], scores[1][i])
        if group is not None:
            pool[group].append(i)
    return dict(pool)


def sample_key(pool: dict[str, list[str]], rng: random.Random) -> list[dict[str, Any]]:
    """Sample the pairs and the order of their responses.

    Args:
        pool: Output of find_pool.
        rng: Source of randomness.

    Returns:
        Key rows with number (from 1), id, group, pool (size of the group in the pool)
        and order. The trained model is first in half of the pairs.

    Raises:
        Nothing.
    """
    chosen = [
        {"id": i, "group": group, "pool": len(ids)}
        for group, ids in sorted(pool.items())
        for i in rng.sample(ids, min(PER_GROUP, len(ids)))
    ]
    rng.shuffle(chosen)
    orders = [ORDERS[n % 2] for n in range(len(chosen))]
    rng.shuffle(orders)
    return [
        {"number": n, **row, "order": order}
        for n, (row, order) in enumerate(zip(chosen, orders, strict=True), start=1)
    ]


def fenced(text: str) -> str:
    """Put a text into a code block that its own backticks cannot close.

    Args:
        text: Any text.

    Returns:
        Markdown code block.

    Raises:
        Nothing.
    """
    longest = max((len(run) for run in re.findall("`+", text)), default=0)
    fence = "`" * max(4, longest + 1)
    return f"{fence}text\n{text.strip()}\n{fence}"


def render_sheet(
    key_rows: list[dict[str, Any]],
    contexts: dict[str, list[dict[str, Any]]],
    candidate: dict[str, str],
    baseline: dict[str, str],
) -> str:
    """Write the sheet for the human.

    Args:
        key_rows: Output of sample_key.
        contexts: Conversations by prompt id.
        candidate: Responses of the trained model by prompt id.
        baseline: Responses of the base model by prompt id.

    Returns:
        Markdown with the criteria of the judges and one section per pair.

    Raises:
        KeyError: A pair has no conversation or response.
    """
    # The paragraphs with the criteria and the rules, so that both use the same ones.
    criteria = "\n\n".join(SYSTEM_PROMPT.split("\n\n")[2:4])
    parts = [
        "# Blind comparison of two models",
        "After each pair tick one box: 1 if response 1 is more helpful, 2 if response 2 is, tie if neither is.",
        f"Do not open `{KEY}` before the end.",
        f"The judges had these instructions:\n\n{criteria}",
    ]
    for row in key_rows:
        n, i = row["number"], row["id"]
        responses = [candidate[i], baseline[i]]
        if row["order"] != ORDERS[0]:
            responses.reverse()
        parts.append(f"## Pair {n}")
        parts += [f"{m['role']}:\n\n{fenced(m['content'])}" for m in contexts[i]]
        parts += [
            f"### Pair {n}, response {k}\n\n{fenced(text)}"
            for k, text in enumerate(responses, start=1)
        ]
        boxes = "\n".join(f"- [ ] {option}" for option in OPTIONS)
        parts.append(f"{VERDICT_LINE.format(n)}\n\n{boxes}")
    return "\n\n".join(parts) + "\n"


def parse_sheet(text: str, numbers: list[int]) -> dict[int, str]:
    """Read the verdicts from the filled sheet.

    Args:
        text: Content of the sheet.
        numbers: Numbers of the pairs in the key.

    Returns:
        "1", "2" or "tie" by pair number, only for pairs with a ticked box.

    Raises:
        ValueError: A pair does not have exactly one verdict block, or more than one
            ticked box in it.
    """
    verdicts: dict[int, str] = {}
    bad = []
    boxes = r"\s*".join(rf"^- \[([ xX])\] {o}[ \t]*$" for o in OPTIONS)
    for n in numbers:
        line = re.escape(VERDICT_LINE.format(n))
        found = re.findall(rf"^{line}[ \t]*\n\s*{boxes}", text, flags=re.MULTILINE)
        ticked = (
            [o for o, box in zip(OPTIONS, found[0], strict=True) if box != " "]
            if len(found) == 1
            else []
        )
        if len(found) != 1 or len(ticked) > 1:
            bad.append(n)
        elif ticked:
            verdicts[n] = ticked[0]
    if bad:
        raise ValueError(f"no valid verdict for pairs {bad}")
    return verdicts


def weighted_mean(groups: dict[str, list[float]], pool: dict[str, int]) -> float:
    """Compute the mean of the group means, weighted by the size of the groups.

    Args:
        groups: Values by group, without empty groups.
        pool: Number of pairs in the pool by group.

    Returns:
        Weighted mean.

    Raises:
        KeyError: A group is not in pool.
        ZeroDivisionError: There are no groups, or a group is empty.
    """
    total = sum(pool[g] for g in groups)
    return sum(pool[g] * sum(v) / len(v) for g, v in groups.items()) / total


def weighted_ci(
    groups: dict[str, list[float]], pool: dict[str, int]
) -> tuple[float, float]:
    """Compute a 95% percentile bootstrap interval of weighted_mean.

    Args:
        groups: Values by group, without empty groups. Resampled within each group.
        pool: Number of pairs in the pool by group.

    Returns:
        Lower and upper bound.

    Raises:
        KeyError: A group is not in pool.
        ZeroDivisionError: There are no groups.
    """
    rng = random.Random(SEED)
    means = sorted(
        weighted_mean({g: rng.choices(v, k=len(v)) for g, v in groups.items()}, pool)
        for _ in range(BOOTSTRAP_SAMPLES)
    )
    return interval(means)


def agreement(score: float, winner: str) -> float:
    """Compute how far a judge agrees with the human on one pair.

    Args:
        score: Pair score of the judge, 1 if it prefers the trained model in both orders.
        winner: Human choice, "candidate" or "baseline".

    Returns:
        Mean score of the human choice over both orders, as in judge_human_check.

    Raises:
        Nothing.
    """
    return score if winner == "candidate" else 1 - score


def load_scores() -> dict[str, dict[str, float]]:
    """Read the pair scores of both judges.

    Returns:
        Output of pair_scores by judge name.

    Raises:
        OSError: A verdict file cannot be opened.
    """
    return {name: pair_scores(load_prompts(path)) for name, path in JUDGES.items()}


def build() -> None:
    """Write the sheet and the key.

    Returns:
        Nothing.

    Raises:
        FileExistsError: The sheet or the key exists; it may hold human verdicts.
        OSError: A file cannot be read or written.
    """
    for path in (SHEET, KEY):
        if Path(path).exists():
            raise FileExistsError(path)
    prompts = load_prompts(PROMPTS)
    candidate, baseline = (
        {r["id"]: r["response"] for r in load_prompts(path)}
        for path in (CANDIDATE, BASELINE)
    )
    excluded = set(re.findall(r"heldout_\d+", Path(EXAMPLES).read_text()))
    scores = list(load_scores().values())
    pool = find_pool(prompts, candidate, baseline, scores, excluded)
    key_rows = sample_key(pool, random.Random(SEED))
    contexts = {p["id"]: p["context"] for p in prompts}
    Path(SHEET).write_text(render_sheet(key_rows, contexts, candidate, baseline))
    write_jsonl(KEY, key_rows)
    print(f"excluded examples: {len(excluded)}")
    for group, ids in sorted(pool.items()):
        print(f"{group}: {sum(r['group'] == group for r in key_rows)} of {len(ids)}")


def report() -> None:
    """Print the agreement of each judge with the human verdicts.

    Returns:
        Nothing.

    Raises:
        OSError: An input file cannot be opened.
        ValueError: A verdict block of the sheet is missing or has several ticked boxes.
    """
    key_rows = load_prompts(KEY)
    verdicts = parse_sheet(Path(SHEET).read_text(), [r["number"] for r in key_rows])
    pool = {r["group"]: r["pool"] for r in key_rows}
    print(f"pairs with a verdict: {len(verdicts)} of {len(key_rows)}")
    key_rows = [r for r in key_rows if r["number"] in verdicts]
    winners = {r["id"]: to_winner(verdicts[r["number"]], r["order"]) for r in key_rows}
    print(f"human verdicts: {dict(Counter(winners.values()))}")
    print("pairs with a human tie are left out below")

    values: dict[str, dict[str, list[float]]] = {}
    for name, scores in load_scores().items():
        groups: defaultdict[str, list[float]] = defaultdict(list)
        for r in key_rows:
            if winners[r["id"]] != "tie":
                value = agreement(scores[r["id"]], winners[r["id"]])
                groups[r["group"]].append(value)
        values[name] = dict(groups)
    first, second = values.values()
    values[" minus ".join(values)] = {
        g: [a - b for a, b in zip(first[g], second[g], strict=True)] for g in first
    }
    for name, by_group in values.items():
        low, high = weighted_ci(by_group, pool)
        mean = weighted_mean(by_group, pool)
        print(f"{name}: {mean:.3f} ({low:.3f} to {high:.3f}), weighted by the pool")
        for group, v in sorted(by_group.items()):
            print(f"  {group}: {sum(v) / len(v):.3f}, {len(v)} pairs")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("command", choices=("build", "report"))
    if parser.parse_args().command == "build":
        build()
    else:
        report()
