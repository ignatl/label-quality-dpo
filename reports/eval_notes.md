# Evaluation notes: DPO models A–E

## Rules set before the evaluation
Written on 2026-12-15, before any judge or IFEval run on models A–D.

- Main metric: win rate against the base model from `eval/judge.py` on the 200 heldout prompts.
  The models with the highest and the lowest win rate are trained again with a second seed.
- Secondary metric: IFEval `prompt_level_strict_acc`, as the difference from the base model
  (`eval/ifeval/ifeval_base.jsonl`, 0.407). It does not change which models get the second seed.
  If it contradicts the judge, this is reported here.
- A difference counts as real only if its 95% interval excludes 0.5 for the win rate, or 0 for the
  IFEval difference. In the two earlier judge runs the interval was about ±5 points, so smaller
  differences in win rate cannot be detected with 200 prompts.

## Judge: A–D against the base model
From `eval/judge.py`, run on 2026-12-15 with gpt-5.4-mini-2026-03-17. Every pair is judged in both
orders. The verdicts are in `eval/judgments/judge_<x>_vs_base.jsonl`.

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
**Replaced on 2026-12-15 by a shorter control with another judge, see "Short learning rate control" below.**

Written on 2026-12-15, after the judge results of A–D above and before any run with another learning
rate. The control was not part of the original plan. It was added because no model, including A, is
shown to differ from the base model, so 5e-6 may be too low.
[Clean First, Align Later](https://arxiv.org/html/2509.23564v2) used 5e-5 with LoRA r 16 and beta 0.1.

- Candidates: sample A, seed 42, learning rates 5e-6 (the existing adapter `adapter-a:v0`), 2e-5 and
  5e-5. Everything else is unchanged.
- Metric: win rate against the base model from `eval/judge.py` on the 200 prompts of
  `eval/prompts/dev_prompts.jsonl`. The heldout prompts, IFEval and the training metrics are not used for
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

## Judge check against human labels: rules set before the run
Written on 2026-12-15, after the judge results of A–D and before judging any human-labeled pair. The
check was not part of the original plan. The judge was only tested on 1.5B against 0.5B, which is a
large quality gap, so it is unknown how well it agrees with the HelpSteer3 annotators.

- Data: HelpSteer3 validation pairs whose prompt does not occur in train, without ties and repeated
  prompts. `eval/judge_human_check.py` builds them.
- `eval/judge.py` is run unchanged: the candidate is the response chosen by the annotators, the
  baseline is the rejected one. The win rate is the agreement with the annotators.
- The judge passes if both hold:
  - the agreement is at least 0.70. The threshold is a judgment call, somewhat below the 0.760 of
    `claude-haiku-5-5` with the same prompt on the training pool (`data_notes.md`);
  - the agreement on pairs where the chosen response is longer is not significantly lower than on the
    other pairs, i.e. the 95% interval of the difference is not entirely below 0.
- If it passes, the learning rate control goes ahead as planned. If it fails, the control does not
  start until another judge is chosen, and A–D and 1.5B against 0.5B are judged again with it.

### Result: the judge fails
W&B run `48zolo94`, 712 pairs, 1 failed (token limit). Verdicts in `eval/judgments/judge_human.jsonl`.
Agreement is the mean score of the annotators' choice; a tie counts as 0.5.

| pairs | agreement | 95% interval | count |
|---|---|---|---|
| all | 0.773 | 0.745–0.800 | 711 |
| chosen longer | 0.745 | 0.706–0.782 | 410 |
| chosen not longer | 0.812 | 0.772–0.850 | 301 |
| code | 0.798 | 0.736–0.856 | 146 |
| general | 0.740 | 0.699–0.780 | 355 |
| multilingual | 0.871 | 0.815–0.922 | 116 |
| stem | 0.739 | 0.660–0.819 | 94 |
| strength 1 | 0.678 | 0.623–0.731 | 223 |
| strength 2 | 0.786 | 0.746–0.825 | 346 |
| strength 3 | 0.891 | 0.842–0.933 | 142 |

- First condition met: 0.773 is above 0.70. Position gap −0.016, order agreement 0.868.
- Second condition not met: chosen longer minus not longer is −0.068 (−0.123 to −0.013).

Checks made after seeing this result:

- The annotators prefer the longer response in 57.7% of the pairs, the judge in 51.0%.
- The difference stays about the same within groups of equal strength (weighted −0.063) and within
  domains (weighted −0.072). It is largest in general: −0.132 (−0.210 to −0.053).
- `claude-haiku-5-5` with the same prompt does not have this bias on the training pool: 0.790 where
  chosen is longer, 0.717 otherwise. It prefers the longer response in 58.3% of the pairs, the
  annotators in 59.3%. These are other pairs than the 712 above.
- A, B and D write longer responses than the base model, D the most, so their win rates above may be
  too low. How much is unknown: the bias was measured on HelpSteer3 responses, not on theirs.

## Replacement judge: rules set before the run
Written on 2026-12-15, after the result above and before Haiku judged any of the 712 pairs or any
response of A–D.

- Candidate: `claude-haiku-5-5`, effort low, with the same prompt, as in `data/judge_pairs.py`.
- It is checked on the same 712 pairs with the same two conditions.
- If it passes, it judges 1.5B against 0.5B and A–D against the base model. The check on 1.5B against
  0.5B is passed if the 95% interval is entirely above 0.5.
- If both checks are passed, Haiku is the main judge. Its win rates decide which models get the
  second seed, and it is used for the learning rate control. The gpt-5.4-mini results stay in this report.
- Haiku selected the pairs of sample D, so it may favor model D. For D both judges are reported. The
  learning rate control uses only sample A and is not affected.

### Result: Haiku passes both checks
Human-labeled pairs: W&B run `pk47s9lw`, 712 pairs, 1 failed (refusal). Verdicts in
`eval/judgments/judge_haiku_human.jsonl`.

| | gpt-5.4-mini | Haiku |
|---|---|---|
| agreement, all pairs | 0.773 (0.745–0.800) | 0.768 (0.741–0.795) |
| chosen longer | 0.745 | 0.794 |
| chosen not longer | 0.812 | 0.733 |
| difference | −0.068 (−0.123 to −0.013) | 0.061 (0.006 to 0.116) |
| prefers the longer response (annotators: 57.7%) | 51.0% | 57.1% |
| position gap | −0.016 | 0.056 |

- Haiku is not more accurate than gpt-5.4-mini. It differs in how often it prefers the longer response,
  which is close to the annotators.
- The difference by length is now significant in the other direction. The rule set before the run did
  not cover this case.
- 1.5B against 0.5B: 0.787 (0.739–0.834), run `w03m764u`, position gap 0.100.

### A–D against the base model, judged by Haiku
Verdicts in `eval/judgments/judge_haiku_<x>_vs_base.jsonl`. No request failed.

| model | W&B run | win rate | 95% interval | wins / ties / losses | position gap | order agreement | gpt-5.4-mini win rate |
|---|---|---|---|---|---|---|---|
| A | `gflk374e` | 0.594 | 0.539–0.647 | 95 / 46 / 59 | 0.092 | 0.686 | 0.506 |
| B | `0wn5nnhp` | 0.537 | 0.482–0.593 | 85 / 45 / 70 | 0.105 | 0.687 | 0.515 |
| C | `10ewosm0` | 0.525 | 0.471–0.579 | 73 / 61 / 66 | 0.045 | 0.669 | 0.468 |
| D | `8rf77j2c` | 0.569 | 0.515–0.623 | 84 / 57 / 59 | 0.188 | 0.638 | 0.443 |

- A and D are better than the base model by the rule of this report. B and C are not shown to differ.
- D was trained on pairs selected by Haiku, so its result may be too high. gpt-5.4-mini gives 0.443.
- The result depends on the judge: with gpt-5.4-mini no model differs from the base model.
- A has the highest win rate and C the lowest, so by the rule above these two get the second seed,
  instead of B and D.
- The learning rate control was added because A did not differ from the base model. With Haiku it does.

Differences between two models, paired by prompt, not corrected for six comparisons:

| pair | difference | 95% interval |
|---|---|---|
| B − A | −0.056 | −0.115 to 0.000 |
| C − A | −0.069 | −0.128 to −0.011 |
| D − A | −0.025 | −0.083 to 0.031 |
| C − B | −0.013 | −0.076 to 0.052 |
| D − B | 0.031 | −0.030 to 0.091 |
| D − C | 0.044 | −0.016 to 0.102 |

Check made after seeing the results, win rate by response length in tokens without identical responses:
A 0.625 where its response is longer than base and 0.546 otherwise, B 0.550 and 0.515, C 0.541 and
0.514, D 0.559 and 0.606.

## Changes after the new judge
Written on 2026-12-15, after the Haiku results of A–D and before any run with a second seed.

- The learning rate control is cancelled. Its reason was that A did not differ from the base model;
  judged by Haiku, A is better. The learning rate stays 5e-6.
- When the control was cancelled, the run of A with 2e-5 had already finished (`gn1xjxvb`, adapter
  `adapter-a-lr2e-05-seed42:v0`). The run with 5e-5 (`ojtagyo9`) was stopped before its first step.
  No responses were generated with the 2e-5 adapter, so there is no judge result for it.
- Training metrics of the two runs of A, mean over the last 50 steps. The pairs and the seed are the
  same, so the numbers can be compared. They do not show whether the responses are better.

  | learning rate | loss | rewards/accuracies | rewards/margins |
  |---|---|---|---|
  | 5e-6 | 0.648 | 0.623 | 0.189 |
  | 2e-5 | 0.606 | 0.662 | 0.453 |

- The second seed goes to A (highest win rate) and C (lowest) instead of B and D. The seed is 43,
  everything else is unchanged.
- The new models are judged by Haiku against the base model on the same 200 heldout prompts. Both
  seeds are reported.
- IFEval for A–D stays the secondary metric, as planned.

## Short learning rate control: rules set before the runs
Written on 2026-12-15, after the section above and before any response was generated with the 2e-5
adapter. It replaces the cancellation above. The 2e-5 adapter already exists, so the check needs no
training, and it has to come before the second seed: if 2e-5 is better, the second seed with 5e-6 is
not needed.

Already known when this was written: the training metrics of both runs of A, and the Haiku win rate of
A with 5e-6 on the heldout prompts (0.594).

- Candidates: sample A, seed 42, learning rates 5e-6 (`adapter-a:v0`) and 2e-5
  (`adapter-a-lr2e-05-seed42:v0`). 5e-5 is not trained.
- Metric: win rate against the base model on the 200 prompts of `eval/prompts/dev_prompts.jsonl`, judged by
  Haiku. The heldout prompts, IFEval and the training metrics are not used for the choice.
- A learning rate qualifies if its 95% interval is entirely above 0.5 and its responses pass the checks
  of `eval/generate.py`.
- If at least one qualifies, the one with the highest win rate is taken; if equal, 5e-6.
  - If it is 2e-5, B, C and D are trained with it, and all four models are evaluated on the heldout
    prompts and IFEval. The second seed (43) goes to the best and the worst of these models.
  - If it is 5e-6, nothing is retrained, and A and C get the second seed (43).
- If none qualifies, 5e-6 is kept, and A and C get the second seed (43).
- The choice does not require a significant difference between the two learning rates. The difference,
  paired by prompt, is reported with its 95% interval.
- The results of A–D with 5e-6 stay in this report in every case. The dev win rate of the chosen
  learning rate is biased upwards, so it is not reported as the result; the heldout win rate is.

### Result: no learning rate qualifies, 5e-6 is kept
Run on 2026-12-15. Verdicts in `eval/judgments/judge_haiku_dev_a_vs_base.jsonl` and
`eval/judgments/judge_haiku_dev_a_lr2e-05_vs_base.jsonl`. No request failed.

| learning rate | W&B run | win rate | 95% interval | wins / ties / losses | identical | position gap | order agreement |
|---|---|---|---|---|---|---|---|
| 5e-6 | `rk337d5y` | 0.524 | 0.466–0.580 | 83 / 48 / 69 | 10 | 0.062 | 0.711 |
| 2e-5 | `lpu70mur` | 0.555 | 0.499–0.611 | 89 / 44 / 67 | 2 | 0.095 | 0.682 |

Responses, 200 per model. All three files pass the checks of `eval/generate.py`:

| model | W&B run | truncated | median tokens | mean tokens | longer than base |
|---|---|---|---|---|---|
| base | `hqhmizyo` | 0 | 317 | 368 | |
| A, 5e-6 | `i81nzt40` | 0 | 379 | 420 | 124 |
| A, 2e-5 | `61w1fmzz` | 0 | 448.5 | 491 | 145 |

- Both intervals include 0.5, so neither learning rate qualifies. For 2e-5 it is a near miss: the lower
  bound is 0.49875.
- The difference 2e-5 minus 5e-6, paired by prompt, is 0.031 (−0.033 to 0.095). It is not shown that
  one learning rate is better than the other.
- By the rule, 5e-6 is kept, nothing is retrained, and A and C get the second seed (43).
- A with 5e-6 is better than the base model on the heldout prompts (0.594, 0.539–0.647), but this is not
  shown on the dev prompts.

## Second seed for A and C
Run on 2026-12-15 by the rules in "Changes after the new judge". Training is the same as for seed 42
except for the seed: same sample files, DPO and LoRA config, learning rate 5e-6. The judge is Haiku,
on the 200 heldout prompts. Verdicts in `eval/judgments/judge_haiku_<x>_seed43_vs_base.jsonl`.

W&B runs for seed 43: training `ppica7ps` (A) and `pamlvha5` (C), responses `u2vrpru7` (A) and
`yaknphoh` (C). No response is truncated.

| model | seed | W&B run | win rate | 95% interval | wins / ties / losses | failed | position gap | order agreement |
|---|---|---|---|---|---|---|---|---|
| A | 42 | `gflk374e` | 0.594 | 0.539–0.647 | 95 / 46 / 59 | 0 | 0.092 | 0.686 |
| A | 43 | `4uj5f015` | 0.574 | 0.521–0.627 | 91 / 49 / 59 | 1 | 0.103 | 0.635 |
| C | 42 | `10ewosm0` | 0.525 | 0.471–0.579 | 73 / 61 / 66 | 0 | 0.045 | 0.669 |
| C | 43 | `9v7yc5ef` | 0.492 | 0.443–0.544 | 64 / 65 / 71 | 0 | 0.120 | 0.607 |

- A is better than the base model with both seeds. C is not shown to differ from it with either seed.
- The failed pair is `heldout_019` in one order (token limit of the judge).

Differences paired by prompt, on the 199 prompts with a verdict for all four models:

| pair | difference | 95% interval |
|---|---|---|
| C − A, seed 42 | −0.074 | −0.132 to −0.018 |
| C − A, seed 43 | −0.084 | −0.141 to −0.026 |
| A, seed 43 − seed 42 | −0.023 | −0.079 to 0.034 |
| C, seed 43 − seed 42 | −0.033 | −0.087 to 0.023 |

- C is worse than A with both seeds. A and C were picked as the highest and the lowest of four models
  with seed 42, so that difference may be too large. The difference with seed 43 does not have this problem.
- For neither model is a difference between the seeds shown.

Mean over both seeds, not planned before the run, on the same 199 prompts: A 0.585 (0.540–0.631),
C 0.506 (0.462–0.551), C − A −0.079 (−0.124 to −0.035). The prompts are resampled, the seeds are not, so
the intervals do not include the variation between seeds.

## IFEval: A–D against the base model
Run on 2026-12-15 with `eval/ifeval.py`, seed 42 models, 541 prompts. Results in `eval/ifeval/ifeval_<x>.jsonl`.
The metric is `prompt_level_strict_acc`. The interval of the difference is a bootstrap paired by prompt.

| model | W&B run | score | difference from base | 95% interval |
|---|---|---|---|---|
| base | | 0.407 | | |
| A | `7qb2ns8n` | 0.421 | 0.015 | −0.017 to 0.044 |
| B | `31cypfac` | 0.414 | 0.007 | −0.022 to 0.037 |
| C | `0kl8pjzy` | 0.409 | 0.002 | −0.024 to 0.026 |
| D | `amqhl9tv` | 0.431 | 0.024 | −0.009 to 0.057 |

- All intervals include 0, so no model is shown to differ from the base model. This does not contradict
  the judge.
- The score of D is computed from its result file: the summary of its W&B run is empty.

## Judge fix: rules set before the runs
Written on 2026-12-16, before any request to Haiku with the new output format. The reason is the defect
described in Limitations: some of Haiku's explanations break off, and the verdict is given without the full
explanation.

Already known when this was written:

- all results above, including the near miss of 2e-5 on the dev prompts (lower bound 0.49875);
- the results without the pairs where an explanation breaks off, see Limitations. C − A with seed 42 is then no
  longer shown.

What changes:

- Haiku writes plain text instead of JSON. The last line is the verdict: `Verdict: 1`, `Verdict: 2` or
  `Verdict: tie`. One sentence about this format is added to the system prompt. A response without a verdict or
  without an explanation counts as failed.
- The model, the effort, the criteria, the rest of the prompt, the prompts of the comparisons and the responses of
  the models stay the same.
- Explanations that break off are counted in every run. Their verdicts are not removed.

Pilot:

- 200 pairs of the training pool, only to check the format. The format can be changed after the pilot, but not
  after the check below has started. The agreement with the annotators on these pairs is not used for any decision.

Check of the judge, with the same conditions as before:

- On the 712 human-labeled pairs the agreement is at least 0.70, and on pairs where the chosen response is longer
  it is not significantly lower than on the other pairs, i.e. the 95% interval of the difference is not entirely
  below 0.
- For 1.5B against 0.5B the 95% interval of the win rate is entirely above 0.5.
- If any of these conditions is not met, the work stops and the other comparisons are not run.
- If all are met, the new win rates are the final ones, whatever they are. The old ones stay in this report. Old
  and new verdicts are not mixed in one comparison.

Learning rate:

- The choice is made again by the rule of "Short learning rate control", with new verdicts on the same dev
  responses. A learning rate qualifies if its 95% interval is entirely above 0.5. Among those that qualify, the one
  with the highest win rate is taken; if equal, 5e-6. If none qualifies, 5e-6 is kept.
- The decision is written here before the new judge sees any heldout response of A–D.
- If it is 5e-6, nothing is retrained. The second seed stays with A and C, even if the new judge gives the highest
  and the lowest win rate to other models.
- If it is 2e-5, B, C and D are trained with it, and all four models are evaluated on the heldout prompts and
  IFEval. Then the best and the worst of these four models by heldout win rate get the second seed (43).
- The models trained with 5e-6 (A–D with seed 42, A and C with seed 43) are judged again on the heldout prompts in
  both cases.

### Result: learning rate
Run on 2026-12-16. The judge with the plain text output passes the check: agreement 0.777 (0.749–0.805) on the 712
human-labeled pairs, 2 failed, longer minus not longer 0.054 (−0.003 to 0.111), W&B run `gna393d9`; 1.5B against
0.5B 0.823 (0.775–0.866), W&B run `xmqjtde8`.

Dev prompts, verdicts in `eval/judgments/judge_haiku_text_dev_a_vs_base.jsonl` and
`eval/judgments/judge_haiku_text_dev_a_lr2e-05_vs_base.jsonl`. No request failed.

| learning rate | W&B run | win rate | 95% interval | wins / ties / losses | identical | position gap | order agreement |
|---|---|---|---|---|---|---|---|
| 5e-6 | `rizylaub` | 0.524 | 0.464–0.583 | 81 / 48 / 71 | 10 | 0.092 | 0.789 |
| 2e-5 | `xb03zpwa` | 0.537 | 0.477–0.598 | 87 / 42 / 71 | 2 | 0.100 | 0.783 |

- Both intervals include 0.5, so neither learning rate qualifies and 5e-6 is kept.
- The difference 2e-5 minus 5e-6, paired by prompt, is 0.014 (−0.058 to 0.087). It is not shown that one learning
  rate is better than the other.
- By the rules above, nothing is retrained and the second seed stays with A and C. The models trained with 5e-6 are
  judged again on the heldout prompts.

### Result: A–D on the heldout prompts
Run on 2026-12-16 with the plain text output of Haiku. The responses are the same as before. Verdicts in
`eval/judgments/judge_haiku_text_<x>_vs_base.jsonl` and `eval/judgments/judge_haiku_text_<x>_seed43_vs_base.jsonl`. The last column is the
win rate from the earlier Haiku runs with JSON output.

| model | seed | W&B run | win rate | 95% interval | wins / ties / losses | identical | failed | position gap | order agreement | old win rate |
|---|---|---|---|---|---|---|---|---|---|---|
| A | 42 | `cpy6w3uw` | 0.599 | 0.540–0.657 | 97 / 44 / 58 | 6 | 1 | 0.098 | 0.808 | 0.594 |
| B | 42 | `ohqpy3ym` | 0.540 | 0.481–0.599 | 85 / 45 / 69 | 5 | 1 | 0.050 | 0.784 | 0.537 |
| C | 42 | `ll89r403` | 0.530 | 0.475–0.584 | 75 / 65 / 59 | 19 | 1 | 0.116 | 0.689 | 0.525 |
| D | 42 | `c1mund40` | 0.579 | 0.520–0.637 | 92 / 46 / 61 | 4 | 1 | 0.093 | 0.779 | 0.569 |
| A | 43 | `x0wqyxr4` | 0.589 | 0.531–0.647 | 93 / 51 / 55 | 7 | 1 | 0.118 | 0.755 | 0.574 |
| C | 43 | `uw93x5lz` | 0.496 | 0.441–0.552 | 68 / 63 / 69 | 17 | 0 | 0.098 | 0.760 | 0.492 |

- The failed pair is `heldout_102` in all five runs, each time in one order (refusal of the judge).
- 17 of 2279 explanations are flagged as breaking off (0.7%; 89 of 2283 in the earlier runs). All 17 were read and none
  of them breaks off: the text is complete and ends with a repeated verdict line, which matches the final verdict.

Differences paired by prompt, seed 42, on the 199 prompts with a verdict for all four models. The intervals are not
corrected for six comparisons:

| pair | difference | 95% interval |
|---|---|---|
| B − A | −0.059 | −0.122 to 0.006 |
| C − A | −0.069 | −0.137 to −0.003 |
| D − A | −0.020 | −0.085 to 0.046 |
| C − B | −0.010 | −0.083 to 0.062 |
| D − B | 0.039 | −0.028 to 0.106 |
| D − C | 0.049 | −0.015 to 0.113 |

Two seeds, on the 199 prompts with a verdict in all four runs of A and C (the same prompts as above):

| pair | difference | 95% interval |
|---|---|---|
| C − A, seed 42 | −0.069 | −0.137 to −0.003 |
| C − A, seed 43 | −0.090 | −0.160 to −0.023 |
| A, seed 43 − seed 42 | −0.010 | −0.069 to 0.050 |
| C, seed 43 − seed 42 | −0.031 | −0.089 to 0.026 |

Mean over both seeds on the same prompts: A 0.594 (0.545–0.644), C 0.514 (0.467–0.561), C − A −0.080 (−0.135 to
−0.023). The prompts are resampled, the seeds are not, so the intervals do not include the variation between seeds.

- A is better than the base model with both seeds. D is better with its only seed, 42. B (seed 42) and C (both seeds)
  are not shown to differ from it.
- C is worse than A with both seeds. With seed 42 the upper bound is close to 0 (−0.0025). No other difference between
  two models is shown, and neither is a difference between the seeds of A or of C.
- No conclusion changed compared with the earlier Haiku runs.
- The pairs of sample D were selected with the verdicts of the earlier Haiku judge, so the result of D may be too high.
  gpt-5.4-mini gives 0.443 for D.

## Blind check of the judges by hand
Run on 2026-12-19 with `eval/blind_check.py`. The check was not part of the rules above. Its design was fixed before
any pair was rated.

- One rater, the author. The pairs are A (seed 42) against the base model on the heldout prompts, without the seven
  prompts of [examples.md](examples.md) (the models are named there), identical responses, pairs longer than 8000
  characters and multilingual prompts other than English and Russian.
- The pairs are split into three groups by the two judges: they prefer different models, one of them has no
  preference, both prefer the same model. Pairs where neither judge has a preference are left out. 10 pairs were drawn
  from each group (the first group has only 10), 30 in total. The sheet shows no model names, prompt ids or groups;
  the pairs are shuffled and A is shown first in 15 of them.
- The agreement of a judge on a pair is its mean score for the rater's choice over both orders, as in the check against
  human labels. Pairs that the rater marked as a tie are left out. The total is weighted by the size of the groups in
  the pool (10, 39 and 57 pairs), and the interval is a bootstrap within the groups.
- Rating stopped after the first 15 pairs of the shuffled sheet because many pairs were hard to judge. The rater
  preferred A in 7, the base model in 2 and neither in 6, so 9 pairs are used.

| judge | agreement | 95% interval | different models | no preference | same model |
|---|---|---|---|---|---|
| Haiku | 0.743 | 0.474–1.000 | 1.000 (2) | 0.667 (3) | 0.750 (4) |
| gpt-5.4-mini | 0.587 | 0.318–0.722 | 0.000 (2) | 0.500 (3) | 0.750 (4) |
| Haiku − gpt-5.4-mini | 0.156 | −0.090 to 0.278 | | | |

The group columns give the agreement and, in brackets, the number of pairs used.

- It is not shown which judge agrees more with the rater: the interval of the difference includes 0.
- In both rated pairs where the judges prefer different models, the rater agrees with Haiku.

## Check of the Haiku ties with JSON output
Run on 2026-12-19, after all results above. The check was not part of the rules.

On the heldout prompts, without identical responses, Haiku gives fewer ties with plain text output than with JSON
output: 112 of 2279 verdicts (4.9%) against 295 of 2283 (12.9%), all six runs together. The check was whether the
JSON ties hide explanations that break off but are not flagged by the missing final punctuation mark.

- 42 of the 295 JSON ties are flagged as breaking off. Of the other 253, 252 have a verdict in the plain text run; the
  one without is `heldout_102`, which failed there.
- 30 of the 252 are on the sheet `eval/blind/ties_label.md`. It shows only the explanation, without the model, the prompt id
  or the new verdict; the key is in `eval/blind/ties_label_key.jsonl`. The author read all 30, and none of them breaks off.
  With 0 of 30, the upper bound of the 95% interval for the share of such explanations among the 252 is 11.6%.
- With plain text output these 252 verdicts are 89 for the model, 89 for the base model and 74 ties.
- Thinking blocks come before the text in 1265 of 2279 plain text answers and in 183 of 2283 JSON answers. The share of
  ties is 13.3% for JSON and 5.7% for plain text without thinking, 8.2% and 4.3% with thinking, so the thinking blocks
  do not explain the difference. The block types are read from the batch results and saved in
  `data/samples/heldout_blocks.jsonl`, which is not in git.
- No broken-off explanation is found behind the JSON ties. Why there are fewer ties with plain text output is unknown.

## Sample E: rules set before the runs
Written on 2026-12-21, before any reward model scored a pair of the training pool or of the human-labeled pairs.

Sample D is the pairs where one LLM judge, Haiku, agrees with the annotators. Haiku is also the main judge of the
models, so the result of D may be too high. Sample E is selected without Haiku: 8000 pairs that the majority of three
open reward models does not reject. The idea is from [Clean First, Align Later](https://arxiv.org/html/2509.23564v2),
where filtering HelpSteer2 with one LLM judge gave a worse model than no filtering, and a vote of reward models gave a
better one.

Already known when this was written: all results above, the training data named on the model cards, and that
the custom code of ArmoRM imports a name (`LLAMA_INPUTS_DOCSTRING`) that transformers 5.22.2 does not have.

### Reward models
Candidates in this order; 4 and 5 are the reserve. The revision is the commit on Hugging Face.

| | model | revision | preference data |
|---|---|---|---|
| 1 | `Ray2333/GRM-Llama3.2-3B-rewardmodel-ft` | `a41cd27677d7f3c1aa2a48cc6c3705eb294cd557` | `hendrydong/preference_700K`, then `Skywork/Skywork-Reward-Preference-80K-v0.2` |
| 2 | `RLHFlow/ArmoRM-Llama3-8B-v0.1` | `eb2676d20da2f2d41082289d23c59b9f7427f955` | several open datasets |
| 3 | `allenai/Llama-3.1-Tulu-3-8B-RM` | `84e607acab8adab64fa8cdaa26a9391d28362802` | `allenai/llama-3.1-tulu-3-8b-preference-mixture` |
| 4 | `internlm/internlm2-7b-reward` | `853c9e6e0f71862785dd0b8eefca9609f8e720cb` | 2.4 million pairs, not published |
| 5 | `Skywork/Skywork-Reward-Llama-3.1-8B-v0.2` | `d4117fbfd81b72f41b96341238baa1e3e90a4ce1` | `Skywork/Skywork-Reward-Preference-80K-v0.2` |

Model 5 is trained on the same data as the last stage of model 1, so their votes may coincide.

A model is excluded and replaced by the next one of the reserve if at least one of these holds:

- Its training data includes HelpSteer3, or it was released after HelpSteer3 (March 2025) and its data is not
  published.
- It does not load in the locked environment (`uv.lock`: transformers 5.22.2, torch 2.14.0) without changes to its
  code. Loading with missing, unexpected or newly initialized weights counts as not loading. Custom code from the model
  repository is not patched.
- The first user message of more than 1% of the pool pairs occurs in its open preference data (exact match). If there
  are several datasets, they are taken together. For model 4 this cannot be checked. **Replaced on 2026-12-21, see
  "Change of the overlap rule" below.**
- It fails the check on the 712 human-labeled pairs, with the same conditions as for the judges:
  - the agreement with the annotators is at least 0.70;
  - the 95% interval of the agreement on pairs where the chosen response is longer minus the agreement on the other
    pairs is not entirely below 0.
- More than 2% of the pairs, human-labeled or of the pool, get no score.

If fewer than three of the five models are left, the work stops and the next step is decided separately. The three
voting models are written here before any of them scores the pool.

### Scores and votes
- Each response is scored once, after its conversation, with the chat template of the reward model, in bf16. The template
  of model 1 inserts the current date; it is set to "26 Jul 2024", the default of the template, for all models. A text
  longer than 8192 tokens gets no score.
- The agreement of a pair is 1 if the chosen response has the higher score, 0.5 if the scores are equal, 0 otherwise.
- A model votes against the label if the rejected response has the higher score. Equal scores are not a vote against, as
  in the paper.
- A pair passes if at most one of the three models votes against it. A pair without a score from one of them does not
  pass.
- E is the first passing pairs of the shuffled pool, with the same number of pairs per domain as in A–D. If a domain has
  too few passing pairs, the work stops.

### Training and evaluation
- E is trained with seeds 42 and 43, D with seed 43. The learning rate is 5e-6 and everything else is as for A–D. A already
  has both seeds.
- Main metric: win rate against the base model on the 200 heldout prompts, judged by Haiku with plain text output, for E
  (both seeds) and D (seed 43).
- Differences paired by prompt, with a bootstrap interval: E − D and E − A for each seed and for the mean over both seeds,
  and D (seed 43) − D (seed 42). A difference is shown if its 95% interval excludes 0.
- Second metric: win rate judged by gpt-5.4-mini, for the same three models. Haiku selected the pairs of D, so comparing E
  with D by Haiku alone is biased in favor of D.
- IFEval for E (seed 42) is a secondary metric, as for A–D.
- The old results stay in this report. D with seed 43 replaces the limitation that D has one seed.

E differs from D in the number of judges and in their type (reward models instead of an LLM judge). The comparison cannot
show which of the two matters.

### Change of the overlap rule
Written on 2026-12-21, after the loading and overlap checks and before any reward model scored a pair of the pool or of
the human-labeled pairs.

Loading, checked with the original configs and code and small random weights:

- ArmoRM does not load: its code imports `LLAMA_INPUTS_DOCSTRING`, which transformers 5.22.2 does not have.
- InternLM2 does not load: transformers 5.22.2 replaces the empty `rope_scaling` of its config with a dict, and the code
  of the model fails with `KeyError: 'type'`. With `rope_scaling` reset by hand it loads, but the rotary position
  frequencies (`inv_freq`) are all 0, so the scores would not take the positions of the tokens into account.

Overlap of the other three models with their open preference data, from `data/reward_votes.py overlap`. The responses are
compared with the responses to the same first user message, without surrounding whitespace:

| model | pairs | same first user message | at least one response too | both responses too |
|---|---|---|---|---|
| GRM | pool, 18631 | 1362 (7.31%) | 6 | 0 |
| Tulu 3 | pool, 18631 | 780 (4.19%) | 5 | 0 |
| Skywork | pool, 18631 | 191 (1.03%) | 6 | 0 |
| GRM | human-labeled, 712 | 56 (7.87%) | 1 | 0 |
| Tulu 3 | human-labeled, 712 | 27 (3.79%) | 0 | 0 |
| Skywork | human-labeled, 712 | 14 (1.97%) | 1 | 0 |

By the original rule all three are excluded, and no model is left. The purpose of the rule is to exclude models that
were trained on the labels of these pairs. A shared prompt with other responses does not give the label away, so the rule
is replaced:

- A model is excluded if for more than 1% of the pool pairs both responses occur in its open preference data after the
  same first user message.

The new rule was chosen with the numbers above known, and all three models pass it. The other rules are unchanged. GRM,
Tulu 3 and Skywork go on to the check on the human-labeled pairs. No reserve is left: if one of them fails, the work stops.

Limitations of this choice: the comparison finds only exact copies of the text, and the models have seen some of the
prompts with other responses. GRM was finetuned on the same data as Skywork, so two of the three votes may coincide.

### Result: GRM, Tulu 3 and Skywork vote
Written on 2026-12-21, before any of them scored the pool. Scores of the 712 human-labeled pairs from
`data/reward_votes.py score`, on an RTX 4090. No pair is without a score.

| | GRM | Tulu 3 | Skywork |
|---|---|---|---|
| W&B run | `yz67bmpr` | `ebissv6z` | `ut7i030b` |
| agreement, all pairs | 0.739 (0.706–0.771) | 0.756 (0.725–0.787) | 0.747 (0.716–0.779) |
| chosen longer (411) | 0.776 | 0.841 | 0.790 |
| chosen not longer (301) | 0.688 | 0.641 | 0.689 |
| difference | 0.088 (0.023 to 0.153) | 0.199 (0.137 to 0.263) | 0.100 (0.035 to 0.166) |
| code (147) | 0.796 | 0.833 | 0.748 |
| general (355) | 0.727 | 0.725 | 0.744 |
| multilingual (116) | 0.784 | 0.789 | 0.802 |
| stem (94) | 0.638 | 0.713 | 0.691 |
| equal scores | 2 | 13 | 2 |

- All three models meet both conditions, so these three vote.
- All three agree with the annotators significantly more often where the chosen response is longer, Tulu 3 the most. The
  rules only exclude the opposite case. E may therefore contain more pairs with a longer chosen response than A.

### Result: E and D on the heldout prompts
Run on 2026-12-21 by the rules above, which were not changed. The three new models have 500 training steps with
learning rate 5e-6, and no pair exceeds `max_length`. The judges use the same prompts and settings as in the earlier final runs.

| model | seed | training run | responses run | mean / median length in characters |
|---|---|---|---|---|
| base | | | | 1887 / 1499 |
| A | 42 | | | 2152 / 1742 |
| A | 43 | `ppica7ps` | `u2vrpru7` | 2130 / 1749 |
| D | 42 | | | 2546 / 2080 |
| D | 43 | `r7fwy6ut` | `tpornvkh` | 2460 / 2038 |
| E | 42 | `mod0r9fi` | `ume96osm` | 2285 / 1877 |
| E | 43 | `nn74s6mo` | `4qz3v0om` | 2407 / 1984 |

Two responses are truncated for E with seed 43 and two for D with seed 43, both times `heldout_097` and `heldout_186`. None
is truncated for E with seed 42.

Main metric, win rate against the base model judged by Haiku. Verdicts in `eval/judgments/judge_haiku_text_<x>_vs_base.jsonl` and
`eval/judgments/judge_haiku_text_<x>_seed43_vs_base.jsonl`. The rows of A and of D with
seed 42 are repeated from "Result: A–D on the heldout prompts".

| model | seed | W&B run | win rate | 95% interval | wins / ties / losses | identical | failed | position gap | order agreement |
|---|---|---|---|---|---|---|---|---|---|
| A | 42 | `cpy6w3uw` | 0.599 | 0.540–0.657 | 97 / 44 / 58 | 6 | 1 | 0.098 | 0.808 |
| A | 43 | `x0wqyxr4` | 0.589 | 0.531–0.647 | 93 / 51 / 55 | 7 | 1 | 0.118 | 0.755 |
| D | 42 | `c1mund40` | 0.579 | 0.520–0.637 | 92 / 46 / 61 | 4 | 1 | 0.093 | 0.779 |
| D | 43 | `hwsuv7tm` | 0.571 | 0.511–0.630 | 93 / 42 / 65 | 4 | 0 | 0.077 | 0.801 |
| E | 42 | `7l4q78aa` | 0.582 | 0.520–0.642 | 94 / 41 / 64 | 3 | 1 | 0.083 | 0.816 |
| E | 43 | `tifv2izw` | 0.603 | 0.545–0.662 | 96 / 48 / 55 | 3 | 1 | 0.045 | 0.796 |

- The failed pair is `heldout_102` again (refusal of the judge).
- 8 of 1177 explanations in the three new runs are flagged as breaking off. All 8 end with a repeated verdict line that
  matches the final verdict, so none of them breaks off.

Second metric, win rate judged by gpt-5.4-mini. Verdicts in `eval/judgments/judge_<x>_vs_base.jsonl` and
`eval/judgments/judge_<x>_seed43_vs_base.jsonl`. No request failed. A with seed 43 was not judged by gpt-5.4-mini.

| model | seed | W&B run | win rate | 95% interval | wins / ties / losses | identical | position gap | order agreement |
|---|---|---|---|---|---|---|---|---|
| A | 42 | `xzoocgvk` | 0.506 | 0.449–0.564 | 72 / 59 / 69 | 6 | 0.018 | 0.722 |
| D | 42 | `5l9231oy` | 0.443 | 0.385–0.502 | 65 / 47 / 88 | 4 | 0.035 | 0.770 |
| D | 43 | `qcnxyotl` | 0.495 | 0.435–0.554 | 73 / 51 / 76 | 4 | 0.050 | 0.760 |
| E | 42 | `jx2yyrtl` | 0.497 | 0.440–0.555 | 69 / 61 / 70 | 3 | −0.030 | 0.711 |
| E | 43 | `zr1ikr5e` | 0.521 | 0.460–0.583 | 80 / 48 / 72 | 3 | 0.062 | 0.787 |

Differences paired by prompt, on the 199 prompts with a Haiku verdict in all six runs and on all 200 prompts for gpt-5.4-mini.
The intervals are not corrected for the number of comparisons:

| pair | seed | Haiku | 95% interval | gpt-5.4-mini | 95% interval |
|---|---|---|---|---|---|
| E − D | 42 | 0.003 | −0.063 to 0.068 | 0.055 | −0.003 to 0.114 |
| E − D | 43 | 0.030 | −0.028 to 0.088 | 0.026 | −0.030 to 0.084 |
| E − D | mean of both | 0.016 | −0.031 to 0.063 | 0.041 | −0.002 to 0.084 |
| E − A | 42 | −0.018 | −0.083 to 0.049 | −0.009 | −0.073 to 0.054 |
| E − A | 43 | 0.014 | −0.044 to 0.072 | | |
| E − A | mean of both | −0.002 | −0.049 to 0.045 | | |
| D, seed 43 − seed 42 | | −0.006 | −0.063 to 0.050 | 0.053 | −0.004 to 0.110 |

Mean over both seeds: judged by Haiku A 0.594 (0.545–0.644), D 0.576 (0.524–0.628), E 0.592 (0.540–0.646); judged by
gpt-5.4-mini D 0.469 (0.417–0.521), E 0.509 (0.457–0.562). The prompts are resampled, the seeds are not, so the intervals do
not include the variation between seeds.

IFEval, `prompt_level_strict_acc`, 541 prompts: E (seed 42) 0.425, W&B run `f922pj9n`, results in `eval/ifeval/ifeval_e.jsonl`. The
difference from the base model is 0.018 (−0.017 to 0.054).

- Judged by Haiku, E is better than the base model with both seeds, and so is D. The pairs of D were selected with Haiku, so
  its result may be too high with both seeds; this does not apply to E. Judged by gpt-5.4-mini, neither is shown to differ
  from the base model, as for A–D before.
- No difference between E and D is shown, by either judge, with either seed or for the mean. With gpt-5.4-mini two of the
  three intervals only just include 0 (seed 42 and the mean), in favor of E.
- No difference between E and A is shown. Neither filter, the LLM judge or the vote of reward models, is shown to give a
  better model than the unfiltered sample A.
- The improvement by a vote of reward models that Clean First, Align Later found on HelpSteer2 is not shown here. An
  effect smaller than about 5 points on the mean of two seeds would not be visible.
- IFEval does not show a difference between E and the base model, as for A–D.

## Limitations
- Two seeds for A, C, D and E, one for B, and one generated response per prompt. The two judges
  disagree on A, D and E.
- E differs from D in the number of judges and in their type (three reward models instead of one LLM judge), so a
  comparison of E with D cannot show which of the two matters.
- D and E write longer responses than the base model and than A, D the longest: the response is longer than that of the
  base model for 75.5% and 79.0% of the prompts with D (seeds 42 and 43), 73.0% and 72.5% with E, 61.5% and 69.5% with A.
  On the human-labeled pairs gpt-5.4-mini agrees with the annotators less often where the chosen response is longer, so its
  win rates for D and E may be too low. For Haiku with plain text output no such difference is shown.
- 200 prompts: the intervals are about ±6 points wide, so smaller effects are not visible.
- In the earlier Haiku runs with JSON output the explanation breaks off in 89 of 2283 verdicts on A–D (3.9%), found by
  a missing final punctuation mark. In the 26 cases that were read the text stops where a quotation mark should follow,
  so the model probably does not escape the quote in the JSON output, which closes the string. The verdict is then given
  without the full explanation. On the human-labeled pairs the agreement is 0.597 for the 49 pairs with such a verdict
  and 0.781 for the others. gpt-5.4-mini has three such cases on the heldout prompts, one each for A, C and E (seed 42),
  all on `heldout_142`. In the new runs with plain text output, 17 of 2279
  explanations on the heldout prompts are flagged and none of them breaks off.
- In the earlier Haiku runs, without the pairs where an explanation breaks off, A is still better than the base model
  with both seeds, and D is too. C − A is −0.047 (−0.109 to 0.017, 175 prompts) with seed 42, so it is no longer shown,
  and −0.096 (−0.159 to −0.032, 171 prompts) with seed 43. The mean over both seeds is −0.072 (−0.127 to −0.020, 152
  prompts). This check was made after seeing the results; the tables of the earlier Haiku runs include all verdicts.
- The verdicts that selected the pairs of sample D have the same defect: 1959 of 37177 (5.3%). In D itself 293 of 8000
  pairs (3.7%) have at least one such verdict. Their labels are those of the annotators, as in the rest of D.
- In the new runs C − A with seed 42 only just excludes 0: the upper bound of the interval is −0.0025.
- The judge was fixed and the Haiku comparisons were run again. The final win rates are in "Result: A–D on the heldout
  prompts".
