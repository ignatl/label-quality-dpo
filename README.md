# label-quality-dpo

DPO experiments with `trl` and `datasets`.

## Setup
Requires [uv](https://docs.astral.sh/uv/) and Python 3.13 (pinned in `.python-version`).

    uv sync                # create .venv from uv.lock (includes dev group: ipykernel)
    cp .env.dist .env      # then fill in the values

Run scripts inside the venv with `uv run <cmd>`. Add dependencies with `uv add <pkg>`.

## Layout
- `data/` — dataset preparation
- `train/` — training
- `eval/` — evaluation
- `reports/` — results and reports

## Not committed
`.env`, `.venv/`, `*.parquet`, `checkpoints/`, `wandb/`.
