# label-quality-dpo

How does the quality of preference labels affect DPO? I trained `Qwen/Qwen2.5-1.5B-Instruct` with LoRA DPO on five
samples of [HelpSteer3](https://huggingface.co/datasets/nvidia/HelpSteer3) (preference config) that differ only in how
the pairs were selected, and compared the models with the base model.

Short answer for this model and this amount of data: flipping 30% of the labels made the model worse than training on
all pairs. Neither filter (annotator agreement, an LLM judge, a vote of three reward models) gave a better model than
training on all pairs without a filter.

## Samples
All samples have 8000 pairs, with the same number of pairs per domain (general 4022, code 1646, multilingual 1261,
stem 1071). They are taken from one pool of 18631 pairs of the HelpSteer3 train split, after removing duplicates,
ties and pairs longer than 2048 tokens.

| sample | pairs |
|---|---|
| A | any pairs |
| B | all annotators gave the same score |
| C | the pairs of A, with chosen and rejected swapped in 2400 random ones (30%) |
| D | the LLM judge (`claude-haiku-5-5`) picks the annotators' response in both orders |
| E | at most one of three reward models (GRM-Llama3.2-3B, Tulu 3 8B RM, Skywork-Reward-Llama-3.1-8B-v0.2) prefers the rejected response |

Details and checks: [reports/data_notes.md](reports/data_notes.md).

## Method
- Training: DPO with LoRA (r 16, alpha 32, all linear layers), beta 0.1, learning rate 5e-6, 1 epoch, 500 steps.
  Seeds 42 and 43 for A, C, D and E, seed 42 for B. See [reports/training_notes.md](reports/training_notes.md).
- Main metric: win rate against the base model on 200 heldout HelpSteer3 validation prompts that do not occur in train.
  Each pair is judged in both orders, a tie counts as 0.5. The judge is `claude-haiku-5-5`.
- Second judge: gpt-5.4-mini. It failed the check against human labels (below), so it is reported but does not
  decide anything.
- Secondary metric: IFEval `prompt_level_strict_acc` (541 prompts), as the difference from the base model.
- All intervals are 95% bootstrap intervals over prompts. A difference counts only if its interval excludes 0.5 for a
  win rate or 0 for a difference.
- The rules for each step were written in [reports/eval_notes.md](reports/eval_notes.md) before the runs they apply to.
  Where a rule was changed after seeing some numbers, the report says what was known at that point.

### Checks of the judges
On 712 HelpSteer3 validation pairs with human labels:

| judge | agreement with annotators | chosen longer minus not longer |
|---|---|---|
| Haiku, plain text output (final) | 0.777 (0.749–0.805) | 0.054 (−0.003 to 0.111) |
| gpt-5.4-mini | 0.773 (0.745–0.800) | −0.068 (−0.123 to −0.013) |

gpt-5.4-mini agrees less often with the annotators where the chosen response is longer, which fails the second
condition. The trained models write longer responses than the base model, so its win rates for them may be too low.
Haiku also judged `Qwen2.5-1.5B-Instruct` against `Qwen2.5-0.5B-Instruct`: 0.823 (0.775–0.866).

## Results
Win rate against the base model, 200 heldout prompts:

| model | seed | Haiku | gpt-5.4-mini |
|---|---|---|---|
| A: all pairs | 42 | 0.599 (0.540–0.657) | 0.506 (0.449–0.564) |
| A | 43 | 0.589 (0.531–0.647) | |
| B: annotators agree | 42 | 0.540 (0.481–0.599) | 0.515 (0.459–0.573) |
| C: 30% flipped | 42 | 0.530 (0.475–0.584) | 0.468 (0.412–0.521) |
| C | 43 | 0.496 (0.441–0.552) | |
| D: LLM judge filter | 42 | 0.579 (0.520–0.637) | 0.443 (0.385–0.502) |
| D | 43 | 0.571 (0.511–0.630) | 0.495 (0.435–0.554) |
| E: reward model vote | 42 | 0.582 (0.520–0.642) | 0.497 (0.440–0.555) |
| E | 43 | 0.603 (0.545–0.662) | 0.521 (0.460–0.583) |

![Win rate against the base model](reports/figures/win_rate.png)

Differences from A, judged by Haiku, paired by prompt:

| pair | seed | difference | 95% interval |
|---|---|---|---|
| B − A | 42 | −0.059 | −0.122 to 0.006 |
| C − A | 42 | −0.069 | −0.137 to −0.003 |
| C − A | 43 | −0.090 | −0.160 to −0.023 |
| D − A | 42 | −0.020 | −0.085 to 0.046 |
| E − A | mean of both | −0.002 | −0.049 to 0.045 |

![Difference in win rate from A](reports/figures/difference_from_a.png)

IFEval, difference from the base model (0.407), seed 42: A 0.015, B 0.007, C 0.002, D 0.024, E 0.018. All intervals
include 0.

![IFEval](reports/figures/ifeval.png)

What the numbers show:

- Judged by Haiku, A, D and E are better than the base model with both seeds. B and C are not shown to differ from it.
- C is worse than A with both seeds. With seed 42 the upper bound is close to 0 (−0.0025).
- No difference between A, B, D and E is shown. E − D is 0.016 (−0.031 to 0.063) by Haiku and 0.041 (−0.002 to 0.084)
  by gpt-5.4-mini, mean of both seeds.
- The pairs of D were selected by Haiku, which is also the main judge, so the result of D may be too high. E was
  selected without Haiku.
- Judged by gpt-5.4-mini, no model is shown to differ from the base model.
- IFEval does not show a difference for any model.

![The result depends on the judge](reports/figures/judges.png)

Example responses: [reports/examples.md](reports/examples.md).

## Models and data on Hugging Face
- Samples A–E, one config per sample:
  [ignatlevagin/label-quality-dpo-samples](https://huggingface.co/datasets/ignatlevagin/label-quality-dpo-samples).
- LoRA adapters, one repo per sample and seed, named `label-quality-dpo-qwen2.5-1.5b-<sample>-seed<seed>`:
  [A, seed 42](https://huggingface.co/ignatlevagin/label-quality-dpo-qwen2.5-1.5b-a-seed42),
  [A, seed 43](https://huggingface.co/ignatlevagin/label-quality-dpo-qwen2.5-1.5b-a-seed43),
  [B, seed 42](https://huggingface.co/ignatlevagin/label-quality-dpo-qwen2.5-1.5b-b-seed42),
  [C, seed 42](https://huggingface.co/ignatlevagin/label-quality-dpo-qwen2.5-1.5b-c-seed42),
  [C, seed 43](https://huggingface.co/ignatlevagin/label-quality-dpo-qwen2.5-1.5b-c-seed43),
  [D, seed 42](https://huggingface.co/ignatlevagin/label-quality-dpo-qwen2.5-1.5b-d-seed42),
  [D, seed 43](https://huggingface.co/ignatlevagin/label-quality-dpo-qwen2.5-1.5b-d-seed43),
  [E, seed 42](https://huggingface.co/ignatlevagin/label-quality-dpo-qwen2.5-1.5b-e-seed42),
  [E, seed 43](https://huggingface.co/ignatlevagin/label-quality-dpo-qwen2.5-1.5b-e-seed43).
- Uploaded with `train/publish_hf.py` from the W&B artifacts. The adapter of C is a control trained on 30% flipped
  labels.

## Demo
`demo/app.py` is a Gradio page that shows the responses of two models to one prompt side by side. The models are the
base model and the adapters A, C and E (seed 42), served by one `vllm serve` process. On a machine with a GPU and the
`gpu` extra installed:

    uv run vllm serve Qwen/Qwen2.5-1.5B-Instruct --seed 42 --max-model-len 12288 \
        --enable-lora --max-loras 3 --max-lora-rank 16 \
        --lora-modules a=ignatlevagin/label-quality-dpo-qwen2.5-1.5b-a-seed42 \
            c=ignatlevagin/label-quality-dpo-qwen2.5-1.5b-c-seed42 \
            e=ignatlevagin/label-quality-dpo-qwen2.5-1.5b-e-seed42
    uv run python demo/app.py

The page listens on `127.0.0.1:7860`. On a remote machine, forward the port over SSH:
`ssh -L 7860:localhost:7860 <host>`. Sampling is the same as in the evaluation, except `max_tokens` (2048).

![Demo: A and C on one prompt](reports/figures/demo.png)

A and C on the heldout prompt `heldout_195`. C refuses and calls the question political. In the evaluation C refused
this prompt with both seeds, and A answered it with both seeds. Whether the details in the response of A match the real
program was not checked.

## Related work
- [Clean First, Align Later](https://arxiv.org/html/2509.23564v2) (Yeh et al., 2025) compares 13 cleaning methods for
  DPO on four datasets, including HelpSteer2, with Llama3-8B. On HelpSteer2, removing pairs that a majority of six
  reward models reject gave the best model, and filtering with GPT-4o as a single judge gave a model worse than no
  cleaning. Sample E follows their vote idea. Here the vote did not give a better model than A.
- [Impact of Preference Noise on the Alignment Performance of Generative Language Models](https://arxiv.org/html/2404.09824v1)
  (Gao et al., 2024) flips labels synthetically, relative to a gold reward model, on TL;DR and Anthropic-Helpful with
  T5-Large. Win rate falls as noise grows, and filtering by the confidence of the gold reward model helped for some
  noise types. Sample C is a single point of this kind (random flips, 30%).
- [When Data is the Algorithm](https://arxiv.org/html/2511.10985v2) (Djuhera et al., 2025) finds that 20–30% of pairs
  in several open preference datasets, HelpSteer among them, have the order that a reward model disagrees with, and
  builds a curated mixture from several filters.

What this project does differently:

- Sample B filters by the agreement of the human annotators of each pair, which HelpSteer3 publishes. The papers
  above filter with models.
- All samples have the same size, so a filter cannot win or lose by keeping more or fewer pairs.
- The rules for each decision were written down before the runs they apply to (see
  [reports/eval_notes.md](reports/eval_notes.md)).
- Every result has a 95% interval, and differences between models are paired by prompt.

## Limitations
- One model size (1.5B), one learning rate (5e-6 kept after a check against 2e-5), 500 steps.
- Two seeds at most, one for B, and one response per prompt.
- 200 prompts: the intervals are about ±6 points wide, so smaller effects are not visible.
- The two judges disagree on A, D and E.
- B differs from A not only in agreement: it has more strong and more weak preferences. Without ties, HelpSteer3
  annotators never disagree on which response is better, only on how much.
- D and E have more pairs where the chosen response is longer (63.0% and 62.6% against 58.3% in A), and their models
  write longer responses.
- The heldout prompts have no match in train, so they are not a random part of validation. The win rates compare the
  models with each other and are not a quality measure on HelpSteer3 overall.

More in [reports/eval_notes.md](reports/eval_notes.md#limitations) and
[reports/data_notes.md](reports/data_notes.md#limitations).

## Setup
Requires [uv](https://docs.astral.sh/uv/) and Python 3.13 (pinned in `.python-version`).

    uv sync                # create .venv from uv.lock (includes dev group: ipykernel)
    cp .env.dist .env      # then fill in the values

Run scripts inside the venv with `uv run <cmd>`. Add dependencies with `uv add <pkg>`.

## Layout
- `data/` — dataset preparation
- `train/` — training
- `eval/` — evaluation scripts; their data in `eval/prompts/`, `eval/generations/`, `eval/judgments/`, `eval/ifeval/`
  and `eval/blind/`
- `reports/` — results and reports

## Not committed
`.env`, `.venv/`, `*.parquet`, `checkpoints/`, `wandb/`.
