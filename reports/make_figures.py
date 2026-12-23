"""Draw the figures of the evaluation report from the saved results in eval/.

Every figure shows estimates with their 95% bootstrap intervals, computed as in
eval/judge.py. matplotlib is not a dependency of the project, uv adds it for this run.

Usage (PYTHONPATH is needed to import the scripts in data/ and eval/):
    PYTHONPATH=data:eval uv run --with matplotlib python reports/make_figures.py
"""

from pathlib import Path
from typing import Any

import matplotlib

matplotlib.use("Agg")  # writes files, no window

import matplotlib.pyplot as plt

from generate import load_prompts
from judge_common import bootstrap_ci
from judge_human_check import pair_scores

OUT = Path("reports/figures")
BLUE, ORANGE = "#257de0", "#f47230"
TEXT, MUTED, GRID = "#191919", "#666666", "#e4e4e4"
LABELS = {
    "a": "A: all pairs",
    "b": "B: high annotator agreement",
    "c": "C: 30% of labels flipped",
    "d": "D: filtered by an LLM judge",
    "e": "E: filtered by three reward models",
}
# Label of the row, estimate, lower and upper bound, name of the series.
Row = tuple[str, float, float, float, str]


def estimate(label: str, values: list[float], series: str) -> Row:
    """Compute the mean of per-prompt values and its interval.

    Args:
        label: Label of the row in the figure.
        values: One value per prompt.
        series: Name of the series, decides the color.

    Returns:
        Row for draw.

    Raises:
        ZeroDivisionError: values is empty.
    """
    mean = sum(values) / len(values)
    return (label, mean, *bootstrap_ci(values), series)


def difference(a: dict[Any, float], b: dict[Any, float]) -> list[float]:
    """Subtract two sets of scores, paired by prompt.

    Args:
        a: Scores by prompt id.
        b: Scores by prompt id.

    Returns:
        a minus b for the prompts that have both scores.

    Raises:
        Nothing.
    """
    return [a[i] - b[i] for i in a if i in b]


def draw(
    name: str,
    title: str,
    xlabel: str,
    rows: list[Row],
    reference: float,
    colors: dict[str, str],
    sides: tuple[str, str],
) -> None:
    """Draw estimates with intervals, one row each, and save them as PNG.

    Args:
        name: File name without extension.
        title: Title of the figure.
        xlabel: Label of the horizontal axis.
        rows: Rows from top to bottom. Rows with the same label share one label.
        reference: Value that means "no difference", drawn as a dashed line.
        colors: Color by series name, in legend order.
        sides: Notes for the areas left and right of the reference.

    Returns:
        Nothing.

    Raises:
        KeyError: A row has a series that is not in colors.
        OSError: The file cannot be written.
    """
    signed = reference == 0
    fig, ax = plt.subplots(figsize=(9, 1.9 + 0.42 * len(rows)), layout="constrained")
    y = 0.0
    previous = None
    ticks: dict[str, list[float]] = {}
    for label, mean, low, high, series in rows:
        y += 0.0 if previous is None else 0.62 if label == previous else 1.0
        previous = label
        ticks.setdefault(label, []).append(y)
        marker = "o" if series == next(iter(colors)) else "s"
        ax.plot([low, high], [y, y], color=colors[series], lw=2, zorder=2)
        ax.plot(mean, y, marker, color=colors[series], ms=9, mec="white", zorder=3)
        number = "{:.3f} ({:.3f} to {:.3f})" if signed else "{:.3f} ({:.3f}–{:.3f})"
        ax.annotate(
            number.format(mean, low, high).replace("-", "−"),
            (1.02, y),
            xycoords=("axes fraction", "data"),
            va="center",
            color=TEXT,
            fontsize=10,
        )
    ax.axvline(reference, color=MUTED, lw=1, ls=(0, (4, 3)), zorder=1)
    ax.set_yticks([sum(v) / len(v) for v in ticks.values()], list(ticks))
    ax.set_ylim(y + 0.6, -1.0)
    ax.margins(x=0.08)
    for text, offset, align in ((sides[0], -6, "right"), (sides[1], 6, "left")):
        ax.annotate(
            text,
            (reference, -0.7),
            xytext=(offset, 0),
            textcoords="offset points",
            ha=align,
            va="center",
            color=MUTED,
            fontsize=9,
        )
    ax.grid(axis="x", color=GRID, lw=0.8)
    ax.set_axisbelow(True)
    ax.spines[:].set_visible(False)
    ax.tick_params(length=0, colors=TEXT, labelsize=10)
    ax.set_xlabel(xlabel, color=MUTED, fontsize=10)
    fig.suptitle(title, x=0.01, ha="left", color=TEXT, fontsize=13, weight="bold")
    if len(colors) > 1:
        handles = [
            plt.Line2D([], [], color=c, marker="o" if i == 0 else "s", ms=8, lw=2)
            for i, c in enumerate(colors.values())
        ]
        fig.legend(
            handles,
            list(colors),
            loc="outside lower left",
            ncols=len(colors),
            frameon=False,
            fontsize=10,
        )
    OUT.mkdir(exist_ok=True)
    fig.savefig(OUT / f"{name}.png", dpi=160, facecolor="white")
    plt.close(fig)


if __name__ == "__main__":
    haiku = {
        x: pair_scores(
            load_prompts(f"eval/judgments/judge_haiku_text_{x}_vs_base.jsonl")
        )
        for x in (
            "a",
            "a_seed43",
            "b",
            "c",
            "c_seed43",
            "d",
            "d_seed43",
            "e",
            "e_seed43",
        )
    }
    gpt = {
        x: pair_scores(load_prompts(f"eval/judgments/judge_{x}_vs_base.jsonl"))
        for x in LABELS
    }
    ifeval = {
        x: {
            r["key"]: float(r["prompt_level_strict_acc"])
            for r in load_prompts(f"eval/ifeval/ifeval_{x}.jsonl")
        }
        for x in ("base", *LABELS)
    }
    seeds = {"seed 42": BLUE, "seed 43": ORANGE}

    rows = []
    for x, label in LABELS.items():
        rows.append(estimate(label, list(haiku[x].values()), "seed 42"))
        if f"{x}_seed43" in haiku:
            rows.append(estimate(label, list(haiku[f"{x}_seed43"].values()), "seed 43"))
    draw(
        "win_rate",
        "Win rate against the base model",
        "Win rate, judged by Haiku on 200 heldout prompts, with 95% interval",
        rows,
        0.5,
        seeds,
        ("base model is better", "trained model is better"),
    )
    draw(
        "difference_from_a",
        "Difference in win rate from model A",
        "Win rate minus the win rate of A with the same seed, paired by prompt, with 95% interval",
        [
            estimate(LABELS["b"], difference(haiku["b"], haiku["a"]), "seed 42"),
            estimate(LABELS["c"], difference(haiku["c"], haiku["a"]), "seed 42"),
            estimate(
                LABELS["c"],
                difference(haiku["c_seed43"], haiku["a_seed43"]),
                "seed 43",
            ),
            estimate(LABELS["d"], difference(haiku["d"], haiku["a"]), "seed 42"),
            estimate(
                LABELS["d"],
                difference(haiku["d_seed43"], haiku["a_seed43"]),
                "seed 43",
            ),
            estimate(LABELS["e"], difference(haiku["e"], haiku["a"]), "seed 42"),
            estimate(
                LABELS["e"],
                difference(haiku["e_seed43"], haiku["a_seed43"]),
                "seed 43",
            ),
        ],
        0,
        seeds,
        ("worse than A", "better than A"),
    )
    judges = {"Haiku (main judge)": haiku, "gpt-5.4-mini": gpt}
    draw(
        "judges",
        "The result depends on the judge",
        "Win rate against the base model, seed 42, 200 heldout prompts, with 95% interval",
        [
            estimate(label, list(scores[x].values()), judge)
            for x, label in LABELS.items()
            for judge, scores in judges.items()
        ],
        0.5,
        dict(zip(judges, (BLUE, ORANGE), strict=True)),
        ("base model is better", "trained model is better"),
    )
    draw(
        "ifeval",
        "IFEval: difference from the base model",
        "Share of prompts with all instructions followed, minus the base model (0.407), with 95% interval",
        [
            estimate(label, difference(ifeval[x], ifeval["base"]), "seed 42")
            for x, label in LABELS.items()
        ],
        0,
        {"seed 42": BLUE},
        ("worse than base", "better than base"),
    )
