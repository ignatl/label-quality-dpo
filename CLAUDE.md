# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## Status
Skeleton repo: no code or build/test/lint commands yet. Update this file when they are added.

## Environment
- Managed by uv; Python >= 3.13 (pinned to 3.13 in `.python-version`).
- `uv sync` — create/update `.venv` from `uv.lock`; `uv add <pkg>` — add a dependency; `uv run <cmd>` — run inside the venv.
- Dependencies: `trl`, `datasets`. Dev group: `ipykernel` (for running cells in VS Code).

## Layout
- `data/`, `train/`, `eval/`, `reports/` — top-level stage directories (currently empty, kept with `.gitkeep`).
- `.env.dist` — template for `.env` (`.env` is gitignored). Copy it to `.env` and fill in values.

## Gitignored artifacts
`.venv/`, `*.parquet`, `checkpoints/`, `wandb/` — do not commit datasets, model checkpoints, or W&B run dirs.
