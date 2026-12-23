# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## Commands
- `uv run pre-commit run --all-files` — ruff check, ruff format, mypy (config in `pyproject.toml`).
- `uv run pytest` — tests in `tests/`; `data/` is on `pythonpath`, so tests import scripts as `import check_duplicates`.
- `uv run pre-commit install` — enable the hooks on `git commit` (once per clone).
- CI (`.github/workflows/ci.yml`) runs the hooks and pytest on push to `main` and on PRs.
- Scripts in `data/` must not load datasets/models at import time — keep that inside `if __name__ == "__main__":` so tests can import them.

## Environment
- Managed by uv; Python >= 3.13 (pinned to 3.13 in `.python-version`).
- `uv sync` — create/update `.venv` from `uv.lock`; `uv add <pkg>` — add a dependency; `uv run <cmd>` — run inside the venv.
- `uv.lock` passes through the git filter `lockmirror` (`.gitattributes`): the repo stores PyPI URLs, the working copy can hold a private mirror's URLs. The filter's clean/smudge commands live only in local `.git/config`; without them git keeps the file as is.
- Dependencies: `trl`, `datasets`. Dev group: `ipykernel` (for running cells in VS Code), `ruff`, `mypy`, `pytest`, `pre-commit`.

## Layout
- `data/`, `train/`, `eval/`, `reports/` — top-level stage directories (currently empty, kept with `.gitkeep`).
- `eval/` holds only scripts; their data is in `eval/prompts/`, `eval/generations/`, `eval/judgments/`, `eval/ifeval/`, `eval/blind/`. File names stay as written by the scripts: W&B artifact names come from them.
- `demo/app.py` — Gradio page comparing the base model and adapters A, C, E served by `vllm serve`; `--fake` runs it without a server.
- `.env.dist` — template for `.env` (`.env` is gitignored). Copy it to `.env` and fill in values.

## Gitignored artifacts
`.venv/`, `*.parquet`, `checkpoints/`, `wandb/` — do not commit datasets, model checkpoints, or W&B run dirs.
