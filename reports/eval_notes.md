# Evaluation notes: DPO models A–D

## Rules set before the evaluation
Written on 2026-12-15, before any judge or IFEval run on models A–D.

- Main metric: win rate against the base model from `eval/judge.py` on the 200 heldout prompts.
  The models with the highest and the lowest win rate are trained again with a second seed.
- Secondary metric: IFEval `prompt_level_strict_acc`, as the difference from the base model
  (`eval/ifeval_base.jsonl`, 0.407). It does not change which models get the second seed.
  If it contradicts the judge, this is reported here.
- A difference counts as real only if its 95% interval excludes 0.5 for the win rate, or 0 for the
  IFEval difference. In the two earlier judge runs the interval was about ±5 points, so smaller
  differences in win rate cannot be detected with 200 prompts.

## Judge: A–D against the base model
From `eval/judge.py`, run on 2026-12-15 with gpt-5.4-mini-2026-03-17. Every pair is judged in both
orders. The verdicts are in `eval/judge_<x>_vs_base.jsonl`.

| model | W&B run | win rate | 95% interval | wins / ties / losses | identical | position gap | order agreement |
|---|---|---|---|---|---|---|---|
| A | `xzoocgvk` | 0.506 | 0.449–0.564 | 72 / 59 / 69 | 6 | 0.018 | 0.722 |
| B | `poywfguh` | 0.515 | 0.459–0.573 | 71 / 64 / 65 | 5 | 0.000 | 0.708 |
| C | `ltoxqvg7` | 0.468 | 0.412–0.521 | 57 / 70 / 73 | 19 | 0.015 | 0.696 |
| D | `5l9231oy` | 0.443 | 0.385–0.502 | 65 / 47 / 88 | 4 | 0.035 | 0.770 |

- No request failed in any run.
- All four intervals include 0.5, so no model is shown to be better or worse than the base model.
  D is the closest to a real difference, and it is below the base model.
- By the rule above, B (highest) and D (lowest) are trained again with a second seed.
- The order of the models does not follow the training metrics: D had the highest
  `rewards/margins` (0.704) and has the lowest win rate. Those metrics were measured on pairs from each
  model's own sample.

## Checks made after seeing the results
One-off calculations from the saved verdicts. They were not planned in advance, so they give
hypotheses to test and do not change the conclusions above.

Differences in win rate against base between two models, paired by prompt:

| pair | difference | 95% interval |
|---|---|---|
| B − A | 0.009 | −0.054 to 0.073 |
| C − A | −0.039 | −0.101 to 0.023 |
| D − A | −0.064 | −0.129 to 0.003 |
| C − B | −0.048 | −0.113 to 0.018 |
| D − B | −0.073 | −0.138 to −0.011 |
| D − C | −0.025 | −0.095 to 0.044 |

Only D − B excludes 0. The intervals are not corrected for six comparisons, and B and D are the
highest and the lowest of the four, so this needs the second seed.

Win rate by response length in tokens, without identical responses:

| model | longer than base | pairs | not longer | pairs |
|---|---|---|---|---|
| A | 0.488 | 124 | 0.539 | 70 |
| B | 0.504 | 130 | 0.538 | 65 |
| C | 0.437 | 91 | 0.492 | 90 |
| D | 0.419 (0.347–0.490) | 149 | 0.511 (0.394–0.628) | 47 |

- The judge does not reward longer responses here: every model has a lower win rate where its response
  is longer than the base model's. For D the two intervals overlap, and its win rate does not fall
  steadily as the responses get longer.
- Truncated responses do not explain the result of D: without the 3 of them its win rate is 0.444.
- In 22 pairs that D lost in both orders, the judge often names invented details or drifting away
  from the request. Pairs that D won were not read, so this may not be specific to D.

## Learning rate control: rules set before the runs
Written on 2026-12-15, after the judge results of A–D above and before any run with another learning
rate. The control was not part of the original plan. It was added because no model, including A, is
shown to differ from the base model, so 5e-6 may be too low.
[Clean First, Align Later](https://arxiv.org/html/2509.23564v2) used 5e-5 with LoRA r 16 and beta 0.1.

- Candidates: sample A, seed 42, learning rates 5e-6 (the existing adapter `adapter-a:v0`), 2e-5 and
  5e-5. Everything else is unchanged.
- Metric: win rate against the base model from `eval/judge.py` on the 200 prompts of
  `eval/dev_prompts.jsonl`. The heldout prompts, IFEval and the training metrics are not used for
  the choice.
- A learning rate qualifies if its 95% interval is entirely above 0.5. A model whose responses fail
  the checks of `eval/generate.py` (e.g. more than 2% truncated) does not qualify.
- If at least one qualifies, the one with the highest win rate is taken; if equal, the lower one.
  - If it is 2e-5 or 5e-5, B, C and D are trained with it, and all four models are evaluated on the
    heldout prompts and IFEval. The second seed then goes to the best and the worst of these new
    models instead of the 5e-6 B and D.
  - If it is 5e-6, nothing is retrained, and B and D get the second seed as planned above.
- If none qualifies, 5e-6 is kept and B and D get the second seed. The conclusion is then that no
  effect was found for this model and this amount of data.
- The results of A–D with 5e-6 stay in this report in every case.
- With three candidates, the chance that at least one interval is above 0.5 by luck is higher than
  for one. The dev win rate of the chosen model is also biased upwards, so it is not reported as the
  result; the heldout win rate is.

## Limitations
- One seed per model, one judge and one generated response per prompt.
- 200 prompts: the intervals are about ±6 points wide, so smaller effects are not visible.
